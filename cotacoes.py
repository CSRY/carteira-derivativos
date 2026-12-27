class _YfinanceSobDemanda:
    """Carrega o yfinance (e o pandas) só na primeira busca: o app abre ~1,5 s mais rápido."""
    def __getattr__(self, nome):
        import yfinance
        return getattr(yfinance, nome)


yf = _YfinanceSobDemanda()

TICKER_DOLAR = "BRL=X"  # quantos reais vale 1 dólar (USD/BRL)


def _baixar_fechamentos(yahoo_tickers: list[str]) -> dict:
    """{ticker_yahoo: último fechamento} -- os que não tiverem dados ficam de fora."""
    if not yahoo_tickers:
        return {}
    dados = yf.download(
        tickers=yahoo_tickers,
        period="5d",
        interval="1d",
        progress=False,
        group_by="ticker",
        threads=True,
        auto_adjust=False,
    )
    precos = {}
    for yahoo_ticker in yahoo_tickers:
        try:
            serie = dados["Close"] if len(yahoo_tickers) == 1 else dados[yahoo_ticker]["Close"]
            serie = serie.dropna()
            if not serie.empty:
                precos[yahoo_ticker] = float(serie.iloc[-1])
        except (KeyError, IndexError):
            continue  # ticker sem dados disponíveis -- ignora e segue
    return precos


def buscar_cotacoes_yfinance(tickers: list[str], tickers_exterior=()) -> dict:
    """
    Último preço de fechamento disponível (delay padrão do Yahoo, ~15-20min), em REAIS.
    tickers: ativos da B3 (consultados como TICKER.SA).
    tickers_exterior: ativos negociados nos EUA (ex: VEA, XLP) -- consultados sem '.SA',
    em dólar, e convertidos pela cotação USD/BRL do momento.
    Retorna {ticker: preco}; tickers não encontrados simplesmente não aparecem.
    """
    exterior = [t for t in tickers_exterior]
    b3 = [t for t in tickers if t not in set(exterior)]
    yahoo = [f"{t}.SA" for t in b3] + exterior + ([TICKER_DOLAR] if exterior else [])
    precos = _baixar_fechamentos(yahoo)

    cotacoes = {t: round(precos[f"{t}.SA"], 2) for t in b3 if f"{t}.SA" in precos}
    dolar = precos.get(TICKER_DOLAR)
    if dolar:
        for t in exterior:
            if t in precos:
                cotacoes[t] = round(precos[t] * dolar, 2)
    return cotacoes
