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

## Como executar

Requisitos: Python 3.10+ e acesso à instância do MongoDB na AWS.

Execute os comandos a partir da pasta `crud_mongodb_aws/`.

### 1. Instalar dependências e configurar conexão

```bash
pip install -r requirements.txt
```

Crie o arquivo `.env` em `crud_mongodb_aws/` com a URI do banco na AWS:

```env
MONGODB_URI=mongodb://usuario:senha@<host_aws>:27017/universidade
```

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
