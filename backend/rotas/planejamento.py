"""Planejamento de rolagem: semanas de vencimento (Opções.net) e o plano de compra/venda de cada rolagem."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from database import (
    salvar_vencimentos_planejamento, listar_vencimentos_planejamento, obter_primeiro_vencimento_apos,
    obter_ou_criar_rolagem, salvar_observacoes_rolagem, obter_rolagem, adicionar_operacao_planejamento,
    remover_operacao_planejamento, listar_operacoes_rolagem, calcular_resumo_rolagem,
    listar_operacoes_planejamento_mes,
)
from backend import tarefas
from backend.util import json_de

rotas = APIRouter(prefix="/planejamento", tags=["planejamento"])


@rotas.get("")
def mes(ano: int, mes: int):
    venc = [dict(v) for v in listar_vencimentos_planejamento(ano, mes)]
    sequencia = list(venc)
    if venc:
        proximo = obter_primeiro_vencimento_apos(venc[-1]["data_iso"])
        if proximo:
            sequencia.append({**dict(proximo), "proximo_mes": True})
    ops = sorted((dict(o) for o in listar_operacoes_planejamento_mes(ano, mes)),
                 key=lambda o: (o["data_origem"], o["tipo"], o["ticker"]))
    pagar = sum((o["valor"] or 0) * o["quantidade"] for o in ops if o["tipo"] == "Compra")
    receber = sum((o["valor"] or 0) * o["quantidade"] for o in ops if o["tipo"] != "Compra")
    for o in ops:
        o["total"] = o["valor"] * o["quantidade"] if o["valor"] is not None else None
    return {
        "semanas": json_de(sequencia), "operacoes": json_de(ops),
        "total_pagar": pagar, "total_receber": receber, "saldo": receber - pagar,
        "busca": (lambda t: t.json() if t else None)(tarefas.ultima("semanas_opcoes_net")),
    }


@rotas.post("/buscar-semanas")
def buscar_semanas():
    def rodar(t):
        from opcoes_net import buscar_semanas_vencimento
        t.informar("Consultando o Opções.net (grade de BOVA11)...")
        vencimentos = buscar_semanas_vencimento(headless=True)
        if not vencimentos:
            raise RuntimeError("Não foi possível localizar os vencimentos semanais na página.")
        salvar_vencimentos_planejamento(vencimentos)
        return {"mensagem": f"{len(vencimentos)} vencimento(s) semanal(is) atualizados.", "total": len(vencimentos)}

    return tarefas.iniciar("semanas_opcoes_net", rodar).json()


def _rolagem(rid: int) -> dict:
    ops = {}
    for tipo in ("Compra", "Venda"):
        ls = [dict(o) for o in listar_operacoes_rolagem(rid, tipo=tipo)]
        for o in ls:
            o["total"] = o["valor"] * o["quantidade"] if o["valor"] is not None else None
        ops[tipo] = json_de(ls)
    r = obter_rolagem(rid) or {}
    return {"id": rid, "observacoes": r.get("observacoes") or "", "compras": ops["Compra"], "vendas": ops["Venda"],
            "resumo": calcular_resumo_rolagem(rid)}


@rotas.get("/rolagem")
def rolagem(origem: str, destino: str):
    return _rolagem(obter_ou_criar_rolagem(origem, destino))


class Operacao(BaseModel):
    tipo: str
    ticker: str
    quantidade: int
    valor: float | None = None


@rotas.post("/rolagem/{rid}/operacoes")
def incluir(rid: int, o: Operacao):
    if not o.ticker.strip():
        raise HTTPException(400, "Preencha ao menos o Ticker e a Quantidade.")
    if o.quantidade <= 0:
        raise HTTPException(400, "Informe uma quantidade inteira positiva.")
    if o.valor is not None and o.valor < 0:
        raise HTTPException(400, "Informe um valor válido (ex: 2,45) ou deixe em branco.")
    adicionar_operacao_planejamento(rid, "Compra" if o.tipo == "Compra" else "Venda", o.ticker.strip().upper(),
                                    o.quantidade, o.valor)
    return _rolagem(rid)


@rotas.delete("/rolagem/{rid}/operacoes/{op_id}")
def tirar(rid: int, op_id: int):
    remover_operacao_planejamento(op_id)
    return _rolagem(rid)


class Obs(BaseModel):
    observacoes: str


@rotas.put("/rolagem/{rid}/observacoes")
def observacoes(rid: int, o: Obs):
    salvar_observacoes_rolagem(rid, o.observacoes.strip())
    return {"ok": True}
