"""Derivativos: posição real em opções, ajustes manuais e importação de notas de corretagem."""

import tempfile
from pathlib import Path

from fastapi.concurrency import run_in_threadpool
from fastapi import APIRouter, HTTPException, UploadFile, File
from pydantic import BaseModel

from database import (
    listar_opcoes, ajustar_quantidade_opcao, definir_quantidade_opcao, remover_opcao, listar_ativos_cadastrados,
    listar_ativos_wheel, remover_opcoes_vencidas, listar_classes,
)
from opcoes_utils import interpretar_ticker_opcao
from wheel_importacao import ajustar_ativo_base
from backend.servicos import nota
from backend.util import json_de

rotas = APIRouter(prefix="/derivativos", tags=["derivativos"])


@rotas.get("")
def posicao():
    removidas = remover_opcoes_vencidas(origem="real")
    opcoes = [dict(o) for o in listar_opcoes(origem="real")]
    ajustar_ativo_base(opcoes, listar_ativos_wheel(), [a["ticker"] for a in listar_ativos_cadastrados()])
    return {"opcoes": json_de(opcoes), "removidas_vencidas": json_de(removidas or []),
            "classes": json_de(listar_classes())}


class Ajuste(BaseModel):
    ticker: str
    quantidade: int
    operacao: str


@rotas.post("/ajustar")
def ajustar(a: Ajuste):
    ticker = a.ticker.strip().upper()
    if a.quantidade <= 0:
        raise HTTPException(400, "A quantidade deve ser um número inteiro positivo.")
    info = interpretar_ticker_opcao(ticker)  # ValueError -> 400
    remover_opcoes_vencidas(origem="real")
    ajustar_quantidade_opcao(ticker, a.quantidade if a.operacao == "Compra" else -a.quantidade, info, origem="real")
    return {"ok": True}


class Quantidade(BaseModel):
    quantidade: int


@rotas.put("/{ticker}/quantidade")
def definir(ticker: str, q: Quantidade):
    if q.quantidade == 0:
        remover_opcao(ticker, origem="real")
    else:
        definir_quantidade_opcao(ticker, q.quantidade, origem="real")
    return {"ok": True}


@rotas.delete("/{ticker}")
def apagar(ticker: str):
    remover_opcao(ticker, origem="real")
    return {"ok": True}


@rotas.post("/nota/analisar")
async def analisar_nota(arquivo: UploadFile = File(...)):
    if not (arquivo.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Selecione um arquivo PDF.")
    with tempfile.TemporaryDirectory() as pasta:
        caminho = Path(pasta) / "nota.pdf"
        caminho.write_bytes(await arquivo.read())
        try:
            # Em thread: a análise lê o PDF e busca strikes no Opções.net
            return await run_in_threadpool(nota.analisar, str(caminho), arquivo.filename)
        except ValueError:
            raise
        except Exception as e:
            raise HTTPException(400, f"Não foi possível ler {arquivo.filename}: {e}")


class Decisoes(BaseModel):
    previas: list[str] = []
    saldo_antigo: list[int] = []
    modo: str = "lancar_tudo"
    classes: dict[str, int | None] = {}
    valor_saldo: float | None = None
    marcar_exercicios: bool = False
    wheel: dict[str, dict] = {}


@rotas.post("/nota/{analise_id}/confirmar")
def confirmar_nota(analise_id: str, d: Decisoes):
    return nota.confirmar(analise_id, d.model_dump())
