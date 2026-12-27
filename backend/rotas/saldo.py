"""Saldo da corretora: extrato de movimentações, correção do saldo e saldo projetado."""

from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from database import (
    listar_movimentacoes_saldo, adicionar_movimentacao_saldo, atualizar_movimentacao_saldo,
    remover_movimentacao_saldo, obter_saldo_corretora, corrigir_saldo_corretora, calcular_saldo_projetado,
)
from backend.util import json_de

rotas = APIRouter(prefix="/saldo-corretora", tags=["saldo"])

ORIGENS = {"inicial": "Saldo inicial", "ajuste": "Ajuste", "manual": "Manual", "nota": "Nota",
           "wheel": "Exercício Wheel", "gasto": "Gasto pago"}


@rotas.get("")
def extrato():
    movs = [dict(m) for m in listar_movimentacoes_saldo()]
    saldo = 0.0
    for m in movs:
        saldo += m["valor"]
        m["saldo_apos"] = round(saldo, 2)
        m["origem_nome"] = ORIGENS.get(m["origem"], m["origem"])
    try:
        projecao, erro = json_de(calcular_saldo_projetado()), None
    except Exception as e:  # projeção é informativa: não impede o extrato
        projecao, erro = None, str(e)
    return {
        "saldo": obter_saldo_corretora(), "movimentacoes": json_de(list(reversed(movs))),
        "entradas": sum(m["valor"] for m in movs if m["valor"] > 0),
        "saidas": -sum(m["valor"] for m in movs if m["valor"] < 0),
        "projecao": projecao, "erro_projecao": erro,
    }


def _validar(data_iso: str, descricao: str | None = None):
    try:
        date.fromisoformat(data_iso)
    except ValueError:
        raise HTTPException(400, "Data inválida.")
    if descricao is not None and not descricao.strip():
        raise HTTPException(400, "Informe uma descrição.")


class Correcao(BaseModel):
    saldo: float
    data: str


@rotas.post("/corrigir")
def corrigir(c: Correcao):
    _validar(c.data)
    diferenca = corrigir_saldo_corretora(c.saldo, c.data)
    return {"diferenca": diferenca, "saldo": obter_saldo_corretora()}


class Movimentacao(BaseModel):
    data: str
    descricao: str
    valor: float


@rotas.post("/movimentacoes")
def nova(m: Movimentacao):
    _validar(m.data, m.descricao)
    if m.valor == 0:
        raise HTTPException(400, "Informe um valor maior que zero (ex: 1.500,00).")
    adicionar_movimentacao_saldo(m.data, m.descricao.strip(), m.valor, origem="manual")
    return {"saldo": obter_saldo_corretora()}


@rotas.put("/movimentacoes/{mov_id}")
def editar(mov_id: int, m: Movimentacao):
    _validar(m.data, m.descricao)
    if m.valor == 0:
        raise HTTPException(400, "Informe um valor maior que zero (ex: 1.500,00).")
    atualizar_movimentacao_saldo(mov_id, m.data, m.descricao.strip(), m.valor)
    return {"saldo": obter_saldo_corretora()}


@rotas.delete("/movimentacoes/{mov_id}")
def remover(mov_id: int):
    remover_movimentacao_saldo(mov_id)
    return {"saldo": obter_saldo_corretora()}
