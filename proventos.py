import re
import json
import os
import shutil
import tempfile

STATUSINVEST_FII_URL = "https://statusinvest.com.br/fundos-imobiliarios/{ticker}"
STATUSINVEST_ACAO_URL = "https://statusinvest.com.br/acoes/{ticker}"

USER_AGENT_DESKTOP = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

MAX_LINHAS_PADRAO = 8  # quantas distribuições recentes buscar por ativo


def _criar_perfil_temporario() -> str:
    perfil_dir = tempfile.mkdtemp(prefix="proventos_playwright_")
    pasta_default = os.path.join(perfil_dir, "Default")
    os.makedirs(pasta_default, exist_ok=True)
    with open(os.path.join(pasta_default, "Preferences"), "w", encoding="utf-8") as f:
        json.dump({"translate": {"enabled": False}}, f)
    return perfil_dir


def _numero_brl(texto: str) -> float | None:
    texto = texto.strip()
    match = re.search(r"-?\d{1,3}(?:\.\d{3})*(?:,\d+)?", texto)
    if not match:
        return None
    valor_str = match.group(0).replace(".", "").replace(",", ".")
    try:
        return float(valor_str)
    except ValueError:
        return None


def _rolar_pagina(page):
    altura_total = page.evaluate("document.body.scrollHeight")
    posicao = 0
    while posicao < altura_total:
        page.evaluate(f"window.scrollTo(0, {posicao})")
        page.wait_for_timeout(150)
        posicao += 1400
        altura_total = page.evaluate("document.body.scrollHeight")
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(300)


def _url_para(ticker: str, classe: str) -> str:
    url_base = STATUSINVEST_FII_URL if classe == "FII" else STATUSINVEST_ACAO_URL
    return url_base.format(ticker=ticker.strip().lower())


def _processar_proventos_pagina(page, ticker: str, classe: str, max_linhas: int = MAX_LINHAS_PADRAO,
                                 debug: bool = False) -> list[dict]:
    """
    Navega até a página do ativo e extrai as ÚLTIMAS 'max_linhas' distribuições
    da tabela de proventos (não só a primeira) -- necessário porque em um
    mesmo mês uma ação pode pagar Dividendo E JCP em datas diferentes, e para
    permitir ver o histórico. SEMPRE retorna uma LISTA de dicionários (mesmo
    que vazia), nunca um dicionário único.
    """
    resultados = []

    page.goto(_url_para(ticker, classe), timeout=30000)
    page.wait_for_timeout(2000)
    _rolar_pagina(page)

    tabelas = page.locator("table")
    for i in range(tabelas.count()):
        tabela = tabelas.nth(i)
        try:
            cabecalho = tabela.locator("thead").inner_text(timeout=2000).upper()
        except Exception:
            continue

        if "DATA COM" in cabecalho and "PAGAMENTO" in cabecalho:
            linhas = tabela.locator("tbody tr")
            total_linhas = min(linhas.count(), max_linhas)

            if debug:
                print(f"[debug] tabela {i} bate -- processando {total_linhas} linha(s)")

            for k in range(total_linhas):
                linha = linhas.nth(k)
                celulas = linha.locator("td")
                total_celulas = celulas.count()

                if total_celulas < 3:
                    continue

                textos = [celulas.nth(j).inner_text().strip() for j in range(total_celulas)]

                if debug:
                    print(f"[debug] linha {k}: {textos}")

                tipo = textos[0] if textos[0] else None
                data_com = textos[1] if len(textos) > 1 else None
                pagamento = textos[2] if len(textos) > 2 else None

                valor = None
                for texto_celula in reversed(textos):
                    if "/" in texto_celula:
                        continue
                    candidato = _numero_brl(texto_celula)
                    if candidato is not None:
                        valor = candidato
                        break

                if pagamento:  # só guarda linhas que realmente têm uma data de pagamento
                    resultados.append({
                        "tipo": tipo, "data_com": data_com, "pagamento": pagamento, "valor": valor
                    })
            break

    return resultados


def _buscar_proventos_todos_statusinvest(ativos: list[dict], headless: bool = True,
                            max_linhas: int = MAX_LINHAS_PADRAO, callback_progresso=None) -> dict:
    """
    Busca as distribuições recentes de VÁRIOS ativos reaproveitando o MESMO
    navegador -- ativos: lista de {"ticker": ..., "classe_nome": ...}.
    Retorna {ticker: LISTA_de_dicts} em caso de sucesso, ou
    {ticker: {"erro": str}} (dicionário com a chave 'erro') em caso de falha
    -- nunca um dicionário de distribuição solto.
    """
    resultados = {}
    total = len(ativos)
    perfil_dir = _criar_perfil_temporario()

    try:
        from playwright.sync_api import sync_playwright  # carregado só quando usado
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                perfil_dir,
                headless=headless,
                locale="pt-BR",
                viewport={"width": 1440, "height": 900},
                user_agent=USER_AGENT_DESKTOP,
                args=["--disable-features=Translate,TranslateUI", "--lang=pt-BR"],
            )
            page = context.pages[0] if context.pages else context.new_page()

            try:
                for i, ativo in enumerate(ativos, start=1):
                    ticker = ativo["ticker"]
                    if callback_progresso:
                        callback_progresso(i, total, ticker)
                    try:
                        resultados[ticker] = _processar_proventos_pagina(
                            page, ticker, ativo["classe_nome"], max_linhas=max_linhas
                        )
                    except Exception as e:
                        resultados[ticker] = {"erro": str(e)}
            finally:
                context.close()
    finally:
        shutil.rmtree(perfil_dir, ignore_errors=True)

    return resultados


# ---------- Busca pública: Fundamentus primeiro, Status Invest só como reserva ----------

def buscar_proventos_todos(ativos: list[dict], headless: bool = True,
                            max_linhas: int = MAX_LINHAS_PADRAO, callback_progresso=None,
                            usar_statusinvest: bool = True) -> dict:
    """
    Distribuições recentes de VÁRIOS ativos -- ativos: [{"ticker", "classe_nome"}].
    Cada ativo é lido da Fundamentus (página leve, sem navegador); os que ela não cobre
    (ex: ETFs, BDRs) são tentados no Status Invest. Retorna {ticker: LISTA} ou
    {ticker: {"erro": str}}, como antes.
    """
    import fundamentus
    resultados, faltando = {}, []
    total = len(ativos)
    for i, ativo in enumerate(ativos, start=1):
        ticker = ativo["ticker"]
        if callback_progresso:
            callback_progresso(i, total, ticker)
        try:
            resultados[ticker] = fundamentus.buscar_proventos(
                ticker, eh_fii=ativo.get("classe_nome") == "FII", max_linhas=max_linhas)
        except Exception:
            faltando.append(ativo)
        fundamentus.pausa()

    if faltando and not usar_statusinvest:
        for ativo in faltando:
            resultados[ativo["ticker"]] = {"erro": "não encontrado na Fundamentus"}
    elif faltando:
        try:
            resultados.update(_buscar_proventos_todos_statusinvest(faltando, headless=headless, max_linhas=max_linhas))
        except Exception as e:
            for ativo in faltando:
                resultados[ativo["ticker"]] = {"erro": str(e)}
    return resultados

