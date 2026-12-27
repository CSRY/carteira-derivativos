"""Visão Geral: divisão do patrimônio por classe, % recomendada por classe e Yield médio da carteira."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from alocacao import calcular_percentuais_atuais, calcular_aporte_necessario_classe
from database import (
    listar_ativos_cadastrados, calcular_resumo_carteira, obter_todos_percentuais_classe, salvar_percentual_classe,
    calcular_yield_medio_carteira, salvar_yield_manual, salvar_yield_ignorado,
)
from backend import cotacoes_estado, tarefas
from backend.util import numero

rotas = APIRouter(prefix="/visao-geral", tags=["visão geral"])


@rotas.get("")
def visao_geral():
    resumo = calcular_resumo_carteira(cotacoes_estado.precos())
    totais = resumo["totais_por_classe_exibicao"]
    total = resumo["total_geral"]
    atuais = calcular_percentuais_atuais(totais, total)
    recomendados = obter_todos_percentuais_classe()
    classes = []
    for c in sorted(totais):
        rec = recomendados.get(c)
        aporte = calcular_aporte_necessario_classe(totais[c], rec, total) if rec is not None else None
        classes.append({"classe": c, "valor_atual": totais[c], "pct_atual": atuais.get(c, 0.0), "pct_recomendada": rec,
                        "aporte": aporte, "internacional": "Internacional" in c, "margem_opcoes": "Margem p/ Opções" in c})
    return {"classes": classes, "total_geral": total,
            "soma_recomendada": sum(c["pct_recomendada"] or 0 for c in classes),
            "yield": calcular_yield_medio_carteira()}


class PctClasse(BaseModel):
    classe: str
    percentual: float | str


@rotas.put("/percentual")
def salvar_pct(p: PctClasse):
    v = numero(p.percentual, "o percentual", minimo=0, maximo=100)
    salvar_percentual_classe(p.classe, v)
    return {"ok": True}


class YieldManual(BaseModel):
    ticker: str
    valor: float | str


@rotas.put("/yield-manual")
def yield_manual(y: YieldManual):
    salvar_yield_manual(y.ticker, numero(y.valor, "o yield", minimo=0))
    return {"ok": True}


class Ignorar(BaseModel):
    ticker: str
    ignorar: bool


@rotas.put("/yield-ignorado")
def yield_ignorado(i: Ignorar):
    salvar_yield_ignorado(i.ticker, i.ignorar)
    return {"ok": True}


def iniciar_busca_indicadores(itens: list[dict], nome: str = "indicadores", usar_statusinvest: bool = True):
    """Busca indicadores (Fundamentus; Status Invest como complemento) em segundo plano."""
    from indicadores_acao import buscar_e_salvar_indicadores

    def trabalho(t):
        t.informar(f"Buscando indicadores de {len(itens)} ativo(s)...")
        r = buscar_e_salvar_indicadores(itens, callback_progresso=lambda i, total, tk: t.informar(f"Indicadores {i}/{total}: {tk}"),
                                        usar_statusinvest=usar_statusinvest)
        ok = len(r["sucesso"])
        msg = f"Indicadores atualizados para {ok} de {len(itens)} ativo(s)."
        if r["falhas"]:
            msg += f" Não encontrados (valores anteriores mantidos): {', '.join(sorted(r['falhas']))}."
        if r["erro"]:
            msg += f" A busca foi interrompida por um erro: {r['erro']}"
        return {**r, "mensagem": msg, "pendencias": bool(r["falhas"] or r["erro"])}

    return tarefas.iniciar(nome, trabalho)


def _itens(tickers: set[str] | None = None) -> list[dict]:
    return [{"ticker": a["ticker"], "tipo": "FII" if a["classe_nome"] == "FII" else "Ação BR"}
            for a in listar_ativos_cadastrados()
            if a["classe_nome"] in ("Ação", "FII") and (tickers is None or a["ticker"] in tickers)]


@rotas.post("/yield/buscar-pendentes")
def buscar_pendentes():
    pendentes = {p["ticker"] for p in calcular_yield_medio_carteira()["pendentes"]}
    itens = _itens(pendentes)
    if not itens:
        raise HTTPException(400, "Não há ativos pendentes de Yield no momento.")
    return iniciar_busca_indicadores(itens).json()


@rotas.post("/yield/atualizar-todos")
def atualizar_todos():
    itens = _itens()
    if not itens:
        raise HTTPException(400, "Não há Ações ou FIIs cadastrados para atualizar.")
    return iniciar_busca_indicadores(itens).json()
