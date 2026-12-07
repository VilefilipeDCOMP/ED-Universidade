from dataclasses import dataclass

from pymongo.errors import CollectionInvalid, OperationFailure
from pymongo.write_concern import WriteConcern


CONTROLE = "_controle_integridade"
DURAVEL = WriteConcern(w="majority", j=True)


def texto(limite=None):
    regra = {"bsonType": "string"}
    if limite is not None:
        regra["maxLength"] = limite
    return regra


def inteiro(minimo, maximo, *tipos):
    return {"bsonType": list(tipos), "minimum": minimo, "maximum": maximo}


def enum(*valores):
    return {"bsonType": "string", "enum": list(valores)}


INT = inteiro(-(2**31), 2**31 - 1, "int")
SMALLINT = inteiro(-(2**15), 2**15 - 1, "int")
CPF = inteiro(-(10**13 - 1), 10**13 - 1, "int", "long")
MC = inteiro(-99, 99, "int")
MAT = texto(7)
DEPTO = texto(5)
DISC = texto(8)
DATA = {"bsonType": "date"}
REAL = {"bsonType": "double"}
CONTATOS = {"bsonType": "array", "items": {"bsonType": ["string", "null"]}}


@dataclass(frozen=True)
class Referencia:
    campos: tuple[str, ...]
    destino: str
    campos_destino: tuple[str, ...]
    excluir: str = "nulo"


def fk(campo, destino, chave, excluir="nulo"):
    return Referencia((campo,), destino, (chave,), excluir)


@dataclass(frozen=True)
class Tabela:
    chave: tuple[str, ...]
    campos: dict
    obrigatorios: tuple[str, ...] = ()
    unicos: tuple[tuple[str, ...], ...] = ()
    referencias: tuple[Referencia, ...] = ()
    sequencia: str | None = None

    @property
    def nao_nulos(self):
        return self.chave + self.obrigatorios

    def validador(self):
        propriedades = {"_id": {"bsonType": "objectId"}}
        datas = []
        for campo, regra in self.campos.items():
            propriedades[campo] = (
                regra if campo in self.nao_nulos else {"anyOf": [regra, {"bsonType": "null"}]}
            )
            if regra == DATA:
                valor = f"${campo}"
                datas.append({"$cond": [
                    {"$eq": [{"$type": valor}, "date"]},
                    {"$eq": [{"$mod": [{"$toLong": valor}, 86400000]}, 0]},
                    True,
                ]})
        schema = {"$jsonSchema": {
            "bsonType": "object", "required": ["_id", *self.nao_nulos],
            "additionalProperties": False, "properties": propriedades,
        }}
        if datas:
            return {"$and": [schema, {"$expr": {"$and": datas}}]}
        return schema


TABELAS = {
    "usuario": Tabela(("cpf",), {
        "cpf": CPF, "nome": texto(100), "data_nascimento": DATA,
        "email": CONTATOS, "telefone": CONTATOS, "login": texto(45), "senha": texto(32),
    }, obrigatorios=("nome",), unicos=(("login",),)),
    "professor": Tabela(("mat_professor",), {
        "mat_professor": MAT, "cpf": CPF, "departamento": DEPTO,
        "formacao": enum("Graduação", "Especialização", "Mestrado", "Doutorado"),
        "data_admissao": DATA, "tipo_jornada_trabalho": enum("20h", "40h", "DE"),
        "salario": REAL,
    }, unicos=(("cpf",),), referencias=(
        fk("cpf", "usuario", "cpf"), fk("departamento", "departamento", "cod_depto"),
    )),
    "departamento": Tabela(("cod_depto",), {
        "cod_depto": DEPTO, "nome": texto(50), "chefe": MAT,
        "orcamento": {**REAL, "minimum": 0, "exclusiveMinimum": True}, "comissal": REAL,
    }, obrigatorios=("nome",), referencias=(fk("chefe", "professor", "mat_professor"),)),
    "curso": Tabela(("idcurso",), {
        "idcurso": INT, "nome": texto(100), "grau": enum("Bacharelado", "Licenciatura Plena"),
        "turno": enum("Matutino", "Vespertino", "Noturno", "Turno Indefinido"),
        "campus": texto(100), "nivel": enum("Graduação", "Mestrado", "Doutorado", "Lato"),
    }, obrigatorios=("nome", "turno"), unicos=(("nome", "turno", "campus", "nivel"),),
        sequencia="idcurso"),
    "estudante": Tabela(("mat_estudante",), {
        "mat_estudante": MAT, "cpf": CPF, "mc": MC, "ano_ingresso": INT,
    }, unicos=(("cpf",),), referencias=(fk("cpf", "usuario", "cpf"),)),
    "vinculo": Tabela(("idvinculo",), {
        "idvinculo": INT, "mat_estudante": MAT, "curso": INT, "data_entrada": DATA,
        "status": enum("Ativo", "Cancelada", "Formando", "Graduado"), "data_saida": DATA,
    }, referencias=(fk("mat_estudante", "estudante", "mat_estudante"),
                    fk("curso", "curso", "idcurso")), sequencia="idvinculo"),
    "projeto": Tabela(("id_projeto",), {"id_projeto": INT, "descricao": texto()}),
    "plano": Tabela(("mat_estudante", "ano"), {
        "id_projeto": INT, "mat_professor": MAT, "mat_estudante": MAT, "ano": INT,
    }, referencias=(fk("id_projeto", "projeto", "id_projeto", "cascata"),
                    fk("mat_professor", "professor", "mat_professor"),
                    fk("mat_estudante", "estudante", "mat_estudante"))),
    "disciplina": Tabela(("cod_disc",), {
        "cod_disc": DISC, "nome": texto(40), "pre_req": DISC,
        "creditos": {**SMALLINT, "minimum": 1, "maximum": 11}, "depto_responsavel": DEPTO,
    }, obrigatorios=("nome",), referencias=(fk("pre_req", "disciplina", "cod_disc"),
                                             fk("depto_responsavel", "departamento", "cod_depto"))),
    "semestre": Tabela(("ano", "semestre"), {
        "ano": SMALLINT, "semestre": SMALLINT, "data_inicio": DATA, "data_fom": DATA,
    }),
    "sala": Tabela(("id_sala",), {"id_sala": INT, "descricao": texto()}, sequencia="id_sala"),
    "horario": Tabela(("id_horario",), {
        "id_horario": INT, "dia": texto(15), "slot": SMALLINT,
    }, obrigatorios=("dia", "slot"), sequencia="id_horario"),
    "turma": Tabela(("id_turma",), {
        "id_turma": INT, "cod_disc": DISC, "numero": INT, "ano": SMALLINT, "semestre": SMALLINT,
    }, obrigatorios=("cod_disc",), unicos=(("cod_disc", "numero", "semestre", "ano"),),
        referencias=(fk("cod_disc", "disciplina", "cod_disc", "cascata"),
                     Referencia(("ano", "semestre"), "semestre", ("ano", "semestre"), "restrito")),
        sequencia="id_turma"),
    "leciona": Tabela(("id_turma", "mat_professor"), {
        "id_turma": INT, "mat_professor": MAT,
    }, referencias=(fk("id_turma", "turma", "id_turma", "cascata"),
                    fk("mat_professor", "professor", "mat_professor", "cascata"))),
    "alocacao": Tabela(("id_turma", "id_horario"), {
        "id_turma": INT, "id_horario": INT, "id_sala": INT,
    }, unicos=(("id_horario", "id_sala"),)),
    "cursa": Tabela(("mat_estudante", "id_turma"), {
        "mat_estudante": MAT, "id_turma": INT, "nota": REAL,
    }, referencias=(fk("id_turma", "turma", "id_turma", "cascata"),
                    fk("mat_estudante", "estudante", "mat_estudante", "cascata"))),
}


def inicializar(banco):
    for nome, tabela in TABELAS.items():
        validador = tabela.validador()
        opcoes = {"validator": validador, "validationLevel": "strict", "validationAction": "error"}
        try:
            banco.create_collection(nome, **opcoes)
        except (CollectionInvalid, OperationFailure) as erro:
            if isinstance(erro, OperationFailure) and erro.code != 48:
                raise
            colecao = banco[nome]
            atual = colecao.options()
            configurado = all(atual.get(chave, "error" if chave == "validationAction" else "strict")
                               == valor for chave, valor in opcoes.items())
            if not configurado:
                if colecao.find_one({"$nor": [validador]}, {"_id": 1}):
                    raise ValueError(f"A coleção {nome} contém documentos incompatíveis com o esquema.")
                banco.command("collMod", nome, **opcoes)

        colecao = banco[nome]
        colecao.create_index(list(tabela.chave), name="pk", unique=True)
        for campos in tabela.unicos:
            filtro = {campo: {"$type": tabela.campos[campo]["bsonType"]} for campo in campos
                      if campo not in tabela.nao_nulos}
            colecao.create_index(list(campos), name="uq_" + "_".join(campos), unique=True,
                                 partialFilterExpression=filtro)

    # O registro de controle serializa o CRUD e armazena as sequências e uma eventual recuperação.
    banco[CONTROLE].with_options(write_concern=DURAVEL).update_one(
        {"_id": "universidade"}, {"$setOnInsert": {"sequencias": {}}}, upsert=True,
    )
