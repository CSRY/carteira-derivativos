"""Meus Ativos: lotes de compra/venda, posição, dados por classe (FII, Ação, Renda Fixa) e buscas automáticas."""

from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from database import (
    listar_ativos_cadastrados, adicionar_lote, listar_lotes, remover_lote, atualizar_lote, calcular_posicao_ativo,
    obter_periodo_fii, salvar_periodo_fii, obter_segmento_fii, salvar_segmento_fii, SEGMENTOS_FII,
    obter_resumo_ativo, salvar_resumo_ativo, obter_classe_acao, salvar_classe_acao, CLASSES_ACAO,
    obter_indicadores_acao, salvar_indicadores_acao, obter_valor_manual_ativo, salvar_valor_manual_ativo,
    listar_todos_os_lotes,
    obter_margem_opcoes_ativo, salvar_margem_opcoes_ativo, ativo_na_lista_margem, obter_exterior_ativo,
    info_lista_margem, NOMES_INDICADORES_ACAO,
)
from backend import tarefas
from backend.util import json_de, numero

rotas = APIRouter(prefix="/meus-ativos", tags=["meus ativos"])

STATUSINVEST = {"FII": "https://statusinvest.com.br/fundos-imobiliarios/{t}", "": "https://statusinvest.com.br/acoes/{t}"}


def _ativo(ticker: str) -> dict:
    a = next((x for x in listar_ativos_cadastrados() if x["ticker"] == ticker), None)
    if not a:
        raise HTTPException(404, f"Ativo {ticker} não está cadastrado.")
    return dict(a)


@rotas.get("")
def lista():
    return {"ativos": [{"ticker": a["ticker"], "classe": a["classe_nome"]} for a in listar_ativos_cadastrados()],
            "segmentos_fii": SEGMENTOS_FII, "classes_acao": CLASSES_ACAO}


@rotas.get("/historico")
def historico():
    return json_de(listar_todos_os_lotes())


@rotas.get("/{ticker}")
def detalhe(ticker: str):
    a = _ativo(ticker)
    classe = a["classe_nome"]
    pos = calcular_posicao_ativo(ticker)
    exterior = obter_exterior_ativo(ticker)
    if exterior:
        lista_margem = "internacional: não serve como margem"
    elif ativo_na_lista_margem(ticker):
        lista_margem = "na lista de margem importada"
    else:
        lista_margem = "fora da lista de margem" if info_lista_margem()[0] else ""
    d = {
        "ticker": ticker, "classe": classe, "posicao": pos, "lotes": json_de(listar_lotes(ticker)),
        "margem_opcoes": bool(obter_margem_opcoes_ativo(ticker)) and not exterior, "exterior": bool(exterior),
        "lista_margem": lista_margem, "resumo": obter_resumo_ativo(ticker) or "",
        "statusinvest": STATUSINVEST["FII" if classe == "FII" else ""].format(t=ticker.lower()),
    }
    if classe == "FII":
        d["fii"] = {"segmento": obter_segmento_fii(ticker), "periodos": json_de(obter_periodo_fii(ticker)) or {}}
    if classe == "Ação":
        ind = obter_indicadores_acao(ticker)
        d["acao"] = {"classe_acao": obter_classe_acao(ticker), "indicadores": json_de(ind) if ind else None, "nomes": NOMES_INDICADORES_ACAO}
    if classe == "Renda Fixa":
        reg = obter_valor_manual_ativo(ticker)
        d["renda_fixa"] = {"valor_atual": reg["valor_atual"] if reg else None,
                           "data_atualizacao": reg["data_atualizacao"] if reg else None}
    return d


class Lote(BaseModel):
    operacao: str
    data: str  # ISO
    preco: float | str
    quantidade: float | str


@rotas.post("/{ticker}/lotes")
def novo_lote(ticker: str, l: Lote):
    _ativo(ticker)
    if l.operacao not in ("Compra", "Venda"):
        raise HTTPException(400, "Operação deve ser Compra ou Venda.")
    try:
        date.fromisoformat(l.data)
    except ValueError:
        raise HTTPException(400, "Data inválida.")
    preco = numero(l.preco, "o preço")
    qtd = numero(l.quantidade, "a quantidade")
    if preco <= 0 or qtd <= 0 or qtd != int(qtd):
        raise HTTPException(400, "Preço deve ser positivo e quantidade um inteiro positivo.")
    adicionar_lote(ticker, l.operacao, l.data, preco, int(qtd))
    return {"ok": True}


class EdicaoLote(BaseModel):
    preco: float | str | None = None
    quantidade: float | str | None = None


@rotas.put("/lotes/{lote_id}")
def editar_lote(lote_id: int, e: EdicaoLote):
    if e.preco is not None:
        v = numero(e.preco, "o preço")
        if v <= 0:
            raise HTTPException(400, "Informe um preço positivo.")
        atualizar_lote(lote_id, preco=v)
    if e.quantidade is not None:
        v = numero(e.quantidade, "a quantidade")
        if v <= 0 or v != int(v):
            raise HTTPException(400, "Informe uma quantidade inteira positiva.")
        atualizar_lote(lote_id, quantidade=int(v))
    return {"ok": True}


@rotas.delete("/lotes/{lote_id}")
def apagar_lote(lote_id: int):
    remover_lote(lote_id)
    return {"ok": True}


class Valor(BaseModel):
    valor: str | float | bool | None = None


@rotas.put("/{ticker}/margem-opcoes")
def margem_opcoes(ticker: str, v: Valor):
    _ativo(ticker)
    if obter_exterior_ativo(ticker):
        raise HTTPException(400, "Ativo internacional não serve como margem.")
    salvar_margem_opcoes_ativo(ticker, bool(v.valor))
    return {"ok": True}


@rotas.put("/{ticker}/resumo")
def resumo(ticker: str, v: Valor):
    salvar_resumo_ativo(ticker, str(v.valor or "").strip())
    return {"ok": True}


@rotas.put("/{ticker}/segmento")
def segmento(ticker: str, v: Valor):
    if v.valor not in SEGMENTOS_FII:
        raise HTTPException(400, "Selecione um segmento válido.")
    salvar_segmento_fii(ticker, v.valor)
    return {"ok": True}


class Periodos(BaseModel):
    melhor_dia_compra: int | None = None
    periodo_compra_inicio: int | None = None
    periodo_compra_fim: int | None = None
    periodo_venda_inicio: int | None = None
    periodo_venda_fim: int | None = None


@rotas.put("/{ticker}/periodos")
def periodos(ticker: str, p: Periodos):
    for nome, dia in p.model_dump().items():
        if dia is not None and not 1 <= dia <= 31:
            raise HTTPException(400, f"Dia inválido ({dia}): use um número de 1 a 31.")
    if (p.periodo_compra_inicio is None) != (p.periodo_compra_fim is None):
        raise HTTPException(400, "Preencha os dois dias do período de compra, ou deixe ambos em branco.")
    if (p.periodo_venda_inicio is None) != (p.periodo_venda_fim is None):
        raise HTTPException(400, "Preencha os dois dias do período de venda, ou deixe ambos em branco.")
    salvar_periodo_fii(ticker, **p.model_dump())
    return {"ok": True}


@rotas.put("/{ticker}/classe-acao")
def classe_acao(ticker: str, v: Valor):
    if v.valor not in CLASSES_ACAO:
        raise HTTPException(400, "Selecione uma classe válida.")
    salvar_classe_acao(ticker, v.valor)
    return {"ok": True}


@rotas.put("/{ticker}/valor-renda-fixa")
def valor_renda_fixa(ticker: str, v: Valor):
    salvar_valor_manual_ativo(ticker, numero(v.valor, "o valor atual", minimo=0))
    return {"ok": True}


# ---------- buscas automáticas ----------

def _salvar_periodos_de(ticker: str, dados: dict) -> dict | None:
    from datas_fii import calcular_periodos_por_datas
    if not dados or "erro" in dados or not dados.get("data_com_dia") or not dados.get("pagamento_dia"):
        return None
    p = calcular_periodos_por_datas(dados["data_com_dia"], dados["pagamento_dia"])
    salvar_periodo_fii(ticker, **{k: p[k] for k in ("melhor_dia_compra", "periodo_compra_inicio", "periodo_compra_fim",
                                                   "periodo_venda_inicio", "periodo_venda_fim")})
    return p


@rotas.post("/{ticker}/buscar-datas-fii")
def buscar_datas_fii(ticker: str):
    from datas_fii import buscar_datas_fii as buscar

    def trabalho(t):
        t.informar(f"Buscando Data Com e Pagamento de {ticker}...")
        dados = buscar(ticker, headless=True)
        p = _salvar_periodos_de(ticker, dados)
        if not p:
            return {"pendencias": True, "mensagem": f"Não foi possível localizar a Data Com e/ou o Pagamento de {ticker}. "
                                                     "Você pode preencher os períodos manualmente."}
        return {"mensagem": f"{ticker} — Data Com: {dados['data_com_completa']} · Pagamento: {dados['pagamento_completa']}. "
                            f"Melhor dia de compra: {p['melhor_dia_compra']}; compra do dia {p['periodo_compra_inicio']} ao "
                            f"{p['periodo_compra_fim']}; venda do dia {p['periodo_venda_inicio']} ao {p['periodo_venda_fim']}."}

    return tarefas.iniciar("datas_fii", trabalho).json()


@rotas.post("/buscar-datas-fiis")
def buscar_datas_todos():
    from datas_fii import buscar_datas_todos_fiis
    tickers = sorted(a["ticker"] for a in listar_ativos_cadastrados() if a["classe_nome"] == "FII")
    if not tickers:
        raise HTTPException(400, "Cadastre ao menos um FII primeiro.")

    def trabalho(t):
        try:
            res = buscar_datas_todos_fiis(tickers, headless=True,
                                          callback_progresso=lambda i, n, tk: t.informar(f"Datas {i}/{n}: {tk}"))
        except Exception as e:
            res = {tk: {"erro": str(e)} for tk in tickers}
        ok = [tk for tk, d in res.items() if _salvar_periodos_de(tk, d)]
        falha = [tk for tk in res if tk not in ok]
        msg = f"{len(ok)} FII(s) atualizado(s)."
        if falha:
            msg += f" Sem dados para: {', '.join(falha)}."
        return {"mensagem": msg, "pendencias": bool(falha)}

    return tarefas.iniciar("datas_fii", trabalho).json()


@rotas.post("/{ticker}/buscar-indicadores")
def buscar_indicadores(ticker: str):
    from indicadores_acao import buscar_indicadores_acao

    def trabalho(t):
        t.informar(f"Buscando indicadores de {ticker}...")
        dados = buscar_indicadores_acao(ticker, headless=True)
        if not salvar_indicadores_acao(ticker, dados):
            return {"pendencias": True, "mensagem": f"Não foi possível obter os indicadores de {ticker} agora. Os valores anteriores foram mantidos."}
        ausentes = [k for k, v in dados.items() if v is None]
        return {"mensagem": f"Dados de {ticker} atualizados." + (f" Não encontrados: {', '.join(ausentes)}." if ausentes else "")}

    return tarefas.iniciar(f"indicadores_{ticker}", trabalho).json()


@rotas.post("/buscar-indicadores-acoes")
def buscar_indicadores_todas():
    from backend.rotas.visao_geral import iniciar_busca_indicadores
    itens = [{"ticker": a["ticker"], "tipo": "Ação BR"} for a in listar_ativos_cadastrados() if a["classe_nome"] == "Ação"]
    if not itens:
        raise HTTPException(400, "Cadastre ao menos uma ação primeiro.")
    return iniciar_busca_indicadores(itens).json()
