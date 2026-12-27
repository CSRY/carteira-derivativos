def calcular_percentuais_atuais(totais_por_classe: dict, total_geral: float) -> dict:
    """Converte os totais em R$ por classe em percentual do patrimônio total."""
    if total_geral <= 0:
        return {classe: 0.0 for classe in totais_por_classe}
    return {classe: round((valor / total_geral) * 100, 2) for classe, valor in totais_por_classe.items()}


def calcular_aporte_necessario_classe(valor_atual: float, pct_recomendado: float, total_geral: float) -> float | None:
    """
    Quanto seria necessário aportar SÓ nessa classe (mantendo as demais como
    estão) para que ela atinja, sozinha, o percentual recomendado do
    patrimônio total. Mesma fórmula já usada por ativo no Dashboard, agora
    aplicada à classe inteira.
    """
    pct = pct_recomendado / 100
    if pct >= 1:
        return None
    aporte = ((pct * total_geral) - valor_atual) / (1 - pct)
    return round(aporte, 2)


def calcular_alocacao_aporte(valores_atuais: dict, percentuais_alvo: dict, aporte: float) -> dict:
    """
    Dado um valor de aporte, distribui entre as classes de forma a
    aproximar a carteira dos percentuais-alvo -- rebalanceamento com
    dinheiro novo (sem precisar vender nada).

    1. Calcula o valor-alvo de cada classe no patrimônio FUTURO (atual + aporte).
    2. O "déficit" de cada classe é quanto falta para ela chegar no valor-alvo
       (nunca negativo -- classes já acima do alvo não recebem nada).
    3. Se o aporte cobrir todos os déficits, o que sobrar é distribuído
       proporcionalmente aos percentuais-alvo (a carteira já ficaria
       equilibrada, então o resto só mantém a proporção).
    4. Se o aporte NÃO cobrir todos os déficits, ele é distribuído
       proporcionalmente ao tamanho de cada déficit (as classes mais
       atrasadas em relação à meta recebem mais).
    """
    classes = list(percentuais_alvo.keys())
    total_atual = sum(valores_atuais.get(c, 0) for c in classes)
    total_futuro = total_atual + aporte

    soma_pct = sum(percentuais_alvo.values())
    if soma_pct <= 0:
        return {c: 0.0 for c in classes}

    # Normaliza pelos percentuais informados, mesmo que não somem 100%, para
    # nunca "perder" parte do aporte por causa de configuração incompleta.
    valor_alvo = {c: (percentuais_alvo[c] / soma_pct) * total_futuro for c in classes}

    deficit = {c: max(valor_alvo[c] - valores_atuais.get(c, 0), 0) for c in classes}
    soma_deficit = sum(deficit.values())

    alocacao = {}

    if soma_deficit <= aporte:
        alocacao = dict(deficit)
        sobra = aporte - soma_deficit
        if sobra > 0:
            for c in classes:
                alocacao[c] = alocacao.get(c, 0) + sobra * (percentuais_alvo[c] / soma_pct)
    else:
        for c in classes:
            alocacao[c] = aporte * (deficit[c] / soma_deficit) if soma_deficit > 0 else 0

    return {c: round(v, 2) for c, v in alocacao.items()}