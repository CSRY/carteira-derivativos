import json
import os
import shutil
import tempfile
from datetime import datetime, timedelta

OPCOES_NET_URL = "https://opcoes.net.br/opcoes/bovespa/BOVA11"

USER_AGENT_DESKTOP = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def _criar_perfil_temporario() -> str:
    perfil_dir = tempfile.mkdtemp(prefix="opcoesnet_playwright_")
    pasta_default = os.path.join(perfil_dir, "Default")
    os.makedirs(pasta_default, exist_ok=True)
    with open(os.path.join(pasta_default, "Preferences"), "w", encoding="utf-8") as f:
        json.dump({"translate": {"enabled": False}}, f)
    return perfil_dir


def _adicionar_w3_sintetica(resultados: list[dict], debug: bool = False) -> list[dict]:
    """
    O Opções.net rotula a semana do vencimento mensal (a 3ª sexta-feira do
    mês, que cai no mesmo lugar da W3) como 'Vencimento mensal' em vez de
    'W3', então ela é descartada no scraping normal (só pegamos title =
    'Vencimento semanal'). Como toda ação sempre tem uma W3, reconstruímos
    ela aqui como W2 + 7 dias, sempre que W2 existir e W3 não tiver vindo
    da página.
    """
    semanas_existentes = {r["semana"] for r in resultados}

    if "W3" in semanas_existentes:
        return resultados

    w2 = next((r for r in resultados if r["semana"] == "W2"), None)
    if not w2:
        if debug:
            print("[debug] W3 ausente, mas W2 também não foi encontrada -- não é possível sintetizar.")
        return resultados

    data_w2 = datetime.strptime(w2["data_iso"], "%Y-%m-%d")
    data_w3 = data_w2 + timedelta(days=7)

    if debug:
        print(f"[debug] W3 não veio da página -- sintetizando como W2 (+7 dias) = {data_w3.strftime('%Y-%m-%d')}")

    resultados.append({
        "data_iso": data_w3.strftime("%Y-%m-%d"),
        "semana": "W3",
        "dias_uteis": None,
        "sintetica": True,
    })

    return resultados


def buscar_semanas_vencimento(headless: bool = True, debug: bool = False) -> list[dict]:
    """
    Busca a lista de vencimentos semanais de opções no Opções.net (grade de
    BOVA11), lendo os checkboxes de #listavencimentos. Cada item tem:
    'data_iso' (AAAA-MM-DD, vindo do atributo 'value'), 'semana' (W1/W2/W3/
    W4/W5, vindo de 'data-w') e 'dias_uteis' (vindo de 'data-du').

    Retorna só os vencimentos SEMANAIS (ignora o mensal, que no HTML tem
    title="Vencimento mensal" em vez de "Vencimento semanal") -- exceto que
    a W3 é reconstruída sinteticamente (ver _adicionar_w3_sintetica), já
    que ela é justamente o vencimento marcado como "mensal" no site.
    """
    perfil_dir = _criar_perfil_temporario()
    resultados = []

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
                page.goto(OPCOES_NET_URL, timeout=30000)
                page.wait_for_timeout(3000)

                page.wait_for_selector("#listavencimentos", timeout=15000)

                itens = page.locator("#listavencimentos input[type='checkbox']")
                total = itens.count()

                if debug:
                    print(f"[debug] {total} checkbox(es) de vencimento encontrado(s)")

                for i in range(total):
                    item = itens.nth(i)

                    data_iso = item.get_attribute("value")
                    semana = item.get_attribute("data-w")
                    dias_uteis = item.get_attribute("data-du")
                    item_id = item.get_attribute("id")

                    label = page.locator(f"label[for='{item_id}']").first
                    titulo = label.get_attribute("title") if label.count() > 0 else None

                    if debug:
                        print(f"[debug] id={item_id} data={data_iso} semana={semana} "
                              f"dias_uteis={dias_uteis} titulo={titulo!r}")

                    if not data_iso or not semana:
                        continue

                    if titulo and "mensal" in titulo.lower():
                        continue  # esse é o "mensal" que vira W3 sintética depois

                    resultados.append({
                        "data_iso": data_iso,
                        "semana": semana,
                        "dias_uteis": int(dias_uteis) if dias_uteis and dias_uteis.isdigit() else None,
                        "sintetica": False,
                    })

            finally:
                context.close()
    finally:
        shutil.rmtree(perfil_dir, ignore_errors=True)

    resultados = _adicionar_w3_sintetica(resultados, debug=debug)
    resultados.sort(key=lambda r: r["data_iso"])
    return resultados


if __name__ == "__main__":
    resultado = buscar_semanas_vencimento(headless=True, debug=True)
    print(f"\n{len(resultado)} vencimento(s) semanal(is) encontrado(s):")
    for item in resultado:
        print(f"  {item}")