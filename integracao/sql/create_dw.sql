-- Executar no database do Data Warehouse, com as tabelas ainda inexistentes.
CREATE SCHEMA IF NOT EXISTS dw;
CREATE SCHEMA IF NOT EXISTS stg;

CREATE TABLE dw.dim_departamento (
    id_departamento INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo VARCHAR NOT NULL UNIQUE,
    nome VARCHAR NOT NULL
);

CREATE TABLE dw.dim_disciplina (
    id_disciplina INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo VARCHAR NOT NULL,
    nome VARCHAR NOT NULL,
    departamento VARCHAR,
    cr_total INTEGER CHECK (cr_total >= 0),
    origem_versao VARCHAR NOT NULL DEFAULT 'CSV',
    CONSTRAINT uq_disciplina_codigo_versao UNIQUE (codigo, origem_versao)
);

CREATE TABLE dw.dim_professor (
    id_professor INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome VARCHAR NOT NULL,
    nome_normalizado VARCHAR NOT NULL,
    jornada_trabalho VARCHAR,
    formacao VARCHAR,
    lotacao VARCHAR,
    fonte_origem VARCHAR NOT NULL DEFAULT 'CSV',
    id_origem VARCHAR NOT NULL,
    CONSTRAINT uq_professor_origem UNIQUE (fonte_origem, id_origem)
);

CREATE TABLE dw.dim_semestre (
    id_semestre INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ano INTEGER NOT NULL,
    periodo INTEGER NOT NULL,
    UNIQUE (ano, periodo)
);

CREATE TABLE dw.fato_turma (
    id_turma BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    id_disciplina INTEGER NOT NULL
        REFERENCES dw.dim_disciplina(id_disciplina),

    id_departamento INTEGER NOT NULL
        REFERENCES dw.dim_departamento(id_departamento),

    id_semestre INTEGER NOT NULL
        REFERENCES dw.dim_semestre(id_semestre),

    codigo_turma VARCHAR NOT NULL,
    situacao_turma VARCHAR,

    qtd_matriculados INTEGER CHECK (qtd_matriculados >= 0),
    media_notas NUMERIC CHECK (media_notas BETWEEN 0 AND 10),
    qtd_aprovados INTEGER CHECK (qtd_aprovados >= 0),
    qtd_reprovados INTEGER CHECK (qtd_reprovados >= 0),

    soma_notas NUMERIC CHECK (soma_notas >= 0),
    qtd_alunos_com_nota INTEGER CHECK (qtd_alunos_com_nota >= 0),

    fonte_origem VARCHAR NOT NULL,
    id_origem VARCHAR NOT NULL,
    CONSTRAINT uq_turma_origem UNIQUE (fonte_origem, id_origem)
);

CREATE TABLE dw.ponte_docente (
    id_turma BIGINT NOT NULL
        REFERENCES dw.fato_turma(id_turma),

    id_professor INTEGER NOT NULL
        REFERENCES dw.dim_professor(id_professor),

    PRIMARY KEY (id_turma, id_professor)
);

CREATE TABLE stg.turma_csv (
    arquivo VARCHAR NOT NULL,
    linha BIGINT NOT NULL,
    componente_curricular VARCHAR,
    codigo_componente VARCHAR,
    codigo_turma VARCHAR,
    campus_turma VARCHAR,
    local VARCHAR,
    ano INTEGER,
    periodo INTEGER,
    data_inicio VARCHAR,
    data_fim VARCHAR,
    docentes VARCHAR,
    descricao_horario VARCHAR,
    total_solicitacoes VARCHAR,
    capacidade_aluno VARCHAR,
    matriculados INTEGER,
    tipo VARCHAR,
    data_consolidacao VARCHAR,
    situacao_turma VARCHAR,
    modalidade_educacao VARCHAR,
    PRIMARY KEY (arquivo, linha)
);

CREATE OR REPLACE VIEW stg.turma_graduacao AS
SELECT t.*
FROM stg.turma_csv t
INNER JOIN dw.dim_disciplina d
    ON t.codigo_componente = d.codigo
    AND REPLACE(t.componente_curricular, '""', '"') = d.nome
    AND d.origem_versao = 'CSV'
WHERE t.situacao_turma IS DISTINCT FROM 'EXCLUIDA'
  AND t.situacao_turma IS DISTINCT FROM 'CANCELADA';

-- O workflow inicializa o departamento desconhecido antes da carga.
