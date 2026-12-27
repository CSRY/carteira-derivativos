import re
from opcoes_utils import interpretar_ticker_opcao

# Regex para linhas de OPÇÕES na tabela "Negócios realizados".
# Aceita dois formatos de "Tipo Mercado":
#   - Nota definitiva: "OPCAO DE COMPRA" / "OPCAO DE VENDA" (com Prazo mês/ano)
#   - Nota prévia:      "OPÇÃO" genérico (sem Prazo preenchido)
LINHA_NEGOCIO_REGEX = re.compile(
    r"^\d+-\w+\s+"                                  # Q-Negociação (ex: 1-BOVESPA)
    r"([CV])\s+"                                    # C/V
    r"(OP[ÇC][ÃA]O(?:\s+DE\s+(?:COMPRA|VENDA))?)\s+"  # Tipo Mercado (com ou sem "DE COMPRA/VENDA")
    r"(?:(\d{2}/\d{2})\s+)?"                        # Prazo (mês/ano) -- opcional, some em notas prévia
    r"([A-Z0-9]+)\s+"                               # Ticker (Especificação do título)
    r"(\d+)\s+"                                     # Quantidade
    r"([\d,]+)\s+"                                  # Preço/Ajuste
    r"([\d.,]+)\s+"                                 # Valor Operação
    r"([DC])$"                                      # D/C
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

# Regex para EXERCÍCIO de opções (sai na nota "À Vista"): "EXERC OPC VENDA KLBNX161E 100 16,19 ..."
# O ticker é o da opção com um 'E' no final; o preço é o strike.
LINHA_EXERCICIO_REGEX = re.compile(
    r"^\d+-\w+\s+"                          # Q-Negociação
    r"([CV])\s+"                            # C/V do ATIVO
    r"EXERC\w*\.?\s+OP\w*\.?\s+(?:DE\s+)?(COMPRA|VENDA)\s+"  # opção de COMPRA (call) ou VENDA (put)
    r"(?:\d{2}/\d{2}\s+)?"                 # Prazo (opcional)
    r"([A-Z0-9]+)\s+"                      # Ticker da opção + 'E'
    r"(?:\D+\s+)?"                         # Espécie do papel (opcional, ex: ON)
    r"([\d.]+)\s+"                         # Quantidade
    r"([\d.,]+)\s+"                        # Strike
    r"([\d.,]+)\s+"                        # Valor
    r"([DC])$"                             # D/C
)

NUMERO_NOTA_REGEX = re.compile(r"(\d+)\s*\r?\n\s*Nr\.\s*nota", re.MULTILINE)
DATA_PREGAO_REGEX = re.compile(r"(\d{2}/\d{2}/\d{4})\s*\r?\n\s*Data preg[ãa]o", re.MULTILINE)
# Variante (algumas notas/prévias): "Data pregão: 04/12/2026" na mesma linha
DATA_PREGAO_MESMA_LINHA_REGEX = re.compile(r"Data\s+(?:do\s+)?preg[ãa]o\s*:?\s*(\d{2}/\d{2}/\d{4})", re.IGNORECASE)

# Rodapé da nota: "Líquido para 18/11/2026 1.234,56 D" -- valor que de fato entra/sai da conta
# (já com taxas e emolumentos). D = débito (sai dinheiro), C = crédito (entra dinheiro).
LIQUIDO_REGEX = re.compile(
    r"L[íi]quido\s+para\s+(\d{2}/\d{2}/\d{4})\s+(-?[\d.]+,\d{2})(?:\s*\|?\s*([DC]))?",
    re.IGNORECASE,
)

# Ex: 'CMIG4F' -> letra antes do F é dígito ('4') -> fracionária -> vira 'CMIG4'
SUFIXO_FRACIONARIO_REGEX = re.compile(r"^([A-Z]+\d+)F$")


def _texto_para_numero(valor: str) -> float:
    """Converte '1.234,56' -> 1234.56"""
    return float(valor.replace(".", "").replace(",", "."))


def _remover_sufixo_fracionario(ticker: str) -> str:
    """
    Ações fracionárias aparecem na nota com um 'F' extra no final do ticker
    (ex: CMIG4F, PETR4F) -- é o MESMO ativo da ação comum (CMIG4, PETR4),
    só negociado em quantidade unitária em vez de lotes de 100. Aqui
    removemos esse 'F' para que a fracionária entre na carteira como parte
    da mesma posição da ação comum, em vez de virar um ativo separado.

    Só remove o F se o caractere anterior for um dígito (padrão letra+número
    de tickers B3), para não mexer em tickers que legitimamente terminam em F.
    """
    match = SUFIXO_FRACIONARIO_REGEX.match(ticker)
    return match.group(1) if match else ticker


def _extrair_cabecalho(texto: str) -> tuple[str | None, str | None]:
    numero_nota = None
    data_pregao = None

    match_numero = NUMERO_NOTA_REGEX.search(texto)
    if match_numero:
        numero_nota = match_numero.group(1)
    else:
        print("⚠️  Aviso: não consegui identificar o número da nota no PDF "
              "(comum em notas prévias, que não têm esse campo). "
              "A trava de nota duplicada não vai funcionar para esta importação.")

    match_data = DATA_PREGAO_REGEX.search(texto) or DATA_PREGAO_MESMA_LINHA_REGEX.search(texto)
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

        # Só faz a conferência cruzada quando a nota especifica COMPRA/VENDA
        # explicitamente no Tipo Mercado. Notas prévia só dizem "OPÇÃO"
        # (sem distinguir call/put), então nesse caso confiamos só na letra
        # do ticker, que já é a fonte de verdade.
        if "COMPRA" in tipo_mercado or "VENDA" in tipo_mercado:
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
            "prazo": prazo or "",
            "dc": dc,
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

        ticker_original = ticker
        ticker = _remover_sufixo_fracionario(ticker)

        if ticker != ticker_original:
            print(f"ℹ️  Ação fracionária detectada: {ticker_original} -> considerada como {ticker}")

        operacoes.append({
            "ticker": ticker,
            "operacao": "Compra" if cv == "C" else "Venda",
            "quantidade": int(quantidade),
            "preco": _texto_para_numero(preco),
            "valor_total": _texto_para_numero(valor),
            "dc": dc,
        })

    return operacoes


def _extrair_exercicios(texto: str) -> list[dict]:
    """Extrai os exercícios de opções da nota (o valor deles já faz parte do 'Líquido para')."""
    exercicios = []
    for linha in texto.split("\n"):
        match = LINHA_EXERCICIO_REGEX.match(linha.strip())
        if not match:
            continue
        cv, tipo, ticker, quantidade, strike, valor, dc = match.groups()
        exercicios.append({
            "ticker": ticker[:-1] if ticker.endswith("E") else ticker,
            "tipo_opcao": "CALL" if tipo == "COMPRA" else "PUT",
            "operacao": "Compra" if cv == "C" else "Venda",
            "quantidade": int(quantidade.replace(".", "")),
            "preco": _texto_para_numero(strike),
            "valor_total": _texto_para_numero(valor),
            "dc": dc,
        })
    return exercicios


def _extrair_liquido(texto: str, negocios: list[dict], acoes: list[dict]) -> dict:
    """
    Valor que a nota movimenta na conta (positivo = entra dinheiro, negativo = sai).
    Usa o 'Líquido para' do rodapé (já com taxas). Se não encontrar (ex: nota prévia),
    estima pela soma das operações (vendas - compras), SEM taxas.
    Retorna {"valor", "data_liquidacao" (DD/MM/AAAA ou None), "estimado" (bool)}.
    """
    estimado = sum(
        (op["valor_total"] if op.get("dc") == "C" else -op["valor_total"])
        for op in [*negocios, *acoes]
    )
    estimado = round(estimado, 2)

    matches = LIQUIDO_REGEX.findall(texto)
    if matches:
        # Notas com várias páginas repetem o rodapé -- vale o último
        data_liq, valor_txt, dc = matches[-1]
        valor = _texto_para_numero(valor_txt.lstrip("-"))
        if dc:
            valor = valor if dc.upper() == "C" else -valor
        elif valor_txt.startswith("-"):
            valor = -valor
        elif estimado < 0:
            valor = -valor  # sem D/C nem sinal: segue o sentido das operações
        return {"valor": round(valor, 2), "data_liquidacao": data_liq, "estimado": False}

    return {"valor": estimado, "data_liquidacao": None, "estimado": True}


def extrair_dados_nota(caminho_pdf: str) -> dict:
    """
    Lê um PDF de nota de corretagem BTG (definitiva ou prévia) e retorna
    um dicionário com:
    - numero_nota: identificador único da nota (pode ser None em notas prévia)
    - data_pregao: data da negociação (formato DD/MM/AAAA)
    - negocios: lista de negócios BRUTOS de opções (linha por linha)
    - acoes: lista de operações BRUTAS de ações/FIIs/ETFs à vista (linha por linha,
      já com o sufixo 'F' de ações fracionárias removido)
    - exercicios: opções exercidas (ticker da opção, strike, quantidade)
    - liquido: {"valor", "data_liquidacao", "estimado"} -- quanto a nota movimenta no saldo
    """
    import pdfplumber  # carregado só ao ler uma nota
    with pdfplumber.open(caminho_pdf) as pdf:
        texto_completo = ""
        for pagina in pdf.pages:
            texto_completo += (pagina.extract_text() or "") + "\n"

    numero_nota, data_pregao = _extrair_cabecalho(texto_completo)
    negocios = _extrair_negocios_opcoes(texto_completo)
    acoes = _extrair_operacoes_acoes(texto_completo)
    exercicios = _extrair_exercicios(texto_completo)
    liquido = _extrair_liquido(texto_completo, negocios, [*acoes, *exercicios])

    return {
        "numero_nota": numero_nota,
        "data_pregao": data_pregao,
        "negocios": negocios,
        "acoes": acoes,
        "exercicios": exercicios,
        "liquido": liquido,
    }


def linhas_operacoes(dados: dict) -> list[str]:
    """
    Cada negócio bruto da nota (opções e ações) como texto 'C|TICKER|QTD|PREÇO', ordenado.
    Exercícios entram como 'E|PUT|C|TICKER|QTD|STRIKE' (o Wheel usa para não descontar 2x do saldo).
    Serve de "impressão digital" da nota: notas prévias não têm número, então é por aqui
    que o app reconhece uma prévia repetida -- e as prévias contidas numa nota definitiva.
    """
    linhas = []
    for op in [*dados.get("negocios", []), *dados.get("acoes", [])]:
        cv = "C" if op["operacao"] == "Compra" else "V"
        linhas.append(f"{cv}|{op['ticker']}|{op['quantidade']}|{op['preco']:.4f}")
    for ex in dados.get("exercicios", []):
        cv = "C" if ex["operacao"] == "Compra" else "V"
        linhas.append(f"E|{ex['tipo_opcao']}|{cv}|{ex['ticker']}|{ex['quantidade']}|{ex['preco']:.4f}")
    return sorted(linhas)


def chave_nota_previa(dados: dict) -> str:
    import hashlib
    base = (dados.get("data_pregao") or "") + "#" + ";".join(linhas_operacoes(dados))
    return "PREVIA:" + hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]


def operacoes_contidas(menor: list[str], maior: list[str]) -> bool:
    """True se todos os negócios de 'menor' (com repetição) aparecem em 'maior'."""
    from collections import Counter
    return bool(menor) and not (Counter(menor) - Counter(maior))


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
    ao entrar em 'Meus Ativos'. Como o ticker já vem sem o sufixo 'F' desde a
    extração, compras normais e fracionárias do mesmo papel se juntam aqui
    automaticamente num só grupo.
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