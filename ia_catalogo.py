"""
Categorização do catálogo da aba Explorar Ativos com o Claude.

O scraping (Fundamentus) traz ticker, nome e, para parte das ações, o setor. A IA completa só o
que ele não resolve:
  - setor das ações que a Fundamentus deixa sem setor ("Outros") e revisão dos demais;
  - tipo de cada FII (Tijolo, Papel, Híbrido, Fundo de fundos, Fiagro) -- o "segmento" da
    Fundamentus não é confiável;
  - nome comercial legível quando o scraping traz só a sigla ou a razão social em maiúsculas;
  - renda fixa: o tipo (Tesouro Selic, Tesouro IPCA+, prefixado, CDI, crédito privado) e quanto rende
    (ex.: "IPCA + 7,1% a.a.", "CDI + 0,8% a.a.", "100% Selic") -- coluna "Empresa/Rendimento".

O resultado vai para colunas próprias (setor_ia, empresa_ia...): o original nunca é apagado e o
botão "Usar correções da IA" alterna entre os dois. Só tickers, nomes e setores públicos são
enviados. Sem chave da API, o pedido vai pela Ponte Claude (sem busca na web), como na Comparação.
"""

import json
from datetime import datetime

import ia_classificacao as ia
from catalogo_ativos import CATALOGO
from database import listar_catalogo_ativos, salvar_ia_catalogo
from fundamentus import SETORES_CATALOGO, SETOR_FII_GENERICO

# Setores aceitos: os da planilha original + os da Fundamentus já traduzidos + alguns que a
# Fundamentus usa sem tradução. Fixos para o filtro de setor não virar uma lista solta.
SETORES_ACAO = sorted(
    {s for _, _, s, tipo in CATALOGO if tipo in ("Ação BR", "BDR")}
    | set(SETORES_CATALOGO.values())
    | {"Agropecuária", "Químicos", "Mídia", "Viagens e Lazer", "Utilidades Domésticas",
       "Holdings Diversificadas", "Serviços Diversos", "Outros"}
)
SETORES_FII = ["FII - Tijolo", "FII - Papel", "FII - Híbrido", "FII - Fundo de fundos", "FII - Fiagro"]
SETOR_RENDA_FIXA = "Renda Fixa"  # genérico (scraping/planilha); a IA detalha num dos abaixo
SETORES_RENDA_FIXA = [
    "Renda Fixa - Tesouro Selic",      # LFT / Tesouro Selic
    "Renda Fixa - Tesouro IPCA+",      # NTN-B / IMA-B
    "Renda Fixa - Tesouro Prefixado",  # LTN, NTN-F / IRF-M, IDKA pré
    "Renda Fixa - CDI",                # DI, caixa, compromissadas
    "Renda Fixa - Crédito Privado",    # debêntures, CRI/CRA, infraestrutura
    "Renda Fixa - Multiestratégia",    # mistura de indexadores
]
SETORES_ETF = ["ETF - Renda Variável"] + SETORES_RENDA_FIXA

TAMANHO_LOTE_API = 120
TAMANHO_LOTE_PONTE = 200
BUSCAS_POR_LOTE = 5
BUSCAS_EXTRAS_RENDA_FIXA = 15  # taxas atuais (IPCA+, CDI+...) pedem pesquisa
ESFORCO = "low"  # classificar setor é tarefa simples; poupa tokens

_TXT = {"type": "string"}
_TXT_OU_NULO = {"anyOf": [{"type": "string"}, {"type": "null"}]}
FERRAMENTA = {
    "name": "registrar_catalogo",
    "description": "Registra a classificação de todos os ativos enviados. Chame uma única vez, no fim.",
    "strict": True,
    "input_schema": ia._objeto({
        "ativos": {"type": "array", "items": ia._objeto({
            "ticker": _TXT,
            "setor": {"type": "string", "enum": SETORES_ACAO + SETORES_FII + SETORES_ETF},
            "empresa": _TXT,
            "rendimento": _TXT_OU_NULO,
            "justificativa": _TXT,
        })},
    }),
}

_REGRAS = f"""Para cada ativo:
- setor: Ação BR e BDR -> um de: {" | ".join(SETORES_ACAO)}.
  Classifique pelo negócio que gera a receita (ex.: banco = Bancos; seguradora ou holding de seguros = Seguros;
  transmissão/geração/distribuição de energia = Energia Elétrica; siderurgia ou mineração = Mineração e Siderurgia;
  incorporadora = Construção Civil; locadora, ferrovia, porto ou aérea = Locação/Logística/Transporte).
  Use "Outros" só se não reconhecer a empresa.
  FII -> um de: {" | ".join(SETORES_FII)} (pelo mandato: imóveis físicos = Tijolo; CRIs/títulos = Papel;
  mistura relevante = Híbrido; cotas de outros FIIs = Fundo de fundos; Fiagro = cadeia do agronegócio).
  BDR de ETF (nome com "DRE", ticker final 39) -> como ETF abaixo.
  ETF -> "ETF - Renda Variável" (ações, exterior, ouro, cripto) ou, se for de renda fixa, um de:
  {" | ".join(SETORES_RENDA_FIXA)}.
  Renda Fixa (título ou fundo) -> um de: {" | ".join(SETORES_RENDA_FIXA)}.
  Tesouro Selic = LFT; Tesouro IPCA+ = NTN-B/IMA-B; Tesouro Prefixado = LTN/NTN-F/IRF-M; CDI = DI/caixa;
  Crédito Privado = debêntures, CRI/CRA, infraestrutura; Multiestratégia = mistura de indexadores.
- empresa: nome comercial curto e legível (ex.: "Itaú Unibanco", "Pátria Log", "Investo Tesouro Selic");
  se não souber, repita o enviado.
- rendimento: só para renda fixa (nos outros, null). Quanto rende hoje, no formato do indexador:
  "100% Selic", "IPCA + 7,1% a.a.", "CDI + 0,8% a.a.", "Prefixado 13,4% a.a.". Para ETF de renda fixa, use a
  taxa média da carteira/índice (ex.: IMA-B, NTN-B 2035). Se não tiver a taxa atual com segurança, informe só o
  indexador (ex.: "IPCA + taxa da NTN-B 2035", "CDI +") -- nunca invente o número.
- justificativa: uma frase curta.
O setor enviado pode estar errado ou genérico. Inclua todos os ativos enviados, com o mesmo ticker."""

SISTEMA = f"""Você organiza o catálogo de ativos da B3 de um investidor pessoa física brasileiro.
O app já obteve por scraping o ticker, o nome e, quando a fonte informa, o setor.
{_REGRAS}
Pesquise na web os ativos que você não reconhecer e as taxas atuais da renda fixa (uma busca pode cobrir
vários títulos, ex.: "taxas Tesouro Direto hoje"); cite a data da taxa na justificativa.
Não invente: na dúvida, "Outros" no setor e só o indexador no rendimento.
No fim, chame registrar_catalogo uma única vez."""

TAREFA_PONTE = f"""Classifique os ativos do catálogo de um investidor brasileiro (dados públicos da B3).
{_REGRAS}
Sem acesso à web: no rendimento, informe só o indexador quando não souber a taxa atual com segurança.
Formato: {{"ativos": [{{"ticker": "", "setor": "", "empresa": "", "rendimento": null, "justificativa": ""}}]}}"""


def _validos_para(tipo: str) -> list[str]:
    if tipo == "FII":
        return SETORES_FII
    if tipo == "ETF":
        return SETORES_ETF
    if tipo == "Renda Fixa":
        return SETORES_RENDA_FIXA
    if tipo == "Outro":
        return SETORES_ACAO + SETORES_FII + SETORES_ETF
    if tipo == "BDR":  # há BDRs de ações e BDRs de ETFs (os "...DRE" terminados em 39)
        return SETORES_ACAO + SETORES_ETF
    return SETORES_ACAO


def eh_renda_fixa(setor: str | None) -> bool:
    return bool(setor) and setor.startswith(SETOR_RENDA_FIXA)


def pendentes(itens: list[dict]) -> list[dict]:
    """Ainda sem sugestão da IA e sem setor útil: "Outros", FIIs no genérico e renda fixa sem detalhe."""
    return [i for i in itens if i.get("setor_ia") in (None, "", SETOR_RENDA_FIXA)
            and (i.get("setor_original") in (None, "", "Outros", SETOR_FII_GENERICO, SETOR_RENDA_FIXA))]


def _pedido(itens: list[dict]) -> list[dict]:
    return [{"ticker": i["ticker"], "tipo": i["tipo"], "empresa": i.get("empresa_original") or "",
             "setor_atual": i.get("setor_original") or ""} for i in itens]


def _filtrar(resposta, enviados: dict) -> dict:
    """Aceita só tickers enviados e setores válidos para o tipo do ativo."""
    resultado = {}
    for a in (resposta or {}).get("ativos") or []:
        if not isinstance(a, dict):
            continue
        ticker = str(a.get("ticker") or "").strip().upper()
        item = enviados.get(ticker)
        if not item or a.get("setor") not in _validos_para(item["tipo"]):
            continue
        empresa = str(a.get("empresa") or "").strip()
        rendimento = str(a.get("rendimento") or "").strip()
        resultado[ticker] = {
            "setor": a["setor"],
            "empresa": empresa if empresa and empresa != (item.get("empresa_original") or "") else None,
            "rendimento": rendimento if rendimento and eh_renda_fixa(a["setor"]) else None,
            "justificativa": str(a.get("justificativa") or "").strip() or None,
        }
    return resultado


def _buscas_para(lote: list[dict]) -> int:
    renda_fixa = sum(1 for i in lote if eh_renda_fixa(i.get("setor_original")) or i.get("tipo") == "Renda Fixa")
    return BUSCAS_POR_LOTE + (BUSCAS_EXTRAS_RENDA_FIXA if renda_fixa else 0)


def numero_de_lotes(n: int) -> int:
    tamanho = TAMANHO_LOTE_PONTE if ia.usar_ponte() else TAMANHO_LOTE_API
    return max(1, -(-n // tamanho))


def categorizar(tickers: list[str], callback=None) -> dict:
    """
    Classifica os tickers do catálogo em lotes, gravando cada lote assim que volta (se a internet
    cair no meio, o que já veio fica salvo). Retorna {"enviados", "classificados", "buscas", "tokens",
    "via_ponte", "erro"} -- "erro" vem preenchido se parou no meio.
    """
    avisar = callback or (lambda texto: None)
    por_ticker = {i["ticker"]: i for i in listar_catalogo_ativos()}
    itens = [por_ticker[t] for t in tickers if t in por_ticker]
    # renda fixa junta nos mesmos lotes: só eles ganham a cota extra de buscas (taxas atuais)
    itens.sort(key=lambda i: not (eh_renda_fixa(i.get("setor_original")) or i.get("tipo") == "Renda Fixa"))
    ponte = ia.usar_ponte()
    tamanho = TAMANHO_LOTE_PONTE if ponte else TAMANHO_LOTE_API
    lotes = [itens[k:k + tamanho] for k in range(0, len(itens), tamanho)]
    total = {"enviados": len(itens), "classificados": 0, "buscas": 0,
             "tokens": {"entrada": 0, "saida": 0}, "via_ponte": ponte, "erro": None}
    hoje = datetime.now().strftime("%d/%m/%Y")

    for n, lote in enumerate(lotes, 1):
        enviados = {i["ticker"]: i for i in lote}
        prefixo = f"Lote {n}/{len(lotes)}"
        try:
            if ponte:
                from claude_ponte import perguntar
                avisar(f"{prefixo}: pedido enviado -- abra a Ponte Claude e clique em Responder.")
                try:
                    resposta = perguntar(TAREFA_PONTE, {"ativos": _pedido(lote)}, formato="json", espera=900)
                except TimeoutError:
                    raise ia.ErroIA("A Ponte Claude não respondeu em 15 minutos.")
                except RuntimeError as e:
                    raise ia.ErroIA(f"Ponte Claude: {e}")
            else:
                resposta, uso, buscas = ia.chamar_com_ferramenta(
                    SISTEMA,
                    f"Hoje é {hoje}. Ativos (JSON):\n{json.dumps(_pedido(lote), ensure_ascii=False)}",
                    FERRAMENTA, max_buscas=_buscas_para(lote), esforco=ESFORCO, max_tokens=32000,
                    callback=avisar, aviso=f"{prefixo}: Claude classificando {len(lote)} ativos...")
                total["buscas"] += buscas
                total["tokens"]["entrada"] += uso["entrada"]
                total["tokens"]["saida"] += uso["saida"]
        except ia.ErroIA as e:
            total["erro"] = f"{prefixo}: {e}"
            break
        resultado = _filtrar(resposta, enviados)
        salvar_ia_catalogo(resultado)
        total["classificados"] += len(resultado)
    return total
