"""
Utilidades de opções usadas pelo Controle Wheel e pela importação de notas:
  - sexta_feira_da_semana: data estimada do vencimento W1..W5 de um mês;
  - ajustar_ativo_base: agrupa as opções no ativo real (BBASW165 -> BBAS3).

(A antiga classificação automática das opções da nota para o Wheel foi removida:
a importação de notas não alimenta mais o Controle Wheel.)
"""

import calendar
from datetime import date

RAIZES_EXCLUIDAS = {"BOVA"}


# ---------- Datas de vencimento ----------

def sexta_feira_da_semana(ano: int, mes: int, semana: str) -> date | None:
    """W1 = 1ª sexta-feira do mês, W2 = 2ª, ... (estimativa; feriados podem antecipar)."""
    n = int(semana.replace("W", ""))
    sextas = [
        date(ano, mes, d) for d in range(1, calendar.monthrange(ano, mes)[1] + 1)
        if date(ano, mes, d).weekday() == 4
    ]
    return sextas[n - 1] if n <= len(sextas) else None


def _mapear_raiz_para_ativo(ativos_wheel: list[str]) -> dict:
    """{'BBAS': 'BBAS3', 'TAEE': 'TAEE11', ...} -- se houver dois ativos com a mesma raiz, fica o primeiro."""
    mapa = {}
    for ativo in ativos_wheel:
        mapa.setdefault(ativo[:4].upper(), ativo.upper())
    return mapa


def ajustar_ativo_base(negocios: list[dict], ativos_wheel: list[str], ativos_cadastrados: list[str]) -> None:
    """
    O parser antigo assume ativo-base = raiz + '11' (padrão do BOVA11). Para que em Derivativos
    as opções de BBAS apareçam agrupadas em BBAS3 (e não 'BBAS11'), troca pelo ativo real quando
    ele estiver no Wheel ou cadastrado com essa raiz (sem ambiguidade). BOVA não é alterado.
    """
    mapa = _mapear_raiz_para_ativo(ativos_wheel)
    por_raiz = {}
    for t in ativos_cadastrados:
        por_raiz.setdefault(t[:4].upper(), set()).add(t.upper())
    for n in negocios:
        raiz = n["ticker"][:4].upper()
        if raiz in RAIZES_EXCLUIDAS:
            continue
        if raiz in mapa:
            n["ativo_base"] = mapa[raiz]
        elif len(por_raiz.get(raiz, ())) == 1:
            n["ativo_base"] = next(iter(por_raiz[raiz]))
