"""Envia tarefas ao Claude pelo app Ponte Claude, por arquivos em ~/claude-ponte."""

import json, os, time, uuid
from pathlib import Path

PASTA = Path.home() / "claude-ponte"

def perguntar(tarefa, dados=None, formato="texto", espera=600):
    """Pede uma tarefa ao Claude e espera a resposta.

    formato: "texto" devolve str; "json" devolve dict ou list.
    espera: segundos até desistir (TimeoutError).
    """
    pedidos, respostas = PASTA / "pedidos", PASTA / "respostas"
    pedidos.mkdir(parents=True, exist_ok=True)
    respostas.mkdir(parents=True, exist_ok=True)
    id_ = uuid.uuid4().hex
    pedido, resposta = pedidos / f"{id_}.json", respostas / f"{id_}.json"
    tmp = pedidos / f"{id_}.tmp"
    tmp.write_text(json.dumps(
        {"tarefa": tarefa, "dados": dados, "formato": formato},
        ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, pedido)

    fim = time.monotonic() + espera
    while time.monotonic() < fim:
        try:
            r = json.loads(resposta.read_text(encoding="utf-8"))
            resposta.unlink()
        except (FileNotFoundError, PermissionError):
            time.sleep(0.5)
            continue
        if not r["ok"]:
            raise RuntimeError(r["erro"])
        return r["resultado"]
    pedido.unlink(missing_ok=True)
    raise TimeoutError("A ponte não respondeu a tempo.")

if __name__ == "__main__":
    print(perguntar("Resuma em uma frase.", {"texto": "Olá, mundo"}))
