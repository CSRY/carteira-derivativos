"""
Nexus — carteira e derivativos (front em React/TypeScript, back em Python/FastAPI).

    python app_web.py            abre o app numa janela própria (WebView2, o motor do Edge)
    python app_web.py --navegador abre no navegador padrão

Se a interface ainda não estiver compilada (pasta frontend/dist), compila antes (precisa do Node.js).
"""

import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

PASTA = Path(__file__).resolve().parent
FRONT = PASTA / "frontend"
DIST = FRONT / "dist"


def _porta_livre(preferida: int = 8765) -> int:
    for porta in (preferida, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", porta))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("Nenhuma porta livre")


def _front_desatualizado() -> bool:
    indice = DIST / "index.html"
    if not indice.exists():
        return True
    compilado = indice.stat().st_mtime
    fontes = [p for p in (FRONT / "src").rglob("*") if p.is_file()] + [FRONT / "index.html", FRONT / "package.json"]
    return any(p.stat().st_mtime > compilado for p in fontes if p.exists())


def _compilar_front():
    npm = shutil.which("npm") or shutil.which("npm.cmd") or r"C:\Program Files\nodejs\npm.cmd"
    if not Path(npm).exists() and not shutil.which("npm"):
        if (DIST / "index.html").exists():
            return  # sem Node: usa a versão já compilada
        raise SystemExit("A interface não está compilada e o Node.js não foi encontrado.")
    print("Compilando a interface...")
    if not (FRONT / "node_modules").exists():
        subprocess.run([npm, "install"], cwd=FRONT, check=True, shell=False)
    subprocess.run([npm, "run", "build"], cwd=FRONT, check=True, shell=False)


def _subir_servidor(porta: int):
    import uvicorn
    from backend.servidor import app
    config = uvicorn.Config(app, host="127.0.0.1", port=porta, log_level="warning")
    servidor = uvicorn.Server(config)
    threading.Thread(target=servidor.run, daemon=True, name="servidor").start()
    for _ in range(200):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{porta}/api/saldo", timeout=1)
            return servidor
        except Exception:
            time.sleep(0.05)
    raise SystemExit("O servidor do app não respondeu.")


ICONE = PASTA / "recursos" / "diamante.ico"
TITULO = "Nexus"


def _identidade_windows():
    """Identidade própria na barra de tarefas (senão o Windows agrupa com o Python e usa o ícone dele)."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CarteiraDerivativos.App")
        except Exception:
            pass


def _aplicar_icone(titulo: str):
    """Coloca o diamante na janela e na barra de tarefas."""
    if sys.platform != "win32" or not ICONE.exists():
        return
    try:
        import ctypes
        u = ctypes.windll.user32
        u.FindWindowW.restype = ctypes.c_void_p
        u.LoadImageW.restype = ctypes.c_void_p
        u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        hwnd = u.FindWindowW(None, titulo)
        if not hwnd:
            return
        for tipo, lado in ((1, 32), (0, 16)):  # ICON_BIG, ICON_SMALL
            icone = u.LoadImageW(None, str(ICONE), 1, lado, lado, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
            if icone:
                u.SendMessageW(hwnd, 0x80, tipo, icone)  # WM_SETICON
    except Exception:
        pass


def _ja_aberto(titulo: str) -> bool:
    """Um app por vez neste computador: duas cópias gravando no mesmo banco podem perder dados.
    Se já estiver aberto, traz a janela para a frente."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        k, u = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.windll.user32
        k.CreateMutexW.restype = ctypes.c_void_p
        global _TRAVA  # mantém a trava viva enquanto o app roda
        _TRAVA = k.CreateMutexW(None, False, "Local\\CarteiraDerivativos")
        if ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
            return False
        u.FindWindowW.restype = ctypes.c_void_p
        hwnd = u.FindWindowW(None, titulo)
        if hwnd:
            u.ShowWindow(ctypes.c_void_p(hwnd), 9)  # SW_RESTORE
            u.SetForegroundWindow(ctypes.c_void_p(hwnd))
        return True
    except Exception:
        return False


def _saida_sem_console():
    """Aberto pelo atalho (pythonw), não há console: sys.stdout/stderr são None e o uvicorn
    quebra ao iniciar (sys.stdout.isatty()). Manda a saída para logs/saida.log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        (PASTA / "logs").mkdir(exist_ok=True)
        arquivo = open(PASTA / "logs" / "saida.log", "a", encoding="utf-8", buffering=1)
    except OSError:
        arquivo = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = arquivo
    if sys.stderr is None:
        sys.stderr = arquivo


def _avisar_falha(erro: BaseException):
    """Sem console, um erro na abertura sumiria calado: registra no log e mostra uma janela."""
    import traceback
    detalhe = "".join(traceback.format_exception(erro))
    try:
        from registro import log
        log.error("Falha ao abrir o app:\n%s", detalhe)
    except Exception:
        pass
    print(detalhe, file=sys.stderr)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f"Não foi possível abrir o app:\n\n{erro}\n\n"
                                             "Detalhes em logs\\app.log.", "Nexus", 0x10)
        except Exception:
            pass


def main():
    _saida_sem_console()
    try:
        _abrir()
    except SystemExit as e:
        if e.code not in (None, 0):
            _avisar_falha(e)
            raise
    except Exception as e:
        _avisar_falha(e)
        raise


def _abrir():
    os.chdir(PASTA)
    if "--navegador" not in sys.argv and _ja_aberto(TITULO):
        return
    _identidade_windows()
    sys.path.insert(0, str(PASTA))
    if _front_desatualizado():
        _compilar_front()
    porta = _porta_livre()
    servidor = _subir_servidor(porta)
    url = f"http://127.0.0.1:{porta}/"

    if "--navegador" in sys.argv:
        webbrowser.open(url)
        print(f"App aberto em {url} — feche esta janela (Ctrl+C) para encerrar.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    else:
        import webview
        from database import obter_configuracao, salvar_configuracao
        try:
            largura, altura = (int(v) for v in (obter_configuracao("web_janela") or "1440x900").split("x"))
        except ValueError:
            largura, altura = 1440, 900
        janela = webview.create_window(TITULO, url, width=largura, height=altura,
                                       min_size=(1050, 680), background_color="#0B0B0D", text_select=True)

        def ao_fechar():
            try:
                salvar_configuracao("web_janela", f"{janela.width}x{janela.height}")
            except Exception:
                pass

        janela.events.closing += ao_fechar
        janela.events.shown += lambda: _aplicar_icone(TITULO)
        webview.settings["ALLOW_DOWNLOADS"] = True  # exportações em CSV/Excel
        webview.start(private_mode=False, storage_path=str(PASTA / ".webview"))
    servidor.should_exit = True


if __name__ == "__main__":
    main()
