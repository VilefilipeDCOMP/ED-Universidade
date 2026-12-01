import os
import psycopg2
from dotenv import load_dotenv

load_dotenv()


def conectar():
    try:
        conn = psycopg2.connect(
            host=os.getenv("DB_HOST"),
            port=os.getenv("DB_PORT"),
            database=os.getenv("DB_NAME"),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),
            sslmode="require"
        )

        print("Conexão com PostgreSQL realizada com sucesso!")
        return conn

    except Exception as erro:
        print("Erro ao conectar ao PostgreSQL:", erro)
        return None
