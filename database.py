import calendar
import os
import re
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

# CARTEIRA_DB (testes): usa uma cópia do banco desde o import, em qualquer script
DB_PATH = Path(os.environ["CARTEIRA_DB"]) if os.environ.get("CARTEIRA_DB") else Path(__file__).parent / "carteira.db"

CLASSES_PADRAO = ["Ação", "FII", "ETF", "BDR", "Renda Fixa", "Outro"]
MARGEM_RECOMENDACAO_PADRAO = 5.0
SEGMENTOS_FII = ["Papel", "Tijolo", "FOF", "Híbrido", "Desenvolvimento"]

CLASSES_ACAO = [
    "Alimentos e Bebidas",
    "Automotivo/Autopeças",
    "Bancos",
    "Construção Civil",
    "Cosméticos/Higiene Pessoal",
    "E-commerce/Internet",
    "ETF - Renda Fixa",
    "ETF - Renda Variável",
    "Educação",
    "Energia Elétrica",
    "FII - Fundo Imobiliário",
    "Farmácia/Farmacêutica",
    "Financeiro/Pagamentos",
    "Industrial/Bens de Capital",
    "Locação/Logística/Transporte",
    "Mineração e Siderurgia",
    "Papel e Celulose",
    "Petróleo e Gás",
    "Saneamento",
    "Saúde/Hospitais/Planos",
    "Seguros",
    "Shoppings/Imóveis Comerciais",
    "Tecnologia",
    "Telecomunicações",
    "Varejo",
    "Vestuário/Calçados",
]


def conectar():
    # timeout: com cotações, tarefas e telas usando o banco ao mesmo tempo, espera a vez em vez de falhar com
    # "database is locked". Sem WAL de propósito: arquivos -wal/-shm sincronizam mal pelo OneDrive.
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


# ---------- Módulo 2: Ações / FIIs / ETFs (lotes de compra) ----------

TABELAS_OBSOLETAS = ("posicoes", "proventos_old_v1", "fundamentos_fii",
                     "investing_url_ativo", "cotacao_investing")


def remover_tabelas_obsoletas():
    """Apaga tabelas de versões antigas que o app não usa mais (rode depois do backup)."""
    conn = conectar()
    for tabela in TABELAS_OBSOLETAS:
        conn.execute(f"DROP TABLE IF EXISTS {tabela}")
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
            data_vencimento TEXT,
            UNIQUE(ticker, origem)
        )
    """)
    conn.commit()

    # Migração: bancos criados antes da coluna data_vencimento existir
    try:
        cursor.execute("ALTER TABLE opcoes ADD COLUMN data_vencimento TEXT")
        conn.commit()
    except sqlite3.OperationalError:
        pass

    conn.close()


def _vencimento_no_mes(cursor, ano: int, mes: int, semana: str) -> date | None:
    """
    Data de vencimento da semana (W1..W5) no mês: usa a data oficial buscada no Planejamento
    (já considera feriados) quando existir; senão, a N-ésima sexta-feira do mês.
    """
    semana_w = f"W{str(semana).replace('W', '')}"
    try:
        cursor.execute(
            "SELECT data_iso FROM planejamento_vencimentos WHERE data_iso LIKE ? AND semana = ? "
            "ORDER BY data_iso LIMIT 1",
            (f"{ano:04d}-{mes:02d}%", semana_w)
        )
        linha = cursor.fetchone()
        if linha:
            return date.fromisoformat(linha["data_iso"])
    except sqlite3.OperationalError:
        pass  # tabela do Planejamento ainda não criada

    n = int(semana_w[1:])
    sextas = [d for d in range(1, calendar.monthrange(ano, mes)[1] + 1) if date(ano, mes, d).weekday() == 4]
    return date(ano, mes, sextas[n - 1]) if n <= len(sextas) else None


def calcular_vencimento_opcao(cursor, mes: int, semana: str, data_referencia: date | None = None) -> str | None:
    """
    O ticker não traz o ano: o vencimento é o primeiro (mês, semana) que cai NO DIA ou DEPOIS
    da data de referência (data do pregão / da inclusão). Retorna 'AAAA-MM-DD'.
    """
    ref = data_referencia or date.today()
    for ano in (ref.year, ref.year + 1):
        venc = _vencimento_no_mes(cursor, ano, int(mes), semana)
        if venc and venc >= ref:
            return venc.isoformat()
    return None


def remover_opcoes_vencidas(origem: str = 'real') -> list[dict]:
    """
    Retira da carteira as opções cujo vencimento já passou (no próprio dia do vencimento ela ainda fica).
    Opções antigas sem data de vencimento recebem uma, estimada a partir da última atualização.
    Retorna as removidas que ainda tinham quantidade (para avisar o usuário).
    Não mexe no Controle Wheel (tabela separada).
    """
    conn = conectar()
    cursor = conn.cursor()

    cursor.execute("SELECT id, mes, semana, data_atualizacao FROM opcoes WHERE data_vencimento IS NULL")
    for r in cursor.fetchall():
        try:
            ref = date.fromisoformat(r["data_atualizacao"][:10])
        except (TypeError, ValueError):
            ref = date.today()
        venc = calcular_vencimento_opcao(cursor, r["mes"], r["semana"], ref)
        if venc:
            cursor.execute("UPDATE opcoes SET data_vencimento = ? WHERE id = ?", (venc, r["id"]))

    hoje = date.today().isoformat()
    cursor.execute(
        "SELECT * FROM opcoes WHERE origem = ? AND data_vencimento IS NOT NULL AND data_vencimento < ?",
        (origem, hoje)
    )
    vencidas = [dict(r) for r in cursor.fetchall()]
    cursor.execute(
        "DELETE FROM opcoes WHERE origem = ? AND data_vencimento IS NOT NULL AND data_vencimento < ?",
        (origem, hoje)
    )
    conn.commit()
    conn.close()
    return [v for v in vencidas if v["quantidade"] != 0]


def _apagar_opcao_zerada(cursor, ticker: str, origem: str):
    """Posição zerada sai da tabela -- assim um novo lançamento não herda o preço médio antigo."""
    cursor.execute("DELETE FROM opcoes WHERE ticker = ? AND origem = ? AND quantidade = 0", (ticker, origem))


def limpar_opcoes_zeradas() -> int:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM opcoes WHERE quantidade = 0")
    apagadas = cursor.rowcount
    conn.commit()
    conn.close()
    return apagadas


def salvar_operacao_opcao(negocio: dict, origem='real', data_referencia: date | None = None):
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
            SET quantidade = ?, preco_medio = ?, data_atualizacao = ?,
                data_vencimento = COALESCE(data_vencimento, ?)
            WHERE ticker = ? AND origem = ?
        """, (qtd_total, preco_medio_final, datetime.now().isoformat(),
              calcular_vencimento_opcao(cursor, negocio["mes"], negocio["semana"], data_referencia),
              negocio["ticker"], origem))
    else:
        cursor.execute("""
            INSERT INTO opcoes (ticker, ativo_base, tipo_opcao, mes, strike, semana,
                                 quantidade, preco_medio, origem, data_atualizacao, data_vencimento)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            negocio["ticker"], negocio["ativo_base"], negocio["tipo_opcao"], negocio["mes"],
            negocio["strike"], negocio["semana"], nova_qtd, novo_preco, origem, datetime.now().isoformat(),
            calcular_vencimento_opcao(cursor, negocio["mes"], negocio["semana"], data_referencia)
        ))

    _apagar_opcao_zerada(cursor, negocio["ticker"], origem)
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
                                 quantidade, preco_medio, origem, data_atualizacao, data_vencimento)
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?)
        """, (
            ticker, info_ticker["ativo_base"], info_ticker["tipo_opcao"], info_ticker["mes"],
            info_ticker["strike"], info_ticker["semana"], quantidade_delta, origem, datetime.now().isoformat(),
            calcular_vencimento_opcao(cursor, info_ticker["mes"], info_ticker["semana"])
        ))

    _apagar_opcao_zerada(cursor, ticker, origem)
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
    _apagar_opcao_zerada(cursor, ticker, origem)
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
    # Migração: notas prévias (sem número) são registradas pela "impressão digital" das operações
    #   tipo: 'definitiva' ou 'previa'; operacoes: negócios da nota (para casar prévia x definitiva);
    #   substituida_por: número da nota definitiva que corrigiu o saldo desta prévia
    colunas = {r["name"] for r in cursor.execute("PRAGMA table_info(notas_importadas)").fetchall()}
    for coluna, tipo in (("tipo", "TEXT DEFAULT 'definitiva'"), ("operacoes", "TEXT"),
                         ("substituida_por", "TEXT")):
        if coluna not in colunas:
            cursor.execute(f"ALTER TABLE notas_importadas ADD COLUMN {coluna} {tipo}")

    conn.commit()
    conn.close()


def listar_previas_pendentes() -> list[dict]:
    """Prévias registradas cujo saldo ainda não foi corrigido por uma nota definitiva."""
    import json
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM notas_importadas WHERE tipo = 'previa' AND substituida_por IS NULL
        ORDER BY data_importacao
    """)
    resultado = []
    for r in cursor.fetchall():
        d = dict(r)
        d["operacoes"] = json.loads(d["operacoes"] or "[]")
        resultado.append(d)
    conn.close()
    return resultado


def listar_saldo_previas_antigas() -> list[dict]:
    """
    Lançamentos de saldo de prévias importadas ANTES do registro por impressão digital
    (sem referência): não dá para casá-los automaticamente com a nota definitiva.
    """
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM saldo_movimentacoes
        WHERE origem = 'nota' AND referencia IS NULL AND descricao LIKE 'Nota de corretagem (prévia)%'
        ORDER BY data, id
    """)
    resultado = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return resultado


def marcar_previas_substituidas(chaves: list[str], numero_definitiva: str):
    conn = conectar()
    cursor = conn.cursor()
    for chave in chaves:
        cursor.execute("UPDATE notas_importadas SET substituida_por = ? WHERE numero_nota = ?",
                       (numero_definitiva, chave))
    conn.commit()
    conn.close()


def obter_valor_saldo_por_referencia(referencia: str) -> float | None:
    conn = conectar()
    r = conn.execute("SELECT SUM(valor) AS v FROM saldo_movimentacoes WHERE referencia = ?", (referencia,)).fetchone()
    conn.close()
    return r["v"]


def nota_ja_importada(numero_nota: str) -> bool:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM notas_importadas WHERE numero_nota = ?", (numero_nota,))
    resultado = cursor.fetchone()
    conn.close()
    return resultado is not None


def registrar_nota_importada(numero_nota: str, data_pregao: str = None, tipo: str = "definitiva",
                             operacoes: list[str] | None = None):
    import json
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO notas_importadas (numero_nota, data_pregao, data_importacao, tipo, operacoes)
        VALUES (?, ?, ?, ?, ?)
    """, (numero_nota, data_pregao, datetime.now().isoformat(), tipo,
          json.dumps(operacoes) if operacoes is not None else None))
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
                                 quantidade, preco_medio, origem, data_atualizacao, data_vencimento)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'simulada', ?, ?)
        """, (
            r["ticker"], r["ativo_base"], r["tipo_opcao"], r["mes"], r["strike"], r["semana"],
            r["quantidade"], r["preco_medio"], datetime.now().isoformat(), r["data_vencimento"]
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


def migrar_classes_padrao():
    conn = conectar()
    cursor = conn.cursor()
    for nome in CLASSES_PADRAO:
        cursor.execute("INSERT OR IGNORE INTO classes_ativo (nome) VALUES (?)", (nome,))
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


# ---------- Cadastro: Ativos (Ações/FIIs/ETFs/Renda Fixa) ----------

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
    # Já entra marcado como margem para opções se estiver na lista importada (vale para todo
    # cadastro: aba Cadastro, nota de corretagem, exercício no Wheel). Dá para desmarcar depois.
    if ativo_na_lista_margem(ticker):
        salvar_margem_opcoes_ativo(ticker, True)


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


# ---------- Investimento no Exterior (flag por ativo) ----------

def criar_tabela_exterior():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ativo_exterior (
            ticker TEXT PRIMARY KEY,
            exterior INTEGER NOT NULL DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()


def salvar_exterior_ativo(ticker: str, exterior: bool):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO ativo_exterior (ticker, exterior) VALUES (?, ?)
        ON CONFLICT(ticker) DO UPDATE SET exterior = excluded.exterior
    """, (ticker.upper(), 1 if exterior else 0))
    conn.commit()
    conn.close()


def obter_exterior_ativo(ticker: str) -> bool:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT exterior FROM ativo_exterior WHERE ticker = ?", (ticker.upper(),))
    resultado = cursor.fetchone()
    conn.close()
    return bool(resultado["exterior"]) if resultado else False


def obter_todos_exterior() -> dict:
    """Retorna {ticker: True/False} para todos os ativos com a flag já definida."""
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT ticker, exterior FROM ativo_exterior")
    resultado = cursor.fetchall()
    conn.close()
    return {row["ticker"]: bool(row["exterior"]) for row in resultado}


# ---------- Margem Para Opções (flag por ativo -- exclusiva com Exterior) ----------

def criar_tabela_margem_opcoes():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ativo_margem_opcoes (
            ticker TEXT PRIMARY KEY,
            margem_opcoes INTEGER NOT NULL DEFAULT 0
        )
    """)
    # Lista de ativos aceitos como garantia (planilha importada no Explorar Ativos)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS lista_margem_opcoes (
            ticker TEXT PRIMARY KEY,
            nome TEXT,
            isin TEXT
        )
    """)
    for (ticker,) in cursor.execute("SELECT ticker FROM lista_margem_opcoes WHERE ticker LIKE '%ETF__'").fetchall():
        cursor.execute("UPDATE OR IGNORE lista_margem_opcoes SET ticker = ? WHERE ticker = ?",
                       (normalizar_ticker_b3(ticker), ticker))
    conn.commit()
    conn.close()
    corrigir_tipos_catalogo()


def corrigir_tipos_catalogo() -> list[str]:
    """
    ETFs que entraram no catálogo como FII (importação antiga da lista de margem): a IA não podia dar
    setor de ETF a um "FII" e eles ficavam sem classificação. Corrige pelo nome curto da B3 que está na
    lista de margem -- só onde o setor ainda é o genérico e a IA não decidiu nada. Retorna os corrigidos.
    """
    import lista_margem
    from fundamentus import SETOR_FII_GENERICO
    conn = conectar()
    try:
        linhas = conn.execute("""
            SELECT c.ticker, m.nome, m.isin FROM catalogo_ativos c JOIN lista_margem_opcoes m ON m.ticker = c.ticker
            WHERE c.tipo = 'FII' AND (c.setor IS NULL OR c.setor IN ('', 'Outros', ?))
              AND (c.setor_ia IS NULL OR c.setor_ia = '')""", (SETOR_FII_GENERICO,)).fetchall()
    except sqlite3.OperationalError:  # catálogo ainda sem as colunas da IA (criado logo em seguida)
        conn.close()
        return []
    corrigidos = []
    for ticker, nome, isin in linhas:
        tipo, setor = lista_margem.tipo_e_setor(ticker, nome, isin)
        if tipo == "ETF":
            conn.execute("UPDATE catalogo_ativos SET tipo = 'ETF', setor = ? WHERE ticker = ?", (setor, ticker))
            corrigidos.append(ticker)
    conn.commit()
    conn.close()
    return corrigidos


CHAVE_LISTA_MARGEM_DATA = "lista_margem_importada_em"


def importar_lista_margem(itens: list[tuple]) -> dict:
    """
    Substitui a lista de ativos aceitos como margem [(ticker, nome, isin)] -- a planilha nova é a
    lista vigente. Retorna {"total", "entraram": [...], "sairam": [...]}.
    """
    conn = conectar()
    antes = {r[0] for r in conn.execute("SELECT ticker FROM lista_margem_opcoes")}
    novos = {t for t, _, _ in itens}
    conn.execute("DELETE FROM lista_margem_opcoes")
    conn.executemany("INSERT OR REPLACE INTO lista_margem_opcoes (ticker, nome, isin) VALUES (?, ?, ?)", itens)
    conn.commit()
    conn.close()
    salvar_configuracao(CHAVE_LISTA_MARGEM_DATA, datetime.now().isoformat(timespec="seconds"))
    return {"total": len(novos), "entraram": sorted(novos - antes), "sairam": sorted(antes - novos)}


def tickers_lista_margem() -> set:
    conn = conectar()
    tickers = {r[0] for r in conn.execute("SELECT ticker FROM lista_margem_opcoes")}
    conn.close()
    return tickers


def ativo_na_lista_margem(ticker: str) -> bool:
    conn = conectar()
    r = conn.execute("SELECT 1 FROM lista_margem_opcoes WHERE ticker = ?", (ticker.strip().upper(),)).fetchone()
    conn.close()
    return r is not None


def info_lista_margem() -> tuple[int, str | None]:
    """(quantidade de ativos na lista, data/hora ISO da importação)."""
    conn = conectar()
    n = conn.execute("SELECT COUNT(*) FROM lista_margem_opcoes").fetchone()[0]
    conn.close()
    return n, obter_configuracao(CHAVE_LISTA_MARGEM_DATA)


def divergencias_margem_cadastrados() -> dict:
    """
    Ativos cadastrados cuja marcação de margem difere da lista:
    {"marcar": [na lista e não marcados], "desmarcar": [marcados e fora da lista]}.
    Internacionais ficam de fora (Exterior e Margem são exclusivos). Lista vazia = nada a fazer.
    """
    lista = tickers_lista_margem()
    if not lista:
        return {"marcar": [], "desmarcar": []}
    marcados = obter_todos_margem_opcoes()
    exterior = obter_todos_exterior()
    cadastrados = [a["ticker"] for a in listar_ativos_cadastrados() if not exterior.get(a["ticker"])]
    return {"marcar": sorted(t for t in cadastrados if t in lista and not marcados.get(t)),
            "desmarcar": sorted(t for t in cadastrados if t not in lista and marcados.get(t))}


def salvar_margem_opcoes_ativo(ticker: str, margem_opcoes: bool):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO ativo_margem_opcoes (ticker, margem_opcoes) VALUES (?, ?)
        ON CONFLICT(ticker) DO UPDATE SET margem_opcoes = excluded.margem_opcoes
    """, (ticker.upper(), 1 if margem_opcoes else 0))
    conn.commit()
    conn.close()


def obter_margem_opcoes_ativo(ticker: str) -> bool:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT margem_opcoes FROM ativo_margem_opcoes WHERE ticker = ?", (ticker.upper(),))
    resultado = cursor.fetchone()
    conn.close()
    return bool(resultado["margem_opcoes"]) if resultado else False


def obter_todos_margem_opcoes() -> dict:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT ticker, margem_opcoes FROM ativo_margem_opcoes")
    resultado = cursor.fetchall()
    conn.close()
    return {row["ticker"]: bool(row["margem_opcoes"]) for row in resultado}


def obter_classe_exibicao(classe_nome: str, exterior: bool, margem_opcoes: bool = False) -> str:
    """
    Nome de exibição da classe, considerando Exterior e Margem Para Opções
    -- usado para agrupar em Visão Geral e Dashboard sem precisar criar
    classes de verdade duplicadas no Cadastro.

    As duas flags são MUTUAMENTE EXCLUSIVAS (um ativo Internacional não
    serve como margem para opções): se 'exterior' for True, 'margem_opcoes'
    é ignorado.
    """
    if exterior:
        return f"{classe_nome} Internacional"
    if margem_opcoes:
        return f"{classe_nome} (Margem p/ Opções)"
    return classe_nome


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


def atualizar_lote(lote_id: int, preco: float = None, quantidade: int = None, data_compra: str = None):
    campos = []
    valores = []

    if data_compra is not None:
        campos.append("data_compra = ?")
        valores.append(data_compra)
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
    """
    Preço médio e quantidade calculados considerando que as vendas já
    registradas consomem primeiro os lotes de MENOR PREÇO (mesma lógica
    usada na recomendação em _calcular_lotes_restantes_apos_vendas) --
    assim, depois de vender o que foi comprado mais barato, o preço médio
    reflete só os lotes de maior preço que sobraram, em vez de continuar
    misturando o preço do que já foi vendido.
    """
    return _posicao_dos_lotes(ticker, _calcular_lotes_restantes_apos_vendas(ticker))


def _posicao_dos_lotes(ticker: str, lotes_restantes: list[dict]) -> dict:
    quantidade_total = sum(l["quantidade"] for l in lotes_restantes)

    if quantidade_total > 0:
        soma_valor = sum(l["quantidade"] * l["preco"] for l in lotes_restantes)
        preco_medio = soma_valor / quantidade_total
    else:
        preco_medio = 0.0

    return {
        "ticker": ticker,
        "quantidade_total": quantidade_total,
        "preco_medio": round(preco_medio, 4),
        "valor_investido": round(quantidade_total * preco_medio, 2),
    }

def _calcular_lotes_restantes_apos_vendas(ticker: str) -> list[dict]:
    """
    Retorna os lotes de COMPRA ainda "vivos" na carteira, depois de
    consumir as vendas já registradas. As vendas são descontadas primeiro
    dos lotes de MENOR PREÇO (maior ganho) -- que são justamente os que a
    recomendação aponta como favoráveis à venda, então isso reflete o
    comportamento real: quando você segue a recomendação e vende, o
    aplicativo para de recomendar vender de novo o que você já vendeu.
    """
    return _consumir_vendas(listar_lotes(ticker))[0]


def _consumir_vendas(lotes: list[dict]) -> tuple[list[dict], list[dict]]:
    """
    Percorre os lotes em ordem de data: cada venda consome, entre os lotes
    comprados ATÉ a data dela, os de menor preço. Uma compra feita depois da
    venda nunca é "vendida" por ela. No mesmo dia, as compras entram antes.

    Se uma venda tiver mais cotas do que havia na carteira naquela data
    (quase sempre data digitada errada), o que faltou é descontado no fim dos
    lotes que sobraram (menor preço primeiro), para a quantidade final bater, e
    a venda volta em "inconsistentes" para a tela avisar.
    Retorna (lotes de compra restantes, vendas inconsistentes).
    """
    ordem = sorted(lotes, key=lambda l: (l["data_compra"], l["operacao"] != "Compra", l.get("id") or 0))
    vivos: list[dict] = []
    inconsistentes: list[dict] = []
    sem_lastro = 0

    def consumir(quantidade):
        for compra in sorted(vivos, key=lambda c: c["preco"]):
            if quantidade <= 0:
                break
            consumido = min(compra["quantidade"], quantidade)
            compra["quantidade"] -= consumido
            quantidade -= consumido
        return quantidade

    for l in ordem:
        if l["operacao"] == "Compra":
            vivos.append({"preco": l["preco"], "quantidade": l["quantidade"], "data_compra": l["data_compra"]})
            continue
        disponivel = sum(c["quantidade"] for c in vivos)
        faltou = consumir(l["quantidade"])
        if faltou > 0:
            sem_lastro += faltou
            inconsistentes.append({"id": l.get("id"), "data": l["data_compra"], "quantidade": l["quantidade"],
                                   "disponivel": disponivel})

    if sem_lastro:
        consumir(sem_lastro)
    return [c for c in vivos if c["quantidade"] > 0], inconsistentes


def vendas_inconsistentes(ticker: str) -> list[dict]:
    """Vendas com mais cotas do que a carteira tinha na data delas (ver _consumir_vendas)."""
    return _consumir_vendas(listar_lotes(ticker))[1]


def _calcular_recomendacao_por_lotes(ticker: str, preco_atual: float, margem: float, lotes=None) -> dict:
    if lotes is None:
        lotes = _calcular_lotes_restantes_apos_vendas(ticker)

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

def listar_todos_os_lotes() -> list[dict]:
    """
    Lista TODOS os lotes (de todos os ativos cadastrados), do mais recente
    para o mais antigo -- usado na visão cronológica de aportes em Meus Ativos.
    Em caso de empate na data, usa o id (ordem de registro) como desempate.
    """
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT l.*, a.classe_id, c.nome as classe_nome
        FROM lotes_ativos l
        LEFT JOIN ativos_cadastrados a ON l.ticker = a.ticker
        LEFT JOIN classes_ativo c ON a.classe_id = c.id
        ORDER BY l.data_compra DESC, l.id DESC
    """)
    resultado = cursor.fetchall()
    conn.close()
    return [dict(row) for row in resultado]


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


# ---------- Valor Atual Manual (usado para Renda Fixa -- você atualiza direto) ----------

def criar_tabela_valor_manual():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS valor_manual_ativo (
            ticker TEXT PRIMARY KEY,
            valor_atual REAL,
            data_atualizacao TEXT
        )
    """)
    conn.commit()
    conn.close()


def salvar_valor_manual_ativo(ticker: str, valor_atual: float):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO valor_manual_ativo (ticker, valor_atual, data_atualizacao) VALUES (?, ?, ?)
        ON CONFLICT(ticker) DO UPDATE SET valor_atual = excluded.valor_atual,
                                           data_atualizacao = excluded.data_atualizacao
    """, (ticker.upper(), valor_atual, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def obter_valor_manual_ativo(ticker: str) -> dict | None:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM valor_manual_ativo WHERE ticker = ?", (ticker.upper(),))
    resultado = cursor.fetchone()
    conn.close()
    return dict(resultado) if resultado else None


# ---------- Cotação de ativos Internacionais via Investing.com Brasil ----------

# ---------- Dashboard ----------

def obter_texto_fundamentos_acao(ticker: str) -> str:
    """Texto 'P/VP: X | P/L: Y' para exibir no Dashboard, no mesmo espaço onde os FIIs mostram sazonalidade."""
    indicadores = obter_indicadores_acao(ticker)
    if not indicadores:
        return "—"

    partes = []
    p_vp = indicadores.get("p_vp")
    p_l = indicadores.get("p_l")

    if p_vp is not None:
        partes.append(f"P/VP: {p_vp:.2f}".replace(".", ","))
    if p_l is not None:
        partes.append(f"P/L: {p_l:.2f}".replace(".", ","))

    return " | ".join(partes) if partes else "—"


def calcular_resumo_carteira(cotacoes: dict = None, margem_recomendacao: float = None) -> dict:
    cotacoes = cotacoes or {}
    margem = margem_recomendacao if margem_recomendacao is not None else MARGEM_RECOMENDACAO_PADRAO

    ativos = listar_ativos_cadastrados()
    exterior_por_ticker = obter_todos_exterior()
    margem_opcoes_por_ticker = obter_todos_margem_opcoes()
    pvp_por_ticker = obter_todos_pvp()
    margens_garantia = obter_todas_margens_garantia()

    linhas = []
    for ativo in ativos:
        lotes_restantes = _calcular_lotes_restantes_apos_vendas(ativo["ticker"])
        posicao = _posicao_dos_lotes(ativo["ticker"], lotes_restantes)
        exterior = exterior_por_ticker.get(ativo["ticker"], False)

        preco_mercado = cotacoes.get(ativo["ticker"])

        preco_para_valor = preco_mercado if preco_mercado is not None else posicao["preco_medio"]
        valor_atual = round(posicao["quantidade_total"] * preco_para_valor, 2)

        valor_manual = None
        if ativo["classe_nome"] == "Renda Fixa":
            registro_manual = obter_valor_manual_ativo(ativo["ticker"])
            if registro_manual and registro_manual["valor_atual"] is not None:
                valor_manual = registro_manual["valor_atual"]
                valor_atual = valor_manual

        rec = _calcular_recomendacao_por_lotes(ativo["ticker"], preco_mercado, margem, lotes_restantes)

        if ativo["classe_nome"] == "FII":
            periodo = calcular_status_periodo_fii(ativo["ticker"])
        elif ativo["classe_nome"] == "Ação":
            periodo = {"status": obter_texto_fundamentos_acao(ativo["ticker"]), "tag": ""}
        else:
            periodo = {"status": "—", "tag": ""}

        margem_opcoes = margem_opcoes_por_ticker.get(ativo["ticker"], False)
        classe_exibicao = obter_classe_exibicao(ativo["classe_nome"], exterior, margem_opcoes)

        linhas.append({
            "ticker": ativo["ticker"],
            "ativo_id": ativo["id"],
            "classe": ativo["classe_nome"],
            "exterior": exterior,
            "margem_opcoes": margem_opcoes,
            "classe_exibicao": classe_exibicao,
            "quantidade_total": posicao["quantidade_total"],
            "preco_medio": posicao["preco_medio"],
            "preco_mercado": preco_mercado,
            "valor_manual": valor_manual,
            "recomendacao": rec["recomendacao"],
            "quantidade_sugerida": rec["quantidade_sugerida"],
            "p_vp": (pvp_por_ticker.get(ativo["ticker"]) or {}).get("valor") if ativo["classe_nome"] == "FII" else None,
            "p_vp_data": (pvp_por_ticker.get(ativo["ticker"]) or {}).get("data") if ativo["classe_nome"] == "FII" else None,
            "margem_percentual": percentual_margem(ativo["ticker"], ativo["classe_nome"], margens_garantia),
            "margem_valor": (round(valor_atual * percentual_margem(ativo["ticker"], ativo["classe_nome"], margens_garantia), 2)
                             if percentual_margem(ativo["ticker"], ativo["classe_nome"], margens_garantia) is not None else None),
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

    totais_por_classe_exibicao = {}
    for l in linhas:
        chave = l["classe_exibicao"]
        totais_por_classe_exibicao[chave] = totais_por_classe_exibicao.get(chave, 0) + l["valor_atual"]

    percentuais_classe_recomendados = obter_todos_percentuais_classe()

    for l in linhas:
        total_classe_exibicao = totais_por_classe_exibicao.get(l["classe_exibicao"], 0)

        l["percentual_patrimonio"] = round((l["valor_atual"] / total_geral) * 100, 2) if total_geral else 0.0
        l["percentual_classe"] = round((l["valor_atual"] / total_classe_exibicao) * 100, 2) if total_classe_exibicao else 0.0

        pct_rec_ativo = (l["percentual_recomendado"] or 0) / 100
        if pct_rec_ativo >= 1:
            l["aporte_necessario"] = None
            continue

        # Valor-alvo da CLASSE inteira, considerando a % recomendada dela em
        # Visão Geral (mesma lógica de auto-referência usada lá: o aporte
        # necessário pra classe também engorda o patrimônio total).
        pct_classe_rec = percentuais_classe_recomendados.get(l["classe_exibicao"])

        if pct_classe_rec is not None and 0 < pct_classe_rec < 100:
            pct_c = pct_classe_rec / 100
            aporte_classe = ((pct_c * total_geral) - total_classe_exibicao) / (1 - pct_c)
            valor_alvo_classe = total_classe_exibicao + aporte_classe
        else:
            # Sem meta de classe definida em Visão Geral -- usa o valor
            # atual da classe como base (comportamento antigo, sem quebrar
            # quem ainda não configurou a % da classe).
            valor_alvo_classe = total_classe_exibicao

        valor_alvo_ativo = pct_rec_ativo * valor_alvo_classe
        l["aporte_necessario"] = round(valor_alvo_ativo - l["valor_atual"], 2)

    return {
        "linhas": linhas,
        "total_geral": round(total_geral, 2),
        "totais_por_classe": {k: round(v, 2) for k, v in totais_por_classe.items()},
        "totais_por_classe_exibicao": {k: round(v, 2) for k, v in totais_por_classe_exibicao.items()},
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
    return dia_hoje >= inicio or dia_hoje <= fim


def calcular_status_periodo_fii(ticker: str) -> dict:
    config = obter_periodo_fii(ticker)

    tem_dados = config and any([
        config.get("melhor_dia_compra"),
        config.get("periodo_compra_inicio"),
        config.get("periodo_venda_inicio"),
    ])

    if not tem_dados:
        return {
            "status": "🟢 Provável período de compra (Data Com ainda não divulgada)",
            "tag": "favoravel_compra",
        }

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

    return {"status": "⚪ Fora dos períodos", "tag": ""}


# ---------- Comparação: P/VP (FIIs) ----------

# O simulador da B3 não aceita FIIs na aba Garantias: margem estimada fixa (estimativa do usuário).
MARGEM_FII_ESTIMADA = 0.75


def percentual_margem(ticker: str, classe: str | None, margens: dict) -> float | None:
    """Parte do valor do ativo que conta como margem: FII = 75% fixo; outros = o do simulador (ou None)."""
    if classe == "FII":
        return MARGEM_FII_ESTIMADA
    return (margens.get(ticker) or {}).get("percentual")


def criar_tabela_margem_garantia():
    """Percentual de cada ativo aceito como garantia (margem) pelo simulador da B3 (aba Garantias)."""
    conn = conectar()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS margem_garantia (
            ticker TEXT PRIMARY KEY,
            aceito INTEGER NOT NULL,
            percentual REAL,          -- garantia ÷ (quantidade × fechamento anterior)
            valor_garantia REAL,      -- R$ que o simulador deu para a quantidade consultada
            quantidade REAL,
            preco_referencia REAL,
            data_preco TEXT,
            data_consulta TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def salvar_margem_garantia(ticker: str, aceito: bool, percentual: float | None, valor_garantia: float | None,
                           quantidade: float | None, preco_referencia: float | None, data_preco: str | None):
    criar_tabela_margem_garantia()
    conn = conectar()
    conn.execute("""
        INSERT INTO margem_garantia (ticker, aceito, percentual, valor_garantia, quantidade, preco_referencia,
                                     data_preco, data_consulta)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(ticker) DO UPDATE SET aceito = excluded.aceito, percentual = excluded.percentual,
            valor_garantia = excluded.valor_garantia, quantidade = excluded.quantidade,
            preco_referencia = excluded.preco_referencia, data_preco = excluded.data_preco,
            data_consulta = excluded.data_consulta
    """, (ticker.upper(), 1 if aceito else 0, percentual, valor_garantia, quantidade, preco_referencia,
          data_preco, datetime.now().isoformat(timespec="seconds")))
    conn.commit()
    conn.close()


def obter_todas_margens_garantia() -> dict:
    """{ticker: {aceito, percentual, valor_garantia, quantidade, preco_referencia, data_preco, data_consulta}}"""
    conn = conectar()
    try:
        linhas = conn.execute("SELECT * FROM margem_garantia").fetchall()
    except sqlite3.OperationalError:
        linhas = []
    conn.close()
    return {r["ticker"]: {**dict(r), "aceito": bool(r["aceito"])} for r in linhas}


def criar_tabela_pvp():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS pvp_ativos (
            ticker TEXT PRIMARY KEY,
            valor REAL,
            data_atualizacao TEXT
        )
    """)
    conn.commit()
    conn.close()


def salvar_pvp(ticker: str, valor: float | None):
    if valor is None:
        return  # busca sem resultado não apaga o último P/VP conhecido
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO pvp_ativos (ticker, valor, data_atualizacao)
        VALUES (?, ?, ?)
        ON CONFLICT(ticker) DO UPDATE SET
            valor=excluded.valor, data_atualizacao=excluded.data_atualizacao
    """, (ticker.upper(), valor, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def obter_todos_pvp() -> dict:
    """{ticker: {"valor", "data"}} do último P/VP salvo (atualizado na Comparação > FIIs)."""
    conn = conectar()
    try:
        linhas = conn.execute("SELECT ticker, valor, data_atualizacao FROM pvp_ativos").fetchall()
    except sqlite3.OperationalError:  # tabela ainda não criada
        linhas = []
    conn.close()
    return {r["ticker"]: {"valor": r["valor"], "data": (r["data_atualizacao"] or "")[:10] or None} for r in linhas}


# ---------- Dividendos (FIIs e Ações) -- histórico completo, protegido contra redundância ----------

def migrar_proventos():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='proventos'")
    existe = cursor.fetchone() is not None

    if existe:
        cursor.execute("PRAGMA table_info(proventos)")
        colunas = [row[1] for row in cursor.fetchall()]
        if "id" not in colunas:
            cursor.execute("ALTER TABLE proventos RENAME TO proventos_old_v1")
            conn.commit()

    conn.close()


def criar_tabela_proventos():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS proventos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL,
            tipo TEXT,
            data_com TEXT,
            pagamento TEXT,
            valor REAL,
            data_atualizacao TEXT,
            UNIQUE(ticker, data_com, pagamento, tipo)
        )
    """)
    conn.commit()
    conn.close()


def _normalizar_texto(texto: str | None) -> str | None:
    if texto is None:
        return None
    return " ".join(texto.split())


def salvar_provento(ticker: str, tipo, data_com, pagamento, valor):
    tipo = _normalizar_texto(tipo)
    data_com = _normalizar_texto(data_com)
    pagamento = _normalizar_texto(pagamento)

    if not pagamento:
        return

    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO proventos (ticker, tipo, data_com, pagamento, valor, data_atualizacao)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(ticker, data_com, pagamento, tipo) DO UPDATE SET
            valor=excluded.valor, data_atualizacao=excluded.data_atualizacao
    """, (ticker.upper(), tipo, data_com, pagamento, valor, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def limpar_proventos_duplicados():
    conn = conectar()
    cursor = conn.cursor()

    cursor.execute("SELECT id, ticker, data_com, pagamento FROM proventos")
    todas = cursor.fetchall()

    grupos = {}
    for linha in todas:
        chave = (
            linha["ticker"],
            _normalizar_texto(linha["data_com"]),
            _normalizar_texto(linha["pagamento"]),
        )
        grupos.setdefault(chave, []).append(linha["id"])

    ids_para_remover = []
    for ids in grupos.values():
        if len(ids) > 1:
            ids_para_remover.extend(sorted(ids)[:-1])

    if ids_para_remover:
        cursor.executemany("DELETE FROM proventos WHERE id = ?", [(i,) for i in ids_para_remover])
        conn.commit()

    conn.close()
    return len(ids_para_remover)


def obter_proventos_ticker(ticker: str) -> list[dict]:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM proventos WHERE ticker = ? ORDER BY id DESC", (ticker.upper(),))
    resultado = cursor.fetchall()
    conn.close()
    return [dict(row) for row in resultado]


# ---------- Segmento do FII (Papel, Tijolo, FOF, Híbrido, Desenvolvimento) ----------

def criar_tabela_segmento_fii():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS fii_segmento (
            ticker TEXT PRIMARY KEY,
            segmento TEXT
        )
    """)
    conn.commit()
    conn.close()


def salvar_segmento_fii(ticker: str, segmento: str | None):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO fii_segmento (ticker, segmento) VALUES (?, ?)
        ON CONFLICT(ticker) DO UPDATE SET segmento = excluded.segmento
    """, (ticker.upper(), segmento))
    conn.commit()
    conn.close()


def obter_segmento_fii(ticker: str) -> str | None:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT segmento FROM fii_segmento WHERE ticker = ?", (ticker.upper(),))
    resultado = cursor.fetchone()
    conn.close()
    return resultado["segmento"] if resultado else None


# ---------- Resumo do Ativo (texto livre, qualquer classe) ----------

def criar_tabela_resumo_ativo():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS resumo_ativo (
            ticker TEXT PRIMARY KEY,
            resumo TEXT,
            data_atualizacao TEXT
        )
    """)
    conn.commit()
    conn.close()


def salvar_resumo_ativo(ticker: str, resumo: str):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO resumo_ativo (ticker, resumo, data_atualizacao) VALUES (?, ?, ?)
        ON CONFLICT(ticker) DO UPDATE SET resumo = excluded.resumo, data_atualizacao = excluded.data_atualizacao
    """, (ticker.upper(), resumo, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def obter_resumo_ativo(ticker: str) -> str:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT resumo FROM resumo_ativo WHERE ticker = ?", (ticker.upper(),))
    resultado = cursor.fetchone()
    conn.close()
    return resultado["resumo"] if resultado and resultado["resumo"] else ""


# ---------- Resumo do ativo escrito pela IA (o que a empresa faz, o que o fundo/ETF tem) ----------

def criar_tabela_resumo_ia():
    conn = conectar()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS resumo_ia_ativo (
            ticker TEXT PRIMARY KEY,
            texto TEXT NOT NULL,
            data_atualizacao TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def obter_resumo_ia(ticker: str) -> dict | None:
    conn = conectar()
    r = conn.execute("SELECT texto, data_atualizacao FROM resumo_ia_ativo WHERE ticker = ?", (ticker.upper(),)).fetchone()
    conn.close()
    return dict(r) if r else None


def salvar_resumo_ia(ticker: str, texto: str):
    conn = conectar()
    conn.execute("""
        INSERT INTO resumo_ia_ativo (ticker, texto, data_atualizacao) VALUES (?, ?, ?)
        ON CONFLICT(ticker) DO UPDATE SET texto = excluded.texto, data_atualizacao = excluded.data_atualizacao
    """, (ticker.upper(), texto.strip(), datetime.now().isoformat(timespec="seconds")))
    conn.commit()
    conn.close()


# ---------- Classe/Setor da Ação (dentro da carteira do usuário) ----------

def criar_tabela_classe_acao():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS acao_classe (
            ticker TEXT PRIMARY KEY,
            classe TEXT
        )
    """)
    conn.commit()
    conn.close()


def salvar_classe_acao(ticker: str, classe: str | None):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO acao_classe (ticker, classe) VALUES (?, ?)
        ON CONFLICT(ticker) DO UPDATE SET classe = excluded.classe
    """, (ticker.upper(), classe))
    conn.commit()
    conn.close()


def obter_classe_acao(ticker: str) -> str | None:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT classe FROM acao_classe WHERE ticker = ?", (ticker.upper(),))
    resultado = cursor.fetchone()
    conn.close()
    return resultado["classe"] if resultado else None


# ---------- Indicadores Fundamentalistas (cache, usado em Meus Ativos e Explorar Ativos) ----------

CAMPOS_INDICADORES_ACAO = [
    "dy", "p_l", "peg_ratio", "p_vp", "ev_ebitda", "div_liquida_ebitda",
    "roic", "m_ebitda", "roe", "m_liquida", "cagr_receitas_5a",
    "giro_ativos", "cagr_lucros_5a", "dividendos_12m",
]

NOMES_INDICADORES_ACAO = {
    "dy": "DY (%)",
    "p_l": "P/L",
    "peg_ratio": "PEG Ratio",
    "p_vp": "P/VP",
    "ev_ebitda": "EV/EBITDA",
    "div_liquida_ebitda": "Dív. Líquida/EBITDA",
    "roic": "ROIC (%)",
    "m_ebitda": "Margem EBITDA (%)",
    "roe": "ROE (%)",
    "m_liquida": "Margem Líquida (%)",
    "cagr_receitas_5a": "CAGR Receitas 5 anos (%)",
    "giro_ativos": "Giro de Ativos",
    "cagr_lucros_5a": "CAGR Lucros 5 anos (%)",
    "dividendos_12m": "Dividendos 12 meses (R$)",
}


def criar_tabela_indicadores_acao():
    conn = conectar()
    cursor = conn.cursor()
    colunas_sql = ", ".join(f"{campo} REAL" for campo in CAMPOS_INDICADORES_ACAO)
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS indicadores_acao (
            ticker TEXT PRIMARY KEY,
            {colunas_sql},
            data_atualizacao TEXT
        )
    """)
    conn.commit()

    # Migração: adiciona colunas novas (ex: dividendos_12m) em bancos
    # criados antes delas existirem -- sem apagar nada que já estava salvo.
    cursor.execute("PRAGMA table_info(indicadores_acao)")
    colunas_existentes = {row[1] for row in cursor.fetchall()}

    for campo in CAMPOS_INDICADORES_ACAO:
        if campo not in colunas_existentes:
            cursor.execute(f"ALTER TABLE indicadores_acao ADD COLUMN {campo} REAL")

    conn.commit()
    conn.close()


def indicadores_tem_algum_valor(dados: dict | None) -> bool:
    return bool(dados) and any(dados.get(c) is not None for c in CAMPOS_INDICADORES_ACAO)


def salvar_indicadores_acao(ticker: str, dados: dict) -> bool:
    """
    Grava os indicadores MESCLANDO com os que já existiam: um campo que veio vazio (None)
    mantém o valor anterior, e uma busca que não trouxe nada não altera o registro.
    Retorna True se gravou algo.
    """
    if not indicadores_tem_algum_valor(dados):
        return False
    conn = conectar()
    cursor = conn.cursor()

    colunas = ["ticker"] + CAMPOS_INDICADORES_ACAO + ["data_atualizacao"]
    valores = [ticker.upper()] + [dados.get(campo) for campo in CAMPOS_INDICADORES_ACAO] + [datetime.now().isoformat()]
    placeholders = ", ".join("?" for _ in colunas)
    atualizacoes = ", ".join(f"{c}=COALESCE(excluded.{c}, {c})" for c in CAMPOS_INDICADORES_ACAO)
    atualizacoes += ", data_atualizacao=excluded.data_atualizacao"

    cursor.execute(f"""
        INSERT INTO indicadores_acao ({', '.join(colunas)}) VALUES ({placeholders})
        ON CONFLICT(ticker) DO UPDATE SET {atualizacoes}
    """, valores)
    conn.commit()
    conn.close()
    return True


def obter_indicadores_acao(ticker: str) -> dict | None:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM indicadores_acao WHERE ticker = ?", (ticker.upper(),))
    resultado = cursor.fetchone()
    conn.close()
    return dict(resultado) if resultado else None

# ---------- Percentual recomendado POR CLASSE (Visão Geral) ----------

def criar_tabela_classe_percentual():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS classe_percentual_recomendado (
            classe_nome TEXT PRIMARY KEY,
            percentual REAL
        )
    """)
    conn.commit()
    conn.close()


def salvar_percentual_classe(classe_nome: str, percentual: float):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO classe_percentual_recomendado (classe_nome, percentual) VALUES (?, ?)
        ON CONFLICT(classe_nome) DO UPDATE SET percentual = excluded.percentual
    """, (classe_nome, percentual))
    conn.commit()
    conn.close()


def obter_todos_percentuais_classe() -> dict:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT classe_nome, percentual FROM classe_percentual_recomendado")
    resultado = cursor.fetchall()
    conn.close()
    return {row["classe_nome"]: row["percentual"] for row in resultado if row["percentual"] is not None}


def migrar_sufixo_exterior_classe():
    """
    Corrige um resíduo de quando o sufixo de classes Internacionais mudou
    de 'X no Exterior' para 'X Internacional' -- qualquer % recomendada
    salva ainda com o nome antigo é migrada para o nome novo. Idempotente.
    """
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT classe_nome, percentual FROM classe_percentual_recomendado
        WHERE classe_nome LIKE '% no Exterior'
    """)
    antigas = cursor.fetchall()

    for linha in antigas:
        nome_antigo = linha["classe_nome"]
        nome_novo = nome_antigo.replace(" no Exterior", " Internacional")

        cursor.execute("""
            INSERT INTO classe_percentual_recomendado (classe_nome, percentual) VALUES (?, ?)
            ON CONFLICT(classe_nome) DO UPDATE SET percentual = excluded.percentual
        """, (nome_novo, linha["percentual"]))

        cursor.execute("DELETE FROM classe_percentual_recomendado WHERE classe_nome = ?", (nome_antigo,))

    conn.commit()
    conn.close()


# ---------- Catálogo de Ativos (Explorar Ativos) ----------

def criar_tabela_catalogo_ativos():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS catalogo_ativos (
            ticker TEXT PRIMARY KEY,
            empresa TEXT,
            setor TEXT,
            tipo TEXT
        )
    """)
    # Sugestões da IA ficam à parte: o setor/nome original nunca é apagado
    colunas = {r[1] for r in cursor.execute("PRAGMA table_info(catalogo_ativos)")}
    for coluna in ("setor_ia", "empresa_ia", "justificativa_ia", "ia_em", "rendimento_ia"):
        if coluna not in colunas:
            cursor.execute(f"ALTER TABLE catalogo_ativos ADD COLUMN {coluna} TEXT")
    # Códigos "XXXXETF11" (como a B3 lista alguns ETFs) viram o ticker negociado "XXXX11"
    for (ticker,) in cursor.execute(
            "SELECT ticker FROM catalogo_ativos WHERE ticker GLOB '[A-Z0-9][A-Z0-9][A-Z0-9][A-Z0-9]ETF[0-9][0-9]'").fetchall():
        novo = normalizar_ticker_b3(ticker)
        if cursor.execute("SELECT 1 FROM catalogo_ativos WHERE ticker = ?", (novo,)).fetchone():
            cursor.execute("DELETE FROM catalogo_ativos WHERE ticker = ?", (ticker,))
        else:
            cursor.execute("UPDATE catalogo_ativos SET ticker = ? WHERE ticker = ?", (novo, ticker))
    # Renda fixa: um setor só ("Renda Fixa"), que a IA detalha (Tesouro Selic, IPCA+...)
    cursor.execute("UPDATE catalogo_ativos SET setor = 'Renda Fixa' WHERE setor = 'ETF - Renda Fixa'")
    # sugestão antiga da IA ("ETF - Renda Fixa") é apagada: o ativo volta a ser pendente e ganha o detalhe
    cursor.execute("UPDATE catalogo_ativos SET setor_ia = NULL WHERE setor_ia = 'ETF - Renda Fixa'")
    conn.commit()
    conn.close()


def normalizar_ticker_b3(ticker: str) -> str:
    """'LFTBETF11' (código de alguns ETFs nas listas da B3) -> 'LFTB11' (ticker negociado)."""
    ticker = (ticker or "").strip().upper()
    return re.sub(r"^([A-Z0-9]{4})ETF(\d{2})$", r"\1\2", ticker)


CHAVE_CATALOGO_USAR_IA = "catalogo_usar_ia"


def catalogo_usar_ia() -> bool:
    return obter_configuracao(CHAVE_CATALOGO_USAR_IA, "1") == "1"


def _consulta_catalogo() -> tuple[str, tuple]:
    """SELECT com setor/empresa já resolvidos (IA, se ligada e existir; senão o original)."""
    usar = 1 if catalogo_usar_ia() else 0
    return ("""
        SELECT ticker, tipo, setor AS setor_original, empresa AS empresa_original,
               setor_ia, empresa_ia, justificativa_ia, ia_em,
               CASE WHEN ? = 1 THEN rendimento_ia END AS rendimento,
               CASE WHEN ? = 1 AND setor_ia IS NOT NULL AND setor_ia <> '' THEN setor_ia ELSE setor END AS setor,
               CASE WHEN ? = 1 AND empresa_ia IS NOT NULL AND empresa_ia <> '' THEN empresa_ia ELSE empresa END AS empresa,
               EXISTS (SELECT 1 FROM lista_margem_opcoes m WHERE m.ticker = catalogo_ativos.ticker) AS margem
        FROM catalogo_ativos""", (usar, usar, usar))


def salvar_ia_catalogo(resultados: dict):
    """resultados: {ticker: {"setor", "empresa", "rendimento", "justificativa"}} -- grava a sugestão da IA."""
    agora = datetime.now().isoformat(timespec="seconds")
    conn = conectar()
    conn.executemany(
        "UPDATE catalogo_ativos SET setor_ia = ?, empresa_ia = ?, rendimento_ia = ?, justificativa_ia = ?, ia_em = ? "
        "WHERE ticker = ?",
        [(r.get("setor"), r.get("empresa"), r.get("rendimento"), r.get("justificativa"), agora, t)
         for t, r in resultados.items()])
    conn.commit()
    conn.close()


def popular_catalogo_ativos():
    from catalogo_ativos import CATALOGO

    conn = conectar()
    cursor = conn.cursor()
    cursor.executemany(
        "INSERT OR IGNORE INTO catalogo_ativos (ticker, empresa, setor, tipo) VALUES (?, ?, ?, ?)",
        [(normalizar_ticker_b3(t), e, s, tp) for t, e, s, tp in CATALOGO]
    )
    conn.commit()
    conn.close()


def importar_catalogo_ativos(itens: list[tuple]) -> int:
    """
    Acrescenta ao catálogo a lista completa da Fundamentus [(ticker, empresa, setor, tipo)].
    Não mexe no que já existe (planilha original ou adicionado à mão), só preenche o nome
    da empresa quando estiver vazio. Retorna quantos ativos novos entraram.
    """
    itens = [(t.strip().upper(), e, s, tp) for t, e, s, tp in itens if t and t.strip()]
    conn = conectar()
    antes = conn.execute("SELECT COUNT(*) FROM catalogo_ativos").fetchone()[0]
    conn.executemany(
        "INSERT OR IGNORE INTO catalogo_ativos (ticker, empresa, setor, tipo) VALUES (?, ?, ?, ?)", itens)
    conn.executemany(
        "UPDATE catalogo_ativos SET empresa = ? WHERE ticker = ? AND (empresa IS NULL OR empresa = '' OR empresa = ticker)",
        [(empresa, ticker) for ticker, empresa, _, _ in itens if empresa])
    depois = conn.execute("SELECT COUNT(*) FROM catalogo_ativos").fetchone()[0]
    conn.commit()
    conn.close()
    return depois - antes


def listar_catalogo_ativos(setor: str = None, tipo: str = None, busca: str = None,
                           so_margem: bool = False) -> list[dict]:
    conn = conectar()
    cursor = conn.cursor()

    condicoes = []
    parametros = []

    if setor and setor != "Todos":
        condicoes.append("setor = ?")
        parametros.append(setor)
    if tipo and tipo != "Todos":
        condicoes.append("tipo = ?")
        parametros.append(tipo)
    if busca:
        condicoes.append("(ticker LIKE ? OR empresa LIKE ?)")
        parametros.extend([f"%{busca.upper()}%", f"%{busca}%"])
    if so_margem:
        condicoes.append("margem = 1")

    base, params_base = _consulta_catalogo()
    query = f"SELECT * FROM ({base})"
    if condicoes:
        query += " WHERE " + " AND ".join(condicoes)
    query += " ORDER BY ticker"

    cursor.execute(query, (*params_base, *parametros))
    resultado = cursor.fetchall()
    conn.close()
    return [dict(row) for row in resultado]


def listar_setores_catalogo() -> list[str]:
    conn = conectar()
    cursor = conn.cursor()
    base, params = _consulta_catalogo()
    cursor.execute(f"SELECT DISTINCT setor FROM ({base}) WHERE setor IS NOT NULL ORDER BY setor", params)
    resultado = cursor.fetchall()
    conn.close()
    return [row["setor"] for row in resultado]


def listar_tipos_catalogo() -> list[str]:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT tipo FROM catalogo_ativos ORDER BY tipo")
    resultado = cursor.fetchall()
    conn.close()
    return [row["tipo"] for row in resultado]


def adicionar_ativo_catalogo_manual(ticker: str, empresa: str, setor: str, tipo: str):
    """
    Adiciona (ou atualiza, se o ticker já existir) um ativo no catálogo
    manualmente -- diferente de popular_catalogo_ativos(), que só insere
    os itens da planilha sem sobrescrever nada.
    """
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO catalogo_ativos (ticker, empresa, setor, tipo) VALUES (?, ?, ?, ?)
        ON CONFLICT(ticker) DO UPDATE SET
            empresa = excluded.empresa, setor = excluded.setor, tipo = excluded.tipo,
            setor_ia = NULL, empresa_ia = NULL, justificativa_ia = NULL, ia_em = NULL, rendimento_ia = NULL
    """, (ticker.strip().upper(), empresa.strip(), setor.strip(), tipo.strip()))
    conn.commit()
    conn.close()


def remover_ativo_catalogo(ticker: str):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM catalogo_ativos WHERE ticker = ?", (ticker.upper(),))
    conn.commit()
    conn.close()

# ---------- Planejamento de Rolagem de Opções ----------

def criar_tabela_planejamento_vencimentos():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS planejamento_vencimentos (
            data_iso TEXT PRIMARY KEY,
            semana TEXT NOT NULL,
            dias_uteis INTEGER,
            sintetica INTEGER NOT NULL DEFAULT 0
        )
    """)
    conn.commit()

    # Migração: bancos criados antes desta coluna existir
    try:
        cursor.execute("ALTER TABLE planejamento_vencimentos ADD COLUMN sintetica INTEGER NOT NULL DEFAULT 0")
        conn.commit()
    except sqlite3.OperationalError:
        pass

    conn.close()


def salvar_vencimentos_planejamento(vencimentos: list[dict]):
    """Insere (ou atualiza) os vencimentos buscados no Opções.net -- não apaga histórico de meses passados."""
    conn = conectar()
    cursor = conn.cursor()
    for v in vencimentos:
        cursor.execute("""
            INSERT INTO planejamento_vencimentos (data_iso, semana, dias_uteis, sintetica) VALUES (?, ?, ?, ?)
            ON CONFLICT(data_iso) DO UPDATE SET
                semana = excluded.semana, dias_uteis = excluded.dias_uteis, sintetica = excluded.sintetica
        """, (v["data_iso"], v["semana"], v.get("dias_uteis"), 1 if v.get("sintetica") else 0))
    conn.commit()
    conn.close()


def listar_vencimentos_planejamento(ano: int, mes: int) -> list[dict]:
    """Lista os vencimentos de um mês específico, ordenados por data -- inclui o W1 do mês seguinte se já buscado."""
    conn = conectar()
    cursor = conn.cursor()
    prefixo = f"{ano:04d}-{mes:02d}"
    cursor.execute(
        "SELECT * FROM planejamento_vencimentos WHERE data_iso LIKE ? ORDER BY data_iso",
        (f"{prefixo}%",)
    )
    resultado = cursor.fetchall()
    conn.close()
    return [dict(row) for row in resultado]


def obter_primeiro_vencimento_apos(data_iso_limite: str) -> dict | None:
    """Retorna o primeiro vencimento (W1 do mês seguinte, geralmente) com data posterior à informada."""
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM planejamento_vencimentos WHERE data_iso > ? ORDER BY data_iso LIMIT 1",
        (data_iso_limite,)
    )
    resultado = cursor.fetchone()
    conn.close()
    return dict(resultado) if resultado else None


def criar_tabela_planejamento_rolagens():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS planejamento_rolagens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            data_origem TEXT NOT NULL,
            data_destino TEXT NOT NULL,
            observacoes TEXT,
            data_atualizacao TEXT,
            UNIQUE(data_origem, data_destino)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS planejamento_operacoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rolagem_id INTEGER NOT NULL,
            tipo TEXT NOT NULL,
            ticker TEXT NOT NULL,
            quantidade INTEGER NOT NULL,
            valor REAL,
            FOREIGN KEY (rolagem_id) REFERENCES planejamento_rolagens(id)
        )
    """)
    conn.commit()
    conn.close()


def obter_ou_criar_rolagem(data_origem: str, data_destino: str) -> int:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id FROM planejamento_rolagens WHERE data_origem = ? AND data_destino = ?",
        (data_origem, data_destino)
    )
    existente = cursor.fetchone()

    if existente:
        rolagem_id = existente["id"]
    else:
        cursor.execute("""
            INSERT INTO planejamento_rolagens (data_origem, data_destino, observacoes, data_atualizacao)
            VALUES (?, ?, '', ?)
        """, (data_origem, data_destino, datetime.now().isoformat()))
        rolagem_id = cursor.lastrowid
        conn.commit()

    conn.close()
    return rolagem_id


def salvar_observacoes_rolagem(rolagem_id: int, observacoes: str):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE planejamento_rolagens SET observacoes = ?, data_atualizacao = ? WHERE id = ?
    """, (observacoes, datetime.now().isoformat(), rolagem_id))
    conn.commit()
    conn.close()


def obter_rolagem(rolagem_id: int) -> dict | None:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM planejamento_rolagens WHERE id = ?", (rolagem_id,))
    resultado = cursor.fetchone()
    conn.close()
    return dict(resultado) if resultado else None


def adicionar_operacao_planejamento(rolagem_id: int, tipo: str, ticker: str, quantidade: int, valor: float | None):
    """tipo: 'Compra' ou 'Venda'."""
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO planejamento_operacoes (rolagem_id, tipo, ticker, quantidade, valor)
        VALUES (?, ?, ?, ?, ?)
    """, (rolagem_id, tipo, ticker.upper(), quantidade, valor))
    conn.commit()
    novo_id = cursor.lastrowid
    conn.close()
    return novo_id


def remover_operacao_planejamento(operacao_id: int):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM planejamento_operacoes WHERE id = ?", (operacao_id,))
    conn.commit()
    conn.close()


def listar_operacoes_rolagem(rolagem_id: int, tipo: str = None) -> list[dict]:
    conn = conectar()
    cursor = conn.cursor()
    if tipo:
        cursor.execute(
            "SELECT * FROM planejamento_operacoes WHERE rolagem_id = ? AND tipo = ? ORDER BY id",
            (rolagem_id, tipo)
        )
    else:
        cursor.execute(
            "SELECT * FROM planejamento_operacoes WHERE rolagem_id = ? ORDER BY id",
            (rolagem_id,)
        )
    resultado = cursor.fetchall()
    conn.close()
    return [dict(row) for row in resultado]


def calcular_resumo_rolagem(rolagem_id: int) -> dict:
    """
    O 'valor' de cada operação é o valor POR UNIDADE da opção (ex: prêmio
    unitário) -- o total pago/recebido é sempre valor * quantidade.
    """
    operacoes = listar_operacoes_rolagem(rolagem_id)

    total_pagar = sum((op["valor"] or 0) * op["quantidade"] for op in operacoes if op["tipo"] == "Compra")
    total_receber = sum((op["valor"] or 0) * op["quantidade"] for op in operacoes if op["tipo"] == "Venda")

    return {
        "total_pagar": round(total_pagar, 2),
        "total_receber": round(total_receber, 2),
        "saldo_liquido": round(total_receber - total_pagar, 2),
    }

def listar_operacoes_planejamento_mes(ano: int, mes: int) -> list[dict]:
    """
    Lista todas as operações (compra/venda) de todas as rolagens do mês,
    considerando tanto rolagens que COMEÇAM quanto que TERMINAM nesse mês
    (ex: a rolagem W4->W1 do mês seguinte aparece nos dois meses).
    """
    conn = conectar()
    cursor = conn.cursor()
    prefixo = f"{ano:04d}-{mes:02d}"
    cursor.execute("""
        SELECT o.id, o.tipo, o.ticker, o.quantidade, o.valor,
               r.data_origem, r.data_destino
        FROM planejamento_operacoes o
        JOIN planejamento_rolagens r ON o.rolagem_id = r.id
        WHERE r.data_origem LIKE ? OR r.data_destino LIKE ?
        ORDER BY r.data_origem, o.tipo, o.ticker
    """, (f"{prefixo}%", f"{prefixo}%"))
    resultado = cursor.fetchall()
    conn.close()
    return [dict(row) for row in resultado]

# ---------- Yield da Carteira (Ações e FIIs) ----------

def criar_tabela_yield_ignorado():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS yield_ignorado_ativo (
            ticker TEXT PRIMARY KEY,
            ignorado INTEGER NOT NULL DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()


def salvar_yield_ignorado(ticker: str, ignorado: bool):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO yield_ignorado_ativo (ticker, ignorado) VALUES (?, ?)
        ON CONFLICT(ticker) DO UPDATE SET ignorado = excluded.ignorado
    """, (ticker.upper(), 1 if ignorado else 0))
    conn.commit()
    conn.close()


def obter_yield_ignorado(ticker: str) -> bool:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT ignorado FROM yield_ignorado_ativo WHERE ticker = ?", (ticker.upper(),))
    resultado = cursor.fetchone()
    conn.close()
    return bool(resultado["ignorado"]) if resultado else False


def criar_tabela_yield_manual():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS yield_manual_ativo (
            ticker TEXT PRIMARY KEY,
            dy_manual REAL
        )
    """)
    conn.commit()
    conn.close()


def salvar_yield_manual(ticker: str, dy_manual: float):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO yield_manual_ativo (ticker, dy_manual) VALUES (?, ?)
        ON CONFLICT(ticker) DO UPDATE SET dy_manual = excluded.dy_manual
    """, (ticker.upper(), dy_manual))
    conn.commit()
    conn.close()


def obter_yield_manual(ticker: str) -> float | None:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT dy_manual FROM yield_manual_ativo WHERE ticker = ?", (ticker.upper(),))
    resultado = cursor.fetchone()
    conn.close()
    return resultado["dy_manual"] if resultado and resultado["dy_manual"] is not None else None


def calcular_yield_medio_carteira() -> dict:
    """
    Calcula o Yield médio ponderado pelo valor atual de cada ativo, só para
    Ações e FIIs (incluindo os marcados como Internacional ou Margem Para
    Opções, desde que a classe BASE seja Ação ou FII).

    Ordem de prioridade do Yield de cada ativo:
      1. DY automático (indicadores_acao, já buscado do StatusInvest)
      2. Yield manual (se você cadastrou um, porque o automático veio vazio)
      3. Se nenhum dos dois existir -> ativo fica PENDENTE, fora da conta
    Ativos marcados como "ignorado" ficam sempre fora da conta, mesmo que
    tenham um Yield manual cadastrado.
    """
    resumo = calcular_resumo_carteira()
    linhas = [l for l in resumo["linhas"] if l["classe"] in ("Ação", "FII")]

    soma_ponderada = 0.0
    soma_valores_considerados = 0.0
    detalhes = []
    pendentes = []
    ignorados = []

    for l in linhas:
        ticker = l["ticker"]

        if obter_yield_ignorado(ticker):
            ignorados.append({"ticker": ticker, "classe": l["classe_exibicao"]})
            continue

        indicadores = obter_indicadores_acao(ticker)
        dy_auto = indicadores.get("dy") if indicadores else None

        if dy_auto is not None:
            yield_usado = dy_auto
            origem = "auto"
        else:
            dy_manual = obter_yield_manual(ticker)
            if dy_manual is not None:
                yield_usado = dy_manual
                origem = "manual"
            else:
                pendentes.append({"ticker": ticker, "classe": l["classe_exibicao"]})
                continue

        soma_ponderada += yield_usado * l["valor_atual"]
        soma_valores_considerados += l["valor_atual"]
        detalhes.append({
            "ticker": ticker, "classe": l["classe_exibicao"],
            "yield": yield_usado, "origem": origem,
        })

    yield_medio = round(soma_ponderada / soma_valores_considerados, 2) if soma_valores_considerados else None

    return {
        "yield_medio": yield_medio,
        "quantidade_considerados": len(detalhes),
        "detalhes": detalhes,
        "pendentes": pendentes,
        "ignorados": ignorados,
    }

# ---------- Controle Wheel (venda de PUT / CALL coberta por semana) ----------

def criar_tabela_wheel():
    """
    Cada linha é UMA opção vendida dentro da estratégia Wheel:
      - tipo_opcao 'PUT'  -> se exercida, o ativo ENTRA na carteira (compra pelo strike)
      - tipo_opcao 'CALL' -> se exercida, o ativo SAI da carteira (venda pelo strike)
    'premio' é o valor POR UNIDADE recebido na venda da opção.
    'lote_id' aponta para o lote gerado em lotes_ativos ao marcar como exercida
    (permite desfazer o exercício sem deixar lixo na carteira).
    """
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS wheel_operacoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tipo_opcao TEXT NOT NULL,
            ano INTEGER NOT NULL,
            mes INTEGER NOT NULL,
            semana TEXT NOT NULL,
            ativo TEXT NOT NULL,
            ticker_opcao TEXT,
            strike REAL NOT NULL,
            quantidade INTEGER NOT NULL,
            premio REAL NOT NULL,
            exercida INTEGER NOT NULL DEFAULT 0,
            data_exercicio TEXT,
            lote_id INTEGER,
            data_registro TEXT NOT NULL
        )
    """)
    # Ativos cujas opções (vendidas) entram no Wheel ao importar uma nota
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS wheel_ativos (
            ticker TEXT PRIMARY KEY,
            data_cadastro TEXT NOT NULL
        )
    """)
    # Recompras importadas sem nova venda na mesma nota: o custo é descontado da próxima
    # venda do mesmo ativo/tipo (a opção antiga não é alterada)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS wheel_recompras_pendentes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ativo TEXT NOT NULL,
            tipo_opcao TEXT NOT NULL,
            ticker_opcao TEXT NOT NULL,
            quantidade INTEGER NOT NULL,
            valor REAL NOT NULL,
            data TEXT NOT NULL,
            usada_em INTEGER
        )
    """)
    conn.commit()

    # Migração (uma única vez): quem já tinha lançamentos no Wheel começa com esses ativos na lista
    cursor.execute("SELECT valor FROM configuracoes WHERE chave = 'wheel_ativos_migrado'")
    if cursor.fetchone() is None:
        cursor.execute("""
            INSERT OR IGNORE INTO wheel_ativos (ticker, data_cadastro)
            SELECT DISTINCT ativo, ? FROM wheel_operacoes
        """, (datetime.now().isoformat(),))
        cursor.execute("INSERT INTO configuracoes (chave, valor) VALUES ('wheel_ativos_migrado', '1')")
        conn.commit()
    # Migração: data em que a opção foi vendida (para o retorno anualizado); começa com a data de registro
    cursor.execute("PRAGMA table_info(wheel_operacoes)")
    if "data_venda" not in [r[1] for r in cursor.fetchall()]:
        cursor.execute("ALTER TABLE wheel_operacoes ADD COLUMN data_venda TEXT")
        cursor.execute("UPDATE wheel_operacoes SET data_venda = substr(data_registro, 1, 10)")
        conn.commit()
    # Migração: nota de corretagem cujo líquido já inclui o dinheiro deste exercício
    cursor.execute("PRAGMA table_info(wheel_operacoes)")
    if "nota_exercicio" not in [r[1] for r in cursor.fetchall()]:
        cursor.execute("ALTER TABLE wheel_operacoes ADD COLUMN nota_exercicio TEXT")
        conn.commit()
    conn.close()


def listar_recompras_pendentes() -> list[dict]:
    conn = conectar()
    r = [dict(x) for x in conn.execute(
        "SELECT * FROM wheel_recompras_pendentes WHERE usada_em IS NULL ORDER BY data, id").fetchall()]
    conn.close()
    return r


def adicionar_recompra_pendente(ativo: str, tipo_opcao: str, ticker_opcao: str, quantidade: int, valor: float, data_iso: str) -> int:
    conn = conectar()
    cur = conn.execute("""
        INSERT INTO wheel_recompras_pendentes (ativo, tipo_opcao, ticker_opcao, quantidade, valor, data)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (ativo.upper(), tipo_opcao, ticker_opcao.upper(), quantidade, valor, data_iso))
    conn.commit()
    conn.close()
    return cur.lastrowid


def marcar_recompras_usadas(ids: list[int], operacao_id: int):
    if not ids:
        return
    conn = conectar()
    conn.executemany("UPDATE wheel_recompras_pendentes SET usada_em = ? WHERE id = ? AND usada_em IS NULL",
                     [(operacao_id, i) for i in ids])
    conn.commit()
    conn.close()


def remover_recompra_pendente(recompra_id: int):
    conn = conectar()
    conn.execute("DELETE FROM wheel_recompras_pendentes WHERE id = ? AND usada_em IS NULL", (recompra_id,))
    conn.commit()
    conn.close()


def listar_ativos_wheel() -> list[str]:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT ticker FROM wheel_ativos ORDER BY ticker")
    resultado = [r["ticker"] for r in cursor.fetchall()]
    conn.close()
    return resultado


def adicionar_ativo_wheel(ticker: str):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("INSERT OR IGNORE INTO wheel_ativos (ticker, data_cadastro) VALUES (?, ?)",
                   (ticker.strip().upper(), datetime.now().isoformat()))
    conn.commit()
    conn.close()


def remover_ativo_wheel(ticker: str):
    """Só tira o ativo da lista de importação -- os lançamentos já feitos continuam no Wheel."""
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM wheel_ativos WHERE ticker = ?", (ticker.strip().upper(),))
    conn.commit()
    conn.close()


def listar_operacoes_wheel(tipo_opcao: str, ano: int, mes: int, semana: str = None) -> list[dict]:
    """Inclui 'preco_lote': o preço com que o exercício entrou/saiu da carteira (None se não exercida)."""
    conn = conectar()
    cursor = conn.cursor()
    sql = """
        SELECT w.*, l.preco AS preco_lote
        FROM wheel_operacoes w
        LEFT JOIN lotes_ativos l ON l.id = w.lote_id
        WHERE w.tipo_opcao = ? AND w.ano = ? AND w.mes = ?
    """
    params = [tipo_opcao, ano, mes]
    if semana:
        sql += " AND w.semana = ?"
        params.append(semana)
    sql += " ORDER BY w.semana, w.ativo, w.id"
    cursor.execute(sql, params)
    resultado = cursor.fetchall()
    conn.close()
    return [dict(row) for row in resultado]


def obter_operacao_wheel(operacao_id: int) -> dict | None:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM wheel_operacoes WHERE id = ?", (operacao_id,))
    resultado = cursor.fetchone()
    conn.close()
    return dict(resultado) if resultado else None


def _listar_ops_wheel_ativo_tipo(ativo: str, tipo_opcao: str) -> list[dict]:
    """Operações de um ativo/tipo em ordem cronológica (ano, mês, semana, ordem de registro)."""
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM wheel_operacoes WHERE ativo = ? AND tipo_opcao = ?
        ORDER BY ano, mes, semana, id
    """, (ativo.upper(), tipo_opcao))
    resultado = cursor.fetchall()
    conn.close()
    return [dict(row) for row in resultado]


def calcular_ciclos_wheel(ativo: str, tipo_opcao: str, simular_exercicio_id: int = None) -> dict:
    """
    Divide as opções de um ativo/tipo em CICLOS: cada exercício fecha um ciclo e
    o próximo começa do zero (o prêmio da opção exercida conta no ciclo que ela fecha).

    Preço do exercício (por unidade), usando o valor TOTAL dos prêmios do ciclo:
      PUT  -> strike - (soma de prêmio x qtd das PUTs do ciclo) / qtd exercida
      CALL -> strike + (soma de prêmio x qtd das CALLs do ciclo) / qtd exercida

    Ex.: PUT 15,50 a 0,30 exercida -> 15,20. Depois: PUT 0,30 (não exercida) e
    PUT 0,40 exercida -> 15,50 - 0,30 - 0,40 = 14,80 (a 1ª semana não conta mais).

    Retorna {
      "exercicios": {op_id: {"preco", "premios_ciclo", "qtd_opcoes_ciclo"}},
      "aberto": {"premios": valor acumulado desde o último exercício, "qtd_opcoes": n}
    }
    'simular_exercicio_id' trata essa opção como exercida (usado na confirmação).
    """
    exercicios = {}
    acumulado = 0.0
    n_ciclo = 0
    for op in _listar_ops_wheel_ativo_tipo(ativo, tipo_opcao):
        acumulado += op["premio"] * op["quantidade"]
        n_ciclo += 1
        if op["exercida"] or op["id"] == simular_exercicio_id:
            premio_unit = acumulado / op["quantidade"]
            preco = op["strike"] - premio_unit if tipo_opcao == "PUT" else op["strike"] + premio_unit
            exercicios[op["id"]] = {
                "preco": round(preco, 4),
                "premios_ciclo": round(acumulado, 2),
                "qtd_opcoes_ciclo": n_ciclo,
            }
            acumulado = 0.0
            n_ciclo = 0
    return {"exercicios": exercicios, "aberto": {"premios": round(acumulado, 2), "qtd_opcoes": n_ciclo}}


def recalcular_lotes_wheel(ativo: str):
    """
    Reaplica a regra dos ciclos a TODOS os exercícios do ativo e atualiza preço/quantidade
    dos lotes em Meus Ativos. Chamado após qualquer inclusão, edição, remoção, exercício ou
    desfazer -- assim mudar um prêmio de uma semana antiga corrige o preço automaticamente.
    """
    for tipo in ("PUT", "CALL"):
        ciclos = calcular_ciclos_wheel(ativo, tipo)["exercicios"]
        for op in _listar_ops_wheel_ativo_tipo(ativo, tipo):
            if op["exercida"] and op["lote_id"] and op["id"] in ciclos:
                atualizar_lote(op["lote_id"], preco=ciclos[op["id"]]["preco"], quantidade=op["quantidade"])


def adicionar_operacao_wheel(tipo_opcao: str, ano: int, mes: int, semana: str, ativo: str,
                             ticker_opcao: str | None, strike: float, quantidade: int, premio: float,
                             data_venda: str | None = None) -> int:
    """data_venda (ISO): dia da venda -- na importação de nota, o pregão; manual = hoje."""
    ativo = ativo.strip().upper()
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO wheel_operacoes (tipo_opcao, ano, mes, semana, ativo, ticker_opcao, strike,
                                     quantidade, premio, data_registro)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (tipo_opcao, ano, mes, semana, ativo,
          ticker_opcao.strip().upper() if ticker_opcao else None,
          strike, quantidade, premio, datetime.now().isoformat()))
    novo_id = cursor.lastrowid
    cursor.execute("UPDATE wheel_operacoes SET data_venda = ? WHERE id = ?", (data_venda or date.today().isoformat(), novo_id))
    conn.commit()
    conn.close()
    recalcular_lotes_wheel(ativo)
    return novo_id


def atualizar_operacao_wheel(operacao_id: int, **campos):
    permitidos = {"ticker_opcao", "strike", "quantidade", "premio", "data_venda"}
    campos = {k: v for k, v in campos.items() if k in permitidos}
    if not campos:
        return
    conn = conectar()
    cursor = conn.cursor()
    sets = ", ".join(f"{k} = ?" for k in campos)
    cursor.execute(f"UPDATE wheel_operacoes SET {sets} WHERE id = ?", (*campos.values(), operacao_id))
    conn.commit()
    conn.close()
    op = obter_operacao_wheel(operacao_id)
    if op:
        recalcular_lotes_wheel(op["ativo"])
        # Strike/quantidade de uma opção exercida mudaram -> refaz o lançamento no saldo
        if op["exercida"] and ({"strike", "quantidade"} & campos.keys()):
            _relancar_exercicio_no_saldo_se_existir(operacao_id)


def trocar_ativo_operacao_wheel(operacao_id: int, novo_ativo: str):
    """
    Corrige o ativo de uma opção lançada no ativo errado. Os prêmios mudam de ciclo
    (saem do ativo antigo e entram no novo), então os lotes dos dois são recalculados.
    Opção já exercida não pode trocar: o lote e o saldo do exercício são do ativo antigo.
    """
    op = obter_operacao_wheel(operacao_id)
    if not op:
        raise ValueError("Operação não encontrada.")
    novo_ativo = novo_ativo.strip().upper()
    if op["exercida"]:
        raise ValueError(f"Esta opção já foi exercida em {op['ativo']}. Desfaça o exercício antes de trocar o ativo.")
    if novo_ativo == op["ativo"]:
        return
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("UPDATE wheel_operacoes SET ativo = ? WHERE id = ?", (novo_ativo, operacao_id))
    conn.commit()
    conn.close()
    recalcular_lotes_wheel(op["ativo"])
    recalcular_lotes_wheel(novo_ativo)


def _relancar_exercicio_no_saldo_se_existir(operacao_id: int):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM saldo_movimentacoes WHERE referencia = ?", (f"wheel:{operacao_id}",))
    existe = cursor.fetchone() is not None
    conn.close()
    if existe:
        lancar_exercicio_wheel_no_saldo(operacao_id)


def mover_operacoes_wheel(operacao_ids: list[int], ano: int, mes: int, semana: str) -> int:
    """
    Move opções do Wheel para outra semana (e, se quiser, outro mês/ano) -- para corrigir
    lançamentos feitos na semana errada. Como a ordem das semanas define os ciclos de prêmios,
    os lotes de exercício dos ativos envolvidos são recalculados. Retorna quantas foram movidas.
    """
    if not operacao_ids:
        return 0
    ativos = set()
    conn = conectar()
    cursor = conn.cursor()
    for op_id in operacao_ids:
        cursor.execute("SELECT ativo FROM wheel_operacoes WHERE id = ?", (op_id,))
        r = cursor.fetchone()
        if r:
            ativos.add(r["ativo"])
            cursor.execute("UPDATE wheel_operacoes SET ano = ?, mes = ?, semana = ? WHERE id = ?",
                           (ano, mes, semana, op_id))
    conn.commit()
    conn.close()
    for ativo in ativos:
        recalcular_lotes_wheel(ativo)
    return len(operacao_ids)


def remover_operacao_wheel(operacao_id: int):
    """Remove a operação e, se ela estava exercida, também o lote gerado na carteira e o lançamento no saldo."""
    op = obter_operacao_wheel(operacao_id)
    conn = conectar()
    cursor = conn.cursor()
    if op and op.get("lote_id"):
        cursor.execute("DELETE FROM lotes_ativos WHERE id = ?", (op["lote_id"],))
    cursor.execute("DELETE FROM saldo_movimentacoes WHERE referencia = ?", (f"wheel:{operacao_id}",))
    cursor.execute("DELETE FROM wheel_operacoes WHERE id = ?", (operacao_id,))
    conn.commit()
    conn.close()
    if op:
        recalcular_lotes_wheel(op["ativo"])


def exercer_operacao_wheel(operacao_id: int, data_exercicio_iso: str) -> dict:
    """
    Marca a opção como exercida e lança o lote em Meus Ativos com o preço do ciclo:
      PUT  -> lote de Compra a (strike - prêmios das PUTs do ciclo)
      CALL -> lote de Venda  a (strike + prêmios das CALLs do ciclo)
    Retorna {"lote_id", "preco", "premios_ciclo", "qtd_opcoes_ciclo", "lancou_saldo"}
    (lancou_saldo=False: o dinheiro já tinha entrado/saído pela nota de corretagem).
    """
    op = obter_operacao_wheel(operacao_id)
    if not op:
        raise ValueError("Operação não encontrada.")
    if op["exercida"]:
        raise ValueError("Esta opção já está marcada como exercida.")

    info = calcular_ciclos_wheel(op["ativo"], op["tipo_opcao"], simular_exercicio_id=operacao_id)
    info = info["exercicios"][operacao_id]

    operacao_lote = "Compra" if op["tipo_opcao"] == "PUT" else "Venda"
    lote_id = adicionar_lote(op["ativo"], operacao_lote, data_exercicio_iso, info["preco"], op["quantidade"])

    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE wheel_operacoes SET exercida = 1, data_exercicio = ?, lote_id = ? WHERE id = ?
    """, (data_exercicio_iso, lote_id, operacao_id))
    conn.commit()
    conn.close()

    # Um exercício no meio da sequência muda o ciclo dos exercícios posteriores
    recalcular_lotes_wheel(op["ativo"])

    # PUT exercida: sai strike x qtd do saldo; CALL exercida: entra strike x qtd
    lancou_saldo = lancar_exercicio_wheel_no_saldo(operacao_id)

    final = calcular_ciclos_wheel(op["ativo"], op["tipo_opcao"])["exercicios"][operacao_id]
    return {"lote_id": lote_id, "lancou_saldo": lancou_saldo, **final}


def desfazer_exercicio_wheel(operacao_id: int):
    """Desfaz o exercício: apaga o lote lançado na carteira, estorna o saldo e volta a opção para 'não exercida'."""
    op = obter_operacao_wheel(operacao_id)
    if not op or not op["exercida"]:
        return
    conn = conectar()
    cursor = conn.cursor()
    if op.get("lote_id"):
        cursor.execute("DELETE FROM lotes_ativos WHERE id = ?", (op["lote_id"],))
    cursor.execute("DELETE FROM saldo_movimentacoes WHERE referencia = ?", (f"wheel:{operacao_id}",))
    cursor.execute("""
        UPDATE wheel_operacoes SET exercida = 0, data_exercicio = NULL, lote_id = NULL,
                                   nota_exercicio = NULL WHERE id = ?
    """, (operacao_id,))
    conn.commit()
    conn.close()
    recalcular_lotes_wheel(op["ativo"])


def metricas_operacao_wheel(op: dict, data_vencimento_iso: str | None) -> dict:
    """
    Retorno da opção vendida sobre o capital comprometido (strike × qtd):
      retorno = prêmio / strike; anualizado (simples) = retorno × 365 / dias;
      dias = da venda até o vencimento (mínimo 1). Sem data, os campos vêm None.
    """
    venda = op.get("data_venda") or (op.get("data_registro") or "")[:10]
    try:
        dias = max(1, (date.fromisoformat(data_vencimento_iso) - date.fromisoformat(venda)).days)
    except (TypeError, ValueError):
        return {"dias": None, "retorno": None, "anualizado": None, "premio_dia": None, "capital": None}
    retorno = op["premio"] / op["strike"] if op["strike"] else 0.0
    return {
        "dias": dias,
        "retorno": retorno,
        "anualizado": retorno * 365 / dias,
        "premio_dia": op["premio"] * op["quantidade"] / dias,
        "capital": op["strike"] * op["quantidade"],
    }


def calcular_retorno_wheel_por_ativo() -> dict:
    """
    {ativo: {"anualizado", "premio_dia", "dias_medio", "ops"}} + chave "__total__".
    Anualizado ponderado por capital × dias: Σ prêmios / Σ(capital × dias) × 365.
    """
    conn = conectar()
    cursor = conn.cursor()
    ops = [dict(r) for r in cursor.execute("SELECT * FROM wheel_operacoes").fetchall()]
    acum = {}
    for op in ops:
        venc = _vencimento_no_mes(cursor, op["ano"], op["mes"], op["semana"])
        m = metricas_operacao_wheel(op, venc.isoformat() if venc else None)
        if m["dias"] is None:
            continue
        for chave in (op["ativo"], "__total__"):
            a = acum.setdefault(chave, {"premios": 0.0, "capital_dias": 0.0, "dias": 0, "ops": 0})
            a["premios"] += op["premio"] * op["quantidade"]
            a["capital_dias"] += m["capital"] * m["dias"]
            a["dias"] += m["dias"]
            a["ops"] += 1
    conn.close()
    resultado = {}
    for chave, a in acum.items():
        resultado[chave] = {
            "anualizado": a["premios"] / a["capital_dias"] * 365 if a["capital_dias"] else None,
            "premio_dia": a["premios"] / a["dias"] if a["dias"] else None,
            "dias_medio": a["dias"] / a["ops"] if a["ops"] else None,
            "ops": a["ops"],
        }
    return resultado


def calcular_resumo_wheel_por_ativo() -> list[dict]:
    """
    Resumo histórico por ativo:
      - prêmios recebidos em PUT, em CALL e o total
      - quantidade recebida via PUT e preço médio de entrada (já com os prêmios do ciclo)
      - quantidade entregue via CALL e preço médio de saída (já com os prêmios do ciclo)
      - prêmios do ciclo em aberto (desde o último exercício), que serão usados no próximo
    """
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT ativo FROM wheel_operacoes ORDER BY ativo")
    ativos = [r["ativo"] for r in cursor.fetchall()]
    conn.close()

    linhas = []
    for ativo in ativos:
        linha = {"ativo": ativo}
        for tipo, chave in (("PUT", "put"), ("CALL", "call")):
            ops = _listar_ops_wheel_ativo_tipo(ativo, tipo)
            ciclos = calcular_ciclos_wheel(ativo, tipo)
            exercidas = [o for o in ops if o["exercida"]]
            qtd = sum(o["quantidade"] for o in exercidas)
            valor = sum(ciclos["exercicios"][o["id"]]["preco"] * o["quantidade"] for o in exercidas)
            linha[f"premios_{chave}"] = round(sum(o["premio"] * o["quantidade"] for o in ops), 2)
            linha[f"qtd_{chave}"] = qtd
            linha[f"preco_medio_{chave}"] = (valor / qtd) if qtd else None
            linha[f"aberto_{chave}"] = ciclos["aberto"]["premios"]
        linha["premios_total"] = round(linha["premios_put"] + linha["premios_call"], 2)
        linhas.append(linha)
    return linhas


# ---------- Saldo da corretora (extrato de movimentações) ----------
#
# O saldo é a SOMA das movimentações (valor positivo = entrada, negativo = saída).
# Origens: 'inicial' / 'ajuste' (correção manual do saldo), 'manual' (depósito/saque
# lançado à mão), 'nota' (líquido de uma nota importada) e 'wheel' (exercício de opção).
# 'referencia' liga a movimentação ao que a gerou (ex: 'wheel:12', 'nota:123456'),
# para poder desfazer junto.

def criar_tabela_saldo_corretora():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS saldo_movimentacoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            data TEXT NOT NULL,
            descricao TEXT NOT NULL,
            valor REAL NOT NULL,
            origem TEXT NOT NULL DEFAULT 'manual',
            referencia TEXT,
            data_registro TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def adicionar_movimentacao_saldo(data_iso: str, descricao: str, valor: float,
                                 origem: str = "manual", referencia: str = None) -> int:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO saldo_movimentacoes (data, descricao, valor, origem, referencia, data_registro)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (data_iso, descricao, round(valor, 2), origem, referencia, datetime.now().isoformat()))
    novo_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return novo_id


def listar_movimentacoes_saldo() -> list[dict]:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM saldo_movimentacoes ORDER BY data, id")
    resultado = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return resultado


def atualizar_movimentacao_saldo(mov_id: int, data_iso: str, descricao: str, valor: float):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE saldo_movimentacoes SET data = ?, descricao = ?, valor = ? WHERE id = ?
    """, (data_iso, descricao, round(valor, 2), mov_id))
    conn.commit()
    conn.close()


def remover_movimentacao_saldo(mov_id: int):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM saldo_movimentacoes WHERE id = ?", (mov_id,))
    conn.commit()
    conn.close()


def remover_movimentacoes_por_referencia(referencia: str):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM saldo_movimentacoes WHERE referencia = ?", (referencia,))
    conn.commit()
    conn.close()


def obter_saldo_corretora() -> float:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT COALESCE(SUM(valor), 0) AS total FROM saldo_movimentacoes")
    total = cursor.fetchone()["total"]
    conn.close()
    return round(total or 0.0, 2)


def corrigir_saldo_corretora(novo_saldo: float, data_iso: str = None, descricao: str = None) -> float:
    """
    Corrige o saldo para 'novo_saldo' lançando um AJUSTE com a diferença (o histórico é
    preservado). Retorna a diferença lançada (0 se o saldo já era esse).
    """
    diferenca = round(novo_saldo - obter_saldo_corretora(), 2)
    if diferenca == 0:
        return 0.0
    vazio = not listar_movimentacoes_saldo()
    adicionar_movimentacao_saldo(
        data_iso or date.today().isoformat(),
        descricao or ("Saldo inicial" if vazio else "Ajuste manual do saldo"),
        diferenca,
        origem="inicial" if vazio else "ajuste",
    )
    return diferenca


DIAS_MAX_EXERCICIO_NOTA = 180  # o mesmo ticker de opção volta a existir no ano seguinte


def _exercicio_corresponde(op: dict, tipo: str, cv: str, ticker: str, strike: float) -> bool:
    """A linha de exercício da nota é desta opção do Wheel? (PUT vendida -> compra; CALL -> venda)"""
    if op["tipo_opcao"] != tipo or (tipo, cv) not in (("PUT", "C"), ("CALL", "V")):
        return False
    if op.get("ticker_opcao"):
        return op["ticker_opcao"].strip().upper() in (ticker, ticker + "E")
    return op["ativo"][:4] == ticker[:4] and abs(op["strike"] - strike) < 0.005


def _dias_entre(data_a: str | None, data_b: str | None) -> int:
    try:
        return abs((date.fromisoformat(data_a[:10]) - date.fromisoformat(data_b[:10])).days)
    except (TypeError, ValueError):
        return 0


def _nota_que_cobre_exercicio(op: dict) -> str | None:
    """
    Referência ('nota:...' / 'previa:...') da nota importada que contém este exercício e cujo
    líquido está no saldo. A quantidade já usada por outros exercícios do Wheel é descontada.
    """
    import json
    conn = conectar()
    cursor = conn.cursor()
    notas = cursor.execute("""
        SELECT * FROM notas_importadas WHERE substituida_por IS NULL AND operacoes LIKE '%"E|%'
        ORDER BY data_importacao DESC
    """).fetchall()
    encontrada = None
    for nota in notas:
        data_nota = _br_para_iso_ou_none(nota["data_pregao"]) or nota["data_importacao"]
        if _dias_entre(data_nota, op["data_exercicio"]) > DIAS_MAX_EXERCICIO_NOTA:
            continue
        referencia = f"{'previa' if nota['tipo'] == 'previa' else 'nota'}:{nota['numero_nota']}"
        if not cursor.execute("SELECT 1 FROM saldo_movimentacoes WHERE referencia = ?", (referencia,)).fetchone():
            continue
        linhas = [l.split("|")[1:] for l in json.loads(nota["operacoes"]) if l.startswith("E|")]
        linhas = [l for l in linhas if _exercicio_corresponde(op, l[0], l[1], l[2], float(l[4]))]
        outras = cursor.execute("SELECT * FROM wheel_operacoes WHERE nota_exercicio = ? AND id != ?",
                                (referencia, op["id"])).fetchall()
        usada = sum(o["quantidade"] for o in outras
                    if any(_exercicio_corresponde(dict(o), l[0], l[1], l[2], float(l[4])) for l in linhas))
        if sum(int(l[3]) for l in linhas) - usada >= op["quantidade"]:
            encontrada = referencia
            break
    conn.close()
    return encontrada


def listar_exercicios_wheel_da_nota(referencia: str) -> list[int]:
    """Ids das opções do Wheel cujo exercício foi pago pela nota desta referência."""
    conn = conectar()
    ids = [r["id"] for r in conn.execute("SELECT id FROM wheel_operacoes WHERE nota_exercicio = ?", (referencia,))]
    conn.close()
    return ids


def casar_exercicios_com_wheel(exercicios: list[dict], data_nota_iso: str) -> dict:
    """
    Liga os exercícios lidos da nota às opções do Wheel. Retorna:
      "exercidas": opções já marcadas como exercidas;
      "abertas":   opções ainda não marcadas (com "data_vencimento");
      "sem_wheel": [(exercício, quantidade que não foi encontrada no Wheel)].
    """
    conn = conectar()
    cursor = conn.cursor()
    ops = []
    for r in cursor.execute("SELECT * FROM wheel_operacoes ORDER BY exercida DESC, ano, mes, semana, id").fetchall():
        venc = _vencimento_no_mes(cursor, r["ano"], r["mes"], r["semana"])
        ops.append({**dict(r), "data_vencimento": venc.isoformat() if venc else data_nota_iso})
    conn.close()

    resultado = {"exercidas": [], "abertas": [], "sem_wheel": []}
    usadas = set()
    for ex in exercicios:
        falta = ex["quantidade"]
        cv = "C" if ex["operacao"] == "Compra" else "V"
        for op in ops:
            if (op["id"] in usadas or op["quantidade"] > falta
                    or _dias_entre(op["data_vencimento"], data_nota_iso) > DIAS_MAX_EXERCICIO_NOTA
                    or not _exercicio_corresponde(op, ex["tipo_opcao"], cv, ex["ticker"], ex["preco"])):
                continue
            usadas.add(op["id"])
            falta -= op["quantidade"]
            resultado["exercidas" if op["exercida"] else "abertas"].append(op)
        if falta:
            resultado["sem_wheel"].append((ex, falta))
    return resultado


def lancar_exercicio_wheel_no_saldo(operacao_id: int) -> bool:
    """
    Exercício de PUT: você COMPRA o ativo pelo strike -> sai dinheiro (strike x qtd).
    Exercício de CALL: você VENDE o ativo pelo strike -> entra dinheiro (strike x qtd).
    (Os prêmios já entraram no saldo pela nota em que a opção foi vendida.)

    Se uma nota importada já traz este exercício, o dinheiro já está no líquido dela: nada é
    lançado (e um lançamento anterior do Wheel é retirado). Retorna True se lançou no saldo.
    """
    op = obter_operacao_wheel(operacao_id)
    if not op or not op["exercida"]:
        return False
    referencia = f"wheel:{operacao_id}"
    remover_movimentacoes_por_referencia(referencia)
    nota = _nota_que_cobre_exercicio(op)
    conn = conectar()
    conn.execute("UPDATE wheel_operacoes SET nota_exercicio = ? WHERE id = ?", (nota, operacao_id))
    conn.commit()
    conn.close()
    if nota:
        return False
    valor = op["strike"] * op["quantidade"]
    nome_opcao = op.get("ticker_opcao") or op["ativo"]
    if op["tipo_opcao"] == "PUT":
        descricao = f"Exercício PUT {nome_opcao} - compra de {op['quantidade']} {op['ativo']}"
        valor = -valor
    else:
        descricao = f"Exercício CALL {nome_opcao} - venda de {op['quantidade']} {op['ativo']}"
    adicionar_movimentacao_saldo(op["data_exercicio"] or date.today().isoformat(), descricao, valor,
                                 origem="wheel", referencia=referencia)
    return True


# ---------- Gastos (contas, faturas, boletos) ----------

CATEGORIAS_GASTOS = [
    "Fatura de cartão", "Boleto", "Moradia", "Contas de consumo", "Alimentação",
    "Transporte", "Saúde", "Educação", "Lazer", "Impostos", "Assinaturas", "Investimento", "Outros",
]

# Categoria especial: dinheiro guardado para um plano (ex: Viagem). NÃO mexe no Saldo
# Corretora e pode ser ligada a um ativo de Meus Ativos para acompanhar a valorização.
CATEGORIA_INVESTIMENTO = "Investimento"


def eh_investimento(categoria: str | None) -> bool:
    return (categoria or "").strip().lower() == CATEGORIA_INVESTIMENTO.lower()


def criar_tabela_gastos():
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS gastos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            descricao TEXT NOT NULL,
            categoria TEXT,
            valor REAL NOT NULL,
            data_vencimento TEXT NOT NULL,
            pago INTEGER NOT NULL DEFAULT 0,
            data_pagamento TEXT,
            observacoes TEXT,
            grupo_recorrencia TEXT,
            data_registro TEXT NOT NULL
        )
    """)
    # Migração: ativo escolhido para o aporte (categoria Investimento) e o preço unitário
    # do ativo no momento do aporte (base para calcular a valorização)
    colunas = {r["name"] for r in cursor.execute("PRAGMA table_info(gastos)").fetchall()}
    if "ativo_aporte" not in colunas:
        cursor.execute("ALTER TABLE gastos ADD COLUMN ativo_aporte TEXT")
    if "preco_aporte" not in colunas:
        cursor.execute("ALTER TABLE gastos ADD COLUMN preco_aporte REAL")
    if "quantidade_aporte" not in colunas:
        cursor.execute("ALTER TABLE gastos ADD COLUMN quantidade_aporte REAL")
    # Uma mesma compra (ex: 100 ações de um exercício) dividida entre vários aportes
    if "grupo_compra_aporte" not in colunas:
        cursor.execute("ALTER TABLE gastos ADD COLUMN grupo_compra_aporte TEXT")
    # Vários ativos por aporte: cada linha é um ativo comprado (ou só escolhido) com o aporte.
    # grupo liga as partes de uma mesma compra dividida entre vários aportes.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS gastos_aporte_itens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            gasto_id INTEGER NOT NULL,
            ticker TEXT NOT NULL,
            quantidade REAL,
            preco REAL,
            grupo TEXT
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_aporte_itens_gasto ON gastos_aporte_itens (gasto_id)")
    # Migração: o ativo único que ficava nas colunas do gasto vira um item (as colunas ficam vazias)
    cursor.execute("""
        INSERT INTO gastos_aporte_itens (gasto_id, ticker, quantidade, preco, grupo)
        SELECT id, ativo_aporte, quantidade_aporte, preco_aporte, grupo_compra_aporte FROM gastos
        WHERE ativo_aporte IS NOT NULL AND TRIM(ativo_aporte) != ''
    """)
    cursor.execute("""
        UPDATE gastos SET ativo_aporte = NULL, quantidade_aporte = NULL, preco_aporte = NULL, grupo_compra_aporte = NULL
        WHERE ativo_aporte IS NOT NULL OR quantidade_aporte IS NOT NULL OR preco_aporte IS NOT NULL
           OR grupo_compra_aporte IS NOT NULL
    """)
    conn.commit()
    conn.close()


def _somar_meses(data_iso: str, meses: int) -> str:
    d = date.fromisoformat(data_iso)
    total = d.month - 1 + meses
    ano, mes = d.year + total // 12, total % 12 + 1
    dia = min(d.day, calendar.monthrange(ano, mes)[1])
    return date(ano, mes, dia).isoformat()


def adicionar_gasto(descricao: str, categoria: str, valor: float, data_vencimento_iso: str,
                    pago: bool = False, observacoes: str = None, repeticoes: int = 1,
                    frequencia: str = "mensal") -> int:
    """
    Lança um gasto. Com repeticoes > 1, lança o mesmo gasto nos meses seguintes
    (frequencia='mensal', ex: assinatura, parcelas) ou nas semanas seguintes
    (frequencia='semanal', mesmo dia da semana) -- cada repetição vira uma linha independente.
    Só o primeiro pode já entrar como pago. Retorna quantas linhas foram criadas.
    """
    repeticoes = max(1, int(repeticoes))
    grupo = datetime.now().strftime("%Y%m%d%H%M%S%f") if repeticoes > 1 else None
    conn = conectar()
    cursor = conn.cursor()
    for i in range(repeticoes):
        if frequencia == "semanal":
            venc = (date.fromisoformat(data_vencimento_iso) + timedelta(weeks=i)).isoformat()
        else:
            venc = _somar_meses(data_vencimento_iso, i)
        desc = f"{descricao} ({i + 1}/{repeticoes})" if repeticoes > 1 else descricao
        esta_pago = bool(pago) and i == 0
        cursor.execute("""
            INSERT INTO gastos (descricao, categoria, valor, data_vencimento, pago, data_pagamento,
                                observacoes, grupo_recorrencia, data_registro)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (desc, categoria, round(valor, 2), venc, 1 if esta_pago else 0,
              date.today().isoformat() if esta_pago else None, observacoes, grupo,
              datetime.now().isoformat()))
        if esta_pago:
            _sincronizar_gasto_no_saldo(cursor, cursor.lastrowid)
    conn.commit()
    conn.close()
    return repeticoes


def _sincronizar_gasto_no_saldo(cursor, gasto_id: int):
    """
    Mantém o Saldo Corretora em dia com o gasto: gasto PAGO = uma saída (−valor) no extrato,
    com referência 'gasto:<id>'; gasto não pago, removido ou da categoria Investimento =
    sem lançamento. Usa o cursor de quem chamou, para ficar na mesma transação.
    """
    referencia = f"gasto:{gasto_id}"
    cursor.execute("DELETE FROM saldo_movimentacoes WHERE referencia = ?", (referencia,))
    cursor.execute("SELECT * FROM gastos WHERE id = ?", (gasto_id,))
    gasto = cursor.fetchone()
    if not gasto or not gasto["pago"] or eh_investimento(gasto["categoria"]):
        return
    cursor.execute("""
        INSERT INTO saldo_movimentacoes (data, descricao, valor, origem, referencia, data_registro)
        VALUES (?, ?, ?, 'gasto', ?, ?)
    """, (gasto["data_pagamento"] or date.today().isoformat(), f"Gasto pago: {gasto['descricao']}",
          -round(gasto["valor"], 2), referencia, datetime.now().isoformat()))


def atualizar_gasto(gasto_id: int, descricao: str, categoria: str, valor: float,
                    data_vencimento_iso: str, observacoes: str = None):
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE gastos SET descricao = ?, categoria = ?, valor = ?, data_vencimento = ?, observacoes = ?
        WHERE id = ?
    """, (descricao, categoria, round(valor, 2), data_vencimento_iso, observacoes, gasto_id))
    _sincronizar_gasto_no_saldo(cursor, gasto_id)  # se já pago, ajusta valor/descrição no saldo
    conn.commit()
    conn.close()


def marcar_gasto_pago(gasto_id: int, pago: bool, data_pagamento_iso: str = None):
    """Pago -> retira o valor do Saldo Corretora; não pago -> devolve."""
    conn = conectar()
    cursor = conn.cursor()
    data_pag = (data_pagamento_iso or date.today().isoformat()) if pago else None
    cursor.execute("UPDATE gastos SET pago = ?, data_pagamento = ? WHERE id = ?",
                   (1 if pago else 0, data_pag, gasto_id))
    _sincronizar_gasto_no_saldo(cursor, gasto_id)
    conn.commit()
    conn.close()


def remover_gasto(gasto_id: int, remover_recorrencia_futura: bool = False):
    """
    Remove o gasto; opcionalmente também as próximas repetições ainda não pagas.
    Se o gasto removido estava pago, o valor volta para o Saldo Corretora.
    """
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM gastos WHERE id = ?", (gasto_id,))
    gasto = cursor.fetchone()
    if gasto and remover_recorrencia_futura and gasto["grupo_recorrencia"]:
        cursor.execute("""
            DELETE FROM gastos WHERE grupo_recorrencia = ? AND data_vencimento >= ? AND pago = 0
        """, (gasto["grupo_recorrencia"], gasto["data_vencimento"]))
    cursor.execute("DELETE FROM gastos WHERE id = ?", (gasto_id,))
    cursor.execute("DELETE FROM gastos_aporte_itens WHERE gasto_id NOT IN (SELECT id FROM gastos)")
    _sincronizar_gasto_no_saldo(cursor, gasto_id)
    conn.commit()
    conn.close()


def obter_gasto(gasto_id: int) -> dict | None:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM gastos WHERE id = ?", (gasto_id,))
    r = cursor.fetchone()
    conn.close()
    return dict(r) if r else None


def listar_gastos_mes(ano: int, mes: int) -> list[dict]:
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT * FROM gastos WHERE substr(data_vencimento, 1, 7) = ?
        ORDER BY data_vencimento, id
    """, (f"{ano:04d}-{mes:02d}",))
    resultado = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return resultado


def calcular_resumo_gastos_mes(ano: int, mes: int) -> dict:
    """
    Totais do mês SÓ de despesas (total, pago, a_pagar, vencido, por_categoria). Os aportes
    (categoria Investimento) não são gasto -- vêm separados em aportes / aportes_pagos.
    """
    todos = listar_gastos_mes(ano, mes)
    gastos = [g for g in todos if not eh_investimento(g["categoria"])]
    aportes = [g for g in todos if eh_investimento(g["categoria"])]
    hoje = date.today().isoformat()
    total = sum(g["valor"] for g in gastos)
    pago = sum(g["valor"] for g in gastos if g["pago"])
    vencido = sum(g["valor"] for g in gastos if not g["pago"] and g["data_vencimento"] < hoje)
    por_categoria = {}
    for g in gastos:
        cat = g["categoria"] or "Outros"
        por_categoria[cat] = por_categoria.get(cat, 0.0) + g["valor"]
    return {
        "total": round(total, 2),
        "pago": round(pago, 2),
        "a_pagar": round(total - pago, 2),
        "vencido": round(vencido, 2),
        "quantidade": len(gastos),
        "por_categoria": dict(sorted(por_categoria.items(), key=lambda kv: -kv[1])),
        "aportes": round(sum(g["valor"] for g in aportes), 2),
        "aportes_pagos": round(sum(g["valor"] for g in aportes if g["pago"]), 2),
        "quantidade_aportes": len(aportes),
    }


def calcular_gastos_por_mes_ano(ano: int) -> list[dict]:
    """Por mês do ano: despesas (total, pago, a pagar) e, separado, os aportes (Investimento)."""
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT CAST(substr(data_vencimento, 6, 2) AS INTEGER) AS mes,
               SUM(CASE WHEN eh_inv THEN 0 ELSE valor END) AS total,
               SUM(CASE WHEN NOT eh_inv AND pago = 1 THEN valor ELSE 0 END) AS pago,
               SUM(CASE WHEN eh_inv THEN valor ELSE 0 END) AS aportes
        FROM (SELECT *, LOWER(TRIM(COALESCE(categoria, ''))) = ? AS eh_inv FROM gastos)
        WHERE substr(data_vencimento, 1, 4) = ?
        GROUP BY mes
    """, (CATEGORIA_INVESTIMENTO.lower(), f"{ano:04d}"))
    por_mes = {r["mes"]: (r["total"] or 0.0, r["pago"] or 0.0, r["aportes"] or 0.0) for r in cursor.fetchall()}
    conn.close()
    linhas = []
    for mes in range(1, 13):
        total, pago, aportes = por_mes.get(mes, (0.0, 0.0, 0.0))
        linhas.append({"mes": mes, "total": round(total, 2), "pago": round(pago, 2),
                       "a_pagar": round(total - pago, 2), "aportes": round(aportes, 2)})
    return linhas


# ---------- Gastos da categoria Investimento (aportes de um plano) ----------

import re as _re

_SUFIXO_PARCELA_REGEX = _re.compile(r"\s*\(\d+/\d+\)\s*$")


def nome_plano_investimento(descricao: str) -> str:
    """'Viagem (3/36)' -> 'Viagem'."""
    return _SUFIXO_PARCELA_REGEX.sub("", descricao or "").strip()


def listar_itens_aporte(gasto_ids: list[int] | None = None) -> dict[int, list[dict]]:
    """{gasto_id: [{"ticker", "quantidade", "preco", "grupo"}]} dos aportes (todos, ou só desses ids)."""
    conn = conectar()
    cursor = conn.cursor()
    if gasto_ids is None:
        cursor.execute("SELECT * FROM gastos_aporte_itens ORDER BY gasto_id, id")
    else:
        ids = list(gasto_ids) or [-1]
        cursor.execute(f"SELECT * FROM gastos_aporte_itens WHERE gasto_id IN ({','.join('?' * len(ids))}) "
                       "ORDER BY gasto_id, id", ids)
    r = {}
    for x in cursor.fetchall():
        r.setdefault(x["gasto_id"], []).append({"ticker": x["ticker"], "quantidade": x["quantidade"],
                                               "preco": x["preco"], "grupo": x["grupo"]})
    conn.close()
    return r


def _tem_compra(item: dict) -> bool:
    return bool(item.get("ticker") and item.get("quantidade") and item.get("preco"))


def dividir_quantidade_por_valor(quantidade: float, valores: list[float]) -> list[float]:
    """Divide a quantidade proporcionalmente aos valores (o último leva o resto, sem perder fração)."""
    total = sum(valores)
    partes = [round(quantidade * v / total, 6) for v in valores[:-1]]
    partes.append(round(quantidade - sum(partes), 6))
    return partes


def registrar_aporte(gasto_ids: list[int], itens: list[dict], aplicar_proximas: bool = False) -> dict[int, list]:
    """
    Registra de uma vez o que foi comprado com um ou vários aportes (categoria Investimento).

    itens: [{"ticker", "quantidade", "preco"}] -- vários ativos. Com quantidade e preço é uma compra;
    sem os dois, só fica escolhido o ativo (ex.: parcela futura). Com vários aportes, a quantidade de
    cada compra é dividida pelo valor de cada aporte (ex.: 100 cotas para aportes de R$ 1.000 e
    R$ 500 -> 66,67 e 33,33) e as partes ficam ligadas. Aportes com compra ficam pagos (Investimento
    não mexe no Saldo Corretora). itens vazio desvincula. Quem estava na mesma compra dividida e não
    está mais na lista perde a compra. aplicar_proximas: as próximas parcelas não pagas do mesmo
    plano recebem os mesmos ativos (sem quantidade).
    Retorna {gasto_id: [(ticker, quantidade)]}.
    """
    import uuid

    conn = conectar()
    cursor = conn.cursor()
    marcadores = ",".join("?" * len(gasto_ids)) or "NULL"
    cursor.execute(f"SELECT id, valor, grupo_recorrencia, data_vencimento FROM gastos WHERE id IN ({marcadores})",
                   list(gasto_ids))
    linhas = {r["id"]: dict(r) for r in cursor.fetchall()}
    ids = [i for i in dict.fromkeys(gasto_ids) if i in linhas]
    if not ids:
        conn.close()
        return {}
    marcadores = ",".join("?" * len(ids))

    # Desfaz as compras divididas anteriores (quem saiu da lista fica sem aquela compra)
    cursor.execute(f"SELECT DISTINCT grupo FROM gastos_aporte_itens WHERE gasto_id IN ({marcadores}) "
                   "AND grupo IS NOT NULL", ids)
    for (grupo,) in cursor.fetchall():
        cursor.execute("DELETE FROM gastos_aporte_itens WHERE grupo = ?", (grupo,))
    cursor.execute(f"DELETE FROM gastos_aporte_itens WHERE gasto_id IN ({marcadores})", ids)

    itens = [i for i in itens if (i.get("ticker") or "").strip()]
    grupo = uuid.uuid4().hex if len(ids) > 1 and any(_tem_compra(i) for i in itens) else None
    valores = [linhas[i]["valor"] for i in ids]
    resultado = {i: [] for i in ids}
    for item in itens:
        ticker = item["ticker"].strip().upper()
        if _tem_compra(item):
            partes = dividir_quantidade_por_valor(item["quantidade"], valores) if len(ids) > 1 else [item["quantidade"]]
            for gasto_id, qtd in zip(ids, partes):
                cursor.execute("INSERT INTO gastos_aporte_itens (gasto_id, ticker, quantidade, preco, grupo) "
                               "VALUES (?, ?, ?, ?, ?)", (gasto_id, ticker, qtd, item["preco"], grupo))
                resultado[gasto_id].append((ticker, qtd))
        else:
            for gasto_id in ids:
                cursor.execute("INSERT INTO gastos_aporte_itens (gasto_id, ticker) VALUES (?, ?)", (gasto_id, ticker))
                resultado[gasto_id].append((ticker, None))
    if any(_tem_compra(i) for i in itens):
        cursor.execute(f"UPDATE gastos SET pago = 1, data_pagamento = COALESCE(data_pagamento, ?) "
                       f"WHERE id IN ({marcadores})", (date.today().isoformat(), *ids))

    if aplicar_proximas:
        tickers = list(dict.fromkeys(i["ticker"].strip().upper() for i in itens))
        for gasto_id in ids:
            g = linhas[gasto_id]
            if not g["grupo_recorrencia"]:
                continue
            cursor.execute("SELECT id FROM gastos WHERE grupo_recorrencia = ? AND data_vencimento > ? AND pago = 0 "
                           f"AND id NOT IN ({marcadores})", (g["grupo_recorrencia"], g["data_vencimento"], *ids))
            for (prox,) in cursor.fetchall():
                cursor.execute("DELETE FROM gastos_aporte_itens WHERE gasto_id = ?", (prox,))
                cursor.executemany("INSERT INTO gastos_aporte_itens (gasto_id, ticker) VALUES (?, ?)",
                                   [(prox, t) for t in tickers])
    conn.commit()
    conn.close()
    return resultado


def listar_aportes_para_dividir(gasto_id: int, dias: int = 45) -> list[dict]:
    """
    Outros aportes (categoria Investimento) que podem entrar na mesma compra que este: os que já
    estão numa compra dividida com ele e os sem compra registrada com vencimento até `dias` dias
    antes/depois deste. Cada um vem com "itens".
    """
    g = obter_gasto(gasto_id)
    if not g:
        return []
    venc = date.fromisoformat(g["data_vencimento"])
    inicio, fim = (venc - timedelta(days=dias)).isoformat(), (venc + timedelta(days=dias)).isoformat()
    itens = listar_itens_aporte()
    meus_grupos = {i["grupo"] for i in itens.get(gasto_id, []) if i["grupo"]}
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM gastos WHERE id != ? ORDER BY data_vencimento, id", (gasto_id,))
    lista = []
    for r in cursor.fetchall():
        if not eh_investimento(r["categoria"]):
            continue
        dele = itens.get(r["id"], [])
        junto = any(i["grupo"] in meus_grupos for i in dele if i["grupo"])
        sem_compra = not any(_tem_compra(i) for i in dele)
        if junto or (sem_compra and inicio <= r["data_vencimento"] <= fim):
            lista.append({**dict(r), "itens": dele, "na_mesma_compra": junto})
    conn.close()
    return lista


def calcular_resumo_investimentos(precos_atuais: dict) -> dict:
    """
    Resumo dos planos de investimento (gastos da categoria Investimento), agrupados por plano
    (parcelas repetidas contam como um plano só).

    precos_atuais: {ticker: preço unitário atual} -- o mesmo valor usado no Dashboard.

    Para cada aporte PAGO:
      - com a compra registrada (ativo, quantidade, preço por cota):
            aportado    = quantidade × preço pago por cota
            valor atual = quantidade × preço atual do Dashboard
      - sem compra registrada: aportado = valor atual = valor do gasto (sem variação)
    Retorna {"planos": [...], "total_aportado", "total_atual", "variacao", "variacao_pct"}.
    """
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM gastos ORDER BY data_vencimento, id")
    gastos = [dict(r) for r in cursor.fetchall() if eh_investimento(r["categoria"])]
    conn.close()
    itens_por_gasto = listar_itens_aporte()

    planos = {}
    for g in gastos:
        chave = g["grupo_recorrencia"] or f"id:{g['id']}"
        p = planos.setdefault(chave, {
            "plano": nome_plano_investimento(g["descricao"]), "ativos": set(),
            "aportes_pagos": 0, "aportes_total": 0, "aportado": 0.0, "previsto": 0.0,
            "valor_atual": 0.0, "sem_preco": 0, "sem_compra": 0, "proximo_vencimento": None,
            "cotas": {},
        })
        p["aportes_total"] += 1
        p["previsto"] += g["valor"]
        itens = itens_por_gasto.get(g["id"], [])
        p["ativos"].update(i["ticker"] for i in itens)
        if not g["pago"]:
            if p["proximo_vencimento"] is None:
                p["proximo_vencimento"] = g["data_vencimento"]
            continue

        p["aportes_pagos"] += 1
        compras = [i for i in itens if _tem_compra(i)]
        if compras:
            for i in compras:
                qtd = i["quantidade"]
                p["aportado"] += qtd * i["preco"]
                preco_atual = precos_atuais.get(i["ticker"])
                if preco_atual:
                    p["valor_atual"] += qtd * preco_atual
                else:
                    p["valor_atual"] += qtd * i["preco"]  # sem cotação: fica sem variação
                    p["sem_preco"] += 1
                p["cotas"][i["ticker"]] = p["cotas"].get(i["ticker"], 0) + qtd
        else:
            p["aportado"] += g["valor"]
            p["valor_atual"] += g["valor"]
            p["sem_compra"] += 1

    lista = []
    for p in planos.values():
        p["ativos"] = sorted(p["ativos"])
        p["aportado"] = round(p["aportado"], 2)
        p["previsto"] = round(p["previsto"], 2)
        p["valor_atual"] = round(p["valor_atual"], 2)
        p["variacao"] = round(p["valor_atual"] - p["aportado"], 2)
        p["variacao_pct"] = (p["variacao"] / p["aportado"] * 100) if p["aportado"] else 0.0
        lista.append(p)
    lista.sort(key=lambda p: p["plano"].lower())

    total_aportado = round(sum(p["aportado"] for p in lista), 2)
    total_atual = round(sum(p["valor_atual"] for p in lista), 2)
    variacao = round(total_atual - total_aportado, 2)
    return {
        "planos": lista,
        "total_aportado": total_aportado,
        "total_atual": total_atual,
        "variacao": variacao,
        "variacao_pct": (variacao / total_aportado * 100) if total_aportado else 0.0,
    }


def listar_ativos_sem_posicao() -> list[dict]:
    """
    Ativos cadastrados com quantidade zero (nunca comprados ou já vendidos por completo).
    Traz também o que pode indicar que ainda são usados: valor manual, lista do Wheel e lotes antigos.
    """
    no_wheel = set(listar_ativos_wheel())
    resultado = []
    for ativo in listar_ativos_cadastrados():
        ticker = ativo["ticker"]
        if calcular_posicao_ativo(ticker)["quantidade_total"] > 0:
            continue
        manual = obter_valor_manual_ativo(ticker)
        resultado.append({
            **ativo,
            "qtd_lotes": len(listar_lotes(ticker)),
            "valor_manual": manual["valor_atual"] if manual and manual.get("valor_atual") else None,
            "no_wheel": ticker in no_wheel,
        })
    return resultado


# ---------- Últimas cotações do Dashboard (para abrir o app já com preços) ----------

def criar_tabela_cotacoes_cache():
    conn = conectar()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS cotacoes_cache (
            ticker TEXT PRIMARY KEY,
            preco REAL NOT NULL,
            data_atualizacao TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def salvar_cotacoes_cache(cotacoes: dict):
    if not cotacoes:
        return
    criar_tabela_cotacoes_cache()
    agora = datetime.now().isoformat(timespec="seconds")
    conn = conectar()
    conn.executemany("""
        INSERT INTO cotacoes_cache (ticker, preco, data_atualizacao) VALUES (?, ?, ?)
        ON CONFLICT(ticker) DO UPDATE SET preco = excluded.preco, data_atualizacao = excluded.data_atualizacao
    """, [(t, float(p), agora) for t, p in cotacoes.items() if p is not None])
    conn.commit()
    conn.close()


def carregar_cotacoes_cache() -> dict:
    """{ticker: {"preco": float, "data": 'AAAA-MM-DDTHH:MM:SS'}}"""
    criar_tabela_cotacoes_cache()
    conn = conectar()
    linhas = conn.execute("SELECT ticker, preco, data_atualizacao FROM cotacoes_cache").fetchall()
    conn.close()
    return {r["ticker"]: {"preco": r["preco"], "data": r["data_atualizacao"]} for r in linhas}


# ---------- Saldo projetado (Saldo Corretora + compromissos até uma data) ----------

def listar_wheel_abertas_ate(data_limite: date, data_inicio: date | None = None) -> list[dict]:
    """Opções do Wheel não exercidas com vencimento entre data_inicio (padrão: hoje) e data_limite."""
    inicio = data_inicio or date.today()
    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM wheel_operacoes WHERE exercida = 0 AND (ano * 100 + mes) BETWEEN ? AND ?",
                   (inicio.year * 100 + inicio.month, data_limite.year * 100 + data_limite.month))
    resultado = []
    for r in cursor.fetchall():
        venc = _vencimento_no_mes(cursor, r["ano"], r["mes"], r["semana"])
        if venc and inicio <= venc <= data_limite:
            resultado.append({**dict(r), "data_vencimento": venc.isoformat()})
    conn.close()
    resultado.sort(key=lambda o: (o["data_vencimento"], o["ativo"]))
    return resultado


def calcular_saldo_projetado(data_limite: date | None = None) -> dict:
    """
    Projeção do saldo até data_limite (padrão: último dia do mês atual):
      saldo atual − gastos não pagos (inclui vencidos; sem a categoria Investimento)
      e, separado, o efeito se as opções do Wheel que vencem no período forem exercidas
      (PUT: sai strike × qtd; CALL: entra strike × qtd). Aportes não pagos vêm só como informação.
    """
    hoje = date.today()
    if data_limite is None:
        data_limite = date(hoje.year, hoje.month, calendar.monthrange(hoje.year, hoje.month)[1])
    limite_iso = data_limite.isoformat()

    conn = conectar()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM gastos WHERE pago = 0 AND data_vencimento <= ?", (limite_iso,))
    pendentes = [dict(r) for r in cursor.fetchall()]
    conn.close()
    gastos = [g for g in pendentes if not eh_investimento(g["categoria"])]
    aportes = [g for g in pendentes if eh_investimento(g["categoria"])]

    wheel = listar_wheel_abertas_ate(data_limite)
    puts = sum(o["strike"] * o["quantidade"] for o in wheel if o["tipo_opcao"] == "PUT")
    calls = sum(o["strike"] * o["quantidade"] for o in wheel if o["tipo_opcao"] == "CALL")

    saldo = obter_saldo_corretora()
    total_gastos = sum(g["valor"] for g in gastos)
    sem_exercicio = saldo - total_gastos
    return {
        "data_limite": limite_iso,
        "saldo_atual": round(saldo, 2),
        "gastos_pendentes": round(total_gastos, 2),
        "qtd_gastos": len(gastos),
        "gastos_vencidos": round(sum(g["valor"] for g in gastos if g["data_vencimento"] < hoje.isoformat()), 2),
        "puts_exercicio": round(puts, 2),
        "calls_exercicio": round(calls, 2),
        "qtd_puts": sum(1 for o in wheel if o["tipo_opcao"] == "PUT"),
        "qtd_calls": sum(1 for o in wheel if o["tipo_opcao"] == "CALL"),
        "projetado_sem_exercicio": round(sem_exercicio, 2),
        "projetado_com_exercicio": round(sem_exercicio - puts + calls, 2),
        "aportes_pendentes": round(sum(g["valor"] for g in aportes), 2),
        "qtd_aportes": len(aportes),
    }


# ---------- Proventos com quantidade e total (agenda, mês, recebidos) ----------

def _br_para_iso_ou_none(texto):
    try:
        return datetime.strptime((texto or "").strip(), "%d/%m/%Y").date().isoformat()
    except ValueError:
        return None


def listar_proventos_com_quantidades() -> list[dict]:
    """
    Todos os proventos registrados, com a quantidade que dá direito e o total:
      - data com já passou: quantidade que você tinha no fim da data com (pelos lotes);
      - data com futura: quantidade de hoje (estimado=True -- vale se você mantiver a posição).
    Campos: ticker, classe, tipo, data_com, pagamento (ISO), valor, qtd, total, estimado,
            recebido (pagamento <= hoje), qtd_atual.
    """
    conn = conectar()
    lotes = defaultdict(list)
    for r in conn.execute("SELECT ticker, operacao, data_compra, quantidade FROM lotes_ativos ORDER BY data_compra"):
        lotes[r["ticker"]].append(dict(r))
    classes = {r[0]: r[1] for r in conn.execute(
        "SELECT a.ticker, c.nome FROM ativos_cadastrados a JOIN classes_ativo c ON c.id = a.classe_id")}
    linhas = [dict(r) for r in conn.execute("SELECT ticker, tipo, data_com, pagamento, valor FROM proventos")]
    conn.close()

    def qtd_ate(ticker, dia):
        return max(0, sum(l["quantidade"] if l["operacao"] == "Compra" else -l["quantidade"]
                          for l in lotes.get(ticker, ()) if dia is None or l["data_compra"] <= dia))

    hoje = date.today().isoformat()
    qtd_atual = {t: qtd_ate(t, None) for t in lotes}
    resultado = []
    for p in linhas:
        com = _br_para_iso_ou_none(p["data_com"])
        pag = _br_para_iso_ou_none(p["pagamento"])
        if not pag or p["valor"] is None:
            continue
        estimado = com is None or com >= hoje
        qtd = qtd_atual.get(p["ticker"], 0) if estimado else qtd_ate(p["ticker"], com)
        resultado.append({
            "ticker": p["ticker"], "classe": classes.get(p["ticker"], "-"), "tipo": p["tipo"] or "-",
            "data_com": com, "pagamento": pag, "valor": p["valor"], "qtd": qtd,
            "total": qtd * p["valor"], "estimado": estimado, "recebido": pag <= hoje,
            "qtd_atual": qtd_atual.get(p["ticker"], 0),
        })
    resultado.sort(key=lambda x: (x["pagamento"], x["ticker"]))
    return resultado
