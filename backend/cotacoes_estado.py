"""
Cotações compartilhadas por todas as telas (antes ficavam presas na aba Dashboard do Tk).
Carrega o cache salvo ao abrir, e um ciclo em segundo plano atualiza pelo Yahoo a cada 15 minutos.
"""

import threading
import time
from datetime import datetime

from cotacoes import buscar_cotacoes_yfinance
from database import (
    listar_ativos_cadastrados, obter_todos_exterior, salvar_cotacoes_cache, carregar_cotacoes_cache,
)
from backend import tarefas
from registro import log

INTERVALO_S = 15 * 60
INTERVALO_FALHA_S = 3 * 60  # sem nenhuma cotação (internet/Yahoo): tenta de novo mais cedo
NOME_TAREFA = "cotacoes"

_trava = threading.Lock()
_precos: dict[str, float] = {}
_status = {"texto": "Cotações: usando preço médio (sem consulta ainda)", "quando": None, "origem": None}


def precos() -> dict[str, float]:
    with _trava:
        return dict(_precos)


def status() -> dict:
    t = tarefas.em_andamento(NOME_TAREFA)
    return {**_status, "atualizando": t is not None, "tarefa": t.id if t else None,
            "intervalo_min": INTERVALO_S // 60}


def carregar_salvas():
    try:
        cache = carregar_cotacoes_cache()
    except Exception:
        log.exception("Falha ao ler cotações salvas")
        return
    if cache:
        with _trava:
            _precos.update({t: c["preco"] for t, c in cache.items()})
        quando = datetime.fromisoformat(max(c["data"] for c in cache.values()))
        _status.update(texto=f"Usando cotações salvas de {quando:%d/%m/%Y %H:%M} ({len(cache)} tickers)",
                       quando=quando.isoformat(timespec="seconds"), origem="cache")


def atualizar(origem: str = "manual") -> tarefas.Tarefa | None:
    ativos = [a for a in listar_ativos_cadastrados() if a["classe_nome"] != "Renda Fixa"]
    tickers = [a["ticker"] for a in ativos]
    if not tickers:
        return None
    exterior = obter_todos_exterior()
    tickers_exterior = [t for t in tickers if exterior.get(t)]

    def trabalho(tarefa):
        tarefa.informar(f"Consultando {len(tickers)} tickers no Yahoo Finance...")
        try:
            cotacoes = buscar_cotacoes_yfinance(tickers, tickers_exterior)
        except Exception as e:
            _status["texto"] = f"Última tentativa de atualizar cotações falhou ({e})"
            raise
        if not cotacoes:
            # nenhum ticker respondeu: problema de conexão, não dos ativos -- mantém as cotações salvas
            quando = _status.get("quando")
            desde = f" de {datetime.fromisoformat(quando):%d/%m %H:%M}" if quando else ""
            _status["texto"] = (f"Yahoo Finance não respondeu às {datetime.now():%H:%M} (sem internet ou limite de "
                                f"consultas). Usando as cotações salvas{desde}; nova tentativa em "
                                f"{INTERVALO_FALHA_S // 60} min.")
            _status["falhou"] = True
            return {"atualizadas": 0, "total": len(tickers), "do_cache": [], "sem": [], "falhou": True}
        salvar_cotacoes_cache(cotacoes)
        cache = carregar_cotacoes_cache()
        faltando = [t for t in tickers if t not in cotacoes]
        do_cache = [t for t in faltando if t in cache]
        sem = [t for t in faltando if t not in cache]
        with _trava:
            _precos.update({t: cache[t]["preco"] for t in do_cache})
            _precos.update(cotacoes)
        agora = datetime.now()
        texto = (f"{'Automática' if origem == 'automática' else 'Manual'}: cotações atualizadas em "
                 f"{agora:%d/%m/%Y %H:%M:%S} ({len(cotacoes)} de {len(tickers)} tickers)")
        if do_cache:
            texto += f" · última cotação salva: {', '.join(do_cache)}"
        if sem:
            texto += f" · sem cotação: {', '.join(sem)}"
        _status.update(texto=texto, quando=agora.isoformat(timespec="seconds"), origem=origem, falhou=False)
        return {"atualizadas": len(cotacoes), "total": len(tickers), "do_cache": do_cache, "sem": sem}

    return tarefas.iniciar(NOME_TAREFA, trabalho)


def iniciar_ciclo():
    def ciclo():
        time.sleep(3)
        while True:
            espera = INTERVALO_S
            try:
                tarefa = atualizar("automática")
                while tarefa and tarefa.estado == "rodando":
                    time.sleep(1)
                if tarefa and (tarefa.estado == "erro" or (tarefa.resultado or {}).get("falhou")):
                    espera = INTERVALO_FALHA_S
            except Exception:
                log.exception("Ciclo automático de cotações falhou")
                espera = INTERVALO_FALHA_S
            time.sleep(espera)

    threading.Thread(target=ciclo, daemon=True, name="ciclo_cotacoes").start()
