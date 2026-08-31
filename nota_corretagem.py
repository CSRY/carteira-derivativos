import re
import pdfplumber
from pathlib import Path
from opcoes_utils import interpretar_ticker_opcao

# Regex para linhas de OPÇÕES na tabela "Negócios realizados" (têm Prazo mês/ano)
LINHA_NEGOCIO_REGEX = re.compile(
    r"^\d+-\w+\s+"                          # Q-Negociação (ex: 1-BOVESPA)
    r"([CV])\s+"                            # C/V
    r"(OPCAO DE (?:COMPRA|VENDA))\s+"       # Tipo Mercado
    r"(\d{2}/\d{2})\s+"                     # Prazo (mes/ano)
    r"([A-Z0-9]+)\s+"                       # Ticker (Especificação do título)
    r"(\d+)\s+"                             # Quantidade
    r"([\d,]+)\s+"                          # Preço/Ajuste
    r"([\d.,]+)\s+"                         # Valor Operação
    r"([DC])$"                              # D/C
)

# Regex para linhas de AÇÕES/FIIs/ETFs À VISTA (sem coluna de Prazo)
LINHA_ACAO_REGEX = re.compile(
    r"^\d+-\w+\s+"                          # Q-Negociação (ex: 1-BOVESPA)
    r"([CV])\s+"                            # C/V
    r"(VISTA)\s+"                           # Tipo Mercado
    r"([A-Z0-9]+)\s+"                       # Ticker
    r"(\d+)\s+"                             # Quantidade
    r"([\d,]+)\s+"                          # Preço/Ajuste
    r"([\d.,]+)\s+"                         # Valor Operação
    r"([DC])$"                              # D/C
)

NUMERO_NOTA_REGEX = re.compile(r"(\d+)\s*\r?\n\s*Nr\.\s*nota", re.MULTILINE)
DATA_PREGAO_REGEX = re.compile(r"(\d{2}/\d{2}/\d{4})\s*\r?\n\s*Data preg[ãa]o", re.MULTILINE)


def _texto_para_numero(valor: str) -> float:
    """Converte '1.234,56' -> 1234.56"""
    return float(valor.replace(".", "").replace(",", "."))


def _extrair_cabecalho(texto: str) -> tuple[str | None, str | None]:
    numero_nota = None
    data_pregao = None

    match_numero = NUMERO_NOTA_REGEX.search(texto)
    if match_numero:
        numero_nota = match_numero.group(1)
    else:
        print("⚠️  Aviso: não consegui identificar o número da nota no PDF. "
              "A trava de nota duplicada não vai funcionar para esta importação.")

    match_data = DATA_PREGAO_REGEX.search(texto)
    if match_data:
        data_pregao = match_data.group(1)

    return numero_nota, data_pregao


def _extrair_negocios_opcoes(texto: str) -> list[dict]:
    """Extrai as linhas de negócios de OPÇÕES do texto já lido do PDF."""
    negocios = []
    linhas = texto.split("\n")

    for linha in linhas:
        linha = linha.strip()
        match = LINHA_NEGOCIO_REGEX.match(linha)
        if not match:
            continue

        cv, tipo_mercado, prazo, ticker, quantidade, preco, valor, dc = match.groups()

        try:
            info_ticker = interpretar_ticker_opcao(ticker)
        except ValueError:
            continue  # ticker não reconhecido como opção -- pula

        tipo_nota = "CALL" if "COMPRA" in tipo_mercado else "PUT"
        if tipo_nota != info_ticker["tipo_opcao"]:
            print(f"⚠️  Aviso: divergência no ticker {ticker} -- nota diz {tipo_nota}, "
                  f"ticker indica {info_ticker['tipo_opcao']}. Confira manualmente.")

        negocios.append({
            "ticker": ticker,
            "ativo_base": info_ticker["ativo_base"],
            "tipo_opcao": info_ticker["tipo_opcao"],
            "mes": info_ticker["mes"],
            "strike": info_ticker["strike"],
            "semana": info_ticker["semana"],
            "operacao": "Compra" if cv == "C" else "Venda",
            "quantidade": int(quantidade),
            "preco": _texto_para_numero(preco),
            "valor_total": _texto_para_numero(valor),
            "prazo": prazo,
        })

    return negocios


def _extrair_operacoes_acoes(texto: str) -> list[dict]:
    """Extrai as linhas de operações À VISTA (ações/FIIs/ETFs) do texto já lido do PDF."""
    operacoes = []
    linhas = texto.split("\n")

    for linha in linhas:
        linha = linha.strip()
        match = LINHA_ACAO_REGEX.match(linha)
        if not match:
            continue

        cv, tipo_mercado, ticker, quantidade, preco, valor, dc = match.groups()

        operacoes.append({
            "ticker": ticker,
            "operacao": "Compra" if cv == "C" else "Venda",
            "quantidade": int(quantidade),
            "preco": _texto_para_numero(preco),
            "valor_total": _texto_para_numero(valor),
        })

    return operacoes


def extrair_dados_nota(caminho_pdf: str) -> dict:
    """
    Lê um PDF de nota de corretagem BTG e retorna um dicionário com:
    - numero_nota: identificador único da nota
    - data_pregao: data da negociação (formato DD/MM/AAAA)
    - negocios: lista de negócios BRUTOS de opções (linha por linha)
    - acoes: lista de operações BRUTAS de ações/FIIs/ETFs à vista (linha por linha)
    """
    with pdfplumber.open(caminho_pdf) as pdf:
        texto_completo = ""
        for pagina in pdf.pages:
            texto_completo += (pagina.extract_text() or "") + "\n"

    numero_nota, data_pregao = _extrair_cabecalho(texto_completo)
    negocios = _extrair_negocios_opcoes(texto_completo)
    acoes = _extrair_operacoes_acoes(texto_completo)

    return {
        "numero_nota": numero_nota,
        "data_pregao": data_pregao,
        "negocios": negocios,
        "acoes": acoes,
    }


def consolidar_negocios(negocios: list[dict]) -> list[dict]:
    """
    Agrupa negócios de OPÇÕES pelo mesmo ticker, somando quantidade com sinal
    (Compra = positivo, Venda = negativo) e calculando preço médio ponderado
    sobre o volume bruto negociado.
    """
    grupos = {}

    for neg in negocios:
        chave = neg["ticker"]
        sinal = 1 if neg["operacao"] == "Compra" else -1
        qtd_assinada = sinal * neg["quantidade"]

        if chave not in grupos:
            grupos[chave] = {
                **neg,
                "quantidade": 0,
                "valor_total_abs": 0.0,
            }

        grupos[chave]["quantidade"] += qtd_assinada
        grupos[chave]["valor_total_abs"] += neg["valor_total"]

    consolidado = []
    for grupo in grupos.values():
        qtd_total_abs = abs(grupo["quantidade"]) if grupo["quantidade"] != 0 else 1
        grupo["preco"] = round(grupo["valor_total_abs"] / qtd_total_abs, 4)
        grupo["operacao"] = "Comprada" if grupo["quantidade"] > 0 else (
            "Vendida" if grupo["quantidade"] < 0 else "Zerada"
        )
        del grupo["valor_total_abs"]
        consolidado.append(grupo)

    return consolidado


def consolidar_operacoes_acoes(operacoes: list[dict]) -> list[dict]:
    """
    Agrupa operações de AÇÕES/FIIs/ETFs pelo mesmo ticker + operação
    (Compra ou Venda tratadas separadamente, sem sinal), somando quantidade
    e calculando preço médio ponderado -- para virar UM lote por ticker/operação
    ao entrar em 'Meus Ativos'.
    """
    grupos = {}

    for op in operacoes:
        chave = (op["ticker"], op["operacao"])
        if chave not in grupos:
            grupos[chave] = {**op, "quantidade": 0, "valor_total": 0.0}
        grupos[chave]["quantidade"] += op["quantidade"]
        grupos[chave]["valor_total"] += op["valor_total"]

    consolidado = []
    for grupo in grupos.values():
        grupo["preco"] = round(grupo["valor_total"] / grupo["quantidade"], 4)
        consolidado.append(grupo)

    return consolidado


def formatar_posicao(negocio: dict) -> str:
    """Formata a posição no padrão de mercado: sinal negativo para vendidas."""
    return f"{negocio['quantidade']:+d} {negocio['ticker']}".replace("+", "")