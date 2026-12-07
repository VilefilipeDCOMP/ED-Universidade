import copy
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
import unittest
from urllib.parse import urlparse, urlunparse
import uuid

from bson.codec_options import CodecOptions
from pymongo import MongoClient

RAIZ_PARTE2 = Path(__file__).resolve().parents[1]
if str(RAIZ_PARTE2) not in sys.path:
    sys.path.insert(0, str(RAIZ_PARTE2))

from mongodb.esquema import CONTROLE, TABELAS, inicializar
from mongodb.importacao import ConflitoImportacao, importar_dump, ler_dump_original
from mongodb.repositorio import Universidade

MONGO_CAMPOS_VAZIOS = dict.fromkeys((
    "MONGO_HOST", "MONGO_PORT", "MONGO_USER", "MONGO_PASSWORD", "MONGO_DATABASE", "MONGO_AUTH_SOURCE",
), "")


def _uri_teste_local():
    uri = os.environ.get("MONGODB_URI_TESTE")
    if not uri:
        raise unittest.SkipTest("Defina MONGODB_URI_TESTE apontando para um MongoDB descartável local.")
    analisada = urlparse(uri)
    if analisada.hostname not in {"127.0.0.1", "localhost"}:
        raise AssertionError("MONGODB_URI_TESTE deve apontar apenas para localhost ou 127.0.0.1.")
    return uri


def _clonar(dados):
    return copy.deepcopy(dados)


def _sem_id(documento):
    return {k: v for k, v in documento.items() if k != "_id"}


class TesteImportacaoDump(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.uri_base = _uri_teste_local()
        cls.cliente = MongoClient(cls.uri_base, serverSelectionTimeoutMS=5000)
        cls.cliente.admin.command("ping")
        cls.dump_original = ler_dump_original()

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "cliente"):
            cls.cliente.close()

    def setUp(self):
        self.nome_banco = f"universidade_teste_{uuid.uuid4().hex[:10]}"
        self.banco = self.cliente.get_database(
            self.nome_banco, codec_options=CodecOptions(tz_aware=True)
        )

    def tearDown(self):
        self.cliente.drop_database(self.nome_banco)

    def _uri_banco_atual(self):
        analisada = urlparse(self.uri_base)
        return urlunparse((
            analisada.scheme or "mongodb",
            analisada.netloc,
            f"/{self.nome_banco}",
            "",
            analisada.query,
            "",
        ))

    def _snapshot_banco(self):
        colecoes = sorted(self.banco.list_collection_names())
        return {
            nome: {
                "docs": list(self.banco[nome].find({})),
                "indices": self.banco[nome].index_information(),
            }
            for nome in colecoes
        }

    def _criar_preexistentes_sem_conflito(self):
        inicializar(self.banco)
        repo = Universidade(self.banco)

        usuario_1 = repo.criar("usuario", {
            "cpf": 90000000001,
            "nome": "Usuario Preexistente Um",
            "data_nascimento": datetime(1995, 5, 10, tzinfo=timezone.utc),
            "email": ["pre1@exemplo.test"],
            "telefone": ["79999990001"],
            "login": "pre_usuario_1",
            "senha": "segredo_pre_1",
        })
        usuario_2 = repo.criar("usuario", {
            "cpf": 90000000002,
            "nome": "Usuario Preexistente Dois",
            "login": None,
        })

        curso_1 = repo.criar("curso", {
            "idcurso": 10,
            "nome": "Engenharia de Dados Preexistente",
            "grau": "Bacharelado",
            "turno": "Noturno",
            "campus": "São Cristóvão",
            "nivel": "Graduação",
        })
        curso_2 = repo.criar("curso", {
            "idcurso": 11,
            "nome": "Estatística Aplicada Preexistente",
            "grau": "Bacharelado",
            "turno": "Matutino",
            "campus": None,
            "nivel": None,
        })

        estudante_1 = repo.criar("estudante", {
            "mat_estudante": "E901",
            "cpf": 90000000001,
            "mc": 8,
            "ano_ingresso": 2025,
        })

        # Simula contadores já elevados antes da carga (ex.: registros anteriores excluídos).
        self.banco[CONTROLE].update_one(
            {"_id": "universidade"},
            {"$set": {"sequencias.curso": 25, "sequencias.sala": 7}},
        )

        return {
            "usuario": [usuario_1, usuario_2],
            "curso": [curso_1, curso_2],
            "estudante": [estudante_1],
        }

    def test_primeira_carga_preserva_preexistentes_contadores_e_reexecucao_idempotente(self):
        preexistentes = self._criar_preexistentes_sem_conflito()
        ids_preexistentes = {
            nome: {tuple(doc[c] for c in TABELAS[nome].chave): doc["_id"] for doc in docs}
            for nome, docs in preexistentes.items()
        }

        primeira = importar_dump(self.banco, _clonar(self.dump_original))

        self.assertEqual(primeira.colecoes["usuario"].origem, len(self.dump_original["usuario"]))
        self.assertEqual(primeira.colecoes["usuario"].inseridos, len(self.dump_original["usuario"]))
        self.assertEqual(primeira.colecoes["usuario"].preservados_extras, 2)
        self.assertEqual(primeira.colecoes["usuario"].total_final, len(self.dump_original["usuario"]) + 2)

        self.assertEqual(primeira.colecoes["curso"].inseridos, len(self.dump_original["curso"]))
        self.assertEqual(primeira.colecoes["curso"].preservados_extras, 2)
        self.assertEqual(primeira.colecoes["curso"].total_final, len(self.dump_original["curso"]) + 2)

        self.assertEqual(primeira.colecoes["estudante"].inseridos, len(self.dump_original["estudante"]))
        self.assertEqual(primeira.colecoes["estudante"].preservados_extras, 1)
        self.assertEqual(primeira.colecoes["estudante"].total_final, len(self.dump_original["estudante"]) + 1)

        self.assertGreater(primeira.referencias_validadas, 0)

        # Confere preservação exata de documentos e _id preexistentes.
        for nome, docs in preexistentes.items():
            tabela = TABELAS[nome]
            for esperado in docs:
                chave = tuple(esperado[c] for c in tabela.chave)
                filtro = dict(zip(tabela.chave, chave, strict=True))
                atual = self.banco[nome].find_one(filtro)
                self.assertIsNotNone(atual)
                self.assertEqual(atual["_id"], ids_preexistentes[nome][chave])
                self.assertEqual(_sem_id(atual), _sem_id(esperado))

        # Confere contadores: elevados quando o dump traz IDs maiores, jamais reduzidos.
        self.assertEqual(primeira.sequencias["curso"], 25)
        self.assertEqual(primeira.sequencias["sala"], 7)
        self.assertEqual(primeira.sequencias["vinculo"], 13)
        self.assertEqual(primeira.sequencias["turma"], 27)

        # Confere índices PK (simples e compostos) e índices únicos parciais.
        for nome, tabela in TABELAS.items():
            indices = self.banco[nome].index_information()
            self.assertIn("pk", indices)
            self.assertTrue(indices["pk"]["unique"])
            self.assertEqual([c for c, _ in indices["pk"]["key"]], list(tabela.chave))
            for campos in tabela.unicos:
                nome_uq = "uq_" + "_".join(campos)
                self.assertIn(nome_uq, indices)
                self.assertTrue(indices[nome_uq]["unique"])

        # Snapshot completo de _id antes da reexecução.
        ids_apos_primeira = {
            nome: {
                tuple(doc[c] for c in TABELAS[nome].chave): doc["_id"]
                for doc in self.banco[nome].find({})
            }
            for nome in TABELAS
        }

        # Reexecução idempotente.
        segunda = importar_dump(self.banco, _clonar(self.dump_original))

        for nome in TABELAS:
            self.assertEqual(segunda.colecoes[nome].inseridos, 0)
            self.assertEqual(segunda.colecoes[nome].ja_existentes, len(self.dump_original[nome]))
            self.assertEqual(segunda.colecoes[nome].total_final, primeira.colecoes[nome].total_final)

        self.assertEqual(segunda.sequencias, primeira.sequencias)

        for nome in TABELAS:
            ids_apos_segunda = {
                tuple(doc[c] for c in TABELAS[nome].chave): doc["_id"]
                for doc in self.banco[nome].find({})
            }
            self.assertEqual(ids_apos_segunda, ids_apos_primeira[nome])

        # Verifica criação posterior pelo CRUD usando os contadores ajustados.
        repo = Universidade(self.banco)
        novo_curso = repo.criar("curso", {"nome": "Curso Novo Pós-Carga", "turno": "Vespertino"})
        self.assertEqual(novo_curso["idcurso"], 26)
        novo_vinculo = repo.criar("vinculo", {"mat_estudante": "E901", "curso": 26, "status": "Ativo"})
        self.assertEqual(novo_vinculo["idvinculo"], 14)
        nova_sala = repo.criar("sala", {"descricao": "Lab 1"})
        self.assertEqual(nova_sala["id_sala"], 8)

    def test_primeira_carga_banco_vazio_e_ajuste_contador_por_maior_id_existente(self):
        # Primeiro valida carga direta em banco novo (sem --inicializar prévio).
        resultado = importar_dump(self.banco, _clonar(self.dump_original))

        total_dump = sum(len(docs) for docs in self.dump_original.values())
        self.assertEqual(sum(r.inseridos for r in resultado.colecoes.values()), total_dump)
        self.assertEqual(resultado.sequencias["curso"], 5)
        self.assertEqual(resultado.sequencias["vinculo"], 13)
        self.assertEqual(resultado.sequencias["turma"], 27)

        # Agora valida ajuste de contador quando preexistentes têm IDs explícitos maiores que o dump
        # mas o contador em _controle_integridade ainda está ausente/zerado.
        self.cliente.drop_database(self.nome_banco)
        inicializar(self.banco)
        repo = Universidade(self.banco)
        repo.criar("curso", {"idcurso": 10, "nome": "Curso Explicito A", "turno": "Matutino"})
        repo.criar("curso", {"idcurso": 11, "nome": "Curso Explicito B", "turno": "Noturno"})
        self.assertEqual(self.banco[CONTROLE].find_one({"_id": "universidade"})["sequencias"], {})

        resultado_explicitos = importar_dump(self.banco, _clonar(self.dump_original))
        self.assertEqual(resultado_explicitos.sequencias["curso"], 11)
        proximo = repo.criar("curso", {"nome": "Curso Apos Explicitos", "turno": "Vespertino"})
        self.assertEqual(proximo["idcurso"], 12)

    def test_preexistentes_com_id_gerado_pelo_crud_geram_conflito_explicito(self):
        inicializar(self.banco)
        repo = Universidade(self.banco)

        repo.criar("usuario", {"cpf": 90000000031, "nome": "Usuario CRUD 1", "login": "crud_u1"})
        repo.criar("usuario", {"cpf": 90000000032, "nome": "Usuario CRUD 2", "login": "crud_u2"})
        curso_1 = repo.criar("curso", {"nome": "Curso CRUD 1", "turno": "Matutino"})
        curso_2 = repo.criar("curso", {"nome": "Curso CRUD 2", "turno": "Noturno"})
        repo.criar("estudante", {"mat_estudante": "E931", "cpf": 90000000031, "mc": 8, "ano_ingresso": 2025})
        self.assertEqual((curso_1["idcurso"], curso_2["idcurso"]), (1, 2))

        with self.assertRaises(ConflitoImportacao) as contexto:
            importar_dump(self.banco, _clonar(self.dump_original))

        conflitos_curso = [c for c in contexto.exception.conflitos if c.colecao == "curso" and c.tipo == "pk"]
        self.assertEqual(sum(c.quantidade for c in conflitos_curso), 2)
        self.assertEqual(self.banco["usuario"].count_documents({}), 2)
        self.assertEqual(self.banco["curso"].count_documents({}), 2)
        self.assertEqual(self.banco["estudante"].count_documents({}), 1)
        self.assertEqual(self.banco["vinculo"].count_documents({}), 0)
        self.assertEqual(self.banco[CONTROLE].find_one({"_id": "universidade"})["sequencias"]["curso"], 2)

    def test_preexistente_identico_com_opcionais_omitidos_e_preservado(self):
        inicializar(self.banco)
        repo = Universidade(self.banco)

        # Mesmo registro lógico de Prof D no dump, mas com email e telefone omitidos em vez de None.
        prof_d_local = repo.criar("usuario", {
            "cpf": 11111111103,
            "nome": "Prof D",
            "data_nascimento": datetime(1975, 1, 22, tzinfo=timezone.utc),
            "login": "profd",
            "senha": "senha4",
        })

        resultado = importar_dump(self.banco, _clonar(self.dump_original))

        self.assertEqual(resultado.colecoes["usuario"].ja_existentes, 1)
        self.assertEqual(resultado.colecoes["usuario"].inseridos, len(self.dump_original["usuario"]) - 1)
        atual = self.banco["usuario"].find_one({"cpf": 11111111103})
        self.assertEqual(atual["_id"], prof_d_local["_id"])

    def test_conflito_pk_simples_aborta_sem_alterar_banco_nem_vazar_dados_pessoais(self):
        inicializar(self.banco)
        repo = Universidade(self.banco)

        usuario_conflitante = repo.criar("usuario", {
            "cpf": 11111111100,
            "nome": "Nome Confidencial Local",
            "email": ["confidencial@exemplo.test"],
            "login": "login_privado_local",
            "senha": "senha_super_secreta_local",
        })
        curso_conflitante = repo.criar("curso", {
            "idcurso": 1,
            "nome": "Curso Local Conflitante",
            "turno": "Noturno",
            "campus": "Itabaiana",
            "nivel": "Graduação",
        })

        with self.assertRaises(ConflitoImportacao) as contexto:
            importar_dump(self.banco, _clonar(self.dump_original))

        mensagem = str(contexto.exception)
        tipos_por_colecao = {(c.colecao, c.tipo, c.restricao) for c in contexto.exception.conflitos}
        self.assertIn(("usuario", "pk", "pk"), tipos_por_colecao)
        self.assertIn(("curso", "pk", "pk"), tipos_por_colecao)

        # Nenhum dado pessoal ou segredo pode aparecer no diagnóstico.
        for termo_proibido in (
            "11111111100",
            "Nome Confidencial Local",
            "confidencial@exemplo.test",
            "login_privado_local",
            "senha_super_secreta_local",
            "Prof A",
            "profa",
            "senha1",
            "Curso Local Conflitante",
            "Ciência da Computação",
        ):
            self.assertNotIn(termo_proibido, mensagem)

        # Nenhuma escrita deve ter ocorrido em nenhuma coleção.
        self.assertEqual(self.banco["usuario"].count_documents({}), 1)
        self.assertEqual(self.banco["curso"].count_documents({}), 1)
        self.assertEqual(self.banco["professor"].count_documents({}), 0)
        self.assertEqual(self.banco["turma"].count_documents({}), 0)
        self.assertEqual(self.banco["usuario"].find_one({"cpf": 11111111100})["_id"], usuario_conflitante["_id"])
        self.assertEqual(self.banco["curso"].find_one({"idcurso": 1})["_id"], curso_conflitante["_id"])

    def test_conflito_pk_composta_aborta_sem_sobrescrever(self):
        inicializar(self.banco)
        repo = Universidade(self.banco)

        semestre_local = repo.criar("semestre", {
            "ano": 2017,
            "semestre": 2,
            "data_inicio": datetime(2017, 8, 1, tzinfo=timezone.utc),
        })

        with self.assertRaises(ConflitoImportacao) as contexto:
            importar_dump(self.banco, _clonar(self.dump_original))

        conflito = contexto.exception.conflitos[0]
        self.assertEqual(conflito.colecao, "semestre")
        self.assertEqual(conflito.tipo, "pk")
        self.assertEqual(conflito.campos, ("ano", "semestre"))
        self.assertEqual(conflito.campos_divergentes, ("data_inicio",))
        self.assertNotIn("2017", str(contexto.exception))

        self.assertEqual(self.banco["semestre"].count_documents({}), 1)
        self.assertEqual(self.banco["semestre"].find_one({"ano": 2017, "semestre": 2})["_id"], semestre_local["_id"])
        self.assertEqual(self.banco["usuario"].count_documents({}), 0)

    def test_conflitos_indices_unicos_parciais_e_null_permitido(self):
        inicializar(self.banco)
        repo = Universidade(self.banco)

        # Conflito de uq_login (PK diferente, login igual ao do dump).
        repo.criar("usuario", {
            "cpf": 90000000011,
            "nome": "Usuario Login Duplicado",
            "login": "profa",
        })
        # Conflito de uq_cpf em estudante (matrícula diferente, cpf igual ao do dump).
        repo.criar("usuario", {
            "cpf": 22222222201,
            "nome": "Steve Jobs",
            "data_nascimento": datetime(1990, 3, 5, tzinfo=timezone.utc),
            "email": ["steve@email.com", "steve@apple.com"],
            "telefone": None,
            "login": "steve",
            "senha": "s1",
        })
        repo.criar("estudante", {
            "mat_estudante": "E999",
            "cpf": 22222222201,
            "mc": 9,
            "ano_ingresso": 2025,
        })
        # Conflito de uq_nome_turno_campus_nivel em curso (idcurso diferente, tupla única igual).
        repo.criar("curso", {
            "idcurso": 99,
            "nome": "Ciência da Computação",
            "grau": "Bacharelado",
            "turno": "Vespertino",
            "campus": "São Cristóvão",
            "nivel": "Graduação",
        })

        with self.assertRaises(ConflitoImportacao) as contexto:
            importar_dump(self.banco, _clonar(self.dump_original))

        encontrados = {(c.colecao, c.tipo, c.restricao) for c in contexto.exception.conflitos}
        self.assertIn(("usuario", "unico", "uq_login"), encontrados)
        self.assertIn(("estudante", "unico", "uq_cpf"), encontrados)
        self.assertIn(("curso", "unico", "uq_nome_turno_campus_nivel"), encontrados)

        mensagem = str(contexto.exception)
        for dado in ("profa", "22222222201", "90000000011", "E999", "Ciência da Computação"):
            self.assertNotIn(dado, mensagem)

        self.assertEqual(self.banco["professor"].count_documents({}), 0)
        self.assertEqual(self.banco["curso"].count_documents({}), 1)

    def test_indices_unicos_parciais_permitem_multiplos_nulos(self):
        inicializar(self.banco)
        repo = Universidade(self.banco)

        repo.criar("usuario", {"cpf": 90000000021, "nome": "Sem Login Um", "login": None})
        repo.criar("usuario", {"cpf": 90000000022, "nome": "Sem Login Dois"})
        repo.criar("curso", {
            "idcurso": 50,
            "nome": "Ciência da Computação",
            "turno": "Vespertino",
            "campus": None,
            "nivel": "Graduação",
        })
        repo.criar("curso", {
            "idcurso": 51,
            "nome": "Ciência da Computação",
            "turno": "Vespertino",
            "campus": None,
            "nivel": "Graduação",
        })
        repo.criar("estudante", {"mat_estudante": "E950", "cpf": None, "mc": 7, "ano_ingresso": 2024})
        repo.criar("estudante", {"mat_estudante": "E951", "cpf": None, "mc": 8, "ano_ingresso": 2025})

        resultado = importar_dump(self.banco, _clonar(self.dump_original))

        self.assertEqual(resultado.colecoes["usuario"].preservados_extras, 2)
        self.assertEqual(resultado.colecoes["curso"].preservados_extras, 2)
        self.assertEqual(resultado.colecoes["estudante"].preservados_extras, 2)

    def test_integridade_referencial_rejeita_referencia_quebrada_no_conjunto_final(self):
        inicializar(self.banco)
        # Simula um registro preexistente órfão (inserido fora do CRUD).
        self.banco["estudante"].insert_one({
            "mat_estudante": "E980",
            "cpf": 99999999999,
            "mc": 7,
            "ano_ingresso": 2025,
        })

        with self.assertRaises(ValueError) as contexto:
            importar_dump(self.banco, _clonar(self.dump_original))

        self.assertIn("Integridade referencial inválida", str(contexto.exception))
        self.assertNotIn("99999999999", str(contexto.exception))
        self.assertNotIn("E980", str(contexto.exception))
        self.assertEqual(self.banco["usuario"].count_documents({}), 0)

        # Também rejeita FK composta (ano, semestre) quebrada na origem sem escrever nada.
        self.cliente.drop_database(self.nome_banco)
        dados_fk_composta = _clonar(self.dump_original)
        dados_fk_composta["turma"][0]["ano"] = 2099

        with self.assertRaises(ValueError) as contexto_fk:
            importar_dump(self.banco, dados_fk_composta)

        self.assertIn("turma.ano, semestre", str(contexto_fk.exception))
        self.assertNotIn("2099", str(contexto_fk.exception))
        self.assertEqual(self.banco["usuario"].count_documents({}), 0)

    def test_respeita_bloqueio_ativo_no_controle_de_integridade(self):
        inicializar(self.banco)
        self.banco[CONTROLE].update_one(
            {"_id": "universidade"},
            {"$set": {"dono": "65f000000000000000000001"}},
        )

        with self.assertRaises(ValueError) as contexto:
            importar_dump(self.banco, _clonar(self.dump_original))

        self.assertIn("Banco ocupado pela operação 65f000000000000000000001", str(contexto.exception))
        self.assertEqual(self.banco["usuario"].count_documents({}), 0)

    def test_cli_importar_dump_aceita_mongodb_uri(self):
        self._criar_preexistentes_sem_conflito()
        ambiente = {
            **MONGO_CAMPOS_VAZIOS,
            "PATH": os.environ.get("PATH", ""),
            "MONGODB_URI": self._uri_banco_atual(),
        }

        primeira = subprocess.run(
            [sys.executable, "-m", "mongodb", "--importar-dump"],
            cwd=RAIZ_PARTE2,
            env=ambiente,
            capture_output=True,
            text=True,
        )
        self.assertEqual(primeira.returncode, 0, msg=primeira.stderr or primeira.stdout)
        self.assertIn("Importação concluída:", primeira.stdout)
        self.assertIn("curso=25", primeira.stdout)
        self.assertIn("vinculo=13", primeira.stdout)
        self.assertIn("turma=27", primeira.stdout)

        segunda = subprocess.run(
            [sys.executable, "-m", "mongodb", "--importar-dump"],
            cwd=RAIZ_PARTE2,
            env=ambiente,
            capture_output=True,
            text=True,
        )
        self.assertEqual(segunda.returncode, 0, msg=segunda.stderr or segunda.stdout)
        self.assertIn("0 inserido(s)", segunda.stdout)

        # Valida saída sanitizada e código 1 em conflito via CLI.
        self.banco["usuario"].update_one({"cpf": 11111111100}, {"$set": {"nome": "Nome Privado Alterado"}})
        conflito = subprocess.run(
            [sys.executable, "-m", "mongodb", "--importar-dump"],
            cwd=RAIZ_PARTE2,
            env=ambiente,
            capture_output=True,
            text=True,
        )
        self.assertEqual(conflito.returncode, 1)
        saida_conflito = conflito.stdout + conflito.stderr
        self.assertIn("Importação abortada por conflitos", saida_conflito)
        self.assertIn("usuario: 1 conflito(s) de chave primária", saida_conflito)
        self.assertNotIn("11111111100", saida_conflito)
        self.assertNotIn("Nome Privado Alterado", saida_conflito)
        self.assertNotIn("mongodb://", saida_conflito)

    def test_somente_leitura_nao_altera_banco_vazio_ou_populado_nem_entra_em_bloqueio(self):
        # Em banco vazio, valida o dump sem criar coleções, índices ou controle.
        resultado_vazio = importar_dump(self.banco, _clonar(self.dump_original), somente_leitura=True)
        self.assertEqual(self.banco.list_collection_names(), [])
        total_dump = sum(len(docs) for docs in self.dump_original.values())
        self.assertEqual(sum(r.inseridos for r in resultado_vazio.colecoes.values()), total_dump)
        self.assertEqual(resultado_vazio.sequencias["curso"], 5)
        self.assertEqual(resultado_vazio.sequencias["vinculo"], 13)
        self.assertEqual(resultado_vazio.sequencias["turma"], 27)
        self.assertGreater(resultado_vazio.referencias_validadas, 0)

        # Em banco populado e até com bloqueio de escrita ativo, somente-leitura não altera nada.
        self._criar_preexistentes_sem_conflito()
        self.banco[CONTROLE].update_one(
            {"_id": "universidade"},
            {"$set": {"dono": "65f000000000000000000001"}},
        )
        antes = self._snapshot_banco()

        resultado_populado = importar_dump(self.banco, _clonar(self.dump_original), somente_leitura=True)

        self.assertEqual(self._snapshot_banco(), antes)
        self.assertEqual(resultado_populado.colecoes["usuario"].preservados_extras, 2)
        self.assertEqual(resultado_populado.colecoes["usuario"].inseridos, len(self.dump_original["usuario"]))
        self.assertEqual(resultado_populado.sequencias["curso"], 25)
        self.assertEqual(resultado_populado.sequencias["sala"], 7)

    def test_cli_somente_leitura_com_conta_mongo_de_leitura_sem_e_com_conflito(self):
        self._criar_preexistentes_sem_conflito()
        senha_leitor = uuid.uuid4().hex
        self.banco.command(
            "createUser",
            "leitor_teste",
            pwd=senha_leitor,
            roles=[{"role": "read", "db": self.nome_banco}],
        )
        analisada = urlparse(self.uri_base)
        uri_leitor = (
            f"mongodb://leitor_teste:{senha_leitor}@"
            f"{analisada.hostname}:{analisada.port or 27017}/{self.nome_banco}"
            f"?authSource={self.nome_banco}"
        )
        ambiente = {
            **MONGO_CAMPOS_VAZIOS,
            "PATH": os.environ.get("PATH", ""),
            "MONGODB_URI": uri_leitor,
        }

        antes_sem_conflito = self._snapshot_banco()
        ok = subprocess.run(
            [sys.executable, "-m", "mongodb", "--importar-dump", "--somente-leitura"],
            cwd=RAIZ_PARTE2,
            env=ambiente,
            capture_output=True,
            text=True,
        )
        self.assertEqual(ok.returncode, 0, msg=ok.stderr or ok.stdout)
        self.assertIn("Verificação somente leitura concluída (nenhum documento alterado):", ok.stdout)
        self.assertIn("a_inserir=", ok.stdout)
        self.assertIn("Contadores previstos:", ok.stdout)
        self.assertIn("curso=25", ok.stdout)
        self.assertNotIn(senha_leitor, ok.stdout + ok.stderr)
        self.assertEqual(self._snapshot_banco(), antes_sem_conflito)

        # Caso com conflito usando a mesma conta somente leitura.
        self.banco["usuario"].insert_one({
            "cpf": 11111111100,
            "nome": "Nome Privado Conflitante",
            "login": "login_privado_conflito",
        })
        antes_com_conflito = self._snapshot_banco()
        conflito = subprocess.run(
            [sys.executable, "-m", "mongodb", "--importar-dump", "--somente-leitura"],
            cwd=RAIZ_PARTE2,
            env=ambiente,
            capture_output=True,
            text=True,
        )
        self.assertEqual(conflito.returncode, 1)
        saida_conflito = conflito.stdout + conflito.stderr
        self.assertIn("Importação abortada por conflitos (nenhum documento foi alterado):", saida_conflito)
        self.assertIn("usuario: 1 conflito(s) de chave primária", saida_conflito)
        self.assertNotIn("11111111100", saida_conflito)
        self.assertNotIn("Nome Privado Conflitante", saida_conflito)
        self.assertNotIn("login_privado_conflito", saida_conflito)
        self.assertNotIn(senha_leitor, saida_conflito)
        self.assertNotIn("mongodb://", saida_conflito)
        self.assertEqual(self._snapshot_banco(), antes_com_conflito)

        # --somente-leitura isolado deve falhar na validação de argumentos.
        invalido = subprocess.run(
            [sys.executable, "-m", "mongodb", "--somente-leitura"],
            cwd=RAIZ_PARTE2,
            env=ambiente,
            capture_output=True,
            text=True,
        )
        self.assertEqual(invalido.returncode, 2)


if __name__ == "__main__":
    unittest.main()
