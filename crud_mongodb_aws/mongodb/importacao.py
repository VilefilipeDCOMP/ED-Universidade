from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
import importlib.util
import math
from pathlib import Path
import sys

from bson import ObjectId
from bson.codec_options import CodecOptions
from pymongo import ReturnDocument, UpdateOne
from pymongo.errors import BulkWriteError, DuplicateKeyError

from .esquema import CONTROLE, DATA, DURAVEL, TABELAS, inicializar
from .repositorio import igualdade


REGISTRO_CONTROLE = {"_id": "universidade"}


@dataclass(frozen=True)
class Conflito:
    colecao: str
    tipo: str
    restricao: str
    campos: tuple[str, ...]
    quantidade: int = 1
    campos_divergentes: tuple[str, ...] = ()


@dataclass(frozen=True)
class ResultadoColecao:
    colecao: str
    origem: int
    existentes_antes: int
    inseridos: int
    ja_existentes: int
    preservados_extras: int
    total_final: int


@dataclass(frozen=True)
class ResultadoImportacao:
    colecoes: dict[str, ResultadoColecao]
    referencias_validadas: int
    sequencias: dict[str, int]


class ConflitoImportacao(ValueError):
    def __init__(self, conflitos):
        self.conflitos = tuple(conflitos)
        super().__init__(formatar_conflitos(self.conflitos))


def formatar_conflitos(conflitos):
    linhas = ["Importação abortada por conflitos (nenhum documento foi alterado):"]
    for conflito in conflitos:
        campos = ", ".join(conflito.campos)
        if conflito.tipo == "pk":
            divergentes = ", ".join(conflito.campos_divergentes)
            linhas.append(
                f"- {conflito.colecao}: {conflito.quantidade} conflito(s) de chave primária "
                f"({conflito.restricao}: {campos}; campos divergentes: {divergentes})."
            )
        elif conflito.tipo == "unico":
            linhas.append(
                f"- {conflito.colecao}: {conflito.quantidade} conflito(s) de índice único parcial "
                f"({conflito.restricao}: {campos})."
            )
        elif conflito.tipo == "duplicado_origem":
            linhas.append(
                f"- {conflito.colecao}: {conflito.quantidade} duplicidade(s) na origem "
                f"({conflito.restricao}: {campos})."
            )
        else:
            linhas.append(
                f"- {conflito.colecao}: {conflito.quantidade} duplicidade(s) já existente(s) no banco "
                f"({conflito.restricao}: {campos})."
            )
    return "\n".join(linhas)


@lru_cache(maxsize=1)
def _carregar_leitor_dump():
    caminho = Path(__file__).resolve().parents[2] / "integracao" / "importar_mongodb.py"
    if not caminho.is_file():
        raise ValueError("Script de extração integracao/importar_mongodb.py não encontrado.")

    especificacao = importlib.util.spec_from_file_location("_integracao_importar_mongodb", caminho)
    if especificacao is None or especificacao.loader is None:
        raise ValueError("Não foi possível carregar integracao/importar_mongodb.py.")

    modulo = importlib.util.module_from_spec(especificacao)
    anterior = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        especificacao.loader.exec_module(modulo)
    finally:
        sys.dont_write_bytecode = anterior
    return modulo.ler_dump_original


def ler_dump_original():
    leitor = _carregar_leitor_dump()
    try:
        return leitor()
    except OSError as erro:
        raise ValueError("Não foi possível executar o Docker para ler o dump original.") from erro


def _normalizar_data(valor):
    if valor.tzinfo is None:
        return valor.replace(tzinfo=timezone.utc)
    return valor.astimezone(timezone.utc)


def _valores_iguais(primeiro, segundo):
    if primeiro is None or segundo is None:
        return primeiro is None and segundo is None
    if isinstance(primeiro, bool) or isinstance(segundo, bool):
        return isinstance(primeiro, bool) and isinstance(segundo, bool) and primeiro is segundo
    if isinstance(primeiro, int) and isinstance(segundo, int):
        return primeiro == segundo
    if isinstance(primeiro, float) and isinstance(segundo, float):
        return primeiro == segundo
    if isinstance(primeiro, str) and isinstance(segundo, str):
        return primeiro == segundo
    if isinstance(primeiro, datetime) and isinstance(segundo, datetime):
        return _normalizar_data(primeiro) == _normalizar_data(segundo)
    if isinstance(primeiro, list) and isinstance(segundo, list):
        return len(primeiro) == len(segundo) and all(
            _valores_iguais(a, b) for a, b in zip(primeiro, segundo, strict=True)
        )
    return False


def _campos_divergentes(tabela, existente, origem):
    divergentes = []
    for campo in tabela.campos:
        if not _valores_iguais(existente.get(campo), origem.get(campo)):
            divergentes.append(campo)
    return tuple(sorted(divergentes))


def _chave_unica_ativa(documento, campos):
    valores = tuple(documento.get(campo) for campo in campos)
    if any(valor is None for valor in valores):
        return None
    return valores


def _validar_valor(nome, campo, valor, regra):
    if "enum" in regra:
        if not isinstance(valor, str) or valor not in regra["enum"]:
            raise ValueError(f"Valor inválido em {nome}.{campo}.")
        return

    tipo = regra["bsonType"]
    if tipo == "string":
        limite = regra.get("maxLength")
        if not isinstance(valor, str) or (limite is not None and len(valor) > limite):
            raise ValueError(f"Texto inválido em {nome}.{campo}.")
        return

    if regra == DATA:
        if not isinstance(valor, datetime):
            raise ValueError(f"Data inválida em {nome}.{campo}.")
        data_utc = _normalizar_data(valor)
        if (data_utc.hour, data_utc.minute, data_utc.second, data_utc.microsecond) != (0, 0, 0, 0):
            raise ValueError(f"Data com horário inválido em {nome}.{campo}.")
        return

    if tipo == "double":
        if not isinstance(valor, float) or not math.isfinite(valor):
            raise ValueError(f"Número decimal inválido em {nome}.{campo}.")
        minimo = regra.get("minimum")
        if minimo is not None:
            if regra.get("exclusiveMinimum") and valor <= minimo:
                raise ValueError(f"Número decimal fora do limite em {nome}.{campo}.")
            if not regra.get("exclusiveMinimum") and valor < minimo:
                raise ValueError(f"Número decimal fora do limite em {nome}.{campo}.")
        maximo = regra.get("maximum")
        if maximo is not None and valor > maximo:
            raise ValueError(f"Número decimal fora do limite em {nome}.{campo}.")
        return

    if tipo == "array":
        if not isinstance(valor, list) or not all(item is None or isinstance(item, str) for item in valor):
            raise ValueError(f"Lista inválida em {nome}.{campo}.")
        return

    if not isinstance(valor, int) or isinstance(valor, bool):
        raise ValueError(f"Número inteiro inválido em {nome}.{campo}.")
    minimo = regra.get("minimum")
    maximo = regra.get("maximum")
    if (minimo is not None and valor < minimo) or (maximo is not None and valor > maximo):
        raise ValueError(f"Número inteiro fora do intervalo em {nome}.{campo}.")


def _validar_documento(nome, tabela, documento):
    if not isinstance(documento, dict):
        raise ValueError(f"Documento inválido na coleção {nome}.")

    desconhecidos = documento.keys() - tabela.campos.keys()
    if desconhecidos:
        raise ValueError(f"Campos desconhecidos em {nome}: {', '.join(sorted(desconhecidos))}.")

    for campo in tabela.nao_nulos:
        if campo not in documento or documento[campo] is None:
            raise ValueError(f"Campo obrigatório ausente ou nulo em {nome}.{campo}.")

    for campo, valor in documento.items():
        if valor is None:
            continue
        _validar_valor(nome, campo, valor, tabela.campos[campo])


def _indexar_documentos(nome, tabela, documentos, tipo_duplicidade, contadores):
    por_pk = {}
    por_unico = {campos: {} for campos in tabela.unicos}

    for documento in documentos:
        chave = tuple(documento.get(campo) for campo in tabela.chave)
        if any(valor is None for valor in chave):
            raise ValueError(f"Chave primária ausente ou nula em {nome}.")

        if chave in por_pk:
            chave_conflito = (nome, tipo_duplicidade, "pk", tabela.chave, ())
            contadores[chave_conflito] = contadores.get(chave_conflito, 0) + 1
            continue
        por_pk[chave] = documento

        for campos in tabela.unicos:
            valores = _chave_unica_ativa(documento, campos)
            if valores is None:
                continue
            if valores in por_unico[campos]:
                restricao = "uq_" + "_".join(campos)
                chave_conflito = (nome, tipo_duplicidade, restricao, campos, ())
                contadores[chave_conflito] = contadores.get(chave_conflito, 0) + 1
                continue
            por_unico[campos][valores] = chave

    return por_pk, por_unico


def _materializar_conflitos(contadores):
    itens = sorted(contadores.items(), key=lambda item: (item[0][0], item[0][1], item[0][2], item[0][4]))
    return [
        Conflito(
            colecao=colecao,
            tipo=tipo,
            restricao=restricao,
            campos=campos,
            quantidade=quantidade,
            campos_divergentes=divergentes,
        )
        for (colecao, tipo, restricao, campos, divergentes), quantidade in itens
    ]


def _validar_referencias_conjunto(dados):
    chaves_destino = {}
    total = 0

    for nome, tabela in TABELAS.items():
        for ref in tabela.referencias:
            destino = (ref.destino, ref.campos_destino)
            if destino not in chaves_destino:
                chaves_destino[destino] = {
                    tuple(doc.get(campo) for campo in ref.campos_destino)
                    for doc in dados[ref.destino]
                }

            for documento in dados[nome]:
                valores = tuple(documento.get(campo) for campo in ref.campos)
                if any(valor is None for valor in valores):
                    continue  # A FK composta usa MATCH SIMPLE, conforme o esquema da Parte 2.
                if valores not in chaves_destino[destino]:
                    campos = ", ".join(ref.campos)
                    raise ValueError(
                        f"Integridade referencial inválida: {nome}.{campos} referencia registro inexistente em {ref.destino}."
                    )
                total += 1

    return total


def _validar_estrutura_origem(originais):
    if not isinstance(originais, dict):
        raise ValueError("Os dados de origem devem ser um mapeamento por coleção.")

    ausentes = TABELAS.keys() - originais.keys()
    extras = originais.keys() - TABELAS.keys()
    if ausentes:
        raise ValueError(f"Coleções ausentes na origem: {', '.join(sorted(ausentes))}.")
    if extras:
        raise ValueError(f"Coleções desconhecidas na origem: {', '.join(sorted(extras))}.")

    contadores = {}
    indexados = {}
    for nome, tabela in TABELAS.items():
        documentos = originais[nome]
        if not isinstance(documentos, list):
            raise ValueError(f"A coleção {nome} na origem deve ser uma lista de documentos.")
        for documento in documentos:
            _validar_documento(nome, tabela, documento)
        indexados[nome] = _indexar_documentos(nome, tabela, documentos, "duplicado_origem", contadores)

    if contadores:
        raise ConflitoImportacao(_materializar_conflitos(contadores))

    return indexados


@contextmanager
def _bloqueio_importacao(banco):
    controle = banco[CONTROLE]
    try:
        controle.update_one(REGISTRO_CONTROLE, {"$setOnInsert": {"sequencias": {}}}, upsert=True)
    except DuplicateKeyError:
        pass

    token = str(ObjectId())
    estado = controle.find_one_and_update(
        {**REGISTRO_CONTROLE, "dono": {"$exists": False}},
        {"$set": {"dono": token}},
    )
    if estado is None:
        atual = controle.find_one(REGISTRO_CONTROLE, {"dono": 1})
        if atual is not None and "dono" in atual:
            raise ValueError(f"Banco ocupado pela operação {atual['dono']}.")
        raise ValueError("O banco acabou de ser liberado. Tente a operação novamente.")

    try:
        yield estado
    finally:
        controle.update_one(
            {**REGISTRO_CONTROLE, "dono": token, "plano": {"$exists": False}},
            {"$unset": {"dono": ""}},
        )


def _verificar_indices(banco):
    for nome, tabela in TABELAS.items():
        indices = banco[nome].index_information()

        pk = indices.get("pk")
        if not pk or not pk.get("unique") or [campo for campo, _ in pk["key"]] != list(tabela.chave):
            raise ValueError(f"Índice primário inválido na coleção {nome}.")

        for campos in tabela.unicos:
            nome_indice = "uq_" + "_".join(campos)
            indice = indices.get(nome_indice)
            filtro_esperado = {
                campo: {"$type": tabela.campos[campo]["bsonType"]}
                for campo in campos
                if campo not in tabela.nao_nulos
            }
            if (
                not indice
                or not indice.get("unique")
                or [campo for campo, _ in indice["key"]] != list(campos)
                or indice.get("partialFilterExpression", {}) != filtro_esperado
            ):
                raise ValueError(f"Índice único parcial inválido na coleção {nome} ({nome_indice}).")


def _verificar_estado_final(banco, originais, preservados_antes, sequencias_antes):
    colecoes_banco = set(banco.list_collection_names())
    ausentes = TABELAS.keys() - colecoes_banco
    if ausentes:
        raise ValueError(f"Coleções ausentes após a importação: {', '.join(sorted(ausentes))}.")

    _verificar_indices(banco)

    finais = {}
    contadores = {}
    for nome, tabela in TABELAS.items():
        if banco[nome].find_one({"$nor": [tabela.validador()]}, {"_id": 1}) is not None:
            raise ValueError(f"A coleção {nome} contém documentos incompatíveis com o validador após a importação.")

        documentos_completos = list(banco[nome].find({}))
        sem_id = [{k: v for k, v in doc.items() if k != "_id"} for doc in documentos_completos]
        finais[nome] = sem_id
        por_pk, _ = _indexar_documentos(nome, tabela, sem_id, "duplicado_destino", contadores)

        ids_finais = {
            tuple(doc.get(campo) for campo in tabela.chave): doc["_id"]
            for doc in documentos_completos
        }
        for chave, (id_antigo, doc_antigo) in preservados_antes[nome].items():
            if chave not in por_pk or ids_finais.get(chave) != id_antigo or _campos_divergentes(tabela, por_pk[chave], doc_antigo):
                raise ValueError(f"Documento preexistente alterado ou perdido na coleção {nome}.")

        for doc_origem in originais[nome]:
            chave = tuple(doc_origem.get(campo) for campo in tabela.chave)
            if chave not in por_pk or _campos_divergentes(tabela, por_pk[chave], doc_origem):
                raise ValueError(f"Documento da origem ausente ou divergente após a importação em {nome}.")

    if contadores:
        raise ConflitoImportacao(_materializar_conflitos(contadores))

    referencias = _validar_referencias_conjunto(finais)

    estado_controle = banco[CONTROLE].find_one(REGISTRO_CONTROLE, {"sequencias": 1}) or {}
    sequencias_finais = dict(estado_controle.get("sequencias", {}))
    for nome, tabela in TABELAS.items():
        if not tabela.sequencia:
            continue
        anterior = sequencias_antes.get(nome, 0)
        atual = sequencias_finais.get(nome, 0)
        maior = max((doc[tabela.sequencia] for doc in finais[nome]), default=0)
        if atual < anterior or atual < maior:
            raise ValueError(f"Contador de sequência inconsistente na coleção {nome}.")

    return referencias, sequencias_finais


def _planejar_importacao(banco, originais, origem_indexada):
    colecoes_existentes = set(banco.list_collection_names())
    conflitos = {}
    novos = {}
    ja_existentes = {}
    existentes_antes = {}
    preservados_antes = {}
    conjunto_final = {}

    for nome, tabela in TABELAS.items():
        if nome in colecoes_existentes:
            if banco[nome].find_one({"$nor": [tabela.validador()]}, {"_id": 1}) is not None:
                raise ValueError(f"A coleção {nome} contém documentos incompatíveis com o esquema.")
            atuais_completos = list(banco[nome].find({}))
        else:
            atuais_completos = []

        atuais_sem_id = [{k: v for k, v in doc.items() if k != "_id"} for doc in atuais_completos]
        por_pk_atual, por_unico_atual = _indexar_documentos(
            nome, tabela, atuais_sem_id, "duplicado_destino", conflitos
        )
        preservados_antes[nome] = {
            tuple(doc.get(campo) for campo in tabela.chave): (
                doc["_id"],
                {k: v for k, v in doc.items() if k != "_id"},
            )
            for doc in atuais_completos
        }

        existentes_antes[nome] = len(atuais_completos)
        por_pk_origem, _ = origem_indexada[nome]
        novos[nome] = []
        ja_existentes[nome] = 0

        for chave, doc_origem in por_pk_origem.items():
            conflito_unico = False
            for campos in tabela.unicos:
                valores = _chave_unica_ativa(doc_origem, campos)
                if valores is not None:
                    dono_unico = por_unico_atual[campos].get(valores)
                    if dono_unico is not None and dono_unico != chave:
                        restricao = "uq_" + "_".join(campos)
                        chave_conflito = (nome, "unico", restricao, campos, ())
                        conflitos[chave_conflito] = conflitos.get(chave_conflito, 0) + 1
                        conflito_unico = True

            if chave in por_pk_atual:
                divergentes = _campos_divergentes(tabela, por_pk_atual[chave], doc_origem)
                if divergentes:
                    chave_conflito = (nome, "pk", "pk", tabela.chave, divergentes)
                    conflitos[chave_conflito] = conflitos.get(chave_conflito, 0) + 1
                elif not conflito_unico:
                    ja_existentes[nome] += 1
                continue

            if not conflito_unico:
                novos[nome].append((chave, doc_origem))

        conjunto_final[nome] = atuais_sem_id + [doc for _, doc in novos[nome]]

    if conflitos:
        raise ConflitoImportacao(_materializar_conflitos(conflitos))

    referencias = _validar_referencias_conjunto(conjunto_final)
    return (
        novos,
        ja_existentes,
        existentes_antes,
        preservados_antes,
        conjunto_final,
        referencias,
    )


def _maiores_sequencias(conjunto_final):
    maiores = {}
    for nome, tabela in TABELAS.items():
        if not tabela.sequencia:
            continue
        maior = max((doc[tabela.sequencia] for doc in conjunto_final[nome]), default=0)
        if maior > 0:
            maiores[nome] = maior
    return maiores


def _montar_resultado_importacao(originais, existentes_antes, ja_existentes, inseridos, referencias, sequencias):
    resultados = {}
    for nome in TABELAS:
        antes = existentes_antes[nome]
        existentes_iguais = ja_existentes[nome]
        qtd_inseridos = inseridos[nome]
        resultados[nome] = ResultadoColecao(
            colecao=nome,
            origem=len(originais[nome]),
            existentes_antes=antes,
            inseridos=qtd_inseridos,
            ja_existentes=existentes_iguais,
            preservados_extras=antes - existentes_iguais,
            total_final=antes + qtd_inseridos,
        )

    return ResultadoImportacao(
        colecoes=resultados,
        referencias_validadas=referencias,
        sequencias=sequencias,
    )


def importar_dump(banco, originais, *, somente_leitura=False):
    # tz_aware evita falsas divergências entre datas UTC do dump e datas lidas do MongoDB.
    opcoes = {"codec_options": CodecOptions(tz_aware=True)}
    if not somente_leitura:
        opcoes["write_concern"] = DURAVEL
    banco = banco.with_options(**opcoes)
    origem_indexada = _validar_estrutura_origem(originais)

    if somente_leitura:
        novos, ja_existentes, existentes_antes, _, conjunto_final, referencias = _planejar_importacao(
            banco, originais, origem_indexada
        )
        estado_controle = banco[CONTROLE].find_one(REGISTRO_CONTROLE, {"sequencias": 1}) or {}
        sequencias_previstas = dict(estado_controle.get("sequencias", {}))
        for nome, maior in _maiores_sequencias(conjunto_final).items():
            sequencias_previstas[nome] = max(sequencias_previstas.get(nome, 0), maior)
        previstos = {nome: len(docs) for nome, docs in novos.items()}
        return _montar_resultado_importacao(
            originais, existentes_antes, ja_existentes, previstos, referencias, sequencias_previstas
        )

    with _bloqueio_importacao(banco) as estado_inicial:
        novos, ja_existentes, existentes_antes, preservados_antes, conjunto_final, _ = _planejar_importacao(
            banco, originais, origem_indexada
        )

        try:
            inicializar(banco)
        except DuplicateKeyError:
            raise ValueError("Conflito de unicidade ao criar índices do esquema.") from None

        # Em MongoDB standalone não há transação multi-coleção; a validação prévia
        # evita escritas em conflitos e o upsert com $setOnInsert torna a retomada idempotente.
        inseridos = {}
        for nome, tabela in TABELAS.items():
            operacoes = [
                UpdateOne(igualdade(tabela.chave, chave), {"$setOnInsert": doc}, upsert=True)
                for chave, doc in novos[nome]
            ]
            if not operacoes:
                inseridos[nome] = 0
                continue
            try:
                inseridos[nome] = banco[nome].bulk_write(operacoes).upserted_count
            except (BulkWriteError, DuplicateKeyError):
                raise ValueError(
                    f"Conflito de gravação na coleção {nome} durante a importação."
                ) from None

        sequencias_antes = dict(estado_inicial.get("sequencias", {}))
        ajustes_max = {
            f"sequencias.{nome}": maior
            for nome, maior in _maiores_sequencias(conjunto_final).items()
        }

        if ajustes_max:
            # $max garante ajuste monotônico sem reduzir contadores já maiores no banco.
            banco[CONTROLE].find_one_and_update(
                REGISTRO_CONTROLE,
                {"$max": ajustes_max},
                return_document=ReturnDocument.AFTER,
            )

        referencias, sequencias_finais = _verificar_estado_final(
            banco, originais, preservados_antes, sequencias_antes
        )

    return _montar_resultado_importacao(
        originais, existentes_antes, ja_existentes, inseridos, referencias, sequencias_finais
    )
