import re
import json
import os
import shutil
import tempfile
import unicodedata

STATUSINVEST_ACAO_URL = "https://statusinvest.com.br/acoes/{ticker}"
STATUSINVEST_FII_URL = "https://statusinvest.com.br/fundos-imobiliarios/{ticker}"

USER_AGENT_DESKTOP = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

CANDIDATOS_ROTULO = {
    "dy": ["d.y", "dividend yield"],
    "p_l": ["p/l"],
    "peg_ratio": ["peg"],
    "p_vp": ["p/vp"],
    "ev_ebitda": ["ev/ebitda", "ev / ebitda"],
    "div_liquida_ebitda": ["div. liquida/ebitda", "div liquida/ebitda", "div. liquida / ebitda"],
    "roic": ["roic"],
    "m_ebitda": ["m. ebitda", "margem ebitda"],
    "roe": ["roe"],
    "m_liquida": ["m. liquida", "margem liquida"],
    "cagr_receitas_5a": ["cagr receitas", "cagr receita"],
    "giro_ativos": ["giro ativos"],
    "cagr_lucros_5a": ["cagr lucros", "cagr lucro"],
}


def _criar_perfil_temporario() -> str:
    perfil_dir = tempfile.mkdtemp(prefix="indic_acao_playwright_")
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


def _normalizar(texto: str) -> str:
    texto = texto.replace("\n", " ")
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    texto = re.sub(r"\s+", " ", texto)
    return texto.lower().strip()


def _url_para(ticker: str, tipo: str) -> str:
    """
    Escolhe a URL do StatusInvest conforme o tipo do ativo.
    'FII' vai para /fundos-imobiliarios/; qualquer outro tipo (Ação BR, BDR,
    ETF, ou o nome antigo 'Ação') vai para /acoes/. ETFs têm uma página com
    estrutura diferente no StatusInvest, então normalmente voltam com a
    maioria dos indicadores ausentes -- não é um erro, é esperado.
    """
    if tipo == "FII":
        return STATUSINVEST_FII_URL.format(ticker=ticker.strip().lower())
    return STATUSINVEST_ACAO_URL.format(ticker=ticker.strip().lower())


def _esperar_indicadores_carregarem(page, debug: bool = False, tentativas: int = 20, intervalo_ms: int = 500):
    """
    Espera os indicadores (rótulos h3.title) aparecerem em QUALQUER lugar da
    página -- tanto Ações quanto FIIs usam esse mesmo padrão de tooltip
    (h3.title + strong.value logo ao lado), seja no resumo do topo (onde
    fica o D.Y. dos FIIs) ou na seção detalhada mais abaixo (onde ficam os
    indicadores das Ações). Não restringimos a um único id de seção, já que
    ele nem sempre existe (principalmente em páginas de FII).
    """
    try:
        page.wait_for_selector("h3.title", timeout=15000)
    except Exception:
        if debug:
            print("[debug] Nenhum 'h3.title' apareceu na página.")
        return False

    ultima_contagem = -1
    for tentativa in range(tentativas):
        page.wait_for_timeout(intervalo_ms)
        contagem_atual = page.locator("h3.title").count()

        if debug:
            print(f"[debug] tentativa {tentativa + 1}: {contagem_atual} indicador(es) na página")

        if contagem_atual > 0 and contagem_atual == ultima_contagem:
            return True

        ultima_contagem = contagem_atual

    return ultima_contagem > 0


def _extrair_indicadores_da_pagina(page, debug: bool = False) -> dict:
    """
    Varre TODA a página em busca de h3.title (rótulo do indicador) + o
    strong.value mais próximo (o valor). Isso cobre tanto o resumo do topo
    (usado pelos FIIs para D.Y., P/VP, etc.) quanto a seção detalhada mais
    abaixo (usada pelas Ações). Rótulos desconhecidos são ignorados
    naturalmente, pois não batem com nenhum candidato em CANDIDATOS_ROTULO.
    """
    brutos = {}
    titulos = page.locator("h3.title")
    total = titulos.count()

    for i in range(total):
        titulo = titulos.nth(i)
        try:
            texto_rotulo = titulo.inner_text().strip()
        except Exception:
            continue

        if not texto_rotulo:
            continue

        container = titulo.locator("xpath=../..")
        strong = container.locator("strong.value").first

        if strong.count() == 0:
            continue

        try:
            texto_valor = strong.inner_text().strip()
        except Exception:
            continue

        valor = _numero_brl(texto_valor)
        chave = _normalizar(texto_rotulo)

        if chave in brutos and brutos[chave] is not None:
            continue

        brutos[chave] = valor

        if debug:
            print(f"[debug] rotulo={texto_rotulo!r} -> chave={chave!r} valor={valor}")

    return brutos


def _extrair_dividendos_12m(page, debug: bool = False) -> float | None:
    """
    Extrai o valor de "Soma total de proventos distribuídos nos últimos
    12 meses" -- estrutura diferente dos demais indicadores (usa
    span.sub-value dentro de um bloco identificado pelo atributo 'title',
    não h3.title + strong.value).
    """
    container = page.locator('div[title*="Soma total de proventos"]').first

    if container.count() == 0:
        if debug:
            print("[debug] Bloco de 'Soma total de proventos' não encontrado.")
        return None

    sub_valor = container.locator("span.sub-value").first

    if sub_valor.count() == 0:
        if debug:
            print("[debug] 'span.sub-value' não encontrado dentro do bloco de proventos.")
        return None

    try:
        texto = sub_valor.inner_text().strip()
    except Exception:
        return None

    valor = _numero_brl(texto)

    if debug:
        print(f"[debug] Dividendos 12 meses -- texto bruto={texto!r} -> valor={valor}")

    return valor


def _mapear_para_modelo(brutos: dict) -> dict:
    resultado = {}
    for campo, candidatos in CANDIDATOS_ROTULO.items():
        valor_encontrado = None
        for candidato in candidatos:
            for rotulo, valor in brutos.items():
                if candidato in rotulo:
                    valor_encontrado = valor
                    break
            if valor_encontrado is not None:
                break
        resultado[campo] = valor_encontrado
    return resultado


def _processar_indicadores_pagina(page, ticker: str, tipo: str = "Ação BR", debug: bool = False) -> dict:
    page.goto(_url_para(ticker, tipo), timeout=30000)
    page.wait_for_timeout(1500)

    carregou = _esperar_indicadores_carregarem(page, debug=debug)
    if not carregou and debug:
        print("[debug] Aviso: nenhum indicador foi detectado na página.")

    brutos = _extrair_indicadores_da_pagina(page, debug=debug)
    resultado = _mapear_para_modelo(brutos)
    resultado["dividendos_12m"] = _extrair_dividendos_12m(page, debug=debug)

    return resultado


def _buscar_indicadores_statusinvest_todos(ativos: list[dict], headless: bool = True, callback_progresso=None) -> dict:
    """
    Busca indicadores de VÁRIOS ativos reaproveitando o MESMO navegador.
    Cada item de 'ativos' precisa de "ticker"; "tipo" é opcional (default
    "Ação BR", para manter compatibilidade com chamadas antigas que só
    passavam "classe_nome"/"Ação"). Use "FII" para buscar de fundos
    imobiliários (StatusInvest /fundos-imobiliarios/).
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
                    tipo = ativo.get("tipo", "Ação BR")
                    if callback_progresso:
                        callback_progresso(i, total, ticker)
                    try:
                        resultados[ticker] = _processar_indicadores_pagina(page, ticker, tipo)
                    except Exception:
                        resultados[ticker] = {}
            finally:
                context.close()
    finally:
        shutil.rmtree(perfil_dir, ignore_errors=True)

    return resultados




# ---------- Busca pública: Fundamentus primeiro, Status Invest só como reserva ----------

CAMPOS = list(CANDIDATOS_ROTULO.keys()) + ["dividendos_12m"]


def _eh_fii(ativo: dict) -> bool:
    return ativo.get("tipo") == "FII" or ativo.get("classe_nome") == "FII"


def _completar(dados: dict) -> dict:
    """Garante todas as chaves (as ausentes ficam None -- e não apagam nada ao salvar)."""
    return {campo: dados.get(campo) for campo in CAMPOS}


def _tabelas_fundamentus(precisa_acoes: bool, precisa_fiis: bool) -> tuple[dict, dict]:
    import fundamentus
    acoes, fiis = {}, {}
    if precisa_acoes:
        try:
            acoes = fundamentus.buscar_indicadores_acoes()
        except Exception as e:
            print(f"⚠️  Fundamentus (ações) indisponível: {e}")
    if precisa_fiis:
        try:
            fiis = fundamentus.buscar_indicadores_fiis()
        except Exception as e:
            print(f"⚠️  Fundamentus (FIIs) indisponível: {e}")
    return acoes, fiis


def buscar_indicadores_acao_todos(ativos: list[dict], headless: bool = True, callback_progresso=None,
                                  usar_statusinvest: bool = True) -> dict:
    """
    Indicadores de VÁRIOS ativos. Cada item precisa de "ticker" e, para FII, "tipo": "FII"
    (ou "classe_nome": "FII"). Usa as tabelas da Fundamentus (uma requisição para todos);
    só os tickers que não estão lá (ex: ETFs, BDRs) são buscados no Status Invest.
    Retorna {ticker: dados} -- dados vazios/None significam "não encontrado".
    """
    acoes, fiis = _tabelas_fundamentus(any(not _eh_fii(a) for a in ativos), any(_eh_fii(a) for a in ativos))
    resultados, faltando = {}, []
    total = len(ativos)
    for i, ativo in enumerate(ativos, start=1):
        ticker = ativo["ticker"].upper()
        if callback_progresso:
            callback_progresso(i, total, ticker)
        tabela = fiis if _eh_fii(ativo) else acoes
        if ticker in tabela:
            resultados[ativo["ticker"]] = _completar(tabela[ticker])
        else:
            faltando.append(ativo)

    extras = {}
    if faltando and usar_statusinvest:
        try:
            extras = _buscar_indicadores_statusinvest_todos(faltando, headless=headless)
        except Exception as e:
            print(f"⚠️  Status Invest indisponível: {e}")
    for ativo in faltando:
        resultados[ativo["ticker"]] = _completar(extras.get(ativo["ticker"]) or {})
    return resultados


def buscar_indicadores_acao(ticker: str, tipo: str = "Ação BR", headless: bool = True, debug: bool = False) -> dict:
    """Indicadores de UM ativo (mesma estratégia da busca em lote)."""
    return buscar_indicadores_acao_todos([{"ticker": ticker, "tipo": tipo}], headless=headless)[ticker]


def buscar_e_salvar_indicadores(ativos: list[dict], callback_progresso=None, usar_statusinvest: bool = True) -> dict:
    """
    Busca e grava os indicadores, sem nunca lançar exceção (para rodar em thread).
    Retorna {"sucesso": [...], "falhas": [...], "erro": str | None}. Falhas mantêm os valores anteriores.
    """
    from database import salvar_indicadores_acao
    try:
        resultados = buscar_indicadores_acao_todos(ativos, headless=True, callback_progresso=callback_progresso,
                                                   usar_statusinvest=usar_statusinvest)
    except Exception as e:
        return {"sucesso": [], "falhas": [a["ticker"] for a in ativos], "erro": str(e)}
    sucesso, falhas = [], []
    for ticker, dados in resultados.items():
        (sucesso if salvar_indicadores_acao(ticker, dados) else falhas).append(ticker)
    return {"sucesso": sucesso, "falhas": falhas, "erro": None}
