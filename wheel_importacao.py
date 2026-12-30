"""
Utilidades de opções usadas pelo Controle Wheel e pela importação de notas:
  - sexta_feira_da_semana: data estimada do vencimento W1..W5 de um mês;
  - ajustar_ativo_base: agrupa as opções no ativo real (BBASW165 -> BBAS3);
  - propor_wheel_da_nota: opções da nota (de ativos da Wheel) que entram no Controle Wheel.
"""

import calendar
from datetime import date

from opcoes_utils import interpretar_ticker_opcao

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


# ---------- Nota de corretagem -> Controle Wheel ----------

def _vencimento_da_opcao(ticker: str, data_nota: date) -> tuple[int, int, str]:
    """(ano, mês, semana 'W1'..'W5') da opção: o mês vem da letra do ticker; se já passou no ano da nota, é do ano seguinte."""
    info = interpretar_ticker_opcao(ticker)
    ano = data_nota.year + (1 if info["mes"] < data_nota.month else 0)
    return ano, info["mes"], "W" + info["semana"]


def propor_wheel_da_nota(negocios: list[dict], ativos_wheel: list[str], data_nota: date,
                         pendentes: list[dict] | None = None) -> tuple[list[dict], list[dict], list[str]]:
    """
    Opções vendidas de ativos da Wheel viram operações do Controle Wheel. O agrupamento é por
    ATIVO + TIPO (PUT com PUT, CALL com CALL) -- o strike e o número do ticker não importam:

      - só venda .............. prêmio = valor total da venda;
      - compra + venda (rolagem) prêmio = venda − compra (pode ser negativo: rolar para um strike
        mais caro de recomprar custa dinheiro; para um mais barato, sobra).

    A opção recomprada nunca é alterada: o custo da recompra sai sempre da NOVA venda. Recompra sem
    venda na mesma nota vira "recompra pendente" e é descontada da próxima venda do mesmo ativo/tipo
    ('pendentes': recompras guardadas de notas anteriores).

    Se no mesmo ativo/tipo houver mais de uma opção vendida, o custo da recompra é dividido entre
    elas pela quantidade. 'negocios' são os negócios brutos da nota, com ativo_base já ajustado.
    Retorna (propostas, novas_pendentes, avisos). O strike real é buscado depois.
    """
    pend_por_grupo: dict[tuple, list[dict]] = {}
    for r in pendentes or []:
        pend_por_grupo.setdefault((r["ativo"].upper(), r["tipo_opcao"]), []).append(r)
    na_wheel = {a.upper() for a in ativos_wheel}
    grupos: dict[tuple, dict] = {}
    for n in negocios:
        ativo = n["ativo_base"].upper()
        if ativo not in na_wheel or n["ticker"][:4].upper() in RAIZES_EXCLUIDAS:
            continue
        g = grupos.setdefault((ativo, n["tipo_opcao"]), {"vendas": {}, "compras": {}})
        lado = g["vendas"] if n["operacao"] == "Venda" else g["compras"]
        t = lado.setdefault(n["ticker"], {"quantidade": 0, "valor": 0.0})
        t["quantidade"] += n["quantidade"]
        t["valor"] += n["valor_total"]

    propostas, novas_pendentes, avisos = [], [], []
    for (ativo, tipo), g in sorted(grupos.items()):
        # O mesmo ticker comprado e vendido na nota (day trade) se compensa
        for tk in set(g["vendas"]) & set(g["compras"]):
            v, c = g["vendas"][tk], g["compras"][tk]
            q = min(v["quantidade"], c["quantidade"])
            for lado in (v, c):
                lado["valor"] -= lado["valor"] * q / lado["quantidade"]
                lado["quantidade"] -= q
        vendas = {k: v for k, v in g["vendas"].items() if v["quantidade"] > 0}
        compras = {k: v for k, v in g["compras"].items() if v["quantidade"] > 0}
        anteriores = pend_por_grupo.get((ativo, tipo), [])
        custo = sum(c["valor"] for c in compras.values()) + sum(r["valor"] for r in anteriores)
        if not vendas:
            for tk, c in sorted(compras.items()):
                novas_pendentes.append({"ativo": ativo, "tipo_opcao": tipo, "ticker_opcao": tk,
                                        "quantidade": c["quantidade"], "valor": round(c["valor"], 2)})
            if compras:
                avisos.append(f"{ativo} ({tipo}): recompra de {', '.join(compras)} sem nova venda nesta nota — "
                              f"fica guardada e o custo será descontado da próxima venda de {tipo} de {ativo}.")
            continue
        qtd_vendida = sum(v["quantidade"] for v in vendas.values())
        for tk, v in sorted(vendas.items()):
            parte = custo * v["quantidade"] / qtd_vendida
            total = v["valor"] - parte
            ano, mes, semana = _vencimento_da_opcao(tk, data_nota)
            propostas.append({
                "ativo": ativo, "tipo_opcao": tipo, "ticker_opcao": tk, "ano": ano, "mes": mes, "semana": semana,
                "quantidade": v["quantidade"], "valor_venda": round(v["valor"], 2), "custo_recompra": round(parte, 2),
                "premio_total": round(total, 2), "premio": round(total / v["quantidade"], 4),
                "rolagem_de": sorted(compras) + [f"{r['ticker_opcao']} (nota de {r['data'][8:10]}/{r['data'][5:7]})" for r in anteriores],
                "pendentes_ids": [r["id"] for r in anteriores], "strike": None,
            })
    return propostas, novas_pendentes, avisos
