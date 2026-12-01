
from crud_usuario import menu as menu_usuario
from crud_professor import menu as menu_professor
from crud_leciona import menu as menu_leciona
from crud_turma import menu as menu_turma


def menu_principal():
    while True:
        print("\n========== SISTEMA UNIVERSIDADE ==========")
        print("1 - Gerenciar usuários")
        print("2 - Gerenciar professores")
        print("3 - Gerenciar leciona")
        print("4 - Gerenciar turmas")
        print("0 - Sair")

        opcao = input("Escolha uma opção: ").strip()

        if opcao == "1":
            menu_usuario()
        elif opcao == "2":
            menu_professor()
        elif opcao == "3":
            menu_leciona()
        elif opcao == "4":
            menu_turma()
        elif opcao == "0":
            print("Encerrando o sistema.")
            break
        else:
            print("Opção inválida.")


if __name__ == "__main__":
    menu_principal()
