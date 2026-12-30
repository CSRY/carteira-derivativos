"""Strike real das opções, buscado no Opções.net por ticker.

O número no ticker (ex: BBASA520) não é o strike: ele muda com proventos.
Uma consulta por ativo-base traz todas as séries em aberto com o strike atual;
tickers que não aparecem (série vencida/rara) são buscados na página da opção.
Resultado guardado em memória por algumas horas.
"""

import re
import threading
import time
from datetime import datetime

import requests

URL_LISTA = "https://opcoes.net.br/listaopcoes/completa"
URL_OPCAO = "https://opcoes.net.br/{}"
CABECALHOS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
VALIDADE_S = 6 * 3600
MAX_PAGINAS = 15  # consultas avulsas por vez (tickers fora da lista do ativo)

_cache_ativo: dict[str, tuple[float, dict]] = {}   # ativo -> (quando, {ticker: strike})
_cache_opcao: dict[str, tuple[float, dict | None]] = {}
_trava = threading.Lock()
_fila_rede = threading.Lock()   # uma requisição por vez, com intervalo, para não sobrecarregar o site
_ultima = [0.0]
INTERVALO_S = 0.6


def _get(url, **kw):
    """GET educado: em fila, com intervalo; em 429 espera o que o site pedir (até 30 s) e tenta uma vez mais."""
    for tentativa in range(2):
        with _fila_rede:
            espera = _ultima[0] + INTERVALO_S - time.time()
            if espera > 0:
                time.sleep(espera)
            r = requests.get(url, headers=CABECALHOS, timeout=25, **kw)
            _ultima[0] = time.time()
            if r.status_code == 429 and tentativa == 0:
                try:
                    pausa = min(30.0, float(r.headers.get("Retry-After", 10)))
                except ValueError:
                    pausa = 10.0
                time.sleep(pausa)
                continue
        r.raise_for_status()
        return r


def _strikes_do_ativo(ativo: str) -> dict:
    """{ticker: {ano_vencimento: strike}} de todas as séries em aberto do ativo (ano 0 = sem sufixo)."""
    with _trava:
        c = _cache_ativo.get(ativo)
    if c and time.time() - c[0] < VALIDADE_S:
        return c[1]
    base = {"idAcao": ativo, "cotacoes": "false"}
    d = _get(URL_LISTA, params={**base, "listarVencimentos": "true"}).json().get("data") or {}
    vencs = [v["value"] for v in d.get("vencimentos") or []]
    linhas = []
    if vencs:
        d = _get(URL_LISTA, params={**base, "listarVencimentos": "false", "vencimentos": ",".join(vencs)}).json().get("data") or {}
        linhas = d.get("cotacoesOpcoes") or []
    res: dict = {}
    for l in linhas:
        if not l or not isinstance(l[5], (int, float)):
            continue
        tk, _, ano = str(l[0]).partition("_")
        res.setdefault(tk, {})[int(ano) if ano.isdigit() else 0] = float(l[5])
    with _trava:
        _cache_ativo[ativo] = (time.time(), res)
    return res


def _strike_pela_pagina(ticker: str) -> dict | None:
    with _trava:
        c = _cache_opcao.get(ticker)
    if c and time.time() - c[0] < VALIDADE_S:
        return c[1]
    res = None
    try:
        texto = _get(URL_OPCAO.format(ticker)).text
    except requests.HTTPError as e:
        if e.response is None or e.response.status_code != 404:
            return None  # falha passageira: não guarda, tenta de novo na próxima
        texto = ""
    except requests.RequestException:
        return None
    m = re.search(r"Strike R\$\s*([\d.]+,\d+).*?Vencimento\s*(\d{2}/\d{2}/\d{4})", texto)
    if m:
        res = {"strike": float(m.group(1).replace(".", "").replace(",", ".")),
               "vencimento": datetime.strptime(m.group(2), "%d/%m/%Y").date().isoformat()}
    with _trava:
        _cache_opcao[ticker] = (time.time(), res)
    return res


def strike_exato(ticker: str, ativo: str, ano: int, mes: int) -> float | None:
    """
    Strike da opção que vence em mes/ano (o ticker é reaproveitado entre anos, então o
    vencimento precisa bater). None se não der para confirmar -- aí o usuário informa.
    """
    try:
        anos = _strikes_do_ativo(ativo).get(ticker) or {}
    except (requests.RequestException, ValueError, KeyError, TypeError, IndexError):
        anos = {}
    if ano in anos:
        return anos[ano]
    info = _strike_pela_pagina(ticker)
    if info and info.get("vencimento"):
        v = datetime.fromisoformat(info["vencimento"])
        if (v.year, v.month) == (ano, mes):
            return info["strike"]
    return None


def buscar_strikes(opcoes: list[dict]) -> dict:
    """opcoes: [{'ticker', 'ativo_base'}] -> {ticker: {'strike', 'vencimento'?}} (só os encontrados)."""
    por_ativo: dict[str, list[str]] = {}
    for o in opcoes:
        por_ativo.setdefault(o["ativo_base"], []).append(o["ticker"])

    res, faltando = {}, []
    for ativo, tickers in por_ativo.items():
        try:
            lista = _strikes_do_ativo(ativo)
        except (requests.RequestException, ValueError, KeyError, TypeError, IndexError):
            lista = {}
        for t in tickers:
            if t in lista:
                res[t] = {"strike": lista[t][min(lista[t])]}  # mesmo ticker em anos diferentes: a série mais próxima
            else:
                faltando.append(t)
    for t in faltando[:MAX_PAGINAS]:
        info = _strike_pela_pagina(t)
        if info:
            res[t] = info
    return res
