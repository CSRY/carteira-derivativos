"""Utilidades das rotas."""

import sqlite3

from fastapi import HTTPException


def json_de(valor):
    """Converte sqlite3.Row (e listas/dicts com Rows) em tipos que viram JSON."""
    if isinstance(valor, sqlite3.Row):
        return {k: valor[k] for k in valor.keys()}
    if isinstance(valor, dict):
        return {k: json_de(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [json_de(v) for v in valor]
    return valor


def numero(texto, nome: str = "valor", minimo: float | None = None, maximo: float | None = None,
           permitir_vazio: bool = False) -> float | None:
    """Aceita número ou texto no formato brasileiro (1.234,56 / 12,5% / R$ 10)."""
    if texto is None or (isinstance(texto, str) and not texto.strip()):
        if permitir_vazio:
            return None
        raise HTTPException(400, f"Informe {nome}.")
    if isinstance(texto, (int, float)):
        v = float(texto)
    else:
        t = texto.strip().replace("%", "").replace("R$", "").strip()
        if "," in t:
            t = t.replace(".", "").replace(",", ".")
        try:
            v = float(t)
        except ValueError:
            raise HTTPException(400, f"{nome.capitalize()} inválido: {texto}")
    if minimo is not None and v < minimo or maximo is not None and v > maximo:
        raise HTTPException(400, f"{nome.capitalize()} fora do intervalo permitido.")
    return v


def nao_encontrado(oque: str = "Registro"):
    raise HTTPException(404, f"{oque} não encontrado.")
