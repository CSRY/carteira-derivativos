"""Dividendos: agenda de proventos, recebidos por mês e por ativo, previsão do próximo mês e busca automática."""

from datetime import date, datetime, timedelta

from fastapi import APIRouter, HTTPException

from database import (
    listar_ativos_cadastrados, obter_proventos_ticker, salvar_provento, calcular_posicao_ativo,
    listar_proventos_com_quantidades,
)
from formatacao import data_br_para_iso
from backend import tarefas

rotas = APIRouter(prefix="/dividendos", tags=["dividendos"])


def _cards(proventos: list[dict]) -> dict:
    hoje = date.today()
    h = hoje.isoformat()
    um_ano = (hoje - timedelta(days=365)).isoformat()
    validos = [p for p in proventos if p["qtd"] > 0]
    soma = lambda ls: round(sum(p["total"] for p in ls), 2)
    garantido = [p for p in validos if not p["recebido"] and not p["estimado"]]
    previsto = [p for p in validos if not p["recebido"] and p["estimado"]]
    recebidos = [p for p in validos if p["recebido"]]
    mes = [p for p in recebidos if p["pagamento"][:7] == h[:7]]
    doze = [p for p in recebidos if p["pagamento"] > um_ano]
    ano = [p for p in recebidos if p["pagamento"][:4] == h[:4]]
    ano_passado = [p for p in recebidos if p["pagamento"][:4] == str(hoje.year - 1)]
    a_receber_mes = soma([p for p in validos if not p["recebido"] and p["pagamento"][:7] == h[:7]])
    return {
        "garantido": {"valor": soma(garantido), "qtd": len(garantido)},
        "previsto": {"valor": soma(previsto), "qtd": len(previsto)},
        "mes": {"valor": soma(mes), "qtd": len(mes), "a_receber": a_receber_mes},
        "doze": {"valor": soma(doze), "qtd": len(doze), "media": round(soma(doze) / 12, 2)},
        "ano": {"valor": soma(ano), "qtd": len(ano), "ano_passado": soma(ano_passado), "ano_anterior": hoje.year - 1},
    }


def _agenda(proventos: list[dict]) -> list[dict]:
    hoje = date.today()
    h = hoje.isoformat()
    itens = [p for p in proventos if p["qtd"] > 0 and (not p["recebido"] or (p["data_com"] and p["data_com"] >= h))]
    for p in itens:
        if p["estimado"] and p["data_com"]:
            dias = (date.fromisoformat(p["data_com"]) - hoje).days
            p["situacao"] = f"Data com {'hoje' if dias == 0 else f'em {dias} dia(s)'} — tenha o ativo até {p['data_com'][8:10]}/{p['data_com'][5:7]}"
            p["cor"] = "negativo" if dias <= 3 else "alerta"
        else:
            dias = (date.fromisoformat(p["pagamento"]) - hoje).days
            p["situacao"] = f"Garantido — pagamento {'hoje' if dias == 0 else f'em {dias} dia(s)'}"
            p["cor"] = "positivo"
    return itens


def _recebidos(proventos: list[dict]) -> dict:
    hoje = date.today()
    um_ano = (hoje - timedelta(days=365)).isoformat()
    recebidos = [p for p in proventos if p["recebido"] and p["qtd"] > 0]
    por_ativo = {}
    for p in recebidos:
        a = por_ativo.setdefault(p["ticker"], {"ticker": p["ticker"], "classe": p["classe"], "doze": 0.0, "total": 0.0,
                                                "pagamentos": 0, "ultimo": ""})
        a["total"] += p["total"]
        a["pagamentos"] += 1
        a["ultimo"] = max(a["ultimo"], p["pagamento"])
        if p["pagamento"] > um_ano:
            a["doze"] += p["total"]
    soma_doze = sum(a["doze"] for a in por_ativo.values())
    for a in por_ativo.values():
        a["media"] = a["doze"] / 12
        a["pct"] = a["doze"] / soma_doze * 100 if soma_doze else None
    meses = []
    ano, mes = hoje.year, hoje.month
    for _ in range(24):
        meses.append(f"{ano:04d}-{mes:02d}")
        mes -= 1
        if mes == 0:
            ano, mes = ano - 1, 12
    meses.reverse()
    por_mes = {k: 0.0 for k in meses}
    for p in recebidos:
        if p["pagamento"][:7] in por_mes:
            por_mes[p["pagamento"][:7]] += p["total"]
    valores = [round(por_mes[k], 2) for k in meses]
    media12 = [round(sum(valores[i - 11:i + 1]) / 12, 2) if i >= 11 else None for i in range(len(valores))]
    return {"por_ativo": sorted(por_ativo.values(), key=lambda a: (-a["doze"], -a["total"])),
            "meses": meses, "valores": valores, "media12": media12, "soma_doze": soma_doze}


@rotas.get("")
def dividendos():
    proventos = listar_proventos_com_quantidades()
    t = tarefas.em_andamento("dividendos")
    return {"proventos": proventos, "cards": _cards(proventos), "agenda": _agenda([dict(p) for p in proventos]),
            "recebidos": _recebidos(proventos), "buscando": t.json() if t else None}


def _ultimo_pago(ticker: str, hoje_iso: str) -> dict | None:
    candidatos = []
    for item in obter_proventos_ticker(ticker):
        try:
            pag = data_br_para_iso(item.get("pagamento"))
        except (ValueError, AttributeError, TypeError):
            continue
        if pag <= hoje_iso and item.get("valor") is not None:
            candidatos.append((pag, item))
    return max(candidatos, key=lambda c: c[0])[1] if candidatos else None


@rotas.get("/previsao")
def previsao(classe: str = "Todas"):
    """Estimativa do próximo mês: último valor pago por cota × quantidade de hoje (valor imaginário)."""
    ativos = listar_ativos_cadastrados()
    classes = sorted({a["classe_nome"] for a in ativos})
    if classe != "Todas":
        ativos = [a for a in ativos if a["classe_nome"] == classe]
    hoje_iso = datetime.now().strftime("%Y-%m-%d")
    linhas, total = [], 0.0
    for a in sorted(ativos, key=lambda a: a["ticker"]):
        qtd = calcular_posicao_ativo(a["ticker"])["quantidade_total"]
        if qtd <= 0:
            continue
        ultimo = _ultimo_pago(a["ticker"], hoje_iso)
        estimado = round(qtd * ultimo["valor"], 2) if ultimo else None
        total += estimado or 0
        linhas.append({"ticker": a["ticker"], "classe": a["classe_nome"], "quantidade": qtd,
                       "ultimo_valor": ultimo["valor"] if ultimo else None,
                       "data_ultimo": ultimo.get("pagamento") if ultimo else None, "estimado": estimado})
    return {"linhas": linhas, "total": round(total, 2), "classes": classes}


@rotas.post("/atualizar")
def atualizar():
    from proventos import buscar_proventos_todos
    ativos = [dict(a) for a in listar_ativos_cadastrados()]
    if not ativos:
        raise HTTPException(400, "Cadastre ao menos um ativo primeiro.")

    def trabalho(t):
        resultados = buscar_proventos_todos(ativos, headless=True,
                                            callback_progresso=lambda i, n, tk: t.informar(f"Proventos {i}/{n}: {tk}"))
        for ticker, distribuicoes in resultados.items():
            if not isinstance(distribuicoes, list):
                continue
            for item in distribuicoes:
                if isinstance(item, dict):
                    salvar_provento(ticker, item.get("tipo"), item.get("data_com"), item.get("pagamento"), item.get("valor"))
        return {"mensagem": f"Dados de dividendos atualizados para {len(ativos)} ativo(s)."}

    return tarefas.iniciar("dividendos", trabalho).json()
