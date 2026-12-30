"""
Resumo de cada ativo da carteira escrito pelo Claude pela Ponte Claude (claude_ponte.py), a mesma
ponte da classificação da carteira: o que a empresa faz, o que o FII ou ETF tem na carteira, etc.

Vai para a IA só o ticker, a classe e o nome/setor do catálogo -- nada de quantidade, preço ou valores.
A ponte não busca na web: o texto vem do conhecimento do modelo e é guardado com a data.
"""

from database import (
    conectar, listar_ativos_cadastrados, calcular_posicao_ativo, salvar_resumo_ia,
)

POR_PEDIDO = 30
ESPERA_S = 900

TAREFA = """Escreva, em português do Brasil, um resumo de cada ativo da carteira de um investidor pessoa física brasileiro.
Para cada ativo, 1 a 2 parágrafos curtos (até ~120 palavras no total), conforme o tipo:
- Ação / Small Cap / BDR: o que a empresa faz, de onde vem a receita, principais negócios e mercados.
- FII: tipo do fundo (tijolo, papel/CRI, fundo de fundos, híbrido), gestora e o que tem na carteira
  (segmento dos imóveis, perfil dos CRIs/indexadores, principais inquilinos ou regiões, se conhecidos).
- ETF: índice que replica, gestora e o que tem dentro (tipo de ativo, país, principais componentes ou setores).
- Renda Fixa / Tesouro: o que é o título, o indexador e como rende.
Seja factual e neutro: nada de recomendação de compra ou venda. Não invente números; evite cifras que
mudam com o tempo (cotação, dividend yield). Se não conhecer bem o ativo, diga isso em uma frase em vez de inventar.
Inclua todos os ativos enviados, com o mesmo ticker. Formato:
{"ativos": [{"ticker": "", "resumo": ""}]}"""


class ErroResumo(Exception):
    pass


def ativos_em_carteira() -> list[str]:
    return sorted(a["ticker"] for a in listar_ativos_cadastrados()
                  if (calcular_posicao_ativo(a["ticker"]) or {}).get("quantidade_total", 0) > 0)


def _dados_para_ia(tickers: list[str]) -> list[dict]:
    classes = {a["ticker"]: a["classe_nome"] for a in listar_ativos_cadastrados()}
    conn = conectar()
    cat = {r["ticker"]: dict(r) for r in conn.execute(
        f"SELECT ticker, empresa, setor, tipo FROM catalogo_ativos WHERE ticker IN ({','.join('?' * len(tickers))})",
        tickers).fetchall()} if tickers else {}
    conn.close()
    return [{"ticker": t, "classe": classes.get(t), "nome": (cat.get(t) or {}).get("empresa"),
             "setor": (cat.get(t) or {}).get("setor"), "tipo": (cat.get(t) or {}).get("tipo")} for t in tickers]


def gerar_resumos(tickers: list[str], informar=None) -> dict:
    """Pede os resumos à Ponte Claude (em pedidos de até POR_PEDIDO ativos) e salva. {"salvos", "faltaram"}."""
    from claude_ponte import perguntar

    tickers = sorted({t.upper() for t in tickers})
    if not tickers:
        raise ErroResumo("Nenhum ativo em carteira para resumir.")
    salvos, faltaram = [], []
    lotes = [tickers[i:i + POR_PEDIDO] for i in range(0, len(tickers), POR_PEDIDO)]
    for n, lote in enumerate(lotes, 1):
        if informar:
            parte = f" (parte {n} de {len(lotes)})" if len(lotes) > 1 else ""
            informar(f"Pedido enviado{parte}: abra a Ponte Claude e clique em Responder.")
        try:
            r = perguntar(TAREFA, {"ativos": _dados_para_ia(lote)}, formato="json", espera=ESPERA_S)
        except TimeoutError:
            raise ErroResumo("A Ponte Claude não respondeu em 15 minutos. Abra o app, ligue a ponte e tente de novo."
                             + (f" {len(salvos)} resumo(s) já foram salvos." if salvos else ""))
        except RuntimeError as e:
            raise ErroResumo(f"Ponte Claude: {e}")
        itens = r.get("ativos") if isinstance(r, dict) else r if isinstance(r, list) else None
        if not isinstance(itens, list):
            raise ErroResumo("A Ponte Claude devolveu um formato inesperado. Tente de novo.")
        recebidos = {}
        for a in itens:
            if isinstance(a, dict) and isinstance(a.get("resumo"), str) and a["resumo"].strip():
                recebidos[str(a.get("ticker", "")).strip().upper()] = a["resumo"]
        for t in lote:
            if t in recebidos:
                salvar_resumo_ia(t, recebidos[t])
                salvos.append(t)
            else:
                faltaram.append(t)
    return {"salvos": salvos, "faltaram": faltaram}
