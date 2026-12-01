\# Sistema de Gerenciamento Universitário — Parte 1



\## 1. Descrição



Aplicação desenvolvida em Python integrada a um banco de dados PostgreSQL para gerenciamento de informações universitárias.



O projeto implementa operações CRUD (Create, Read, Update e Delete) nas tabelas usuario, professor, leciona e turma.



\## 2. Tecnologias utilizadas



\- Python

\- PostgreSQL

\- Psycopg2

\- Python-dotenv



\## 3. Estrutura do projeto



\- `main.py`: menu principal da aplicação.

\- `conexao.py`: conexão com o PostgreSQL.

\- `crud\_usuario.py`: operações CRUD de usuários.

\- `crud\_professor.py`: operações CRUD de professores.

\- `crud\_leciona.py`: operações CRUD de leciona.

\- `crud\_turma.py`: operações CRUD de turmas.

\- `.env`: configurações de conexão com o banco.

\- `requirements.txt`: dependências do projeto.



\## 4. Banco de dados



O projeto utiliza PostgreSQL e o esquema `universidade`, com as tabelas e relacionamentos definidos no arquivo SQL fornecido para a atividade.



\## 5. Como executar



1\. Instalar as dependências com `pip install -r requirements.txt`.

2\. Configurar as variáveis de conexão no arquivo `.env`.

3\. Ativar o ambiente virtual.

4\. Executar `python main.py`.



\## 6. Operações implementadas



\- Inserção de registros.

\- Consulta de registros.

\- Atualização de registros.

\- Exclusão de registros.



As quatro operações foram implementadas nas tabelas usuario, professor, leciona e turma e testadas no PostgreSQL local.



\## 7. Hospedagem



A versão local foi desenvolvida e testada com PostgreSQL. A configuração da hospedagem do banco na AWS e a conexão da aplicação com a instância hospedada devem ser concluídas para atender integralmente ao requisito de implantação.



