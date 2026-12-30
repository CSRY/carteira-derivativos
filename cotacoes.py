import logging
import time
from contextlib import contextmanager

from registro import log


class _YfinanceSobDemanda:
    """Carrega o yfinance (e o pandas) só na primeira busca: o app abre ~1,5 s mais rápido."""
    def __getattr__(self, nome):
        import yfinance
        return getattr(yfinance, nome)


yf = _YfinanceSobDemanda()

TICKER_DOLAR = "BRL=X"  # quantos reais vale 1 dólar (USD/BRL)


@contextmanager
def yahoo_silencioso():
    """O yfinance imprime no terminal "possibly delisted" para TODO ticker que falha -- inclusive quando a
    falha é só falta de internet ou limite de consultas do Yahoo. Cala essa saída; o app registra no log."""
    registro = logging.getLogger("yfinance")
    nivel = registro.level
    registro.setLevel(logging.CRITICAL)
    try:
        yield
    finally:
        registro.setLevel(nivel)


def _ler_fechamentos(dados, yahoo_tickers: list[str]) -> dict:
    precos = {}
    for yahoo_ticker in yahoo_tickers:
        try:
            serie = dados["Close"] if len(yahoo_tickers) == 1 else dados[yahoo_ticker]["Close"]
            serie = serie.dropna()
            if not serie.empty:
                precos[yahoo_ticker] = float(serie.iloc[-1])
        except (KeyError, IndexError, TypeError):
            continue  # ticker sem dados disponíveis -- ignora e segue
    return precos


def _baixar_fechamentos(yahoo_tickers: list[str], pausa_nova_tentativa: float = 20) -> dict:
    """{ticker_yahoo: último fechamento} -- os que não tiverem dados ficam de fora.
    Os que falharem são tentados mais uma vez, depois de uma pausa e um por vez (sem paralelismo),
    o que costuma resolver oscilações de rede e o limite de consultas do Yahoo."""
    if not yahoo_tickers:
        return {}
    parametros = dict(period="5d", interval="1d", progress=False, group_by="ticker", auto_adjust=False)
    with yahoo_silencioso():
        precos = _ler_fechamentos(yf.download(tickers=yahoo_tickers, threads=True, **parametros), yahoo_tickers)
        faltando = [t for t in yahoo_tickers if t not in precos]
        if faltando:
            time.sleep(pausa_nova_tentativa)
            precos.update(_ler_fechamentos(yf.download(tickers=faltando, threads=False, **parametros), faltando))
    faltando = [t for t in yahoo_tickers if t not in precos]
    if faltando:
        if len(faltando) == len(yahoo_tickers):
            log.warning(f"Yahoo Finance não devolveu nenhuma cotação ({len(faltando)} tickers): "
                        "sem internet, Yahoo fora do ar ou limite de consultas")
        else:
            log.info(f"Yahoo Finance sem cotação para: {', '.join(faltando)}")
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


def buscar_fechamento_anterior(tickers: list[str]) -> dict:
    """
    Fechamento do último pregão ANTES de hoje (base que a B3 usa para valorar garantias).
    tickers: ativos da B3. Retorna {ticker: (preco, data_iso)}; quem não tiver não aparece.
    """
    from datetime import date
    import yfinance as yf
    if not tickers:
        return {}
    yahoo = [f"{t}.SA" for t in tickers]
    with yahoo_silencioso():
        dados = yf.download(yahoo, period="10d", interval="1d", progress=False, auto_adjust=False,
                            group_by="ticker", threads=True)
    hoje = date.today()
    res = {}
    for t, y in zip(tickers, yahoo):
        try:
            s = dados[y]["Close"].dropna() if len(yahoo) > 1 else dados["Close"].dropna()
            if hasattr(s, "columns"):
                s = s.iloc[:, 0]
            s = s[[i.date() < hoje for i in s.index]]
            if len(s):
                res[t] = (round(float(s.iloc[-1]), 4), s.index[-1].date().isoformat())
        except (KeyError, IndexError, ValueError):
            continue
    return res
