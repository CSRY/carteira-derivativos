"""
Fonte de dados: Fundamentus (páginas públicas, sem navegador).

Substitui o Status Invest como fonte PRINCIPAL, porque o Status Invest bloqueia o acesso
automático depois da primeira página ("Um momento…"). Aqui:
  - indicadores de TODAS as ações e de TODOS os FIIs vêm de UMA tabela cada (uma requisição);
  - proventos e datas de FII vêm de uma página leve por ativo.
Tudo é lido com requests + BeautifulSoup.
"""

import re
import time

import requests
from bs4 import BeautifulSoup

URL_ACOES = "https://www.fundamentus.com.br/resultado.php"
URL_FIIS = "https://www.fundamentus.com.br/fii_resultado.php"
URL_PROVENTOS_ACAO = "https://www.fundamentus.com.br/proventos.php?papel={ticker}&tipo=2"
URL_PROVENTOS_FII = "https://www.fundamentus.com.br/fii_proventos.php?papel={ticker}&tipo=2"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
PAUSA_ENTRE_PAGINAS_S = 0.4  # educado com o site nas buscas página a página

# Coluna da tabela de ações -> campo do app
COLUNAS_ACOES = {
    "P/L": "p_l",
    "P/VP": "p_vp",
    "Div.Yield": "dy",
    "EV/EBITDA": "ev_ebitda",
    "ROIC": "roic",
    "ROE": "roe",
    "Mrg. Líq.": "m_liquida",
    "Cresc. Rec.5a": "cagr_receitas_5a",
}
# Em bancos/seguradoras a Fundamentus mostra 0,00 onde o indicador não se aplica:
# nesses campos, zero exato vira "sem dado" (o Status Invest mostrava "-").
CAMPOS_ZERO_E_VAZIO = {"p_l", "ev_ebitda", "roic", "m_liquida", "cagr_receitas_5a", "p_vp"}

TIPOS_PROVENTO = {"JRS CAP PROPRIO": "JCP", "JUROS SOBRE CAPITAL PROPRIO": "JCP"}


def _numero(texto: str) -> float | None:
    """'1.234,56' / '8,09%' / '-1,26%' -> float; vazio ou inválido -> None."""
    texto = (texto or "").strip().replace("%", "")
    match = re.search(r"-?\d{1,3}(?:\.\d{3})*(?:,\d+)?|-?\d+(?:,\d+)?", texto)
    if not match:
        return None
    try:
        return float(match.group(0).replace(".", "").replace(",", "."))
    except ValueError:
        return None


class LimiteDoSite(Exception):
    """O site responde com página vazia quando recebe pedidos rápidos demais."""


def _baixar_pagina(url: str) -> BeautifulSoup:
    """Baixa e interpreta a página com a codificação que o site declara (ISO-8859-1). Deixar o
    BeautifulSoup adivinhar falhava em algumas páginas (a tabela "sumia")."""
    resposta = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    resposta.raise_for_status()
    if not resposta.content.strip():
        raise LimiteDoSite("a Fundamentus pediu uma pausa (resposta vazia)")
    return BeautifulSoup(resposta.content, "html.parser", from_encoding=resposta.encoding or "iso-8859-1")


def _baixar_tabela(url: str) -> tuple[list[str], list[list[str]]]:
    """Retorna (cabeçalho, linhas) da primeira tabela da página. Lança exceção se não houver tabela."""
    tabela = _baixar_pagina(url).find("table")
    if tabela is None:
        raise ValueError("tabela não encontrada")
    cabecalho = [th.get_text(strip=True) for th in tabela.find_all("th")]
    linhas = []
    for tr in tabela.find_all("tr"):
        celulas = [td.get_text(strip=True) for td in tr.find_all("td")]
        if celulas:
            linhas.append(celulas)
    return cabecalho, linhas


# ---------- Indicadores (uma requisição para todos) ----------

def buscar_indicadores_acoes() -> dict:
    """{ticker: {campo: valor}} para todas as ações da tabela (inclui 'dividendos_12m')."""
    cabecalho, linhas = _baixar_tabela(URL_ACOES)
    idx = {nome: i for i, nome in enumerate(cabecalho)}
    resultado = {}
    for linha in linhas:
        ticker = linha[0].upper()
        dados = {}
        for coluna, campo in COLUNAS_ACOES.items():
            if coluna in idx and idx[coluna] < len(linha):
                valor = _numero(linha[idx[coluna]])
                if valor == 0 and campo in CAMPOS_ZERO_E_VAZIO:
                    valor = None
                dados[campo] = valor
        cotacao = _numero(linha[idx["Cotação"]]) if "Cotação" in idx else None
        if dados.get("dy") is not None and cotacao:
            dados["dividendos_12m"] = round(cotacao * dados["dy"] / 100, 4)
        resultado[ticker] = dados
    return resultado


def buscar_indicadores_fiis() -> dict:
    """{ticker: {'dy', 'p_vp', 'dividendos_12m'}} para todos os FIIs da tabela."""
    cabecalho, linhas = _baixar_tabela(URL_FIIS)
    idx = {nome: i for i, nome in enumerate(cabecalho)}
    i_cot = next((i for nome, i in idx.items() if nome.startswith("Cota")), None)
    resultado = {}
    for linha in linhas:
        ticker = linha[0].upper()
        dy = _numero(linha[idx["Dividend Yield"]]) if "Dividend Yield" in idx else None
        p_vp = _numero(linha[idx["P/VP"]]) if "P/VP" in idx else None
        cotacao = _numero(linha[i_cot]) if i_cot is not None else None
        dados = {"dy": dy, "p_vp": p_vp or None}
        if dy is not None and cotacao:
            dados["dividendos_12m"] = round(cotacao * dy / 100, 4)
        resultado[ticker] = dados
    return resultado


# ---------- Proventos e datas de FII (uma página por ativo) ----------

def buscar_proventos(ticker: str, eh_fii: bool, max_linhas: int = 8) -> list[dict]:
    """
    Últimas distribuições do ativo, no formato usado pelo app:
    [{"tipo", "data_com" (DD/MM/AAAA), "pagamento" (DD/MM/AAAA), "valor"}].
    Lança exceção se a página não tiver a tabela (ex: ativo que a Fundamentus não cobre).
    """
    url = (URL_PROVENTOS_FII if eh_fii else URL_PROVENTOS_ACAO).format(ticker=ticker.strip().upper())
    cabecalho, linhas = _baixar_tabela(url)
    cab = [c.lower() for c in cabecalho]

    def indice(*nomes):
        for i, c in enumerate(cab):
            if any(n in c for n in nomes):
                return i
        return None

    i_data = indice("data com", "data")  # FII: "Última Data Com"; ação: "Data"
    i_pag = indice("pagamento")
    i_tipo = indice("tipo")
    i_valor = indice("valor")
    i_por = indice("por quantas")

    resultado = []
    for linha in linhas:
        if i_pag is None or i_pag >= len(linha):
            continue
        pagamento = linha[i_pag].strip()
        if not re.match(r"\d{2}/\d{2}/\d{4}", pagamento):
            continue  # sem data de pagamento definida
        valor = _numero(linha[i_valor]) if i_valor is not None else None
        por = _numero(linha[i_por]) if i_por is not None and i_por < len(linha) else None
        if valor is not None and por and por > 1:
            valor = valor / por
        tipo = (linha[i_tipo].strip().upper() if i_tipo is not None else None) or None
        resultado.append({
            "tipo": TIPOS_PROVENTO.get(tipo, tipo),
            "data_com": linha[i_data].strip() if i_data is not None else None,
            "pagamento": pagamento,
            "valor": valor,
        })
        if len(resultado) >= max_linhas:
            break
    return resultado


def buscar_datas_fii(ticker: str) -> dict:
    """Data Com e Pagamento mais recentes do FII, no formato de datas_fii.py."""
    proventos = buscar_proventos(ticker, eh_fii=True, max_linhas=1)
    data_com = proventos[0]["data_com"] if proventos else None
    pagamento = proventos[0]["pagamento"] if proventos else None

    def dia(texto):
        m = re.match(r"(\d{1,2})/\d{1,2}/\d{4}", texto or "")
        return int(m.group(1)) if m else None

    return {
        "data_com_completa": data_com,
        "pagamento_completa": pagamento,
        "data_com_dia": dia(data_com),
        "pagamento_dia": dia(pagamento),
    }


def pausa():
    time.sleep(PAUSA_ENTRE_PAGINAS_S)


# ---------- Catálogo completo (aba Explorar Ativos) ----------

URL_NOMES_ACOES = "https://www.fundamentus.com.br/detalhes.php"
URL_BUSCA_AVANCADA = "https://www.fundamentus.com.br/buscaavancada.php"
URL_ACOES_SETOR = "https://www.fundamentus.com.br/resultado.php?setor={setor}"

# Setor da Fundamentus -> setor já usado no catálogo do app (o que não estiver aqui
# entra com o próprio nome da Fundamentus).
SETORES_CATALOGO = {
    "Água e Saneamento": "Saneamento",
    "Alimentos Processados": "Alimentos e Bebidas",
    "Bebidas": "Alimentos e Bebidas",
    "Automóveis e Motocicletas": "Automotivo/Autopeças",
    "Comércio": "Varejo",
    "Comércio e Distribuição": "Varejo",
    "Computadores e Equipamentos": "Tecnologia",
    "Programas e Serviços": "Tecnologia",
    "Construção e Engenharia": "Construção Civil",
    "Embalagens": "Industrial/Bens de Capital",
    "Equipamentos": "Industrial/Bens de Capital",
    "Máquinas e Equipamentos": "Industrial/Bens de Capital",
    "Materiais Diversos": "Industrial/Bens de Capital",
    "Material de Transporte": "Industrial/Bens de Capital",
    "Exploração de Imóveis": "Shoppings/Imóveis Comerciais",
    "Gás": "Petróleo e Gás",
    "Petróleo, Gás e Biocombustíveis": "Petróleo e Gás",
    "Hoteis e Restaurantes": "Hotéis e Restaurantes",
    "Intermediários Financeiros": "Bancos",
    "Securitizadoras de Recebíveis": "Financeiro/Pagamentos",
    "Serviços Financeiros Diversos": "Financeiro/Pagamentos",
    "Madeira e Papel": "Papel e Celulose",
    "Medicamentos e Outros Produtos": "Farmácia/Farmacêutica",
    "Mineração": "Mineração e Siderurgia",
    "Siderurgia e Metalurgia": "Mineração e Siderurgia",
    "Outros Títulos": "Outros",
    "Previdência e Seguros": "Seguros",
    "Produtos de Uso Pessoal e de Limpeza": "Cosméticos/Higiene Pessoal",
    "Serv.Méd.Hospit. Análises e Diagnósticos": "Saúde/Hospitais/Planos",
    "Tecidos, Vestuário e Calçados": "Vestuário/Calçados",
    "Transporte": "Locação/Logística/Transporte",
}
SETOR_FII_GENERICO = "FII - Fundo Imobiliário"
# A Fundamentus devolve página vazia depois de 3-4 pedidos seguidos; com 4 s entre eles, não.
PAUSA_ENTRE_SETORES_S = 4.0
PAUSA_APOS_LIMITE_S = 20.0


def _nome_fii(razao_social: str) -> str:
    """Encurta a razão social ('... FUNDO DE INVESTIMENTO IMOBILIÁRIO - FII' -> '... FII')."""
    nome = re.sub(r"\s+", " ", razao_social or "").strip()
    nome = re.sub(r"\bRESP(ONSABILIDADE|\.)? LIMITADA\b", "", nome, flags=re.I)
    tem_fii = re.search(r"FUNDO DE INVESTIMENTO IMOBILI[AÁ]RIO|\bFII\b", nome, flags=re.I)
    nome = re.sub(r"FUNDO DE INVESTIMENTO IMOBILI[AÁ]RIO|\bFII\b", " ", nome, flags=re.I)
    nome = re.sub(r"(\s*-\s*)+", " - ", nome)
    nome = re.sub(r"\s+", " ", nome).strip(" -")
    return f"{nome} FII" if tem_fii and nome else (nome or razao_social or "")


def buscar_catalogo(callback=None) -> list[tuple]:
    """
    Todas as ações e FIIs listados na Fundamentus: [(ticker, empresa, setor, tipo)].
    Ações: nome comercial (1 página) + setor (1 página por setor, com pausa); FIIs: razão
    social e segmento vêm da própria tabela de FIIs. Lança exceção se a internet falhar.
    """
    avisar = callback or (lambda texto: None)
    avisar("Baixando a lista de ações...")
    _, linhas = _baixar_tabela(URL_NOMES_ACOES)
    nomes = {l[0].upper(): (l[1] or (l[2] if len(l) > 2 else "")) for l in linhas if l and l[0]}

    seletor = _baixar_pagina(URL_BUSCA_AVANCADA).find("select", {"name": "setor"})
    setores = [(o.get("value"), o.get_text(strip=True)) for o in seletor.find_all("option")] if seletor else []
    setores = [(v, n) for v, n in setores if v]

    setor_de = {}
    for i, (valor, nome) in enumerate(setores, 1):
        avisar(f"Setores das ações {i}/{len(setores)}: {nome}")
        time.sleep(PAUSA_ENTRE_SETORES_S)
        for tentativa in range(3):
            try:
                _, linhas = _baixar_tabela(URL_ACOES_SETOR.format(setor=valor))
                break
            except LimiteDoSite:
                time.sleep(PAUSA_APOS_LIMITE_S * (tentativa + 1))
            except ValueError:  # setor sem nenhuma ação listada
                linhas = []
                break
        else:
            raise LimiteDoSite("a Fundamentus continuou recusando os pedidos; tente mais tarde")
        for l in linhas:
            setor_de[l[0].upper()] = SETORES_CATALOGO.get(nome, nome)

    itens = [(t, nomes.get(t, ""), setor_de.get(t, "Outros"), "Ação BR")
             for t in sorted(set(nomes) | set(setor_de)) if re.fullmatch(r"[A-Z0-9]{4,7}", t)]

    avisar("Baixando a lista de FIIs...")
    time.sleep(PAUSA_ENTRE_SETORES_S)
    tabela = _baixar_pagina(URL_FIIS).find("table")
    if tabela is None:
        raise ValueError("tabela de FIIs não encontrada")
    for tr in tabela.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        ticker = tds[0].get_text(strip=True).upper()
        if not re.fullmatch(r"[A-Z0-9]{4,7}", ticker):
            continue
        dica = tds[0].find(attrs={"title": True})
        # O "Segmento" da Fundamentus não é confiável (HGLG11 aparece como Multicategoria,
        # MXRF11 como Logística): todos os FIIs ficam no setor genérico do catálogo.
        itens.append((ticker, _nome_fii(dica["title"]) if dica else "", SETOR_FII_GENERICO, "FII"))
    return itens
