"""
Painel de indicadores (Comparação e Explorar Ativos): definições, explicações e linhas prontas para a tela.

As definições (indicadores, grupos, explicações, regras por categoria) e os textos de detalhe vêm
de comparacao_definicoes.py / comparacao_dados.py.
"""

import json
import math
from datetime import date, datetime

import comparacao_definicoes as ac
import comparacao_dados as cd
from database import obter_configuracao, salvar_configuracao

CLASSES = ("acao", "fii", "etf")

# formatador da aba Tk -> nome que a tela React entende
_FORMATOS = {ac._pct: "pct", ac._ipca_mais: "ipca", ac._moeda: "moeda", ac._bilhoes: "bilhoes",
             ac._milhoes: "milhoes", ac._numero: "numero", ac._inteiro: "inteiro", ac._vezes: "vezes"}

_DEF = {
    "acao": dict(indicadores=ac.INDICADORES_ACOES, explicacoes=ac.EXPLICACOES_ACOES, ignorar=cd.IGNORAR_ACAO,
                 so_para=cd.SO_PARA_ACAO, priorizar=cd.PRIORIZAR_ACAO, grafico_padrao="ret_real",
                 detalhe=ac._detalhe_acao, editaveis=True),
    "fii": dict(indicadores=ac.INDICADORES_FIIS, explicacoes=ac.EXPLICACOES_FIIS, ignorar=cd.IGNORAR_FII,
                so_para=cd.SO_PARA_FII, priorizar=cd.PRIORIZAR_FII, grafico_padrao="p_vp",
                detalhe=ac._detalhe_fii, editaveis=False),
    "etf": dict(indicadores=ac.INDICADORES_ETFS, explicacoes=ac.EXPLICACOES_ETFS, ignorar=cd.IGNORAR_ETF,
                so_para=cd.SO_PARA_ETF, priorizar=cd.PRIORIZAR_ETF, grafico_padrao="ret_12m",
                detalhe=ac._detalhe_etf, editaveis=True),  # só o NAV é editável
}


def _conjuntos(d: dict) -> dict:
    return {k: sorted(v) for k, v in d.items()}


def _ler_config(chave: str, padrao):
    try:
        return json.loads(obter_configuracao(chave) or "null") or padrao
    except ValueError:
        return padrao


def meta(classe: str, chave_config: str, colunas_fixas: list[tuple], explicacao: str) -> dict:
    d = _DEF[classe]
    indicadores = [{
        "chave": i["chave"], "rotulo": i["rotulo"], "grupo": i["grupo"], "padrao": i["padrao"],
        "editavel": i["editavel"] and d["editaveis"], "pct": i["pct"], "formato": _FORMATOS.get(i["formatar"], "numero"),
    } for i in d["indicadores"]]
    return {
        "classe": classe, "chave_config": chave_config, "explicacao": explicacao,
        "colunas_fixas": [{"chave": c, "rotulo": r} for c, r, _ in colunas_fixas],
        "indicadores": indicadores, "grafico_padrao": d["grafico_padrao"],
        "explicacoes": {k: {"sentido": s, "definicao": defi, "nota": nota} for k, (s, defi, nota) in d["explicacoes"].items()},
        "sentidos": ac.SENTIDOS,
        "ignorar": _conjuntos(d["ignorar"]), "so_para": _conjuntos(d["so_para"]), "priorizar": _conjuntos(d["priorizar"]),
        "preferidos": _ler_config(f"{chave_config}_indicadores", [i["chave"] for i in d["indicadores"] if i["padrao"]]),
        "desmarcados": _ler_config(f"{chave_config}_ativos_desmarcados", []),
    }


def salvar_preferencias(chave_config: str, indicadores: list[str] | None, desmarcados: list[str] | None):
    if indicadores is not None:
        salvar_configuracao(f"{chave_config}_indicadores", json.dumps(sorted(set(indicadores))))
    if desmarcados is not None:
        salvar_configuracao(f"{chave_config}_ativos_desmarcados", json.dumps(sorted(set(desmarcados))))


def _limpo(v):
    """Converte para JSON: conjuntos viram listas, NaN/inf viram None, datas viram texto."""
    if isinstance(v, dict):
        return {str(k): _limpo(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set, frozenset)):
        return [_limpo(x) for x in (sorted(v) if isinstance(v, (set, frozenset)) else v)]
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def linhas(classe: str, resultado: dict) -> dict:
    """Linhas do cálculo, cada uma com o texto de detalhe já montado (o mesmo da aba Tk)."""
    detalhe = _DEF[classe]["detalhe"]
    saida = []
    for t, l in resultado["linhas"].items():
        try:
            texto = detalhe(l)
        except Exception:  # detalhe é só texto auxiliar: um campo faltando não derruba a tabela
            texto = t
        if l.get("justificativa_ia"):
            texto += f"\n\n🤖 {l['justificativa_ia']}"
        if l.get("fontes_ia"):
            texto += "\n   Fontes: " + " · ".join(l["fontes_ia"][:3])
        if l.get("avisos"):
            texto += "\n\n⚠ " + "\n⚠ ".join(l["avisos"])
        linha = {k: v for k, v in l.items() if not callable(v)}
        linha["ticker"] = t
        linha["detalhe"] = texto.strip() or "—"
        linha.setdefault("manual", [])
        linha.setdefault("ia", [])
        linha.setdefault("avisos", [])
        saida.append(_limpo(linha))
    return {"linhas": saida, "ultima": resultado.get("ultima"), "ultima_ia": resultado.get("ultima_ia"),
            "ipca": _limpo(resultado.get("ipca")), "usar_ia": cd.usar_correcoes_ia()}


def _editar_nav(ticker: str, texto: str):
    """NAV do ETF: '164,62' (data do último preço salvo) ou '164,62 28/12/2026'. Vazio volta ao automático."""
    partes = (texto or "").replace("R$", "").split()
    if not partes:
        return cd.definir_nav_manual(ticker, None, None)
    try:
        nav = float(partes[0].replace(".", "").replace(",", ".") if "," in partes[0] else partes[0])
    except ValueError:
        raise ValueError("Digite o NAV por cota e, se quiser, a data (ex: 164,62 28/12/2026).")
    if nav <= 0:
        raise ValueError("O NAV precisa ser maior que zero.")
    if len(partes) > 1:
        d = partes[1].split("/")
        try:
            ano = int(d[2]) if len(d) > 2 else date.today().year
            data_nav = date(ano + 2000 if ano < 100 else ano, int(d[1]), int(d[0]))
        except (ValueError, IndexError):
            raise ValueError("Data inválida: use DD/MM/AAAA (ex: 164,62 28/12/2026).")
        if data_nav > date.today():
            raise ValueError("A data do NAV não pode ser no futuro.")
        data_iso = data_nav.isoformat()
    else:
        dados, _ = cd.carregar_dados("etf")
        data_iso = (dados.get(ticker) or {}).get("data")
        if not data_iso:  # ETF fora da carteira (Explorar)
            import dados_mercado
            data_iso = (dados_mercado.fonte("etf")[0].get(ticker) or {}).get("data")
        data_iso = data_iso or date.today().isoformat()
    cd.definir_nav_manual(ticker, nav, data_iso)


def editar_valor_acao(ticker: str, chave: str, texto: str):
    """Lucro projetado (R$ bi) ou payout (%) das ações; NAV dos ETFs. Vazio volta ao automático. ValueError -> 400."""
    if chave == "nav":
        return _editar_nav(ticker.upper(), texto)
    texto = (texto or "").replace(" ", "").replace("%", "").replace("R$", "").replace("bi", "")
    if chave not in ("lucro_proj", "payout"):
        raise ValueError("Só o lucro projetado e o payout podem ser digitados.")
    if not texto:
        valor = None
    else:
        try:
            n = float(texto.replace(".", "").replace(",", ".") if "," in texto else texto)
        except ValueError:
            raise ValueError("Lucro: em R$ bilhões (ex: 12,5). Payout: em % (ex: 45).")
        valor = n * 1e9 if chave == "lucro_proj" else n / 100
        if chave == "payout" and not 0 <= valor <= 2:
            raise ValueError("Payout: em % (ex: 45), entre 0 e 200.")
    cd.definir_valor_manual(ticker, "lucro_projetado" if chave == "lucro_proj" else "payout", valor)
