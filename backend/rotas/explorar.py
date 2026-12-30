"""Explorar Ativos: catálogo de referência, lista de margem, dados de mercado, indicadores e IA do catálogo."""

import os
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, File
from pydantic import BaseModel

import comparacao_dados as cd
import dados_mercado
from database import (
    listar_catalogo_ativos, listar_setores_catalogo, listar_tipos_catalogo, adicionar_ativo_catalogo_manual,
    remover_ativo_catalogo, catalogo_usar_ia, salvar_configuracao, obter_configuracao, CHAVE_CATALOGO_USAR_IA,
    importar_lista_margem, info_lista_margem, divergencias_margem_cadastrados, salvar_margem_opcoes_ativo,
    importar_catalogo_ativos, corrigir_tipos_catalogo,
)
from backend import tarefas
from backend.servicos import indicadores as ind
from backend.util import json_de

rotas = APIRouter(prefix="/explorar", tags=["explorar"])

TIPOS_PADRAO_MANUAL = ["Ação BR", "BDR", "ETF", "FII", "Renda Fixa", "Outro"]
CHAVE_ESCOPO = "explorar_escopo_indicadores"
PREMISSAS = "Premissas (Ke, taxa Bazin, Tesouro IPCA+, prêmio e método do lucro) e correções da IA: as da aba Comparação."
_EXPLICACOES = {
    "acao": ("Mesmos cálculos da Comparação: retorno esperado = D.Y. projetado + crescimento de Peter Lynch, em IPCA + X; "
             "Graham, Bazin e P/VP justo (bancos e seguradoras). Cotação e múltiplos da tabela geral do Fundamentus; lucro, "
             "dívida e nº de ações da página de cada ação; lucros e dividendos por ano do Yahoo. ⚠ = ainda estimado pelos "
             f"múltiplos. ✎ = dois cliques para digitar. {PREMISSAS} Não é recomendação."),
    "fii": ("Tabela geral e página de cada FII no Fundamentus. Tipo por imóveis ÷ patrimônio (ou pelo setor do catálogo, se "
            "a IA já o definiu). Vacância, cap rate e nº de imóveis não valem para papel e fundos de fundos. Preço teto = "
            f"rendimento 12m ÷ (Tesouro IPCA+ + prêmio). {PREMISSAS}"),
    "etf": ("Retornos pelos preços ajustados (Yahoo Finance), num único download para todos os ETFs; CDI do Banco Central. "
            "Sharpe = (retorno 12m − CDI) ÷ volatilidade. Taxa de administração e patrimônio só existem para os ETFs "
            "revisados pela IA na Comparação. Prêmio/desconto = preço ÷ NAV − 1 (mesma data); NAV automático do site "
            "das gestoras que publicam (Investo, Nu Asset, Hashdex); para os outros, dois cliques em NAV ✎ para "
            "digitar o do site da gestora."),
}
_COLUNAS = {
    "acao": [("categoria", "Categoria", 0), ("setor", "Setor", 0)],
    "fii": [("categoria", "Tipo", 0), ("segmento", "Segmento", 0)],
    "etf": [("categoria", "Índice", 0), ("moeda", "Moeda", 0)],
}
_CHAVES = {"acao": "explorar_acoes", "fii": "explorar_fiis", "etf": "explorar_etfs"}
_listas_margem: dict[str, tuple[float, list, str]] = {}


def _status_mercado() -> dict:
    r = dados_mercado.resumo()
    if not r["ultima"] and not r["acoes"]:
        texto = ("Ainda sem dados de mercado salvos. Clique em “Atualizar dados de mercado”: a primeira vez leva de 5 a "
                 "10 minutos (em segundo plano); depois, só o que mudou.")
    else:
        quando = datetime.fromisoformat(r["ultima"]).strftime("%d/%m/%Y %H:%M") if r["ultima"] else "—"
        texto = (f"Dados de mercado de {quando}: {r['acoes']} ações ({r['acoes_completas']} com a página de detalhes, "
                 f"{r['yahoo']} com histórico do Yahoo) · {r['fiis']} FIIs ({r['fiis_completos']} completos) · {r['etfs']} ETFs.")
    return {"texto": texto, "tem_dados": bool(r["ultima"]), **json_de(r)}


def _info_margem() -> dict:
    n, quando = info_lista_margem()
    return {"total": n, "data": quando}


@rotas.get("/meta")
def meta():
    escopo = obter_configuracao(CHAVE_ESCOPO)
    return {
        "paineis": {c: ind.meta(c, _CHAVES[c], _COLUNAS[c], _EXPLICACOES[c]) for c in ind.CLASSES},
        "escopo": escopo if escopo in ("marcados", "exibidos") else "marcados",
        "tipos_manual": TIPOS_PADRAO_MANUAL,
    }


@rotas.get("/catalogo")
def catalogo(setor: str = "Todos", tipo: str = "Todos", busca: str = "", so_margem: bool = False):
    import ia_catalogo
    itens = listar_catalogo_ativos(setor=setor, tipo=tipo, busca=busca.strip() or None, so_margem=so_margem)
    todos = listar_catalogo_ativos()
    classe = {i["ticker"]: dados_mercado.CLASSE_DO_TIPO.get(i.get("tipo")) for i in todos}
    saida = []
    for i in itens:
        if not i["ticker"]:
            continue
        i = dict(i)
        i["classe"] = classe.get(i["ticker"])
        saida.append(i)
    return {
        "itens": json_de(saida), "setores": listar_setores_catalogo(), "tipos": listar_tipos_catalogo(),
        "margem": _info_margem(), "usar_ia": catalogo_usar_ia(), "mercado": _status_mercado(),
        "classes": classe, "pendentes_ia": [i["ticker"] for i in ia_catalogo.pendentes(todos)], "total_catalogo": len(todos),
        "tarefas": {n: (lambda t: t.json() if t else None)(tarefas.em_andamento(n))
                    for n in ("dados_mercado", "catalogo_fundamentus", "ia_catalogo")},
    }


class Indicadores(BaseModel):
    classe: str
    tickers: list[str]
    so_com_dados: bool = False


@rotas.post("/indicadores")
def indicadores(p: Indicadores):
    if p.classe not in ind.CLASSES:
        raise HTTPException(404, "Classe inexistente.")
    todos = {i["ticker"]: i for i in listar_catalogo_ativos()}
    metodo = obter_configuracao("comparacao_metodo_lucro") or "ltm"
    r = dados_mercado.calcular(p.classe, sorted(set(p.tickers)), todos, metodo)
    if p.so_com_dados:  # na lista inteira, só quem tem dados (sem negócios = vazio)
        campo = "preco" if p.classe == "etf" else "cotacao"
        r["linhas"] = {t: l for t, l in r["linhas"].items() if l.get(campo) is not None}
    return ind.linhas(p.classe, r)


class Texto(BaseModel):
    valor: str


@rotas.put("/escopo")
def escopo(t: Texto):
    salvar_configuracao(CHAVE_ESCOPO, t.valor if t.valor in ("marcados", "exibidos") else "marcados")
    return {"ok": True}


class Ligado(BaseModel):
    ligado: bool


@rotas.put("/usar-ia")
def usar_ia(l: Ligado):
    salvar_configuracao(CHAVE_CATALOGO_USAR_IA, "1" if l.ligado else "0")
    return {"ok": True}


class Manual(BaseModel):
    ticker: str
    empresa: str | None = None
    setor: str
    tipo: str


@rotas.post("/catalogo")
def adicionar(m: Manual):
    t = m.ticker.strip().upper()
    if not t or not m.setor.strip() or not m.tipo.strip():
        raise HTTPException(400, "Preencha ao menos Ticker, Setor e Tipo.")
    adicionar_ativo_catalogo_manual(t, (m.empresa or "").strip() or t, m.setor.strip(), m.tipo.strip())
    return {"ok": True}


@rotas.delete("/catalogo/{ticker}")
def remover(ticker: str):
    remover_ativo_catalogo(ticker)
    return {"ok": True}


class Prioridade(BaseModel):
    prioridade: list[str] = []


@rotas.post("/mercado/atualizar")
def atualizar_mercado(p: Prioridade):
    prioridade = sorted(set(p.prioridade)) + sorted(cd.listar_ativos_em_carteira())

    def rodar(t):
        r = dados_mercado.atualizar(prioridade, t.informar, t.parar)
        if r["interrompido"]:
            return {"mensagem": "Atualização parada. O que já foi baixado ficou salvo; o próximo clique continua de onde parou."}
        if r["falhas"]:
            return {"mensagem": "Atualizado, mas algumas fontes falharam: " + "; ".join(f"{n}: {m[:160]}" for n, m in r["falhas"]),
                    "pendencias": True}
        return {"mensagem": "Dados de mercado atualizados."}

    return tarefas.iniciar("dados_mercado", rodar).json()


@rotas.post("/catalogo/atualizar")
def atualizar_catalogo():
    def rodar(t):
        import atualizacao_automatica
        return {"mensagem": f"Catálogo atualizado: {atualizacao_automatica.atualizar_catalogo(t.informar)}"}

    return tarefas.iniciar("catalogo_fundamentus", rodar).json()


# ---------- Lista de margem (planilha da corretora) ----------

@rotas.post("/lista-margem/analisar")
async def analisar_lista(arquivo: UploadFile = File(...)):
    import lista_margem
    sufixo = Path(arquivo.filename or "lista.xlsx").suffix or ".xlsx"
    with tempfile.NamedTemporaryFile(delete=False, suffix=sufixo) as f:
        f.write(await arquivo.read())
        caminho = f.name
    try:
        itens, ignoradas = lista_margem.ler_planilha(caminho)  # ValueError -> 400
    finally:
        try:
            os.unlink(caminho)
        except OSError:
            pass
    for k in [k for k, (quando, _, _) in _listas_margem.items() if time.time() - quando > 3600]:
        _listas_margem.pop(k, None)
    ident = uuid.uuid4().hex
    _listas_margem[ident] = (time.time(), itens, arquivo.filename or "")
    return {"id": ident, "nome": arquivo.filename, "total": len(itens), "ignoradas": ignoradas,
            "exemplos": [t for t, _, _ in itens[:6]]}


@rotas.post("/lista-margem/{ident}/confirmar")
def confirmar_lista(ident: str):
    import lista_margem
    if ident not in _listas_margem:
        raise HTTPException(404, "A leitura da planilha expirou. Escolha o arquivo de novo.")
    _, itens, _ = _listas_margem.pop(ident)
    r = importar_lista_margem(itens)
    catalogo = []
    for t, nome, isin in itens:
        tipo, setor = lista_margem.tipo_e_setor(t, nome, isin)
        catalogo.append((t, nome or t, setor, tipo))
    novos = importar_catalogo_ativos(catalogo)
    corrigir_tipos_catalogo()  # ETFs que tinham entrado como FII
    linhas = [f"Lista importada: {r['total']} ativo(s)."]
    if novos:
        linhas.append(f"{novos} deles não estavam no catálogo e foram incluídos.")
    if r["entraram"] and len(r["entraram"]) != r["total"]:
        linhas.append(f"Entraram: {', '.join(r['entraram'][:15])}" + ("..." if len(r["entraram"]) > 15 else ""))
    if r["sairam"]:
        linhas.append(f"Saíram: {', '.join(r['sairam'][:15])}" + ("..." if len(r["sairam"]) > 15 else ""))
    return {"linhas": linhas, "divergencias": divergencias_margem_cadastrados()}


class Sincronizar(BaseModel):
    marcar: list[str] = []
    desmarcar: list[str] = []


@rotas.post("/lista-margem/sincronizar")
def sincronizar(s: Sincronizar):
    for t in s.marcar:
        salvar_margem_opcoes_ativo(t, True)
    for t in s.desmarcar:
        salvar_margem_opcoes_ativo(t, False)
    return {"ok": True}


# ---------- IA do catálogo ----------

@rotas.get("/ia/info")
def ia_info():
    import ia_catalogo
    import ia_classificacao as ia
    return {"via_ponte": ia.usar_ponte(), "modelo": ia.MODELO, "lote_api": ia_catalogo.TAMANHO_LOTE_API,
            "lote_ponte": ia_catalogo.TAMANHO_LOTE_PONTE}


class Tickers(BaseModel):
    tickers: list[str]


@rotas.post("/ia")
def categorizar(p: Tickers):
    """Classificação do catálogo pelo Claude (API: cobrada na conta do usuário; ou pela Ponte Claude)."""
    if not p.tickers:
        raise HTTPException(400, "Não há ativos nessa opção.")

    def rodar(t):
        import ia_catalogo
        r = ia_catalogo.categorizar(p.tickers, t.informar)
        if r["classificados"]:
            salvar_configuracao(CHAVE_CATALOGO_USAR_IA, "1")
        msg = f"Classificados: {r['classificados']} de {r['enviados']} ativo(s)."
        if r.get("via_ponte"):
            msg += " Feito pela Ponte Claude, sem busca na web."
        else:
            tk = r["tokens"]
            msg += f" Buscas na web: {r['buscas']} · tokens: {tk['entrada']} de entrada, {tk['saida']} de saída."
        msg += " O setor original continua guardado: desligue “Usar correções da IA” para vê-lo."
        if r.get("erro"):
            return {"mensagem": f"{msg} Parou em: {r['erro']}. O que já foi classificado ficou salvo; rode de novo para continuar.",
                    "pendencias": True}
        return {"mensagem": msg}

    return tarefas.iniciar("ia_catalogo", rodar).json()
