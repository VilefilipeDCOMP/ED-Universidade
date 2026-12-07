
from conexao import conectar


def inserir_turma():
    conn = conectar()
    if conn is None:
        return

    try:
        cursor = conn.cursor()

        print("\n--- CADASTRAR TURMA ---")
        cod_disc = input("Código da disciplina: ").strip()
        numero = int(input("Número da turma: "))
        ano = int(input("Ano: "))
        semestre = int(input("Semestre (1 ou 2): "))

        cursor.execute("""
            INSERT INTO universidade.turma
                (cod_disc, numero, ano, semestre)
            VALUES (%s, %s, %s, %s)
            RETURNING id_turma;
        """, (cod_disc, numero, ano, semestre))

        id_turma = cursor.fetchone()[0]
        conn.commit()

        print(f"\nTurma cadastrada com sucesso! ID: {id_turma}")

    except Exception as erro:
        conn.rollback()
        print("\nErro ao cadastrar turma:", erro)

    finally:
        conn.close()


def consultar_turmas():
    conn = conectar()
    if conn is None:
        return

    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id_turma, cod_disc, numero, ano, semestre
            FROM universidade.turma
            ORDER BY id_turma;
        """)

        turmas = cursor.fetchall()

        print("\n--- LISTA DE TURMAS ---")

        if not turmas:
            print("Nenhuma turma cadastrada.")
        else:
            for turma in turmas:
                print(
                    f"ID: {turma[0]} | "
                    f"Disciplina: {turma[1]} | "
                    f"Número: {turma[2]} | "
                    f"Ano: {turma[3]} | "
                    f"Semestre: {turma[4]}"
                )

    except Exception as erro:
        print("\nErro ao consultar turmas:", erro)

    finally:
        conn.close()


def atualizar_turma():
    conn = conectar()
    if conn is None:
        return

    try:
        cursor = conn.cursor()

        print("\n--- ATUALIZAR TURMA ---")
        id_turma = int(input("ID da turma que deseja atualizar: "))

        cod_disc = input("Novo código da disciplina: ").strip()
        numero = int(input("Novo número da turma: "))
        ano = int(input("Novo ano: "))
        semestre = int(input("Novo semestre (1 ou 2): "))

        cursor.execute("""
            UPDATE universidade.turma
            SET cod_disc = %s,
                numero = %s,
                ano = %s,
                semestre = %s
            WHERE id_turma = %s;
        """, (cod_disc, numero, ano, semestre, id_turma))

        if cursor.rowcount > 0:
            conn.commit()
            print("\nTurma atualizada com sucesso!")
        else:
            conn.rollback()
            print("\nNenhuma turma encontrada com esse ID.")

    except Exception as erro:
        conn.rollback()
        print("\nErro ao atualizar turma:", erro)

    finally:
        conn.close()


def excluir_turma():
    conn = conectar()
    if conn is None:
        return

    try:
        cursor = conn.cursor()

        print("\n--- EXCLUIR TURMA ---")
        id_turma = int(input("ID da turma que deseja excluir: "))

        confirmacao = input(
            "Tem certeza que deseja excluir essa turma? (s/n): "
        ).strip().lower()

        if confirmacao != "s":
            print("Exclusão cancelada.")
            return

        cursor.execute("""
            DELETE FROM universidade.turma
            WHERE id_turma = %s;
        """, (id_turma,))

        if cursor.rowcount > 0:
            conn.commit()
            print("\nTurma excluída com sucesso!")
            print("Atenção: registros relacionados em leciona e cursa "
                  "também podem ter sido excluídos.")
        else:
            conn.rollback()
            print("\nNenhuma turma encontrada com esse ID.")

    except Exception as erro:
        conn.rollback()
        print("\nErro ao excluir turma:", erro)

    finally:
        conn.close()


def menu():
    while True:
        print("\n========== CRUD DE TURMAS ==========")
        print("1 - Inserir turma")
        print("2 - Consultar turmas")
        print("3 - Atualizar turma")
        print("4 - Excluir turma")
        print("0 - Voltar")

        opcao = input("Escolha uma opção: ").strip()

        if opcao == "1":
            inserir_turma()
        elif opcao == "2":
            consultar_turmas()
        elif opcao == "3":
            atualizar_turma()
        elif opcao == "4":
            excluir_turma()
        elif opcao == "0":
            break
        else:
            print("Opção inválida. Tente novamente.")


if __name__ == "__main__":
    menu()
