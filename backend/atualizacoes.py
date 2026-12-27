"""Atualizações automáticas ao abrir (indicadores 1x/dia, proventos 1x/semana, catálogo 1x/mês)."""

import threading

import atualizacao_automatica
from backend import tarefas

NOME_TAREFA = "atualizacao_automatica"


def agendar_inicio():
    def depois():
        try:
            pendentes = atualizacao_automatica.tarefas_pendentes()
        except Exception:
            return
        if not pendentes:
            return

        def trabalho(tarefa):
            tarefa.informar(f"Atualizando {' e '.join(pendentes)} em segundo plano...")
            resumos, erros = atualizacao_automatica.executar(pendentes)
            if erros:
                raise RuntimeError("; ".join(erros))
            return {"resumos": resumos}

        tarefas.iniciar(NOME_TAREFA, trabalho)

    threading.Timer(5, depois).start()


def status() -> dict | None:
    t = tarefas.ultima(NOME_TAREFA)
    return t.json() if t else None
