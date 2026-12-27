import re
import json
import os
import shutil
import tempfile

STATUSINVEST_URL = "https://statusinvest.com.br/fundos-imobiliarios/{ticker}"

USER_AGENT_DESKTOP = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def _criar_perfil_temporario() -> str:
    perfil_dir = tempfile.mkdtemp(prefix="datas_fii_playwright_")
    pasta_default = os.path.join(perfil_dir, "Default")
    os.makedirs(pasta_default, exist_ok=True)
    with open(os.path.join(pasta_default, "Preferences"), "w", encoding="utf-8") as f:
        json.dump({"translate": {"enabled": False}}, f)
    return perfil_dir


def _extrair_dia(data_str: str) -> int | None:
    if not data_str:
        return None
    match = re.match(r"(\d{1,2})/\d{1,2}/\d{4}", data_str.strip())
    if not match:
        return None
    return int(match.group(1))


def _rolar_pagina(page):
    """Rolagem mais rápida: passos maiores, menos pausas."""
    altura_total = page.evaluate("document.body.scrollHeight")
    posicao = 0
    passo = 1400
    while posicao < altura_total:
        page.evaluate(f"window.scrollTo(0, {posicao})")
        page.wait_for_timeout(150)
        posicao += passo
        altura_total = page.evaluate("document.body.scrollHeight")
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(300)


def _processar_datas_pagina(page, ticker: str, debug: bool = False) -> dict:
    """
    Navega até a página do FII (reaproveitando a 'page' já aberta) e extrai
    a Data Com / Pagamento mais recentes. Não abre nem fecha navegador --
    isso é responsabilidade de quem chama.
    """
    data_com_texto = None
    pagamento_texto = None

    page.goto(STATUSINVEST_URL.format(ticker=ticker.strip().lower()), timeout=30000)
    page.wait_for_timeout(2000)
    _rolar_pagina(page)

    tabelas = page.locator("table")
    total_tabelas = tabelas.count()

    if debug:
        print(f"[debug] {total_tabelas} tabela(s) encontrada(s) na página")

    for i in range(total_tabelas):
        tabela = tabelas.nth(i)
        try:
            texto_cabecalho = tabela.locator("thead").inner_text(timeout=2000).upper()
        except Exception:
            texto_cabecalho = "(sem thead)"

        if debug:
            print(f"[debug] tabela {i}: {texto_cabecalho[:120]!r}")

        if "DATA COM" in texto_cabecalho and "PAGAMENTO" in texto_cabecalho:
            primeira_linha = tabela.locator("tbody tr").first
            celulas = primeira_linha.locator("td")

            if celulas.count() >= 3:
                data_com_texto = celulas.nth(1).inner_text().strip()
                pagamento_texto = celulas.nth(2).inner_text().strip()
            break

    return {
        "data_com_completa": data_com_texto,
        "pagamento_completa": pagamento_texto,
        "data_com_dia": _extrair_dia(data_com_texto),
        "pagamento_dia": _extrair_dia(pagamento_texto),
    }


def _buscar_datas_todos_fiis_statusinvest(tickers: list[str], headless: bool = True, callback_progresso=None) -> dict:
    """
    Busca a Data Com/Pagamento de VÁRIOS FIIs reaproveitando o MESMO
    navegador (só troca de página/URL a cada ticker) -- muito mais rápido
    do que abrir um navegador novo para cada um.
    """
    resultados = {}
    total = len(tickers)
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
                for i, ticker in enumerate(tickers, start=1):
                    if callback_progresso:
                        callback_progresso(i, total, ticker)
                    try:
                        resultados[ticker] = _processar_datas_pagina(page, ticker)
                    except Exception as e:
                        resultados[ticker] = {"erro": str(e)}
            finally:
                context.close()
    finally:
        shutil.rmtree(perfil_dir, ignore_errors=True)

    return resultados


def _dia_mais_um(dia: int) -> int:
    novo = dia + 1
    return 1 if novo > 31 else novo


def _dia_menos_um(dia: int) -> int:
    novo = dia - 1
    return 31 if novo < 1 else novo


def calcular_periodos_por_datas(data_com_dia: int, pagamento_dia: int) -> dict:
    """
    - Período de VENDA: do dia da Data Com até o dia do Pagamento (inclusive
      os dois extremos).
    - Período de COMPRA: todo o resto do mês -- do dia seguinte ao Pagamento
      até o dia anterior à Data Com.
    - Melhor dia de compra: 1 dia após o Pagamento.
    """
    melhor_dia_compra = _dia_mais_um(pagamento_dia)

    return {
        "melhor_dia_compra": melhor_dia_compra,
        "periodo_compra_inicio": melhor_dia_compra,
        "periodo_compra_fim": _dia_menos_um(data_com_dia),
        "periodo_venda_inicio": data_com_dia,
        "periodo_venda_fim": pagamento_dia,
    }


# ---------- Busca pública: Fundamentus primeiro, Status Invest só como reserva ----------

def buscar_datas_todos_fiis(tickers: list[str], headless: bool = True, callback_progresso=None) -> dict:
    """Data Com / Pagamento mais recentes de VÁRIOS FIIs (mesmo formato de antes)."""
    import fundamentus
    resultados, faltando = {}, []
    total = len(tickers)
    for i, ticker in enumerate(tickers, start=1):
        if callback_progresso:
            callback_progresso(i, total, ticker)
        try:
            dados = fundamentus.buscar_datas_fii(ticker)
            if dados["data_com_dia"] and dados["pagamento_dia"]:
                resultados[ticker] = dados
            else:
                faltando.append(ticker)
        except Exception:
            faltando.append(ticker)
        fundamentus.pausa()

    if faltando:
        try:
            resultados.update(_buscar_datas_todos_fiis_statusinvest(faltando, headless=headless))
        except Exception as e:
            for ticker in faltando:
                resultados[ticker] = {"erro": str(e)}
    return resultados


def buscar_datas_fii(ticker: str, headless: bool = True, debug: bool = False) -> dict:
    resultado = buscar_datas_todos_fiis([ticker], headless=headless)[ticker]
    if "erro" in resultado:
        raise RuntimeError(resultado["erro"])
    return resultado
