import tkinter as tk
import ttkbootstrap as ttk
from ttkbootstrap.constants import *

import dialogs as messagebox
from formatacao import data_iso_para_br
from database import (
    listar_classes, adicionar_classe, remover_classe,
    cadastrar_ativo, listar_ativos_cadastrados, remover_ativo_cadastrado
)


class JanelaGerenciarClasses(ttk.Toplevel):
    def __init__(self, parent, callback_atualizar):
        super().__init__(parent)
        self.title("Gerenciar Classes de Ativo")
        self.geometry("360x420")
        self.resizable(False, False)

        self.callback_atualizar = callback_atualizar

        ttk.Label(self, text="Classes cadastradas", font=("Segoe UI", 11, "bold")).pack(pady=(14, 8))

        cores = self.master.style.colors
        self.lista = tk.Listbox(
            self, height=12, bg=cores.inputbg, fg=cores.inputfg,
            selectbackground=cores.primary, borderwidth=0, highlightthickness=0
        )
        self.lista.pack(fill=BOTH, expand=True, padx=14, pady=5)

        ttk.Button(self, text="🗑  Remover classe selecionada", bootstyle="danger-outline",
                   command=self.remover_selecionada).pack(pady=(8, 12))

        form_nova = ttk.Frame(self)
        form_nova.pack(fill=X, padx=14, pady=(0, 14))

        self.entry_nova_classe = ttk.Entry(form_nova)
        self.entry_nova_classe.pack(side=LEFT, fill=X, expand=True)

        ttk.Button(form_nova, text="Adicionar", bootstyle="primary",
                   command=self.adicionar_nova).pack(side=LEFT, padx=(6, 0))

        self._carregar_lista()

    def _carregar_lista(self):
        self.lista.delete(0, tk.END)
        self.classes = listar_classes()
        for c in self.classes:
            self.lista.insert(tk.END, c["nome"])

    def adicionar_nova(self):
        nome = self.entry_nova_classe.get().strip()
        if not nome:
            return

        try:
            adicionar_classe(nome)
        except ValueError as e:
            messagebox.showerror("Erro", str(e))
            return

        self.entry_nova_classe.delete(0, tk.END)
        self._carregar_lista()
        self.callback_atualizar()

    def remover_selecionada(self):
        selecionado = self.lista.curselection()
        if not selecionado:
            messagebox.showinfo("Nada selecionado", "Selecione uma classe para remover.")
            return

        classe = self.classes[selecionado[0]]

        if not messagebox.askyesno("Confirmar remoção", f"Remover a classe '{classe['nome']}'?"):
            return

        try:
            remover_classe(classe["id"])
        except ValueError as e:
            messagebox.showerror("Não foi possível remover", str(e))
            return

        self._carregar_lista()
        self.callback_atualizar()


class AbaCadastro(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=16)

        self._montar_layout()
        self.atualizar_lista_ativos()

    def _montar_layout(self):
        barra_topo = ttk.Frame(self)
        barra_topo.pack(fill=X, pady=(0, 12))

        ttk.Label(barra_topo, text="Cadastro de Ativos",
                   font=("Segoe UI", 13, "bold")).pack(side=LEFT)

        ttk.Button(barra_topo, text="⚙  Gerenciar Classes", bootstyle="secondary-outline",
                   command=self.abrir_gerenciar_classes).pack(side=RIGHT)

        form = ttk.Labelframe(self, text="Novo ativo", padding=12, bootstyle="secondary")
        form.pack(fill=X, pady=(0, 12))

        ttk.Label(form, text="Ticker").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.entry_ticker = ttk.Entry(form, width=18)
        self.entry_ticker.grid(row=0, column=1, padx=5, pady=5)

        ttk.Label(form, text="Classe").grid(row=0, column=2, padx=5, pady=5, sticky="w")
        self.combo_classe = ttk.Combobox(form, state="readonly", width=15)
        self.combo_classe.grid(row=0, column=3, padx=5, pady=5)

        ttk.Button(form, text="Cadastrar", bootstyle="primary",
                   command=self.cadastrar).grid(row=0, column=4, padx=(15, 5), pady=5)

        self._carregar_classes_no_combo()

        colunas = ("classe", "data_cadastro")

        self.tree = ttk.Treeview(self, columns=colunas, show="tree headings",
                                  height=16, bootstyle="dark")
        self.tree.heading("#0", text="Ticker")
        self.tree.heading("classe", text="Classe")
        self.tree.heading("data_cadastro", text="Cadastrado em")

        self.tree.column("#0", width=200)
        self.tree.column("classe", width=150, anchor="center")
        self.tree.column("data_cadastro", width=180, anchor="center")

        scrollbar = ttk.Scrollbar(self, orient=VERTICAL, command=self.tree.yview, bootstyle="round")
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

        ttk.Button(self, text="🗑  Remover ativo selecionado", bootstyle="danger-outline",
                   command=self.remover_ativo).pack(side=BOTTOM, pady=(12, 0))

    def _carregar_classes_no_combo(self):
        self.classes = listar_classes()
        nomes = [c["nome"] for c in self.classes]
        self.combo_classe["values"] = nomes
        if nomes and not self.combo_classe.get():
            self.combo_classe.set(nomes[0])

    def abrir_gerenciar_classes(self):
        JanelaGerenciarClasses(self, callback_atualizar=self._carregar_classes_no_combo)

    def cadastrar(self):
        ticker = self.entry_ticker.get().strip().upper()
        nome_classe = self.combo_classe.get()

        if not ticker or not nome_classe:
            messagebox.showwarning("Campos incompletos", "Preencha o ticker e selecione a classe.")
            return

        classe_id = next((c["id"] for c in self.classes if c["nome"] == nome_classe), None)
        if classe_id is None:
            messagebox.showerror("Erro", "Classe inválida. Tente reabrir a aba.")
            return

        try:
            cadastrar_ativo(ticker, classe_id)
        except ValueError as e:
            messagebox.showerror("Erro ao cadastrar", str(e))
            return

        self.entry_ticker.delete(0, tk.END)
        self.atualizar_lista_ativos()

    def atualizar_lista_ativos(self):
        self.tree.delete(*self.tree.get_children())

        for ativo in listar_ativos_cadastrados():
            data_formatada = data_iso_para_br(ativo["data_cadastro"])
            self.tree.insert(
                "", "end",
                text=ativo["ticker"],
                values=(ativo["classe_nome"], data_formatada),
                iid=str(ativo["id"])
            )

    def remover_ativo(self):
        selecionado = self.tree.selection()
        if not selecionado:
            messagebox.showinfo("Nada selecionado", "Selecione um ativo para remover.")
            return

        ativo_id = int(selecionado[0])
        ticker = self.tree.item(selecionado[0], "text")

        if messagebox.askyesno("Confirmar remoção", f"Remover o ativo '{ticker}' do cadastro?"):
            remover_ativo_cadastrado(ativo_id)
            self.atualizar_lista_ativos()