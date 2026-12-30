"""
Definições dos indicadores da Comparação e do Explorar Ativos (sem interface):
formatadores, listas de indicadores por classe, sentido (maior/menor é melhor), explicações
e o texto de detalhe de cada ativo. Usado pelo backend (backend/servicos/indicadores.py).
"""

from datetime import datetime

import comparacao_dados as cd
from formatacao import numero_br, moeda_br

NAO_SE_APLICA = "não se aplica"

# ======================================================================================
# Formatadores
# ======================================================================================

def _pct(v):
    if v is None:
        return "—"
    return f"{numero_br(0.0 if abs(v) < 0.00005 else v * 100, 2)}%"


def _ipca_mais(v):
    return "—" if v is None else f"IPCA {'+' if v >= 0 else '−'} {numero_br(abs(v) * 100, 2)}%"


def _moeda(v):
    return "—" if v is None else moeda_br(v)


def _bilhoes(v):
    return "—" if v is None else f"R$ {numero_br(v / 1e9, 2)} bi"


def _milhoes(v):
    return "—" if v is None else f"R$ {numero_br(v / 1e6, 1)} mi"


def _numero(v):
    return "—" if v is None else numero_br(v, 2)


def _inteiro(v):
    return "—" if v is None else f"{v:.0f}"


def _vezes(v):
    return "—" if v is None else f"{numero_br(v, 2)}x"


def I(chave, rotulo, formatar, grupo, padrao=False, editavel=False, pct=False):
    """Indicador: chave, rótulo, formatador, grupo, marcado por padrão, editável (duplo clique), é percentual."""
    return {"chave": chave, "rotulo": rotulo, "formatar": formatar, "grupo": grupo,
            "padrao": padrao, "editavel": editavel, "pct": pct}


# A numeração (n) segue a lista de indicadores combinada com você
INDICADORES_ACOES = [
    I("lucro_proj", "Lucro projetado", _bilhoes, "Retorno esperado", True, True),
    I("lpa_proj", "LPA projetado", _moeda, "Retorno esperado"),
    I("payout", "Payout médio", _pct, "Retorno esperado", True, True, True),
    I("dpa_proj", "DPA projetado", _moeda, "Retorno esperado"),
    I("dy_proj", "D.Y. projetado", _pct, "Retorno esperado", True, pct=True),
    I("g_lynch", "Crescimento (Lynch)", _pct, "Retorno esperado", pct=True),
    I("ret_nominal", "Retorno nominal", _pct, "Retorno esperado", pct=True),
    I("ret_real", "Retorno real", _ipca_mais, "Retorno esperado", True, pct=True),

    I("cotacao", "Cotação", _moeda, "Múltiplos"),
    I("p_l", "P/L", _numero, "Múltiplos", True),
    I("p_vp", "P/VP", _numero, "Múltiplos", True),
    I("ev_ebitda", "EV/EBITDA", _numero, "Múltiplos", True),
    I("earnings_yield", "Earnings yield (EBIT/EV)", _pct, "Múltiplos", pct=True),
    I("peg", "PEG (P/L ÷ cresc. lucro)", _numero, "Múltiplos"),

    I("graham", "Preço Graham", _moeda, "Preço justo"),
    I("margem_graham", "Margem Graham", _pct, "Preço justo", True, pct=True),
    I("bazin", "Preço teto Bazin", _moeda, "Preço justo"),
    I("margem_bazin", "Margem Bazin", _pct, "Preço justo", True, pct=True),
    I("pvp_justo", "P/VP justo", _numero, "Preço justo"),
    I("preco_pvp_justo", "Preço pelo P/VP justo", _moeda, "Preço justo"),
    I("margem_pvp_justo", "Margem P/VP justo", _pct, "Preço justo", True, pct=True),

    I("roe", "ROE", _pct, "Rentabilidade e crescimento", True, pct=True),
    I("roic", "ROIC", _pct, "Rentabilidade e crescimento", True, pct=True),
    I("margem_ebit", "Margem EBIT", _pct, "Rentabilidade e crescimento", pct=True),
    I("margem_liquida", "Margem líquida", _pct, "Rentabilidade e crescimento", pct=True),
    I("cresc_receita_5a", "Cresc. receita 5a", _pct, "Rentabilidade e crescimento", True, pct=True),
    I("cresc_lucro", "Cresc. lucro (anual)", _pct, "Rentabilidade e crescimento", pct=True),

    I("div_liq_ebitda", "Dív. líq./EBITDA", _vezes, "Dívida e caixa", True),
    I("liquidez_corrente", "Liquidez corrente", _numero, "Dívida e caixa"),
    I("fcf_yield", "FCF ÷ valor de mercado", _pct, "Dívida e caixa", pct=True),

    I("dy_12m", "D.Y. 12m", _pct, "Dividendos", True, pct=True),
    I("payout_12m", "Payout 12m (D.Y.×P/L)", _pct, "Dividendos", pct=True),
    I("dpa_medio_5a", "Dividendo médio 5a", _moeda, "Dividendos"),

    I("basileia", "Basileia", _pct, "Do setor (IA)", True, pct=True),
    I("inadimplencia", "Inadimplência 90d", _pct, "Do setor (IA)", pct=True),
    I("eficiencia", "Índice de eficiência", _pct, "Do setor (IA)", pct=True),
    I("indice_combinado", "Índice combinado", _pct, "Do setor (IA)", True, pct=True),

    I("preco_medio", "Preço médio", _moeda, "Minha posição"),
    I("variacao_pm", "Cotação × preço médio", _pct, "Minha posição", True, pct=True),
    I("peso_carteira", "Peso na carteira", _pct, "Minha posição", pct=True),
]

INDICADORES_FIIS = [
    I("cotacao", "Cotação", _moeda, "Preço"),
    I("p_vp", "P/VP", _numero, "Preço", True),
    I("preco_teto", "Preço teto", _moeda, "Preço"),
    I("margem_teto", "Margem preço teto", _pct, "Preço", True, pct=True),
    I("dy_12m", "D.Y. 12m", _pct, "Rendimento", True, pct=True),
    I("dividendo_cota", "Rendimento por cota 12m", _moeda, "Rendimento"),
    I("ffo_yield", "FFO yield", _pct, "Rendimento", True, pct=True),
    I("rend_ffo", "Distribuído ÷ FFO", _pct, "Rendimento", True, pct=True),
    I("vacancia", "Vacância", _pct, "Imóveis", True, pct=True),
    I("cap_rate", "Cap rate", _pct, "Imóveis", True, pct=True),
    I("qtd_imoveis", "Nº de imóveis", _inteiro, "Imóveis", True),
    I("imoveis_pl", "Imóveis ÷ patrimônio", _pct, "Imóveis", pct=True),
    I("liquidez", "Liquidez diária", _milhoes, "Tamanho", True),
    I("valor_mercado", "Valor de mercado", _bilhoes, "Tamanho"),
]

INDICADORES_ETFS = [
    I("preco", "Preço", _numero, "Retorno"),
    I("ret_1m", "1 mês", _pct, "Retorno", pct=True),
    I("ret_3m", "3 meses", _pct, "Retorno", pct=True),
    I("ret_6m", "6 meses", _pct, "Retorno", pct=True),
    I("ret_12m", "12 meses", _pct, "Retorno", True, pct=True),
    I("ret_ano", "No ano", _pct, "Retorno", True, pct=True),
    I("vs_cdi", "12m − CDI", _pct, "Comparação (12 meses)", True, pct=True),
    I("vs_ibov", "12m − Ibovespa", _pct, "Comparação (12 meses)", True, pct=True),
    I("vs_indice", "12m − índice do ETF", _pct, "Comparação (12 meses)", True, pct=True),
    I("vol_12m", "Volatilidade 12m", _pct, "Risco", True, pct=True),
    I("queda_max_12m", "Queda máx. 12m", _pct, "Risco", pct=True),
    I("sharpe", "Sharpe (sobre o CDI)", _numero, "Risco", True),
    I("nav", "NAV (valor da cota)", _numero, "Preço × NAV", editavel=True),
    I("premio_nav", "Prêmio/desconto s/ NAV", _pct, "Preço × NAV", True, pct=True),
    I("taxa_adm", "Taxa de administração", _pct, "Custos e tamanho (IA)", True, pct=True),
    I("patrimonio", "Patrimônio", _milhoes, "Custos e tamanho (IA)"),
    I("liquidez", "Liquidez diária", _milhoes, "Custos e tamanho (IA)", True),
]


# ======================================================================================
# O que cada indicador representa e para que lado é melhor (texto abaixo do gráfico)
#   sentido: "maior" | "menor" | "faixa" (melhor numa faixa; a nota diz qual) | "neutro" (sem "melhor")
#   A mesma sigla pode ter leitura diferente em ações e em FIIs, por isso há um dicionário por classe.
# ======================================================================================

SENTIDOS = {
    "maior": "▲ Quanto MAIOR, melhor",
    "menor": "▼ Quanto MENOR, melhor",
    "faixa": "◆ Melhor dentro de uma faixa",
    "neutro": "● Não existe 'melhor' por si só",
}

EXPLICACOES_ACOES = {
    "lucro_proj": ("neutro", "Lucro líquido esperado para os próximos 12 meses: é a premissa que gera LPA, DPA e o retorno esperado.",
                   "Valor absoluto: não compara empresas de tamanhos diferentes. Confira se não há lucro extraordinário."),
    "lpa_proj": ("neutro", "Lucro por ação projetado = lucro projetado ÷ nº de ações.",
                 "Em reais por ação: só faz sentido comparado com a cotação (é o que o P/L faz)."),
    "payout": ("faixa", "Parte do lucro distribuída como dividendos e JCP (média dos últimos anos).",
               "Alto = mais dividendo hoje e menos crescimento; baixo = reinveste mais. Acima de 100% não se sustenta."),
    "dpa_proj": ("neutro", "Dividendo por ação projetado = LPA × payout.",
                 "Em reais por ação: compare pelo D.Y. projetado."),
    "dy_proj": ("maior", "Dividend yield projetado = DPA projetado ÷ cotação.",
                "Desde que o lucro e o payout projetados sejam sustentáveis."),
    "g_lynch": ("maior", "Crescimento sustentável do lucro (Peter Lynch) = ROE × (1 − payout): o lucro retido rendendo o ROE.",
                "Só vale se a empresa conseguir reinvestir com o mesmo ROE."),
    "ret_nominal": ("maior", "Retorno esperado ao ano = D.Y. projetado + crescimento.", ""),
    "ret_real": ("maior", "Retorno esperado acima da inflação (Fisher): (1 + nominal) ÷ (1 + IPCA 12m) − 1.",
                 "Compare com o Tesouro IPCA+: a ação deveria render mais, porque tem mais risco."),
    "cotacao": ("neutro", "Preço atual da ação.", ""),
    "p_l": ("menor", "Preço ÷ lucro por ação: quantos anos do lucro atual pagariam a ação.",
            "Negativo = prejuízo (não é 'barato'). Muito baixo pode ser lucro não recorrente ou risco alto."),
    "p_vp": ("menor", "Preço ÷ valor patrimonial por ação: quanto se paga por R$ 1 de patrimônio contábil.",
             "Em ações o patrimônio é contábil: empresa com ROE alto merece P/VP alto (compare com o P/VP justo nos bancos)."),
    "ev_ebitda": ("menor", "Valor da firma (valor de mercado + dívida líquida) ÷ EBITDA: preço da empresa inteira, com a dívida.",
                  "Melhor que o P/L para comparar empresas com dívidas diferentes. Não serve para bancos e seguradoras."),
    "earnings_yield": ("maior", "EBIT ÷ valor da firma: o 'rendimento' operacional da empresa pelo preço pago (inverso do EV/EBIT).", ""),
    "peg": ("menor", "P/L ÷ crescimento anual do lucro (em %): ajusta o P/L pelo crescimento.",
            "Abaixo de 1 costuma indicar crescimento barato. Vazio quando o lucro não cresceu."),
    "graham": ("neutro", "Preço justo de Graham = √(22,5 × LPA × VPA): combina lucro e patrimônio.",
               "É um preço: olhe a Margem Graham para comparar ativos."),
    "margem_graham": ("maior", "Quanto o preço de Graham está acima (+) ou abaixo (−) da cotação.",
                      "Positivo = cotação abaixo do preço justo. Pouco útil em empresas de crescimento."),
    "bazin": ("neutro", "Preço teto de Bazin = dividendo médio de 5 anos ÷ taxa mínima desejada.",
              "É um preço: olhe a Margem Bazin para comparar ativos."),
    "margem_bazin": ("maior", "Quanto o preço teto de Bazin está acima (+) ou abaixo (−) da cotação.",
                     "Positivo = a ação paga, em média, mais que a taxa escolhida. Feito para boas pagadoras estáveis."),
    "pvp_justo": ("neutro", "P/VP justo = (ROE − g) ÷ (Ke − g): o P/VP que o ROE da instituição justifica.",
                  "Compare com o P/VP atual: atual abaixo do justo = desconto. Só bancos e seguradoras."),
    "preco_pvp_justo": ("neutro", "Preço justo = P/VP justo × valor patrimonial por ação.",
                        "É um preço: olhe a Margem P/VP justo para comparar."),
    "margem_pvp_justo": ("maior", "Quanto o preço pelo P/VP justo está acima (+) ou abaixo (−) da cotação.", ""),
    "roe": ("maior", "Retorno sobre o patrimônio = lucro ÷ patrimônio líquido.",
            "ROE alto com dívida alta é menos valioso: veja junto Dív. líq./EBITDA."),
    "roic": ("maior", "Retorno sobre o capital investido (próprio + dívida): eficiência em transformar capital em lucro operacional.",
             "Acima do custo de capital (≈ Selic + prêmio) = cria valor."),
    "margem_ebit": ("maior", "Lucro operacional (EBIT) ÷ receita: quanto sobra de cada R$ 100 vendidos antes de juros e impostos.",
                    "Compare dentro do mesmo setor: varejo tem margens naturalmente menores que software."),
    "margem_liquida": ("maior", "Lucro líquido ÷ receita: quanto sobra de cada R$ 100 vendidos.", "Compare dentro do mesmo setor."),
    "cresc_receita_5a": ("maior", "Crescimento médio anual da receita nos últimos 5 anos.", ""),
    "cresc_lucro": ("maior", "Crescimento médio anual do lucro nos últimos anos fiscais (Yahoo).",
                    "Base pequena ou um ano ruim distorcem a taxa."),
    "div_liq_ebitda": ("menor", "Dívida líquida ÷ EBITDA: quantos anos de geração de caixa pagariam a dívida.",
                       "Negativo = mais caixa que dívida. Acima de 3x pede atenção (elétricas e saneamento toleram mais)."),
    "liquidez_corrente": ("maior", "Ativo circulante ÷ passivo circulante: capacidade de pagar as contas do próximo ano.",
                          "Acima de 1 = folga. Muito alto pode ser caixa parado."),
    "fcf_yield": ("maior", "Fluxo de caixa livre do último ano ÷ valor de mercado: o caixa que sobra para o acionista pelo preço pago.",
                  "Negativo = consumiu caixa (investimentos ou prejuízo)."),
    "dy_12m": ("maior", "Dividendos e JCP pagos nos últimos 12 meses ÷ cotação.",
               "Olha para trás: pode incluir pagamentos extraordinários que não se repetem."),
    "payout_12m": ("faixa", "Payout dos últimos 12 meses = D.Y. 12m × P/L.",
                   "Acima de 100% = pagou mais que lucrou no período."),
    "dpa_medio_5a": ("neutro", "Média anual de dividendos por ação nos últimos 5 anos (base do Bazin).", "Em reais por ação."),
    "basileia": ("maior", "Índice de Basileia: capital do banco ÷ ativos ponderados pelo risco.",
                 "Mínimo regulatório ≈ 10,5%; mais folga = mais segurança e espaço para dividendos."),
    "inadimplencia": ("menor", "Parte da carteira de crédito com atraso acima de 90 dias.", ""),
    "eficiencia": ("menor", "Índice de eficiência: despesas ÷ receitas do banco.", "Menor = banco gasta menos para gerar cada real."),
    "indice_combinado": ("menor", "Índice combinado: (sinistros + despesas) ÷ prêmios ganhos.",
                         "Abaixo de 100% = a operação de seguros dá lucro antes do resultado financeiro."),
    "preco_medio": ("neutro", "Seu preço médio de compra.", ""),
    "variacao_pm": ("neutro", "Cotação ÷ seu preço médio − 1: quanto você ganha (+) ou perde (−) na posição.",
                    "Mostra a sua posição, não a qualidade do ativo."),
    "peso_carteira": ("neutro", "Participação do ativo no seu patrimônio.", ""),
}

EXPLICACOES_FIIS = {
    "cotacao": ("neutro", "Preço atual da cota.", ""),
    "p_vp": ("menor", "Preço da cota ÷ valor patrimonial por cota.",
             "Diferente das ações: no FII o patrimônio é a avaliação dos imóveis ou títulos, então perto de 1 é o 'justo'. "
             "Abaixo de 1 = desconto, mas muito abaixo pode refletir vacância, crédito ruim ou laudo otimista."),
    "preco_teto": ("neutro", "Preço teto = rendimento dos últimos 12 meses ÷ (Tesouro IPCA+ + prêmio).",
                   "É um preço: olhe a Margem preço teto para comparar."),
    "margem_teto": ("maior", "Quanto o preço teto está acima (+) ou abaixo (−) da cotação.",
                    "Positivo = o fundo rende mais que o Tesouro IPCA+ somado ao prêmio exigido."),
    "dy_12m": ("maior", "Rendimentos distribuídos nos últimos 12 meses ÷ cotação.",
               "Diferente das ações: FII distribui quase todo o resultado todo mês. Em FII de papel, D.Y. muito alto "
               "pode vir da inflação alta nos CRIs ou de risco de crédito maior."),
    "dividendo_cota": ("neutro", "Rendimento pago por cota nos últimos 12 meses (base do preço teto).", "Em reais por cota."),
    "ffo_yield": ("maior", "FFO (resultado caixa do fundo) ÷ valor de mercado: o que o fundo gera, distribuindo ou não.", ""),
    "rend_ffo": ("faixa", "Rendimento distribuído ÷ FFO dos últimos 12 meses.",
                 "Ideal até ~100%. Acima = distribuiu reservas ou ganho de venda de imóvel, que pode não se repetir."),
    "vacancia": ("menor", "Parte da área dos imóveis que está vaga.", "Só para tijolo e híbridos."),
    "cap_rate": ("maior", "Receita de aluguel anual ÷ valor dos imóveis.", "Só para tijolo e híbridos."),
    "qtd_imoveis": ("maior", "Número de imóveis do fundo.", "Mais imóveis = renda menos dependente de um único inquilino."),
    "imoveis_pl": ("neutro", "Parte do patrimônio aplicada em imóveis: define o tipo (≥ 60% tijolo, ≤ 10% papel).", ""),
    "liquidez": ("maior", "Volume médio negociado por dia (últimos 2 meses).",
                 "Mais liquidez = mais fácil comprar e vender sem mexer no preço."),
    "valor_mercado": ("maior", "Valor de mercado do fundo (cotação × nº de cotas).",
                      "Fundos maiores tendem a ser mais líquidos e diversificados."),
}

EXPLICACOES_ETFS = {
    "preco": ("neutro", "Preço atual da cota do ETF.", ""),
    "ret_1m": ("maior", "Retorno no último mês (preço ajustado por proventos).", "Prazo curto: muito ruído."),
    "ret_3m": ("maior", "Retorno nos últimos 3 meses.", ""),
    "ret_6m": ("maior", "Retorno nos últimos 6 meses.", ""),
    "ret_12m": ("maior", "Retorno nos últimos 12 meses.", ""),
    "ret_ano": ("maior", "Retorno desde o início do ano.", ""),
    "vs_cdi": ("maior", "Retorno de 12 meses menos o CDI do período.", "Positivo = rendeu mais que a renda fixa pós-fixada."),
    "vs_ibov": ("maior", "Retorno de 12 meses menos o Ibovespa do período.", ""),
    "vs_indice": ("faixa", "Retorno de 12 meses menos o do índice que o ETF segue.",
                  "Melhor perto de zero: o ETF replica bem o índice. Diferença negativa ≈ custos e erro de replicação."),
    "vol_12m": ("menor", "Volatilidade: oscilação anualizada dos retornos diários nos últimos 12 meses.", "Mede risco."),
    "queda_max_12m": ("maior", "Maior queda do topo ao fundo nos últimos 12 meses.",
                      "É negativa: quanto mais perto de zero, melhor."),
    "sharpe": ("maior", "Índice de Sharpe = (retorno 12m − CDI) ÷ volatilidade: retorno extra por unidade de risco.",
               "Negativo = rendeu menos que o CDI."),
    "nav": ("neutro", "NAV = valor patrimonial da cota: patrimônio do ETF (valor dos ativos que ele tem) ÷ nº de cotas, "
                      "calculado no fechamento do dia. O iNAV é a estimativa desse valor ao longo do pregão.",
            "Automático (cota patrimonial oficial) para as gestoras que publicam: Investo, Nu Asset e Hashdex. Para as "
            "que bloqueiam acesso automático (BlackRock/iShares, BTG, Itaú), dê dois cliques e digite o NAV do site da "
            "gestora (ex.: 164,62 28/12/2026)."),
    "premio_nav": ("faixa", "Prêmio/desconto = preço de mercado ÷ NAV − 1, com preço e NAV do mesmo dia. Positivo = "
                            "prêmio (paga mais do que os ativos valem); negativo = desconto.",
                   "Melhor perto de zero. É parecido com o P/VP de ações e FIIs, mas num ETF os formadores de mercado "
                   "criam e resgatam cotas e trazem o preço de volta ao NAV; desvios maiores aparecem com pouca "
                   "liquidez, spread largo ou ativos negociados fora do horário da B3 (exterior, cripto). Desconto não "
                   "quer dizer que o ETF está barato: os ativos dele não ficam mais baratos por isso. Use ordem "
                   "limitada. Não confundir com o P/L e o P/VP médios da carteira do ETF."),
    "taxa_adm": ("menor", "Taxa de administração anual cobrada pelo ETF.", ""),
    "patrimonio": ("maior", "Patrimônio líquido do ETF.", "ETFs maiores tendem a ter mais liquidez e menor risco de encerramento."),
    "liquidez": ("maior", "Volume médio negociado por dia (últimos 3 meses).", ""),
}


# ======================================================================================
# Painel genérico: caixas de indicadores e ativos, tabela, gráfico e detalhe
# ======================================================================================


def _detalhe_acao(l: dict) -> str:
    if l.get("cotacao") is None:
        return f"{l['ticker']} — {l.get('categoria') or ''}"
    ipca = l.get("ipca")
    par = cd.obter_parametros()
    linhas = [
        f"{l['ticker']} — {l.get('empresa') or ''}",
        f"Setor: {l['setor']}  ·  Categoria: {l['categoria']}{' 🤖' if 'categoria' in l['ia'] else ''}",
        "",
        f"Lucro projetado ({l['origem_lucro']}): {_bilhoes(l['lucro_proj'])}",
        f"Papéis (valor de mercado ÷ cotação): {numero_br(l['papeis'] / 1e6, 1)} mi",
        f"LPA = lucro ÷ papéis = {_moeda(l['lpa_proj'])}  ·  VPA = {_moeda(l['vpa'])}",
        f"Payout{' (digitado)' if 'payout' in l['manual'] else ' (IA)' if 'payout' in l['ia'] else ' médio'}: "
        f"{_pct(l['payout'])}",
    ]
    anos = [f"{a['ano']}: {_pct(a['payout'])}" for a in l.get("payout_anos") or []]
    if anos:
        linhas.append("   histórico: " + " · ".join(anos))
    linhas += [
        f"DPA = LPA × payout = {_moeda(l['dpa_proj'])}  →  D.Y. {_pct(l['dy_proj'])}",
        f"g (Lynch) = ROE {_pct(l['roe'])} × (1 − payout) = {_pct(l['g_lynch'])}",
        f"Nominal = D.Y. + g = {_pct(l['ret_nominal'])}",
        (f"Real = (1 + nominal) ÷ (1 + IPCA {_pct(ipca['valor'])}) − 1 = {_ipca_mais(l['ret_real'])}"
         if ipca else "Real: sem IPCA (atualize os dados)"),
        "",
        f"Graham √(22,5 × LPA × VPA) = {_moeda(l['graham'])}  ({_pct(l['margem_graham'])})",
        f"Bazin = dividendo médio 5a {_moeda(l['dpa_medio_5a'])} ÷ {_pct(par['taxa_bazin'])} = "
        f"{_moeda(l['bazin'])}  ({_pct(l['margem_bazin'])})",
    ]
    if cd.indicador_aplica("pvp_justo", l["categoria"], cd.IGNORAR_ACAO, cd.SO_PARA_ACAO):
        linhas.append(f"P/VP justo = (ROE − g) ÷ (Ke {_pct(par['ke'])} − g) = {_numero(l['pvp_justo'])}"
                      f" → {_moeda(l['preco_pvp_justo'])}  ({_pct(l['margem_pvp_justo'])})")
    if l.get("cresc_lucro") is not None:
        linhas.append(f"Crescimento do lucro: {_pct(l['cresc_lucro'])} ao ano em {l['anos_cagr']} anos (Yahoo)")
    if l.get("ultimo_balanco"):
        linhas.append(f"Último balanço processado: {l['ultimo_balanco']}")
    linhas.append("Preços justos são estimativas: mudam muito com as premissas.")
    return "\n".join(linhas)


def _detalhe_fii(l: dict) -> str:
    if l.get("cotacao") is None:
        return l["ticker"]
    par = cd.obter_parametros()
    linhas = [
        f"{l['ticker']} — tipo {l['categoria']}{' 🤖' if 'categoria' in l['ia'] else ''} · segmento {l['segmento']}",
        f"Imóveis ÷ patrimônio: {_pct(l.get('imoveis_pl'))} (≥ 60% tijolo, ≤ 10% papel)",
        f"Rendimento distribuído ÷ FFO 12m: {_pct(l.get('rend_ffo'))} (acima de 100% = distribuiu mais do que gerou)",
    ]
    if l.get("taxa_teto"):
        linhas.append(f"Preço teto = rendimento 12m {_moeda(l.get('dividendo_cota'))} ÷ (Tesouro IPCA+ "
                      f"{_pct(par['tesouro_ipca'])} + prêmio {_pct(par['premio_fii'])}) = {_moeda(l.get('preco_teto'))}")
        if par.get("tesouro_ipca_origem"):
            linhas.append(f"   Taxa do Tesouro: {par['tesouro_ipca_origem']}")
    return "\n".join(linhas)


def _detalhe_etf(l: dict) -> str:
    if l.get("preco") is None:
        return l["ticker"]
    indices = l.get("indices_12m") or {}
    return (f"{l['ticker']} — índice: {l['categoria']}{' 🤖' if 'categoria' in l['ia'] else ''}\n"
            f"Preço {numero_br(l['preco'], 2)} {l['moeda']} em {datetime.fromisoformat(l['data']).strftime('%d/%m/%Y')}\n"
            f"12 meses: ETF {_pct(l['ret_12m'])} · CDI {_pct(l.get('cdi_12m'))} · Ibovespa {_pct(indices.get('IBOV'))}\n"
            f"          S&P 500 em R$ {_pct(indices.get('SP500'))} · Bitcoin em R$ {_pct(indices.get('BTC'))}\n"
            f"Sharpe = (12m − CDI) ÷ volatilidade {_pct(l['vol_12m'])} = {_numero(l.get('sharpe'))}\n"
            f"Taxa de adm.: {_pct(l.get('taxa_adm'))} · patrimônio {_milhoes(l.get('patrimonio'))}\n"
            + (f"NAV {numero_br(l['nav'], 2)} em {datetime.fromisoformat(l['nav_data']).strftime('%d/%m/%Y')} "
               f"({l['nav_fonte']})\n"
               + (f"Prêmio/desconto = preço {numero_br(l['preco_nav'], 2)} ÷ NAV {numero_br(l['nav'], 2)} − 1 = "
                  f"{_pct(l['premio_nav'])}\n" if l.get("premio_nav") is not None else "")
               if l.get("nav") else "NAV: não disponível (dois cliques na coluna NAV para digitar o do site da gestora)\n")
            + "\n"
            "Retornos com preços ajustados por proventos. '—' = menos de 12 meses de histórico.")


# ======================================================================================
# Aba
# ======================================================================================
