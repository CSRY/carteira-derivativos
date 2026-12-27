"""
Servidor local do app: API em /api/* e a interface (frontend/dist) na raiz.
Rodar sozinho (desenvolvimento): python -m backend.servidor  -> http://127.0.0.1:8765
"""

import importlib
import os
import pkgutil
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from registro import configurar_registro, log

# Testes: CARTEIRA_DB aponta para uma cópia do banco — aplicado já no import, antes de qualquer rota tocar no banco
if os.environ.get("CARTEIRA_DB"):
    import database as _database
    _database.DB_PATH = Path(os.environ["CARTEIRA_DB"])

PASTA_FRONT = Path(__file__).resolve().parent.parent / "frontend" / "dist"
PORTA_PADRAO = 8765


def _ao_abrir():
    # Testes: CARTEIRA_DB aponta para uma cópia do banco e CARTEIRA_SEM_REDE=1 desliga as buscas automáticas
    if not os.environ.get("CARTEIRA_DB"):
        configurar_registro()
        log.info("App aberto (interface web)")
        from backup import fazer_backup_automatico
        try:
            fazer_backup_automatico()  # antes de qualquer migração
        except Exception as e:
            log.warning(f"Backup automático falhou ({e})")
    from preparar_banco import preparar_banco
    preparar_banco()
    from backend import cotacoes_estado, atualizacoes
    cotacoes_estado.carregar_salvas()
    if os.environ.get("CARTEIRA_SEM_REDE") != "1":
        cotacoes_estado.iniciar_ciclo()
        atualizacoes.agendar_inicio()


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    _ao_abrir()
    yield
    log.info("App fechado (interface web)")


def criar_app() -> FastAPI:
    app = FastAPI(title="Carteira & Derivativos", lifespan=ciclo_de_vida, docs_url="/api/docs",
                  openapi_url="/api/openapi.json")

    @app.exception_handler(ValueError)
    async def erro_de_valor(_: Request, e: ValueError):
        return JSONResponse(status_code=400, content={"detail": str(e)})

    @app.exception_handler(Exception)
    async def erro_geral(request: Request, e: Exception):
        log.error(f"Erro em {request.method} {request.url.path}", exc_info=e)
        return JSONResponse(status_code=500, content={"detail": f"Erro inesperado: {e}"})

    # cada módulo em backend/rotas/ exporta "rotas" (APIRouter)
    from backend import rotas
    for modulo in pkgutil.iter_modules(rotas.__path__):
        app.include_router(importlib.import_module(f"backend.rotas.{modulo.name}").rotas, prefix="/api")

    @app.get("/{caminho:path}", include_in_schema=False)
    async def interface(caminho: str):
        if caminho.startswith("api/"):
            raise HTTPException(404, "Rota não encontrada")
        arquivo = (PASTA_FRONT / caminho).resolve()
        if caminho and arquivo.is_file() and PASTA_FRONT in arquivo.parents:
            # arquivos em assets/ têm o hash no nome: podem ficar em cache para sempre (abre mais rápido)
            fixo = caminho.startswith("assets/")
            return FileResponse(arquivo, headers={"Cache-Control": "public, max-age=31536000, immutable" if fixo else "no-cache"})
        indice = PASTA_FRONT / "index.html"
        if not indice.exists():
            return JSONResponse(status_code=503, content={
                "detail": "Interface não compilada. Rode: cd frontend && npm run build"})
        return FileResponse(indice, headers={"Cache-Control": "no-cache"})

    return app


app = criar_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=PORTA_PADRAO)
