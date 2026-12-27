"""Calculadora de crescimento patrimonial (juros compostos com aportes mensais)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from calculadora_patrimonio import calcular_crescimento, resumir_por_ano, taxa_anual_para_mensal

rotas = APIRouter(prefix="/calculadora", tags=["calculadora"])


class Parametros(BaseModel):
    valor_inicial: float
    aporte_mensal: float
    taxa: float
    modo_taxa: str = "mensal"  # mensal | anual
    anos: int = 0
    meses: int = 0
    reinvestir: bool = True


@rotas.post("")
def calcular(p: Parametros):
    if p.valor_inicial < 0 or p.aporte_mensal < 0:
        raise HTTPException(400, "Valor inicial e aporte mensal devem ser maiores ou iguais a zero.")
    if p.anos < 0 or p.meses < 0:
        raise HTTPException(400, "Anos e meses devem ser maiores ou iguais a zero.")
    total = p.anos * 12 + p.meses
    if total <= 0:
        raise HTTPException(400, "Informe pelo menos 1 mês de investimento (anos + meses).")
    if total > 1200:
        raise HTTPException(400, "O prazo máximo suportado é de 100 anos (1200 meses).")
    mensal = taxa_anual_para_mensal(p.taxa) if p.modo_taxa == "anual" else p.taxa
    r = calcular_crescimento(p.valor_inicial, mensal, p.aporte_mensal, total, p.reinvestir)
    return {**r, "anual": resumir_por_ano(r["serie"]), "taxa_mensal": mensal,
            "taxa_anual": ((1 + mensal / 100) ** 12 - 1) * 100}
