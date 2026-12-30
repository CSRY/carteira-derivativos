"""Gastos: contas do mês (com repetição), pagos/vencidos, resumo do ano e planos de investimento (aportes)."""

from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from database import (
    CATEGORIAS_GASTOS, adicionar_gasto, atualizar_gasto, marcar_gasto_pago, remover_gasto, obter_gasto,
    listar_gastos_mes, calcular_resumo_gastos_mes, calcular_gastos_por_mes_ano, eh_investimento,
    calcular_resumo_investimentos, listar_aportes_para_dividir, registrar_aporte, listar_itens_aporte,
    dividir_quantidade_por_valor, calcular_resumo_carteira, listar_ativos_cadastrados,
)
from backend import cotacoes_estado
from backend.util import json_de, nao_encontrado

rotas = APIRouter(prefix="/gastos", tags=["gastos"])

FREQUENCIAS = {"mensal": 120, "semanal": 520}


def _precos_atuais(cotacoes: dict) -> tuple[dict, set]:
    """Preço unitário atual de cada ativo, igual ao 'Valor Atual' do Dashboard (ou preço médio sem cotação)."""
    precos, sem_cotacao = {}, set()
    for l in calcular_resumo_carteira(cotacoes or {})["linhas"]:
        preco = l["valor_atual"] / l["quantidade_total"] if l["quantidade_total"] > 0 else (l["preco_mercado"] or l["preco_medio"])
        if preco:
            precos[l["ticker"]] = preco
        if l["preco_mercado"] is None and l["valor_manual"] is None:
            sem_cotacao.add(l["ticker"])
    return precos, sem_cotacao


def _situacao(g: dict, hoje: str) -> str:
    if g["pago"]:
        return "pago"
    if g["data_vencimento"] < hoje:
        return "vencido"
    return "hoje" if g["data_vencimento"] == hoje else "a_pagar"


@rotas.get("")
def mes(ano: int, mes: int):
    hoje = date.today().isoformat()
    gastos = []
    lista = listar_gastos_mes(ano, mes)
    itens = listar_itens_aporte([g["id"] for g in lista])
    for g in lista:
        g = dict(g)
        g["situacao"] = _situacao(g, hoje)
        g["investimento"] = eh_investimento(g["categoria"])
        g["itens"] = itens.get(g["id"], [])
        gastos.append(g)
    resumo = calcular_resumo_gastos_mes(ano, mes)
    linhas_ano = calcular_gastos_por_mes_ano(ano)
    meses_com = sum(1 for l in linhas_ano if l["total"])
    total_ano = sum(l["total"] for l in linhas_ano)

    cotacoes = cotacoes_estado.precos()
    precos, sem_cotacao = _precos_atuais(cotacoes)
    inv = json_de(calcular_resumo_investimentos(precos))
    usados = {a for p in inv["planos"] for a in p["ativos"]}
    return {
        "gastos": json_de(gastos), "resumo": json_de(resumo), "ano": json_de(linhas_ano),
        "total_ano": total_ano, "media_ano": total_ano / max(1, meses_com),
        "aportes_ano": sum(l["aportes"] for l in linhas_ano),
        "investimentos": inv, "sem_cotacao": sorted(usados & sem_cotacao), "tem_cotacoes": bool(cotacoes),
        "categorias": CATEGORIAS_GASTOS, "ativos": sorted(a["ticker"] for a in listar_ativos_cadastrados()),
    }


class Gasto(BaseModel):
    descricao: str
    categoria: str | None = None
    valor: float
    data: str
    observacoes: str | None = None
    pago: bool = False
    repeticoes: int = 1
    frequencia: str = "mensal"


def _validar(g: Gasto):
    if not g.descricao.strip():
        raise HTTPException(400, "Informe o que é o gasto (ex: Fatura Nubank).")
    if abs(g.valor) == 0:
        raise HTTPException(400, "Informe um valor maior que zero (ex: 1.250,90).")
    try:
        date.fromisoformat(g.data)
    except ValueError:
        raise HTTPException(400, "Data inválida.")


@rotas.post("")
def novo(g: Gasto):
    _validar(g)
    limite = FREQUENCIAS.get(g.frequencia)
    if limite is None:
        raise HTTPException(400, "Frequência inválida.")
    if not 1 <= g.repeticoes <= limite:
        raise HTTPException(400, f"Informe de 1 a {limite} {'semanas' if g.frequencia == 'semanal' else 'meses'}.")
    adicionar_gasto(g.descricao.strip(), (g.categoria or "").strip() or "Outros", abs(g.valor), g.data, g.pago,
                    (g.observacoes or "").strip() or None, g.repeticoes, frequencia=g.frequencia)
    return {"ok": True}


@rotas.put("/{gasto_id}")
def editar(gasto_id: int, g: Gasto):
    _validar(g)
    if not obter_gasto(gasto_id):
        nao_encontrado("Gasto")
    atualizar_gasto(gasto_id, g.descricao.strip(), (g.categoria or "").strip() or "Outros", abs(g.valor), g.data,
                    (g.observacoes or "").strip() or None)
    return {"ok": True}


class Pago(BaseModel):
    pago: bool


@rotas.put("/{gasto_id}/pago")
def pago(gasto_id: int, p: Pago):
    marcar_gasto_pago(gasto_id, p.pago)
    return {"ok": True}


@rotas.delete("/{gasto_id}")
def remover(gasto_id: int, futuros: bool = False):
    remover_gasto(gasto_id, remover_recorrencia_futura=futuros)
    return {"ok": True}


@rotas.get("/{gasto_id}/aporte")
def aporte(gasto_id: int):
    g = obter_gasto(gasto_id)
    if not g:
        nao_encontrado("Gasto")
    outros = listar_aportes_para_dividir(gasto_id)
    meus = listar_itens_aporte([gasto_id]).get(gasto_id, [])
    juntos = [o for o in outros if o["na_mesma_compra"]]
    itens = []
    for i in meus:  # quantidade da compra inteira, não só a parte deste aporte
        qtd = i["quantidade"]
        if qtd and i["grupo"]:
            qtd += sum(x["quantidade"] or 0 for o in juntos for x in o["itens"]
                       if x["grupo"] == i["grupo"] and x["ticker"] == i["ticker"])
        itens.append({"ticker": i["ticker"], "quantidade": qtd, "preco": i["preco"]})
    return {"gasto": json_de({**g, "itens": meus}), "itens": itens, "outros": json_de(outros),
            "ativos": sorted(a["ticker"] for a in listar_ativos_cadastrados())}


class Divisao(BaseModel):
    quantidade: float
    valores: list[float]


@rotas.post("/dividir")
def dividir(d: Divisao):
    return dividir_quantidade_por_valor(d.quantidade, d.valores)


class ItemAporte(BaseModel):
    ticker: str
    quantidade: float | None = None
    preco: float | None = None


class Aporte(BaseModel):
    itens: list[ItemAporte] = []
    outros: list[int] = []
    aplicar_proximas: bool = False


@rotas.put("/{gasto_id}/aporte")
def salvar_aporte(gasto_id: int, a: Aporte):
    """Um ou vários ativos comprados com este aporte e, opcionalmente, com outros aportes junto."""
    ids = [gasto_id, *[i for i in a.outros if i != gasto_id]]
    for i in ids:
        g = obter_gasto(i)
        if not g:
            nao_encontrado("Gasto")
        if not eh_investimento(g["categoria"]):
            raise HTTPException(400, f"“{g['descricao']}” não é da categoria 'Investimento'.")
    vistos = set()
    for it in a.itens:
        t = it.ticker.strip().upper()
        if not t:
            raise HTTPException(400, "Escolha o ativo de cada linha (ou remova a linha vazia).")
        if t in vistos:
            raise HTTPException(400, f"{t} aparece duas vezes: junte numa linha só.")
        vistos.add(t)
        if (it.quantidade is None) != (it.preco is None):
            raise HTTPException(400, f"{t}: preencha a quantidade E o valor pago por cota (ou deixe os dois em branco).")
        if it.quantidade is not None and (it.quantidade <= 0 or it.preco <= 0):
            raise HTTPException(400, f"{t}: use números maiores que zero (ex: 48 cotas a 10,35).")
    if len(ids) > 1 and not any(it.quantidade for it in a.itens):
        raise HTTPException(400, "Para usar a compra em vários aportes, preencha a quantidade e o valor por cota.")
    registrar_aporte(ids, [it.model_dump() for it in a.itens], aplicar_proximas=a.aplicar_proximas)
    return {"ok": True}


@rotas.get("/exportar/lista")
def exportar(ano: int, mes: int | None = None):
    linhas = []
    for m in ([mes] if mes else range(1, 13)):
        lista = listar_gastos_mes(ano, m)
        itens = listar_itens_aporte([g["id"] for g in lista])
        for g in lista:
            linha = {k: g.get(k) for k in ("data_vencimento", "descricao", "categoria", "valor", "pago")}
            linha["itens"] = itens.get(g["id"], [])
            linhas.append(linha)
    return json_de(linhas)
