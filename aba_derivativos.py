import tkinter as tk
import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from tkinter import filedialog

import dialogs as messagebox
from database import (
    listar_opcoes, salvar_operacao_opcao, ajustar_quantidade_opcao,
    definir_quantidade_opcao, remover_opcao,
    nota_ja_importada, registrar_nota_importada,
    listar_classes, cadastrar_ativo, listar_ativos_cadastrados, adicionar_lote
)
from nota_corretagem import (
    extrair_dados_nota, consolidar_negocios, consolidar_operacoes_acoes, formatar_posicao
)
from opcoes_utils import interpretar_ticker_opcao
from formatacao import data_br_para_iso


class JanelaEscolherClasseNovoTicker(ttk.Toplevel):
    """
    Pop-up modal exibido quando a nota traz um ticker de ação/FII/ETF que
    ainda não está cadastrado. Bloqueia a execução até o usuário escolher
    a classe (e cadastrar) ou pular aquele ticker.
    """

    def __init__(self, parent, ticker: str):
        super().__init__(parent)
        self.title("Novo ativo encontrado na nota")
        self.geometry("380x190")
        self.resizable(False, False)

        self.resultado_classe_id = None  # None = usuário optou por pular

        ttk.Label(self, text=f"O ticker '{ticker}' ainda não está cadastrado.",
                   font=("Segoe UI", 10, "bold"), wraplength=340, justify="center").pack(pady=(18, 4), padx=16)
        ttk.Label(self, text="Selecione a classe para cadastrá-lo agora:").pack(pady=(0, 8))

        self.classes = listar_classes()
        nomes = [c["nome"] for c in self.classes]

        self.combo_classe = ttk.Combobox(self, values=nomes, state="readonly", width=22)
        if nomes:
            self.combo_classe.set(nomes[0])
        self.combo_classe.pack(pady=(0, 18))

        botoes = ttk.Frame(self)
        botoes.pack()

        ttk.Button(botoes, text="Cadastrar", bootstyle="primary",
                   command=self.confirmar).pack(side=LEFT, padx=5)
        ttk.Button(botoes, text="Pular este ticker", bootstyle="secondary-outline",
                   command=self.pular).pack(side=LEFT, padx=5)

        self.transient(parent)
        self.grab_set()

    def confirmar(self):
        nome = self.combo_classe.get()
        classe = next((c for c in self.classes if c["nome"] == nome), None)
        self.resultado_classe_id = classe["id"] if classe else None
        self.destroy()

    def pular(self):
        self.resultado_classe_id = None
        self.destroy()


class AbaDerivativos(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=16)

        self._entry_edicao = None
        self._montar_layout()
        self.atualizar_tabela()

    def _montar_layout(self):
        barra_topo = ttk.Frame(self)
        barra_topo.pack(fill=X, pady=(0, 12))

        ttk.Label(barra_topo, text="Posição em Opções — Carteira Real",
                   font=("Segoe UI", 13, "bold")).pack(side=LEFT)

        ttk.Button(barra_topo, text="📥  Importar Nota", bootstyle="success",
                   command=self.importar_nota).pack(side=RIGHT)

        ttk.Button(barra_topo, text="🔄  Atualizar", bootstyle="secondary-outline",
                   command=self.atualizar_tabela).pack(side=RIGHT, padx=(0, 8))

        ttk.Label(self, text="💡 Ao importar uma nota, ações/FIIs/ETFs à vista encontrados nela "
                              "também são adicionados automaticamente em 'Meus Ativos'.",
                   font=("Segoe UI", 8), bootstyle="secondary").pack(anchor="w", pady=(0, 6))

        form = ttk.Labelframe(self, text="Adicionar novo ticker manualmente",
                               padding=12, bootstyle="secondary")
        form.pack(fill=X, pady=(0, 6))

        ttk.Label(form, text="Ticker").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.entry_ticker = ttk.Entry(form, width=18)
        self.entry_ticker.grid(row=0, column=1, padx=5, pady=5)

        ttk.Label(form, text="Quantidade").grid(row=0, column=2, padx=5, pady=5, sticky="w")
        self.entry_quantidade = ttk.Entry(form, width=10)
        self.entry_quantidade.grid(row=0, column=3, padx=5, pady=5)

        ttk.Label(form, text="Operação").grid(row=0, column=4, padx=5, pady=5, sticky="w")
        self.combo_operacao = ttk.Combobox(form, values=["Compra", "Venda"], state="readonly", width=10)
        self.combo_operacao.set("Compra")
        self.combo_operacao.grid(row=0, column=5, padx=5, pady=5)

        ttk.Button(form, text="Adicionar/Ajustar", bootstyle="primary",
                   command=self.ajustar_manual).grid(row=0, column=6, padx=(15, 5), pady=5)

        ttk.Label(self, text="💡 Dica: dê duplo clique na quantidade de um ticker já existente na tabela "
                              "para editar rapidamente (ex: trocar 1500 por -1500).",
                   font=("Segoe UI", 8), bootstyle="secondary").pack(anchor="w", pady=(0, 10))

        colunas = ("tipo", "quantidade")

        self.tree = ttk.Treeview(self, columns=colunas, show="tree headings",
                                  height=17, bootstyle="dark")
        self.tree.heading("#0", text="Ticker")
        self.tree.heading("tipo", text="Tipo")
        self.tree.heading("quantidade", text="Quantidade (duplo clique p/ editar)")

        self.tree.column("#0", width=280)
        self.tree.column("tipo", width=100, anchor="center")
        self.tree.column("quantidade", width=220, anchor="center")

        self.tree.tag_configure("vendida", foreground="#e74c3c")
        self.tree.tag_configure("comprada", foreground="#2ecc71")
        self.tree.tag_configure("grupo", font=("Segoe UI", 10, "bold"))

        self.tree.bind("<Double-1>", self.iniciar_edicao_quantidade)
        self.tree.bind("<Button-1>", self._fechar_edicao_se_aberta)

        scrollbar = ttk.Scrollbar(self, orient=VERTICAL, command=self.tree.yview, bootstyle="round")
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

        ttk.Button(self, text="🗑  Remover selecionado", bootstyle="danger-outline",
                   command=self.remover_selecionado).pack(side=BOTTOM, pady=(12, 0))

    def atualizar_tabela(self):
        self._fechar_edicao_se_aberta()
        self.tree.delete(*self.tree.get_children())

        opcoes = listar_opcoes(origem="real")

        grupos = {}
        for op in opcoes:
            grupos.setdefault(op["ativo_base"], []).append(op)

        for ativo_base in sorted(grupos.keys()):
            grupo_id = self.tree.insert("", "end", text=ativo_base, open=True, tags=("grupo",))

            opcoes_do_grupo = sorted(grupos[ativo_base], key=lambda o: o["ticker"])

            for op in opcoes_do_grupo:
                qtd = op["quantidade"]
                tag = "comprada" if qtd > 0 else "vendida"
                qtd_str = f"{qtd:+d}".replace("+", "")

                self.tree.insert(
                    grupo_id, "end",
                    text=op["ticker"],
                    values=(op["tipo_opcao"], qtd_str),
                    tags=(tag,)
                )

    # ---------- Edição de quantidade por duplo clique ----------

    def _fechar_edicao_se_aberta(self, event=None):
        if self._entry_edicao is not None:
            self._entry_edicao.destroy()
            self._entry_edicao = None

    def iniciar_edicao_quantidade(self, event):
        self._fechar_edicao_se_aberta()

        row_id = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)

        if not row_id or self.tree.parent(row_id) == "":
            return

        if col != "#2":
            return

        bbox = self.tree.bbox(row_id, col)
        if not bbox:
            return
        x, y, largura, altura = bbox

        ticker = self.tree.item(row_id, "text")
        valor_atual = self.tree.set(row_id, "quantidade")

        entry = ttk.Entry(self.tree)
        entry.insert(0, valor_atual)
        entry.select_range(0, "end")
        entry.place(x=x, y=y, width=largura, height=altura)
        entry.focus()
        self._entry_edicao = entry

        def confirmar(event=None):
            texto = entry.get().strip()
            self._fechar_edicao_se_aberta()
            if not texto:
                return

            try:
                nova_quantidade = int(float(texto))
            except ValueError:
                messagebox.showerror("Quantidade inválida", "Informe um número inteiro (ex: 1500 ou -1500).")
                return

            if nova_quantidade == 0:
                if not messagebox.askyesno(
                    "Remover ticker?",
                    f"Definir a quantidade de '{ticker}' como 0 vai removê-lo da carteira real. Continuar?"
                ):
                    self.atualizar_tabela()
                    return
                remover_opcao(ticker, origem="real")
            else:
                definir_quantidade_opcao(ticker, nova_quantidade, origem="real")

            self.atualizar_tabela()

        def cancelar(event=None):
            self._fechar_edicao_se_aberta()

        entry.bind("<Return>", confirmar)
        entry.bind("<FocusOut>", confirmar)
        entry.bind("<Escape>", cancelar)

    # ---------- Formulário de adicionar/ajustar ----------

    def ajustar_manual(self):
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

        delta = quantidade if operacao == "Compra" else -quantidade
        ajustar_quantidade_opcao(ticker, delta, info_ticker, origem="real")

        self.entry_ticker.delete(0, tk.END)
        self.entry_quantidade.delete(0, tk.END)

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

        if not messagebox.askyesno("Confirmar remoção", f"Remover completamente '{ticker}' da carteira real?"):
            return

        remover_opcao(ticker, origem="real")
        self.atualizar_tabela()

    # ---------- Importação de nota (opções + ações/FIIs/ETFs) ----------

    def importar_nota(self):
        caminho = filedialog.askopenfilename(
            title="Selecione a nota de corretagem",
            filetypes=[("Arquivos PDF", "*.pdf")]
        )

        if not caminho:
            return

        try:
            dados = extrair_dados_nota(caminho)
        except Exception as e:
            messagebox.showerror("Erro ao ler PDF", f"Não foi possível ler o arquivo:\n{e}")
            return

        numero_nota = dados["numero_nota"]

        if numero_nota and nota_ja_importada(numero_nota):
            messagebox.showwarning(
                "Nota já importada",
                f"A nota nº {numero_nota} já foi importada anteriormente.\nNada foi alterado."
            )
            return

        consolidado_opcoes = consolidar_negocios(dados["negocios"])
        consolidado_acoes = consolidar_operacoes_acoes(dados["acoes"])

        if not consolidado_opcoes and not consolidado_acoes:
            messagebox.showinfo("Nenhuma operação encontrada",
                                 "Não foram encontradas operações de opções ou ações/FIIs/ETFs nesta nota.")
            return

        # Monta o preview combinando as duas seções
        partes_preview = []

        if consolidado_opcoes:
            linhas_opcoes = [
                formatar_posicao(n) + f"  ({n['tipo_opcao']}, {n['operacao']}, preço médio {n['preco']})"
                for n in consolidado_opcoes
            ]
            partes_preview.append("OPÇÕES:\n" + "\n".join(linhas_opcoes))

        if consolidado_acoes:
            linhas_acoes = [
                f"{a['quantidade']} {a['ticker']}  ({a['operacao']}, preço médio {a['preco']})"
                for a in consolidado_acoes
            ]
            partes_preview.append("AÇÕES/FIIs/ETFs:\n" + "\n".join(linhas_acoes))

        texto_preview = "\n\n".join(partes_preview)

        confirmar = messagebox.askyesno(
            "Confirmar importação",
            f"Nota nº {numero_nota} — {dados['data_pregao']}\n\n"
            f"Operações identificadas:\n\n{texto_preview}\n\n"
            "Confirmar e salvar na carteira real?"
        )

        if not confirmar:
            return

        # Salva as opções (fluxo já existente)
        for n in consolidado_opcoes:
            salvar_operacao_opcao(n, origem="real")

        # Salva as ações/FIIs/ETFs, cadastrando novos tickers quando necessário
        if consolidado_acoes:
            data_pregao_iso = None
            if dados["data_pregao"]:
                try:
                    data_pregao_iso = data_br_para_iso(dados["data_pregao"])
                except ValueError:
                    data_pregao_iso = None

            ativos_cadastrados = {a["ticker"] for a in listar_ativos_cadastrados()}
            tickers_pulados = []

            for a in consolidado_acoes:
                ticker = a["ticker"]

                if ticker not in ativos_cadastrados:
                    janela = JanelaEscolherClasseNovoTicker(self, ticker)
                    self.wait_window(janela)

                    if janela.resultado_classe_id is None:
                        tickers_pulados.append(ticker)
                        continue

                    cadastrar_ativo(ticker, janela.resultado_classe_id)
                    ativos_cadastrados.add(ticker)

                data_lote = data_pregao_iso or __import__("datetime").datetime.now().strftime("%Y-%m-%d")
                adicionar_lote(ticker, a["operacao"], data_lote, a["preco"], a["quantidade"])

            if tickers_pulados:
                messagebox.showinfo(
                    "Alguns tickers foram pulados",
                    f"Os seguintes tickers não foram importados (você optou por pular): "
                    f"{', '.join(tickers_pulados)}.\nVocê pode cadastrá-los depois e reimportar manualmente."
                )

        if numero_nota:
            registrar_nota_importada(numero_nota, dados["data_pregao"])

        messagebox.showinfo("Sucesso", "Operações importadas com sucesso!")
        self.atualizar_tabela()