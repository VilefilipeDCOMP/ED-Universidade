-- 09.1 — Matrículas por semestre

SELECT
    s.ano,
    s.periodo,
    COUNT(*) AS qtd_turmas,
    SUM(f.qtd_matriculados) AS total_matriculas
FROM dw.fato_turma f
JOIN dw.dim_semestre s
    ON f.id_semestre = s.id_semestre
GROUP BY s.ano, s.periodo
ORDER BY s.ano, s.periodo;

-- 09.2 — Departamentos com mais matrículas

SELECT
    d.codigo,
    d.nome,
    COUNT(*) AS qtd_turmas,
    SUM(f.qtd_matriculados) AS total_matriculas
FROM dw.fato_turma f
JOIN dw.dim_departamento d
    ON f.id_departamento = d.id_departamento
GROUP BY d.id_departamento
ORDER BY total_matriculas DESC
LIMIT 10;

-- 09.3 — Desempenho acadêmico por disciplina

SELECT
    d.codigo,
    d.nome,
    SUM(f.qtd_alunos_com_nota) AS alunos_avaliados,
    ROUND(
        SUM(f.soma_notas) /
        NULLIF(SUM(f.qtd_alunos_com_nota), 0),
        2
    ) AS media_geral,
    SUM(f.qtd_aprovados) AS aprovados,
    SUM(f.qtd_reprovados) AS reprovados
FROM dw.fato_turma f
JOIN dw.dim_disciplina d
    ON f.id_disciplina = d.id_disciplina
WHERE f.qtd_alunos_com_nota > 0
GROUP BY d.id_disciplina
ORDER BY media_geral DESC;

-- 09.4 — Professores com mais turmas lecionadas

SELECT
    p.id_professor,
    p.nome,
    COUNT(DISTINCT f.id_turma) AS qtd_turmas
FROM dw.dim_professor p
JOIN dw.ponte_docente pd
    ON p.id_professor = pd.id_professor
JOIN dw.fato_turma f
    ON pd.id_turma = f.id_turma
GROUP BY p.id_professor
ORDER BY qtd_turmas DESC
LIMIT 10;