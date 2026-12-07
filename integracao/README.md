# Integração de dados (Parte 3)

## Objetivo

O projeto usa o Apache Hop para carregar os CSVs da UFS e os dados do PostgreSQL e do MongoDB em um Data Warehouse (DW) PostgreSQL.

O workflow tem 20 pipelines e foi executado por completo na AWS em **6 minutos e 57 segundos**.

## Configuração e execução

Use `psql` e Apache Hop 2.20.0 com Java compatível. Execute os comandos em `integracao/`. Os passos 1 a 3 usam Docker Compose e servem para preparar o ambiente local.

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

4. Crie um arquivo de configuração do Hop para cada ambiente que for usar.

```bash
cp config/local.example.json config/local.json
cp config/local.example.json config/aws.json
```

| Variáveis do Hop | Local | AWS |
| --- | --- | --- |
| `OLTP_HOST`, `OLTP_PORT`, `OLTP_DATABASE`, `OLTP_USER`, `OLTP_PASSWORD` | `127.0.0.1:5433`, banco `universidade`, usuário `etl_user` | Endpoint, porta e banco de origem no RDS. Use `etl_user`. |
| `DW_HOST`, `DW_PORT`, `DW_DATABASE`, `DW_USER`, `DW_PASSWORD` | `127.0.0.1:5433`, banco `universidade_dw`, usuário `etl_user` | Endpoint, porta e banco do DW no RDS. Use `etl_user`. |
| `MONGO_HOST`, `MONGO_PORT`, `MONGO_DATABASE` | `127.0.0.1:27017`, banco `universidade` | Host, porta e banco MongoDB na AWS. |

Preencha as senhas em cada arquivo. O Hop lê as variáveis do JSON associado ao ambiente. O `.env` usado pelo Compose e o `.env` da raiz usado pelo CRUD são configurações separadas. Mantenha os arquivos com credenciais fora do Git.

Na AWS, use um usuário de leitura para o MongoDB. Se a conexão exigir autenticação, configure usuário, senha e banco de autenticação no metadata `universidade_mongodb` da cópia usada para rodar na AWS. Use variáveis como `${MONGO_USER}`, `${MONGO_PASSWORD}` e `${MONGO_AUTH_SOURCE}` nesses campos e preencha seus valores no arquivo do ambiente. Configure o TLS das conexões conforme o ambiente de destino. [Conexão MongoDB no Hop](https://hop.apache.org/manual/latest/metadata-types/mongodb-connection.html) · [TLS no RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL.Concepts.General.SSL.html)

5. Na AWS, crie o DW e, se necessário, a role `etl_user` com uma conta de administração. Aplique `grant_oltp.sql` no banco de origem. Em um DW novo, aplique `create_dw.sql` seguido de `grant_dw.sql`. Use `psql -f`, como no passo 2, com os endpoints e bancos da AWS. O script `grant_dw.sql` também prepara as estruturas de apoio do MongoDB. O workflow usa `etl_user` para ler o PostgreSQL de origem e gravar no DW.

6. Instale o plugin `hop-tech-mongodb` pelo Marketplace e reinicie o Hop. Registre `integracao/` como projeto, associe o ambiente ao JSON escolhido e teste as conexões. Abra [integracao_principal.hwf](workflows/integracao_principal.hwf) e execute com a configuração `local` (F9), mesmo quando os bancos estiverem na AWS.

7. Para rodar as consultas analíticas, use os dados de conexão do DW. No terminal, defina `DW_HOST`, `DW_PORT`, `DW_USER` e `DW_DATABASE` com os valores do ambiente escolhido.

```bash
psql -h "$DW_HOST" -p "$DW_PORT" -U "$DW_USER" -d "$DW_DATABASE" -v ON_ERROR_STOP=1 -f sql/consultas_analiticas.sql
```

## Regras de integração

- Os CSVs fornecem as turmas de graduação de 2020 a 2026. A carga ignora turmas canceladas ou excluídas.
- O DW conta a turma uma vez quando os dois bancos têm a mesma disciplina, número, ano e semestre. Se os valores diferem, usa os do PostgreSQL. A visão `stg.divergencia_turma_mongodb` mostra os valores das duas fontes.
- A carga inclui turmas que só aparecem em uma fonte. Apenas alunos com nota entram na média e nas contagens de aprovados e reprovados. A nota mínima para aprovação é 5.
