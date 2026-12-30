"""Comparação: indicadores das ações, FIIs e ETFs em carteira, premissas e revisão pela IA."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import comparacao_dados as cd
from database import obter_configuracao, salvar_configuracao
from formatacao import numero_br
from backend import tarefas
from backend.servicos import indicadores as ind

rotas = APIRouter(prefix="/comparacao", tags=["comparacao"])

_EXPLICACOES = {
    "acao": ("Retorno esperado = D.Y. projetado + crescimento de Peter Lynch [ROE × (1 − payout)], em IPCA + X pela "
             "equação de Fisher. Graham = √(22,5 × LPA × VPA); Bazin = dividendo médio de 5 anos ÷ taxa; P/VP justo = "
             "(ROE − g) ÷ (Ke − g), só bancos e seguradoras. Indicadores que não fazem sentido para a categoria de algum "
             "ativo marcado ficam bloqueados (🚫). ✎ = dois cliques para digitar (lucro em R$ bi, payout em %; vazio "
             "volta ao automático). 🤖 = valor da IA. Fontes: Fundamentus, Yahoo Finance, IBGE e Banco Central. "
             "Não é recomendação."),
    "fii": ("Dados do Fundamentus. Tipo automático por imóveis ÷ patrimônio (a IA corrige, ex.: fundo de fundos). "
            "Vacância, cap rate e nº de imóveis não valem para FIIs de papel e fundos de fundos. Preço teto = rendimento "
            "dos últimos 12 meses ÷ (Tesouro IPCA+ + prêmio). P/L, Graham e EV/EBITDA não se aplicam a FIIs."),
    "etf": ("Retornos pelos preços ajustados (Yahoo Finance); CDI do Banco Central. '12m − índice' compara com o índice "
            "do próprio ETF (S&P 500 e Bitcoin convertidos para reais). Sharpe = (retorno 12m − CDI) ÷ volatilidade. "
            "Taxa de administração e patrimônio vêm da IA. Prêmio/desconto = preço ÷ NAV − 1 (mesma data); NAV automático "
            "do site das gestoras que publicam (Investo, Nu Asset, Hashdex); para os outros, dois cliques em NAV ✎ "
            "para digitar o do site da gestora."),
}
_COLUNAS = {
    "acao": [("categoria", "Categoria", 0), ("setor", "Setor (Fundamentus)", 0)],
    "fii": [("categoria", "Tipo", 0), ("segmento", "Segmento", 0)],
    "etf": [("categoria", "Índice", 0), ("moeda", "Moeda", 0)],
}
_CHAVES = {"acao": "comparacao_acoes", "fii": "comparacao_fiis", "etf": "comparacao_etfs"}
_TICKERS = {"acao": cd.tickers_acoes_em_carteira, "fii": cd.tickers_fiis_em_carteira, "etf": cd.tickers_etfs_em_carteira}
_ATUALIZAR = {"acao": cd.atualizar_dados_acoes, "fii": cd.atualizar_dados_fiis, "etf": cd.atualizar_dados_etfs}


def _classe(classe: str) -> str:
    if classe not in ind.CLASSES:
        raise HTTPException(404, "Classe inexistente.")
    return classe


def metodo_lucro() -> str:
    return obter_configuracao("comparacao_metodo_lucro") or "ltm"


def parametros() -> dict:
    p = cd.obter_parametros()
    return {**p, "metodos": cd.METODOS_LUCRO, "metodo": metodo_lucro()}


@rotas.get("/meta")
def meta():
    return {c: ind.meta(c, _CHAVES[c], _COLUNAS[c], _EXPLICACOES[c]) for c in ind.CLASSES} | {
        "sub_aba": obter_configuracao("comparacao_sub_aba") or "0"}


@rotas.get("/parametros")
def ver_parametros():
    return parametros()


@rotas.get("/{classe}")
def dados(classe: str):
    classe = _classe(classe)
    if classe == "acao":
        r = cd.calcular_indicadores_acoes(metodo_lucro())
    elif classe == "fii":
        r = cd.calcular_indicadores_fiis()
    else:
        r = cd.calcular_indicadores_etfs()
    return {**ind.linhas(classe, r), "parametros": parametros(),
            "atualizando": bool(tarefas.em_andamento(f"comparacao_{classe}"))}


@rotas.post("/{classe}/atualizar")
def atualizar(classe: str):
    classe = _classe(classe)
    tickers = _TICKERS[classe]()
    if not tickers:
        raise HTTPException(400, "Não há ativos desta classe em carteira.")

    def rodar(t):
        r = _ATUALIZAR[classe](tickers, t.informar)
        falhas = r.get("falhas") or []
        msg = f"{len(tickers)} ativo(s) atualizados."
        if falhas:
            msg = "Não foi possível obter: " + "; ".join(f"{n}: {m[:120]}" for n, m in falhas)
        return {"mensagem": msg, "pendencias": bool(falhas)}

    return tarefas.iniciar(f"comparacao_{classe}", rodar).json()


class Preferencias(BaseModel):
    chave_config: str
    indicadores: list[str] | None = None
    desmarcados: list[str] | None = None


@rotas.put("/preferencias")
def preferencias(p: Preferencias):
    if not (p.chave_config.startswith("comparacao_") or p.chave_config.startswith("explorar_")):
        raise HTTPException(400, "Chave inválida.")
    ind.salvar_preferencias(p.chave_config, p.indicadores, p.desmarcados)
    return {"ok": True}


class Parametro(BaseModel):
    chave: str
    valor: float | None


@rotas.put("/parametro")
def parametro(p: Parametro):
    if p.chave not in ("ke", "taxa_bazin", "premio_fii", "tesouro_ipca"):
        raise HTTPException(400, "Parâmetro inválido.")
    if p.valor is None and p.chave != "tesouro_ipca":
        raise HTTPException(400, "Informe um valor.")
    if p.valor is not None and not 0 <= p.valor < 1:
        raise HTTPException(400, "Informe uma taxa entre 0% e 100%.")
    cd.salvar_parametro(p.chave, p.valor)
    return parametros()


class Texto(BaseModel):
    valor: str


@rotas.put("/metodo-lucro")
def metodo(t: Texto):
    if t.valor not in cd.METODOS_LUCRO:
        raise HTTPException(400, "Método inválido.")
    salvar_configuracao("comparacao_metodo_lucro", t.valor)
    return parametros()


@rotas.put("/sub-aba")
def sub_aba(t: Texto):
    salvar_configuracao("comparacao_sub_aba", t.valor if t.valor in ("0", "1", "2") else "0")
    return {"ok": True}


class Edicao(BaseModel):
    ticker: str
    chave: str
    texto: str


@rotas.put("/valor-manual")
def valor_manual(e: Edicao):
    ind.editar_valor_acao(e.ticker, e.chave, e.texto)  # ValueError -> 400
    return {"ok": True}


class Ligado(BaseModel):
    ligado: bool


@rotas.put("/usar-ia")
def usar_ia(l: Ligado):
    salvar_configuracao("comparacao_usar_ia", "1" if l.ligado else "0")
    return {"ok": True}


@rotas.get("/ia/info")
def ia_info():
    import ia_classificacao as ia
    acoes, _ = cd.carregar_dados("acao")
    return {"via_ponte": ia.usar_ponte(), "modelo": ia.MODELO, "tem_dados": bool(acoes),
            "acoes": len(cd.tickers_acoes_em_carteira()), "fiis": len(cd.tickers_fiis_em_carteira()),
            "etfs": len(cd.tickers_etfs_em_carteira()), "rodando": bool(tarefas.em_andamento("comparacao_ia"))}


class AtivosIa(BaseModel):
    tickers: list[str] | None = None


@rotas.post("/ia")
def analisar_ia(a: AtivosIa | None = None):
    """Revisão pelo Claude (API: cobrada na conta do usuário; ou pela Ponte Claude). tickers: só esses ativos."""
    tickers = [t.strip().upper() for t in (a.tickers if a and a.tickers else []) if t.strip()] or None

    def rodar(t):
        import ia_classificacao as ia
        r = ia.analisar_carteira(t.informar, tickers)
        salvar_configuracao("comparacao_usar_ia", "1")
        tesouro = r.get("tesouro") or {}
        msg = (f"{', '.join(tickers)} revisado(s) pela IA." if tickers
               else f"Revisados: {r['acoes']} ações, {r['fiis']} FIIs e {r['etfs']} ETFs.")
        if r.get("navs_oficiais"):
            msg += f" NAV oficial de {r['navs_oficiais']} ETF(s) baixado do site da gestora."
        if r.get("navs"):
            msg += f" NAV de {r['navs']} ETF(s) obtido pela IA."
        if r.get("navs_recusados"):
            msg += f" NAV recusado: {'; '.join(r['navs_recusados'])}."
        if r.get("navs_faltando"):
            msg += (f" Ainda sem NAV: {', '.join(r['navs_faltando'])} — a gestora bloqueia acesso automático"
                    + (" e a Ponte não pesquisa na web" if r.get("via_ponte") else " e a IA não achou fonte com data")
                    + "; digite o NAV do site da gestora no ✎ da coluna NAV.")
        if tesouro.get("taxa_real_pct") is not None:
            msg += f" Tesouro: {tesouro.get('titulo')} a IPCA + {numero_br(tesouro['taxa_real_pct'], 2)}% ({tesouro.get('data')})."
        if r.get("via_ponte"):
            msg += " Classificação feita pela Ponte Claude."
        else:
            msg += f" Buscas na web: {r['buscas']} · tokens: {r['tokens']['entrada']} entrada / {r['tokens']['saida']} saída."
        return {"mensagem": msg + " Valores da IA aparecem com 🤖; o que você digitar (✎) continua valendo sobre a IA."}

    return tarefas.iniciar("comparacao_ia", rodar).json()


@rotas.get("/ia/chave")
def ver_chave():
    import ia_classificacao as ia
    chave = ia.obter_chave_api()
    return {"definida": bool(chave), "final": chave[-4:] if chave else None, "via_ponte": ia.usar_ponte()}


class Chave(BaseModel):
    chave: str | None


@rotas.put("/ia/chave")
def salvar_chave(c: Chave):
    """A chave fica só no banco local (carteira.db). Vazio = Ponte Claude ou ANTHROPIC_API_KEY."""
    import ia_classificacao as ia
    ia.salvar_chave_api((c.chave or "").strip() or None)
    return ver_chave()
