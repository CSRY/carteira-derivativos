"""Cadastro: ativos da carteira, classes e sinalizadores Exterior / Margem para opções."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from database import (
    listar_classes, adicionar_classe, remover_classe, cadastrar_ativo, listar_ativos_cadastrados,
    remover_ativo_cadastrado, salvar_exterior_ativo, obter_todos_exterior, salvar_margem_opcoes_ativo,
    obter_todos_margem_opcoes, ativo_na_lista_margem, listar_ativos_sem_posicao,
)
from backend.util import json_de

rotas = APIRouter(prefix="/cadastro", tags=["cadastro"])


@rotas.get("")
def cadastro():
    exterior, margem = obter_todos_exterior(), obter_todos_margem_opcoes()
    ativos = [{**dict(a), "exterior": bool(exterior.get(a["ticker"])), "margem_opcoes": bool(margem.get(a["ticker"]))}
              for a in listar_ativos_cadastrados()]
    return {"ativos": json_de(ativos), "classes": json_de(listar_classes())}


@rotas.get("/na-lista-margem/{ticker}")
def na_lista(ticker: str):
    return {"na_lista": ativo_na_lista_margem(ticker.strip().upper())}


class NovoAtivo(BaseModel):
    ticker: str
    classe_id: int
    exterior: bool = False
    margem_opcoes: bool = False


@rotas.post("/ativos")
def novo(a: NovoAtivo):
    ticker = a.ticker.strip().upper()
    if not ticker:
        raise HTTPException(400, "Informe o ticker.")
    if a.exterior and a.margem_opcoes:
        raise HTTPException(400, "Um ativo internacional não serve como margem para opções.")
    cadastrar_ativo(ticker, a.classe_id)  # ValueError (já cadastrado) vira 400
    salvar_exterior_ativo(ticker, a.exterior)
    salvar_margem_opcoes_ativo(ticker, a.margem_opcoes)
    return {"ok": True}


class Sinalizadores(BaseModel):
    exterior: bool
    margem_opcoes: bool


@rotas.put("/ativos/{ticker}/sinalizadores")
def sinalizadores(ticker: str, s: Sinalizadores):
    if s.exterior and s.margem_opcoes:
        raise HTTPException(400, "Exterior e Margem para opções são mutuamente exclusivos.")
    salvar_exterior_ativo(ticker, s.exterior)
    salvar_margem_opcoes_ativo(ticker, s.margem_opcoes)
    return {"ok": True}


@rotas.delete("/ativos/{ativo_id}")
def remover(ativo_id: int):
    remover_ativo_cadastrado(ativo_id)
    return {"ok": True}


@rotas.get("/sem-posicao")
def sem_posicao():
    return json_de(listar_ativos_sem_posicao())


class Ids(BaseModel):
    ids: list[int]


@rotas.post("/remover-varios")
def remover_varios(i: Ids):
    for ativo_id in i.ids:
        remover_ativo_cadastrado(ativo_id)
    return {"removidos": len(i.ids)}


class Classe(BaseModel):
    nome: str


@rotas.post("/classes")
def nova_classe(c: Classe):
    if not c.nome.strip():
        raise HTTPException(400, "Informe o nome da classe.")
    adicionar_classe(c.nome.strip())
    return {"ok": True}


@rotas.delete("/classes/{classe_id}")
def apagar_classe(classe_id: int):
    remover_classe(classe_id)
    return {"ok": True}
