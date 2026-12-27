"""
Leitura da planilha de ativos aceitos como margem (garantia) para opções.

Aceita Excel (.xlsx, .xlsm e o antigo .xls) e CSV (separado por ; , tab ou |, em UTF-8 ou no
padrão do Excel brasileiro). Formato da planilha original (todas as abas são lidas):
  coluna B = ticker (ex.: BRAX11), coluna C = nome (ex.: ISHARES BRAXCI),
  coluna D = código ISIN (ex.: BRBRAXCTF002 -- identificador internacional do papel).
Se o arquivo vier com as colunas em outra posição (ex.: CSV sem a coluna A vazia), a coluna do
ticker e a do ISIN são achadas pelo conteúdo. Títulos, cabeçalhos e linhas em branco são ignorados.
"""

import csv
import io
import os
import re

RE_TICKER = re.compile(r"^[A-Z0-9]{4}\d{1,2}[A-Z]?$")    # PETR4, BRAX11, AAPL34, PETR4F...
RE_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}\d$")          # BRBRAXCTF002
COLUNA_TICKER_PADRAO = 1  # B
EXTENSOES = (".xlsx", ".xlsm", ".xls", ".csv", ".txt")

SETOR_RENDA_FIXA = "Renda Fixa"  # genérico; a IA detalha (Tesouro Selic, Tesouro IPCA+...)
PALAVRAS_ETF = ("ETF", "ISHARES", "IT NOW", "TREND", "INDICE", "ÍNDICE", "INDEX")
# Nome curto da B3: ETF de ações/exterior termina em "CI" (cotas de índice, ex.: "ISHARES BRAXCI");
# os de renda fixa, em "F11" (ex.: "INVESTO LFTBF11", "BTGP B2035  F11 ER")
RE_NOME_ETF_ACOES = re.compile(r"CI(\s+ER)?$")
RE_NOME_ETF_RF = re.compile(r"F11(\s+ER)?$")
# Começo de palavra que indica índice de ações/exterior/cripto (checado antes da renda fixa)
RE_RENDA_VARIAVEL = re.compile(r"\b(IBOV|BOVA|SP500|S&P|IDIV|SMLL|SMAL|BRAX|NASD|EUA|MSCI|ACWI|DIVD|ESG|OURO|GOLD|"
                               r"BTC|ETH|CRIPTO|HASH|PRATA)")
# Começo de palavra que indica renda fixa (Selic/LFT, IPCA/IMA-B/NTN-B, prefixado/IRF-M/LTN, crédito, CDI...)
RE_RENDA_FIXA = re.compile(r"\b(TESOURO|SELIC|LFT|LTN|NTN|IPCA|DIPCA|IMA|IRF|IDKA|PRE|PRÉ|POS|PÓS|TD\d|B20\d\d|"
                           r"B5|NB\d|DEB|CDI|DI\b|JR\d|CASH|INF\b|INF |TEVA|MARG|LIQ|SFIX|CURTO|LONG|RENDA FIXA)")


def _texto(celula) -> str:
    if celula is None:
        return ""
    if isinstance(celula, float) and celula.is_integer():
        celula = int(celula)
    return str(celula).strip()


# ---------- Leitores: cada um devolve uma lista de linhas (listas de textos) ----------

def _linhas_xlsx(caminho: str) -> list[list[str]]:
    from openpyxl import load_workbook
    livro = load_workbook(caminho, read_only=True, data_only=True)
    try:
        return [[_texto(c) for c in linha] for aba in livro.worksheets
                for linha in aba.iter_rows(values_only=True)]
    finally:
        livro.close()


def _linhas_xls(caminho: str) -> list[list[str]]:
    try:
        import xlrd
    except ImportError:
        raise ValueError("Para ler .xls (Excel antigo) falta a biblioteca xlrd: rode "
                         "'pip install xlrd' ou salve o arquivo como .xlsx.")
    livro = xlrd.open_workbook(caminho)
    return [[_texto(c) for c in aba.row_values(i)] for aba in livro.sheets() for i in range(aba.nrows)]


def _linhas_csv(caminho: str) -> list[list[str]]:
    with open(caminho, "rb") as f:
        bruto = f.read()
    for codificacao in ("utf-8-sig", "cp1252"):  # cp1252 = "CSV (separado por ;)" do Excel em português
        try:
            texto = bruto.decode(codificacao)
            break
        except UnicodeDecodeError:
            continue
    amostra = texto[:20000]
    try:
        separador = csv.Sniffer().sniff(amostra, delimiters=";,\t|").delimiter
    except csv.Error:
        separador = max(";,\t|", key=amostra.count)
    return [[_texto(c) for c in linha] for linha in csv.reader(io.StringIO(texto), delimiter=separador)]


def _ler_linhas(caminho: str) -> list[list[str]]:
    extensao = os.path.splitext(caminho)[1].lower()
    if extensao not in EXTENSOES:
        raise ValueError(f"Formato '{extensao or 'sem extensão'}' não suportado. Use Excel (.xlsx, .xls) ou CSV.")
    leitor = {".xls": _linhas_xls, ".csv": _linhas_csv, ".txt": _linhas_csv}.get(extensao, _linhas_xlsx)
    try:
        return leitor(caminho)
    except ValueError:
        raise
    except Exception as e:
        if extensao == ".xls":  # muitos ".xls" exportados por sites são, na verdade, HTML ou CSV
            try:
                return _linhas_csv(caminho)
            except Exception:
                pass
        raise ValueError(f"Não foi possível abrir o arquivo: {e}")


def _normalizar(valor: str) -> str:
    """'LFTBETF11' (como a B3 lista alguns ETFs) -> 'LFTB11', o ticker negociado."""
    return re.sub(r"^([A-Z0-9]{4})ETF(\d{2})$", r"\1\2", (valor or "").upper().replace(" ", ""))


def _coluna_com_mais(linhas: list[list[str]], regex, preferida: int | None = None) -> tuple[int | None, int]:
    contagem = {}
    for linha in linhas:
        for i, valor in enumerate(linha):
            if regex.match(_normalizar(valor)):
                contagem[i] = contagem.get(i, 0) + 1
    if not contagem:
        return None, 0
    maior = max(contagem.values())
    if preferida is not None and contagem.get(preferida) == maior:
        return preferida, maior
    coluna = min(i for i, n in contagem.items() if n == maior)
    return coluna, maior


def ler_planilha(caminho: str) -> tuple[list[tuple], int]:
    """
    Retorna ([(ticker, nome, isin)], linhas_ignoradas). Lança ValueError com mensagem clara se o
    arquivo não puder ser lido ou não tiver tickers.
    """
    linhas = _ler_linhas(caminho)
    col_ticker, _ = _coluna_com_mais(linhas, RE_TICKER, preferida=COLUNA_TICKER_PADRAO)
    if col_ticker is None:
        raise ValueError("Nenhum ticker encontrado no arquivo. Confira se é a planilha certa "
                         "(B = ticker, C = nome, D = código ISIN).")
    col_isin, _ = _coluna_com_mais(linhas, RE_ISIN)
    col_nome = col_ticker + 1 if col_ticker + 1 != col_isin else None

    def celula(linha, i):
        return linha[i] if i is not None and i < len(linha) else ""

    itens, vistos, ignoradas = [], set(), 0
    for linha in linhas:
        ticker = _normalizar(celula(linha, col_ticker))
        if not ticker:
            continue
        if not RE_TICKER.match(ticker):
            ignoradas += 1
            continue
        if ticker in vistos:
            continue
        vistos.add(ticker)
        isin = celula(linha, col_isin).upper().replace(" ", "")
        itens.append((ticker, re.sub(r"\s+", " ", celula(linha, col_nome)), isin if RE_ISIN.match(isin) else None))
    return itens, ignoradas


def tipo_e_setor(ticker: str, nome: str, isin: str | None) -> tuple[str, str]:
    """
    Palpite de tipo/setor para ativos da lista que ainda não estão no catálogo. O ISIN ajuda:
    'ACN'/'UNT' = ação ou unit, 'BDR' = BDR, 'CTF' = cotas de fundo (FII ou ETF, decidido pelo nome).
    O setor fica "Outros" para a IA do catálogo completar depois.
    """
    from fundamentus import SETOR_FII_GENERICO
    especie = isin[6:9] if isin else ""
    nome_up = f" {(nome or '').upper()} "
    if especie == "BDR" or re.search(r"3[2-5]$|39$", ticker):
        return "BDR", "Outros"
    if especie == "CTF" or (not especie and ticker.endswith("11") and "FII" in nome_up):
        nome_limpo = nome_up.strip()
        if re.match(r"(FII|FDO INV IMOB|FUNDO DE INVESTIMENTO IMOBILI)", nome_limpo):
            return "FII", SETOR_FII_GENERICO  # nome curto de FII começa com "FII" (e também termina em "CI")
        acoes, rf = RE_NOME_ETF_ACOES.search(nome_limpo), RE_NOME_ETF_RF.search(nome_limpo)
        if acoes or rf or any(p in nome_up for p in PALAVRAS_ETF):
            if RE_RENDA_VARIAVEL.search(nome_up) or acoes:
                return "ETF", "ETF - Renda Variável"
            if rf or RE_RENDA_FIXA.search(nome_up):
                return "ETF", SETOR_RENDA_FIXA
            return "ETF", "Outros"  # a IA do catálogo decide
        return "FII", SETOR_FII_GENERICO
    return "Ação BR", "Outros"
