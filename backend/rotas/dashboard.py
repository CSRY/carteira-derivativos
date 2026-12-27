"""Dashboard: resumo da carteira com cotações, % recomendada por ativo e simulação de aporte."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from alocacao import calcular_alocacao_aporte
from database import (
    listar_ativos_cadastrados, atualizar_percentual_recomendado, calcular_resumo_carteira,
    obter_configuracao, salvar_configuracao, MARGEM_RECOMENDACAO_PADRAO,
    obter_segmento_fii, SEGMENTOS_FII, obter_todos_percentuais_classe,
)
from backend import cotacoes_estado
from backend.util import numero

rotas = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _margem() -> float:
    try:
        return float(obter_configuracao("margem_recomendacao", str(MARGEM_RECOMENDACAO_PADRAO)))
    except (TypeError, ValueError):
        return MARGEM_RECOMENDACAO_PADRAO


def _cor(l: dict) -> str | None:
    if l["preco_mercado"] is None:
        return "alerta"
    if "Compra" in (l["recomendacao"] or ""):
        return "positivo"
    if "Venda" in (l["recomendacao"] or ""):
        return "negativo"
    if l["aporte_necessario"] is not None:
        return "positivo" if l["aporte_necessario"] >= 0 else "negativo"
    return None


@rotas.get("")
def resumo():
    margem = _margem()
    r = calcular_resumo_carteira(cotacoes_estado.precos(), margem)
    for l in r["linhas"]:
        l["cor"] = _cor(l)
        l["segmento_fii"] = obter_segmento_fii(l["ticker"]) if l["classe"] == "FII" else None
    return {**r, "margem": margem, "segmentos_fii": SEGMENTOS_FII, "cotacoes": cotacoes_estado.status()}


class Margem(BaseModel):
    margem: float | str


@rotas.put("/margem")
def salvar_margem(m: Margem):
    salvar_configuracao("margem_recomendacao", str(numero(m.margem, "a margem", minimo=0)))
    return {"ok": True}


class Percentual(BaseModel):
    ticker: str
    percentual: float | str | None = None


@rotas.put("/percentual")
def salvar_percentual(p: Percentual):
    pct = numero(p.percentual, "o percentual", permitir_vazio=True) or 0.0
    if not 0 <= pct < 100:
        raise HTTPException(400, "O percentual deve ser um número entre 0 e 99,99.")
    ativo = next((a for a in listar_ativos_cadastrados() if a["ticker"] == p.ticker), None)
    if not ativo:
        raise HTTPException(404, "Ativo não encontrado.")
    atualizar_percentual_recomendado(ativo["id"], pct)
    return {"ok": True}


class Aporte(BaseModel):
    valor: float | str


@rotas.post("/aporte")
def simular_aporte(a: Aporte):
    valor = numero(a.valor, "o valor do aporte")
    if valor <= 0:
        raise HTTPException(400, "Informe um valor de aporte positivo.")
    pct_classe = obter_todos_percentuais_classe()
    if not pct_classe:
        raise HTTPException(400, "Defina as % recomendadas por classe na aba 'Visão Geral' primeiro.")
    resumo_ = calcular_resumo_carteira(cotacoes_estado.precos(), _margem())
    por_classe = calcular_alocacao_aporte(resumo_["totais_por_classe_exibicao"], pct_classe, valor)
    linhas_por_classe = {}
    for l in resumo_["linhas"]:
        linhas_por_classe.setdefault(l["classe_exibicao"], []).append(l)

    classes = []
    for classe, v in sorted(por_classe.items(), key=lambda i: i[1], reverse=True):
        if v <= 0.01:
            continue
        ativos = linhas_por_classe.get(classe, [])
        pct_ativo = {l["ticker"]: l["percentual_recomendado"] for l in ativos if (l["percentual_recomendado"] or 0) > 0}
        itens = []
        if pct_ativo:
            atuais = {l["ticker"]: l["valor_atual"] for l in ativos}
            itens = [{"ticker": t, "percentual": pct_ativo[t], "valor": round(x, 2)}
                     for t, x in sorted(calcular_alocacao_aporte(atuais, pct_ativo, v).items(),
                                        key=lambda i: i[1], reverse=True) if x > 0.01]
        classes.append({"classe": classe, "percentual": pct_classe.get(classe), "valor": round(v, 2), "ativos": itens})
    return {"classes": classes}
