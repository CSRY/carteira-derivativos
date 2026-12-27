"""
Registro de erros em arquivo (logs/app.log, com rotação) -- inclusive erros em threads
de busca e em botões da interface, que antes só apareciam no console e se perdiam.
"""

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

PASTA_LOGS = Path(__file__).parent / "logs"
ARQUIVO_LOG = PASTA_LOGS / "app.log"

log = logging.getLogger("carteira")
_configurado = False


def configurar_registro():
    global _configurado
    if _configurado:
        return
    _configurado = True
    PASTA_LOGS.mkdir(exist_ok=True)
    handler = RotatingFileHandler(ARQUIVO_LOG, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)

    excepthook_original = sys.excepthook

    def excepthook(tipo, valor, tb):
        log.error("Erro não tratado", exc_info=(tipo, valor, tb))
        excepthook_original(tipo, valor, tb)

    def thread_excepthook(args):
        if args.exc_type is SystemExit:
            return
        nome = args.thread.name if args.thread else "?"
        log.error(f"Erro na thread {nome}", exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = excepthook
    threading.excepthook = thread_excepthook
