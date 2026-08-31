import tkinter as tk
import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from datetime import datetime

import dialogs as messagebox
from formatacao import numero_br, moeda_br, data_iso_para_br, data_br_para_iso
from database import (
    listar_ativos_cadastrados, adicionar_lote, listar_lotes,
    remover_lote, atualizar_lote, calcular_posicao_ativo,
    obter_periodo_fii, salvar_periodo_fii
)


class AbaMeusAtivos(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=16)

        self.ticker_selecionado = None
        self.classe_selecionada = None
        self._entry_edicao = None

        self._montar_layout()
        self.atualizar_lista_ativos()

    def _montar_layout(self):
        barra_topo = ttk.Frame(self)
        barra_topo.pack(fill=X, pady=(0, 12))

        ttk.Label(barra_topo, text="Classe", font=("Segoe UI", 11, "bold")).pack(side=LEFT)

        self.combo_classe = ttk.Combobox(barra_topo, state="readonly", width=15)
        self.combo_classe.pack(side=LEFT, padx=(8, 20))
        self.combo_classe.bind("<<ComboboxSelected>>", self.selecionar_classe)

        ttk.Label(barra_topo, text="Ativo", font=("Segoe UI", 11, "bold")).pack(side=LEFT)

        self.combo_ativo = ttk.Combobox(barra_topo, state="readonly", width=20)
        self.combo_ativo.pack(side=LEFT, padx=(8, 0))
        self.combo_ativo.bind("<<ComboboxSelected>>", self.selecionar_ativo)

        ttk.Button(barra_topo, text="🔄  Atualizar lista", bootstyle="secondary-outline",
                   command=self.atualizar_lista_ativos).pack(side=RIGHT)

        resumo = ttk.Labelframe(self, text="Resumo da posição", padding=14, bootstyle="info")
        resumo.pack(fill=X, pady=(0, 12))

        self.label_quantidade = ttk.Label(resumo, text="Quantidade total: -", font=("Segoe UI", 10, "bold"))
        self.label_quantidade.grid(row=0, column=0, padx=16, sticky="w")

        self.label_preco_medio = ttk.Label(resumo, text="Preço médio: -", font=("Segoe UI", 10, "bold"))
        self.label_preco_medio.grid(row=0, column=1, padx=16, sticky="w")

        self.label_valor_investido = ttk.Label(resumo, text="Valor investido: -", font=("Segoe UI", 10, "bold"))
        self.label_valor_investido.grid(row=0, column=2, padx=16, sticky="w")

        # --- Seção de Períodos Sazonais (só aparece para FIIs) ---
        self.frame_periodos = ttk.Labelframe(
            self, text="Períodos Sazonais (recorrente, todo mês -- baseado no dia do mês)",
            padding=12, bootstyle="warning"
        )

        ttk.Label(self.frame_periodos, text="Melhor dia de compra:").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.entry_melhor_dia = ttk.Entry(self.frame_periodos, width=5)
        self.entry_melhor_dia.grid(row=0, column=1, padx=5, pady=5)

        ttk.Label(self.frame_periodos, text="Período de compra: dia").grid(row=0, column=2, padx=(20, 5), pady=5, sticky="w")
        self.entry_compra_inicio = ttk.Entry(self.frame_periodos, width=5)
        self.entry_compra_inicio.grid(row=0, column=3, padx=2, pady=5)
        ttk.Label(self.frame_periodos, text="até").grid(row=0, column=4, padx=2, pady=5)
        self.entry_compra_fim = ttk.Entry(self.frame_periodos, width=5)
        self.entry_compra_fim.grid(row=0, column=5, padx=2, pady=5)

        ttk.Label(self.frame_periodos, text="Período de venda: dia").grid(row=0, column=6, padx=(20, 5), pady=5, sticky="w")
        self.entry_venda_inicio = ttk.Entry(self.frame_periodos, width=5)
        self.entry_venda_inicio.grid(row=0, column=7, padx=2, pady=5)
        ttk.Label(self.frame_periodos, text="até").grid(row=0, column=8, padx=2, pady=5)
        self.entry_venda_fim = ttk.Entry(self.frame_periodos, width=5)
        self.entry_venda_fim.grid(row=0, column=9, padx=2, pady=5)

        ttk.Button(self.frame_periodos, text="Salvar", bootstyle="primary",
                   command=self.salvar_periodos_sazonais).grid(row=0, column=10, padx=(15, 5), pady=5)

        ttk.Label(self.frame_periodos, text="Dias válidos: 1 a 31. Deixe em branco o que não quiser usar. "
                                              "Períodos que viram o mês (ex: 28 até 5) são aceitos.",
                   font=("Segoe UI", 8), bootstyle="secondary").grid(
            row=1, column=0, columnspan=11, padx=5, pady=(0, 5), sticky="w"
        )

        # --- Formulário de lotes ---
        form = ttk.Labelframe(self, text="Registrar compra/venda", padding=12, bootstyle="secondary")
        form.pack(fill=X, pady=(0, 6))

        ttk.Label(form, text="Data (DD/MM/AAAA)").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.entry_data = ttk.Entry(form, width=12)
        self.entry_data.grid(row=0, column=1, padx=5, pady=5)

        ttk.Button(form, text="📅 Hoje", bootstyle="secondary-outline", width=8,
                   command=self.preencher_data_hoje).grid(row=0, column=2, padx=(0, 10), pady=5)

        ttk.Label(form, text="Operação").grid(row=0, column=3, padx=5, pady=5, sticky="w")
        self.combo_operacao = ttk.Combobox(form, values=["Compra", "Venda"], state="readonly", width=10)
        self.combo_operacao.set("Compra")
        self.combo_operacao.grid(row=0, column=4, padx=5, pady=5)

        ttk.Label(form, text="Preço/cota").grid(row=0, column=5, padx=5, pady=5, sticky="w")
        self.entry_preco = ttk.Entry(form, width=10)
        self.entry_preco.grid(row=0, column=6, padx=5, pady=5)

        ttk.Label(form, text="Quantidade").grid(row=0, column=7, padx=5, pady=5, sticky="w")
        self.entry_quantidade = ttk.Entry(form, width=10)
        self.entry_quantidade.grid(row=0, column=8, padx=5, pady=5)

        ttk.Button(form, text="Adicionar", bootstyle="primary",
                   command=self.adicionar_lote_form).grid(row=0, column=9, padx=(15, 5), pady=5)

        ttk.Label(self, text="💡 Dica: dê duplo clique no Preço ou na Quantidade de um lote já existente "
                              "para editar rapidamente.",
                   font=("Segoe UI", 8), bootstyle="secondary").pack(anchor="w", pady=(0, 10))

        colunas = ("data", "operacao", "preco", "quantidade")

        self.tree = ttk.Treeview(self, columns=colunas, show="headings",
                                  height=12, bootstyle="dark")
        self.tree.heading("data", text="Data")
        self.tree.heading("operacao", text="Operação")
        self.tree.heading("preco", text="Preço (duplo clique)")
        self.tree.heading("quantidade", text="Quantidade (duplo clique)")

        self.tree.column("data", width=110, anchor="center")
        self.tree.column("operacao", width=100, anchor="center")
        self.tree.column("preco", width=150, anchor="center")
        self.tree.column("quantidade", width=170, anchor="center")

        self.tree.tag_configure("venda", foreground="#e74c3c")
        self.tree.tag_configure("compra", foreground="#2ecc71")

        self.tree.bind("<Double-1>", self.iniciar_edicao_celula)
        self.tree.bind("<Button-1>", self._fechar_edicao_se_aberta)

        scrollbar = ttk.Scrollbar(self, orient=VERTICAL, command=self.tree.yview, bootstyle="round")
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

        ttk.Button(self, text="🗑  Remover lote selecionado", bootstyle="danger-outline",
                   command=self.remover_lote_selecionado).pack(side=BOTTOM, pady=(12, 0))

    def preencher_data_hoje(self):
        hoje = datetime.now().strftime("%d/%m/%Y")
        self.entry_data.delete(0, tk.END)
        self.entry_data.insert(0, hoje)

    def atualizar_lista_ativos(self):
        self.ativos = listar_ativos_cadastrados()

        classes_com_ativos = sorted({a["classe_nome"] for a in self.ativos})
        self.combo_classe["values"] = classes_com_ativos

        if not classes_com_ativos:
            self.combo_classe.set("")
            self.combo_ativo["values"] = []
            self.combo_ativo.set("")
            self.ticker_selecionado = None
            self._limpar_tela()
            return

        classe_atual = self.combo_classe.get()
        if classe_atual not in classes_com_ativos:
            classe_atual = classes_com_ativos[0]
            self.combo_classe.set(classe_atual)

        self._atualizar_combo_ativo_por_classe()

    def _atualizar_combo_ativo_por_classe(self):
        classe = self.combo_classe.get()
        tickers = sorted(a["ticker"] for a in self.ativos if a["classe_nome"] == classe)

        self.combo_ativo["values"] = tickers

        ticker_atual = self.combo_ativo.get()
        if ticker_atual not in tickers:
            ticker_atual = tickers[0] if tickers else ""
            self.combo_ativo.set(ticker_atual)

        self.ticker_selecionado = ticker_atual or None
        self.classe_selecionada = classe

        if self.ticker_selecionado:
            self.atualizar_tudo()
        else:
            self._limpar_tela()

    def selecionar_classe(self, event=None):
        self.combo_ativo.set("")
        self._atualizar_combo_ativo_por_classe()

    def selecionar_ativo(self, event=None):
        self.ticker_selecionado = self.combo_ativo.get()
        self.atualizar_tudo()

    def atualizar_tudo(self):
        self.atualizar_resumo()
        self.atualizar_tabela_lotes()
        self._atualizar_visibilidade_periodos()

    def _limpar_tela(self):
        self.label_quantidade.config(text="Quantidade total: -")
        self.label_preco_medio.config(text="Preço médio: -")
        self.label_valor_investido.config(text="Valor investido: -")
        self.tree.delete(*self.tree.get_children())
        self.frame_periodos.pack_forget()

    def atualizar_resumo(self):
        if not self.ticker_selecionado:
            return

        posicao = calcular_posicao_ativo(self.ticker_selecionado)

        self.label_quantidade.config(text=f"Quantidade total: {posicao['quantidade_total']}")
        self.label_preco_medio.config(text=f"Preço médio: R$ {numero_br(posicao['preco_medio'], 4)}")
        self.label_valor_investido.config(text=f"Valor investido: {moeda_br(posicao['valor_investido'])}")

    def atualizar_tabela_lotes(self):
        self._fechar_edicao_se_aberta()
        self.tree.delete(*self.tree.get_children())

        if not self.ticker_selecionado:
            return

        for lote in listar_lotes(self.ticker_selecionado):
            tag = "compra" if lote["operacao"] == "Compra" else "venda"
            self.tree.insert(
                "", "end",
                values=(
                    data_iso_para_br(lote["data_compra"]),
                    lote["operacao"],
                    numero_br(lote["preco"], 4),
                    lote["quantidade"]
                ),
                iid=str(lote["id"]),
                tags=(tag,)
            )

    # ---------- Períodos Sazonais (FIIs) ----------

    def _atualizar_visibilidade_periodos(self):
        if not self.ticker_selecionado or self.classe_selecionada != "FII":
            self.frame_periodos.pack_forget()
            return

        self.frame_periodos.pack(fill=X, pady=(0, 12), before=self.frame_periodos.master.winfo_children()[
            list(self.frame_periodos.master.winfo_children()).index(self.frame_periodos) - 1
        ] if False else None)
        # Reposiciona a seção logo abaixo do resumo, sempre que reaparecer
        self.frame_periodos.pack(fill=X, pady=(0, 12))

        config = obter_periodo_fii(self.ticker_selecionado) or {}

        for entry, chave in [
            (self.entry_melhor_dia, "melhor_dia_compra"),
            (self.entry_compra_inicio, "periodo_compra_inicio"),
            (self.entry_compra_fim, "periodo_compra_fim"),
            (self.entry_venda_inicio, "periodo_venda_inicio"),
            (self.entry_venda_fim, "periodo_venda_fim"),
        ]:
            entry.delete(0, tk.END)
            valor = config.get(chave)
            if valor is not None:
                entry.insert(0, str(valor))

    def _ler_dia_opcional(self, entry) -> int | None:
        texto = entry.get().strip()
        if not texto:
            return None
        try:
            dia = int(texto)
            if not (1 <= dia <= 31):
                raise ValueError
            return dia
        except ValueError:
            raise ValueError(f"'{texto}' não é um dia válido (use um número de 1 a 31).")

    def salvar_periodos_sazonais(self):
        if not self.ticker_selecionado or self.classe_selecionada != "FII":
            return

        try:
            melhor_dia = self._ler_dia_opcional(self.entry_melhor_dia)
            compra_inicio = self._ler_dia_opcional(self.entry_compra_inicio)
            compra_fim = self._ler_dia_opcional(self.entry_compra_fim)
            venda_inicio = self._ler_dia_opcional(self.entry_venda_inicio)
            venda_fim = self._ler_dia_opcional(self.entry_venda_fim)
        except ValueError as e:
            messagebox.showerror("Dia inválido", str(e))
            return

        if (compra_inicio is None) != (compra_fim is None):
            messagebox.showwarning("Período incompleto", "Preencha os dois dias do período de compra, ou deixe ambos em branco.")
            return

        if (venda_inicio is None) != (venda_fim is None):
            messagebox.showwarning("Período incompleto", "Preencha os dois dias do período de venda, ou deixe ambos em branco.")
            return

        salvar_periodo_fii(
            self.ticker_selecionado,
            melhor_dia_compra=melhor_dia,
            periodo_compra_inicio=compra_inicio,
            periodo_compra_fim=compra_fim,
            periodo_venda_inicio=venda_inicio,
            periodo_venda_fim=venda_fim,
        )

        messagebox.showinfo("Salvo", f"Períodos sazonais de {self.ticker_selecionado} salvos com sucesso.")

    # ---------- Edição de preço/quantidade por duplo clique ----------

    def _fechar_edicao_se_aberta(self, event=None):
        if self._entry_edicao is not None:
            self._entry_edicao.destroy()
            self._entry_edicao = None

    def iniciar_edicao_celula(self, event):
        self._fechar_edicao_se_aberta()

        row_id = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)

        if not row_id:
            return

        if col not in ("#3", "#4"):
            return

        campo = "preco" if col == "#3" else "quantidade"

        bbox = self.tree.bbox(row_id, col)
        if not bbox:
            return
        x, y, largura, altura = bbox

        lote_id = int(row_id)
        valor_atual = self.tree.set(row_id, campo)

        entry = ttk.Entry(self.tree)
        entry.insert(0, valor_atual)
        entry.select_range(0, "end")
        entry.place(x=x, y=y, width=largura, height=altura)
        entry.focus()
        self._entry_edicao = entry

        def confirmar(event=None):
            texto = entry.get().strip().replace(",", ".")
            self._fechar_edicao_se_aberta()
            if not texto:
                return

            if campo == "preco":
                try:
                    novo_preco = float(texto)
                    if novo_preco <= 0:
                        raise ValueError
                except ValueError:
                    messagebox.showerror("Preço inválido", "Informe um número positivo (ex: 35,50).")
                    return
                atualizar_lote(lote_id, preco=novo_preco)
            else:
                try:
                    nova_quantidade = int(float(texto))
                    if nova_quantidade <= 0:
                        raise ValueError
                except ValueError:
                    messagebox.showerror("Quantidade inválida", "Informe um número inteiro positivo (ex: 100).")
                    return
                atualizar_lote(lote_id, quantidade=nova_quantidade)

            self.atualizar_tudo()

        def cancelar(event=None):
            self._fechar_edicao_se_aberta()

        entry.bind("<Return>", confirmar)
        entry.bind("<FocusOut>", confirmar)
        entry.bind("<Escape>", cancelar)

    # ---------- Formulário de adicionar ----------

    def adicionar_lote_form(self):
        if not self.ticker_selecionado:
            messagebox.showwarning("Nenhum ativo selecionado", "Cadastre um ativo na aba Cadastro primeiro.")
            return

        data_br = self.entry_data.get().strip()
        operacao = self.combo_operacao.get()
        preco_texto = self.entry_preco.get().strip().replace(",", ".")
        quantidade_texto = self.entry_quantidade.get().strip()

        if not data_br or not preco_texto or not quantidade_texto:
            messagebox.showwarning("Campos incompletos", "Preencha data, preço e quantidade "
                                                            "(ou use o botão '📅 Hoje').")
            return

        try:
            data_iso = data_br_para_iso(data_br)
        except ValueError as e:
            messagebox.showerror("Data inválida", str(e))
            return

        try:
            preco = float(preco_texto)
            quantidade = int(quantidade_texto)
            if preco <= 0 or quantidade <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Valor inválido", "Preço e quantidade devem ser números positivos.")
            return

        adicionar_lote(self.ticker_selecionado, operacao, data_iso, preco, quantidade)

        self.entry_data.delete(0, tk.END)
        self.entry_preco.delete(0, tk.END)
        self.entry_quantidade.delete(0, tk.END)

        self.atualizar_tudo()

    def remover_lote_selecionado(self):
        selecionado = self.tree.selection()
        if not selecionado:
            messagebox.showinfo("Nada selecionado", "Selecione um lote para remover.")
            return

        lote_id = int(selecionado[0])

        if messagebox.askyesno("Confirmar remoção", "Remover este lote?"):
            remover_lote(lote_id)
            self.atualizar_tudo()