import tkinter as tk
import ttkbootstrap as ttk
from ttkbootstrap.constants import *

import dialogs as messagebox
from formatacao import numero_br, moeda_br
from database import (
    listar_opcoes, existe_posicao_simulada, copiar_posicao_real_para_simulada,
    ajustar_quantidade_simulada, remover_opcao,
    definir_preco_simulado, definir_quantidade_simulada, calcular_resultado_financeiro_simulado
)
from opcoes_utils import interpretar_ticker_opcao


class AbaSimular(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=16)

        self.filtro_tipo = tk.StringVar(value="Ambas")
        self.modo_monetario = False
        self._entry_edicao = None

        self._montar_layout()

        if not existe_posicao_simulada():
            copiar_posicao_real_para_simulada()

        self.atualizar_tabela()

    def _montar_layout(self):
        barra_topo = ttk.Frame(self)
        barra_topo.pack(fill=X, pady=(0, 12))

        ttk.Label(barra_topo, text="Simulação de Posição",
                   font=("Segoe UI", 13, "bold")).pack(side=LEFT)

        ttk.Button(barra_topo, text="↺  Resetar (posição real)", bootstyle="warning-outline",
                   command=self.resetar_simulacao).pack(side=RIGHT)

        ttk.Label(barra_topo, text="Filtrar:").pack(side=RIGHT, padx=(15, 5))
        filtro_combo = ttk.Combobox(
            barra_topo, textvariable=self.filtro_tipo,
            values=["Ambas", "Somente Calls", "Somente Puts"],
            state="readonly", width=15
        )
        filtro_combo.pack(side=RIGHT)
        filtro_combo.bind("<<ComboboxSelected>>", lambda e: self.atualizar_tabela())

        self.btn_modo = ttk.Button(barra_topo, text="💰  Ativar Simulação Monetária", bootstyle="success-outline",
                                    command=self.alternar_modo)
        self.btn_modo.pack(side=RIGHT, padx=(0, 10))

        self.frame_resultado = ttk.Labelframe(self, text="Resultado Financeiro da Simulação",
                                               padding=12, bootstyle="info")

        self.label_comprado = ttk.Label(self.frame_resultado, text="Total Comprado: -", font=("Segoe UI", 10, "bold"))
        self.label_comprado.grid(row=0, column=0, padx=16, sticky="w")

        self.label_vendido = ttk.Label(self.frame_resultado, text="Total Vendido: -", font=("Segoe UI", 10, "bold"))
        self.label_vendido.grid(row=0, column=1, padx=16, sticky="w")

        self.label_resultado = ttk.Label(self.frame_resultado, text="Resultado Líquido: -", font=("Segoe UI", 11, "bold"))
        self.label_resultado.grid(row=0, column=2, padx=16, sticky="w")

        self.label_aviso_sem_preco = ttk.Label(self.frame_resultado, text="", font=("Segoe UI", 8), bootstyle="warning")
        self.label_aviso_sem_preco.grid(row=1, column=0, columnspan=3, padx=16, pady=(4, 0), sticky="w")

        self.form = ttk.Labelframe(self, text="Adicionar / Ajustar posição na simulação",
                                    padding=12, bootstyle="secondary")
        self.form.pack(fill=X, pady=(0, 8))

        ttk.Label(self.form, text="Ticker").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.entry_ticker = ttk.Entry(self.form, width=18)
        self.entry_ticker.grid(row=0, column=1, padx=5, pady=5)

        ttk.Label(self.form, text="Quantidade").grid(row=0, column=2, padx=5, pady=5, sticky="w")
        self.entry_quantidade = ttk.Entry(self.form, width=10)
        self.entry_quantidade.grid(row=0, column=3, padx=5, pady=5)

        ttk.Label(self.form, text="Operação").grid(row=0, column=4, padx=5, pady=5, sticky="w")
        self.combo_operacao = ttk.Combobox(self.form, values=["Compra", "Venda"], state="readonly", width=10)
        self.combo_operacao.set("Compra")
        self.combo_operacao.grid(row=0, column=5, padx=5, pady=5)

        self.label_preco_form = ttk.Label(self.form, text="Preço (opcional)")
        self.entry_preco_form = ttk.Entry(self.form, width=10)

        self.btn_adicionar = ttk.Button(self.form, text="Adicionar", bootstyle="primary",
                                         command=self.adicionar_posicao)
        self.btn_adicionar.grid(row=0, column=6, padx=(15, 5), pady=5)

        ttk.Label(self, text="💡 Dica: dê duplo clique na quantidade (ou no preço, no modo monetário) "
                              "direto na tabela para editar rapidamente.",
                   font=("Segoe UI", 8), bootstyle="secondary").pack(anchor="w", pady=(0, 10))

        self.tree = ttk.Treeview(self, show="tree headings", height=14, bootstyle="dark")
        self._configurar_colunas_tree()

        self.tree.tag_configure("vendida", foreground="#e74c3c")
        self.tree.tag_configure("comprada", foreground="#2ecc71")
        self.tree.tag_configure("grupo", font=("Segoe UI", 10, "bold"))
        self.tree.tag_configure("sem_preco", foreground="#f39c12")

        self.tree.bind("<Double-1>", self.iniciar_edicao_celula)
        self.tree.bind("<Button-1>", self._fechar_edicao_se_aberta)

        scrollbar = ttk.Scrollbar(self, orient=VERTICAL, command=self.tree.yview, bootstyle="round")
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

        barra_inferior = ttk.Frame(self)
        barra_inferior.pack(fill=X, pady=(12, 0), side=BOTTOM)

        ttk.Button(barra_inferior, text="🗑  Remover selecionado", bootstyle="danger-outline",
                   command=self.remover_selecionado).pack(side=LEFT)

        self.btn_margem_b3 = ttk.Button(barra_inferior, text="📊  Consultar Margem (B3)", bootstyle="info",
                                         command=self.consultar_margem)
        self.btn_margem_b3.pack(side=RIGHT)

    def _configurar_colunas_tree(self):
        if self.modo_monetario:
            colunas = ("tipo", "quantidade", "preco")
            self.tree.configure(columns=colunas)
            self.tree.heading("preco", text="Preço (duplo clique p/ editar)")
            self.tree.column("preco", width=190, anchor="center")
        else:
            colunas = ("tipo", "quantidade")
            self.tree.configure(columns=colunas)

        self.tree.heading("#0", text="Ticker")
        self.tree.heading("tipo", text="Tipo")
        self.tree.heading("quantidade", text="Quantidade (duplo clique p/ editar)")
        self.tree.column("#0", width=260)
        self.tree.column("tipo", width=100, anchor="center")
        self.tree.column("quantidade", width=200, anchor="center")

    def alternar_modo(self):
        self._fechar_edicao_se_aberta()
        self.modo_monetario = not self.modo_monetario

        if self.modo_monetario:
            self.btn_modo.config(text="📊  Voltar à Simulação de Margem (B3)", bootstyle="warning-outline")
            self.frame_resultado.pack(fill=X, pady=(0, 12), before=self.form)
            self.label_preco_form.grid(row=0, column=7, padx=(10, 5), pady=5, sticky="w")
            self.entry_preco_form.grid(row=0, column=8, padx=5, pady=5)
            self.btn_margem_b3.pack_forget()
        else:
            self.btn_modo.config(text="💰  Ativar Simulação Monetária", bootstyle="success-outline")
            self.frame_resultado.pack_forget()
            self.label_preco_form.grid_forget()
            self.entry_preco_form.grid_forget()
            self.btn_margem_b3.pack(side=RIGHT)

        self._configurar_colunas_tree()
        self.atualizar_tabela()

    def _filtro_para_tipo_opcao(self):
        valor = self.filtro_tipo.get()
        if valor == "Somente Calls":
            return "CALL"
        if valor == "Somente Puts":
            return "PUT"
        return None

    def atualizar_tabela(self):
        self._fechar_edicao_se_aberta()
        self.tree.delete(*self.tree.get_children())

        tipo_opcao = self._filtro_para_tipo_opcao()
        opcoes = listar_opcoes(origem="simulada", tipo_opcao=tipo_opcao)

        grupos = {}
        for op in opcoes:
            grupos.setdefault(op["ativo_base"], []).append(op)

        for ativo_base in sorted(grupos.keys()):
            grupo_id = self.tree.insert("", "end", text=ativo_base, open=True, tags=("grupo",))

            opcoes_do_grupo = sorted(grupos[ativo_base], key=lambda o: o["ticker"])

            for op in opcoes_do_grupo:
                qtd = op["quantidade"]
                qtd_str = f"{qtd:+d}".replace("+", "")

                if self.modo_monetario:
                    tem_preco = op["preco_medio"] is not None
                    preco_str = numero_br(op["preco_medio"], 2) if tem_preco else "clique p/ definir"
                    tag = "sem_preco" if not tem_preco else ("comprada" if qtd > 0 else "vendida")
                    valores = (op["tipo_opcao"], qtd_str, preco_str)
                else:
                    tag = "comprada" if qtd > 0 else "vendida"
                    valores = (op["tipo_opcao"], qtd_str)

                self.tree.insert(
                    grupo_id, "end",
                    text=op["ticker"],
                    values=valores,
                    tags=(tag,)
                )

        if self.modo_monetario:
            self._atualizar_resultado_financeiro()

    def _atualizar_resultado_financeiro(self):
        resultado = calcular_resultado_financeiro_simulado()

        self.label_comprado.config(text=f"Total Comprado: {moeda_br(resultado['total_comprado'])}")
        self.label_vendido.config(text=f"Total Vendido: {moeda_br(resultado['total_vendido'])}")

        liquido = resultado["resultado_liquido"]
        cor = "success" if liquido >= 0 else "danger"
        sinal = "+" if liquido >= 0 else ""
        self.label_resultado.config(
            text=f"Resultado Líquido: {sinal}{moeda_br(liquido)}", bootstyle=cor
        )

        if resultado["sem_preco"]:
            self.label_aviso_sem_preco.config(
                text=f"⚠ Sem preço definido (não entram na soma): {', '.join(resultado['sem_preco'])}"
            )
        else:
            self.label_aviso_sem_preco.config(text="")

    # ---------- Edição de célula (preço OU quantidade) por duplo clique ----------

    def _fechar_edicao_se_aberta(self, event=None):
        if self._entry_edicao is not None:
            self._entry_edicao.destroy()
            self._entry_edicao = None

    def iniciar_edicao_celula(self, event):
        self._fechar_edicao_se_aberta()

        row_id = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)

        if not row_id or self.tree.parent(row_id) == "":
            return  # clicou fora de uma linha, ou clicou num grupo (ativo-base)

        colunas = self.tree["columns"]
        try:
            col_index = int(col.replace("#", "")) - 1
        except ValueError:
            return

        if col_index < 0 or col_index >= len(colunas):
            return

        nome_coluna = colunas[col_index]

        if nome_coluna == "preco" and not self.modo_monetario:
            return  # coluna de preço só existe/edita no modo monetário
        if nome_coluna not in ("preco", "quantidade"):
            return  # não edita a coluna "tipo"

        bbox = self.tree.bbox(row_id, col)
        if not bbox:
            return
        x, y, largura, altura = bbox

        ticker = self.tree.item(row_id, "text")
        valor_atual = self.tree.set(row_id, nome_coluna)
        texto_inicial = "" if valor_atual == "clique p/ definir" else valor_atual

        entry = ttk.Entry(self.tree)
        entry.insert(0, texto_inicial)
        entry.select_range(0, "end")
        entry.place(x=x, y=y, width=largura, height=altura)
        entry.focus()
        self._entry_edicao = entry

        def confirmar(event=None):
            texto = entry.get().strip().replace(",", ".")
            self._fechar_edicao_se_aberta()

            if not texto:
                return

            if nome_coluna == "preco":
                self._confirmar_edicao_preco(ticker, texto)
            else:
                self._confirmar_edicao_quantidade(ticker, texto)

        def cancelar(event=None):
            self._fechar_edicao_se_aberta()

        entry.bind("<Return>", confirmar)
        entry.bind("<FocusOut>", confirmar)
        entry.bind("<Escape>", cancelar)

    def _confirmar_edicao_preco(self, ticker: str, texto: str):
        try:
            preco = float(texto)
            if preco < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Preço inválido", "Informe um número válido (ex: 2,50).")
            return

        definir_preco_simulado(ticker, preco)
        self.atualizar_tabela()

    def _confirmar_edicao_quantidade(self, ticker: str, texto: str):
        try:
            nova_quantidade = int(float(texto))  # aceita "-1500" ou "-1500.0" digitado por engano
        except ValueError:
            messagebox.showerror("Quantidade inválida", "Informe um número inteiro (ex: 1500 ou -1500).")
            return

        if nova_quantidade == 0:
            if not messagebox.askyesno(
                "Remover ticker?",
                f"Definir a quantidade de '{ticker}' como 0 vai removê-lo da simulação. Continuar?"
            ):
                self.atualizar_tabela()  # redesenha para descartar a edição
                return
            remover_opcao(ticker, origem="simulada")
        else:
            definir_quantidade_simulada(ticker, nova_quantidade)

        self.atualizar_tabela()

    # ---------- Formulário de adicionar/ajustar ----------

    def adicionar_posicao(self):
        ticker = self.entry_ticker.get().strip().upper()
        quantidade_texto = self.entry_quantidade.get().strip()
        operacao = self.combo_operacao.get()

        if not ticker or not quantidade_texto:
            messagebox.showwarning("Campos incompletos", "Preencha o ticker e a quantidade.")
            return

        try:
            quantidade = int(quantidade_texto)
            if quantidade <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Quantidade inválida", "A quantidade deve ser um número inteiro positivo.")
            return

        try:
            info_ticker = interpretar_ticker_opcao(ticker)
        except ValueError as e:
            messagebox.showerror("Ticker inválido", str(e))
            return

        preco_informado = None
        if self.modo_monetario:
            preco_texto = self.entry_preco_form.get().strip().replace(",", ".")
            if preco_texto:
                try:
                    preco_informado = float(preco_texto)
                    if preco_informado < 0:
                        raise ValueError
                except ValueError:
                    messagebox.showerror("Preço inválido", "Informe um número válido (ex: 2,50) ou deixe em branco.")
                    return

        delta = quantidade if operacao == "Compra" else -quantidade
        ajustar_quantidade_simulada(ticker, delta, info_ticker)

        if preco_informado is not None:
            definir_preco_simulado(ticker, preco_informado)

        self.entry_ticker.delete(0, tk.END)
        self.entry_quantidade.delete(0, tk.END)
        self.entry_preco_form.delete(0, tk.END)

        self.atualizar_tabela()

    def remover_selecionado(self):
        selecionado = self.tree.selection()
        if not selecionado:
            messagebox.showinfo("Nada selecionado", "Selecione um ticker na lista para remover.")
            return

        item = selecionado[0]
        ticker = self.tree.item(item, "text")

        if self.tree.parent(item) == "":
            messagebox.showinfo("Selecione um ticker", "Selecione uma opção específica, não o grupo inteiro.")
            return

        remover_opcao(ticker, origem="simulada")
        self.atualizar_tabela()

    def resetar_simulacao(self):
        if not messagebox.askyesno(
            "Resetar simulação",
            "Isso vai descartar todas as alterações da simulação (incluindo preços definidos) "
            "e recarregar sua posição real. Continuar?"
        ):
            return

        copiar_posicao_real_para_simulada()

        self.filtro_tipo.set("Ambas")
        self.atualizar_tabela()

        total = len(listar_opcoes(origem="simulada"))
        messagebox.showinfo("Simulação resetada", f"Posição real recarregada: {total} ticker(s) na simulação.")

    def consultar_margem(self):
        messagebox.showinfo(
            "Em construção",
            "A consulta automática de margem no simulador B3 será implementada mais adiante."
        )