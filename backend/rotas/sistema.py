"""Cabeçalho do app: saldo, backup, tema, avisos do dia, cotações e tarefas em segundo plano."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from database import obter_saldo_corretora, obter_configuracao, salvar_configuracao
from backend import tarefas, cotacoes_estado, atualizacoes
from backend.util import json_de

rotas = APIRouter(tags=["sistema"])


@rotas.get("/inicio")
def inicio():
    return {
        "saldo": obter_saldo_corretora(),
        "tema": obter_configuracao("tema_app") or "onix-ouro",
        "ultima_pagina": obter_configuracao("web_ultima_pagina") or "dashboard",
        "cotacoes": cotacoes_estado.status(),
        "atualizacao_automatica": atualizacoes.status(),
    }


@rotas.get("/saldo")
def saldo():
    return {"saldo": obter_saldo_corretora()}


class Preferencia(BaseModel):
    chave: str
    valor: str


PREFERENCIAS_PERMITIDAS = {"tema_app", "web_ultima_pagina"}


@rotas.put("/preferencias")
def salvar_preferencia(p: Preferencia):
    if p.chave not in PREFERENCIAS_PERMITIDAS and not p.chave.startswith("web_"):
        raise HTTPException(400, "Preferência desconhecida.")
    salvar_configuracao(p.chave, p.valor)
    return {"ok": True}


@rotas.get("/preferencias/{chave}")
def ler_preferencia(chave: str):
    if chave not in PREFERENCIAS_PERMITIDAS and not chave.startswith("web_"):
        raise HTTPException(400, "Preferência desconhecida.")
    return {"valor": obter_configuracao(chave)}


@rotas.post("/backup")
def backup():
    from backup import fazer_backup_manual
    return {"arquivo": str(fazer_backup_manual())}


@rotas.get("/alertas")
def alertas(marcar: bool = False):
    from alertas import listar_alertas, deve_mostrar_hoje, marcar_mostrado_hoje, tem_alertas, DIAS_WHEEL, DIAS_DATA_COM
    mostrar_hoje = deve_mostrar_hoje()
    dados = listar_alertas()
    if marcar:
        marcar_mostrado_hoje()
    return {**json_de(dados), "tem_alertas": tem_alertas(dados), "mostrar_hoje": mostrar_hoje,
            "dias_wheel": DIAS_WHEEL, "dias_data_com": DIAS_DATA_COM}


@rotas.get("/cotacoes/status")
def status_cotacoes():
    return cotacoes_estado.status()


@rotas.post("/cotacoes/atualizar")
def atualizar_cotacoes():
    t = cotacoes_estado.atualizar("manual")
    if t is None:
        raise HTTPException(400, "Cadastre ao menos um ativo antes de buscar cotações.")
    return t.json()


@rotas.get("/tarefas/{tarefa_id}")
def ver_tarefa(tarefa_id: str):
    t = tarefas.obter(tarefa_id)
    if not t:
        raise HTTPException(404, "Tarefa não encontrada (o app foi reaberto?).")
    return t.json()


@rotas.post("/tarefas/{tarefa_id}/parar")
def parar_tarefa(tarefa_id: str):
    t = tarefas.obter(tarefa_id)
    if not t:
        raise HTTPException(404, "Tarefa não encontrada.")
    t.parar.set()
    return t.json()
