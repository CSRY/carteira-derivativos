"""
Dados de mercado de TODO o catálogo (ações, FIIs e ETFs) para os indicadores do Explorar Ativos.

Ficam num banco separado, dados_mercado.db (ao lado do carteira.db): são públicos, grandes e podem ser
baixados de novo a qualquer hora -- não entram no backup nem no git.

Para ser rápido e educado com os sites, cada fonte só é pedida quando precisa:
  1. Fundamentus, tabelas gerais (2 páginas) ...... cotação e múltiplos de TODAS as ações e FIIs. Sempre.
  2. Yahoo Finance, um download só ............... preços dos ETFs e dos índices (+ CDI do Banco Central).
  3. Fundamentus, página de cada ativo ............ nº de ações, lucro e receita de 12 e 3 meses, dívida,
                                                    subsetor; nos FIIs, FFO, rendimento e imóveis ÷ PL.
                                                    Só dos negociados nos últimos 2 meses (ou que você
                                                    marcou) e só se o que está salvo tem mais de 7 dias.
  4. Yahoo Finance, histórico de cada ação ....... lucros, fluxo de caixa e dividendos por ano. Só das
                                                    mesmas ações e só se tem mais de 30 dias ou saiu
                                                    balanço novo.
Cada ativo é gravado assim que chega: se a internet cair (ou você parar), o próximo clique continua de onde
parou. Enquanto a página de detalhes de uma ação não chega, lucro, receita e dívida são estimados pelos
múltiplos da tabela geral (a linha mostra ⚠).

Os cálculos são os da aba Comparação (comparacao_dados.calcular_indicadores_*), com outra fonte de dados.
"""

import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import comparacao_dados as cd
import database
import fundamentus as fd

ARQUIVO = "dados_mercado.db"

DIAS_DETALHES = 7          # balanços saem a cada trimestre: uma semana basta
DIAS_YAHOO = 30
DIAS_YAHOO_VAZIO = 7       # o Yahoo não tinha nada: tenta de novo antes
PAUSA_DETALHES_S = 0.35    # por trabalhador, entre páginas
TRABALHADORES_DETALHES = 2
TRABALHADORES_YAHOO = 4
PAUSA_LIMITE_FUNDAMENTUS_S = 20
PAUSA_LIMITE_YAHOO_S = 60
LOTE = 20                  # grava e informa o progresso a cada lote
ERROS_SEGUIDOS_MAX = 12    # internet caiu: para a etapa em vez de insistir

# Tipo do catálogo -> classe dos indicadores (BDR e renda fixa direta não têm indicadores aqui)
CLASSE_DO_TIPO = {"Ação BR": "acao", "FII": "fii", "ETF": "etf"}

# Setor do catálogo -> categoria da Comparação, quando o subsetor do Fundamentus não decide ("Outros")
CATEGORIA_DO_SETOR = {
    "Bancos": "Bancos", "Seguros": "Seguradoras",
    "Energia Elétrica": "Elétricas e saneamento", "Saneamento": "Elétricas e saneamento",
    "Mineração e Siderurgia": "Commodities", "Petróleo e Gás": "Commodities", "Papel e Celulose": "Commodities",
    "Agropecuária": "Commodities",
    "Varejo": "Varejo", "Vestuário/Calçados": "Varejo", "Utilidades Domésticas": "Varejo",
    "Alimentos e Bebidas": "Varejo", "Cosméticos/Higiene Pessoal": "Varejo",
    "Industrial/Bens de Capital": "Indústria", "Automotivo/Autopeças": "Indústria",
    "Construção Civil": "Indústria", "Químicos": "Indústria",
    "Tecnologia": "Tecnologia e crescimento",
}
# Setor do catálogo (definido pela IA) -> tipo de FII da Comparação
CATEGORIA_DO_SETOR_FII = {"FII - Tijolo": "Tijolo", "FII - Papel": "Papel", "FII - Híbrido": "Híbrido",
                          "FII - Fundo de fundos": "Fundo de fundos", "FII - Fiagro": "Papel"}

# Colunas das tabelas gerais: coluna -> (campo, divisor). Divisor 100 = percentual vira fração.
COLUNAS_ACOES = {
    "Cotação": ("cotacao", 1), "P/L": ("p_l", 1), "P/VP": ("p_vp", 1), "PSR": ("psr", 1),
    "Div.Yield": ("dy_12m", 100), "P/EBIT": ("p_ebit", 1), "EV/EBIT": ("ev_ebit", 1),
    "EV/EBITDA": ("ev_ebitda", 1), "Mrg Ebit": ("margem_ebit", 100), "Mrg. Líq.": ("margem_liquida", 100),
    "Liq. Corr.": ("liquidez_corrente", 1), "ROIC": ("roic", 100), "ROE": ("roe", 100),
    "Liq.2meses": ("liquidez", 1), "Patrim. Líq": ("patrimonio", 1), "Cresc. Rec.5a": ("cresc_receita_5a", 100),
}
# Nessas, 0,00 na tabela é "não se aplica" (bancos, prejuízo...), não zero de verdade
ZERO_E_VAZIO_ACOES = {"cotacao", "p_l", "p_vp", "psr", "p_ebit", "ev_ebit", "ev_ebitda", "margem_ebit",
                      "margem_liquida", "liquidez_corrente", "roic", "patrimonio"}
COLUNAS_FIIS = {
    "Cotação": ("cotacao", 1), "FFO Yield": ("ffo_yield", 100), "Dividend Yield": ("dy_12m", 100),
    "P/VP": ("p_vp", 1), "Valor de Mercado": ("valor_mercado", 1), "Liquidez": ("liquidez", 1),
    "Qtd de imóveis": ("qtd_imoveis", 1), "Cap Rate": ("cap_rate", 100), "Vacância Média": ("vacancia", 100),
}
ZERO_E_VAZIO_FIIS = {"cotacao", "p_vp", "ffo_yield", "valor_mercado", "cap_rate"}

# Campos de preço que a tabela geral (de hoje) atualiza por cima da página de detalhes (da semana)
CAMPOS_DO_DIA_ACAO = ("p_l", "p_vp", "ev_ebitda", "ev_ebit", "roe", "roic", "margem_ebit", "margem_liquida",
                      "liquidez_corrente", "cresc_receita_5a", "dy_12m", "patrimonio")

_trava_gravacao = threading.Lock()
_trava_atualizacao = threading.Lock()
_cache = {}
_tabelas_prontas = set()


# ======================================================================================
# Banco separado
# ======================================================================================

def caminho() -> Path:
    return Path(database.DB_PATH).parent / ARQUIVO


def _conectar():
    arquivo = caminho()
    conn = sqlite3.connect(arquivo, timeout=30)
    conn.row_factory = sqlite3.Row
    if str(arquivo) not in _tabelas_prontas:
        conn.execute("PRAGMA journal_mode=WAL")  # a tela lê enquanto a atualização grava
        conn.execute("""CREATE TABLE IF NOT EXISTS dados (
            ticker TEXT NOT NULL, fonte TEXT NOT NULL, dados TEXT NOT NULL, atualizado_em TEXT NOT NULL,
            PRIMARY KEY (ticker, fonte))""")
        conn.execute("CREATE TABLE IF NOT EXISTS meta (chave TEXT PRIMARY KEY, valor TEXT)")
        conn.commit()
        _tabelas_prontas.add(str(arquivo))
    return conn


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _gravar(fonte: str, itens: dict, substituir_tudo: bool = False):
    """fonte: lista_acao, lista_fii, detalhes_acao, detalhes_fii, yahoo, etf."""
    if not itens and not substituir_tudo:
        return
    agora = _agora()
    with _trava_gravacao:
        conn = _conectar()
        if substituir_tudo:  # a tabela geral é a lista completa: quem saiu da bolsa sai daqui também
            conn.execute("DELETE FROM dados WHERE fonte = ?", (fonte,))
        conn.executemany("INSERT OR REPLACE INTO dados (ticker, fonte, dados, atualizado_em) VALUES (?, ?, ?, ?)",
                         [(t, fonte, json.dumps(d, ensure_ascii=False), agora) for t, d in itens.items()])
        conn.commit()
        conn.close()
        _cache.clear()


def _salvar_meta(chave: str, valor: str):
    with _trava_gravacao:
        conn = _conectar()
        conn.execute("INSERT OR REPLACE INTO meta (chave, valor) VALUES (?, ?)", (chave, valor))
        conn.commit()
        conn.close()
        _cache.clear()


def _bruto() -> dict:
    """{"fontes": {fonte: {ticker: dados}}, "datas": {fonte: {ticker: atualizado_em}}, "meta": {...}} (em cache)."""
    if "bruto" not in _cache:
        fontes, datas = {}, {}
        conn = _conectar()
        for r in conn.execute("SELECT ticker, fonte, dados, atualizado_em FROM dados"):
            fontes.setdefault(r["fonte"], {})[r["ticker"]] = json.loads(r["dados"])
            datas.setdefault(r["fonte"], {})[r["ticker"]] = r["atualizado_em"]
        meta = {r["chave"]: r["valor"] for r in conn.execute("SELECT chave, valor FROM meta")}
        conn.close()
        _cache["bruto"] = {"fontes": fontes, "datas": datas, "meta": meta}
    return _cache["bruto"]


# ======================================================================================
# Tabelas gerais do Fundamentus (uma página para todas as ações, outra para todos os FIIs)
# ======================================================================================

def _ler_tabela_geral(url: str, colunas: dict, zero_e_vazio: set, textos: dict | None = None) -> dict:
    cabecalho, linhas = fd._baixar_tabela(url)
    indice = {nome: i for i, nome in enumerate(cabecalho)}
    resultado = {}
    for linha in linhas:
        ticker = (linha[0] if linha else "").strip().upper()
        if not ticker:
            continue
        dados = {}
        for coluna, (campo, divisor) in colunas.items():
            i = indice.get(coluna)
            valor = fd._numero(linha[i]) if i is not None and i < len(linha) else None
            if valor == 0 and campo in zero_e_vazio:
                valor = None
            dados[campo] = valor / divisor if valor is not None and divisor != 1 else valor
        for coluna, campo in (textos or {}).items():
            i = indice.get(coluna)
            dados[campo] = linha[i].strip() if i is not None and i < len(linha) and linha[i].strip() else None
        resultado[ticker] = dados
    if not resultado:
        raise ValueError("tabela vazia")
    return resultado


def baixar_tabela_acoes() -> dict:
    return _ler_tabela_geral(fd.URL_ACOES, COLUNAS_ACOES, ZERO_E_VAZIO_ACOES)


def baixar_tabela_fiis() -> dict:
    return _ler_tabela_geral(fd.URL_FIIS, COLUNAS_FIIS, ZERO_E_VAZIO_FIIS, {"Segmento": "segmento_fundamentus"})


# ======================================================================================
# Junta as fontes no formato que comparacao_dados espera
# ======================================================================================

def _div(a, b):
    return a / b if a is not None and b else None


def _mesclar_acao(lista: dict | None, det: dict | None, yahoo: dict | None) -> dict | None:
    det = det if det and not det.get("erro") else None
    if not lista or not lista.get("cotacao"):
        d = dict(det) if det else None  # fora da tabela de hoje: fica o último detalhe
    else:
        cotacao = lista["cotacao"]
        if det and det.get("cotacao") and det.get("valor_mercado"):
            papeis = det["valor_mercado"] / det["cotacao"]
        else:  # patrimônio ÷ (cotação ÷ P/VP) = nº de ações
            papeis = _div(lista.get("patrimonio"), _div(cotacao, lista.get("p_vp")))
        if not papeis:
            return dict(det) if det else None
        vm = papeis * cotacao
        d = dict(det or {})
        d.update({k: lista[k] for k in CAMPOS_DO_DIA_ACAO if lista.get(k) is not None})
        d.update(cotacao=cotacao, valor_mercado=vm, liquidez=lista.get("liquidez"))
        if det and det.get("div_liquida") is not None:
            d["valor_firma"] = vm + det["div_liquida"]
        if not det:  # estimativas pelos múltiplos (lucro = VM ÷ P/L, receita = VM ÷ PSR, EV = EV/EBIT × EBIT)
            ebit = _div(vm, lista.get("p_ebit"))
            ev = lista["ev_ebit"] * ebit if lista.get("ev_ebit") and ebit else None
            d.update(lucro_12m=_div(vm, lista.get("p_l")), receita_12m=_div(vm, lista.get("psr")),
                     valor_firma=ev, div_liquida=ev - vm if ev is not None else None, aproximado=True)
    if d and yahoo:
        d.update({k: v for k, v in yahoo.items() if k not in ("balanco", "vazio")})
    return d


def _mesclar_fii(lista: dict | None, det: dict | None) -> dict | None:
    det = det if det and not det.get("erro") else None
    if not lista or not lista.get("cotacao"):
        return dict(det) if det else None
    d = dict(det or {})
    d.update({k: v for k, v in lista.items() if v is not None or k not in d})
    if d.get("dy_12m") is not None:
        d["dividendo_cota"] = d["dy_12m"] * d["cotacao"]
    if not det and d.get("valor_mercado"):  # mesma razão distribuído ÷ FFO, sem a página de detalhes
        vm = d["valor_mercado"]
        d["rend_distribuido_12m"] = d["dy_12m"] * vm if d.get("dy_12m") is not None else None
        d["ffo_12m"] = d["ffo_yield"] * vm if d.get("ffo_yield") else None
    return d


def fonte(classe: str) -> tuple[dict, str | None]:
    """(dados por ticker, data da última atualização) no formato de comparacao_dados.carregar_dados."""
    chave = f"fonte_{classe}"
    if chave not in _cache:
        b = _bruto()
        f = b["fontes"]
        if classe == "acao":
            lista, det, yahoo = f.get("lista_acao", {}), f.get("detalhes_acao", {}), f.get("yahoo", {})
            dados = {t: _mesclar_acao(lista.get(t), det.get(t), yahoo.get(t)) for t in set(lista) | set(det)}
            ultima = b["meta"].get("ultima_lista")
        elif classe == "fii":
            lista, det = f.get("lista_fii", {}), f.get("detalhes_fii", {})
            dados = {t: _mesclar_fii(lista.get(t), det.get(t)) for t in set(lista) | set(det)}
            ultima = b["meta"].get("ultima_lista")
        else:
            dados, ultima = dict(f.get("etf", {})), b["meta"].get("ultima_etf")
        _cache[chave] = ({t: d for t, d in dados.items() if d}, ultima)
    return _cache[chave]


def resumo() -> dict:
    """Quantos ativos têm dados salvos, para a linha de status."""
    b = _bruto()
    f = b["fontes"]
    return {
        "acoes": len(fonte("acao")[0]), "fiis": len(fonte("fii")[0]), "etfs": len(fonte("etf")[0]),
        "acoes_completas": sum(1 for d in f.get("detalhes_acao", {}).values() if not d.get("erro")),
        "fiis_completos": sum(1 for d in f.get("detalhes_fii", {}).values() if not d.get("erro")),
        "yahoo": sum(1 for d in f.get("yahoo", {}).values() if not d.get("vazio")),
        "ultima": b["meta"].get("ultima_atualizacao"),
    }


def calcular(classe: str, tickers: list[str], catalogo: dict, metodo_lucro: str = "ltm") -> dict:
    """Indicadores da Comparação para quaisquer tickers do catálogo. catalogo: {ticker: item do catálogo}."""
    dados, ultima = fonte(classe)
    # nome e setor do catálogo onde a página de detalhes ainda não trouxe
    extras = {t: catalogo.get(t) or {} for t in tickers if t in dados}
    dados = {**dados, **{t: {**dados[t], "empresa": dados[t].get("empresa") or c.get("empresa"),
                             "setor": dados[t].get("setor") or c.get("setor")} for t, c in extras.items()}}
    if classe == "acao":
        padrao = {t: CATEGORIA_DO_SETOR.get((catalogo.get(t) or {}).get("setor")) for t in tickers}
        return cd.calcular_indicadores_acoes(metodo_lucro, tickers, (dados, ultima), padrao)
    if classe == "fii":
        padrao = {t: CATEGORIA_DO_SETOR_FII.get((catalogo.get(t) or {}).get("setor")) for t in tickers}
        return cd.calcular_indicadores_fiis(tickers, (dados, ultima), padrao)
    return cd.calcular_indicadores_etfs(tickers, (dados, ultima))


# ======================================================================================
# Atualização (internet)
# ======================================================================================

def _velho(data: str | None, dias: int) -> bool:
    return not data or datetime.fromisoformat(data) < datetime.now() - timedelta(days=dias)


def _detalhe(ticker: str, classe: str, parar: threading.Event) -> dict:
    parar.wait(PAUSA_DETALHES_S)
    return (cd.buscar_detalhes_acao if classe == "acao" else cd.buscar_detalhes_fii)(ticker)


def _etapa_detalhes(pendentes: list[tuple], avisar, parar, falhas: list, ao_salvar) -> int:
    """Página de cada ativo no Fundamentus, em lotes; pausa se o site pedir."""
    feitos, limites, erros_seguidos, i = 0, 0, 0, 0
    total = len(pendentes)
    with ThreadPoolExecutor(max_workers=TRABALHADORES_DETALHES) as executor:
        while i < len(pendentes) and not parar.is_set():
            lote = pendentes[i:i + LOTE]
            i += LOTE
            futuros = [(t, c, executor.submit(_detalhe, t, c, parar)) for t, c in lote]
            novos, refazer = {"acao": {}, "fii": {}}, []
            for t, c, futuro in futuros:
                try:
                    novos[c][t] = futuro.result()
                    erros_seguidos = 0
                except fd.LimiteDoSite:
                    refazer.append((t, c))
                except ValueError as e:  # sem cotação (suspenso, sem negócios): não insiste por uma semana
                    novos[c][t] = {"erro": str(e)}
                except Exception as e:
                    erros_seguidos += 1
                    if erros_seguidos >= ERROS_SEGUIDOS_MAX:
                        falhas.append(("Fundamentus (páginas dos ativos)", f"parou após vários erros: {e}"))
                        parar_etapa = True
                        break
            else:
                parar_etapa = False
            _gravar("detalhes_acao", novos["acao"])
            _gravar("detalhes_fii", novos["fii"])
            feitos += len(novos["acao"]) + len(novos["fii"])
            avisar(f"Fundamentus, página de cada ativo: {feitos}/{total}...")
            if feitos and feitos % (LOTE * 5) < LOTE:
                ao_salvar()
            if parar_etapa:
                break
            if refazer:
                limites += 1
                if limites > 3:
                    falhas.append(("Fundamentus (páginas dos ativos)",
                                   "o site pediu pausa várias vezes; o restante fica para a próxima atualização"))
                    break
                avisar(f"Fundamentus pediu uma pausa: aguardando {PAUSA_LIMITE_FUNDAMENTUS_S:.0f} s...")
                parar.wait(PAUSA_LIMITE_FUNDAMENTUS_S)
                pendentes.extend(refazer)
    return feitos


def _etapa_yahoo(pendentes: list[str], balancos: dict, avisar, parar, falhas: list, ao_salvar) -> int:
    """Histórico de cada ação no Yahoo; no 'Too Many Requests', espera e segue com um pedido por vez."""
    feitos, trabalhadores, i, erros_seguidos = 0, TRABALHADORES_YAHOO, 0, 0
    total = len(pendentes)
    while i < len(pendentes) and not parar.is_set():
        lote = pendentes[i:i + LOTE]
        i += LOTE
        novos, limite = {}, False
        with ThreadPoolExecutor(max_workers=trabalhadores) as executor:
            futuros = [(t, executor.submit(cd.buscar_historico_yahoo, t)) for t in lote]
            for t, futuro in futuros:
                try:
                    h = futuro.result(timeout=180)
                    vazio = not (h.get("lucros_anuais") or h.get("dividendos_anuais"))
                    novos[t] = {**h, "balanco": balancos.get(t), "vazio": vazio}
                    erros_seguidos = 0
                except cd.LimiteYahoo:
                    limite = True
                except Exception:
                    erros_seguidos += 1
        _gravar("yahoo", novos)
        feitos += len(novos)
        avisar(f"Yahoo, histórico de lucros e dividendos: {feitos}/{total}...")
        if feitos and feitos % (LOTE * 5) < LOTE:
            ao_salvar()
        if erros_seguidos >= ERROS_SEGUIDOS_MAX:
            falhas.append(("Yahoo (histórico)", "vários erros seguidos; o restante fica para a próxima atualização"))
            break
        if limite:
            if trabalhadores == 1:
                falhas.append(("Yahoo (histórico)", "o Yahoo pediu pausa; o restante fica para a próxima atualização"))
                break
            avisar(f"Yahoo pediu uma pausa: aguardando {PAUSA_LIMITE_YAHOO_S:.0f} s e seguindo mais devagar...")
            parar.wait(PAUSA_LIMITE_YAHOO_S)
            trabalhadores = 1
            pendentes.extend(t for t in lote if t not in novos)
    return feitos


def atualizar(prioridade=(), callback=None, parar: threading.Event | None = None, ao_salvar=None) -> dict:
    """
    Atualiza os dados de todo o catálogo. prioridade: tickers buscados primeiro (marcados, em carteira).
    callback(texto): progresso. parar: Event para interromper. ao_salvar(): chamado quando há dados novos
    para mostrar (a tela recalcula). Retorna {"falhas": [(fonte, motivo)], "contagem": {...}, "interrompido"}.
    """
    avisar = callback or (lambda texto: None)
    ao_salvar = ao_salvar or (lambda: None)
    parar = parar or threading.Event()
    if not _trava_atualizacao.acquire(blocking=False):
        raise RuntimeError("Já existe uma atualização dos dados de mercado em andamento.")
    try:
        return _atualizar(list(dict.fromkeys(prioridade)), avisar, parar, ao_salvar)
    finally:
        _trava_atualizacao.release()


def _atualizar(prioridade: list, avisar, parar, ao_salvar) -> dict:
    falhas, contagem = [], {}
    catalogo = {i["ticker"]: CLASSE_DO_TIPO.get(i["tipo"]) for i in database.listar_catalogo_ativos()}
    por_classe = {c: [t for t, k in catalogo.items() if k == c] for c in ("acao", "fii", "etf")}

    # 1. Tabelas gerais + IPCA e dólar médio (usados no retorno real e na conversão do Yahoo)
    for classe, nome, baixar in (("acao", "ações", baixar_tabela_acoes), ("fii", "FIIs", baixar_tabela_fiis)):
        avisar(f"Fundamentus: tabela geral de {nome}...")
        try:
            tabela = baixar()
            _gravar(f"lista_{classe}", tabela, substituir_tudo=True)
            contagem[f"lista_{classe}"] = len(tabela)
        except Exception as e:
            falhas.append((f"Fundamentus (tabela de {nome})", str(e)))
        parar.wait(1.0)
    _salvar_meta("ultima_lista", _agora())
    for nome, buscar in (("IPCA (IBGE)", cd.buscar_ipca_12m), ("Dólar médio (Yahoo)", cd.buscar_dolar_medio_anual)):
        try:
            buscar()
        except Exception as e:
            falhas.append((nome, str(e)))
    ao_salvar()

    # 2. ETFs: um download só para todos
    if por_classe["etf"] and not parar.is_set():
        try:
            resultado, falhas_etf = cd.metricas_etfs({t: f"{t}.SA" for t in por_classe["etf"]}, set(), avisar)
            _gravar("etf", resultado)
            _salvar_meta("ultima_etf", _agora())
            contagem["etf"] = len(resultado)
            if falhas_etf and not resultado:
                falhas.append(("Yahoo (ETFs)", falhas_etf[0][1]))
            elif falhas_etf:
                falhas.append(("Yahoo (ETFs)", f"{len(falhas_etf)} ETF(s) sem preços: "
                               + ", ".join(t for t, _ in falhas_etf[:12])))
        except Exception as e:
            falhas.append(("Yahoo (ETFs)", str(e)))
        ao_salvar()

    # 3. Página de cada ativo: negociados nos últimos 2 meses (ou pedidos), com o salvo vencido
    b = _bruto()
    f, datas = b["fontes"], b["datas"]
    prioridade_set = set(prioridade)
    pendentes = []
    for classe in ("acao", "fii"):
        lista = f.get(f"lista_{classe}", {})
        do_catalogo = set(por_classe[classe])
        candidatos = [t for t, d in lista.items() if d.get("cotacao") and (
            (t in do_catalogo and (d.get("liquidez") or 0) > 0) or t in prioridade_set)]
        candidatos.sort(key=lambda t: (t not in prioridade_set, -(lista[t].get("liquidez") or 0)))
        pendentes += [(t, classe) for t in candidatos
                      if _velho(datas.get(f"detalhes_{classe}", {}).get(t), DIAS_DETALHES)]
    pendentes.sort(key=lambda tc: tc[0] not in prioridade_set)  # estável: mantém a liquidez dentro do grupo
    if pendentes and not parar.is_set():
        contagem["detalhes"] = _etapa_detalhes(pendentes, avisar, parar, falhas, ao_salvar)
        ao_salvar()

    # 4. Yahoo: as mesmas ações, se venceu (30 dias) ou saiu balanço novo
    b = _bruto()
    f, datas = b["fontes"], b["datas"]
    det = f.get("detalhes_acao", {})
    yahoo = f.get("yahoo", {})
    lista = f.get("lista_acao", {})
    acoes = [t for t, d in det.items() if not d.get("erro") and t in lista]
    acoes.sort(key=lambda t: (t not in prioridade_set, -(lista[t].get("liquidez") or 0)))
    balancos = {t: det[t].get("ultimo_balanco") for t in acoes}
    pendentes_y = [t for t in acoes if t not in yahoo
                   or _velho(datas["yahoo"].get(t), DIAS_YAHOO_VAZIO if yahoo[t].get("vazio") else DIAS_YAHOO)
                   or (balancos[t] and yahoo[t].get("balanco") != balancos[t])]
    if pendentes_y and not parar.is_set():
        contagem["yahoo"] = _etapa_yahoo(pendentes_y, balancos, avisar, parar, falhas, ao_salvar)
        ao_salvar()

    _salvar_meta("ultima_atualizacao", _agora())
    return {"falhas": falhas, "contagem": contagem, "interrompido": parar.is_set()}
