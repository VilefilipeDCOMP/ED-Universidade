from contextlib import contextmanager

from bson import ObjectId
from pymongo import DESCENDING, ReturnDocument
from pymongo.errors import DocumentTooLarge, WriteError

from .esquema import CONTROLE, DURAVEL, INT, TABELAS


def igualdade(campos, valores):
    return {campo: {"$eq": valor} for campo, valor in zip(campos, valores, strict=True)}


class Universidade:
    def __init__(self, banco):
        self.banco = banco.with_options(write_concern=DURAVEL)
        self.controle = self.banco[CONTROLE]
        self.registro = {"_id": "universidade"}

    @contextmanager
    def _exclusivo(self):
        token = str(ObjectId())
        estado = self.controle.find_one_and_update(
            {**self.registro, "dono": {"$exists": False}}, {"$set": {"dono": token}},
        )
        if estado is None:
            atual = self.controle.find_one(self.registro, {"dono": 1})
            if atual is None:
                raise ValueError("Execute primeiro com --inicializar.")
            if "dono" not in atual:
                raise ValueError("O banco acabou de ser liberado. Tente a operação novamente.")
            raise ValueError(f"Banco ocupado pela operação {atual['dono']}.")
        try:
            yield token, estado
        finally:
            # Uma operação interrompida com plano gravado mantém o bloqueio até a recuperação.
            self.controle.update_one(
                {**self.registro, "dono": token, "plano": {"$exists": False}},
                {"$unset": {"dono": ""}},
            )

    def recuperar(self, token):
        novo_token = str(ObjectId())
        estado = self.controle.find_one_and_update(
            {**self.registro, "dono": token}, {"$set": {"dono": novo_token}},
            return_document=ReturnDocument.AFTER,
        )
        if estado is None:
            raise ValueError("O identificador não corresponde à operação pendente.")
        if "plano" in estado:
            self._executar_plano(estado["plano"], novo_token)
        self.controle.update_one({**self.registro, "dono": novo_token}, {"$unset": {"dono": ""}})

    def _executar_plano(self, plano, token, *, primeira_tentativa=False):
        filtro = {**self.registro, "dono": token}
        for posicao, passo in enumerate(plano):
            colecao = self.banco[passo["tabela"]]
            alvo = {"_id": passo["_id"]}
            try:
                if "inserir" in passo:
                    colecao.update_one(alvo, {"$setOnInsert": passo["inserir"]}, upsert=True)
                elif "alterar" in passo:
                    colecao.update_one(alvo, {"$set": passo["alterar"]})
                else:
                    colecao.delete_one(alvo)
            except WriteError:
                # Uma rejeição confirmada na primeira escrita deixa os dados intactos.
                if primeira_tentativa and posicao == 0:
                    self.controle.update_one(filtro, {"$unset": {"plano": ""}})
                raise
        self.controle.update_one(filtro, {"$unset": {"plano": ""}})

    def _gravar(self, plano, token):
        try:
            self.controle.update_one({**self.registro, "dono": token}, {"$set": {"plano": plano}})
        except DocumentTooLarge as erro:
            raise ValueError("A operação excede o tamanho máximo do plano de gravação.") from erro
        self._executar_plano(plano, token, primeira_tentativa=True)

    def _buscar(self, nome, chave):
        filtro = igualdade(TABELAS[nome].chave, chave)
        documento = self.banco[nome].find_one(filtro)
        if documento is None:
            raise ValueError(f"Registro não encontrado em {nome}.")
        return documento

    def _validar_campos(self, nome, dados):
        desconhecidos = dados.keys() - TABELAS[nome].campos.keys()
        if desconhecidos:
            raise ValueError(f"Campos desconhecidos em {nome}: {', '.join(sorted(desconhecidos))}.")

    def _validar_referencias(self, nome, dados):
        for ref in TABELAS[nome].referencias:
            valores = tuple(dados.get(campo) for campo in ref.campos)
            if None in valores:
                continue  # A FK composta usa MATCH SIMPLE, o padrão do PostgreSQL.
            chave_propria = tuple(dados.get(campo) for campo in ref.campos_destino)
            if ref.destino == nome and valores == chave_propria:
                continue
            filtro = igualdade(ref.campos_destino, valores)
            if self.banco[ref.destino].find_one(filtro, {"_id": 1}) is None:
                raise ValueError(f"{nome}.{', '.join(ref.campos)} referencia um registro inexistente em {ref.destino}.")

    def _dependentes(self, nome, documento):
        for dependente, tabela in TABELAS.items():
            for ref in tabela.referencias:
                if ref.destino == nome:
                    valores = [documento[campo] for campo in ref.campos_destino]
                    filtro = igualdade(ref.campos, valores)
                    for registro in self.banco[dependente].find(filtro):
                        yield dependente, ref, registro

    def criar(self, nome, dados):
        tabela = TABELAS[nome]
        dados = dict(dados)
        self._validar_campos(nome, dados)
        with self._exclusivo() as (token, estado):
            campo = tabela.sequencia
            if campo and campo not in dados:
                maior = self.banco[nome].find_one({}, {campo: 1}, sort=[(campo, DESCENDING)])
                anterior = estado.get("sequencias", {}).get(nome, 0)
                proximo = max(anterior, maior[campo] if maior else 0) + 1
                if proximo > INT["maximum"]:
                    raise ValueError(f"A sequência de {nome} chegou ao limite de INT.")
                self.controle.update_one(self.registro, {"$set": {f"sequencias.{nome}": proximo}})
                dados[campo] = proximo
            self._validar_referencias(nome, dados)
            identificador = ObjectId()
            self._gravar([{"tabela": nome, "_id": identificador, "inserir": dados}], token)
        return {"_id": identificador, **dados}

    def consultar(self, nome, chave):
        with self._exclusivo():
            return self._buscar(nome, chave)

    def listar(self, nome):
        with self._exclusivo():
            return list(self.banco[nome].find().sort([(campo, 1) for campo in TABELAS[nome].chave]))

    def atualizar(self, nome, chave, dados):
        self._validar_campos(nome, dados)
        with self._exclusivo() as (token, _):
            atual = self._buscar(nome, chave)
            if not dados:
                return atual
            alteracoes = dict(dados)
            novo = {**atual, **alteracoes}
            plano = [{"tabela": nome, "_id": atual["_id"], "alterar": alteracoes}]
            if any(atual[campo] != novo[campo] for campo in TABELAS[nome].chave):
                for dependente, ref, registro in self._dependentes(nome, atual):
                    destinos = [novo[campo] for campo in ref.campos_destino]
                    propagacao = dict(zip(ref.campos, destinos, strict=True))
                    if nome == dependente and registro["_id"] == atual["_id"]:
                        if all(novo[campo] == atual[campo] for campo in ref.campos):
                            alteracoes.update(propagacao)
                    else:
                        plano.append({"tabela": dependente, "_id": registro["_id"], "alterar": propagacao})
            novo = {**atual, **alteracoes}
            self._validar_referencias(nome, novo)
            self._gravar(plano, token)
            return novo

    def _planejar_exclusao(self, nome, atual, plano):
        for dependente, ref, registro in self._dependentes(nome, atual):
            if nome == dependente and registro["_id"] == atual["_id"]:
                continue
            if ref.excluir == "restrito" or (
                ref.excluir == "nulo" and set(ref.campos).intersection(TABELAS[dependente].nao_nulos)
            ):
                raise ValueError(f"A exclusão de {nome} viola uma restrição em {dependente}.")
            if ref.excluir == "cascata":
                self._planejar_exclusao(dependente, registro, plano)
            else:
                plano.append({"tabela": dependente, "_id": registro["_id"],
                              "alterar": dict.fromkeys(ref.campos)})
        plano.append({"tabela": nome, "_id": atual["_id"]})

    def excluir(self, nome, chave):
        with self._exclusivo() as (token, _):
            atual = self._buscar(nome, chave)
            plano = []
            self._planejar_exclusao(nome, atual, plano)
            self._gravar(plano, token)
