"""
NAV oficial (cota patrimonial) dos ETFs direto das gestoras.

Só usa os mesmos arquivos/APIs públicos que as páginas dos ETFs carregam no navegador,
com requisições simples e uma de cada vez. Sites que bloqueiam acesso automatizado
(403 / proteção anti-robô) ficam de fora -- para esses o NAV é digitado.

A B3 não entra aqui: a página de preço teórico da cota proíbe coleta automatizada.

buscar_navs(tickers) -> ({ticker: (nav, data_iso, fonte)}, [(ticker, erro)])
"""

import json
import time
from datetime import date, datetime, timedelta

import requests

from database import obter_configuracao, salvar_configuracao

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
TIMEOUT = 20
PAUSA_S = 0.4
CHAVE_CACHE = "nav_gestora_por_etf"   # {ticker: {"g": gestora|"", "em": iso}}
REVER_AUSENTE_DIAS = 30               # ETF sem gestora conhecida: tenta de novo depois disso


class NaoEDestaGestora(Exception):
    pass


def _get(url):
    r = requests.get(url, headers=UA, timeout=TIMEOUT)
    if r.status_code in (403, 404):
        raise NaoEDestaGestora(r.status_code)
    r.raise_for_status()
    return r.json()


def _num_br(txt) -> float:
    return float(str(txt).replace("R$", "").strip().replace(".", "").replace(",", "."))


def _investo(t):
    linhas = _get(f"https://api.investoetf.com.br/api/produtos/historico/{t}")
    if not isinstance(linhas, list) or not linhas:
        raise NaoEDestaGestora("vazio")
    x = max(linhas, key=lambda l: l.get("Data") or "")
    cota = next(v for k, v in x.items() if k.lower().startswith("cota patrimonial"))
    return _num_br(cota), date.fromisoformat(x["Data"][:10]).isoformat(), \
        f"Investo (cota patrimonial) - investoetf.com/etf/{t.lower()}/"


def _nu_asset(t):
    d = _get(f"https://nuasset-files.mziq.com/fundos/json/{t.lower()}/tabela_historico_de_cotas.json")
    datas, cotas = d.get("data") or [], d.get("cota_patrimonial") or []
    pares = [(dt, c) for dt, c in zip(datas, cotas) if dt and c]
    if not pares:
        raise NaoEDestaGestora("vazio")
    dt, c = max(pares)
    return float(c), date.fromisoformat(dt[:10]).isoformat(), \
        f"Nu Asset (cota patrimonial) - nuasset.nu/etfs/{t.lower()}/"


def _hashdex(t):
    info = (_get(f"https://api2.hashdex.io/marketdata/v2/inav/{t}") or {}).get("info") or {}
    nav, dt = info.get("netAssetValuePerShare"), info.get("closingNAVDate")
    if not nav or not dt:
        raise NaoEDestaGestora("sem NAV")
    return float(nav), date.fromisoformat(dt[:10]).isoformat(), \
        f"Hashdex (NAV oficial do fechamento) - hashdex.com/pt-BR/products/{t.lower()}"


GESTORAS = {"investo": _investo, "nu": _nu_asset, "hashdex": _hashdex}


def _cache() -> dict:
    try:
        return json.loads(obter_configuracao(CHAVE_CACHE) or "{}")
    except ValueError:
        return {}


def buscar_navs(tickers, callback=None) -> tuple[dict, list]:
    cache = _cache()
    hoje = date.today()
    navs, falhas = {}, []
    for t in sorted({x.upper() for x in tickers}):
        c = cache.get(t) or {}
        if c.get("g") == "" and c.get("em") and \
                hoje - date.fromisoformat(c["em"]) < timedelta(days=REVER_AUSENTE_DIAS):
            continue  # já vimos que nenhuma gestora suportada publica esse ETF
        ordem = sorted(GESTORAS, key=lambda g: g != c.get("g"))  # a já conhecida primeiro
        achou = ""
        for g in ordem:
            try:
                nav, dt, fonte = GESTORAS[g](t)
                if nav > 0 and date.fromisoformat(dt) <= hoje:
                    navs[t] = (nav, dt, fonte)
                    achou = g
                    break
            except NaoEDestaGestora:
                pass
            except Exception as e:
                falhas.append((t, f"{g}: {e}"))
                achou = None  # erro de rede: não marca como ausente
            finally:
                time.sleep(PAUSA_S)
        if achou is not None:
            cache[t] = {"g": achou, "em": hoje.isoformat()}
        if callback and t in navs:
            callback(f"NAV de {t}: {navs[t][0]:.2f} ({datetime.fromisoformat(navs[t][1]):%d/%m/%Y})")
    salvar_configuracao(CHAVE_CACHE, json.dumps(cache))
    return navs, falhas
