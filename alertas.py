"""
Avisos ao abrir o app (uma vez por dia, ou pelo botão 🔔 do cabeçalho):
  - gastos não pagos vencidos, vencendo hoje ou amanhã;
  - opções do Controle Wheel (não exercidas) que vencem nos próximos 7 dias;
  - opções da carteira real (aba Derivativos) que vencem nos próximos 7 dias;
  - proventos com data com nos próximos 3 dias (para não vender antes e perder o provento).
"""

from datetime import date, timedelta

from database import (
    conectar, eh_investimento, listar_wheel_abertas_ate, obter_configuracao, salvar_configuracao,
    listar_proventos_com_quantidades,
)

CHAVE_ULTIMO_DIA_ALERTAS = "alertas_ultimo_dia"
DIAS_WHEEL = 7
DIAS_DATA_COM = 3


def listar_alertas() -> dict:
    hoje = date.today()
    amanha = hoje + timedelta(days=1)
    conn = conectar()
    linhas = conn.execute(
        "SELECT * FROM gastos WHERE pago = 0 AND data_vencimento <= ? ORDER BY data_vencimento, descricao",
        (amanha.isoformat(),)
    ).fetchall()
    conn.close()
    gastos = []
    for r in linhas:
        g = dict(r)
        if g["data_vencimento"] < hoje.isoformat():
            g["situacao"] = "vencido"
        elif g["data_vencimento"] == hoje.isoformat():
            g["situacao"] = "hoje"
        else:
            g["situacao"] = "amanhã"
        g["aporte"] = eh_investimento(g["categoria"])
        gastos.append(g)
    wheel = listar_wheel_abertas_ate(hoje + timedelta(days=DIAS_WHEEL))
    conn = conectar()
    opcoes = [dict(r) for r in conn.execute(
        "SELECT * FROM opcoes WHERE origem = 'real' AND quantidade != 0 AND data_vencimento BETWEEN ? AND ? "
        "ORDER BY data_vencimento, ativo_base, ticker",
        (hoje.isoformat(), (hoje + timedelta(days=DIAS_WHEEL)).isoformat())
    ).fetchall()]
    conn.close()
    limite_com = (hoje + timedelta(days=DIAS_DATA_COM)).isoformat()
    proventos = [p for p in listar_proventos_com_quantidades()
                 if p["qtd_atual"] > 0 and p["data_com"] and hoje.isoformat() <= p["data_com"] <= limite_com]
    return {"gastos": gastos, "wheel": wheel, "opcoes": opcoes, "proventos": proventos}


def tem_alertas(alertas: dict) -> bool:
    return any(alertas.get(k) for k in ("gastos", "wheel", "opcoes", "proventos"))


def deve_mostrar_hoje() -> bool:
    return obter_configuracao(CHAVE_ULTIMO_DIA_ALERTAS) != date.today().isoformat()


def marcar_mostrado_hoje():
    salvar_configuracao(CHAVE_ULTIMO_DIA_ALERTAS, date.today().isoformat())
