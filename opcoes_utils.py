import re

MESES_CALL = "ABCDEFGHIJKL"  # A=Jan, B=Fev, ..., L=Dez (calls)
MESES_PUT = "MNOPQRSTUVWX"   # M=Jan, N=Fev, ..., X=Dez (puts)

TICKER_REGEX = re.compile(r"^([A-Z]{4})([A-Z])(\d+)(W[124])?$")


def interpretar_ticker_opcao(ticker: str) -> dict:
    """
    Recebe um ticker de opção (ex: BOVAT170W4) e retorna suas informações.
    """
    ticker = ticker.strip().upper()
    match = TICKER_REGEX.match(ticker)

    if not match:
        raise ValueError(f"Ticker de opção não reconhecido: {ticker}")

    ativo_base, letra_mes, strike, semana = match.groups()

    if letra_mes in MESES_CALL:
        tipo_opcao = "CALL"
        mes = MESES_CALL.index(letra_mes) + 1
    elif letra_mes in MESES_PUT:
        tipo_opcao = "PUT"
        mes = MESES_PUT.index(letra_mes) + 1
    else:
        raise ValueError(f"Letra de mês inválida no ticker: {ticker}")

    return {
        "ticker": ticker,
        "ativo_base": ativo_base + "11",  # ajuste conforme o padrão do seu ativo-base, se necessário
        "tipo_opcao": tipo_opcao,
        "mes": mes,
        "strike": float(strike),
        "semana": semana.replace("W", "") if semana else "3",  # semana 3 é a "padrão" sem sufixo
    }


if __name__ == "__main__":
    testes = ["BOVAT170W4", "BOVAU170W1", "BOVAA170W1"]
    for t in testes:
        print(interpretar_ticker_opcao(t))