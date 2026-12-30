"""
Importação de nota de corretagem (PDF) em duas etapas — o mesmo algoritmo da aba Derivativos antiga,
sem janelas no meio:

  1. analisar(caminho)  -> lê o PDF e devolve tudo que precisa de decisão do usuário
                           (prévias a substituir, tickers novos, valor estimado, exercícios abertos);
  2. confirmar(id, decisoes) -> grava operações, saldo e exercícios conforme as decisões.
"""

import os
import threading
import time
import uuid
from collections import Counter
from datetime import date, datetime

from database import (
    salvar_operacao_opcao, nota_ja_importada, registrar_nota_importada, cadastrar_ativo,
    listar_ativos_cadastrados, adicionar_lote, listar_ativos_wheel, remover_opcoes_vencidas,
    adicionar_movimentacao_saldo, obter_saldo_corretora, listar_previas_pendentes, listar_saldo_previas_antigas,
    marcar_previas_substituidas, remover_movimentacoes_por_referencia, remover_movimentacao_saldo,
    obter_valor_saldo_por_referencia, casar_exercicios_com_wheel, listar_exercicios_wheel_da_nota,
    exercer_operacao_wheel, lancar_exercicio_wheel_no_saldo, adicionar_operacao_wheel,
    listar_recompras_pendentes, adicionar_recompra_pendente, marcar_recompras_usadas,
)
from formatacao import data_br_para_iso, data_iso_para_br, moeda_br
from nota_corretagem import (
    extrair_dados_nota, consolidar_negocios, consolidar_operacoes_acoes, formatar_posicao, linhas_operacoes,
    chave_nota_previa, operacoes_contidas,
)
from wheel_importacao import ajustar_ativo_base, propor_wheel_da_nota
from strikes_opcoes_net import strike_exato

_analises: dict[str, dict] = {}
_trava = threading.Lock()
VALIDADE_S = 3600


def _operacoes_restantes(dados: dict, ja_lancadas: Counter) -> tuple[list, list]:
    """Negócios (opções, ações) da nota que não estão em ja_lancadas (multiconjunto de linhas_operacoes)."""
    restantes = Counter(ja_lancadas)
    saida = ([], [])
    for destino, lista in ((saida[0], dados.get("negocios", [])), (saida[1], dados.get("acoes", []))):
        for op in lista:
            linha = linhas_operacoes({"negocios": [op]})[0]
            if restantes[linha] > 0:
                restantes[linha] -= 1
            else:
                destino.append(op)
    return saida


def _importada_antes_de_ler_exercicios(dados: dict) -> bool:
    if dados["numero_nota"] or not dados["exercicios"] or not (dados["negocios"] or dados["acoes"]):
        return False
    chave_antiga = chave_nota_previa({**dados, "exercicios": []})
    if not nota_ja_importada(chave_antiga):
        return False
    valor = obter_valor_saldo_por_referencia(f"previa:{chave_antiga}")
    return valor is None or abs(valor - dados["liquido"]["valor"]) < 0.01


def _resumo_ops(consolidado_opcoes, consolidado_acoes) -> dict:
    return {
        "opcoes": [f"{formatar_posicao(n)}  ({n['tipo_opcao']}, {n['operacao']}, preço médio {n['preco']})"
                   for n in consolidado_opcoes],
        "acoes": [f"{a['quantidade']} {a['ticker']}  ({a['operacao']}, preço médio {a['preco']})"
                  for a in consolidado_acoes],
    }


def _data_nota(dados) -> str:
    try:
        return data_br_para_iso(dados["data_pregao"]) if dados["data_pregao"] else date.today().isoformat()
    except ValueError:
        return date.today().isoformat()


def _propor_wheel(negocios: list[dict], data_nota: date, strikes: dict) -> tuple[list[dict], list[dict], list[str]]:
    """Propostas para o Controle Wheel com o strike real do Opções.net (cache em 'strikes': {ticker: strike|None})."""
    propostas, novas_pendentes, avisos = propor_wheel_da_nota(negocios, listar_ativos_wheel(), data_nota,
                                                              listar_recompras_pendentes())
    for p in propostas:
        t = p["ticker_opcao"]
        if t not in strikes:
            strikes[t] = None if os.environ.get("CARTEIRA_SEM_REDE") == "1" else \
                strike_exato(t, p["ativo"], p["ano"], p["mes"])
        p["strike"] = strikes[t]
    return propostas, novas_pendentes, avisos


def _wheel_para_tela(propostas: list[dict] | None) -> list[dict] | None:
    if propostas is None:
        return None
    return [{**p, "vencimento": f"{p['semana']} {p['mes']:02d}/{p['ano']}"} for p in propostas]


def analisar(caminho: str, nome: str) -> dict:
    dados = extrair_dados_nota(caminho)
    numero_nota = dados["numero_nota"]
    operacoes = linhas_operacoes(dados)
    eh_previa = not numero_nota
    chave = numero_nota or chave_nota_previa(dados)
    base = {"nome": nome, "numero_nota": numero_nota, "data_pregao": dados.get("data_pregao"), "previa": eh_previa}

    if nota_ja_importada(chave) or _importada_antes_de_ler_exercicios(dados):
        descricao = f"A nota nº {numero_nota}" if numero_nota else "Esta nota prévia (mesmas operações)"
        return {**base, "situacao": "ja_importada", "mensagem": f"{descricao} já foi importada anteriormente. Nada foi alterado."}

    cadastrados = [a["ticker"] for a in listar_ativos_cadastrados()]
    ajustar_ativo_base(dados["negocios"], listar_ativos_wheel(), cadastrados)
    consolidado_opcoes = consolidar_negocios(dados["negocios"])
    consolidado_acoes = consolidar_operacoes_acoes(dados["acoes"])
    if not consolidado_opcoes and not consolidado_acoes and not dados["exercicios"]:
        return {**base, "situacao": "sem_operacoes",
                "mensagem": "Não foram encontradas operações de opções ou ações/FIIs/ETFs nesta nota."}

    previas_casadas, saldo_antigo = [], []
    if not eh_previa:
        previas_casadas = [p for p in listar_previas_pendentes() if operacoes_contidas(p["operacoes"], operacoes)]
        saldo_antigo = [dict(m) for m in listar_saldo_previas_antigas()]

    data_nota = date.fromisoformat(_data_nota(dados))
    strikes: dict = {}
    wheel, _, wheel_avisos = _propor_wheel(dados["negocios"], data_nota, strikes)
    extras = wheel_extras = None
    if previas_casadas:
        ja = Counter(linha for p in previas_casadas for linha in p["operacoes"])
        neg_extra, acoes_extra = _operacoes_restantes(dados, ja)
        extras = _resumo_ops(consolidar_negocios(neg_extra), consolidar_operacoes_acoes(acoes_extra))
        wheel_extras, _, _ = _propor_wheel(neg_extra, data_nota, strikes)

    exercicios = casar_exercicios_com_wheel(dados["exercicios"], _data_nota(dados)) if dados["exercicios"] else None
    abertas = [dict(op) for op in (exercicios or {}).get("abertas", [])]
    set_cad = set(cadastrados)
    novos = sorted({a["ticker"] for a in consolidado_acoes if a["ticker"] not in set_cad}
                   | {op["ativo"] for op in abertas if op["ativo"] not in set_cad})

    liquido = dados.get("liquido") or {"valor": 0.0, "data_liquidacao": None, "estimado": True}
    analise_id = uuid.uuid4().hex[:12]
    with _trava:
        for k in [k for k, v in _analises.items() if time.time() - v["quando"] > VALIDADE_S]:
            del _analises[k]
        _analises[analise_id] = {"quando": time.time(), "dados": dados, "chave": chave, "operacoes": operacoes,
                                 "previas": previas_casadas, "saldo_antigo": saldo_antigo, "nome": nome,
                                 "strikes": strikes}
    return {
        **base, "situacao": "revisar", "id": analise_id,
        "operacoes": _resumo_ops(consolidado_opcoes, consolidado_acoes),
        "exercicios_nota": [f"{e['quantidade']} {e['ticker']}  ({e['tipo_opcao']}, {e['operacao']} a {e['preco']})"
                            for e in dados["exercicios"]],
        "liquido": {"valor": liquido["valor"], "estimado": bool(liquido["estimado"])},
        "previas_casadas": [{"numero_nota": p["numero_nota"], "data_pregao": p.get("data_pregao"),
                             "data_importacao": data_iso_para_br(str(p.get("data_importacao") or "")[:10]) or "?",
                             "qtd_operacoes": len(p["operacoes"])} for p in previas_casadas],
        "saldo_antigo": [{"id": m["id"], "data": m["data"], "descricao": m["descricao"], "valor": m["valor"]}
                         for m in saldo_antigo],
        "extras_se_so_saldo": extras,
        "exercicios_abertos": [{"id": op["id"], "texto": f"{op['tipo_opcao']} {op['ticker_opcao'] or op['ativo']} — "
                                f"{op['quantidade']} {op['ativo']} a {moeda_br(op['strike'])}", "ativo": op["ativo"]}
                               for op in abertas],
        "tickers_novos": novos,
        "wheel": _wheel_para_tela(wheel), "wheel_extras": _wheel_para_tela(wheel_extras), "wheel_avisos": wheel_avisos,
    }


def confirmar(analise_id: str, d: dict) -> dict:
    """
    d: previas (números marcados), saldo_antigo (ids marcados), modo ("so_saldo" | "lancar_tudo"),
       classes ({ticker: classe_id | None}), valor_saldo (float | None = não lançar, só se estimado),
       marcar_exercicios (bool), wheel ({ticker_opcao: {"incluir", "strike", "premio"}}: ajustes do usuário
       nas opções que entram no Controle Wheel).
    """
    with _trava:
        a = _analises.pop(analise_id, None)
    if not a:
        raise ValueError("Esta análise expirou. Importe a nota de novo.")
    dados, chave, operacoes = a["dados"], a["chave"], a["operacoes"]
    numero_nota = dados["numero_nota"]
    eh_previa = not numero_nota
    classes = {k.upper(): v for k, v in (d.get("classes") or {}).items()}
    avisos = []

    ajustar_ativo_base(dados["negocios"], listar_ativos_wheel(), [x["ticker"] for x in listar_ativos_cadastrados()])
    consolidado_opcoes = consolidar_negocios(dados["negocios"])
    consolidado_acoes = consolidar_operacoes_acoes(dados["acoes"])

    marcadas = set(d.get("previas") or [])
    previas = [p for p in a["previas"] if p["numero_nota"] in marcadas]
    antigos = set(d.get("saldo_antigo") or [])
    saldo_antigo = [m for m in a["saldo_antigo"] if m["id"] in antigos]
    lancar = (d.get("modo") or "lancar_tudo") == "lancar_tudo" or not (a["previas"] or a["saldo_antigo"])

    extras = 0
    negocios_lancados = dados["negocios"]
    if not lancar and previas:
        ja = Counter(linha for p in previas for linha in p["operacoes"])
        neg_extra, acoes_extra = _operacoes_restantes(dados, ja)
        extras = len(neg_extra) + len(acoes_extra)
        if extras:
            consolidado_opcoes = consolidar_negocios(neg_extra)
            consolidado_acoes = consolidar_operacoes_acoes(acoes_extra)
            negocios_lancados = neg_extra
            lancar = True

    msg_wheel = []
    if lancar:
        pulados = _gravar_operacoes(dados, consolidado_opcoes, consolidado_acoes, classes)
        if pulados:
            avisos.append(f"Tickers não importados (sem classe escolhida): {', '.join(pulados)}.")
        msg_wheel = _lancar_na_wheel(negocios_lancados, date.fromisoformat(_data_nota(dados)),
                                     a.get("strikes", {}), d.get("wheel") or {})

    wheel_reavaliar = [i for p in previas for i in listar_exercicios_wheel_da_nota(f"previa:{p['numero_nota']}")]
    for p in previas:
        remover_movimentacoes_por_referencia(f"previa:{p['numero_nota']}")
    for m in saldo_antigo:
        remover_movimentacao_saldo(m["id"])
    registrar_nota_importada(chave, dados["data_pregao"], tipo="previa" if eh_previa else "definitiva",
                             operacoes=operacoes)
    if previas:
        marcar_previas_substituidas([p["numero_nota"] for p in previas], numero_nota)

    msg_saldo = _lancar_no_saldo(dados, numero_nota, chave, d.get("valor_saldo"))
    msg_ex = _conciliar_exercicios(dados, wheel_reavaliar, bool(d.get("marcar_exercicios")), classes)

    substituidas = len(previas) + len(saldo_antigo)
    if extras:
        msg_ops = f"As operações das prévias já estavam na carteira; as {extras} operação(ões) que só aparecem nesta nota foram lançadas."
    elif lancar:
        msg_ops = "Operações importadas com sucesso."
    else:
        msg_ops = "Operações já estavam na carteira (pelas prévias) — só o saldo foi corrigido."
    partes = [msg_ops]
    if substituidas:
        partes.append(f"{substituidas} lançamento(s) de prévia foram substituídos pelo valor desta nota.")
    partes += [msg_saldo] + msg_wheel + msg_ex + avisos
    return {"mensagem": " ".join(p for p in partes if p), "saldo": obter_saldo_corretora()}


def _gravar_operacoes(dados, consolidado_opcoes, consolidado_acoes, classes) -> list[str]:
    remover_opcoes_vencidas(origem="real")
    try:
        data_ref = datetime.strptime(dados["data_pregao"], "%d/%m/%Y").date()
    except (TypeError, ValueError):
        data_ref = date.today()
    for n in consolidado_opcoes:
        salvar_operacao_opcao(n, origem="real", data_referencia=data_ref)
    cadastrados = {x["ticker"] for x in listar_ativos_cadastrados()}
    pulados = []
    for op in consolidado_acoes:
        t = op["ticker"]
        if t not in cadastrados:
            if not classes.get(t):
                pulados.append(t)
                continue
            cadastrar_ativo(t, int(classes[t]))
            cadastrados.add(t)
        adicionar_lote(t, op["operacao"], data_ref.isoformat(), op["preco"], op["quantidade"])
    return pulados


def _lancar_na_wheel(negocios, data_nota: date, strikes: dict, ajustes: dict) -> list[str]:
    propostas, novas_pendentes, avisos = _propor_wheel(negocios, data_nota, dict(strikes))
    linhas = []
    for r in novas_pendentes:
        adicionar_recompra_pendente(r["ativo"], r["tipo_opcao"], r["ticker_opcao"], r["quantidade"], r["valor"],
                                    data_nota.isoformat())
    for p in propostas:
        aj = ajustes.get(p["ticker_opcao"]) or {}
        if aj.get("incluir") is False:
            continue
        strike = aj.get("strike") if aj.get("strike") is not None else p["strike"]
        premio = aj.get("premio") if aj.get("premio") is not None else p["premio"]
        if not strike or strike <= 0:
            linhas.append(f"{p['ticker_opcao']}: sem strike — não entrou na Wheel (adicione manualmente).")
            continue
        op_id = adicionar_operacao_wheel(p["tipo_opcao"], p["ano"], p["mes"], p["semana"], p["ativo"], p["ticker_opcao"],
                                         float(strike), p["quantidade"], float(premio), data_venda=data_nota.isoformat())
        marcar_recompras_usadas(p["pendentes_ids"], op_id)
        tipo = f"rolagem de {', '.join(p['rolagem_de'])}" if p["rolagem_de"] else "venda"
        linhas.append(f"{p['ticker_opcao']} ({p['ativo']}, {tipo}): {p['quantidade']} a strike {moeda_br(strike)}, "
                      f"prêmio {'−' if premio < 0 else '+'} {moeda_br(abs(float(premio)) * p['quantidade'])}.")
    if not linhas and not avisos:
        return []
    return ["Controle Wheel:"] + linhas + avisos


def _lancar_no_saldo(dados, numero_nota, chave, valor_informado) -> str:
    liquido = dados.get("liquido") or {"valor": 0.0, "data_liquidacao": None, "estimado": True}
    valor = liquido["valor"]
    if liquido["estimado"]:
        if valor_informado is None:
            return "Nada foi lançado no saldo da corretora."
        valor = float(valor_informado)
    data_ref = liquido.get("data_liquidacao") or dados.get("data_pregao")
    try:
        data_iso = data_br_para_iso(data_ref) if data_ref else date.today().isoformat()
    except ValueError:
        data_iso = date.today().isoformat()
    descricao = f"Nota nº {numero_nota}" if numero_nota else "Nota de corretagem (prévia)"
    if dados.get("data_pregao"):
        descricao += f" — pregão {dados['data_pregao']}"
    referencia = f"nota:{numero_nota}" if numero_nota else f"previa:{chave}"
    adicionar_movimentacao_saldo(data_iso, descricao, valor, origem="nota", referencia=referencia)
    return f"Saldo da corretora: {'+' if valor >= 0 else '−'} {moeda_br(abs(valor))} → saldo atual {moeda_br(obter_saldo_corretora())}."


def _conciliar_exercicios(dados, wheel_reavaliar, marcar: bool, classes) -> list[str]:
    saldo_antes = obter_saldo_corretora()
    for op_id in wheel_reavaliar:
        lancar_exercicio_wheel_no_saldo(op_id)
    if not dados["exercicios"]:
        return []
    casados = casar_exercicios_com_wheel(dados["exercicios"], _data_nota(dados))
    linhas = []
    for op in casados["exercidas"]:
        if not lancar_exercicio_wheel_no_saldo(op["id"]):
            linhas.append(f"{op['ticker_opcao'] or op['ativo']}: já exercida no Wheel — o valor conta só uma vez no saldo (pela nota).")
    abertas = casados["abertas"]
    if abertas and marcar:
        cadastrados = {a["ticker"] for a in listar_ativos_cadastrados()}
        for op in abertas:
            if op["ativo"] not in cadastrados:
                if not classes.get(op["ativo"]):
                    linhas.append(f"{op['ativo']}: não cadastrado — exercício não marcado no Wheel.")
                    continue
                cadastrar_ativo(op["ativo"], int(classes[op["ativo"]]))
                cadastrados.add(op["ativo"])
            r = exercer_operacao_wheel(op["id"], min(op["data_vencimento"], date.today().isoformat()))
            linhas.append(f"{op['ticker_opcao'] or op['ativo']}: exercida no Wheel, {op['quantidade']} {op['ativo']} a {moeda_br(r['preco'])} por unidade.")
    elif abertas:
        linhas.append("As opções abertas não foram marcadas como exercidas. Ao marcar depois no Wheel, o saldo não será descontado de novo.")
    for ex, qtd in casados["sem_wheel"]:
        linhas.append(f"{ex['ticker']}: exercício de {qtd} sem opção correspondente no Wheel — o valor está no saldo, mas o lote precisa ser lançado em Meus Ativos.")
    saldo = obter_saldo_corretora()
    if saldo != saldo_antes:
        linhas.append(f"Saldo após o acerto dos exercícios: {moeda_br(saldo)}.")
    return (["Exercícios da nota:"] + linhas) if linhas else []
