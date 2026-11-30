# Integração de Dados (Parte 3)

Integração dos dados acadêmicos da UFS em um Data Warehouse (DW) com esquema estrela, utilizando PostgreSQL e Apache Hop.

## Estado atual

- [x] Integração dos CSVs da UFS (turmas de 2020 a 2026).
- [x] Integração do PostgreSQL (Parte 1).
- [x] Workflow principal com 14 pipelines ETL.
- [x] Testes de carga inicial e reexecução em ambiente local.
- [ ] Integração do MongoDB (Parte 2).
- [ ] Implantação do DW na AWS RDS.

## Estrutura do projeto

| Arquivo ou pasta | Descrição |
| --- | --- |
| `analise_csv.ipynb` | Análise exploratória dos CSVs. |
| `compose.yml` | PostgreSQL local. |
| `config/` | Configurações dos ambientes. |
| `data/raw/` | CSVs da UFS. |
| `metadata/` | Conexões do Apache Hop. |
| `pipelines/` | Pipelines ETL. |
| `sql/` | Scripts de criação, permissões e consultas. |
| `workflows/` | Workflow principal. |
| `project-config.json` | Configuração do projeto no Hop. |

## Modelo dimensional

O schema `stg` recebe e filtra os dados dos CSVs de turmas. O schema `dw` contém quatro dimensões (`dim_departamento`, `dim_disciplina`, `dim_professor` e `dim_semestre`), a tabela `fato_turma` e a tabela ponte `ponte_docente`, que permite associar vários docentes à mesma turma sem duplicar suas métricas.

## Execução local

Requisitos: Docker com Docker Compose, PostgreSQL (versão 17 no container), cliente `psql` e Apache Hop 2.20.0 com Java compatível.

Execute os comandos a partir da pasta `integracao/`.

### 1. Preparar os bancos

```bash
docker compose up -d

psql -h 127.0.0.1 -p 5433 -U postgres -d postgres -c "CREATE DATABASE universidade_dw;"
psql -h 127.0.0.1 -p 5433 -U postgres -d postgres -c "CREATE ROLE etl_user LOGIN PASSWORD '<senha_etl>';"

psql -h 127.0.0.1 -p 5433 -U postgres -d universidade -f sql/universidade-dump-engdados.sql
psql -h 127.0.0.1 -p 5433 -U postgres -d universidade_dw -v ON_ERROR_STOP=1 -f sql/create_dw.sql

psql -h 127.0.0.1 -p 5433 -U postgres -d universidade -v ON_ERROR_STOP=1 -f sql/grant_oltp.sql
psql -h 127.0.0.1 -p 5433 -U postgres -d universidade_dw -v ON_ERROR_STOP=1 -f sql/grant_dw.sql
```

Substitua `<senha_etl>` pela senha escolhida. Os comandos de criação e importação são destinados à instalação inicial: não importe o dump em um banco transacional já preenchido, pois ele recria o schema `universidade`. Em uma instalação limpa, o `DROP SCHEMA` inicial do dump pode gerar um erro esperado.

### 2. Configurar o Apache Hop

```bash
cp config/local.example.json config/local.json
```

Preencha as variáveis `OLTP_*` e `DW_*` em `config/local.json`:

| Parâmetro | OLTP | DW |
| --- | --- | --- |
| Host | `127.0.0.1` | `127.0.0.1` |
| Porta | `5433` | `5433` |
| Database | `universidade` | `universidade_dw` |
| Usuário | `etl_user` | `etl_user` |
| Senha | Senha definida na criação da role | Mesma senha |

1. Registre a pasta `integracao/` como projeto no Hop.
2. Crie um ambiente associado ao projeto e vincule `config/local.json`.
3. Ative o ambiente e teste as conexões `universidade_oltp` e `universidade_dw` na aba Metadata.

Não versione arquivos de configuração com credenciais reais.

### 3. Executar a integração

Abra `workflows/integracao_principal.hwf` no Apache Hop e execute com a configuração `local` (F9). O workflow inicializa os registros auxiliares e carrega dimensões, staging, fatos e associações de docentes na ordem necessária.

## Regras de integração

- Apenas turmas de graduação dos CSVs são consideradas, excluindo as canceladas e excluídas. A junção com disciplinas utiliza código e nome.
- Componentes inativos são mantidos para preservar o histórico. Disciplinas com códigos compartilhados entre fontes são diferenciadas pela origem.
- Nomes e atributos dos docentes são normalizados. Docentes ausentes no cadastro são inferidos a partir das turmas, com atributos desconhecidos nulos.
- Departamentos ausentes são associados ao registro `__DESCONHECIDO__`.
- As turmas são identificadas por origem e identificador, evitando duplicação na reexecução com os mesmos dados.
- Notas, aprovados e reprovados permanecem nulos quando não há notas disponíveis. A soma das notas e a quantidade de alunos avaliados permitem calcular médias ponderadas.

## Consultas e validação

```bash
psql -h 127.0.0.1 -p 5433 -U etl_user -d universidade_dw -f sql/consultas_analiticas.sql
```

As consultas analisam matrículas por semestre e departamento, desempenho por disciplina e quantidade de turmas por professor.

A carga foi validada em um DW vazio, em uma reexecução com os mesmos dados e em um novo database. A execução com MongoDB e AWS ainda está pendente.
