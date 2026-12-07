from conexao import conectar


def inserir_leciona():
    print("\n--- CADASTRAR RELACIONAMENTO ---")
    id_turma = input("ID da turma: ")
    mat_professor = input("Matrícula do professor: ")

    conexao = conectar()
    cursor = conexao.cursor()

    try:
        cursor.execute("""
            INSERT INTO universidade.leciona (id_turma, mat_professor)
            VALUES (%s, %s)
        """, (int(id_turma), mat_professor))

        conexao.commit()
        print("Relacionamento cadastrado com sucesso!")

    except Exception as erro:
        conexao.rollback()
        print("Erro ao cadastrar:", erro)

    finally:
        cursor.close()
        conexao.close()


def listar_leciona():
    conexao = conectar()
    cursor = conexao.cursor()

    try:
        cursor.execute("""
            SELECT l.id_turma, l.mat_professor,
                   p.departamento, p.formacao
            FROM universidade.leciona l
            JOIN universidade.professor p
              ON l.mat_professor = p.mat_professor
            ORDER BY l.id_turma, l.mat_professor
        """)

        registros = cursor.fetchall()

        if not registros:
            print("Nenhum relacionamento encontrado.")

        for registro in registros:
            print(
                f"Turma: {registro[0]} | "
                f"Professor: {registro[1]} | "
                f"Departamento: {registro[2]} | "
                f"Formação: {registro[3]}"
            )

    except Exception as erro:
        print("Erro ao consultar:", erro)

    finally:
        cursor.close()
        conexao.close()


def atualizar_leciona():
    print("\n--- ATUALIZAR RELACIONAMENTO ---")

    turma_antiga = input("ID atual da turma: ")
    professor_antigo = input("Matrícula atual do professor: ")

    nova_turma = input("Novo ID da turma: ")
    novo_professor = input("Nova matrícula do professor: ")

    conexao = conectar()
    cursor = conexao.cursor()

    try:
        cursor.execute("""
            UPDATE universidade.leciona
            SET id_turma = %s,
                mat_professor = %s
            WHERE id_turma = %s
              AND mat_professor = %s
        """, (
            int(nova_turma),
            novo_professor,
            int(turma_antiga),
            professor_antigo
        ))

        conexao.commit()

        if cursor.rowcount > 0:
            print("Relacionamento atualizado com sucesso!")
        else:
            print("Relacionamento não encontrado.")

    except Exception as erro:
        conexao.rollback()
        print("Erro ao atualizar:", erro)

    finally:
        cursor.close()
        conexao.close()


def excluir_leciona():
    print("\n--- EXCLUIR RELACIONAMENTO ---")

    id_turma = input("ID da turma: ")
    mat_professor = input("Matrícula do professor: ")

    conexao = conectar()
    cursor = conexao.cursor()

    try:
        cursor.execute("""
            DELETE FROM universidade.leciona
            WHERE id_turma = %s
              AND mat_professor = %s
        """, (int(id_turma), mat_professor))

        conexao.commit()

        if cursor.rowcount > 0:
            print("Relacionamento excluído com sucesso!")
        else:
            print("Relacionamento não encontrado.")

    except Exception as erro:
        conexao.rollback()
        print("Erro ao excluir:", erro)

    finally:
        cursor.close()
        conexao.close()


def menu():
    while True:
        print("\n===== CRUD DE LECIONA =====")
        print("1 - Cadastrar relacionamento")
        print("2 - Listar relacionamentos")
        print("3 - Atualizar relacionamento")
        print("4 - Excluir relacionamento")
        print("0 - Sair")

        opcao = input("Escolha uma opção: ")

        if opcao == "1":
            inserir_leciona()
        elif opcao == "2":
            listar_leciona()
        elif opcao == "3":
            atualizar_leciona()
        elif opcao == "4":
            excluir_leciona()
        elif opcao == "0":
            print("Encerrando o programa.")
            break
        else:
            print("Opção inválida.")


if __name__ == "__main__":
    menu()
