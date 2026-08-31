import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "carteira.db"

CLASSES_PADRAO = ["Ação", "FII", "ETF", "BDR", "Outro"]
MARGEM_RECOMENDACAO_PADRAO = 5.0


def conectar():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ---------- Módulo 2: Ações / FIIs / ETFs (lotes de compra) ----------

def criar_tabelas():
    conn = conectar()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS posicoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL,
            tipo_ativo TEXT NOT NULL,
            operacao TEXT NOT NULL,
            quantidade INTEGER NOT NULL,
            preco_medio REAL,
            origem TEXT NOT NULL DEFAULT 'real',
            observacoes TEXT,
            data_criacao TEXT NOT NULL
        )
    """)

    conn.commit()
    conn.close()


def adicionar_posicao(ticker, tipo_ativo, operacao, quantidade, preco_medio=None, origem='real', observacoes=None):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO posicoes (ticker, tipo_ativo, operacao, quantidade, preco_medio, origem, observacoes, data_criacao)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (ticker.upper(), tipo_ativo, operacao, quantidade, preco_medio, origem, observacoes, datetime.now().isoformat()))
    conn.commit()
    novo_id = cursor.lastrowid
    conn.close()
    return novo_id


def listar_posicoes(origem='real'):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM posicoes WHERE origem = ? ORDER BY data_criacao DESC", (origem,))
    resultado = cursor.fetchall()
    conn.close()
    return [dict(row) for row in resultado]


def remover_posicao(posicao_id):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM posicoes WHERE id = ?", (posicao_id,))
    conn.commit()
    conn.close()


def limpar_simulacoes():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM posicoes WHERE origem = 'simulada'")
    conn.commit()
    conn.close()


# ---------- Módulo 1: Derivativos (Opções) ----------

def criar_tabela_opcoes():
    conn = conectar()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS opcoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL,
            ativo_base TEXT NOT NULL,
            tipo_opcao TEXT NOT NULL,
            mes INTEGER NOT NULL,
            strike REAL NOT NULL,
            semana TEXT NOT NULL,
            quantidade INTEGER NOT NULL,
            preco_medio REAL,
            origem TEXT NOT NULL DEFAULT 'real',
            data_atualizacao TEXT NOT NULL,
            UNIQUE(ticker, origem)
        )
    """)

    conn.commit()
    conn.close()


def salvar_operacao_opcao(negocio: dict, origem='real'):
    conn = conectar()
    cursor = conn.cursor()

    cursor.execute(
        "SELECT quantidade, preco_medio FROM opcoes WHERE ticker = ? AND origem = ?",
        (negocio["ticker"], origem)
    )
    existente = cursor.fetchone()

    nova_qtd = negocio["quantidade"]
    novo_preco = negocio["preco"]

    if existente:
        qtd_antiga = existente["quantidade"]
        preco_antigo = existente["preco_medio"] or 0

        qtd_total = qtd_antiga + nova_qtd

        volume_antigo = abs(qtd_antiga) * preco_antigo
        volume_novo = abs(nova_qtd) * novo_preco
        volume_total = abs(qtd_antiga) + abs(nova_qtd)
        preco_medio_final = round((volume_antigo + volume_novo) / volume_total, 4) if volume_total else 0

        cursor.execute("""
            UPDATE opcoes
            SET quantidade = ?, preco_medio = ?, data_atualizacao = ?
            WHERE ticker = ? AND origem = ?
        """, (qtd_total, preco_medio_final, datetime.now().isoformat(), negocio["ticker"], origem))
    else:
        cursor.execute("""
            INSERT INTO opcoes (ticker, ativo_base, tipo_opcao, mes, strike, semana,
                                 quantidade, preco_medio, origem, data_atualizacao)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            negocio["ticker"], negocio["ativo_base"], negocio["tipo_opcao"], negocio["mes"],
            negocio["strike"], negocio["semana"], nova_qtd, novo_preco, origem, datetime.now().isoformat()
        ))

    conn.commit()
    conn.close()


def ajustar_quantidade_opcao(ticker: str, quantidade_delta: int, info_ticker: dict, origem: str = 'real'):
    conn = conectar()
    cursor = conn.cursor()

    cursor.execute(
        "SELECT quantidade FROM opcoes WHERE ticker = ? AND origem = ?",
        (ticker, origem)
    )
    existente = cursor.fetchone()

    if existente:
        nova_qtd = existente["quantidade"] + quantidade_delta
        cursor.execute("""
            UPDATE opcoes SET quantidade = ?, data_atualizacao = ?
            WHERE ticker = ? AND origem = ?
        """, (nova_qtd, datetime.now().isoformat(), ticker, origem))
    else:
        cursor.execute("""
            INSERT INTO opcoes (ticker, ativo_base, tipo_opcao, mes, strike, semana,
                                 quantidade, preco_medio, origem, data_atualizacao)
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
        """, (
            ticker, info_ticker["ativo_base"], info_ticker["tipo_opcao"], info_ticker["mes"],
            info_ticker["strike"], info_ticker["semana"], quantidade_delta, origem, datetime.now().isoformat()
        ))

    conn.commit()
    conn.close()


def ajustar_quantidade_simulada(ticker: str, quantidade_delta: int, info_ticker: dict):
    ajustar_quantidade_opcao(ticker, quantidade_delta, info_ticker, origem='simulada')


def definir_quantidade_opcao(ticker: str, nova_quantidade: int, origem: str = 'real'):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE opcoes SET quantidade = ?, data_atualizacao = ?
        WHERE ticker = ? AND origem = ?
    """, (nova_quantidade, datetime.now().isoformat(), ticker, origem))
    conn.commit()
    conn.close()


def definir_quantidade_simulada(ticker: str, nova_quantidade: int):
    definir_quantidade_opcao(ticker, nova_quantidade, origem='simulada')


def listar_opcoes(origem='real', tipo_opcao=None):
    conn = conectar()
    cursor = conn.cursor()

    if tipo_opcao:
        cursor.execute(
            "SELECT * FROM opcoes WHERE origem = ? AND tipo_opcao = ? AND quantidade != 0 ORDER BY ticker",
            (origem, tipo_opcao)
        )
    else:
        cursor.execute(
            "SELECT * FROM opcoes WHERE origem = ? AND quantidade != 0 ORDER BY ticker",
            (origem,)
        )

    resultado = cursor.fetchall()
    conn.close()
    return [dict(row) for row in resultado]


def remover_opcao(ticker: str, origem='real'):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM opcoes WHERE ticker = ? AND origem = ?", (ticker, origem))
    conn.commit()
    conn.close()


# ---------- Controle de notas já importadas ----------

def criar_tabela_notas_importadas():
    conn = conectar()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notas_importadas (
            numero_nota TEXT PRIMARY KEY,
            data_pregao TEXT,
            data_importacao TEXT NOT NULL
        )
    """)

    conn.commit()
    conn.close()


def nota_ja_importada(numero_nota: str) -> bool:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM notas_importadas WHERE numero_nota = ?", (numero_nota,))
    resultado = cursor.fetchone()
    conn.close()
    return resultado is not None


def registrar_nota_importada(numero_nota: str, data_pregao: str = None):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO notas_importadas (numero_nota, data_pregao, data_importacao)
        VALUES (?, ?, ?)
    """, (numero_nota, data_pregao, datetime.now().isoformat()))
    conn.commit()
    conn.close()


# ---------- Simulação de opções ----------

def existe_posicao_simulada() -> bool:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) as c FROM opcoes WHERE origem = 'simulada'")
    total = cursor.fetchone()["c"]
    conn.close()
    return total > 0


def copiar_posicao_real_para_simulada():
    conn = conectar()
    cursor = conn.cursor()

    cursor.execute("DELETE FROM opcoes WHERE origem = 'simulada'")

    cursor.execute("SELECT * FROM opcoes WHERE origem = 'real'")
    reais = cursor.fetchall()

    for r in reais:
        cursor.execute("""
            INSERT INTO opcoes (ticker, ativo_base, tipo_opcao, mes, strike, semana,
                                 quantidade, preco_medio, origem, data_atualizacao)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'simulada', ?)
        """, (
            r["ticker"], r["ativo_base"], r["tipo_opcao"], r["mes"], r["strike"], r["semana"],
            r["quantidade"], r["preco_medio"], datetime.now().isoformat()
        ))

    conn.commit()
    conn.close()


# ---------- Cadastro: Classes de ativo ----------

def criar_tabela_classes():
    conn = conectar()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS classes_ativo (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL UNIQUE
        )
    """)

    conn.commit()

    cursor.execute("SELECT COUNT(*) as c FROM classes_ativo")
    if cursor.fetchone()["c"] == 0:
        for nome in CLASSES_PADRAO:
            cursor.execute("INSERT INTO classes_ativo (nome) VALUES (?)", (nome,))
        conn.commit()

    conn.close()


def listar_classes():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM classes_ativo ORDER BY nome")
    resultado = cursor.fetchall()
    conn.close()
    return [dict(row) for row in resultado]


def adicionar_classe(nome: str):
    conn = conectar()
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT INTO classes_ativo (nome) VALUES (?)", (nome.strip(),))
        conn.commit()
    except sqlite3.IntegrityError:
        raise ValueError(f"A classe '{nome}' já existe.")
    finally:
        conn.close()


def remover_classe(classe_id: int):
    conn = conectar()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) as c FROM ativos_cadastrados WHERE classe_id = ?", (classe_id,))
    em_uso = cursor.fetchone()["c"]

    if em_uso > 0:
        conn.close()
        raise ValueError(
            f"Não é possível remover: existem {em_uso} ativo(s) cadastrado(s) nessa classe."
        )

    cursor.execute("DELETE FROM classes_ativo WHERE id = ?", (classe_id,))
    conn.commit()
    conn.close()


# ---------- Cadastro: Ativos (Ações/FIIs/ETFs) ----------

def criar_tabela_ativos_cadastrados():
    conn = conectar()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ativos_cadastrados (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL UNIQUE,
            classe_id INTEGER NOT NULL,
            data_cadastro TEXT NOT NULL,
            percentual_recomendado REAL NOT NULL DEFAULT 0,
            FOREIGN KEY (classe_id) REFERENCES classes_ativo(id)
        )
    """)

    conn.commit()
    conn.close()


def migrar_ativos_cadastrados():
    conn = conectar()
    cursor = conn.cursor()
    try:
        cursor.execute("ALTER TABLE ativos_cadastrados ADD COLUMN percentual_recomendado REAL NOT NULL DEFAULT 0")
        conn.commit()
    except sqlite3.OperationalError:
        pass
    conn.close()


def cadastrar_ativo(ticker: str, classe_id: int):
    conn = conectar()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO ativos_cadastrados (ticker, classe_id, data_cadastro)
            VALUES (?, ?, ?)
        """, (ticker.strip().upper(), classe_id, datetime.now().isoformat()))
        conn.commit()
    except sqlite3.IntegrityError:
        raise ValueError(f"O ativo '{ticker}' já está cadastrado.")
    finally:
        conn.close()


def listar_ativos_cadastrados():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT a.id, a.ticker, a.data_cadastro, a.percentual_recomendado,
               c.nome as classe_nome, c.id as classe_id
        FROM ativos_cadastrados a
        JOIN classes_ativo c ON a.classe_id = c.id
        ORDER BY a.ticker
    """)
    resultado = cursor.fetchall()
    conn.close()
    return [dict(row) for row in resultado]


def remover_ativo_cadastrado(ativo_id: int):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM ativos_cadastrados WHERE id = ?", (ativo_id,))
    conn.commit()
    conn.close()


def atualizar_percentual_recomendado(ativo_id: int, percentual: float):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE ativos_cadastrados SET percentual_recomendado = ? WHERE id = ?",
        (percentual, ativo_id)
    )
    conn.commit()
    conn.close()


# ---------- Meus Ativos: lotes de compra/venda ----------

def criar_tabela_lotes():
    conn = conectar()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS lotes_ativos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL,
            operacao TEXT NOT NULL,
            data_compra TEXT NOT NULL,
            preco REAL NOT NULL,
            quantidade INTEGER NOT NULL,
            data_registro TEXT NOT NULL
        )
    """)

    conn.commit()
    conn.close()


def adicionar_lote(ticker: str, operacao: str, data_compra: str, preco: float, quantidade: int):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO lotes_ativos (ticker, operacao, data_compra, preco, quantidade, data_registro)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (ticker.upper(), operacao, data_compra, preco, quantidade, datetime.now().isoformat()))
    conn.commit()
    novo_id = cursor.lastrowid
    conn.close()
    return novo_id


def listar_lotes(ticker: str):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM lotes_ativos WHERE ticker = ? ORDER BY data_compra ASC, id ASC
    """, (ticker.upper(),))
    resultado = cursor.fetchall()
    conn.close()
    return [dict(row) for row in resultado]


def remover_lote(lote_id: int):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM lotes_ativos WHERE id = ?", (lote_id,))
    conn.commit()
    conn.close()


def atualizar_lote(lote_id: int, preco: float = None, quantidade: int = None):
    campos = []
    valores = []

    if preco is not None:
        campos.append("preco = ?")
        valores.append(preco)
    if quantidade is not None:
        campos.append("quantidade = ?")
        valores.append(quantidade)

    if not campos:
        return

    valores.append(lote_id)

    conn = conectar()
    cursor = conn.cursor()
    cursor.execute(f"UPDATE lotes_ativos SET {', '.join(campos)} WHERE id = ?", valores)
    conn.commit()
    conn.close()


def calcular_posicao_ativo(ticker: str) -> dict:
    lotes = listar_lotes(ticker)

    quantidade = 0
    preco_medio = 0.0

    for lote in lotes:
        if lote["operacao"] == "Compra":
            nova_quantidade = quantidade + lote["quantidade"]
            preco_medio = (
                (quantidade * preco_medio) + (lote["quantidade"] * lote["preco"])
            ) / nova_quantidade if nova_quantidade > 0 else 0
            quantidade = nova_quantidade
        else:
            quantidade -= lote["quantidade"]
            if quantidade <= 0:
                quantidade = 0
                preco_medio = 0.0

    return {
        "ticker": ticker,
        "quantidade_total": quantidade,
        "preco_medio": round(preco_medio, 4),
        "valor_investido": round(quantidade * preco_medio, 2),
    }


def _calcular_recomendacao_por_lotes(ticker: str, preco_atual: float, margem: float) -> dict:
    lotes = [l for l in listar_lotes(ticker) if l["operacao"] == "Compra"]

    if not lotes or preco_atual is None:
        return {"recomendacao": "—", "quantidade_sugerida": None}

    quantidade_venda = 0
    tem_lote_favoravel_compra = False

    for lote in lotes:
        preco_lote = lote["preco"]
        if not preco_lote:
            continue

        diferenca = ((preco_atual - preco_lote) / preco_lote) * 100

        if diferenca >= margem:
            quantidade_venda += lote["quantidade"]
        elif diferenca <= -margem:
            tem_lote_favoravel_compra = True

    if quantidade_venda > 0:
        return {"recomendacao": "🔴 Favorável à Venda", "quantidade_sugerida": quantidade_venda}

    if tem_lote_favoravel_compra:
        return {"recomendacao": "🟢 Favorável à Compra", "quantidade_sugerida": None}

    return {"recomendacao": "⚪ Neutro", "quantidade_sugerida": None}


# ---------- Configurações do app ----------

def criar_tabela_configuracoes():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS configuracoes (
            chave TEXT PRIMARY KEY,
            valor TEXT
        )
    """)
    conn.commit()
    conn.close()


def obter_configuracao(chave: str, padrao: str = None):
    criar_tabela_configuracoes()
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT valor FROM configuracoes WHERE chave = ?", (chave,))
    resultado = cursor.fetchone()
    conn.close()
    return resultado["valor"] if resultado else padrao


def salvar_configuracao(chave: str, valor: str):
    criar_tabela_configuracoes()
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO configuracoes (chave, valor) VALUES (?, ?)
        ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor
    """, (chave, valor))
    conn.commit()
    conn.close()


# ---------- Sazonalidade FII ----------

def criar_tabela_fii_periodos():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS fii_periodos (
            ticker TEXT PRIMARY KEY,
            melhor_dia_compra INTEGER,
            periodo_compra_inicio INTEGER,
            periodo_compra_fim INTEGER,
            periodo_venda_inicio INTEGER,
            periodo_venda_fim INTEGER
        )
    """)
    conn.commit()
    conn.close()


def salvar_periodo_fii(ticker: str, melhor_dia_compra: int = None,
                        periodo_compra_inicio: int = None, periodo_compra_fim: int = None,
                        periodo_venda_inicio: int = None, periodo_venda_fim: int = None):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO fii_periodos (ticker, melhor_dia_compra, periodo_compra_inicio,
                                   periodo_compra_fim, periodo_venda_inicio, periodo_venda_fim)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(ticker) DO UPDATE SET
            melhor_dia_compra = excluded.melhor_dia_compra,
            periodo_compra_inicio = excluded.periodo_compra_inicio,
            periodo_compra_fim = excluded.periodo_compra_fim,
            periodo_venda_inicio = excluded.periodo_venda_inicio,
            periodo_venda_fim = excluded.periodo_venda_fim
    """, (ticker.upper(), melhor_dia_compra, periodo_compra_inicio, periodo_compra_fim,
          periodo_venda_inicio, periodo_venda_fim))
    conn.commit()
    conn.close()


def obter_periodo_fii(ticker: str) -> dict | None:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM fii_periodos WHERE ticker = ?", (ticker.upper(),))
    resultado = cursor.fetchone()
    conn.close()
    return dict(resultado) if resultado else None


def _dia_esta_no_intervalo(dia_hoje: int, inicio: int, fim: int) -> bool:
    if inicio is None or fim is None:
        return False
    if inicio <= fim:
        return inicio <= dia_hoje <= fim
    # intervalo cruza a virada do mês (ex: do dia 28 ao dia 5)
    return dia_hoje >= inicio or dia_hoje <= fim


def calcular_status_periodo_fii(ticker: str) -> dict:
    """
    Compara o dia de hoje com os períodos sazonais cadastrados para o FII
    (recorrente todo mês, baseado no dia do mês). Retorna um texto de status
    e uma tag de cor para a interface.
    """
    config = obter_periodo_fii(ticker)
    if not config:
        return {"status": "—", "tag": ""}

    dia_hoje = datetime.now().day

    eh_melhor_dia = config["melhor_dia_compra"] is not None and dia_hoje == config["melhor_dia_compra"]
    dentro_compra = _dia_esta_no_intervalo(dia_hoje, config["periodo_compra_inicio"], config["periodo_compra_fim"])
    dentro_venda = _dia_esta_no_intervalo(dia_hoje, config["periodo_venda_inicio"], config["periodo_venda_fim"])

    if eh_melhor_dia:
        return {"status": "⭐ Melhor dia de compra é hoje!", "tag": "favoravel_compra"}
    if dentro_compra:
        return {"status": "🟢 Período de Compra", "tag": "favoravel_compra"}
    if dentro_venda:
        return {"status": "🔴 Período de Venda", "tag": "favoravel_venda"}
    if any([config["melhor_dia_compra"], config["periodo_compra_inicio"], config["periodo_venda_inicio"]]):
        return {"status": "⚪ Fora dos períodos", "tag": ""}
    return {"status": "—", "tag": ""}


# ---------- Dashboard ----------

def calcular_resumo_carteira(cotacoes: dict = None, margem_recomendacao: float = None) -> dict:
    cotacoes = cotacoes or {}
    margem = margem_recomendacao if margem_recomendacao is not None else MARGEM_RECOMENDACAO_PADRAO

    ativos = listar_ativos_cadastrados()

    linhas = []
    for ativo in ativos:
        posicao = calcular_posicao_ativo(ativo["ticker"])
        preco_mercado = cotacoes.get(ativo["ticker"])
        preco_para_valor = preco_mercado if preco_mercado is not None else posicao["preco_medio"]
        valor_atual = round(posicao["quantidade_total"] * preco_para_valor, 2)

        rec = _calcular_recomendacao_por_lotes(ativo["ticker"], preco_mercado, margem)

        if ativo["classe_nome"] == "FII":
            periodo = calcular_status_periodo_fii(ativo["ticker"])
        else:
            periodo = {"status": "—", "tag": ""}

        linhas.append({
            "ticker": ativo["ticker"],
            "ativo_id": ativo["id"],
            "classe": ativo["classe_nome"],
            "quantidade_total": posicao["quantidade_total"],
            "preco_medio": posicao["preco_medio"],
            "preco_mercado": preco_mercado,
            "recomendacao": rec["recomendacao"],
            "quantidade_sugerida": rec["quantidade_sugerida"],
            "status_periodo_fii": periodo["status"],
            "tag_periodo_fii": periodo["tag"],
            "valor_investido": posicao["valor_investido"],
            "valor_atual": valor_atual,
            "percentual_recomendado": ativo["percentual_recomendado"] or 0,
        })

    total_geral = sum(l["valor_atual"] for l in linhas)

    totais_por_classe = {}
    for l in linhas:
        totais_por_classe[l["classe"]] = totais_por_classe.get(l["classe"], 0) + l["valor_atual"]

    for l in linhas:
        total_classe = totais_por_classe.get(l["classe"], 0)

        l["percentual_patrimonio"] = round((l["valor_atual"] / total_geral) * 100, 2) if total_geral else 0.0
        l["percentual_classe"] = round((l["valor_atual"] / total_classe) * 100, 2) if total_classe else 0.0

        pct_rec = (l["percentual_recomendado"] or 0) / 100
        if pct_rec >= 1:
            l["aporte_necessario"] = None
        else:
            aporte = ((pct_rec * total_classe) - l["valor_atual"]) / (1 - pct_rec)
            l["aporte_necessario"] = round(aporte, 2)

    return {
        "linhas": linhas,
        "total_geral": round(total_geral, 2),
        "totais_por_classe": {k: round(v, 2) for k, v in totais_por_classe.items()},
    }


# ---------- Simulação Monetária ----------

def definir_preco_simulado(ticker: str, preco: float):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE opcoes SET preco_medio = ?, data_atualizacao = ?
        WHERE ticker = ? AND origem = 'simulada'
    """, (preco, datetime.now().isoformat(), ticker))
    conn.commit()
    conn.close()


def calcular_resultado_financeiro_simulado() -> dict:
    opcoes = listar_opcoes(origem='simulada')

    total_comprado = 0.0
    total_vendido = 0.0
    sem_preco = []

    for op in opcoes:
        preco = op["preco_medio"]
        if preco is None:
            sem_preco.append(op["ticker"])
            continue

        if op["quantidade"] > 0:
            total_comprado += op["quantidade"] * preco
        elif op["quantidade"] < 0:
            total_vendido += abs(op["quantidade"]) * preco

    return {
        "total_comprado": round(total_comprado, 2),
        "total_vendido": round(total_vendido, 2),
        "resultado_liquido": round(total_vendido - total_comprado, 2),
        "sem_preco": sem_preco,
    }