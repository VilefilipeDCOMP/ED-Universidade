import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from bson.codec_options import CodecOptions
from pymongo import MongoClient, UpdateOne
from pymongo.errors import PyMongoError


INTEGRACAO = Path(__file__).resolve().parent
sys.path.insert(0, str(INTEGRACAO.parent / "crud_mongodb_aws"))

from mongodb.esquema import DATA, DURAVEL, TABELAS, inicializar


def ler_dump_original():
    consultas = []
    for nome, tabela in TABELAS.items():
        campos = ", ".join(
            f"{campo}::double precision AS {campo}" if regra["bsonType"] == "double" else campo
            for campo, regra in tabela.campos.items()
        )
        consultas.append(
            f"'{nome}', (SELECT COALESCE(json_agg(linha), '[]'::json) "
            f"FROM (SELECT {campos} FROM universidade.{nome}) AS linha)"
        )

    dump = (INTEGRACAO / "sql" / "universidade-dump-engdados.sql").read_text(encoding="utf-8")
    sql = (
        f"CREATE SCHEMA universidade;\n{dump}\n"
        f"SELECT json_build_object({', '.join(consultas)});"
    )
    comando = [
        "docker", "run", "--rm", "-i", "--network", "none", "--user", "postgres",
        "--tmpfs", "/var/lib/postgresql/data", "postgres:17", "sh", "-euc",
        """
        PGDATA=$(mktemp -d)
        initdb -D "$PGDATA" --no-locale --encoding=UTF8 --auth=trust >/dev/null
        pg_ctl -D "$PGDATA" -l "$PGDATA/postgres.log" \
          -o "-c listen_addresses= -k $PGDATA" -w start >/dev/null
        psql -h "$PGDATA" -d postgres -XqAt -v ON_ERROR_STOP=1 --single-transaction -f -
        pg_ctl -D "$PGDATA" -m fast -w stop >/dev/null
        """,
    ]
    resultado = subprocess.run(comando, input=sql, encoding="utf-8", capture_output=True)
    if resultado.returncode:
        raise ValueError(f"Falha ao ler o dump no PostgreSQL temporário (código {resultado.returncode}).")

    dados = json.loads(resultado.stdout)
    for nome, tabela in TABELAS.items():
        datas = [campo for campo, regra in tabela.campos.items() if regra == DATA]
        reais = [campo for campo, regra in tabela.campos.items() if regra["bsonType"] == "double"]
        for documento in dados[nome]:
            for campo in datas:
                if documento[campo] is not None:
                    documento[campo] = datetime.fromisoformat(documento[campo]).replace(tzinfo=timezone.utc)
            for campo in reais:
                if documento[campo] is not None:
                    documento[campo] = float(documento[campo])

    return dados

def por_chave(nome, documentos):
    por_identificador = {}
    for documento in documentos:
        chave = tuple(documento.get(campo) for campo in TABELAS[nome].chave)
        if chave in por_identificador:
            raise ValueError(f"{nome}: chave duplicada.")
        por_identificador[chave] = documento
    return por_identificador

def validar_referencias(dados):
    chaves = {}
    total = 0
    for nome, tabela in TABELAS.items():
        for referencia in tabela.referencias:
            destino = (referencia.destino, referencia.campos_destino)
            if destino not in chaves:
                chaves[destino] = {
                    tuple(documento[campo] for campo in referencia.campos_destino)
                    for documento in dados[referencia.destino]
                }
            for documento in dados[nome]:
                valores = tuple(documento.get(campo) for campo in referencia.campos)
                if None in valores:
                    continue
                if valores not in chaves[destino]:
                    raise ValueError(f"{nome}: referência inválida para {referencia.destino}.")
                total += 1
    return total

def comparar(banco, originais, *, aceitar_faltantes=False):
    if not aceitar_faltantes:
        ausentes = TABELAS.keys() - set(banco.list_collection_names())
        if ausentes:
            raise ValueError(f"Coleções ausentes no MongoDB: {', '.join(sorted(ausentes))}.")

    dados = {}
    for nome, tabela in TABELAS.items():
        dados[nome] = list(banco[nome].find({}, {"_id": 0}))
        esperados = por_chave(nome, originais[nome])
        atuais = por_chave(nome, dados[nome])
        if any(esperados.get(chave) != documento for chave, documento in atuais.items()):
            raise ValueError(f"{nome}: há documentos extras ou divergentes em relação ao dump.")
        if not aceitar_faltantes and atuais.keys() != esperados.keys():
            raise ValueError(f"{nome}: documentos ausentes ({len(atuais)} de {len(esperados)}).")
        if banco[nome].find_one({"$nor": [tabela.validador()]}, {"_id": 1}) is not None:
            raise ValueError(f"{nome}: há documentos incompatíveis com o validador da Parte 2.")
    return dados

def importar(banco, originais):
    validar_referencias(originais)
    comparar(banco, originais, aceitar_faltantes=True)
    inicializar(banco)

    inseridos = 0
    for nome, documentos in originais.items():
        operacoes = [
            UpdateOne(dict(zip(TABELAS[nome].chave, chave)), {"$setOnInsert": documento}, upsert=True)
            for chave, documento in por_chave(nome, documentos).items()
        ]
        if operacoes:
            inseridos += banco[nome].bulk_write(operacoes).upserted_count
    print(f"Documentos inseridos: {inseridos}.")

def main():
    parser = argparse.ArgumentParser(description="Importa e confere o dump original no MongoDB local.")
    parser.add_argument("--validar", action="store_true", help="compara com o dump sem inserir documentos")
    args = parser.parse_args()

    try:
        with MongoClient("127.0.0.1", 27017, serverSelectionTimeoutMS=5000) as cliente:
            cliente.admin.command("ping")
            banco = cliente.get_database(
                "universidade", codec_options=CodecOptions(tz_aware=True), write_concern=DURAVEL
            )
            originais = ler_dump_original()
            if not args.validar:
                importar(banco, originais)
            documentos = comparar(banco, originais)
            referencias = validar_referencias(documentos)
    except PyMongoError as erro:
        parser.exit(1, f"Falha no MongoDB local ({type(erro).__name__}).\n")
    except (OSError, ValueError) as erro:
        parser.exit(1, f"{erro}\n")

    for nome, linhas in documentos.items():
        print(f"{nome}: PostgreSQL={len(originais[nome])}, MongoDB={len(linhas)}")
    total = sum(map(len, documentos.values()))
    print(f"Validados {total} documentos e {referencias} referências em {len(TABELAS)} coleções.")


if __name__ == "__main__":
    main()
