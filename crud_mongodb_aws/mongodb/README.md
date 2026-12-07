# Projeto Lógico NoSQL (Parte 2)

Mapeamento do esquema relacional `universidade` para o MongoDB hospedado na AWS, com aplicação das restrições do modelo e CRUD em terminal para `usuario`, `estudante`, `vinculo` e `curso`.

## Estrutura da pasta

| Arquivo | Descrição |
| --- | --- |
| `__init__.py` | Define o pacote `mongodb`. |
| `esquema.py` | Definição das 16 coleções, validadores `$jsonSchema` e índices. |
| `repositorio.py` | Operações no banco, sequências e controle de integridade referencial. |
| `__main__.py` | Interface de linha de comando para inicialização e CRUD. |

## Mapeamento das tabelas

As 16 tabelas do script SQL foram mapeadas como coleções no banco `universidade`: `usuario`, `professor`, `departamento`, `curso`, `estudante`, `vinculo`, `projeto`, `plano`, `disciplina`, `semestre`, `sala`, `horario`, `turma`, `leciona`, `alocacao` e `cursa`.

Optou-se por manter uma coleção por tabela para preservar todas as estruturas do modelo original e facilitar o controle das chaves estrangeiras, atualizações em cascata e relacionamentos N:M (`leciona`, `cursa`, `plano` e `alocacao`). Uma coleção auxiliar interna (`_controle_integridade`) guarda os contadores de autoincremento e controla a execução das escritas.

## Como as restrições foram garantidas

Como o MongoDB não impõe esquema fixo por padrão e não possui chaves estrangeiras nativas, a validação foi dividida entre recursos do próprio banco e verificações na aplicação:

- Restrição de chave (`PRIMARY KEY` e `UNIQUE`): cada coleção recebe um índice único `pk` sobre os campos da chave primária (simples ou composta). Para as restrições `UNIQUE` (`usuario.login`, `professor.cpf`, `estudante.cpf`, `uq_curso`, `uq_turma` e `uq_alocacao`), foram usados índices únicos parciais (`partialFilterExpression`), permitindo múltiplos registros com `NULL` como ocorre no PostgreSQL. Os campos `SERIAL` (`idcurso`, `idvinculo`, `id_sala`, `id_horario`) e a sequência `seq_turma` (`id_turma`) são gerados automaticamente a partir dos contadores salvos em `_controle_integridade`.
- Restrição `NOT NULL`: configurada no validador `$jsonSchema` de cada coleção (`validationLevel="strict"` e `validationAction="error"`). Campos obrigatórios ficam na lista `required` sem aceitar `null`, e `additionalProperties: False` bloqueia atributos fora do esquema.
- Restrição de domínio (`DOMAIN`, `ENUM`, `CHECK` e tipos): tamanhos máximos de texto (`VARCHAR`, `matricula`), limites numéricos (`SMALLINT`, `INT`, `tipo_cpf`, `MC`), listas (`email` e `telefone`), os seis tipos `ENUM` e os `CHECK` (`orcamento > 0` em `departamento` e `1 <= creditos < 12` em `disciplina`) são validados diretamente pelo `$jsonSchema`. Nos campos `DATE`, uma regra `$expr` garante que o valor corresponda a uma data sem horário (00:00:00 UTC).
- Integridade referencial (`FOREIGN KEY`): validada em `repositorio.py` antes de criar, atualizar ou excluir documentos. O código verifica se o registro referenciado existe e aplica as ações definidas no SQL: `ON UPDATE CASCADE` em todas as referências e `ON DELETE` conforme cada tabela (`SET NULL`, `CASCADE` ou `NO ACTION`, bloqueando também a exclusão quando `SET NULL` atingiria um campo obrigatório, como `plano.mat_estudante`). Para evitar inconsistências caso uma operação que altera vários documentos seja interrompida no meio, o repositório grava o plano de alterações em `_controle_integridade` antes de aplicá-lo e permite retomar a operação pendente.

### Divisão entre garantias do servidor e do CRUD

O MongoDB valida os tipos e campos obrigatórios dos documentos com `$jsonSchema`, configurado em `esquema.py`. Campos opcionais aceitam `null` e campos não previstos no esquema são rejeitados. Os índices `pk` e `uq_*` garantem a unicidade, com índices parciais para os campos que aceitam valores nulos. As datas também são verificadas com `$expr` para que o horário seja `00:00:00 UTC`.

O CRUD, em `repositorio.py`, verifica os campos antes da escrita e controla as referências entre coleções. Ele gera os identificadores sequenciais de `curso`, `vinculo`, `sala`, `horario` e `turma`, utilizando `_controle_integridade` (`_id: "universidade"`). Esse registro também controla a ordem das operações e permite recuperar alterações interrompidas. Nas chaves estrangeiras compostas, é utilizado `MATCH SIMPLE`. As regras de atualização e exclusão seguem o SQL original (`CASCADE`, `SET NULL` e `NO ACTION`).

## Esquema das coleções

Cada coleção abaixo corresponde à tabela de mesmo nome no schema `universidade` do PostgreSQL. Todos os documentos possuem o campo `_id` do tipo `objectId` e não aceitam campos fora do esquema (`additionalProperties: False`).

Para facilitar a leitura, os tipos definidos em `esquema.py` são apresentados com as seguintes abreviações:

| Tipo | Representação no MongoDB |
| --- | --- |
| `INT` | `int`, de -2^31 a 2^31 - 1 |
| `SMALLINT` | `int`, de -32768 a 32767 |
| `CPF` | `int` ou `long`, de -(10^13 - 1) a 10^13 - 1 |
| `MC` | `int`, de -99 a 99 |
| `MAT` | `string`, até 7 caracteres |
| `DEPTO` | `string`, até 5 caracteres |
| `DISC` | `string`, até 8 caracteres |
| `DATA` | `date`, às 00:00:00 UTC |
| `REAL` | `double` |
| `CONTATOS` | `array` de `string` ou `null` |

### 1. `usuario`

Campos:

- `cpf`: `CPF` (`universidade.tipo_cpf`, obrigatório)
- `nome`: `string` (`maxLength: 100`, `VARCHAR(100)`, obrigatório)
- `data_nascimento`: `DATA` (`DATE`, anulável)
- `email`: `CONTATOS` (`VARCHAR[]`, anulável)
- `telefone`: `CONTATOS` (`VARCHAR[]`, anulável)
- `login`: `string` (`maxLength: 45`, `VARCHAR(45)`, anulável)
- `senha`: `string` (`maxLength: 32`, `VARCHAR(32)`, anulável)

Chave primária e índices: `pk` em `("cpf",)`; índice único parcial `uq_login` em `("login",)`.

Relacionamentos: nenhum declarado.

Restrições: `cpf` e `nome` obrigatórios pelo servidor; `data_nascimento` validada às `00:00:00 UTC` via `$expr`.

### 2. `professor`

Campos:

- `mat_professor`: `MAT` (`universidade.matricula`, obrigatório)
- `cpf`: `CPF` (`universidade.tipo_cpf`, anulável)
- `departamento`: `DEPTO` (`VARCHAR(5)`, anulável)
- `formacao`: `string` enum `["Graduação", "Especialização", "Mestrado", "Doutorado"]` (`universidade.tipo_formacao`, anulável)
- `data_admissao`: `DATA` (`DATE`, anulável)
- `tipo_jornada_trabalho`: `string` enum `["20h", "40h", "DE"]` (`universidade.tipo_jornada`, anulável)
- `salario`: `REAL` (`FLOAT`, anulável)

Chave primária e índices: `pk` em `("mat_professor",)`; índice único parcial `uq_cpf` em `("cpf",)`.

Relacionamentos verificados pelo CRUD:

- `cpf` -> `usuario.cpf` (`ON DELETE SET NULL`, `ON UPDATE CASCADE`)
- `departamento` -> `departamento.cod_depto` (`ON DELETE SET NULL`, `ON UPDATE CASCADE`)

Restrições: `mat_professor` obrigatório pelo servidor; enums e `data_admissao` validados pelo servidor; as chaves estrangeiras são verificadas pelo CRUD.

### 3. `departamento`

Campos:

- `cod_depto`: `DEPTO` (`VARCHAR(5)`, obrigatório)
- `nome`: `string` (`maxLength: 50`, `VARCHAR(50)`, obrigatório)
- `chefe`: `MAT` (`universidade.matricula`, anulável)
- `orcamento`: `double` com `minimum: 0` e `exclusiveMinimum: True` (`REAL` com `CHECK (orcamento > 0)`, anulável)
- `comissal`: `REAL` (`FLOAT`, anulável)

Chave primária e índices: `pk` em `("cod_depto",)`.

Relacionamentos verificados pelo CRUD:

- `chefe` -> `professor.mat_professor` (`ON DELETE SET NULL`, `ON UPDATE CASCADE`)

Restrições: `cod_depto` e `nome` obrigatórios e `orcamento > 0` garantidos pelo servidor; a chave estrangeira é verificada pelo CRUD.

### 4. `curso`

Campos:

- `idcurso`: `INT` (`SERIAL`, obrigatório, gerado por sequência em `_controle_integridade`)
- `nome`: `string` (`maxLength: 100`, `VARCHAR(100)`, obrigatório)
- `grau`: `string` enum `["Bacharelado", "Licenciatura Plena"]` (`universidade.tipo_grau`, anulável)
- `turno`: `string` enum `["Matutino", "Vespertino", "Noturno", "Turno Indefinido"]` (`universidade.tipo_turno`, obrigatório)
- `campus`: `string` (`maxLength: 100`, `VARCHAR(100)`, anulável)
- `nivel`: `string` enum `["Graduação", "Mestrado", "Doutorado", "Lato"]` (`universidade.tipo_nivel`, anulável)

Chave primária e índices: `pk` em `("idcurso",)`; índice único parcial `uq_nome_turno_campus_nivel` em `("nome", "turno", "campus", "nivel")` (correspondente a `uq_curso`).

Relacionamentos: nenhum declarado.

Restrições: `idcurso`, `nome`, `turno` obrigatórios e enums validados pelo servidor; autoincremento de `idcurso` gerenciado pelo CRUD.

### 5. `estudante`

Campos:

- `mat_estudante`: `MAT` (`universidade.matricula`, obrigatório)
- `cpf`: `CPF` (`universidade.tipo_cpf`, anulável)
- `mc`: `MC` (`DECIMAL(2)`, anulável)
- `ano_ingresso`: `INT` (`INT`, anulável)

Chave primária e índices: `pk` em `("mat_estudante",)`; índice único parcial `uq_cpf` em `("cpf",)`.

Relacionamentos verificados pelo CRUD:

- `cpf` -> `usuario.cpf` (`ON DELETE SET NULL`, `ON UPDATE CASCADE`)

Restrições: `mat_estudante` obrigatório e faixa de `mc` (`-99` a `99`) garantidos pelo servidor; a chave estrangeira é verificada pelo CRUD.

### 6. `vinculo`

Campos:

- `idvinculo`: `INT` (`SERIAL`, obrigatório, gerado por sequência em `_controle_integridade`)
- `mat_estudante`: `MAT` (`universidade.matricula`, anulável)
- `curso`: `INT` (`INT`, anulável)
- `data_entrada`: `DATA` (`DATE`, anulável)
- `status`: `string` enum `["Ativo", "Cancelada", "Formando", "Graduado"]` (`universidade.status_estudante`, anulável)
- `data_saida`: `DATA` (`DATE`, anulável)

Chave primária e índices: `pk` em `("idvinculo",)`.

Relacionamentos verificados pelo CRUD:

- `mat_estudante` -> `estudante.mat_estudante` (`ON DELETE SET NULL`, `ON UPDATE CASCADE`)
- `curso` -> `curso.idcurso` (`ON DELETE SET NULL`, `ON UPDATE CASCADE`)

Restrições: `idvinculo` obrigatório, `status` e datas validados pelo servidor; sequência e as chaves estrangeiras são verificadas pelo CRUD.

### 7. `projeto`

Campos:

- `id_projeto`: `INT` (`INT`, obrigatório)
- `descricao`: `string` (`VARCHAR`, anulável)

Chave primária e índices: `pk` em `("id_projeto",)`.

Relacionamentos: nenhum declarado.

Restrições: `id_projeto` obrigatório pelo servidor.

### 8. `plano`

Campos:

- `id_projeto`: `INT` (`INT`, anulável)
- `mat_professor`: `MAT` (`universidade.matricula`, anulável)
- `mat_estudante`: `MAT` (`universidade.matricula`, obrigatório por compor a PK)
- `ano`: `INT` (`INT`, obrigatório por compor a PK)

Chave primária e índices: `pk` composta em `("mat_estudante", "ano")`.

Relacionamentos verificados pelo CRUD:

- `id_projeto` -> `projeto.id_projeto` (`ON DELETE CASCADE`, `ON UPDATE CASCADE`)
- `mat_professor` -> `professor.mat_professor` (`ON DELETE SET NULL`, `ON UPDATE CASCADE`)
- `mat_estudante` -> `estudante.mat_estudante` (`ON DELETE SET NULL` no SQL, mas bloqueado pelo CRUD ao excluir `estudante` porque `mat_estudante` integra a PK e é não nulo)

Restrições: `mat_estudante` e `ano` obrigatórios pelo servidor; FKs e bloqueio de `SET NULL` em campo obrigatório garantidos pelo CRUD.

### 9. `disciplina`

Campos:

- `cod_disc`: `DISC` (`VARCHAR(8)`, obrigatório)
- `nome`: `string` (`maxLength: 40`, `VARCHAR(40)`, obrigatório)
- `pre_req`: `DISC` (`VARCHAR(8)`, anulável)
- `creditos`: `int` com `minimum: 1` e `maximum: 11` (`SMALLINT` com `CHECK (1 <= creditos AND creditos < 12)`, anulável)
- `depto_responsavel`: `DEPTO` (`VARCHAR(5)`, anulável)

Chave primária e índices: `pk` em `("cod_disc",)`.

Relacionamentos verificados pelo CRUD:

- `pre_req` -> `disciplina.cod_disc` (autorreferência, `ON DELETE SET NULL`, `ON UPDATE CASCADE`)
- `depto_responsavel` -> `departamento.cod_depto` (`ON DELETE SET NULL`, `ON UPDATE CASCADE`)

Restrições: `cod_disc` e `nome` obrigatórios e faixa `1 <= creditos <= 11` garantidos pelo servidor; as chaves estrangeiras são verificadas pelo CRUD.

### 10. `semestre`

Campos:

- `ano`: `SMALLINT` (`SMALLINT`, obrigatório)
- `semestre`: `SMALLINT` (`SMALLINT`, obrigatório)
- `data_inicio`: `DATA` (`DATE`, anulável)
- `data_fom`: `DATA` (`DATE`, anulável; nome preservado do SQL)

Chave primária e índices: `pk` composta em `("ano", "semestre")`.

Relacionamentos: nenhum declarado.

Restrições: `ano` e `semestre` obrigatórios e datas às `00:00:00 UTC` garantidos pelo servidor.

### 11. `sala`

Campos:

- `id_sala`: `INT` (`SERIAL`, obrigatório, gerado por sequência em `_controle_integridade`)
- `descricao`: `string` (`VARCHAR`, anulável)

Chave primária e índices: `pk` em `("id_sala",)`.

Relacionamentos: nenhum declarado.

Restrições: `id_sala` obrigatório pelo servidor; sequência gerenciada pelo CRUD.

### 12. `horario`

Campos:

- `id_horario`: `INT` (`SERIAL`, obrigatório, gerado por sequência em `_controle_integridade`)
- `dia`: `string` (`maxLength: 15`, `VARCHAR(15)`, obrigatório)
- `slot`: `SMALLINT` (`SMALLINT`, obrigatório)

Chave primária e índices: `pk` em `("id_horario",)`.

Relacionamentos: nenhum declarado.

Restrições: `id_horario`, `dia` e `slot` obrigatórios pelo servidor; sequência gerenciada pelo CRUD.

### 13. `turma`

Campos:

- `id_turma`: `INT` (`INT DEFAULT nextval('universidade.seq_turma')`, obrigatório, gerado por sequência em `_controle_integridade`)
- `cod_disc`: `DISC` (`VARCHAR(8)`, obrigatório)
- `numero`: `INT` (`INT`, anulável)
- `ano`: `SMALLINT` (`SMALLINT`, anulável)
- `semestre`: `SMALLINT` (`SMALLINT`, anulável)

Chave primária e índices: `pk` em `("id_turma",)`; índice único parcial `uq_cod_disc_numero_semestre_ano` em `("cod_disc", "numero", "semestre", "ano")` (correspondente a `uq_turma`).

Relacionamentos verificados pelo CRUD:

- `cod_disc` -> `disciplina.cod_disc` (`ON DELETE CASCADE`, `ON UPDATE CASCADE`)
- `(ano, semestre)` -> `semestre.(ano, semestre)` (`ON DELETE NO ACTION` / `restrito`, `ON UPDATE CASCADE`, validado com `MATCH SIMPLE`)

Restrições: `id_turma` e `cod_disc` obrigatórios pelo servidor; sequência e as chaves estrangeiras são verificadas pelo CRUD.

### 14. `leciona`

Campos:

- `id_turma`: `INT` (`INT`, obrigatório)
- `mat_professor`: `MAT` (`universidade.matricula`, obrigatório)

Chave primária e índices: `pk` composta em `("id_turma", "mat_professor")`.

Relacionamentos verificados pelo CRUD:

- `id_turma` -> `turma.id_turma` (`ON DELETE CASCADE`, `ON UPDATE CASCADE`)
- `mat_professor` -> `professor.mat_professor` (`ON DELETE CASCADE`, `ON UPDATE CASCADE`)

Restrições: ambos os campos obrigatórios pelo servidor; as chaves estrangeiras são verificadas pelo CRUD.

### 15. `alocacao`

Campos:

- `id_turma`: `INT` (`INT`, obrigatório)
- `id_horario`: `INT` (`INT`, obrigatório)
- `id_sala`: `INT` (`INT`, anulável)

Chave primária e índices: `pk` composta em `("id_turma", "id_horario")`; índice único parcial `uq_id_horario_id_sala` em `("id_horario", "id_sala")` (correspondente a `uq_alocacao`).

Relacionamentos: nenhum declarado no SQL nem em `esquema.py`.

Restrições: `id_turma` e `id_horario` obrigatórios e unicidade de `(id_horario, id_sala)` garantidos pelo servidor.

### 16. `cursa`

Campos:

- `mat_estudante`: `MAT` (`universidade.matricula`, obrigatório)
- `id_turma`: `INT` (`INT`, obrigatório)
- `nota`: `REAL` (`REAL`, anulável)

Chave primária e índices: `pk` composta em `("mat_estudante", "id_turma")`.

Relacionamentos verificados pelo CRUD:

- `id_turma` -> `turma.id_turma` (`ON DELETE CASCADE`, `ON UPDATE CASCADE`)
- `mat_estudante` -> `estudante.mat_estudante` (`ON DELETE CASCADE`, `ON UPDATE CASCADE`)

Restrições: `mat_estudante` e `id_turma` obrigatórios pelo servidor; as chaves estrangeiras são verificadas pelo CRUD.

## Como executar

Requisitos: Python 3.10+ e acesso à instância do MongoDB na AWS.

Execute os comandos a partir da pasta `crud_mongodb_aws/`.

### 1. Instalar dependências e configurar conexão

```bash
pip install -r requirements.txt
```

Preencha o `.env` da raiz do projeto. Use os dados da sua conexão:

```env
MONGO_HOST=<host>
MONGO_PORT=27017
MONGO_USER=<usuario>
MONGO_PASSWORD=<senha>
MONGO_DATABASE=universidade
MONGO_AUTH_SOURCE=<banco_de_autenticacao>
```

O CRUD e o importador montam a URI com essas variáveis. A configuração por campos tem prioridade sobre `MONGODB_URI`. Para usar uma URI pronta, deixe os campos `MONGO_*` vazios e defina `MONGODB_URI` no ambiente ou no `.env`. O arquivo antigo em `crud_mongodb_aws/.env` continua aceito para a URI. Em um servidor local sem autenticação, deixe usuário, senha e banco de autenticação vazios.

### 2. Inicializar o esquema no MongoDB

Cria as 16 coleções com seus validadores e índices:

```bash
python -m mongodb --inicializar
```

### 3. Abrir o CRUD

Inicia o menu no terminal para gerenciar `usuario`, `estudante`, `vinculo` e `curso`:

```bash
python -m mongodb
```

Se alguma operação for interrompida por falha de conexão e deixar um bloqueio pendente, use o token informado na mensagem de erro para concluir a operação:

```bash
python -m mongodb --recuperar <TOKEN>
```
