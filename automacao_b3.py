import json
import os
import re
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
            "ativo_base": op.get("ativo_base"),
            "tipo_opcao": op.get("tipo_opcao"),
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


MAX_POR_BLOCO = 20  # o simulador não aceita mais que 20 produtos em carteira
ROTULO_SALDO = "Saldo (Déficit / Superávit)"
ROTULO_GARANTIAS = "Valor das Garantias Depositadas"


class _Sessao:
    """Navegador (Playwright) aberto no simulador, reaproveitado entre vários cálculos."""

    def __init__(self, headless: bool = True):
        self.headless = headless

    def __enter__(self):
        from playwright.sync_api import sync_playwright  # carregado só quando usado
        self._perfil = _criar_perfil_sem_traducao()
        self._pw = sync_playwright().start()
        self._ctx = self._pw.chromium.launch_persistent_context(
            self._perfil, headless=self.headless, locale="pt-BR",
            args=["--disable-features=Translate,TranslateUI", "--lang=pt-BR"])
        self.page = self._ctx.pages[0] if self._ctx.pages else self._ctx.new_page()
        self.page.goto(URL_SIMULADOR)
        return self

    def __exit__(self, *exc):
        try:
            self._ctx.close()
            self._pw.stop()
        finally:
            shutil.rmtree(self._perfil, ignore_errors=True)

    def limpar(self):
        botao = self.page.locator("#bt_clean")
        if botao.is_enabled():
            botao.click()
            # o simulador pede confirmação: "Tem certeza que deseja limpar a carteira?" -> SIM
            sim = self.page.locator("modal-container button.btn-primary")
            sim.wait_for(state="visible", timeout=5000)
            sim.click()
            self.page.locator("modal-container").wait_for(state="detached", timeout=5000)
            self.page.wait_for_timeout(ESPERA_PADRAO_MS * 3)

    def calcular(self) -> dict:
        _clicar_calcular(self.page)
        self.page.wait_for_selector("#tableResult", timeout=15000)
        self.page.wait_for_timeout(ESPERA_APOS_CALCULAR_MS)
        return _extrair_resultado(self.page)


def _base(o: dict) -> str:
    return o.get("ativo_base") or o["ticker"][:4]


def _em_pedacos(lista: list[dict], limite: int) -> list[list[dict]]:
    return [lista[i:i + limite] for i in range(0, len(lista), limite)]


def _blocos_por_ativo(opcoes: list[dict], limite: int = MAX_POR_BLOCO) -> list[list[dict]]:
    """
    Calls nunca junto com puts. Dentro de cada tipo:
      1. cabe no limite do simulador (20)  -> todas juntas num bloco só;
      2. não cabe -> opções BOVA num bloco e as demais juntas em outro (se couberem);
      3. as demais ainda não cabem -> um bloco por ativo-objeto.
    Qualquer grupo maior que o limite é dividido em pedaços de `limite`.
    """
    por_tipo = {}
    for o in opcoes:
        por_tipo.setdefault(o.get("tipo_opcao") or "?", []).append(o)
    blocos = []
    for tipo in sorted(por_tipo):
        lista = sorted(por_tipo[tipo], key=lambda o: (_base(o), o["ticker"]))
        if len(lista) <= limite:
            blocos.append(lista)
            continue
        bova = [o for o in lista if _base(o).upper().startswith("BOVA")]
        demais = [o for o in lista if not _base(o).upper().startswith("BOVA")]
        blocos += _em_pedacos(bova, limite)
        if len(demais) <= limite:
            if demais:
                blocos.append(demais)
            continue
        por_ativo = {}
        for o in demais:
            por_ativo.setdefault(_base(o), []).append(o)
        for ativo in sorted(por_ativo):
            blocos += _em_pedacos(por_ativo[ativo], limite)
    return blocos


def _nome_bloco(bloco: list[dict]) -> str:
    ativos = sorted({_base(o) for o in bloco})
    return ativos[0] if len(ativos) == 1 else ", ".join(ativos)


def consultar_margem_b3(opcoes: list[dict], headless: bool = True, informar=None) -> dict:
    """
    opcoes: [{"ticker", "quantidade_compra", "quantidade_venda", "ativo_base"?, "tipo_opcao"?}]
        (use montar_opcoes_para_b3() para converter a partir de listar_opcoes(origem='simulada'))

    Calcula cada bloco (calls e puts sempre separados, ver _blocos_por_ativo) na mesma janela.
    As margens de calls e de puts são contabilizadas de forma diferente, então NÃO são somadas:
    Retorna {"por_tipo": {"CALL": {"saldo", "detalhes"}, "PUT": {...}},
             "blocos": [{"ativo", "tipo", "opcoes", "saldo", "detalhes"}]}.
    """
    if not opcoes:
        return {"erro": "Nenhuma opção informada para consulta."}
    blocos = _blocos_por_ativo(opcoes)
    por_tipo, resumo = {}, []
    with _Sessao(headless) as s:
        _selecionar_opcao_sobre_acao(s.page)
        for n, bloco in enumerate(blocos, 1):
            ativo = _nome_bloco(bloco)
            tipo = bloco[0].get("tipo_opcao") or "?"
            if informar:
                informar(f"Simulador B3: {ativo} {'compra' if tipo == 'CALL' else 'venda'} "
                         f"(bloco {n} de {len(blocos)}, {len(bloco)} opções)...")
            if n > 1:
                s.limpar()
                s.page.locator("#defaultRadio3").check()
                s.page.wait_for_timeout(ESPERA_PADRAO_MS)
            for opcao in bloco:
                _adicionar_opcao(s.page, opcao["ticker"], opcao.get("quantidade_compra", 0), opcao.get("quantidade_venda", 0))
            antes = _inicio_calculo(s.page)
            _clicar_calcular(s.page)
            s.page.wait_for_selector("#tableResult", timeout=15000)
            for _ in range(30):  # espera o resultado NOVO, não o do bloco anterior
                if _inicio_calculo(s.page) not in (None, antes):
                    break
                s.page.wait_for_timeout(500)
            s.page.wait_for_timeout(ESPERA_APOS_CALCULAR_MS)
            r = _extrair_resultado(s.page)
            total = por_tipo.setdefault(tipo, {"saldo": 0.0, "detalhes": {}})
            for k, v in r.items():
                if v is not None:
                    total["detalhes"][k] = round(total["detalhes"].get(k, 0.0) + v, 2)
                else:
                    total["detalhes"].setdefault(k, None)
            total["saldo"] = total["detalhes"].get(ROTULO_SALDO)
            resumo.append({"ativo": ativo, "tipo": tipo, "opcoes": len(bloco), "saldo": r.get(ROTULO_SALDO), "detalhes": r})
    return {"por_tipo": por_tipo, "blocos": resumo}


def _inicio_calculo(page) -> str | None:
    """Carimbo "Início Cálculo" do último resultado (muda a cada cálculo novo)."""
    m = re.search(r"Início Cálculo:\s*([\d/: ]+)", page.inner_text("body"))
    return m.group(1).strip() if m else None


def codigos_no_simulador(ticker: str) -> list[str]:
    """
    Códigos a tentar no simulador. ETFs de renda fixa aparecem com "ETF" no meio
    (LFTS11 -> LFTSETF11, AUPO11 -> AUPOETF11); os de ações/exterior/cripto, com o código normal
    (BOVA11, IVVB11, BITH11). Tenta o normal e, se não houver, a forma com ETF.
    """
    t = ticker.upper()
    m = re.fullmatch(r"([A-Z0-9]{4})(\d{2})", t)
    return [t, f"{m.group(1)}ETF{m.group(2)}"] if m and m.group(2) == "11" else [t]


def _adicionar_garantia(page, ticker: str, quantidade: int) -> str | None:
    """Garantia (aba 'Garantias'). Retorna o código usado no simulador, ou None se o ativo não é aceito."""
    campo = page.locator("#symbolSelect input[role='combobox']")
    for codigo in codigos_no_simulador(ticker):
        campo.click()
        page.wait_for_timeout(ESPERA_PADRAO_MS)
        campo.fill(codigo)
        item = page.get_by_role("option", name=codigo, exact=True)
        try:
            item.wait_for(state="visible", timeout=4000)
        except Exception:
            campo.fill("")
            page.keyboard.press("Escape")
            page.wait_for_timeout(ESPERA_PADRAO_MS)
            continue
        item.click()
        page.wait_for_timeout(ESPERA_PADRAO_MS)
        page.locator("#qtd1").fill(str(int(quantidade)))
        page.wait_for_timeout(ESPERA_PADRAO_MS)
        page.locator("#bt_add").click()
        page.wait_for_timeout(ESPERA_PADRAO_MS * 2)
        return codigo
    return None


def consultar_garantias_b3(itens: list[dict], headless: bool = True, informar=None) -> dict:
    """
    Quanto cada ativo vale como garantia (margem) no simulador, aba "Garantias".
    Cada ativo é calculado SOZINHO (a carteira do simulador é limpa antes de cada um), com a
    quantidade informada (padrão 1): o "Valor das Garantias Depositadas" é a margem dessa quantidade.
    itens: [{"ticker", "quantidade"?}].
    Retorna {ticker: {"aceito": bool, "garantia": float|None, "quantidade": n, "codigo": código usado}}.
    """
    res = {}
    with _Sessao(headless) as s:
        s.page.wait_for_timeout(2500)
        radio = s.page.locator("#defaultRadio4")
        radio.wait_for(state="visible", timeout=20000)
        radio.check()
        s.page.wait_for_timeout(ESPERA_PADRAO_MS)
        for n, it in enumerate(itens, 1):
            t = it["ticker"].upper()
            q = int(it.get("quantidade") or 1)
            if informar:
                informar(f"Simulador B3 (Garantias): {t} ({n} de {len(itens)})...")
            s.limpar()
            radio.check()
            s.page.wait_for_timeout(ESPERA_PADRAO_MS)
            codigo = _adicionar_garantia(s.page, t, q)
            if not codigo:
                res[t] = {"aceito": False, "garantia": None, "quantidade": q, "codigo": None}
                continue
            antes = _inicio_calculo(s.page)
            _clicar_calcular(s.page)
            for _ in range(30):  # espera o resultado NOVO (não o do ativo anterior)
                if _inicio_calculo(s.page) not in (None, antes):
                    break
                s.page.wait_for_timeout(500)
            s.page.wait_for_timeout(ESPERA_APOS_CALCULAR_MS)
            valor = _extrair_resultado(s.page).get(ROTULO_GARANTIAS)
            res[t] = {"aceito": True, "garantia": valor, "quantidade": q, "codigo": codigo}
    return res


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