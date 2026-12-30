"""Controle Wheel: PUTs/CALLs vendidas por semana, exercícios (com preço por ciclo) e resumo por ativo."""

import re
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from database import (
    adicionar_operacao_wheel, listar_operacoes_wheel, obter_operacao_wheel, atualizar_operacao_wheel,
    remover_operacao_wheel, exercer_operacao_wheel, desfazer_exercicio_wheel, calcular_resumo_wheel_por_ativo,
    calcular_ciclos_wheel, metricas_operacao_wheel, calcular_retorno_wheel_por_ativo, listar_ativos_cadastrados,
    cadastrar_ativo, calcular_posicao_ativo, listar_vencimentos_planejamento, listar_ativos_wheel,
    adicionar_ativo_wheel, remover_ativo_wheel, trocar_ativo_operacao_wheel, obter_saldo_corretora, mover_operacoes_wheel, listar_classes,
    conectar, listar_recompras_pendentes, remover_recompra_pendente,
)
from wheel_importacao import sexta_feira_da_semana
from formatacao import moeda_br
from backend.util import json_de, nao_encontrado

rotas = APIRouter(prefix="/wheel", tags=["wheel"])

SEMANAS = ["W1", "W2", "W3", "W4", "W5"]


def vencimento_semana(ano: int, mes: int, semana: str) -> tuple[str | None, bool]:
    """(data_iso, oficial): usa os vencimentos do Planejamento (com feriados); senão estima pela sexta-feira."""
    for v in listar_vencimentos_planejamento(ano, mes):
        if v["semana"] == semana and not v.get("sintetica"):
            return v["data_iso"], True
    sexta = sexta_feira_da_semana(ano, mes, semana)
    return (sexta.isoformat() if sexta else None), False


def _semana(tipo: str, ano: int, mes: int, semana: str) -> dict:
    venc, oficial = vencimento_semana(ano, mes, semana)
    sinal = -1 if tipo == "PUT" else 1
    ops, premios, unidades, exercido, se_exercidas = [], 0.0, 0, 0.0, 0.0
    for op in listar_operacoes_wheel(tipo, ano, mes, semana):
        op = dict(op)
        valor_ex = sinal * op["strike"] * op["quantidade"]
        se_exercidas += valor_ex
        premio_total = op["premio"] * op["quantidade"]
        premios += premio_total
        unidades += op["quantidade"]
        preco = None
        if op["exercida"]:
            preco = op["preco_lote"] if op.get("preco_lote") is not None else op["strike"]
            exercido += preco * op["quantidade"]
        m = metricas_operacao_wheel(op, venc)
        ops.append({
            "id": op["id"], "ativo": op["ativo"], "ticker_opcao": op["ticker_opcao"], "strike": op["strike"],
            "quantidade": op["quantidade"], "premio": op["premio"],
            "pct": (op["premio"] / op["strike"] * 100) if op["strike"] else 0,
            "data_venda": op.get("data_venda") or (op.get("data_registro") or "")[:10] or None,
            "dias": m["dias"], "anualizado": m["anualizado"] * 100 if m["anualizado"] is not None else None,
            "premio_total": premio_total, "valor_exercicio": valor_ex, "exercida": bool(op["exercida"]),
            "data_exercicio": op.get("data_exercicio"), "preco_exercicio": preco,
            "nota_exercicio": bool(op.get("nota_exercicio")),
        })
    return {
        "semana": semana, "vencimento": venc, "oficial": oficial, "operacoes": ops,
        "total_premios": premios, "unidades": unidades, "total_exercido": exercido, "se_exercidas": se_exercidas,
    }


def _lista_ativos() -> list[str]:
    wheel = listar_ativos_wheel()
    return wheel + [a["ticker"] for a in listar_ativos_cadastrados() if a["ticker"] not in wheel]


@rotas.get("")
def painel(ano: int, mes: int):
    tipos = {}
    for tipo in ("PUT", "CALL"):
        semanas = [_semana(tipo, ano, mes, s) for s in SEMANAS]
        tipos[tipo] = {"semanas": semanas, "total_mes": sum(s["total_premios"] for s in semanas)}
    return {
        "tipos": tipos, "total_mes": tipos["PUT"]["total_mes"] + tipos["CALL"]["total_mes"],
        "ativos_wheel": listar_ativos_wheel(), "lista_ativos": _lista_ativos(), "classes": json_de(listar_classes()),
    }


@rotas.get("/resumo")
def resumo():
    linhas = json_de(calcular_resumo_wheel_por_ativo())
    retornos = calcular_retorno_wheel_por_ativo()
    for l in linhas:
        r = retornos.get(l["ativo"]) or {}
        l["anualizado"] = r["anualizado"] * 100 if r.get("anualizado") is not None else None
        l["premio_dia"] = r.get("premio_dia")
    t = retornos.get("__total__") or {}
    soma_put = sum(l["premios_put"] for l in linhas)
    soma_call = sum(l["premios_call"] for l in linhas)
    return {
        "linhas": linhas, "soma_put": soma_put, "soma_call": soma_call, "total": soma_put + soma_call,
        "anualizado": t["anualizado"] * 100 if t.get("anualizado") is not None else None,
        "premio_dia": t.get("premio_dia"), "dias_medio": t.get("dias_medio"),
    }


@rotas.get("/vencimento")
def vencimento(ano: int, mes: int, semana: str):
    venc, oficial = vencimento_semana(ano, mes, semana)
    return {"data": venc, "oficial": oficial}


class NovaOperacao(BaseModel):
    tipo_opcao: str
    ano: int
    mes: int
    semana: str
    ativo: str
    ticker_opcao: str | None = None
    strike: float
    quantidade: int
    premio: float


@rotas.post("/operacoes")
def nova(o: NovaOperacao):
    if not o.ativo.strip():
        raise HTTPException(400, "Informe o ativo (ex: BBAS3).")
    if o.strike <= 0:
        raise HTTPException(400, "Informe o strike (ex: 16,50).")
    if o.quantidade <= 0:
        raise HTTPException(400, "Informe uma quantidade inteira positiva (ex: 100).")
    if o.tipo_opcao not in ("PUT", "CALL") or o.semana not in SEMANAS:
        raise HTTPException(400, "Tipo ou semana inválidos.")
    adicionar_operacao_wheel(o.tipo_opcao, o.ano, o.mes, o.semana, o.ativo.strip().upper(),
                             (o.ticker_opcao or "").strip().upper() or None, o.strike, o.quantidade, o.premio)
    return {"ok": True}


class Edicao(BaseModel):
    campo: str
    valor: str | float | int | None


@rotas.put("/operacoes/{op_id}")
def editar(op_id: int, e: Edicao):
    if not obter_operacao_wheel(op_id):
        nao_encontrado("Operação")
    v = e.valor
    if e.campo == "ativo":
        novo = str(v or "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{4,12}", novo):
            raise HTTPException(400, "Informe o ticker do ativo (ex: BBAS3).")
        if novo.startswith("BOVA"):
            raise HTTPException(400, "Opções de BOVA são usadas em outras estratégias (aba Derivativos).")
        try:
            trocar_ativo_operacao_wheel(op_id, novo)
        except ValueError as erro:
            raise HTTPException(400, str(erro))
        return {"ok": True}
    try:
        if e.campo == "ticker_opcao":
            novo = (str(v or "")).strip().upper() or None
        elif e.campo == "data_venda":
            novo = str(v)
            date.fromisoformat(novo)
        elif e.campo == "quantidade":
            novo = int(float(v))
            if novo <= 0:
                raise ValueError
        elif e.campo in ("strike", "premio"):
            novo = float(v)
            if e.campo == "strike" and novo <= 0:
                raise ValueError
        else:
            raise HTTPException(400, "Campo não editável.")
    except (TypeError, ValueError):
        raise HTTPException(400, "Informe um valor válido.")
    atualizar_operacao_wheel(op_id, **{e.campo: novo})
    return {"ok": True}


@rotas.delete("/operacoes/{op_id}")
def remover(op_id: int):
    remover_operacao_wheel(op_id)
    return {"ok": True}


class Mover(BaseModel):
    ids: list[int]
    ano: int
    mes: int
    semana: str


@rotas.post("/operacoes/mover")
def mover(m: Mover):
    if vencimento_semana(m.ano, m.mes, m.semana)[0] is None:
        raise HTTPException(400, f"Este mês não tem {m.semana}.")
    mover_operacoes_wheel(m.ids, m.ano, m.mes, m.semana)
    return {"movidas": len(m.ids)}


@rotas.get("/operacoes/{op_id}/exercicio")
def previa_exercicio(op_id: int):
    """Dados para a tela de confirmação do exercício (o preço considera o ciclo do ativo)."""
    op = obter_operacao_wheel(op_id)
    if not op:
        nao_encontrado("Operação")
    if op["exercida"]:
        raise HTTPException(400, "Esta opção já está marcada como exercida.")
    cadastrados = {a["ticker"] for a in listar_ativos_cadastrados()}
    info = calcular_ciclos_wheel(op["ativo"], op["tipo_opcao"], simular_exercicio_id=op_id)["exercicios"][op_id]
    sugerida, _ = vencimento_semana(op["ano"], op["mes"], op["semana"])
    posicao = calcular_posicao_ativo(op["ativo"])["quantidade_total"] if op["ativo"] in cadastrados else 0
    return {
        "operacao": json_de(op), "ciclo": info, "premio_unit": info["premios_ciclo"] / op["quantidade"],
        "data_sugerida": sugerida or date.today().isoformat(), "cadastrado": op["ativo"] in cadastrados,
        "posicao": posicao, "valor_saldo": op["strike"] * op["quantidade"],
    }


class Exercer(BaseModel):
    data: str
    classe_id: int | None = None


@rotas.post("/operacoes/{op_id}/exercer")
def exercer(op_id: int, x: Exercer):
    op = obter_operacao_wheel(op_id)
    if not op:
        nao_encontrado("Operação")
    if op["exercida"]:
        raise HTTPException(400, "Esta opção já está marcada como exercida.")
    try:
        date.fromisoformat(x.data)
    except ValueError:
        raise HTTPException(400, "Data inválida.")
    cadastrados = {a["ticker"] for a in listar_ativos_cadastrados()}
    if op["ativo"] not in cadastrados:
        if op["tipo_opcao"] == "CALL":
            raise HTTPException(400, f"{op['ativo']} não está cadastrado na carteira; não há o que vender.")
        if x.classe_id is None:
            raise HTTPException(400, f"Escolha a classe para cadastrar {op['ativo']}.")
        cadastrar_ativo(op["ativo"], x.classe_id)
    r = exercer_operacao_wheel(op_id, x.data)
    eh_put = op["tipo_opcao"] == "PUT"
    if eh_put:
        msg = (f"{op['quantidade']} {op['ativo']} adicionados à carteira com preço médio de {moeda_br(r['preco'])} "
               f"(lote de Compra em Meus Ativos). A contagem de prêmios de PUT foi zerada para o próximo ciclo.")
    else:
        msg = (f"{op['quantidade']} {op['ativo']} retirados da carteira, vendidos a {moeda_br(r['preco'])} "
               f"(lote de Venda em Meus Ativos). A contagem de prêmios de CALL foi zerada para o próximo ciclo.")
    if not r["lancou_saldo"]:
        msg += " Saldo da corretora: nada lançado (o exercício já está na nota importada)."
    return {"mensagem": msg, "lancou_saldo": r["lancou_saldo"], "saldo": obter_saldo_corretora(), "preco": r["preco"]}


@rotas.post("/operacoes/{op_id}/desfazer")
def desfazer(op_id: int):
    desfazer_exercicio_wheel(op_id)
    return {"ok": True}


class Ativo(BaseModel):
    ticker: str


@rotas.post("/ativos")
def incluir_ativo(a: Ativo):
    t = a.ticker.strip().upper()
    if not t:
        raise HTTPException(400, "Informe o ticker.")
    if t[:4] == "BOVA":
        raise HTTPException(400, "Opções de BOVA são usadas em outras estratégias (aba Derivativos).")
    raizes = {x[:4]: x for x in listar_ativos_wheel()}
    if t[:4] in raizes and raizes[t[:4]] != t:
        raise HTTPException(400, f"{raizes[t[:4]]} já está no Wheel com a mesma raiz de opção ({t[:4]}). "
                                 "As opções são identificadas pela raiz, então só um deles pode ficar no Wheel.")
    adicionar_ativo_wheel(t)
    return {"ativos": listar_ativos_wheel()}


@rotas.delete("/ativos/{ticker}")
def tirar_ativo(ticker: str):
    remover_ativo_wheel(ticker)
    return {"ativos": listar_ativos_wheel()}


@rotas.get("/recompras-pendentes")
def recompras_pendentes():
    """Recompras importadas sem nova venda: o custo sai da próxima venda do mesmo ativo/tipo."""
    return listar_recompras_pendentes()


@rotas.delete("/recompras-pendentes/{recompra_id}")
def descartar_recompra(recompra_id: int):
    remover_recompra_pendente(recompra_id)
    return {"ok": True}


@rotas.get("/exportar")
def exportar():
    conn = conectar()
    ops = conn.execute("SELECT * FROM wheel_operacoes ORDER BY ano, mes, semana, tipo_opcao, ativo, id").fetchall()
    conn.close()
    linhas = []
    for o in ops:
        venc, _ = vencimento_semana(o["ano"], o["mes"], o["semana"])
        linhas.append({
            "ano": o["ano"], "mes": o["mes"], "semana": o["semana"], "vencimento": venc, "tipo": o["tipo_opcao"],
            "ativo": o["ativo"], "opcao": o["ticker_opcao"] or "", "strike": o["strike"], "quantidade": o["quantidade"],
            "premio": o["premio"], "premio_total": round(o["premio"] * o["quantidade"], 2),
            "exercida": bool(o["exercida"]), "data_exercicio": o["data_exercicio"],
        })
    return linhas
