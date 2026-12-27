"""
Backup do banco de dados (carteira.db).

- Automático: uma cópia por dia, feita ao abrir o app (guarda as últimas MAX_BACKUPS_AUTOMATICOS).
- Manual: botão "💾 Backup" no cabeçalho do app (essas cópias nunca são apagadas automaticamente).

Usa a API de backup do SQLite, que gera uma cópia consistente mesmo com o banco aberto.
"""

import sqlite3
from datetime import datetime
from pathlib import Path

import database

PASTA_BACKUPS = Path(__file__).parent / "backups"
MAX_BACKUPS_AUTOMATICOS = 15
PREFIXO_AUTO = "carteira_auto_"
PREFIXO_MANUAL = "carteira_manual_"


def _copiar_banco(destino: Path):
    PASTA_BACKUPS.mkdir(exist_ok=True)
    origem = sqlite3.connect(database.DB_PATH)
    copia = sqlite3.connect(destino)
    try:
        origem.backup(copia)
    finally:
        copia.close()
        origem.close()


def fazer_backup_manual() -> Path:
    destino = PASTA_BACKUPS / f"{PREFIXO_MANUAL}{datetime.now():%Y-%m-%d_%H%M%S}.db"
    _copiar_banco(destino)
    return destino


def fazer_backup_automatico() -> Path | None:
    """Faz no máximo um backup automático por dia e apaga os mais antigos além do limite."""
    if not Path(database.DB_PATH).exists():
        return None
    hoje = f"{datetime.now():%Y-%m-%d}"
    if any(PASTA_BACKUPS.glob(f"{PREFIXO_AUTO}{hoje}_*.db")):
        return None
    destino = PASTA_BACKUPS / f"{PREFIXO_AUTO}{datetime.now():%Y-%m-%d_%H%M%S}.db"
    _copiar_banco(destino)

    automaticos = sorted(PASTA_BACKUPS.glob(f"{PREFIXO_AUTO}*.db"))
    for antigo in automaticos[:-MAX_BACKUPS_AUTOMATICOS]:
        try:
            antigo.unlink()
        except OSError:
            pass
    return destino
