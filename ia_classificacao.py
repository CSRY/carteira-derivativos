"""
Categorização e correções da aba Comparação com a API do Claude.

A IA só preenche o que NÃO dá para obter por scraping:
  - categoria setorial de cada ação (decide quais indicadores não fazem sentido) e tipo de cada FII;
  - Basileia, inadimplência e índice de eficiência (bancos); índice combinado (seguradoras);
  - consenso de lucro projetado e correção de payout distorcido, quando houver fonte;
  - índice de referência, taxa de administração e patrimônio dos ETFs;
  - taxa real do Tesouro IPCA+ (a API pública do Tesouro foi desativada).

Credencial: a chave salva no app (Configurar chave) ou, se vazia, a do ambiente
(ANTHROPIC_API_KEY ou o login feito com `ant auth login`).

Sem chave salva nem ANTHROPIC_API_KEY, o pedido vai pelo app Ponte Claude (claude_ponte.py), que usa a
conta do Claude. A ponte não busca na web: só classifica, e mantém os números com fonte já salvos.
"""

import json
import os
from datetime import datetime

import comparacao_dados as cd
from database import obter_configuracao, salvar_configuracao

MODELO = "claude-opus-5-5"
ESFORCO = "medium"
MAX_BUSCAS = 25
MAX_RETOMADAS = 5
CHAVE_CONFIG_API = "anthropic_api_key"

_NUM = {"anyOf": [{"type": "number"}, {"type": "null"}]}
_TXT = {"anyOf": [{"type": "string"}, {"type": "null"}]}


def _objeto(propriedades: dict) -> dict:
    return {"type": "object", "properties": propriedades, "required": list(propriedades),
            "additionalProperties": False}


FERRAMENTA = {
    "name": "registrar_analise",
    "description": "Registra no app o resultado final da análise de todos os ativos. Chame uma única vez, no fim.",
    "strict": True,
    "input_schema": _objeto({
        "acoes": {"type": "array", "items": _objeto({
            "ticker": {"type": "string"},
            "categoria": {"type": "string", "enum": cd.CATEGORIAS_ACAO},
            "justificativa": {"type": "string"},
            "basileia_pct": _NUM,
            "inadimplencia_pct": _NUM,
            "eficiencia_pct": _NUM,
            "indice_combinado_pct": _NUM,
            "lucro_projetado_bilhoes": _NUM,
            "lucro_projetado_fonte": _TXT,
            "payout_pct": _NUM,
            "payout_motivo": _TXT,
            "fontes": {"type": "array", "items": {"type": "string"}},
        })},
        "fiis": {"type": "array", "items": _objeto({
            "ticker": {"type": "string"},
            "tipo": {"type": "string", "enum": cd.CATEGORIAS_FII},
            "justificativa": {"type": "string"},
        })},
        "etfs": {"type": "array", "items": _objeto({
            "ticker": {"type": "string"},
            "indice": {"type": "string", "enum": list(cd.INDICES_ETF)},
            "indice_nome": {"type": "string"},
            "taxa_adm_pct": _NUM,
            "patrimonio_milhoes": _NUM,
            "fontes": {"type": "array", "items": {"type": "string"}},
        })},
        "tesouro_ipca": _objeto({
            "titulo": {"type": "string"},
            "taxa_real_pct": _NUM,
            "data": {"type": "string"},
            "fonte": {"type": "string"},
        }),
    }),
}

FERRAMENTA_BUSCA = {"type": "web_search_20260318", "name": "web_search", "max_uses": MAX_BUSCAS}

SISTEMA = """Você é um analista de ações brasileiro que ajuda um investidor pessoa física a organizar a própria carteira.
O app já obteve por scraping (Fundamentus, Yahoo, BCB, IBGE) cotações, múltiplos, margens, lucros e dividendos.
Seu trabalho é só o que o scraping não resolve:

1. Categoria setorial de cada ação, para o app esconder indicadores que não fazem sentido:
   Bancos | Seguradoras | Elétricas e saneamento | Commodities | Varejo | Indústria | Tecnologia e crescimento | Outros.
   Classifique pelo negócio que gera o lucro (ex.: holding de seguros ligada a banco = Seguradoras; papel e celulose,
   mineração, petróleo, siderurgia, açúcar/etanol e proteína = Commodities; transmissão e geração de energia = Elétricas
   e saneamento). A categoria automática enviada vem do subsetor do Fundamentus e pode estar errada.
2. Bancos: índice de Basileia, inadimplência acima de 90 dias e índice de eficiência do último trimestre divulgado.
   Seguradoras: índice combinado do último trimestre. Use o release de resultados ou o IF.data do Banco Central.
   Deixe null para as outras categorias e quando não encontrar.
3. Lucro projetado: só preencha (em R$ bilhões, próximos 12 meses ou ano corrente) quando achar consenso de mercado
   ou guidance publicado, citando a fonte; senão null. Payout: só preencha (%) quando o enviado estiver claramente
   distorcido (lucro não recorrente, prejuízo, política de dividendos conhecida diferente), explicando o motivo; senão null.
4. FIIs: tipo Tijolo, Papel, Híbrido ou Fundo de fundos, pelo mandato e pela composição da carteira.
5. ETFs: índice de referência (CDI, IBOV, SP500, BTC ou OUTRO), o nome do índice, taxa de administração (% a.a.)
   e patrimônio líquido (R$ milhões).
6. A taxa real atual do Tesouro IPCA+ (sem juros semestrais) de vencimento mais próximo de 2032-2035.

Não invente números: tudo que vier de dados precisa ter fonte; se não encontrar, use null.
Agrupe as buscas (vários bancos ou ETFs por busca quando possível) para gastar poucas.
No fim, chame a ferramenta registrar_analise uma única vez com todos os ativos enviados."""


def obter_chave_api() -> str | None:
    return obter_configuracao(CHAVE_CONFIG_API) or None


def salvar_chave_api(chave: str | None):
    salvar_configuracao(CHAVE_CONFIG_API, (chave or "").strip())


def usar_ponte() -> bool:
    return not (obter_chave_api() or os.environ.get("ANTHROPIC_API_KEY"))


def _cliente():
    import anthropic
    chave = obter_chave_api()
    return anthropic.Anthropic(api_key=chave, timeout=900) if chave else anthropic.Anthropic(timeout=900)


def _resumo_para_ia() -> dict:
    """Só o necessário para a IA decidir: nada de quantidades, preço médio ou valores da carteira."""
    acoes, _ = cd.carregar_dados("acao")
    fiis, _ = cd.carregar_dados("fii")
    calc = cd.calcular_indicadores_acoes()["linhas"]

    def r(v, n=3):
        return round(v, n) if isinstance(v, float) else v

    return {
        "acoes": [{
            "ticker": t, "empresa": (acoes.get(t) or {}).get("empresa"),
            "setor": (acoes.get(t) or {}).get("setor"), "subsetor": (acoes.get(t) or {}).get("subsetor"),
            "categoria_automatica": cd.categoria_automatica_acao((acoes.get(t) or {}).get("subsetor"),
                                                                 (acoes.get(t) or {}).get("setor")),
            "lucro_12m_bilhoes": r((acoes.get(t) or {}).get("lucro_12m", 0) / 1e9 if (acoes.get(t) or {}).get("lucro_12m") else None),
            "payout_medio_pct": r(calc.get(t, {}).get("payout") * 100 if calc.get(t, {}).get("payout") is not None else None, 1),
            "roe_pct": r(calc.get(t, {}).get("roe") * 100 if calc.get(t, {}).get("roe") is not None else None, 1),
        } for t in cd.tickers_acoes_em_carteira()],
        "fiis": [{
            "ticker": t, "nome": (fiis.get(t) or {}).get("nome"),
            "segmento": (fiis.get(t) or {}).get("segmento_fundamentus"),
            "mandato": (fiis.get(t) or {}).get("mandato"),
            "imoveis_pl_pct": r((fiis.get(t) or {}).get("imoveis_pl") * 100 if (fiis.get(t) or {}).get("imoveis_pl") is not None else None, 1),
            "tipo_automatico": cd.tipo_automatico_fii(fiis.get(t) or {}),
        } for t in cd.tickers_fiis_em_carteira()],
        "etfs": [{"ticker": t, "indice_automatico": cd._indice_automatico_etf(t)} for t in cd.tickers_etfs_em_carteira()],
    }


class ErroIA(Exception):
    pass


def chamar_com_ferramenta(sistema: str, texto: str, ferramenta: dict, max_buscas: int = MAX_BUSCAS,
                          esforco: str = ESFORCO, max_tokens: int = 16000, callback=None,
                          aviso: str = "Claude trabalhando...") -> tuple[dict, dict, int]:
    """
    Conversa com o Claude (com busca na web, se max_buscas > 0) até ele chamar `ferramenta`.
    Retorna (entrada_da_ferramenta, {"entrada", "saida"} tokens, nº de buscas). Erros viram ErroIA.
    """
    import anthropic

    ferramentas = ([{**FERRAMENTA_BUSCA, "max_uses": max_buscas}] if max_buscas else []) + [ferramenta]
    mensagens = [{"role": "user", "content": texto}]
    cliente = _cliente()
    resultado, retomadas, lembretes, buscas = None, 0, 0, 0
    uso = {"entrada": 0, "saida": 0}
    try:
        while resultado is None:
            if callback:
                callback(aviso)
            resposta = cliente.beta.messages.create(
                model=MODELO,
                max_tokens=max_tokens,
                system=sistema,
                messages=mensagens,
                tools=ferramentas,
                tool_choice={"type": "auto"},
                output_config={"effort": esforco},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            uso["entrada"] += getattr(resposta.usage, "input_tokens", 0) or 0
            uso["saida"] += getattr(resposta.usage, "output_tokens", 0) or 0
            servidor = getattr(resposta.usage, "server_tool_use", None)
            buscas += (getattr(servidor, "web_search_requests", 0) or 0) if servidor else 0

            if resposta.stop_reason == "refusal":
                raise ErroIA("O Claude recusou o pedido.")
            for bloco in resposta.content:
                if bloco.type == "tool_use" and bloco.name == ferramenta["name"]:
                    resultado = bloco.input
            if resultado is not None:
                break
            mensagens.append({"role": "assistant", "content": resposta.content})
            if resposta.stop_reason == "pause_turn":
                retomadas += 1
                if retomadas > MAX_RETOMADAS:
                    raise ErroIA("A pesquisa não terminou após várias retomadas.")
                continue
            if resposta.stop_reason == "max_tokens":
                raise ErroIA("A resposta passou do limite de tamanho. Tente de novo.")
            lembretes += 1
            if lembretes > 1:
                raise ErroIA("O Claude terminou sem registrar a análise.")
            mensagens.append({"role": "user", "content": f"Agora chame {ferramenta['name']} com o resultado completo."})
    except anthropic.AuthenticationError:
        raise ErroIA("Chave da API inválida ou ausente. Use 'Configurar chave' ou faça `ant auth login`.")
    except anthropic.RateLimitError:
        raise ErroIA("Limite de uso da API atingido. Tente de novo em alguns minutos.")
    except anthropic.APIStatusError as e:
        raise ErroIA(f"Erro da API ({e.status_code}): {getattr(e, 'message', e)}")
    except anthropic.APIConnectionError:
        raise ErroIA("Sem conexão com a API do Claude.")
    except TypeError as e:  # credencial ausente: o SDK não acha chave nem login
        if "api_key" in str(e) or "auth" in str(e).lower():
            raise ErroIA("Nenhuma credencial encontrada. Use 'Configurar chave' ou faça `ant auth login`.")
        raise
    return resultado, uso, buscas


def analisar_carteira(callback=None) -> dict:
    """
    Chama o Claude (com busca na web) e salva o resultado. Retorna
    {"acoes": n, "fiis": n, "etfs": n, "tesouro": {...}|None, "buscas": n, "custo_tokens": {...}}.
    """
    if usar_ponte():
        return _analisar_pela_ponte(callback)

    pedido = _resumo_para_ia()
    hoje = datetime.now().strftime("%d/%m/%Y")
    resultado, uso, buscas = chamar_com_ferramenta(
        SISTEMA, f"Hoje é {hoje}. Ativos da carteira (JSON):\n{json.dumps(pedido, ensure_ascii=False)}",
        FERRAMENTA, callback=callback, aviso="Claude pesquisando (busca na web)... pode levar alguns minutos.")
    return _salvar(resultado, pedido, uso, buscas)


TAREFA_PONTE = f"""Classifique os ativos da carteira de um investidor brasileiro.
- acoes: categoria setorial pelo negócio que gera o lucro. Use exatamente uma de: {" | ".join(cd.CATEGORIAS_ACAO)}.
  Holding de seguros ligada a banco = Seguradoras; papel e celulose, mineração, petróleo, siderurgia, açúcar/etanol
  e proteína = Commodities; transmissão e geração de energia = Elétricas e saneamento.
- fiis: tipo pelo mandato e pela composição. Use exatamente um de: {" | ".join(cd.CATEGORIAS_FII)}.
- etfs: índice de referência. Use exatamente um de: {" | ".join(cd.INDICES_ETF)}; em indice_nome, o nome do índice.
A classificação automática enviada pode estar errada. Justificativas em uma frase, sem citar números.
Inclua todos os ativos enviados. Formato:
{{"acoes": [{{"ticker": "", "categoria": "", "justificativa": ""}}],
 "fiis": [{{"ticker": "", "tipo": "", "justificativa": ""}}],
 "etfs": [{{"ticker": "", "indice": "", "indice_nome": ""}}]}}"""


def _analisar_pela_ponte(callback=None) -> dict:
    from claude_ponte import perguntar

    pedido = _resumo_para_ia()
    if callback:
        callback("Pedido enviado: abra a Ponte Claude e clique em Responder.")
    try:
        r = perguntar(TAREFA_PONTE, pedido, formato="json", espera=900)
    except TimeoutError:
        raise ErroIA("A Ponte Claude não respondeu em 15 minutos. Abra o app, ligue a ponte e tente de novo.")
    except RuntimeError as e:
        raise ErroIA(f"Ponte Claude: {e}")
    if not isinstance(r, dict):
        raise ErroIA("A Ponte Claude devolveu um formato inesperado. Tente de novo.")

    def mesclar(tipo, lista, campo, validas, campo_justificativa="justificativa"):
        """Troca só categoria e justificativa; os números com fonte já salvos continuam."""
        enviados = {a["ticker"] for a in pedido[lista]}
        salvos, _ = cd.carregar_dados(f"ia_{tipo}")
        novos = {}
        for a in r.get(lista) or []:
            if isinstance(a, dict) and a.get("ticker") in enviados and a.get(campo) in validas:
                categoria = validas[a[campo]]
                novos[a["ticker"]] = {**salvos.get(a["ticker"], {}), "categoria": categoria,
                                      "justificativa": a.get(campo_justificativa)}
        cd.salvar_resultado_ia(tipo, novos)
        return len(novos)

    return {"acoes": mesclar("acao", "acoes", "categoria", {c: c for c in cd.CATEGORIAS_ACAO}),
            "fiis": mesclar("fii", "fiis", "tipo", {c: c for c in cd.CATEGORIAS_FII}),
            "etfs": mesclar("etf", "etfs", "indice", cd.INDICES_ETF, "indice_nome"),
            "tesouro": None, "buscas": 0, "tokens": {"entrada": 0, "saida": 0}, "via_ponte": True}


def _pct(v):
    return v / 100 if v is not None else None


def _salvar(r: dict, pedido: dict, uso: dict, buscas: int) -> dict:
    validos = {k: {a["ticker"] for a in pedido[k]} for k in ("acoes", "fiis", "etfs")}
    acoes = {}
    for a in r.get("acoes") or []:
        if a["ticker"] not in validos["acoes"]:
            continue
        acoes[a["ticker"]] = {
            "categoria": a["categoria"], "justificativa": a.get("justificativa"),
            "basileia": _pct(a.get("basileia_pct")), "inadimplencia": _pct(a.get("inadimplencia_pct")),
            "eficiencia": _pct(a.get("eficiencia_pct")), "indice_combinado": _pct(a.get("indice_combinado_pct")),
            "lucro_projetado": a["lucro_projetado_bilhoes"] * 1e9 if a.get("lucro_projetado_bilhoes") is not None else None,
            "lucro_projetado_fonte": a.get("lucro_projetado_fonte"),
            "payout": _pct(a.get("payout_pct")), "payout_motivo": a.get("payout_motivo"),
            "fontes": a.get("fontes") or [],
        }
    fiis = {f["ticker"]: {"categoria": f["tipo"], "justificativa": f.get("justificativa")}
            for f in r.get("fiis") or [] if f["ticker"] in validos["fiis"]}
    etfs = {e["ticker"]: {
        "categoria": cd.INDICES_ETF.get(e["indice"], cd.INDICES_ETF["OUTRO"]),
        "justificativa": e.get("indice_nome"),
        "taxa_adm": _pct(e.get("taxa_adm_pct")),
        "patrimonio": e["patrimonio_milhoes"] * 1e6 if e.get("patrimonio_milhoes") is not None else None,
        "fontes": e.get("fontes") or [],
    } for e in r.get("etfs") or [] if e["ticker"] in validos["etfs"]}
    cd.salvar_resultado_ia("acao", acoes)
    cd.salvar_resultado_ia("fii", fiis)
    cd.salvar_resultado_ia("etf", etfs)
    tesouro = r.get("tesouro_ipca") or {}
    if tesouro.get("taxa_real_pct") is not None:
        salvar_configuracao("comparacao_tesouro_ia", json.dumps({
            "taxa": tesouro["taxa_real_pct"] / 100, "titulo": tesouro.get("titulo"),
            "data": tesouro.get("data"), "fonte": tesouro.get("fonte")}))
    return {"acoes": len(acoes), "fiis": len(fiis), "etfs": len(etfs), "tesouro": tesouro or None,
            "buscas": buscas, "tokens": uso}
