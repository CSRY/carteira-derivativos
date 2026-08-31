def numero_br(valor: float, casas: int = 2) -> str:
    """Formata um número no padrão brasileiro: 1234.5 -> '1.234,50'"""
    texto = f"{valor:,.{casas}f}"
    texto = texto.replace(",", "§").replace(".", ",").replace("§", ".")
    return texto


def moeda_br(valor: float) -> str:
    """Formata como moeda brasileira: 1234.5 -> 'R$ 1.234,50'"""
    return f"R$ {numero_br(valor, 2)}"


def data_iso_para_br(data_iso: str) -> str:
    """Converte 'AAAA-MM-DD' (ou timestamp ISO completo) para 'DD/MM/AAAA'."""
    if not data_iso:
        return "-"
    partes = data_iso[:10].split("-")
    if len(partes) != 3:
        return data_iso
    ano, mes, dia = partes
    return f"{dia}/{mes}/{ano}"


def data_br_para_iso(data_br: str) -> str:
    """Converte 'DD/MM/AAAA' para 'AAAA-MM-DD' (formato interno de armazenamento)."""
    partes = data_br.strip().split("/")
    if len(partes) != 3:
        raise ValueError("Data inválida. Use o formato DD/MM/AAAA (ex: 29/08/2026).")

    dia, mes, ano = partes
    if len(ano) != 4 or len(mes) != 2 or len(dia) != 2:
        raise ValueError("Data inválida. Use o formato DD/MM/AAAA (ex: 29/08/2026).")

    if not (dia.isdigit() and mes.isdigit() and ano.isdigit()):
        raise ValueError("Data inválida. Use apenas números no formato DD/MM/AAAA.")

    return f"{ano}-{mes}-{dia}"