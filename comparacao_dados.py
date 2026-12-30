"""
Dados da aba Comparação (Ações, FIIs e ETFs) -- só ativos em carteira.

De onde vem cada coisa (o que dá para ler de páginas públicas é lido; o resto fica para a IA):
  Fundamentus (detalhes do papel) .... cotação, valor de mercado, P/L, P/VP, EV/EBITDA, EV/EBIT, ROE, ROIC,
                                        margens, liquidez corrente, dívida líquida, crescimento da receita,
                                        D.Y., lucro/receita de 12 e 3 meses, setor; nos FIIs: D.Y., P/VP,
                                        FFO, rendimento distribuído, vacância, cap rate, nº de imóveis...
  Yahoo Finance ....................... lucro e fluxo de caixa livre por ano, dividendos por ano, preços
                                        dos ETFs e dos índices (Ibovespa, S&P 500, Bitcoin, dólar)
  Banco Central (SGS) ................. CDI diário
  IBGE (SIDRA) ........................ IPCA de 12 meses
  IA (ia_classificacao.py) ............ categoria do setor, Basileia, inadimplência, eficiência, índice
                                        combinado, consenso de lucro, taxa/patrimônio dos ETFs, Tesouro IPCA+

AÇÕES -- retorno esperado em IPCA + X:
  papéis = valor de mercado ÷ cotação (funciona para units); LPA = lucro projetado ÷ papéis;
  DPA = LPA × payout médio; D.Y. = DPA ÷ cotação; g = ROE × (1 − payout) (Peter Lynch);
  nominal = D.Y. + g; real = (1 + nominal) ÷ (1 + IPCA) − 1 (Fisher).
"""

import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import requests

from database import conectar, obter_configuracao, salvar_configuracao, obter_todos_exterior

URL_DETALHES = "https://www.fundamentus.com.br/detalhes.php?papel={ticker}"
URL_IPCA_12M = "https://apisidra.ibge.gov.br/values/t/1737/n1/all/v/2265/p/last%201"
URL_CDI = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.12/dados"
PAUSA_S = 0.4
ANOS_PAYOUT = 4
ANOS_DIVIDENDO_MEDIO = 5

METODOS_LUCRO = {"ltm": "Últimos 12 meses", "tri4": "Último trimestre × 4"}
CLASSES_NAO_ACAO = {"FII", "ETF", "Renda Fixa", "BDR"}

# Parâmetros editáveis na tela (valores em fração)
PARAMETROS_PADRAO = {
    "taxa_bazin": 0.06,       # dividendo mínimo desejado no preço teto de Bazin
    "ke": 0.16,               # retorno exigido no P/VP justo
    "tesouro_ipca": None,     # taxa real do Tesouro IPCA+ (a IA preenche; você pode digitar)
    "premio_fii": 0.025,      # prêmio sobre o Tesouro no preço teto de FII
}

# ---------- Categorias e o que NÃO faz sentido em cada uma ----------

CATEGORIAS_ACAO = ["Bancos", "Seguradoras", "Elétricas e saneamento", "Commodities", "Varejo",
                   "Indústria", "Tecnologia e crescimento", "Outros"]
_EV = {"ev_ebitda", "earnings_yield", "div_liq_ebitda"}
IGNORAR_ACAO = {
    "Bancos": _EV | {"roic", "liquidez_corrente", "margem_ebit", "fcf_yield"},
    "Seguradoras": _EV | {"roic", "liquidez_corrente", "margem_ebit", "fcf_yield"},
    "Elétricas e saneamento": {"peg"},
    "Commodities": {"p_l", "peg"},
    "Varejo": {"bazin", "margem_bazin"},
    "Indústria": set(),
    "Tecnologia e crescimento": {"graham", "margem_graham", "bazin", "margem_bazin", "p_vp"},
    "Outros": set(),
}
SO_PARA_ACAO = {
    "basileia": {"Bancos"}, "inadimplencia": {"Bancos"}, "eficiencia": {"Bancos"},
    "indice_combinado": {"Seguradoras"},
    "pvp_justo": {"Bancos", "Seguradoras"}, "preco_pvp_justo": {"Bancos", "Seguradoras"},
    "margem_pvp_justo": {"Bancos", "Seguradoras"},
}

CATEGORIAS_FII = ["Tijolo", "Papel", "Híbrido", "Fundo de fundos"]
_SO_IMOVEIS = {"vacancia", "cap_rate", "qtd_imoveis"}
IGNORAR_FII = {"Tijolo": set(), "Papel": _SO_IMOVEIS, "Híbrido": set(), "Fundo de fundos": _SO_IMOVEIS}
SO_PARA_FII = {}

INDICES_ETF = {"CDI": "CDI", "IBOV": "Ibovespa", "SP500": "S&P 500 em reais",
               "BTC": "Bitcoin em reais", "OUTRO": "Sem índice disponível"}
CATEGORIAS_ETF = list(INDICES_ETF.values())
IGNORAR_ETF = {c: set() for c in CATEGORIAS_ETF}
SO_PARA_ETF = {}

# Indicadores a PRIORIZAR em cada categoria (★ na tela), conforme a tabela por setor combinada
PRIORIZAR_ACAO = {
    "Bancos": {"roe", "p_vp", "p_l", "basileia", "pvp_justo", "preco_pvp_justo", "margem_pvp_justo",
               "inadimplencia", "eficiencia"},
    "Seguradoras": {"roe", "p_l", "indice_combinado", "payout", "payout_12m"},
    "Elétricas e saneamento": {"ev_ebitda", "div_liq_ebitda", "bazin", "margem_bazin", "payout", "payout_12m"},
    "Commodities": {"ev_ebitda", "div_liq_ebitda", "fcf_yield", "p_vp"},
    "Varejo": {"margem_ebit", "margem_liquida", "roic", "div_liq_ebitda", "liquidez_corrente", "fcf_yield"},
    "Indústria": {"roic", "ev_ebitda", "p_l", "graham", "margem_graham"},
    "Tecnologia e crescimento": {"cresc_receita_5a", "peg", "roic", "margem_ebit", "margem_liquida"},
    "Outros": set(),
}
_FII_BASE = {"p_vp", "dy_12m", "liquidez", "ffo_yield"}
PRIORIZAR_FII = {
    "Tijolo": _FII_BASE | {"vacancia", "cap_rate"},
    "Híbrido": _FII_BASE | {"vacancia", "cap_rate"},
    "Papel": set(_FII_BASE),
    "Fundo de fundos": {"p_vp", "dy_12m", "liquidez"},
}
_ETF_BASE = {"vs_cdi", "vs_ibov", "sharpe", "taxa_adm", "vs_indice", "premio_nav"}
PRIORIZAR_ETF = {c: set(_ETF_BASE) for c in CATEGORIAS_ETF}

# Subsetor/setor do Fundamentus -> categoria automática (a IA corrige depois)
_MAPA_SUBSETOR = [
    ("Bancos", "Bancos"), ("Intermediários Financeiros", "Bancos"),
    ("Seguradoras", "Seguradoras"), ("Previdência", "Seguradoras"),
    ("Energia Elétrica", "Elétricas e saneamento"), ("Água e Saneamento", "Elétricas e saneamento"),
    ("Gás", "Elétricas e saneamento"),
    ("Minerais Metálicos", "Commodities"), ("Siderurgia", "Commodities"), ("Petróleo", "Commodities"),
    ("Exploração, Refino", "Commodities"), ("Papel e Celulose", "Commodities"),
    ("Petroquímicos", "Commodities"), ("Açucar e Alcool", "Commodities"), ("Agricultura", "Commodities"),
    ("Carnes", "Commodities"), ("Mineração", "Commodities"),
    ("Comércio", "Varejo"), ("Tecidos, Vestuário", "Varejo"), ("Eletrodomésticos", "Varejo"),
    ("Produtos Diversos", "Varejo"), ("Alimentos", "Varejo"),
    ("Programas", "Tecnologia e crescimento"), ("Computadores", "Tecnologia e crescimento"),
    ("Tecnologia", "Tecnologia e crescimento"),
    ("Máquinas", "Indústria"), ("Motores", "Indústria"), ("Material Rodoviário", "Indústria"),
    ("Material de Transporte", "Indústria"), ("Construção", "Indústria"), ("Incorporações", "Indústria"),
    ("Armas", "Indústria"), ("Químicos", "Indústria"),
]


def categoria_automatica_acao(subsetor: str | None, setor: str | None) -> str:
    for texto in (subsetor or "", setor or ""):
        for trecho, categoria in _MAPA_SUBSETOR:
            if trecho.lower() in texto.lower():
                return categoria
    return "Outros"


def indicador_aplica(chave: str, categoria: str | None, ignorar: dict, so_para: dict) -> bool:
    if categoria and chave in ignorar.get(categoria, set()):
        return False
    return chave not in so_para or categoria in so_para[chave]


# ---------- Banco ----------

def _criar_tabelas(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS comparacao_dados (
            ticker TEXT NOT NULL, tipo TEXT NOT NULL, dados TEXT NOT NULL, data_atualizacao TEXT,
            PRIMARY KEY (ticker, tipo)
        )
    """)
    conn.execute("CREATE TABLE IF NOT EXISTS comparacao_manual (ticker TEXT PRIMARY KEY, lucro_projetado REAL, payout REAL)")
    # NAV (valor patrimonial da cota) dos ETFs: automático (gestoras) ou digitado; o digitado vale até ser apagado
    conn.execute("""CREATE TABLE IF NOT EXISTS etf_nav (
        ticker TEXT PRIMARY KEY, nav REAL NOT NULL, data TEXT NOT NULL, fonte TEXT NOT NULL, manual INTEGER NOT NULL DEFAULT 0)""")
    # versões anteriores buscavam o preço teórico na B3, que proíbe coleta automatizada
    if conn.execute("DELETE FROM etf_nav WHERE manual = 0 AND fonte LIKE 'B3%'").rowcount:
        conn.commit()


def _salvar_dados(tipo: str, dados_por_ticker: dict):
    conn = conectar()
    _criar_tabelas(conn)
    agora = datetime.now().isoformat(timespec="seconds")
    conn.executemany(
        "INSERT OR REPLACE INTO comparacao_dados (ticker, tipo, dados, data_atualizacao) VALUES (?, ?, ?, ?)",
        [(t, tipo, json.dumps(d), agora) for t, d in dados_por_ticker.items() if d])
    conn.commit()
    conn.close()


def carregar_dados(tipo: str) -> tuple[dict, str | None]:
    """({ticker: dados}, data da última atualização). tipo: acao, fii, etf, ia_acao, ia_fii, ia_etf."""
    conn = conectar()
    _criar_tabelas(conn)
    linhas = conn.execute("SELECT * FROM comparacao_dados WHERE tipo = ?", (tipo,)).fetchall()
    conn.close()
    return ({r["ticker"]: json.loads(r["dados"]) for r in linhas},
            max((r["data_atualizacao"] for r in linhas), default=None))


def salvar_resultado_ia(tipo: str, dados_por_ticker: dict):
    _salvar_dados(f"ia_{tipo}", dados_por_ticker)


def obter_valores_manuais() -> dict:
    conn = conectar()
    _criar_tabelas(conn)
    linhas = conn.execute("SELECT * FROM comparacao_manual").fetchall()
    conn.close()
    return {r["ticker"]: {"lucro_projetado": r["lucro_projetado"], "payout": r["payout"]} for r in linhas}


def definir_valor_manual(ticker: str, campo: str, valor: float | None):
    """campo: 'lucro_projetado' (R$) ou 'payout' (fração). None volta ao automático (ou ao da IA)."""
    assert campo in ("lucro_projetado", "payout")
    conn = conectar()
    _criar_tabelas(conn)
    conn.execute("INSERT OR IGNORE INTO comparacao_manual (ticker) VALUES (?)", (ticker,))
    conn.execute(f"UPDATE comparacao_manual SET {campo} = ? WHERE ticker = ?", (valor, ticker))
    conn.execute("DELETE FROM comparacao_manual WHERE lucro_projetado IS NULL AND payout IS NULL")
    conn.commit()
    conn.close()


# ---------- NAV dos ETFs (para o prêmio/desconto) ----------

# O NAV automático vem das gestoras (nav_gestoras.py). A B3 não é consultada: a página de preço
# teórico da cota proíbe coleta automatizada.


def salvar_navs_automaticos(navs: dict, fonte: str):
    """Grava os NAVs buscados sem apagar os digitados."""
    conn = conectar()
    _criar_tabelas(conn)
    conn.executemany("""
        INSERT INTO etf_nav (ticker, nav, data, fonte, manual) VALUES (?, ?, ?, ?, 0)
        ON CONFLICT(ticker) DO UPDATE SET nav = excluded.nav, data = excluded.data, fonte = excluded.fonte
        WHERE etf_nav.manual = 0
    """, [(t, nav, d, fonte) for t, (nav, d) in navs.items()])
    conn.commit()
    conn.close()


def definir_nav_manual(ticker: str, nav: float | None, data_iso: str | None):
    """NAV digitado (vale sobre o automático). nav None apaga e volta ao automático na próxima atualização."""
    conn = conectar()
    _criar_tabelas(conn)
    if nav is None:
        conn.execute("DELETE FROM etf_nav WHERE ticker = ?", (ticker,))
    else:
        conn.execute("""
            INSERT INTO etf_nav (ticker, nav, data, fonte, manual) VALUES (?, ?, ?, 'digitado por você', 1)
            ON CONFLICT(ticker) DO UPDATE SET nav = excluded.nav, data = excluded.data, fonte = excluded.fonte, manual = 1
        """, (ticker, nav, data_iso))
    conn.commit()
    conn.close()


def obter_navs_etf() -> dict:
    conn = conectar()
    _criar_tabelas(conn)
    r = {x["ticker"]: dict(x) for x in conn.execute("SELECT * FROM etf_nav").fetchall()}
    conn.close()
    return r


def _parametros_salvos() -> dict:
    try:
        salvos = json.loads(obter_configuracao("comparacao_parametros") or "{}")
    except ValueError:
        salvos = {}
    return {**PARAMETROS_PADRAO, **{k: v for k, v in salvos.items() if k in PARAMETROS_PADRAO}}


def obter_parametros() -> dict:
    """Parâmetros em fração. tesouro_ipca: o digitado; se vazio, o que a IA encontrou."""
    parametros = _parametros_salvos()
    parametros["tesouro_ipca_origem"] = "digitado" if parametros["tesouro_ipca"] is not None else None
    if parametros["tesouro_ipca"] is None:
        try:
            ia = json.loads(obter_configuracao("comparacao_tesouro_ia") or "null")
        except ValueError:
            ia = None
        if ia and ia.get("taxa") is not None:
            parametros["tesouro_ipca"] = ia["taxa"]
            parametros["tesouro_ipca_origem"] = f"IA ({ia.get('titulo') or 'Tesouro IPCA+'}, {ia.get('data') or 's/ data'})"
    return parametros


def salvar_parametro(chave: str, valor: float | None):
    parametros = _parametros_salvos()
    parametros[chave] = valor
    salvar_configuracao("comparacao_parametros", json.dumps(parametros))


def usar_correcoes_ia() -> bool:
    return obter_configuracao("comparacao_usar_ia", "1") == "1"


def listar_ativos_em_carteira() -> dict:
    """{ticker: classe} dos ativos com quantidade > 0."""
    conn = conectar()
    linhas = conn.execute("""
        SELECT a.ticker, c.nome AS classe,
               COALESCE((SELECT SUM(CASE WHEN l.operacao = 'Compra' THEN l.quantidade ELSE -l.quantidade END)
                         FROM lotes_ativos l WHERE l.ticker = a.ticker), 0) AS qtd
        FROM ativos_cadastrados a JOIN classes_ativo c ON c.id = a.classe_id
    """).fetchall()
    conn.close()
    return {r["ticker"]: r["classe"] for r in linhas if r["qtd"] > 0}


def tickers_acoes_em_carteira() -> list[str]:
    exterior = obter_todos_exterior()
    return sorted(t for t, c in listar_ativos_em_carteira().items()
                  if c not in CLASSES_NAO_ACAO and not exterior.get(t))


def tickers_fiis_em_carteira() -> list[str]:
    return sorted(t for t, c in listar_ativos_em_carteira().items() if c == "FII")


def tickers_etfs_em_carteira() -> list[str]:
    return sorted(t for t, c in listar_ativos_em_carteira().items() if c == "ETF")


def _posicoes() -> dict:
    """{ticker: {"preco_medio", "peso"}} com as cotações do Dashboard (cache)."""
    from database import calcular_resumo_carteira, carregar_cotacoes_cache
    cotacoes = {t: c["preco"] for t, c in carregar_cotacoes_cache().items()}
    resumo = calcular_resumo_carteira(cotacoes)
    return {l["ticker"]: {"preco_medio": l["preco_medio"], "peso": l["percentual_patrimonio"] / 100}
            for l in resumo["linhas"] if l["quantidade_total"] > 0}


# ---------- IPCA (IBGE), CDI (BCB) e índices (Yahoo) ----------

def buscar_ipca_12m() -> dict:
    resposta = requests.get(URL_IPCA_12M, timeout=20)
    resposta.raise_for_status()
    ultimo = resposta.json()[-1]
    ipca = {"valor": float(ultimo["V"]) / 100, "referencia": ultimo["D3N"]}
    salvar_configuracao("comparacao_ipca_12m", json.dumps(ipca))
    return ipca


def obter_ipca_12m() -> dict | None:
    texto = obter_configuracao("comparacao_ipca_12m")
    return json.loads(texto) if texto else None


def buscar_cdi_diario(dias: int = 560) -> dict:
    """{data ISO: fator diário} do CDI (série 12 do BCB, % ao dia)."""
    inicio = date.today() - timedelta(days=dias)
    resposta = requests.get(URL_CDI, timeout=30, params={
        "formato": "json", "dataInicial": inicio.strftime("%d/%m/%Y"),
        "dataFinal": date.today().strftime("%d/%m/%Y")})
    resposta.raise_for_status()
    serie = {}
    for item in resposta.json():
        d, m, a = item["data"].split("/")
        serie[f"{a}-{m}-{d}"] = 1 + float(item["valor"]) / 100
    return serie


def _retorno_cdi(cdi: dict, inicio: date, fim: date) -> float | None:
    fatores = [f for d, f in cdi.items() if inicio.isoformat() < d <= fim.isoformat()]
    return math.prod(fatores) - 1 if fatores else None


# ---------- Fundamentus ----------

def _numero(texto: str | None) -> float | None:
    texto = (texto or "").strip().replace("%", "")
    if not texto or texto == "-":
        return None
    try:
        return float(texto.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _pct(texto):
    v = _numero(texto)
    return v / 100 if v is not None else None


def _ler_detalhes(ticker: str):
    # _baixar_pagina usa a codificação do site e lança LimiteDoSite se vier página vazia (pedido rápido
    # demais) -- antes, a página vazia virava "papel sem cotação"
    from fundamentus import _baixar_pagina
    celulas = [td.get_text(" ", strip=True).lstrip("? ").strip()
               for td in _baixar_pagina(URL_DETALHES.format(ticker=ticker)).find_all("td")]
    valores = {}
    for rotulo, valor in zip(celulas, celulas[1:]):
        valores.setdefault(rotulo, []).append(valor)

    def campo(rotulo, i=0):
        lista = valores.get(rotulo) or []
        return lista[i] if len(lista) > i else None
    return campo


def buscar_detalhes_acao(ticker: str) -> dict:
    campo = _ler_detalhes(ticker)
    dados = {
        "empresa": campo("Empresa"),
        "cotacao": _numero(campo("Cotação")),
        "valor_mercado": _numero(campo("Valor de mercado")),
        "valor_firma": _numero(campo("Valor da firma")),
        "lucro_12m": _numero(campo("Lucro Líquido", 0)),
        "lucro_3m": _numero(campo("Lucro Líquido", 1)),
        "receita_12m": _numero(campo("Receita Líquida", 0)),
        "receita_3m": _numero(campo("Receita Líquida", 1)),
        "patrimonio": _numero(campo("Patrim. Líq")),
        "div_liquida": _numero(campo("Dív. Líquida")),
        "p_l": _numero(campo("P/L")),
        "p_vp": _numero(campo("P/VP")),
        "ev_ebitda": _numero(campo("EV / EBITDA")),
        "ev_ebit": _numero(campo("EV / EBIT")),
        "roe": _pct(campo("ROE")),
        "roic": _pct(campo("ROIC")),
        "margem_ebit": _pct(campo("Marg. EBIT")),
        "margem_liquida": _pct(campo("Marg. Líquida")),
        "liquidez_corrente": _numero(campo("Liquidez Corr")),
        "cresc_receita_5a": _pct(campo("Cres. Rec (5a)")),
        "dy_12m": _pct(campo("Div. Yield")),
        "setor": campo("Setor"),
        "subsetor": campo("Subsetor"),
        "ultimo_balanco": campo("Últ balanço processado"),
    }
    if not dados["cotacao"] or not dados["valor_mercado"]:
        raise ValueError("papel sem cotação/valor de mercado no Fundamentus")
    return dados


def buscar_detalhes_fii(ticker: str) -> dict:
    campo = _ler_detalhes(ticker)
    dados = {
        "nome": campo("Nome"),
        "cotacao": _numero(campo("Cotação")),
        "segmento_fundamentus": campo("Segmento"),
        "mandato": campo("Mandato"),
        "valor_mercado": _numero(campo("Valor de mercado")),
        "liquidez": _numero(campo("Vol $ méd (2m)")),
        "ffo_yield": _pct(campo("FFO Yield")),
        "dy_12m": _pct(campo("Div. Yield")),
        "dividendo_cota": _numero(campo("Dividendo/cota")),
        "p_vp": _numero(campo("P/VP")),
        "ffo_12m": _numero(campo("FFO", 0)),
        "rend_distribuido_12m": _numero(campo("Rend. Distribuído", 0)),
        "qtd_imoveis": _numero(campo("Qtd imóveis")),
        "cap_rate": _pct(campo("Cap Rate")),
        "vacancia": _pct(campo("Vacância Média")),
        "imoveis_pl": _pct(campo("Imóveis/PL do FII")),
    }
    if not dados["cotacao"]:
        raise ValueError("FII sem cotação no Fundamentus")
    return dados


def tipo_automatico_fii(d: dict) -> str:
    imoveis_pl = d.get("imoveis_pl")
    if imoveis_pl is None:
        return "Híbrido"
    if imoveis_pl >= 0.6:
        return "Tijolo"
    if imoveis_pl <= 0.1:
        return "Papel"
    return "Híbrido"


# ---------- Yahoo ----------

class LimiteYahoo(Exception):
    """O Yahoo respondeu 'Too Many Requests': é preciso esperar antes de continuar."""


def _relancar_se_limite(erro: Exception):
    if type(erro).__name__ == "YFRateLimitError" or "Too Many Requests" in str(erro) or "Rate limited" in str(erro):
        raise LimiteYahoo(str(erro)) from erro

def buscar_historico_yahoo(ticker: str) -> dict:
    """
    Lucro e fluxo de caixa livre por ano fiscal, dividendos por papel pagos em cada ano e
    lucro/receita dos últimos 4 trimestres. Atenção: algumas empresas (Petrobras, Vale) vêm em US$
    no Yahoo -- _ajustar_moeda_yahoo detecta isso comparando a receita com a do Fundamentus.
    """
    import yfinance as yf
    papel = yf.Ticker(f"{ticker}.SA")

    def por_ano(tabela, nomes):
        for nome in nomes:
            if nome in tabela.index:
                return {str(c.year): float(v) for c, v in tabela.loc[nome].items() if v == v}
        return {}

    resultado = {"lucros_anuais": {}, "fcf_anuais": {}, "dividendos_anuais": {}}
    try:
        resultado["lucros_anuais"] = por_ano(papel.income_stmt, ("Net Income",))
    except Exception as e:
        _relancar_se_limite(e)
    try:
        resultado["fcf_anuais"] = por_ano(papel.cashflow, ("Free Cash Flow",))
    except Exception as e:
        _relancar_se_limite(e)
    try:
        tri = papel.quarterly_income_stmt
        for nomes, chave in ((("Net Income",), "lucro_4tri"), (("Total Revenue", "Operating Revenue"), "receita_4tri")):
            for nome in nomes:
                serie = tri.loc[nome].dropna() if nome in tri.index else []
                if len(serie) >= 4:
                    resultado[chave] = float(serie.iloc[:4].sum())
                    break
    except Exception as e:
        _relancar_se_limite(e)
    try:
        serie = papel.dividends
        resultado["dividendos_anuais"] = {str(a): float(v) for a, v in serie.groupby(serie.index.year).sum().items()}
    except Exception as e:
        _relancar_se_limite(e)
    return resultado


def buscar_dolar_medio_anual() -> dict:
    import yfinance as yf
    from cotacoes import yahoo_silencioso
    with yahoo_silencioso():
        serie = yf.download("BRL=X", start=f"{date.today().year - 6}-01-01", progress=False,
                            auto_adjust=True)["Close"].squeeze().dropna()
    medias = {str(ano): round(float(v), 4) for ano, v in serie.groupby(serie.index.year).mean().items()}
    salvar_configuracao("comparacao_usd_brl", json.dumps(medias))
    return medias


def _ajustar_moeda_yahoo(d: dict) -> tuple[dict, bool]:
    """Receita do Fundamentus (R$) 4 a 8× a do Yahoo -> números do Yahoo em US$: converte pelo dólar médio."""
    rec_f, rec_y = d.get("receita_12m"), d.get("receita_4tri")
    if not (rec_f and rec_y and rec_y > 0 and 3.5 <= rec_f / rec_y <= 8):
        return d, False
    try:
        dolar = json.loads(obter_configuracao("comparacao_usd_brl") or "{}")
    except ValueError:
        dolar = {}
    if not dolar:
        return d, False
    ultimo = dolar[max(dolar)]
    d = dict(d)
    for chave in ("lucros_anuais", "fcf_anuais"):
        d[chave] = {a: v * dolar.get(a, ultimo) for a, v in (d.get(chave) or {}).items()}
    if d.get("lucro_4tri") is not None:
        d["lucro_4tri"] *= ultimo
    return d, True


# ---------- Atualização (internet) ----------

def atualizar_dados_acoes(tickers: list[str], callback=None) -> dict:
    falhas, resultado = [], {}
    try:
        buscar_ipca_12m()
    except Exception as e:
        falhas.append(("IPCA (IBGE)", str(e)))
    with ThreadPoolExecutor(max_workers=4) as executor:
        futuros = {t: executor.submit(buscar_historico_yahoo, t) for t in tickers}
        for i, ticker in enumerate(tickers, start=1):
            if callback:
                callback(f"Fundamentus {i}/{len(tickers)}: {ticker}...")
            try:
                resultado[ticker] = buscar_detalhes_acao(ticker)
            except Exception as e:
                falhas.append((ticker, str(e)))
            time.sleep(PAUSA_S)
        if callback:
            callback("Yahoo Finance: lucros, fluxo de caixa e dividendos dos últimos anos...")
        try:
            buscar_dolar_medio_anual()
        except Exception as e:
            falhas.append(("Dólar médio (Yahoo)", str(e)))
        for ticker, futuro in futuros.items():
            if ticker in resultado:
                try:
                    resultado[ticker].update(futuro.result(timeout=120))
                except Exception as e:
                    falhas.append((f"{ticker} (Yahoo)", str(e)))
    _salvar_dados("acao", resultado)
    return {"ok": len(resultado), "falhas": falhas}


def atualizar_dados_fiis(tickers: list[str], callback=None) -> dict:
    from database import salvar_pvp
    falhas, resultado = [], {}
    for i, ticker in enumerate(tickers, start=1):
        if callback:
            callback(f"Fundamentus {i}/{len(tickers)}: {ticker}...")
        try:
            resultado[ticker] = buscar_detalhes_fii(ticker)
            if resultado[ticker].get("p_vp"):
                salvar_pvp(ticker, resultado[ticker]["p_vp"])  # o Dashboard usa o P/VP salvo
        except Exception as e:
            falhas.append((ticker, str(e)))
        time.sleep(PAUSA_S)
    _salvar_dados("fii", resultado)
    return {"ok": len(resultado), "falhas": falhas}


SIMBOLOS_INDICES = {"IBOV": "^BVSP", "SP500": "^GSPC", "BTC": "BTC-USD"}


def atualizar_dados_etfs(tickers: list[str], callback=None) -> dict:
    """Preços ajustados (Yahoo) dos ETFs e dos índices, CDI (BCB) e volume médio negociado."""
    exterior = obter_todos_exterior()
    resultado, falhas = metricas_etfs({t: (t if exterior.get(t) else f"{t}.SA") for t in tickers},
                                      {t for t in tickers if exterior.get(t)}, callback)
    _salvar_dados("etf", resultado)
    return {"ok": len(resultado), "falhas": falhas}


def metricas_etfs(simbolos: dict, em_dolar: set, callback=None) -> tuple[dict, list]:
    """{ticker: métricas} de um único download do Yahoo (todos os ETFs + índices) e do CDI do BCB.
    simbolos: {ticker: símbolo no Yahoo}; em_dolar: tickers cotados em US$."""
    import yfinance as yf
    tickers = list(simbolos)
    todos = list(simbolos.values()) + list(SIMBOLOS_INDICES.values()) + ["BRL=X"]
    if callback:
        callback(f"Yahoo Finance: preços de {len(tickers)} ETF(s) e dos índices...")
    inicio = (date.today() - timedelta(days=560)).isoformat()
    from cotacoes import yahoo_silencioso
    with yahoo_silencioso():
        tabela = yf.download(todos, start=inicio, progress=False, auto_adjust=True, group_by="ticker", threads=True)

    def serie(simbolo, coluna="Close"):
        s = tabela[simbolo][coluna].dropna()
        return s.iloc[:, 0] if hasattr(s, "columns") else s

    falhas, resultado = [], {}
    try:
        dolar = serie("BRL=X")
        indices = {"IBOV": serie("^BVSP")}
        for chave in ("SP500", "BTC"):  # em reais
            s = serie(SIMBOLOS_INDICES[chave])
            indices[chave] = (s * dolar.reindex(s.index, method="ffill")).dropna()
    except Exception as e:
        indices = {}
        falhas.append(("Índices (Yahoo)", str(e)))
    try:
        if callback:
            callback("Banco Central: CDI...")
        cdi = buscar_cdi_diario()
    except Exception as e:
        cdi = {}
        falhas.append(("CDI (Banco Central)", str(e)))

    try:
        if callback:
            callback("Gestoras: NAV oficial (cota patrimonial) dos ETFs...")
        import nav_gestoras
        navs, falhas_nav = nav_gestoras.buscar_navs(tickers, callback)
        for t, (nav, d, fonte) in navs.items():
            salvar_navs_automaticos({t: (nav, d)}, fonte)
        falhas += [(f"NAV de {t}", e) for t, e in falhas_nav]
    except Exception as e:
        falhas.append(("NAV dos ETFs (gestoras)", str(e)))

    for ticker, simbolo in simbolos.items():
        try:
            precos = serie(simbolo)
            if precos.empty:
                raise ValueError("sem preços")
            m = _metricas_etf(precos, "USD" if ticker in em_dolar else "BRL")
            fim = precos.index[-1].date()
            inicio_12m = fim - timedelta(days=365)
            m["cdi_12m"] = _retorno_cdi(cdi, inicio_12m, fim) if cdi else None
            m["indices_12m"] = {k: _retorno_serie(s, 365) for k, s in indices.items()}
            volume = serie(simbolo, "Volume")
            ultimos = (volume * precos).dropna().iloc[-63:]
            m["liquidez"] = float(ultimos.mean()) if len(ultimos) else None
            # fechamentos dos últimos ~30 pregões: o prêmio/desconto usa o preço do mesmo dia do NAV
            m["fechamentos"] = {i.date().isoformat(): float(v) for i, v in precos.iloc[-30:].items()}
            resultado[ticker] = m
        except Exception as e:
            falhas.append((ticker, str(e)))
    return resultado, falhas


def _retorno_serie(serie, dias: int, inicio=None) -> float | None:
    if serie is None or len(serie) == 0:
        return None
    hoje = serie.index[-1]
    corte = inicio if inicio is not None else hoje - timedelta(days=dias)
    anteriores = serie[serie.index <= corte]
    return float(serie.iloc[-1]) / float(anteriores.iloc[-1]) - 1 if not anteriores.empty else None


def _metricas_etf(serie, moeda: str) -> dict:
    hoje = serie.index[-1]
    ano = serie[serie.index > hoje - timedelta(days=365)]
    diarios = ano.pct_change().dropna()
    vol = float(diarios.std() * math.sqrt(252)) if len(diarios) > 20 else None
    queda = float((ano / ano.cummax() - 1).min()) if len(ano) > 1 else None
    return {
        "preco": float(serie.iloc[-1]), "moeda": moeda, "data": hoje.date().isoformat(),
        "ret_1m": _retorno_serie(serie, 30), "ret_3m": _retorno_serie(serie, 91),
        "ret_6m": _retorno_serie(serie, 182), "ret_12m": _retorno_serie(serie, 365),
        "ret_ano": _retorno_serie(serie, 0, inicio=hoje.replace(month=1, day=1) - timedelta(days=1)),
        "vol_12m": vol, "queda_max_12m": queda,
    }


# ---------- Cálculo dos indicadores ----------

def _div(a, b):
    return a / b if a is not None and b not in (None, 0) else None


def _payout_medio(d: dict, papeis: float) -> dict:
    ano_atual = date.today().year
    lucros, dividendos = d.get("lucros_anuais") or {}, d.get("dividendos_anuais") or {}
    anos = sorted((a for a in lucros if int(a) < ano_atual), reverse=True)[:ANOS_PAYOUT]
    por_ano, soma_div, soma_lucro = [], 0.0, 0.0
    for ano in sorted(anos):
        total_div, lucro = dividendos.get(ano, 0.0) * papeis, lucros[ano]
        por_ano.append({"ano": ano, "payout": total_div / lucro if lucro > 0 else None})
        if lucro > 0:
            soma_div += total_div
            soma_lucro += lucro
    return {"por_ano": por_ano, "medio": soma_div / soma_lucro if soma_lucro > 0 else None}


def _cagr_lucro(d: dict) -> tuple[float | None, int]:
    lucros = d.get("lucros_anuais") or {}
    anos = sorted(a for a in lucros if int(a) < date.today().year)
    if len(anos) < 3:
        return None, 0
    inicio, fim = lucros[anos[0]], lucros[anos[-1]]
    n = int(anos[-1]) - int(anos[0])
    if inicio <= 0 or fim <= 0 or n <= 0:
        return None, n
    return (fim / inicio) ** (1 / n) - 1, n


def _dpa_medio(d: dict) -> float | None:
    dividendos = d.get("dividendos_anuais") or {}
    ano_atual = date.today().year
    anos = [str(a) for a in range(ano_atual - ANOS_DIVIDENDO_MEDIO, ano_atual)]
    if not any(a in dividendos for a in anos):
        return None
    return sum(dividendos.get(a, 0.0) for a in anos) / len(anos)


def calcular_indicadores_acoes(metodo_lucro: str = "ltm", tickers=None, fonte=None,
                               categoria_padrao: dict | None = None) -> dict:
    """tickers: None = ações em carteira. fonte: (dados, última) -- padrão, os salvos pela Comparação.
    categoria_padrao: {ticker: categoria} usada quando o setor do Fundamentus não diz nada ("Outros")."""
    dados, ultima = fonte or carregar_dados("acao")
    ia, ultima_ia = carregar_dados("ia_acao")
    manuais = obter_valores_manuais()
    ipca = obter_ipca_12m()
    par = obter_parametros()
    com_ia = usar_correcoes_ia()
    posicoes = _posicoes()
    linhas = {}
    for ticker in (tickers_acoes_em_carteira() if tickers is None else tickers):
        d = dados.get(ticker)
        r_ia = ia.get(ticker) or {}
        linha = {"ticker": ticker, "avisos": [], "manual": set(), "ia": set(), "categoria": None,
                 "fontes_ia": r_ia.get("fontes") or []}
        linhas[ticker] = linha
        pos = posicoes.get(ticker, {})
        linha["preco_medio"], linha["peso_carteira"] = pos.get("preco_medio"), pos.get("peso")
        if not d:
            linha["avisos"].append("Sem dados salvos: clique em 🔄 para atualizar.")
            linha["categoria"] = r_ia.get("categoria") or "Outros"
            continue

        cat_auto = categoria_automatica_acao(d.get("subsetor"), d.get("setor"))
        if cat_auto == "Outros" and categoria_padrao:
            cat_auto = categoria_padrao.get(ticker) or "Outros"
        if com_ia and r_ia.get("categoria") in CATEGORIAS_ACAO:
            linha["categoria"] = r_ia["categoria"]
            if r_ia["categoria"] != cat_auto:
                linha["ia"].add("categoria")
        else:
            linha["categoria"] = cat_auto
        linha["justificativa_ia"] = r_ia.get("justificativa")
        linha["setor"] = d.get("subsetor") or d.get("setor") or "—"

        if d.get("aproximado"):
            linha["avisos"].append("Sem a página de detalhes ainda: lucro, receita e dívida estimados pelos "
                                   "múltiplos da tabela geral do Fundamentus.")
        d, em_dolar = _ajustar_moeda_yahoo(d)
        if em_dolar:
            linha["avisos"].append("Yahoo traz os lucros em US$: convertidos pelo dólar médio de cada ano.")
        inconsistente = bool(d.get("receita_3m") and d.get("receita_12m") and d["receita_3m"] > d["receita_12m"])
        if inconsistente:
            linha["avisos"].append("Fundamentus com 12 meses inconsistente: lucro = últimos 4 trimestres do Yahoo.")

        cotacao, vm = d["cotacao"], d["valor_mercado"]
        papeis = vm / cotacao
        manual = manuais.get(ticker, {})

        # Lucro projetado: você > IA (consenso) > automático
        if manual.get("lucro_projetado") is not None:
            lucro, origem = manual["lucro_projetado"], "digitado por você"
            linha["manual"].add("lucro_proj")
        elif com_ia and r_ia.get("lucro_projetado") is not None:
            lucro, origem = r_ia["lucro_projetado"], f"IA: {r_ia.get('lucro_projetado_fonte') or 'consenso'}"
            linha["ia"].add("lucro_proj")
        elif inconsistente:
            lucro, origem = d.get("lucro_4tri"), "Yahoo, últimos 4 trimestres"
        elif metodo_lucro == "tri4" and d.get("lucro_3m") is not None:
            lucro, origem = d["lucro_3m"] * 4, "último trimestre × 4"
        else:
            lucro, origem = d.get("lucro_12m"), "últimos 12 meses"

        payout_info = _payout_medio(d, papeis)
        if manual.get("payout") is not None:
            payout = manual["payout"]
            linha["manual"].add("payout")
        elif com_ia and r_ia.get("payout") is not None:
            payout = r_ia["payout"]
            linha["ia"].add("payout")
        else:
            payout = payout_info["medio"]

        roe = d.get("roe")
        lpa = _div(lucro, papeis)
        vpa = _div(d.get("patrimonio"), papeis)
        dpa = lpa * payout if lpa is not None and payout is not None and lpa > 0 else None
        dy = _div(dpa, cotacao)
        g = roe * (1 - min(max(payout, 0.0), 1.0)) if roe is not None and payout is not None else None
        nominal = dy + g if dy is not None and g is not None else None
        real = (1 + nominal) / (1 + ipca["valor"]) - 1 if nominal is not None and ipca else None

        if lucro is not None and lucro <= 0:
            linha["avisos"].append("Lucro projetado negativo: sem dividendo projetado.")
        if payout is None:
            linha["avisos"].append("Sem histórico de lucro/dividendos: informe o payout (duplo clique).")
        elif payout > 1:
            linha["avisos"].append("Payout acima de 100% (pagou mais que lucrou): g calculado com 100%.")

        # Preços máximos
        graham = math.sqrt(22.5 * lpa * vpa) if lpa and vpa and lpa > 0 and vpa > 0 else None
        dpa_medio = _dpa_medio(d)
        bazin = dpa_medio / par["taxa_bazin"] if dpa_medio and par["taxa_bazin"] else None
        ke = par["ke"]
        pvp_justo = ((roe - g) / (ke - g) if roe is not None and g is not None and ke and ke > g and roe > g
                     else None)
        preco_pvp_justo = pvp_justo * vpa if pvp_justo is not None and vpa else None
        if (pvp_justo is None and g is not None and ke and g >= ke
                and indicador_aplica("pvp_justo", linha["categoria"], IGNORAR_ACAO, SO_PARA_ACAO)):
            pct = lambda v: f"{v * 100:.1f}%".replace(".", ",")
            linha["avisos"].append(f"P/VP justo: crescimento g ({pct(g)}) ≥ Ke ({pct(ke)}), a fórmula não vale. "
                                   "Aumente o Ke ou informe o payout.")

        cresc_lucro, anos_cagr = _cagr_lucro(d)
        p_l = d.get("p_l")
        fcf = d.get("fcf_anuais") or {}
        fcf_ultimo = fcf[max(fcf)] if fcf else None
        ebitda = _div(d.get("valor_firma"), d.get("ev_ebitda"))

        linha.update({
            "cotacao": cotacao, "valor_mercado": vm, "papeis": papeis, "vpa": vpa,
            "lucro_proj": lucro, "origem_lucro": origem, "lpa_proj": lpa,
            "payout": payout, "payout_anos": payout_info["por_ano"],
            "dpa_proj": dpa, "dy_proj": dy, "roe": roe, "g_lynch": g,
            "ret_nominal": nominal, "ret_real": real, "ipca": ipca,
            "p_l": p_l, "p_vp": d.get("p_vp"), "ev_ebitda": d.get("ev_ebitda"),
            "peg": p_l / (cresc_lucro * 100) if p_l and p_l > 0 and cresc_lucro and cresc_lucro > 0 else None,
            "earnings_yield": 1 / d["ev_ebit"] if d.get("ev_ebit") else None,
            "graham": graham, "margem_graham": graham / cotacao - 1 if graham else None,
            "dpa_medio_5a": dpa_medio, "bazin": bazin, "margem_bazin": bazin / cotacao - 1 if bazin else None,
            "pvp_justo": pvp_justo, "preco_pvp_justo": preco_pvp_justo,
            "margem_pvp_justo": preco_pvp_justo / cotacao - 1 if preco_pvp_justo else None,
            "roic": d.get("roic"), "margem_ebit": d.get("margem_ebit"), "margem_liquida": d.get("margem_liquida"),
            "cresc_receita_5a": d.get("cresc_receita_5a"), "cresc_lucro": cresc_lucro, "anos_cagr": anos_cagr,
            "fcf_yield": _div(fcf_ultimo, vm),
            "div_liq_ebitda": _div(d.get("div_liquida"), ebitda),
            "liquidez_corrente": d.get("liquidez_corrente"),
            "dy_12m": d.get("dy_12m"),
            "payout_12m": d["dy_12m"] * p_l if d.get("dy_12m") is not None and p_l and p_l > 0 else None,
            "variacao_pm": cotacao / linha["preco_medio"] - 1 if linha["preco_medio"] else None,
            "ultimo_balanco": d.get("ultimo_balanco"), "empresa": d.get("empresa"),
        })
        if linha["fcf_yield"] is not None and abs(linha["fcf_yield"]) > 1:
            linha["fcf_yield"] = None
            linha["avisos"].append("FCF do Yahoo incoerente com o valor de mercado (moeda?): FCF yield omitido.")
        if com_ia:
            for chave in ("basileia", "inadimplencia", "eficiencia", "indice_combinado"):
                if r_ia.get(chave) is not None:
                    linha[chave] = r_ia[chave]
                    linha["ia"].add(chave)
    return {"linhas": linhas, "ultima": ultima, "ultima_ia": ultima_ia, "ipca": ipca, "parametros": par}


def calcular_indicadores_fiis(tickers=None, fonte=None, categoria_padrao: dict | None = None) -> dict:
    """Mesmos parâmetros de calcular_indicadores_acoes; categoria_padrao vale quando falta imóveis ÷ PL."""
    from database import obter_segmento_fii
    dados, ultima = fonte or carregar_dados("fii")
    ia, ultima_ia = carregar_dados("ia_fii")
    par = obter_parametros()
    com_ia = usar_correcoes_ia()
    taxa_teto = (par["tesouro_ipca"] + par["premio_fii"]) if par["tesouro_ipca"] is not None else None
    linhas = {}
    for ticker in (tickers_fiis_em_carteira() if tickers is None else tickers):
        d = dados.get(ticker) or {}
        r_ia = ia.get(ticker) or {}
        linha = {"ticker": ticker, "avisos": [] if d else ["Sem dados salvos: clique em 🔄 para atualizar."],
                 "manual": set(), "ia": set(),
                 "segmento": obter_segmento_fii(ticker) or d.get("segmento_fundamentus") or "—",
                 "justificativa_ia": r_ia.get("justificativa"), "fontes_ia": r_ia.get("fontes") or []}
        tipo_auto = tipo_automatico_fii(d) if d else "Híbrido"
        if categoria_padrao and categoria_padrao.get(ticker) and (not d or d.get("imoveis_pl") is None):
            tipo_auto = categoria_padrao[ticker]
        if com_ia and r_ia.get("categoria") in CATEGORIAS_FII:
            linha["categoria"] = r_ia["categoria"]
            if r_ia["categoria"] != tipo_auto:
                linha["ia"].add("categoria")
        else:
            linha["categoria"] = tipo_auto
        linhas[ticker] = linha
        if not d:
            continue
        teto = d["dividendo_cota"] / taxa_teto if d.get("dividendo_cota") and taxa_teto else None
        linha.update({k: d.get(k) for k in ("cotacao", "p_vp", "dy_12m", "liquidez", "vacancia", "cap_rate",
                                            "ffo_yield", "valor_mercado", "qtd_imoveis", "dividendo_cota",
                                            "imoveis_pl")})
        linha.update({
            "rend_ffo": _div(d.get("rend_distribuido_12m"), d.get("ffo_12m")),
            "preco_teto": teto, "margem_teto": teto / d["cotacao"] - 1 if teto else None,
            "taxa_teto": taxa_teto,
        })
        if linha["rend_ffo"] is not None and linha["rend_ffo"] > 1.05:
            linha["avisos"].append("Distribuiu mais do que gerou de FFO em 12 meses.")
    if taxa_teto is None:
        for linha in linhas.values():
            linha.setdefault("avisos", []).append("Preço teto: informe a taxa do Tesouro IPCA+ (ou use a IA).")
    return {"linhas": linhas, "ultima": ultima, "ultima_ia": ultima_ia, "parametros": par}


def _indice_automatico_etf(ticker: str) -> str:
    t = ticker.upper()
    if t.startswith(("LFT", "NCDI", "CDII", "DI1")):
        return INDICES_ETF["CDI"]
    if t in ("IVVB11", "SPXI11", "SPXB11"):
        return INDICES_ETF["SP500"]
    if t in ("BITH11", "HODL11", "BITI11", "QBTC11"):
        return INDICES_ETF["BTC"]
    if t in ("BOVA11", "BOVV11", "BOVB11", "PIBB11"):
        return INDICES_ETF["IBOV"]
    return INDICES_ETF["OUTRO"]


def _premio_nav(d: dict, nav: dict | None) -> dict:
    """Prêmio/desconto = preço de fechamento ÷ NAV − 1, com preço e NAV da MESMA data."""
    if not nav:
        return {"nav": None, "nav_data": None, "nav_fonte": None, "preco_nav": None, "premio_nav": None}
    preco = (d.get("fechamentos") or {}).get(nav["data"])
    if preco is None and d.get("data") == nav["data"]:
        preco = d.get("preco")
    return {"nav": nav["nav"], "nav_data": nav["data"], "nav_fonte": nav["fonte"], "preco_nav": preco,
            "premio_nav": preco / nav["nav"] - 1 if preco and nav["nav"] else None}


def calcular_indicadores_etfs(tickers=None, fonte=None) -> dict:
    dados, ultima = fonte or carregar_dados("etf")
    ia, ultima_ia = carregar_dados("ia_etf")
    com_ia = usar_correcoes_ia()
    chave_por_nome = {v: k for k, v in INDICES_ETF.items()}
    navs = obter_navs_etf()
    linhas = {}
    for ticker in (tickers_etfs_em_carteira() if tickers is None else tickers):
        d = dados.get(ticker) or {}
        r_ia = ia.get(ticker) or {}
        auto = _indice_automatico_etf(ticker)
        categoria = r_ia["categoria"] if com_ia and r_ia.get("categoria") in CATEGORIAS_ETF else auto
        linha = {"ticker": ticker, "avisos": [] if d else ["Sem dados salvos: clique em 🔄 para atualizar."],
                 "manual": set(), "ia": {"categoria"} if categoria != auto else set(), "categoria": categoria,
                 "justificativa_ia": r_ia.get("justificativa"), "fontes_ia": r_ia.get("fontes") or [], **d}
        ret12, cdi = d.get("ret_12m"), d.get("cdi_12m")
        indices = d.get("indices_12m") or {}
        chave_indice = chave_por_nome.get(categoria)
        bench = cdi if chave_indice == "CDI" else indices.get(chave_indice)
        linha.update({
            "vs_cdi": ret12 - cdi if ret12 is not None and cdi is not None else None,
            "vs_ibov": ret12 - indices["IBOV"] if ret12 is not None and indices.get("IBOV") is not None else None,
            "vs_indice": ret12 - bench if ret12 is not None and bench is not None else None,
            "sharpe": ((ret12 - cdi) / d["vol_12m"]
                       if ret12 is not None and cdi is not None and d.get("vol_12m") else None),
        })
        if com_ia:
            for chave in ("taxa_adm", "patrimonio"):
                if r_ia.get(chave) is not None:
                    linha[chave] = r_ia[chave]
                    linha["ia"].add(chave)
        linha.update(_premio_nav(d, navs.get(ticker)))
        if (navs.get(ticker) or {}).get("manual"):
            linha["manual"].add("nav")
        if linha.get("nav") and linha.get("premio_nav") is None:
            linha["avisos"].append(f"Sem preço de fechamento em {linha['nav_data'][8:10]}/{linha['nav_data'][5:7]} "
                                   "(data do NAV): atualize os dados ou digite um NAV mais recente.")
        if d.get("moeda") == "USD":
            linha["avisos"].append("ETF do exterior: retornos em US$, comparados com índices em reais.")
        linhas[ticker] = linha
    return {"linhas": linhas, "ultima": ultima, "ultima_ia": ultima_ia}
