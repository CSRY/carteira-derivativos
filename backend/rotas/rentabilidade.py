"""Rentabilidade: evolução do patrimônio e rentabilidade da carteira x CDI, IBOV e IPCA (rentabilidade.py)."""

from datetime import date, timedelta

from fastapi import APIRouter

import rentabilidade as rent
from backend import tarefas

rotas = APIRouter(prefix="/rentabilidade", tags=["rentabilidade"])

PERIODOS = ("Desde o início", "Ano atual", "Últimos 12 meses", "Últimos 6 meses", "Mês atual")
NOME_TAREFA = "rentabilidade_dados"


def _inicio(periodo: str) -> date | None:
    hoje = date.today()
    return {
        "Ano atual": date(hoje.year, 1, 1),
        "Últimos 12 meses": hoje - timedelta(days=365),
        "Últimos 6 meses": hoje - timedelta(days=182),
        "Mês atual": date(hoje.year, hoje.month, 1),
    }.get(periodo)


@rotas.get("")
def calcular(periodo: str = "Ano atual"):
    dados = rent.calcular_rentabilidade(_inicio(periodo))
    t = tarefas.em_andamento(NOME_TAREFA)
    return {**dados, "periodos": PERIODOS, "desatualizado": rent.dados_desatualizados(),
            "baixando": t.json() if t else None}


@rotas.post("/atualizar-dados")
def atualizar_dados():
    def trabalho(t):
        resumo = rent.atualizar_dados_historicos(t.informar)
        return {"resumo": resumo, "mensagem": "Dados de mercado atualizados."}
    return tarefas.iniciar(NOME_TAREFA, trabalho).json()
