from conexao import conectar


def inserir_professor():
    print("\n--- CADASTRAR PROFESSOR ---")

    matricula = input("Matrícula (7 caracteres): ")
    cpf = input("CPF (ou Enter para deixar vazio): ")
    departamento = input("Departamento (ou Enter para deixar vazio): ")
    formacao = input("Formação (Graduação, Especialização, Mestrado ou Doutorado): ")
    data = input("Data de admissão (AAAA-MM-DD): ")
    jornada = input("Jornada (20h, 40h ou DE): ")
    salario = input("Salário (use ponto para decimais): ")

    cpf = cpf if cpf else None
    departamento = departamento if departamento else None
    data = data if data else None
    jornada = jornada if jornada else None
    salario = float(salario) if salario else None

    conexao = conectar()
    cursor = conexao.cursor()

    try:
        cursor.execute("""
            INSERT INTO universidade.professor
            (mat_professor, cpf, departamento, formacao,
             data_admissao, tipo_jornada_trabalho, salario)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (matricula, cpf, departamento, formacao,
              data, jornada, salario))

        conexao.commit()
        print("Professor cadastrado com sucesso!")

    except Exception as erro:
        conexao.rollback()
        print("Erro ao cadastrar professor:", erro)

    finally:
        cursor.close()
        conexao.close()


def listar_professores():
    conexao = conectar()
    cursor = conexao.cursor()

    try:
        cursor.execute("""
            SELECT mat_professor, cpf, departamento, formacao,
                   data_admissao, tipo_jornada_trabalho, salario
            FROM universidade.professor
            ORDER BY mat_professor
        """)

        professores = cursor.fetchall()

        if not professores:
            print("Nenhum professor encontrado.")

        for professor in professores:
            print(professor)

    except Exception as erro:
        print("Erro ao consultar professores:", erro)

    finally:
        cursor.close()
        conexao.close()


def atualizar_professor():
    matricula = input("Matrícula do professor: ")
    novo_salario = input("Novo salário: ")

    conexao = conectar()
    cursor = conexao.cursor()

    try:
        cursor.execute("""
            UPDATE universidade.professor
            SET salario = %s
            WHERE mat_professor = %s
        """, (float(novo_salario), matricula))

        conexao.commit()

        if cursor.rowcount > 0:
            print("Professor atualizado com sucesso!")
        else:
            print("Professor não encontrado.")

    except Exception as erro:
        conexao.rollback()
        print("Erro ao atualizar professor:", erro)

    finally:
        cursor.close()
        conexao.close()


def excluir_professor():
    matricula = input("Matrícula do professor que deseja excluir: ")

    conexao = conectar()
    cursor = conexao.cursor()

    try:
        cursor.execute("""
            DELETE FROM universidade.professor
            WHERE mat_professor = %s
        """, (matricula,))

        conexao.commit()

        if cursor.rowcount > 0:
            print("Professor excluído com sucesso!")
        else:
            print("Professor não encontrado.")

    except Exception as erro:
        conexao.rollback()
        print("Erro ao excluir professor:", erro)

    finally:
        cursor.close()
        conexao.close()


def menu():
    while True:
        print("\n===== CRUD DE PROFESSORES =====")
        print("1 - Cadastrar professor")
        print("2 - Listar professores")
        print("3 - Atualizar salário")
        print("4 - Excluir professor")
        print("0 - Sair")

        opcao = input("Escolha uma opção: ")

        if opcao == "1":
            inserir_professor()
        elif opcao == "2":
            listar_professores()
        elif opcao == "3":
            atualizar_professor()
        elif opcao == "4":
            excluir_professor()
        elif opcao == "0":
            break
        else:
            print("Opção inválida.")


if __name__ == "__main__":
    menu()
