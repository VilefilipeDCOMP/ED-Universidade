-- Executar com psql -f no database do DW, depois de create_dw.sql.
-- A role etl_user deve existir previamente no servidor.
GRANT CONNECT ON DATABASE :"DBNAME" TO etl_user;
GRANT USAGE ON SCHEMA dw, stg TO etl_user;

GRANT SELECT, INSERT, UPDATE ON TABLE
    dw.dim_departamento,
    dw.dim_disciplina,
    dw.dim_professor,
    dw.dim_semestre,
    dw.fato_turma,
    dw.ponte_docente
TO etl_user;

GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA dw TO etl_user;
GRANT SELECT, INSERT, TRUNCATE ON TABLE stg.turma_csv TO etl_user;
GRANT SELECT ON TABLE stg.turma_graduacao TO etl_user;

\ir preparar_mongodb.sql
