from conexao import conectar

def inserir_usuario():
    cpf = input("CPF: ")
    nome = input("Nome: ")

    conexao = conectar()
    cursor = conexao.cursor()

    try:
        cursor.execute(
            """
            INSERT INTO universidade.usuario (cpf, nome)
            VALUES (%s, %s)
            """,
            (cpf, nome)
        )
        conexao.commit()
        print("Usuário cadastrado com sucesso!")
    except Exception as erro:
        conexao.rollback()
        print("Erro ao cadastrar:", erro)
    finally:
        cursor.close()
        conexao.close()


def listar_usuarios():
    conexao = conectar()
    cursor = conexao.cursor()

    try:
        cursor.execute(
            """
            SELECT cpf, nome
            FROM universidade.usuario
            ORDER BY nome
            """
        )

        usuarios = cursor.fetchall()

        if not usuarios:
            print("Nenhum usuário encontrado.")
        else:
            for usuario in usuarios:
                print(f"CPF: {usuario[0]} | Nome: {usuario[1]}")
    except Exception as erro:
        print("Erro ao consultar:", erro)
    finally:
        cursor.close()
        conexao.close()


def atualizar_usuario():
    cpf = input("CPF do usuário que deseja atualizar: ")
    novo_nome = input("Novo nome: ")

    conexao = conectar()
    cursor = conexao.cursor()

    try:
        cursor.execute(
            """
            UPDATE universidade.usuario
            SET nome = %s
            WHERE cpf = %s
            """,
            (novo_nome, cpf)
        )
        conexao.commit()

        if cursor.rowcount > 0:
            print("Usuário atualizado com sucesso!")
        else:
            print("Nenhum usuário encontrado com esse CPF.")
    except Exception as erro:
        conexao.rollback()
        print("Erro ao atualizar:", erro)
    finally:
        cursor.close()
        conexao.close()


def excluir_usuario():
    cpf = input("CPF do usuário que deseja excluir: ")

    conexao = conectar()
    cursor = conexao.cursor()

    try:
        cursor.execute(
            """
            DELETE FROM universidade.usuario
            WHERE cpf = %s
            """,
            (cpf,)
        )
        conexao.commit()

        if cursor.rowcount > 0:
            print("Usuário excluído com sucesso!")
        else:
            print("Nenhum usuário encontrado com esse CPF.")
    except Exception as erro:
        conexao.rollback()
        print("Erro ao excluir:", erro)
    finally:
        cursor.close()
        conexao.close()


def menu():
    while True:
        print("\n===== CRUD DE USUÁRIOS =====")
        print("1 - Cadastrar usuário")
        print("2 - Listar usuários")
        print("3 - Atualizar usuário")
        print("4 - Excluir usuário")
        print("0 - Sair")

        opcao = input("Escolha uma opção: ")

        if opcao == "1":
            inserir_usuario()
        elif opcao == "2":
            listar_usuarios()
        elif opcao == "3":
            atualizar_usuario()
        elif opcao == "4":
            excluir_usuario()
        elif opcao == "0":
            print("Encerrando o programa.")
            break
        else:
            print("Opção inválida.")


if __name__ == "__main__":
    menu()
