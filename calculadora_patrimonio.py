def taxa_anual_para_mensal(taxa_anual_pct: float) -> float:
    """
    Converte um Yield/taxa ANUAL (%) para a taxa MENSAL equivalente,
    usando juros compostos -- NÃO é uma divisão simples por 12.

    Fórmula: taxa_mensal = (1 + taxa_anual)^(1/12) - 1

    Exemplo: 10% ao ano NÃO vira 0,833% ao mês (10/12); vira 0,797% ao mês,
    porque 0,797% ao mês composto 12 vezes já reproduz os 10% ao ano.
    """
    taxa_anual = taxa_anual_pct / 100
    taxa_mensal = (1 + taxa_anual) ** (1 / 12) - 1
    return round(taxa_mensal * 100, 6)


def calcular_crescimento(valor_inicial: float, taxa_mensal_pct: float, aporte_mensal: float,
                          meses: int, reinvestir: bool) -> dict:
    """
    Simula o crescimento patrimonial mês a mês.

    Com reinvestir=True: o rendimento do mês é somado ao saldo, passando a
    render nos meses seguintes (juros compostos).

    Com reinvestir=False: o rendimento do mês NÃO é somado ao saldo (é como
    se fosse "sacado" todo mês) -- o saldo principal só cresce pelos aportes.
    O total de rendimentos recebidos ao longo do tempo é contabilizado à
    parte, como se você guardasse esse dinheiro num outro lugar.

    Retorna um dicionário com a série mês a mês e um resumo final.
    """
    taxa = taxa_mensal_pct / 100

    saldo = valor_inicial
    total_investido = valor_inicial
    rendimento_acumulado = 0.0

    serie = [{
        "mes": 0, "saldo": saldo, "total_investido": total_investido,
        "rendimento_mes": 0.0, "rendimento_acumulado": 0.0,
    }]

    for mes in range(1, meses + 1):
        rendimento_mes = saldo * taxa

        if reinvestir:
            saldo = saldo + rendimento_mes + aporte_mensal
        else:
            saldo = saldo + aporte_mensal

        rendimento_acumulado += rendimento_mes
        total_investido += aporte_mensal

        serie.append({
            "mes": mes, "saldo": round(saldo, 2), "total_investido": round(total_investido, 2),
            "rendimento_mes": round(rendimento_mes, 2), "rendimento_acumulado": round(rendimento_acumulado, 2),
        })

    patrimonio_final = saldo
    # Sem reinvestir, o "total geral" soma o patrimônio principal + tudo que
    # você recebeu de rendimento ao longo do caminho (supondo que guardou).
    total_geral = patrimonio_final if reinvestir else patrimonio_final + rendimento_acumulado

    return {
        "serie": serie,
        "total_investido": round(total_investido, 2),
        "rendimento_acumulado": round(rendimento_acumulado, 2),
        "patrimonio_final": round(patrimonio_final, 2),
        "total_geral": round(total_geral, 2),
    }


def resumir_por_ano(serie: list[dict]) -> list[dict]:
    """Agrega a série mensal em uma linha por ano (mês 12, 24, 36...), para não deixar a tabela gigante."""
    resumo = []
    for item in serie:
        if item["mes"] == 0 or item["mes"] % 12 == 0:
            resumo.append(item)
    return resumo