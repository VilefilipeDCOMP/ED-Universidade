# Integração de dados (Parte 3)

## Objetivo

O projeto usa o Apache Hop para carregar os CSVs da UFS e os dados do PostgreSQL e do MongoDB em um Data Warehouse (DW) PostgreSQL.

## Configuração e execução

Use Docker Compose, `psql` e Apache Hop 2.20.0 com Java compatível. Execute os comandos em `integracao/`.

1. Coloque `POSTGRES_PASSWORD=<senha_postgres_local>` no `.env`. Se o banco já existe, use a senha atual.

```bash
docker compose up -d --wait postgres mongodb
```

2. Na primeira instalação, crie o DW e o usuário `etl_user`. Rode o dump só em um banco transacional vazio, pois ele recria o schema `universidade`.

```bash
psql -h 127.0.0.1 -p 5433 -U postgres -d postgres -c "CREATE DATABASE universidade_dw;"
psql -h 127.0.0.1 -p 5433 -U postgres -d postgres -c "CREATE ROLE etl_user LOGIN PASSWORD '<senha_etl>';"

psql -h 127.0.0.1 -p 5433 -U postgres -d universidade -f sql/universidade-dump-engdados.sql
psql -h 127.0.0.1 -p 5433 -U postgres -d universidade_dw -v ON_ERROR_STOP=1 -f sql/create_dw.sql

psql -h 127.0.0.1 -p 5433 -U postgres -d universidade -v ON_ERROR_STOP=1 -f sql/grant_oltp.sql
psql -h 127.0.0.1 -p 5433 -U postgres -d universidade_dw -v ON_ERROR_STOP=1 -f sql/grant_dw.sql
```

3. Para preparar o MongoDB de teste, rode os comandos abaixo em um ambiente virtual Python. O importador serve para os testes locais. Durante o ETL, o Hop lê os dados direto do MongoDB.

```bash
python -m pip install -r ../crud_mongodb_aws/requirements.txt
python -B importar_mongodb.py
python -B importar_mongodb.py --validar
```

4. No primeiro uso, copie a configuração de exemplo.

```bash
cp config/local.example.json config/local.json
```

Preencha `OLTP_*` e `DW_*` com o usuário `etl_user`, a senha escolhida e o endereço `127.0.0.1:5433`. Use os bancos `universidade` e `universidade_dw`, respectivamente. O exemplo já aponta o MongoDB para `127.0.0.1:27017`, banco `universidade`. Mantenha `.env` e `config/local.json` fora do Git.

Instale o plugin `hop-tech-mongodb` pelo Marketplace e reinicie o Hop. Registre `integracao/` como projeto e associe o ambiente a `config/local.json`. Abra [integracao_principal.hwf](workflows/integracao_principal.hwf) e execute com a configuração `local` (F9).

## Regras de integração

- Os CSVs fornecem as turmas de graduação de 2020 a 2026. A carga ignora turmas canceladas ou excluídas.
- O DW conta a turma uma vez quando os dois bancos têm a mesma disciplina, número, ano e semestre. Se os valores diferem, usa os do PostgreSQL. A visão `stg.divergencia_turma_mongodb` mostra os valores das duas fontes.
- A carga inclui turmas que só aparecem em uma fonte. Apenas alunos com nota entram na média e nas contagens de aprovados e reprovados. A nota mínima para aprovação é 5.
