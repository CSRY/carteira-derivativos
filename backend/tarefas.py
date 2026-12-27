"""
Tarefas demoradas (cotações, catálogo, dados de mercado, IA...) rodam numa thread; o front acompanha
pelo id em GET /api/tarefas/{id} (progresso, resultado ou erro) e pode pedir para parar.
"""

import threading
import time
import uuid

from registro import log

_tarefas: dict[str, "Tarefa"] = {}
_trava = threading.Lock()
MANTER_POR_S = 3600


class Tarefa:
    def __init__(self, nome: str):
        self.id = uuid.uuid4().hex[:12]
        self.nome = nome
        self.estado = "rodando"  # rodando | concluida | erro | parada
        self.progresso = ""
        self.resultado = None
        self.erro = None
        self.parar = threading.Event()
        self.inicio = time.time()
        self.fim = None

    def informar(self, texto: str):
        self.progresso = str(texto)

    def json(self) -> dict:
        return {"id": self.id, "nome": self.nome, "estado": self.estado, "progresso": self.progresso,
                "resultado": self.resultado, "erro": self.erro,
                "segundos": round((self.fim or time.time()) - self.inicio, 1)}


def iniciar(nome: str, funcao, unica: bool = True) -> Tarefa:
    """funcao(tarefa) roda em segundo plano. Com unica=True, devolve a tarefa já em andamento de mesmo nome."""
    with _trava:
        _limpar_antigas()
        if unica:
            for t in _tarefas.values():
                if t.nome == nome and t.estado == "rodando":
                    return t
        tarefa = Tarefa(nome)
        _tarefas[tarefa.id] = tarefa

    def rodar():
        try:
            tarefa.resultado = funcao(tarefa)
            tarefa.estado = "parada" if tarefa.parar.is_set() else "concluida"
        except Exception as e:
            log.exception(f"Tarefa {nome} falhou")
            tarefa.erro = str(e) or e.__class__.__name__
            tarefa.estado = "erro"
        finally:
            tarefa.fim = time.time()

    threading.Thread(target=rodar, daemon=True, name=f"tarefa_{nome}").start()
    return tarefa


def obter(tarefa_id: str) -> Tarefa | None:
    return _tarefas.get(tarefa_id)


def em_andamento(nome: str) -> Tarefa | None:
    return next((t for t in _tarefas.values() if t.nome == nome and t.estado == "rodando"), None)


def ultima(nome: str) -> Tarefa | None:
    candidatas = [t for t in _tarefas.values() if t.nome == nome]
    return max(candidatas, key=lambda t: t.inicio) if candidatas else None


def _limpar_antigas():
    agora = time.time()
    for tid in [tid for tid, t in _tarefas.items() if t.fim and agora - t.fim > MANTER_POR_S]:
        del _tarefas[tid]
