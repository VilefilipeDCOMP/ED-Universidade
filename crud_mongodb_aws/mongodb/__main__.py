from argparse import ArgumentParser
from datetime import date, datetime, time, timezone
from getpass import getpass
import json
import math
import os
from pathlib import Path
import shutil
import sys
from urllib.parse import quote

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import (
    ConnectionFailure,
    DuplicateKeyError,
    OperationFailure,
    PyMongoError,
    ServerSelectionTimeoutError,
)

from .esquema import TABELAS, inicializar
from .importacao import importar_dump, ler_dump_original
from .repositorio import Universidade


MENU = {
    "1": ("usuario", "Usuários"),
    "2": ("estudante", "Estudantes"),
    "3": ("vinculo", "Vínculos"),
    "4": ("curso", "Cursos"),
}
OMITIR = object()


class Cancelado(Exception):
    """Sinaliza o cancelamento voluntário de um formulário pelo usuário."""


if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (OSError, ValueError):
        pass


def largura_terminal(padrao=92, minimo=60, maximo=120):
    colunas = shutil.get_terminal_size((padrao, 24)).columns
    return max(minimo, min(maximo, colunas))


def descrever_regra(regra):
    if "enum" in regra:
        return "opção"
    tipo = regra["bsonType"]
    if tipo == "string":
        limite = regra.get("maxLength")
        return f"até {limite} caract." if limite else "texto"
    if tipo == "date":
        return "AAAA-MM-DD"
    if tipo == "array":
        return "itens separados por vírgula"
    if tipo == "double":
        if regra.get("exclusiveMinimum") and "minimum" in regra:
            return f"decimal > {regra['minimum']}"
        return "decimal"
    minimo = regra.get("minimum")
    maximo = regra.get("maximum")
    if minimo == -(10**13 - 1) and maximo == 10**13 - 1:
        return "até 13 dígitos"
    if minimo is not None and maximo is not None and maximo - minimo <= 1000:
        return f"{minimo} a {maximo}"
    return "inteiro"


def formatar_valor(campo, valor, *, texto_nulo="—"):
    if valor is None:
        return texto_nulo
    if campo == "senha":
        return "••••••••" if valor else texto_nulo
    if isinstance(valor, datetime):
        if valor.tzinfo is not None:
            valor = valor.astimezone(timezone.utc)
        return valor.strftime("%Y-%m-%d")
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, list):
        if not valor:
            return "[]"
        return ", ".join("NULO" if item is None else str(item) for item in valor)
    return str(valor)


def truncar(texto, limite):
    texto = str(texto)
    if len(texto) <= limite:
        return texto
    if limite <= 1:
        return texto[:limite]
    return texto[: limite - 1] + "…"


def mostrar_registro(nome, documento):
    campos = list(TABELAS[nome].campos.keys())
    largura_campo = max(len(c) for c in campos)
    print()
    for campo in campos:
        valor = formatar_valor(campo, documento.get(campo))
        print(f"  {campo.ljust(largura_campo)} : {valor}")


def mostrar_lista(nome, documentos):
    if not documentos:
        print("\nNenhum registro encontrado.")
        return

    colunas = [c for c in TABELAS[nome].campos if c != "senha"]
    linhas = [[formatar_valor(c, doc.get(c)) for c in colunas] for doc in documentos]

    num_cols = len(colunas)
    orcamento = max(num_cols * 6, largura_terminal() - (3 * num_cols + 1))
    larguras = [
        max(len(col), max(len(str(linha[i])) for linha in linhas))
        for i, col in enumerate(colunas)
    ]
    while sum(larguras) > orcamento:
        idx_maior = max(range(num_cols), key=lambda i: larguras[i])
        if larguras[idx_maior] <= 6:
            break
        larguras[idx_maior] -= 1

    separador = "+-" + "-+-".join("-" * w for w in larguras) + "-+"
    cabecalho = "| " + " | ".join(truncar(col, larguras[i]).ljust(larguras[i]) for i, col in enumerate(colunas)) + " |"

    print()
    print(separador)
    print(cabecalho)
    print(separador)
    for linha in linhas:
        corpo = "| " + " | ".join(truncar(v, larguras[i]).ljust(larguras[i]) for i, v in enumerate(linha)) + " |"
        print(corpo)
    print(separador)
    print(f"Total: {len(documentos)} registro(s).")


def converter_entrada(campo, valor, regra):
    if "enum" in regra:
        opcoes = regra["enum"]
        if valor.isdigit():
            indice = int(valor) - 1
            if 0 <= indice < len(opcoes):
                return opcoes[indice]
        for opcao in opcoes:
            if valor.casefold() == opcao.casefold():
                return opcao
        lista = ", ".join(f"{i + 1}={op}" for i, op in enumerate(opcoes))
        raise ValueError(f"Valor inválido para '{campo}'. Escolha: {lista}.")

    tipo = regra["bsonType"]
    if tipo == "string":
        texto = "" if valor == '""' else valor
        limite = regra.get("maxLength")
        if limite is not None and len(texto) > limite:
            raise ValueError(f"'{campo}' aceita no máximo {limite} caractere(s) (informado: {len(texto)}).")
        return texto

    if tipo == "date":
        try:
            data_lida = date.fromisoformat(valor)
        except ValueError as erro:
            raise ValueError(f"Data inválida em '{campo}'. Use AAAA-MM-DD (ex.: 2002-08-15).") from erro
        return datetime.combine(data_lida, time.min, timezone.utc)

    if tipo == "array":
        if valor.startswith("["):
            try:
                lista = json.loads(valor)
            except json.JSONDecodeError as erro:
                raise ValueError(f"JSON inválido em '{campo}'. Exemplo: [\"contato@exemplo.com\"].") from erro
            if not isinstance(lista, list) or not all(item is None or isinstance(item, str) for item in lista):
                raise ValueError(f"'{campo}' deve ser uma lista de textos.")
            return lista
        return [item.strip() for item in valor.split(",") if item.strip()]

    if tipo == "double":
        try:
            numero = float(valor.replace(",", "."))
        except ValueError as erro:
            raise ValueError(f"'{campo}' exige um número decimal válido (ex.: 1500.50).") from erro
        if not math.isfinite(numero):
            raise ValueError(f"'{campo}' exige um número finito.")
        minimo = regra.get("minimum")
        if minimo is not None:
            if regra.get("exclusiveMinimum") and numero <= minimo:
                raise ValueError(f"'{campo}' deve ser maior que {minimo}.")
            if not regra.get("exclusiveMinimum") and numero < minimo:
                raise ValueError(f"'{campo}' deve ser no mínimo {minimo}.")
        maximo = regra.get("maximum")
        if maximo is not None and numero > maximo:
            raise ValueError(f"'{campo}' deve ser no máximo {maximo}.")
        return numero

    try:
        inteiro = int(valor)
    except ValueError as erro:
        raise ValueError(f"'{campo}' exige um número inteiro válido.") from erro
    minimo = regra.get("minimum")
    maximo = regra.get("maximum")
    if (minimo is not None and inteiro < minimo) or (maximo is not None and inteiro > maximo):
        if minimo == -(10**13 - 1) and maximo == 10**13 - 1:
            raise ValueError(f"'{campo}' deve ter no máximo 13 dígitos.")
        raise ValueError(f"'{campo}' fora do intervalo permitido ({minimo} a {maximo}).")
    return inteiro


def ler_valor(campo, regra, *, obrigatorio=False, permite_nulo=True, dica=""):
    opcoes_enum = regra.get("enum")
    while True:
        if opcoes_enum:
            opcoes_fmt = " | ".join(f"{i + 1}={op}" for i, op in enumerate(opcoes_enum))
            print(f"  Opções ({campo}): {opcoes_fmt}")
        rotulo = f"  {campo} ({descrever_regra(regra)}){dica}: "
        valor = (getpass(rotulo) if campo == "senha" else input(rotulo)).strip()

        if valor.lower() == ":cancelar":
            raise Cancelado()
        if valor == "":
            if obrigatorio:
                print(f"  O campo '{campo}' é obrigatório.")
                continue
            return OMITIR
        if valor.lower() == ":nulo":
            if not permite_nulo:
                print(f"  O campo '{campo}' não aceita valor nulo.")
                continue
            return None
        try:
            return converter_entrada(campo, valor, regra)
        except ValueError as erro:
            print(f"  Erro: {erro}")


def ler_chave(tabela):
    valores = []
    for campo in tabela.chave:
        valor = ler_valor(
            campo,
            tabela.campos[campo],
            obrigatorio=True,
            permite_nulo=False,
        )
        valores.append(valor)
    return tuple(valores)


def ler_dados(tabela, atual=None):
    atualizar = atual is not None
    print("  (Enter " + ("mantém atual" if atualizar else "omite opcional / gera ID")
          + " | :nulo = NULL | :cancelar = voltar)")
    dados = {}
    for campo, regra in tabela.campos.items():
        nao_nulo = campo in tabela.nao_nulos
        eh_seq = campo == tabela.sequencia
        obrigatorio = False
        if atualizar:
            atual_fmt = formatar_valor(campo, atual.get(campo), texto_nulo="NULO")
            dica = f" [atual: {atual_fmt}]"
        elif eh_seq:
            dica = " [Enter gera ID]"
        elif nao_nulo:
            obrigatorio = True
            dica = " [obrigatório]"
        else:
            dica = ""

        valor = ler_valor(
            campo,
            regra,
            obrigatorio=obrigatorio,
            permite_nulo=not nao_nulo,
            dica=dica,
        )
        if valor is not OMITIR and (not atualizar or atual.get(campo) != valor):
            dados[campo] = valor
    return dados


def erro_amigavel(erro):
    if isinstance(erro, DuplicateKeyError):
        detalhes = getattr(erro, "details", None) or {}
        chave_dup = detalhes.get("keyValue")
        if chave_dup:
            pares = ", ".join(f"{k}={v!r}" for k, v in chave_dup.items())
            return f"Conflito de unicidade: já existe um registro com {pares}."
        return "Já existe um registro com a mesma chave primária ou chave única."
    if isinstance(erro, (ServerSelectionTimeoutError, ConnectionFailure)):
        return (
            "Não foi possível conectar ao MongoDB. Verifique a configuração no .env, "
            "a conexão de rede e a porta 27017 no Security Group da AWS."
        )
    if isinstance(erro, OperationFailure):
        if erro.code == 13:
            return "A conta do MongoDB não tem permissão para esta operação no banco indicado pela URI."
        if erro.code == 121:
            return "Documento inválido ($jsonSchema). Confira tipos, limites e campos obrigatórios."
    if isinstance(erro, PyMongoError):
        codigo = getattr(erro, "code", None)
        return f"Falha no MongoDB ({type(erro).__name__}{f', código {codigo}' if codigo else ''})."
    texto = str(erro)
    if texto.startswith("Banco ocupado pela operação "):
        token = texto.removeprefix("Banco ocupado pela operação ").rstrip(".")
        return f"{texto} Para recuperar uma operação interrompida: python -m mongodb --recuperar {token}"
    return texto


def menu_entidade(repo, nome, titulo):
    tabela = TABELAS[nome]
    while True:
        print(f"\n--- {titulo} ---")
        print("1 - Criar")
        print("2 - Consultar")
        print("3 - Listar")
        print("4 - Atualizar")
        print("5 - Excluir")
        print("0 - Voltar")

        opcao = input("Opção: ").strip()
        try:
            if opcao == "0":
                return
            if opcao == "1":
                criado = repo.criar(nome, ler_dados(tabela))
                mostrar_registro(nome, criado)
                print("\nRegistro criado com sucesso.")
            elif opcao == "2":
                encontrado = repo.consultar(nome, ler_chave(tabela))
                mostrar_registro(nome, encontrado)
            elif opcao == "3":
                mostrar_lista(nome, repo.listar(nome))
            elif opcao == "4":
                chave = ler_chave(tabela)
                atual = repo.consultar(nome, chave)
                mostrar_registro(nome, atual)
                alteracoes = ler_dados(tabela, atual=atual)
                if not alteracoes:
                    print("\nNenhuma alteração informada.")
                else:
                    atualizado = repo.atualizar(nome, chave, alteracoes)
                    mostrar_registro(nome, atualizado)
                    print("\nRegistro atualizado com sucesso.")
            elif opcao == "5":
                chave = ler_chave(tabela)
                atual = repo.consultar(nome, chave)
                mostrar_registro(nome, atual)
                if input("\nConfirma a exclusão? [s/N]: ").strip().lower() == "s":
                    repo.excluir(nome, chave)
                    print("Registro excluído com sucesso.")
                else:
                    print("Exclusão cancelada.")
            else:
                print("Opção inválida.")
        except Cancelado:
            print("Operação cancelada.")
        except (ValueError, PyMongoError) as erro:
            print(f"\nErro: {erro_amigavel(erro)}")


def menu(repo):
    while True:
        print("\nSistema Universidade")
        for codigo, (_, titulo) in MENU.items():
            print(f"{codigo} - {titulo}")
        print("0 - Sair")

        opcao = input("Opção: ").strip()
        if opcao == "0":
            return
        if opcao in MENU:
            colecao, titulo = MENU[opcao]
            menu_entidade(repo, colecao, titulo)
        else:
            print("Opção inválida.")


def mostrar_resumo_importacao(resultado, *, somente_leitura=False):
    for nome, resumo in resultado.colecoes.items():
        if somente_leitura:
            print(
                f"{nome}: origem={resumo.origem}, a_inserir={resumo.inseridos}, "
                f"ja_existentes={resumo.ja_existentes}, preservados={resumo.preservados_extras}, "
                f"total_previsto={resumo.total_final}"
            )
        else:
            print(
                f"{nome}: origem={resumo.origem}, inseridos={resumo.inseridos}, "
                f"ja_existentes={resumo.ja_existentes}, preservados={resumo.preservados_extras}, "
                f"total={resumo.total_final}"
            )
    total_inseridos = sum(r.inseridos for r in resultado.colecoes.values())
    total_documentos = sum(r.total_final for r in resultado.colecoes.values())
    if somente_leitura:
        print(
            f"Verificação somente leitura concluída (nenhum documento alterado): "
            f"{total_inseridos} a inserir, {total_documentos} documento(s) previstos "
            f"e {resultado.referencias_validadas} referência(s) validada(s) em {len(resultado.colecoes)} coleções."
        )
    else:
        print(
            f"Importação concluída: {total_inseridos} inserido(s), {total_documentos} documento(s) "
            f"e {resultado.referencias_validadas} referência(s) validada(s) em {len(resultado.colecoes)} coleções."
        )
    if resultado.sequencias:
        contadores = ", ".join(f"{nome}={valor}" for nome, valor in sorted(resultado.sequencias.items()))
        rotulo = "Contadores previstos" if somente_leitura else "Contadores"
        print(f"{rotulo}: {contadores}")


def uri_mongodb():
    pasta_crud = Path(__file__).resolve().parents[1]
    load_dotenv(pasta_crud.parent / ".env")
    host = os.environ.get("MONGO_HOST", "").strip()
    porta = os.environ.get("MONGO_PORT", "").strip()
    usuario = os.environ.get("MONGO_USER", "")
    senha = os.environ.get("MONGO_PASSWORD", "")
    banco = os.environ.get("MONGO_DATABASE", "").strip()
    autenticacao = os.environ.get("MONGO_AUTH_SOURCE", "").strip()

    if not any((host, porta, usuario, senha, banco, autenticacao)):
        if not os.environ.get("MONGODB_URI"):
            load_dotenv(pasta_crud / ".env")
        uri = os.environ.get("MONGODB_URI")
        if not uri:
            raise ValueError("Configure MONGO_HOST e MONGO_DATABASE no .env da raiz ou defina MONGODB_URI.")
        return uri

    if not host or not banco:
        raise ValueError("Informe MONGO_HOST e MONGO_DATABASE ao usar as variáveis MONGO_*.")
    porta = porta or "27017"
    if not porta.isascii() or not porta.isdecimal() or len(porta) > 5 or not 1 <= int(porta) <= 65535:
        raise ValueError("MONGO_PORT deve ser uma porta entre 1 e 65535.")
    if bool(usuario) != bool(senha):
        raise ValueError("Informe MONGO_USER e MONGO_PASSWORD juntos.")

    autoridade = f"{host}:{porta}"
    if usuario:
        autoridade = f"{quote(usuario, safe='')}:{quote(senha, safe='')}@{autoridade}"
    uri = f"mongodb://{autoridade}/{quote(banco, safe='')}"
    if autenticacao:
        uri += f"?authSource={quote(autenticacao, safe='')}"
    return uri


def main():
    parser = ArgumentParser(description="Projeto lógico da universidade no MongoDB")
    comandos = parser.add_mutually_exclusive_group()
    comandos.add_argument("--inicializar", action="store_true", help="cria coleções, validadores e índices")
    comandos.add_argument("--importar-dump", action="store_true", help="importa o dump original preservando registros existentes")
    comandos.add_argument("--recuperar", metavar="TOKEN", help="retoma uma operação interrompida")
    parser.add_argument(
        "--somente-leitura",
        action="store_true",
        help="valida a importação do dump sem gravar nem alterar nada no banco",
    )
    args = parser.parse_args()

    if args.somente_leitura and not args.importar_dump:
        parser.error("--somente-leitura só pode ser usado junto com --importar-dump.")

    try:
        uri = uri_mongodb()
    except ValueError as erro:
        parser.error(str(erro))
    try:
        with MongoClient(uri, serverSelectionTimeoutMS=6000, tz_aware=True) as cliente:
            banco = cliente.get_default_database()
            banco.command("ping")
            if args.inicializar:
                inicializar(banco)
                print(f"Banco {banco.name} inicializado com {len(TABELAS)} coleções do esquema.")
            elif args.importar_dump:
                originais = ler_dump_original()
                resultado = importar_dump(banco, originais, somente_leitura=args.somente_leitura)
                mostrar_resumo_importacao(resultado, somente_leitura=args.somente_leitura)
            elif args.recuperar:
                Universidade(banco).recuperar(args.recuperar)
                print("Operação recuperada.")
            else:
                menu(Universidade(banco))
    except (EOFError, KeyboardInterrupt):
        print()
        return 0
    except (ValueError, PyMongoError) as erro:
        print(f"Erro: {erro_amigavel(erro)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
