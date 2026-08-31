import ttkbootstrap as ttk
from ttkbootstrap.constants import *

from database import (
    criar_tabelas, criar_tabela_opcoes, criar_tabela_notas_importadas,
    criar_tabela_classes, criar_tabela_ativos_cadastrados, criar_tabela_lotes,
    migrar_ativos_cadastrados, criar_tabela_configuracoes, criar_tabela_fii_periodos
)
from aba_derivativos import AbaDerivativos
from aba_simular import AbaSimular
from aba_cadastro import AbaCadastro
from aba_meus_ativos import AbaMeusAtivos
from aba_dashboard import AbaDashboard

TEMA_ESCURO = "superhero"
TEMA_CLARO = "flatly"


class App(ttk.Window):
    def __init__(self):
        super().__init__(themename=TEMA_ESCURO)

        self.title("Carteira & Derivativos")
        self.geometry("1150x720")
        self.minsize(950, 620)

        self.tema_atual = TEMA_ESCURO

        criar_tabelas()
        criar_tabela_opcoes()
        criar_tabela_notas_importadas()
        criar_tabela_classes()
        criar_tabela_ativos_cadastrados()
        migrar_ativos_cadastrados()
        criar_tabela_lotes()
        criar_tabela_configuracoes()
        criar_tabela_fii_periodos()

        self._montar_cabecalho()

        self.notebook = ttk.Notebook(self, bootstyle="dark")
        self.notebook.pack(fill=BOTH, expand=True, padx=16, pady=(0, 16))

        self.aba_dashboard = AbaDashboard(self.notebook)
        self.notebook.add(self.aba_dashboard, text="  Dashboard  ")

        aba_derivativos = AbaDerivativos(self.notebook)
        self.notebook.add(aba_derivativos, text="  Derivativos  ")

        aba_simular = AbaSimular(self.notebook)
        self.notebook.add(aba_simular, text="  Simular  ")

        aba_cadastro = AbaCadastro(self.notebook)
        self.notebook.add(aba_cadastro, text="  Cadastro  ")

        self.aba_meus_ativos = AbaMeusAtivos(self.notebook)
        self.notebook.add(self.aba_meus_ativos, text="  Meus Ativos  ")

        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _montar_cabecalho(self):
        cabecalho = ttk.Frame(self, padding=(16, 14, 16, 8))
        cabecalho.pack(fill=X)

        titulo = ttk.Label(
            cabecalho, text="📈  Carteira & Derivativos",
            font=("Segoe UI", 16, "bold"), bootstyle="light"
        )
        titulo.pack(side=LEFT)

        self.btn_tema = ttk.Button(
            cabecalho, text="☀  Tema claro", bootstyle="secondary-outline",
            command=self.alternar_tema, width=14
        )
        self.btn_tema.pack(side=RIGHT)

    def alternar_tema(self):
        if self.tema_atual == TEMA_ESCURO:
            self.style.theme_use(TEMA_CLARO)
            self.tema_atual = TEMA_CLARO
            self.btn_tema.config(text="🌙  Tema escuro")
        else:
            self.style.theme_use(TEMA_ESCURO)
            self.tema_atual = TEMA_ESCURO
            self.btn_tema.config(text="☀  Tema claro")

    def _on_tab_changed(self, event):
        notebook = event.widget
        aba_atual = notebook.tab(notebook.select(), "text").strip()
        if aba_atual == "Meus Ativos":
            self.aba_meus_ativos.atualizar_lista_ativos()
        elif aba_atual == "Dashboard":
            self.aba_dashboard.atualizar()


if __name__ == "__main__":
    app = App()
    app.mainloop()