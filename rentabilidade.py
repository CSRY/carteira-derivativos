"""
Evolução do patrimônio e rentabilidade da carteira x CDI, IBOV e IPCA.

O histórico é RECONSTRUÍDO a partir dos lotes (Meus Ativos) e de preços históricos:
  - quantidade de cada ativo em cada dia = lotes comprados/vendidos até aquele dia;
  - preço = fechamento do dia no Yahoo (B3: TICKER.SA; internacionais: em dólar x USD/BRL);
  - Renda Fixa usa o "Valor Atual" informado (o mesmo do Dashboard): o ganho entre cada compra e a
    data em que o valor foi atualizado é distribuído a uma taxa diária constante (juros compostos);
    depois dessa data o valor fica parado até você atualizá-lo de novo;
  - sem preço de mercado nem valor atual, o ativo vale o preço do último lote (custo);
  - proventos pagos entram como rendimento (quantidade na data com x valor por cota).

Rentabilidade por cotas (TWR): aportes e vendas não contam como ganho. Em cada dia,
  r = (valor do dia + proventos do dia) / (valor do dia anterior + aportes líquidos do dia) - 1
e a rentabilidade do período é o produto de (1 + r). Prêmios de opções não entram aqui
(ficam no Controle Wheel / Saldo Corretora).

Dados de mercado ficam salvos no banco (precos_historicos / indices_historicos): só o que
falta é baixado de novo.
"""

from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime, timedelta

import requests

from database import (
    conectar, obter_todos_exterior, listar_movimentacoes_saldo, obter_valor_manual_ativo,
    obter_configuracao, salvar_configuracao,
)

CHAVE_ULTIMA_ATUALIZACAO = "rentabilidade_ultima_atualizacao"
URL_BCB = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{serie}/dados"
SERIES_BCB = {"CDI": 12, "IPCA": 433}  # CDI: % ao dia útil; IPCA: % ao mês
TICKER_IBOV = "^BVSP"
TICKER_DOLAR = "BRL=X"


# ---------- Tabelas ----------

def criar_tabelas_rentabilidade():
    conn = conectar()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS precos_historicos (
            ticker TEXT NOT NULL, data TEXT NOT NULL, preco REAL NOT NULL,
            PRIMARY KEY (ticker, data)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS indices_historicos (
            indice TEXT NOT NULL, data TEXT NOT NULL, valor REAL NOT NULL,
            PRIMARY KEY (indice, data)
        )
    """)
    conn.commit()
    conn.close()


def _carregar_lotes() -> list[dict]:
    conn = conectar()
    lotes = [dict(r) for r in conn.execute(
        "SELECT ticker, operacao, data_compra, preco, quantidade FROM lotes_ativos ORDER BY data_compra, id")]
    conn.close()
    return lotes


def _classes_por_ticker() -> dict:
    conn = conectar()
    linhas = conn.execute("""
        SELECT a.ticker, c.nome FROM ativos_cadastrados a JOIN classes_ativo c ON c.id = a.classe_id
    """).fetchall()
    conn.close()
    return {r[0]: r[1] for r in linhas}


def dados_desatualizados() -> bool:
    return obter_configuracao(CHAVE_ULTIMA_ATUALIZACAO) != date.today().isoformat()


# ---------- Download (rodar em thread) ----------

def _ultima_data(tabela: str, coluna: str, chave: str) -> str | None:
    conn = conectar()
    r = conn.execute(f"SELECT MAX(data) FROM {tabela} WHERE {coluna} = ?", (chave,)).fetchone()
    conn.close()
    return r[0] if r else None


def _baixar_bcb(indice: str, inicio: date) -> int:
    serie = SERIES_BCB[indice]
    resp = requests.get(URL_BCB.format(serie=serie), timeout=30, params={
        "formato": "json", "dataInicial": inicio.strftime("%d/%m/%Y"), "dataFinal": date.today().strftime("%d/%m/%Y"),
    })
    resp.raise_for_status()
    linhas = []
    for item in resp.json():
        d, m, a = item["data"].split("/")
        linhas.append((indice, f"{a}-{m}-{d}", float(item["valor"])))
    conn = conectar()
    conn.executemany("INSERT OR REPLACE INTO indices_historicos (indice, data, valor) VALUES (?, ?, ?)", linhas)
    conn.commit()
    conn.close()
    return len(linhas)


def _baixar_yahoo(yahoo_tickers: list[str], inicio: date):
    import yfinance as yf
    from cotacoes import yahoo_silencioso
    with yahoo_silencioso():
        dados = yf.download(tickers=yahoo_tickers, start=inicio.isoformat(), progress=False,
                            group_by="ticker", auto_adjust=False, threads=True)
    series = {}
    for t in yahoo_tickers:
        try:
            serie = (dados["Close"] if len(yahoo_tickers) == 1 else dados[t]["Close"]).dropna()
        except KeyError:
            continue
        if not serie.empty:
            series[t] = {idx.date().isoformat(): float(v) for idx, v in serie.items()}
    return series


def atualizar_dados_historicos(callback=None) -> dict:
    """Baixa o que falta de preços dos ativos, IBOV, dólar, CDI e IPCA. Retorna um resumo."""
    criar_tabelas_rentabilidade()
    avisar = callback or (lambda texto: None)
    lotes = _carregar_lotes()
    if not lotes:
        return {"tickers": 0, "sem_preco": []}
    classes = _classes_por_ticker()
    exterior = obter_todos_exterior()
    primeira = date.fromisoformat(min(l["data_compra"] for l in lotes)) - timedelta(days=10)

    tickers = sorted({l["ticker"] for l in lotes if classes.get(l["ticker"]) != "Renda Fixa"})
    b3 = [t for t in tickers if not exterior.get(t)]
    ext = [t for t in tickers if exterior.get(t)]

    def inicio_de(chave, tabela="precos_historicos", coluna="ticker"):
        ultima = _ultima_data(tabela, coluna, chave)
        return max(primeira, date.fromisoformat(ultima) - timedelta(days=7)) if ultima else primeira

    # Uma única chamada ao Yahoo, a partir da data mais antiga que falta
    yahoo = {f"{t}.SA": t for t in b3}
    yahoo.update({t: t for t in ext})
    yahoo[TICKER_IBOV] = "__IBOV__"
    if ext:
        yahoo[TICKER_DOLAR] = "__DOLAR__"
    inicio_yahoo = min([inicio_de(t) for t in tickers] + [inicio_de("IBOV", "indices_historicos", "indice")])
    avisar(f"Baixando preços de {len(tickers)} ativo(s) desde {inicio_yahoo.strftime('%d/%m/%Y')}...")
    series = _baixar_yahoo(list(yahoo), inicio_yahoo)

    dolar = series.get(TICKER_DOLAR, {})
    datas_dolar = sorted(dolar)
    linhas_precos, linhas_indices = [], []
    for yt, t in yahoo.items():
        s = series.get(yt)
        if not s:
            continue
        if t == "__IBOV__":
            linhas_indices += [("IBOV", d, v) for d, v in s.items()]
        elif t == "__DOLAR__":
            linhas_indices += [("DOLAR", d, v) for d, v in s.items()]
        elif t in ext:
            for d, v in s.items():
                i = bisect_right(datas_dolar, d) - 1
                if i >= 0:
                    linhas_precos.append((t, d, round(v * dolar[datas_dolar[i]], 4)))
        else:
            linhas_precos += [(t, d, round(v, 4)) for d, v in s.items()]
    conn = conectar()
    conn.executemany("INSERT OR REPLACE INTO precos_historicos (ticker, data, preco) VALUES (?, ?, ?)", linhas_precos)
    conn.executemany("INSERT OR REPLACE INTO indices_historicos (indice, data, valor) VALUES (?, ?, ?)", linhas_indices)
    conn.commit()
    conn.close()

    for indice in SERIES_BCB:
        avisar(f"Baixando {indice} do Banco Central...")
        _baixar_bcb(indice, inicio_de(indice, "indices_historicos", "indice"))

    salvar_configuracao(CHAVE_ULTIMA_ATUALIZACAO, date.today().isoformat())
    com_preco = {yahoo[yt] for yt in series}
    return {"tickers": len(tickers), "sem_preco": [t for t in tickers if t not in com_preco]}


# ---------- Cálculo ----------

def _proximo_dia(calendario: list[str], dia: str) -> str | None:
    """Primeiro dia do calendário >= dia (lançamento num fim de semana cai no próximo pregão)."""
    i = bisect_right(calendario, dia) - 1
    if i >= 0 and calendario[i] == dia:
        return dia
    return calendario[i + 1] if i + 1 < len(calendario) else None


def _carregar_indices() -> dict:
    conn = conectar()
    dados = defaultdict(dict)
    for indice, d, v in conn.execute("SELECT indice, data, valor FROM indices_historicos"):
        dados[indice][d] = v
    conn.close()
    return dados


def _carregar_precos() -> dict:
    conn = conectar()
    precos = defaultdict(dict)
    for t, d, p in conn.execute("SELECT ticker, data, preco FROM precos_historicos"):
        precos[t][d] = p
    conn.close()
    return precos


def _proventos_pagos(lotes_por_ticker: dict) -> dict:
    """{data_pagamento_iso: valor total recebido} -- quantidade na data com x valor por cota."""
    conn = conectar()
    linhas = conn.execute("SELECT ticker, data_com, pagamento, valor FROM proventos WHERE valor IS NOT NULL").fetchall()
    conn.close()
    por_dia = defaultdict(float)
    for ticker, data_com, pagamento, valor in linhas:
        lotes = lotes_por_ticker.get(ticker)
        if not lotes or not data_com or not pagamento:
            continue
        try:
            com_iso = datetime.strptime(data_com.strip(), "%d/%m/%Y").date().isoformat()
            pag_iso = datetime.strptime(pagamento.strip(), "%d/%m/%Y").date().isoformat()
        except ValueError:
            continue
        qtd = sum(l["quantidade"] if l["operacao"] == "Compra" else -l["quantidade"]
                  for l in lotes if l["data_compra"] <= com_iso)
        if qtd > 0:
            por_dia[pag_iso] += qtd * valor
    return por_dia


def _modelos_renda_fixa(lotes_por_ticker: dict, classes: dict) -> dict:
    """
    {ticker: função(dia_iso, quantidade) -> valor} para Renda Fixa com Valor Atual informado.
    Acha a taxa diária tal que Σ custo_lote × (1+taxa)^dias(lote -> data do valor) = Valor Atual.
    """
    modelos = {}
    for ticker, lotes in lotes_por_ticker.items():
        if classes.get(ticker) != "Renda Fixa":
            continue
        manual = obter_valor_manual_ativo(ticker)
        if not manual or not manual.get("valor_atual"):
            continue
        valor_alvo = manual["valor_atual"]
        data_valor = date.fromisoformat(str(manual.get("data_atualizacao") or date.today().isoformat())[:10])
        compras = [(date.fromisoformat(l["data_compra"]), l["quantidade"], l["preco"])
                   for l in lotes if l["operacao"] == "Compra"]
        if not compras:
            continue
        vendas = [(date.fromisoformat(l["data_compra"]), l["quantidade"]) for l in lotes if l["operacao"] != "Compra"]

        def valor_em(dia: date, taxa: float, qtd_atual=None) -> float:
            total, qtd_comprada = 0.0, 0
            for d, q, p in compras:
                if d <= dia:
                    dias = max(0, (min(dia, data_valor) - d).days)
                    total += q * p * (1 + taxa) ** dias
                    qtd_comprada += q
            if qtd_atual is not None and qtd_comprada:
                total *= max(0, qtd_atual) / qtd_comprada  # vendas reduzem na proporção
            return total

        # quantidade na data do valor (descontando vendas até lá) -> taxa por bisseção
        qtd_na_data = sum(q for d, q, _ in compras if d <= data_valor) - sum(q for d, q in vendas if d <= data_valor)
        baixo, alto = -0.01, 0.01
        for _ in range(80):
            meio = (baixo + alto) / 2
            if valor_em(data_valor, meio, qtd_na_data) < valor_alvo:
                baixo = meio
            else:
                alto = meio
        taxa = (baixo + alto) / 2
        modelos[ticker] = (lambda v, t: lambda dia_iso, qtd: v(date.fromisoformat(dia_iso), t, qtd))(valor_em, taxa)
    return modelos


def calcular_rentabilidade(data_inicio: date | None = None, data_fim: date | None = None) -> dict:
    """
    Séries diárias e tabela mensal no período (padrão: desde o primeiro lote até hoje).
    Retorna {"vazio": True} se não houver lotes/preços.
    """
    criar_tabelas_rentabilidade()
    lotes = _carregar_lotes()
    indices = _carregar_indices()
    if not lotes or not indices.get("IBOV"):
        return {"vazio": True}

    precos = _carregar_precos()
    lotes_por_ticker = defaultdict(list)
    for l in lotes:
        lotes_por_ticker[l["ticker"]].append(l)

    primeiro = min(l["data_compra"] for l in lotes)
    hoje = date.today().isoformat()
    # Calendário = pregões do IBOV (+ hoje, se o mercado ainda não fechou)
    calendario = sorted(d for d in indices["IBOV"] if primeiro <= d <= hoje)
    if not calendario or calendario[-1] < hoje:
        calendario.append(hoje)
    if not calendario:
        return {"vazio": True}

    # Fluxos (aportes líquidos) e mudanças de quantidade, por dia do calendário
    fluxo = defaultdict(float)
    delta_qtd = defaultdict(lambda: defaultdict(int))
    ultimo_custo = {}
    for l in lotes:
        dia = _proximo_dia(calendario, l["data_compra"])
        if dia is None:
            continue
        sinal = 1 if l["operacao"] == "Compra" else -1
        fluxo[dia] += sinal * l["quantidade"] * l["preco"]
        delta_qtd[dia][l["ticker"]] += sinal * l["quantidade"]
    proventos = defaultdict(float)
    for d, v in _proventos_pagos(lotes_por_ticker).items():
        dia = _proximo_dia(calendario, d)
        if dia and d <= hoje:
            proventos[dia] += v

    # Saldo da corretora (extrato), acumulado por dia
    saldo_mov = defaultdict(float)
    for m in listar_movimentacoes_saldo():
        dia = _proximo_dia(calendario, m["data"])
        if dia:
            saldo_mov[dia] += m["valor"]

    precos_ordenados = {t: sorted(p) for t, p in precos.items()}
    renda_fixa = _modelos_renda_fixa(lotes_por_ticker, _classes_por_ticker())
    qtd = defaultdict(int)
    ultimo_preco = {}
    serie = []
    valor_ant, aplicado, saldo, fator = 0.0, 0.0, 0.0, 1.0
    sem_preco = set()
    negativos = {}  # ticker -> 1º dia com quantidade negativa
    i_lote = 0  # lotes já vistos (estão em ordem de data)
    for dia in calendario:
        for t, dq in delta_qtd[dia].items():
            qtd[t] += dq
        while i_lote < len(lotes) and lotes[i_lote]["data_compra"] <= dia:
            if lotes[i_lote]["operacao"] == "Compra":
                ultimo_custo[lotes[i_lote]["ticker"]] = lotes[i_lote]["preco"]
            i_lote += 1
        valor = 0.0
        for t, q in qtd.items():
            if q == 0:
                continue
            if q < 0 and t not in negativos:
                negativos[t] = dia  # venda maior que a posição: conta assim mesmo (mantém a conta coerente)
            if t in renda_fixa:
                valor += renda_fixa[t](dia, q)
                continue
            p = precos.get(t, {}).get(dia)
            if p is None:
                datas = precos_ordenados.get(t)
                if datas:
                    i = bisect_right(datas, dia) - 1
                    if i >= 0:
                        p = precos[t][datas[i]]
            if p is None:
                p = ultimo_custo.get(t, 0.0)
                sem_preco.add(t)
            valor += q * p
        f = fluxo.get(dia, 0.0)
        prov = proventos.get(dia, 0.0)
        base = valor_ant + f
        r = (valor + prov) / base - 1 if base > 1e-6 else 0.0
        fator *= 1 + r
        aplicado += f
        saldo += saldo_mov.get(dia, 0.0)
        serie.append({"data": dia, "valor": valor, "aplicado": aplicado, "fluxo": f, "proventos": prov,
                      "r": r, "fator": fator, "saldo": saldo})
        valor_ant = valor

    # Recorte do período
    ini = (data_inicio or date.fromisoformat(primeiro)).isoformat()
    fim = (data_fim or date.today()).isoformat()
    periodo = [s for s in serie if ini <= s["data"] <= fim]
    if not periodo:
        return {"vazio": True}

    # Benchmarks: fator diário de cada índice no calendário do período
    cdi = indices.get("CDI", {})
    ibov = indices["IBOV"]
    ipca = indices.get("IPCA", {})
    datas_ibov = sorted(ibov)

    def ibov_em(dia):
        i = bisect_right(datas_ibov, dia) - 1
        return ibov[datas_ibov[i]] if i >= 0 else None

    def fator_ipca_dia(dia):
        """IPCA do mês distribuído pelos dias do calendário daquele mês (mês sem índice ainda = 0)."""
        taxa = ipca.get(dia[:7] + "-01")
        if taxa is None:
            return 1.0
        n = dias_no_mes_calendario.get(dia[:7], 1)
        return (1 + taxa / 100) ** (1 / n)

    dias_no_mes_calendario = defaultdict(int)
    for s in serie:
        dias_no_mes_calendario[s["data"][:7]] += 1
    # 1º mês começa no meio: soma os dias úteis anteriores à 1ª compra, senão o IPCA do mês
    # inteiro seria aplicado só aos dias em que já havia carteira.
    d0 = date.fromisoformat(serie[0]["data"])
    dias_no_mes_calendario[serie[0]["data"][:7]] += sum(
        1 for k in range(1, d0.day) if date(d0.year, d0.month, k).weekday() < 5)

    acc = {"carteira": 1.0, "cdi": 1.0, "ibov": 1.0, "ipca": 1.0}
    ibov_base = ibov_em(periodo[0]["data"])
    for k, s in enumerate(periodo):
        if k > 0:  # o 1º dia do período é a base (rentabilidade zero)
            acc["carteira"] *= 1 + s["r"]
            acc["cdi"] *= 1 + cdi.get(s["data"], 0.0) / 100
            acc["ipca"] *= fator_ipca_dia(s["data"])
        valor_ibov = ibov_em(s["data"])
        acc_ibov = valor_ibov / ibov_base if ibov_base and valor_ibov else 1.0
        s["acum_carteira"] = acc["carteira"] - 1
        s["acum_cdi"] = acc["cdi"] - 1
        s["acum_ibov"] = acc_ibov - 1
        s["acum_ipca"] = acc["ipca"] - 1

    # Tabela mensal
    meses = []
    por_mes = defaultdict(list)
    for s in periodo:
        por_mes[s["data"][:7]].append(s)
    anterior = None
    for mes in sorted(por_mes):
        dias = por_mes[mes]
        base_mes = anterior if anterior is not None else dias[0]
        def var(chave):
            return (1 + dias[-1][chave]) / (1 + base_mes[chave]) - 1
        meses.append({
            "mes": mes,
            "patrimonio": dias[-1]["valor"],
            "aplicado": dias[-1]["aplicado"],
            "aportes": sum(d["fluxo"] for d in dias if d is not base_mes),
            "proventos": sum(d["proventos"] for d in dias if d is not base_mes),
            "carteira": var("acum_carteira"),
            "cdi": var("acum_cdi"),
            "ibov": var("acum_ibov"),
            "ipca": var("acum_ipca"),
        })
        anterior = dias[-1]

    ultimo = periodo[-1]
    return {
        "vazio": False,
        "serie": periodo,
        "meses": meses,
        "resumo": {
            "inicio": periodo[0]["data"], "fim": ultimo["data"],
            "patrimonio": ultimo["valor"], "aplicado": ultimo["aplicado"],
            "saldo": ultimo["saldo"],
            "proventos": sum(s["proventos"] for s in periodo[1:]),
            "carteira": ultimo["acum_carteira"], "cdi": ultimo["acum_cdi"],
            "ibov": ultimo["acum_ibov"], "ipca": ultimo["acum_ipca"],
        },
        "sem_preco": sorted(sem_preco),
        "negativos": negativos,
    }
