import re

# Letra do vencimento -> mês. Na B3 a letra também indica o TIPO da opção:
# A..L são CALLs (opções de compra) e M..X são PUTs (opções de venda).
LETRA_MES_CALL = {
    "A": 1,   # Janeiro
    "B": 2,   # Fevereiro
    "C": 3,   # Março
    "D": 4,   # Abril
    "E": 5,   # Maio
    "F": 6,   # Junho
    "G": 7,   # Julho
    "H": 8,   # Agosto
    "I": 9,   # Setembro
    "J": 10,  # Outubro
    "K": 11,  # Novembro
    "L": 12,  # Dezembro
}
LETRA_MES_PUT = {
    "M": 1,   # Janeiro
    "N": 2,   # Fevereiro
    "O": 3,   # Março
    "P": 4,   # Abril
    "Q": 5,   # Maio
    "R": 6,   # Junho
    "S": 7,   # Julho
    "T": 8,   # Agosto
    "U": 9,   # Setembro
    "V": 10,  # Outubro
    "W": 11,  # Novembro
    "X": 12,  # Dezembro
}

# Raiz (4 letras) + letra do mês + número + sufixo semanal opcional (W1, W2, W4, W5;
# sem sufixo = vencimento mensal, que cai na 3ª sexta-feira = "W3")
TICKER_REGEX = re.compile(r"^([A-Z]{4})([A-Z])(\d+)(W[1-5])?$")


def interpretar_ticker_opcao(ticker: str) -> dict:
    """
    Recebe um ticker de opção (ex: BOVAT170W4) e retorna suas informações.
    """
    ticker = ticker.strip().upper()
    match = TICKER_REGEX.match(ticker)

    if not match:
        raise ValueError(f"Ticker de opção não reconhecido: {ticker}")

    raiz, letra_mes, strike, semana = match.groups()

    if letra_mes in LETRA_MES_CALL:
        tipo_opcao = "CALL"
        mes = LETRA_MES_CALL[letra_mes]
    elif letra_mes in LETRA_MES_PUT:
        tipo_opcao = "PUT"
        mes = LETRA_MES_PUT[letra_mes]
    else:
        raise ValueError(f"Letra de mês inválida no ticker: {ticker}")

    return {
        "ticker": ticker,
        "raiz": raiz,                     # ex: "BBAS", "BOVA"
        "ativo_base": raiz + "11",        # padrão antigo (BOVA11); o Wheel corrige para o ativo real
        "tipo_opcao": tipo_opcao,
        "mes": mes,
        "strike": float(strike),          # número do ticker -- NÃO é necessariamente o strike real
        "semana": semana.replace("W", "") if semana else "3",  # semana 3 é a "padrão" sem sufixo
    }


if __name__ == "__main__":
    testes = ["BOVAT170W4", "BOVAU170W1", "BOVAA170W1", "BBASW165W2", "BBSEW372", "VALEK70W5"]
    for t in testes:
        print(interpretar_ticker_opcao(t))
