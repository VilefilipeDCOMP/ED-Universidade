-- Executar via psql no database transacional, depois da criacao do schema.
-- A role etl_user deve existir previamente no servidor.
GRANT CONNECT ON DATABASE :"DBNAME" TO etl_user;
GRANT USAGE ON SCHEMA universidade TO etl_user;

GRANT SELECT ON TABLE
    universidade.departamento,
    universidade.disciplina,
    universidade.professor,
    universidade.semestre,
    universidade.turma,
    universidade.cursa,
    universidade.leciona
TO etl_user;

-- Apenas os atributos de usuario utilizados na integracao.
GRANT SELECT (cpf, nome) ON TABLE universidade.usuario TO etl_user;
