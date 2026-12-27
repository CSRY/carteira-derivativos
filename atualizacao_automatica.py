"""
Atualizações em segundo plano ao abrir o app (só Fundamentus, sem abrir navegador):
  - indicadores de Ações e FIIs cadastrados: uma vez por dia;
  - proventos dos ativos em carteira (Ações e FIIs com quantidade > 0): uma vez por semana;
  - catálogo da aba Explorar Ativos (todas as ações e FIIs da Fundamentus): uma vez por mês.
O que não for encontrado mantém os valores anteriores.
"""

from datetime import date, timedelta

from database import (
    listar_ativos_cadastrados, calcular_posicao_ativo, salvar_provento,
    obter_configuracao, salvar_configuracao,
)
from registro import log

CHAVE_INDICADORES = "auto_indicadores_ultimo_dia"
CHAVE_PROVENTOS = "auto_proventos_ultimo_dia"
DIAS_ENTRE_PROVENTOS = 7
CHAVE_CATALOGO = "auto_catalogo_ultimo_dia"
DIAS_ENTRE_CATALOGO = 30
CLASSES = ("Ação", "FII")


def _vencida(chave: str, dias: int) -> bool:
    ultimo = obter_configuracao(chave)
    try:
        return date.fromisoformat(ultimo) + timedelta(days=dias) <= date.today()
    except (TypeError, ValueError):
        return True


def tarefas_pendentes() -> list[str]:
    pendentes = []
    if _vencida(CHAVE_INDICADORES, 1):
        pendentes.append("indicadores")
    if _vencida(CHAVE_PROVENTOS, DIAS_ENTRE_PROVENTOS):
        pendentes.append("proventos")
    if _vencida(CHAVE_CATALOGO, DIAS_ENTRE_CATALOGO):
        pendentes.append("catálogo")  # por último: leva ~3 min (o site pede pausa entre páginas)
    return pendentes


def atualizar_indicadores() -> str:
    from indicadores_acao import buscar_e_salvar_indicadores
    ativos = [{"ticker": a["ticker"], "tipo": "FII" if a["classe_nome"] == "FII" else "Ação BR"}
              for a in listar_ativos_cadastrados() if a["classe_nome"] in CLASSES]
    if not ativos:
        return "indicadores: nenhum ativo"
    r = buscar_e_salvar_indicadores(ativos, usar_statusinvest=False)
    if r["erro"]:
        raise RuntimeError(r["erro"])
    salvar_configuracao(CHAVE_INDICADORES, date.today().isoformat())
    return f"indicadores {len(r['sucesso'])}/{len(ativos)}"


def atualizar_proventos() -> str:
    from proventos import buscar_proventos_todos
    ativos = [{"ticker": a["ticker"], "classe_nome": a["classe_nome"]}
              for a in listar_ativos_cadastrados()
              if a["classe_nome"] in CLASSES and calcular_posicao_ativo(a["ticker"])["quantidade_total"] > 0]
    if not ativos:
        return "proventos: nenhum ativo"
    resultados = buscar_proventos_todos(ativos, usar_statusinvest=False)
    ok = 0
    for ticker, lista in resultados.items():
        if not isinstance(lista, list):
            continue
        ok += 1
        for item in lista:
            if isinstance(item, dict):
                salvar_provento(ticker, item.get("tipo"), item.get("data_com"), item.get("pagamento"), item.get("valor"))
    if ok == 0:
        raise RuntimeError("nenhum ativo encontrado (sem internet?)")
    salvar_configuracao(CHAVE_PROVENTOS, date.today().isoformat())
    return f"proventos {ok}/{len(ativos)}"


def atualizar_catalogo(callback=None) -> str:
    from fundamentus import buscar_catalogo
    from database import importar_catalogo_ativos
    itens = buscar_catalogo(callback)
    novos = importar_catalogo_ativos(itens)
    salvar_configuracao(CHAVE_CATALOGO, date.today().isoformat())
    return f"catálogo {len(itens)} ativos ({novos} novos)"


def executar(tarefas: list[str]) -> tuple[list[str], list[str]]:
    """Roda as tarefas (chamar numa thread). Retorna (resumos, erros) -- nunca lança exceção."""
    funcoes = {"indicadores": atualizar_indicadores, "proventos": atualizar_proventos,
               "catálogo": atualizar_catalogo}
    resumos, erros = [], []
    for t in tarefas:
        try:
            resumo = funcoes[t]()
            resumos.append(resumo)
            log.info(f"Atualização automática: {resumo}")
        except Exception as e:
            erros.append(f"{t}: {e}")
            log.exception(f"Atualização automática de {t} falhou")
    return resumos, erros
