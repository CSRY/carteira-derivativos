import yfinance as yf


def buscar_cotacoes_yfinance(tickers: list[str]) -> dict:
    """
    Busca o último preço de fechamento disponível (delay padrão do Yahoo
    Finance, ~15-20min) para os tickers da B3 informados. Retorna
    {ticker: preco}. Tickers não encontrados simplesmente não aparecem
    no dicionário (não travam a consulta inteira).
    """
    if not tickers:
        return {}

    yahoo_tickers = [f"{t}.SA" for t in tickers]

    dados = yf.download(
        tickers=yahoo_tickers,
        period="5d",
        interval="1d",
        progress=False,
        group_by="ticker",
        threads=True,
        auto_adjust=False,
    )

    cotacoes = {}

    for ticker, yahoo_ticker in zip(tickers, yahoo_tickers):
        try:
            if len(yahoo_tickers) == 1:
                serie = dados["Close"]
            else:
                serie = dados[yahoo_ticker]["Close"]

            serie = serie.dropna()
            if not serie.empty:
                cotacoes[ticker] = round(float(serie.iloc[-1]), 2)
        except (KeyError, IndexError):
            continue  # ticker sem dados disponíveis -- ignora e segue

    return cotacoes