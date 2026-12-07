-- Incluído por grant_dw.sql durante a instalação do DW.
BEGIN;

CREATE TABLE IF NOT EXISTS stg.turma_mongodb (
    id_mongodb INTEGER PRIMARY KEY,
    id_turma BIGINT NOT NULL REFERENCES dw.fato_turma(id_turma),
    metricas_mongodb JSONB NOT NULL,
    metricas_postgresql JSONB
);

CREATE OR REPLACE VIEW stg.divergencia_turma_mongodb AS
SELECT m.id_mongodb, f.id_origem AS id_postgresql, m.id_turma,
       m.metricas_mongodb, m.metricas_postgresql
FROM stg.turma_mongodb m
JOIN dw.fato_turma f USING (id_turma)
WHERE m.metricas_postgresql IS NOT NULL
  AND m.metricas_mongodb IS DISTINCT FROM m.metricas_postgresql;

CREATE OR REPLACE FUNCTION stg.carregar_turma_mongodb(
    documento JSONB, origem_disciplina TEXT, id_postgresql TEXT
) RETURNS BIGINT
LANGUAGE plpgsql
AS $$
DECLARE
    origem_mongo INTEGER := (documento->>'id_turma')::integer;
    numero_turma TEXT := documento->>'numero';
    codigo_departamento TEXT := COALESCE(
        documento #>> '{disciplina,depto_responsavel}', '__DESCONHECIDO__'
    );
    chave_disciplina INTEGER;
    chave_departamento INTEGER;
    chave_semestre INTEGER;
    chave_turma BIGINT;
    metricas_mongo RECORD;
    fato_postgresql dw.fato_turma%ROWTYPE;
    metricas_postgres JSONB;
BEGIN
    IF origem_mongo IS NULL OR numero_turma IS NULL OR documento->>'ano' IS NULL
       OR documento->>'semestre' IS NULL OR jsonb_typeof(documento->'disciplina') IS DISTINCT FROM 'object'
       OR jsonb_typeof(documento->'notas') IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'Turma MongoDB % sem chave acadêmica, disciplina ou lista de notas válida', origem_mongo;
    END IF;

    SELECT id_disciplina INTO chave_disciplina
    FROM dw.dim_disciplina
    WHERE codigo = documento->>'cod_disc' AND origem_versao = origem_disciplina;

    SELECT id_departamento INTO chave_departamento
    FROM dw.dim_departamento
    WHERE codigo = codigo_departamento;

    SELECT id_semestre INTO chave_semestre
    FROM dw.dim_semestre
    WHERE ano = (documento->>'ano')::integer AND periodo = (documento->>'semestre')::integer;

    IF chave_disciplina IS NULL OR chave_departamento IS NULL OR chave_semestre IS NULL THEN
        RAISE EXCEPTION 'Carregue as dimensões da turma MongoDB % antes do fato', origem_mongo;
    END IF;

    -- A conversão de REAL para NUMERIC segue o fato PostgreSQL.
    SELECT COUNT(*) AS qtd_matriculados,
           AVG(nota::numeric) AS media_notas,
           CASE WHEN COUNT(nota) > 0 THEN COUNT(*) FILTER (WHERE nota >= 5) END AS qtd_aprovados,
           CASE WHEN COUNT(nota) > 0 THEN COUNT(*) FILTER (WHERE nota < 5) END AS qtd_reprovados,
           SUM(nota::numeric) AS soma_notas,
           COUNT(nota) AS qtd_alunos_com_nota
    INTO metricas_mongo
    FROM (
        SELECT valor::real AS nota
        FROM jsonb_array_elements_text(documento->'notas') AS n(valor)
    ) notas;

    IF id_postgresql IS NOT NULL THEN
        SELECT f.* INTO fato_postgresql
        FROM dw.fato_turma f
        WHERE f.fonte_origem = 'POSTGRESQL' AND f.id_origem = id_postgresql
          AND f.id_disciplina = chave_disciplina AND f.id_departamento = chave_departamento
          AND f.id_semestre = chave_semestre AND f.codigo_turma = numero_turma;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'Atualize o fato PostgreSQL % antes da turma MongoDB %', id_postgresql, origem_mongo;
        END IF;

        chave_turma := fato_postgresql.id_turma;
        metricas_postgres := jsonb_build_object(
            'qtd_matriculados', fato_postgresql.qtd_matriculados,
            'media_notas', fato_postgresql.media_notas,
            'qtd_aprovados', fato_postgresql.qtd_aprovados,
            'qtd_reprovados', fato_postgresql.qtd_reprovados,
            'soma_notas', fato_postgresql.soma_notas,
            'qtd_alunos_com_nota', fato_postgresql.qtd_alunos_com_nota
        );
    ELSE
        INSERT INTO dw.fato_turma (
            fonte_origem, id_origem, id_disciplina, id_departamento, id_semestre, codigo_turma,
            qtd_matriculados, media_notas, qtd_aprovados, qtd_reprovados, soma_notas, qtd_alunos_com_nota
        )
        VALUES (
            'MONGODB', origem_mongo::text, chave_disciplina, chave_departamento, chave_semestre, numero_turma,
            metricas_mongo.qtd_matriculados, metricas_mongo.media_notas, metricas_mongo.qtd_aprovados,
            metricas_mongo.qtd_reprovados, metricas_mongo.soma_notas, metricas_mongo.qtd_alunos_com_nota
        )
        ON CONFLICT (fonte_origem, id_origem) DO UPDATE SET
            id_disciplina = EXCLUDED.id_disciplina,
            id_departamento = EXCLUDED.id_departamento,
            id_semestre = EXCLUDED.id_semestre,
            codigo_turma = EXCLUDED.codigo_turma,
            qtd_matriculados = EXCLUDED.qtd_matriculados,
            media_notas = EXCLUDED.media_notas,
            qtd_aprovados = EXCLUDED.qtd_aprovados,
            qtd_reprovados = EXCLUDED.qtd_reprovados,
            soma_notas = EXCLUDED.soma_notas,
            qtd_alunos_com_nota = EXCLUDED.qtd_alunos_com_nota
        RETURNING id_turma INTO chave_turma;
    END IF;

    INSERT INTO stg.turma_mongodb AS m (id_mongodb, id_turma, metricas_mongodb, metricas_postgresql)
    VALUES (origem_mongo, chave_turma, to_jsonb(metricas_mongo), metricas_postgres)
    ON CONFLICT (id_mongodb) DO UPDATE SET
        metricas_mongodb = EXCLUDED.metricas_mongodb,
        metricas_postgresql = EXCLUDED.metricas_postgresql
    WHERE m.id_turma = EXCLUDED.id_turma;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'A turma MongoDB % mudou de correspondência; revise o mapeamento existente', origem_mongo;
    END IF;

    RETURN chave_turma;
END;
$$;

GRANT SELECT, INSERT, UPDATE ON stg.turma_mongodb TO etl_user;
GRANT SELECT ON stg.divergencia_turma_mongodb TO etl_user;
REVOKE EXECUTE ON FUNCTION stg.carregar_turma_mongodb(JSONB, TEXT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION stg.carregar_turma_mongodb(JSONB, TEXT, TEXT) TO etl_user;

COMMIT;
