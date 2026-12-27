import json
import os
import shutil
import tempfile

URL_SIMULADOR = "https://simulador.b3.com.br/"
ESPERA_PADRAO_MS = 130  # tempo entre cada ação de preenchimento
ESPERA_APOS_CALCULAR_MS = 1000  # tempo extra após clicar em "Calcular", para o site processar o resultado


def _texto_para_numero_brl(texto: str) -> float | None:
    """
    Converte um texto no padrão brasileiro para float, tratando os formatos
    que o simulador B3 pode usar como separador de milhar:
    - '-998,51'          -> -998.51
    - 'R$ 1.234,56'       -> 1234.56  (ponto como milhar)
    - '-28 115,78'        -> -28115.78 (espaço comum como milhar)
    - '-28\xa0115,78'     -> -28115.78 (espaço não separável / &nbsp; como milhar)
    """
    if texto is None:
        return None

    texto = texto.strip()
    if not texto or texto == "-":
        return None

    texto = texto.replace("R$", "").strip()

    # Remove qualquer tipo de espaço usado como separador de milhar
    # (espaço comum, non-breaking space \xa0, e variantes de espaço unicode)
    for espaco in ("\xa0", "\u2009", "\u202f", " "):
        texto = texto.replace(espaco, "")

    # Remove ponto de milhar e troca vírgula decimal por ponto decimal
    texto = texto.replace(".", "").replace(",", ".")

    try:
        return float(texto)
    except ValueError:
        return None


def montar_opcoes_para_b3(opcoes_simuladas: list[dict]) -> list[dict]:
    """
    Converte a lista de opções simuladas (como vem de listar_opcoes(origem='simulada'),
    com quantidade ASSINADA: positiva=comprada, negativa=vendida) para o formato que
    a função consultar_margem_b3 espera: {"ticker", "quantidade_compra", "quantidade_venda"}.
    """
    opcoes_b3 = []
    for op in opcoes_simuladas:
        qtd = op["quantidade"]
        if qtd == 0:
            continue
        opcoes_b3.append({
            "ticker": op["ticker"],
            "quantidade_compra": qtd if qtd > 0 else 0,
            "quantidade_venda": abs(qtd) if qtd < 0 else 0,
        })
    return opcoes_b3


def _selecionar_opcao_sobre_acao(page):
    """
    Marca o radio button 'Opção sobre Ação' pelo id estável do formulário.
    Não usamos wait_for_load_state('networkidle') aqui -- esse site tem
    atividade de rede contínua em segundo plano que nunca fica realmente
    'ociosa', então essa espera trava para sempre. Esperamos só o elemento
    específico ficar pronto.
    """
    page.wait_for_timeout(2500)  # tempo extra para o Angular terminar de renderizar

    radio = page.locator("#defaultRadio3")
    radio.wait_for(state="visible", timeout=20000)
    radio.check()
    page.wait_for_timeout(ESPERA_PADRAO_MS)


def _preencher_ticker(page, ticker: str):
    """Clica no campo 'Código de Negociação', digita o ticker e seleciona o item
    correspondente na lista suspensa (role='option', com o texto dentro de um span)."""
    ticker = ticker.upper()

    campo_busca = page.locator("#symbolSelect input[role='combobox']")
    campo_busca.click()
    page.wait_for_timeout(ESPERA_PADRAO_MS)

    campo_busca.fill(ticker)
    page.wait_for_timeout(ESPERA_PADRAO_MS)

    opcao_na_lista = page.get_by_role("option", name=ticker, exact=True)
    opcao_na_lista.wait_for(state="visible", timeout=5000)
    opcao_na_lista.click()
    page.wait_for_timeout(ESPERA_PADRAO_MS)


def _preencher_quantidade_compra(page, quantidade: int):
    page.locator("#qtd_buy").fill(str(quantidade))
    page.wait_for_timeout(ESPERA_PADRAO_MS)


def _preencher_quantidade_venda(page, quantidade: int):
    page.locator("#qtd_sell").fill(str(quantidade))
    page.wait_for_timeout(ESPERA_PADRAO_MS)


def _clicar_adicionar(page):
    page.locator("#bt_add").click()
    page.wait_for_timeout(ESPERA_PADRAO_MS)


def _clicar_calcular(page):
    page.locator("#bt_calc").click()
    page.wait_for_timeout(ESPERA_APOS_CALCULAR_MS)


def _adicionar_opcao(page, ticker: str, quantidade_compra: int, quantidade_venda: int):
    """
    Preenche uma linha completa de opção no simulador. Os dois campos (Quantidade
    Compra e Quantidade Venda) sempre são preenchidos -- o que não se aplica
    recebe 0 (ex: posição só vendida -> Quantidade Compra = 0).
    """
    _preencher_ticker(page, ticker)
    _preencher_quantidade_compra(page, quantidade_compra)
    _preencher_quantidade_venda(page, quantidade_venda)
    _clicar_adicionar(page)


def _extrair_resultado(page) -> dict:
    """
    Lê todas as linhas [rótulo -> valor] da tabela de resultado (id='tableResult').
    Retorna um dicionário com os rótulos como chave (texto exato exibido no site)
    e os valores já convertidos para float (ou None se não for numérico).
    """
    tabela = page.locator("#tableResult")
    linhas = tabela.locator("tr")

    resultado = {}
    total_linhas = linhas.count()

    for i in range(total_linhas):
        linha = linhas.nth(i)
        rotulos = linha.locator("th")
        valores = linha.locator("td")

        if rotulos.count() == 0 or valores.count() == 0:
            continue

        rotulo = rotulos.first.inner_text().strip()
        valor_texto = valores.first.inner_text().strip()

        if rotulo:
            resultado[rotulo] = _texto_para_numero_brl(valor_texto)

    return resultado


def _criar_perfil_sem_traducao() -> str:
    """
    Cria um perfil temporário do Chrome com a tradução automática desativada
    na própria configuração (mais confiável do que só usar flags de linha de
    comando, que o componente de tradução às vezes ignora).
    """
    perfil_dir = tempfile.mkdtemp(prefix="b3_playwright_")
    pasta_default = os.path.join(perfil_dir, "Default")
    os.makedirs(pasta_default, exist_ok=True)

    preferencias = {
        "translate": {"enabled": False},
        "translate_blocked_languages": ["pt", "pt-BR"],
    }

    with open(os.path.join(pasta_default, "Preferences"), "w", encoding="utf-8") as f:
        json.dump(preferencias, f)

    return perfil_dir


def consultar_margem_b3(opcoes: list[dict], headless: bool = True) -> dict:
    """
    opcoes: lista de dicts no formato:
        {"ticker": "BOVAU174W1", "quantidade_compra": 1000, "quantidade_venda": 0}
        (use montar_opcoes_para_b3() para converter a partir de listar_opcoes(origem='simulada'))

    headless=True (padrão): roda em segundo plano, sem abrir janela visível do navegador.

    Retorna um dict com:
        - "saldo_deficit_superavit": valor da linha "Saldo (Déficit / Superávit)"
        - "detalhes": dict completo com todas as linhas [rótulo -> valor] da tabela
    """
    if not opcoes:
        return {"erro": "Nenhuma opção informada para consulta."}

    perfil_dir = _criar_perfil_sem_traducao()

    try:
        from playwright.sync_api import sync_playwright  # carregado só quando usado
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                perfil_dir,
                headless=headless,
                locale="pt-BR",
                args=[
                    "--disable-features=Translate,TranslateUI",
                    "--lang=pt-BR",
                ],
            )

            page = context.pages[0] if context.pages else context.new_page()

            try:
                page.goto(URL_SIMULADOR)
                _selecionar_opcao_sobre_acao(page)

                for opcao in opcoes:
                    _adicionar_opcao(
                        page,
                        opcao["ticker"],
                        opcao.get("quantidade_compra", 0),
                        opcao.get("quantidade_venda", 0),
                    )

                _clicar_calcular(page)

                page.wait_for_selector("#tableResult", timeout=15000)
                page.wait_for_timeout(ESPERA_APOS_CALCULAR_MS)

                detalhes = _extrair_resultado(page)

            finally:
                context.close()

    finally:
        shutil.rmtree(perfil_dir, ignore_errors=True)

    return {
        "saldo_deficit_superavit": detalhes.get("Saldo (Déficit / Superávit)"),
        "detalhes": detalhes,
    }


if __name__ == "__main__":
    # Teste isolado: puxa as opções REAIS da aba Simular (banco de dados),
    # em vez de usar tickers fixos -- o mesmo que o botão do app faz.
    from database import listar_opcoes

    opcoes_simuladas = listar_opcoes(origem="simulada")

    if not opcoes_simuladas:
        print("Não há opções na simulação (tabela 'opcoes', origem='simulada'). "
              "Abra o app, vá na aba Simular e adicione/ajuste alguma posição antes de testar.")
    else:
        opcoes_b3 = montar_opcoes_para_b3(opcoes_simuladas)
        print(f"Consultando margem para {len(opcoes_b3)} opção(ões) da sua simulação atual:")
        for op in opcoes_b3:
            print(f"  {op['ticker']}: compra={op['quantidade_compra']}, venda={op['quantidade_venda']}")

        resultado = consultar_margem_b3(opcoes_b3, headless=False)  # headless=False só para acompanhar visualmente
        print("\nResultado:", resultado)