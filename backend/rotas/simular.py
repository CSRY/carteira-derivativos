"""Simular: posição simulada em opções, simulação monetária e consulta de margem no simulador da B3."""

import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from database import (
    listar_opcoes, ajustar_quantidade_simulada, definir_quantidade_simulada, definir_preco_simulado,
    calcular_resultado_financeiro_simulado, existe_posicao_simulada, copiar_posicao_real_para_simulada,
    remover_opcao, listar_ativos_cadastrados, listar_ativos_wheel, obter_saldo_corretora,
)
from opcoes_utils import interpretar_ticker_opcao
from wheel_importacao import ajustar_ativo_base
from strikes_opcoes_net import buscar_strikes
from backend import tarefas
from backend.util import json_de

rotas = APIRouter(prefix="/simular", tags=["simular"])

_TIPOS = {"calls": "CALL", "puts": "PUT"}


@rotas.get("")
def posicao(filtro: str = "ambas"):
    if not existe_posicao_simulada():
        copiar_posicao_real_para_simulada()
    opcoes = [dict(o) for o in listar_opcoes(origem="simulada", tipo_opcao=_TIPOS.get(filtro))]
    ajustar_ativo_base(opcoes, listar_ativos_wheel(), [a["ticker"] for a in listar_ativos_cadastrados()])
    return {
        "opcoes": json_de(opcoes),
        "resultado": calcular_resultado_financeiro_simulado(),
        "saldo_corretora": obter_saldo_corretora(),
    }


@rotas.get("/strikes")
def strikes():
    """Strike real (Opções.net) de cada opção da simulação; carregado à parte para não atrasar a tabela."""
    if os.environ.get("CARTEIRA_SEM_REDE") == "1":
        return {}
    opcoes = [dict(o) for o in listar_opcoes(origem="simulada")]
    ajustar_ativo_base(opcoes, listar_ativos_wheel(), [a["ticker"] for a in listar_ativos_cadastrados()])
    return buscar_strikes(opcoes)


class Ajuste(BaseModel):
    ticker: str
    quantidade: int
    operacao: str
    preco: float | None = None


def _aplicar(ticker: str, delta: int, preco: float | None):
    info = interpretar_ticker_opcao(ticker)  # ValueError -> 400
    ajustar_quantidade_simulada(ticker, delta, info)
    if preco is not None:
        if preco < 0:
            raise HTTPException(400, "O preço não pode ser negativo.")
        definir_preco_simulado(ticker, preco)


@rotas.post("/ajustar")
def ajustar(a: Ajuste):
    if a.quantidade <= 0:
        raise HTTPException(400, "A quantidade deve ser um número inteiro positivo.")
    ticker = a.ticker.strip().upper()
    _aplicar(ticker, a.quantidade if a.operacao == "Compra" else -a.quantidade, a.preco)
    return {"ok": True}


class Valor(BaseModel):
    valor: float


@rotas.put("/{ticker}/quantidade")
def quantidade(ticker: str, v: Valor):
    n = int(v.valor)
    if n == 0:
        remover_opcao(ticker, origem="simulada")
    else:
        definir_quantidade_simulada(ticker, n)
    return {"ok": True}


@rotas.put("/{ticker}/preco")
def preco(ticker: str, v: Valor):
    if v.valor < 0:
        raise HTTPException(400, "Informe um preço válido (ex: 2,50).")
    definir_preco_simulado(ticker, v.valor)
    return {"ok": True}


@rotas.delete("/{ticker}")
def remover(ticker: str):
    remover_opcao(ticker, origem="simulada")
    return {"ok": True}


@rotas.post("/resetar")
def resetar():
    copiar_posicao_real_para_simulada()
    return {"total": len(listar_opcoes(origem="simulada"))}


class Ordem(BaseModel):
    ticker: str
    operacao: str
    quantidade: int
    preco: float


class Fila(BaseModel):
    ordens: list[Ordem]


@rotas.post("/aplicar-fila")
def aplicar_fila(f: Fila):
    ignoradas = []
    for o in f.ordens:
        try:
            _aplicar(o.ticker.strip().upper(), o.quantidade if o.operacao == "Compra" else -o.quantidade, o.preco)
        except ValueError:
            ignoradas.append(o.ticker)
    return {"aplicadas": len(f.ordens) - len(ignoradas), "ignoradas": ignoradas}


@rotas.get("/validar/{ticker}")
def validar(ticker: str):
    interpretar_ticker_opcao(ticker.strip().upper())
    return {"ok": True}


@rotas.post("/margem-b3")
def margem_b3(filtro: str = "ambas"):
    opcoes = [dict(o) for o in listar_opcoes(origem="simulada", tipo_opcao=_TIPOS.get(filtro))]
    if not opcoes:
        raise HTTPException(400, "Não há opções para consultar com o filtro atual. Ajuste o filtro ou adicione posições.")
    ajustar_ativo_base(opcoes, listar_ativos_wheel(), [a["ticker"] for a in listar_ativos_cadastrados()])

    def rodar(t):
        from automacao_b3 import consultar_margem_b3, montar_opcoes_para_b3
        t.informar("Consultando o simulador de margem da B3...")
        r = consultar_margem_b3(montar_opcoes_para_b3(opcoes), headless=True, informar=t.informar)
        if "erro" in r:
            raise RuntimeError(r["erro"])
        return r

    return tarefas.iniciar("margem_b3", rodar).json()
