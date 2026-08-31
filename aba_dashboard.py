import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from datetime import datetime

from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

import dialogs as messagebox
from formatacao import numero_br, moeda_br
from database import (
    listar_ativos_cadastrados, atualizar_percentual_recomendado, calcular_resumo_carteira,
    obter_configuracao, salvar_configuracao, MARGEM_RECOMENDACAO_PADRAO
)
from cotacoes import buscar_cotacoes_yfinance


class AbaDashboard(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=16)

        self.cotacoes = {}

        self._montar_layout()
        self.atualizar()

    def _montar_layout(self):
        barra_topo = ttk.Frame(self)
        barra_topo.pack(fill=X, pady=(0, 4))

        ttk.Label(barra_topo, text="Dashboard da Carteira",
                   font=("Segoe UI", 13, "bold")).pack(side=LEFT)

        ttk.Label(barra_topo, text="Margem p/ recomendação (%)").pack(side=RIGHT, padx=(6, 4))
        self.entry_margem = ttk.Entry(barra_topo, width=6)
        margem_salva = obter_configuracao("margem_recomendacao", str(MARGEM_RECOMENDACAO_PADRAO))
        self.entry_margem.insert(0, margem_salva)
        self.entry_margem.pack(side=RIGHT)

        ttk.Button(barra_topo, text="🔄  Atualizar Cotações", bootstyle="info",
                   command=self.atualizar_cotacoes).pack(side=RIGHT, padx=(0, 14))

        self.label_ultima_atualizacao = ttk.Label(
            self, text="Cotações: usando preço médio (sem consulta ainda)",
            font=("Segoe UI", 8), bootstyle="secondary"
        )
        self.label_ultima_atualizacao.pack(anchor="w")

        ttk.Label(
            self, text="⚠ A recomendação e a quantidade sugerida comparam o preço atual com cada lote de "
                       "compra individual. A sazonalidade FII compara o dia de hoje com os períodos que você "
                       "cadastrou em 'Meus Ativos'. Nenhum dos dois é uma recomendação de investimento real.",
            font=("Segoe UI", 8), bootstyle="warning", wraplength=1000, justify="left"
        ).pack(anchor="w", pady=(0, 12))

        self.frame_cards = ttk.Frame(self)
        self.frame_cards.pack(fill=X, pady=(0, 14))

        form = ttk.Labelframe(self, text="Definir % recomendada do ativo (dentro da classe)",
                               padding=12, bootstyle="secondary")
        form.pack(fill=X, pady=(0, 14))

        ttk.Label(form, text="Ativo").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.combo_ativo_meta = ttk.Combobox(form, state="readonly", width=18)
        self.combo_ativo_meta.grid(row=0, column=1, padx=5, pady=5)

        ttk.Label(form, text="% recomendada").grid(row=0, column=2, padx=5, pady=5, sticky="w")
        self.entry_percentual = ttk.Entry(form, width=8)
        self.entry_percentual.grid(row=0, column=3, padx=5, pady=5)

        ttk.Button(form, text="Salvar", bootstyle="primary",
                   command=self.salvar_percentual).grid(row=0, column=4, padx=(15, 5), pady=5)

        barra_classe = ttk.Frame(self)
        barra_classe.pack(fill=X, pady=(0, 10))

        ttk.Label(barra_classe, text="Classe", font=("Segoe UI", 11, "bold")).pack(side=LEFT)

        self.combo_classe = ttk.Combobox(barra_classe, state="readonly", width=18)
        self.combo_classe.pack(side=LEFT, padx=(8, 0))
        self.combo_classe.bind("<<ComboboxSelected>>", lambda e: self._atualizar_tabela_e_grafico())

        colunas = ("preco_medio", "preco_mercado", "recomendacao", "qtd_sugerida", "sazonalidade",
                   "qtd_total", "valor_investido", "valor_atual",
                   "pct_patrimonio", "pct_classe", "pct_recomendada", "aporte")

        self.tree = ttk.Treeview(self, columns=colunas, show="tree headings",
                                  height=8, bootstyle="dark")
        self.tree.heading("#0", text="Ativo")
        self.tree.heading("preco_medio", text="Preço Médio")
        self.tree.heading("preco_mercado", text="Preço Atual")
        self.tree.heading("recomendacao", text="Recomendação")
        self.tree.heading("qtd_sugerida", text="Qtd. Sugerida")
        self.tree.heading("sazonalidade", text="Sazonalidade FII")
        self.tree.heading("qtd_total", text="Qtd. Total")
        self.tree.heading("valor_investido", text="Valor Investido")
        self.tree.heading("valor_atual", text="Valor Atual")
        self.tree.heading("pct_patrimonio", text="% Patrimônio")
        self.tree.heading("pct_classe", text="% da Classe")
        self.tree.heading("pct_recomendada", text="% Recomendada")
        self.tree.heading("aporte", text="Aporte Necessário")

        larguras = {
            "#0": 100, "preco_medio": 85, "preco_mercado": 85, "recomendacao": 150,
            "qtd_sugerida": 95, "sazonalidade": 170, "qtd_total": 70,
            "valor_investido": 105, "valor_atual": 105,
            "pct_patrimonio": 95, "pct_classe": 85, "pct_recomendada": 100, "aporte": 115
        }
        self.tree.column("#0", width=larguras["#0"])
        for col in colunas:
            self.tree.column(col, width=larguras[col], anchor="center")

        self.tree.tag_configure("aporte_positivo", foreground="#2ecc71")
        self.tree.tag_configure("aporte_negativo", foreground="#e74c3c")
        self.tree.tag_configure("sem_cotacao", foreground="#f39c12")
        self.tree.tag_configure("favoravel_compra", foreground="#2ecc71")
        self.tree.tag_configure("favoravel_venda", foreground="#e74c3c")

        self.tree.pack(fill=X, pady=(0, 14))

        self.frame_grafico = ttk.Labelframe(self, text="Distribuição dentro da classe", padding=8,
                                             bootstyle="secondary")
        self.frame_grafico.pack(fill=BOTH, expand=True)

    def atualizar_cotacoes(self):
        ativos = listar_ativos_cadastrados()
        tickers = [a["ticker"] for a in ativos]

        if not tickers:
            messagebox.showinfo("Nenhum ativo", "Cadastre ao menos um ativo antes de buscar cotações.")
            return

        try:
            self.cotacoes = buscar_cotacoes_yfinance(tickers)
        except Exception as e:
            messagebox.showerror(
                "Erro ao buscar cotações",
                f"Não foi possível consultar o Yahoo Finance:\n{e}\n\n"
                "Verifique sua conexão com a internet."
            )
            return

        nao_encontrados = [t for t in tickers if t not in self.cotacoes]

        agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        texto = f"Cotações atualizadas em {agora} — {len(self.cotacoes)} de {len(tickers)} tickers"
        if nao_encontrados:
            texto += f" (sem cotação: {', '.join(nao_encontrados)})"
        self.label_ultima_atualizacao.config(text=texto)

        self.atualizar()

    def _obter_margem(self) -> float:
        texto = self.entry_margem.get().strip().replace(",", ".")
        try:
            margem = float(texto)
            if margem < 0:
                raise ValueError
        except ValueError:
            margem = MARGEM_RECOMENDACAO_PADRAO
            self.entry_margem.delete(0, "end")
            self.entry_margem.insert(0, str(margem))

        salvar_configuracao("margem_recomendacao", str(margem))
        return margem

    def atualizar(self):
        self._carregar_combo_ativo_meta()
        self._carregar_combo_classe()
        self._montar_cards()
        self._atualizar_tabela_e_grafico()

    def _carregar_combo_ativo_meta(self):
        self.ativos = listar_ativos_cadastrados()
        tickers = [a["ticker"] for a in self.ativos]
        self.combo_ativo_meta["values"] = tickers
        if tickers and not self.combo_ativo_meta.get():
            self.combo_ativo_meta.set(tickers[0])

    def _carregar_combo_classe(self):
        classes_com_ativos = sorted({a["classe_nome"] for a in self.ativos})
        self.combo_classe["values"] = classes_com_ativos

        classe_atual = self.combo_classe.get()
        if classes_com_ativos and classe_atual not in classes_com_ativos:
            self.combo_classe.set(classes_com_ativos[0])
        elif not classes_com_ativos:
            self.combo_classe.set("")

    def _montar_cards(self):
        for widget in self.frame_cards.winfo_children():
            widget.destroy()

        margem = self._obter_margem()
        resumo = calcular_resumo_carteira(self.cotacoes, margem)

        card_total = ttk.Labelframe(self.frame_cards, text="Patrimônio Total", padding=10, bootstyle="info")
        card_total.pack(side=LEFT, padx=(0, 10), fill=Y)
        ttk.Label(card_total, text=moeda_br(resumo["total_geral"]),
                   font=("Segoe UI", 13, "bold")).pack()

        for classe, total in sorted(resumo["totais_por_classe"].items()):
            card = ttk.Labelframe(self.frame_cards, text=classe, padding=10, bootstyle="secondary")
            card.pack(side=LEFT, padx=(0, 10), fill=Y)
            ttk.Label(card, text=moeda_br(total), font=("Segoe UI", 12, "bold")).pack()

    def _atualizar_tabela_e_grafico(self):
        self.tree.delete(*self.tree.get_children())

        classe_selecionada = self.combo_classe.get()
        margem = self._obter_margem()
        resumo = calcular_resumo_carteira(self.cotacoes, margem)

        linhas_classe = sorted(
            (l for l in resumo["linhas"] if l["classe"] == classe_selecionada),
            key=lambda x: x["ticker"]
        )

        for l in linhas_classe:
            aporte = l["aporte_necessario"]
            if aporte is None:
                aporte_str = "-"
                tag_aporte = ""
            else:
                aporte_str = moeda_br(aporte)
                tag_aporte = "aporte_positivo" if aporte >= 0 else "aporte_negativo"

            preco_mercado_str = numero_br(l["preco_mercado"], 2) if l["preco_mercado"] is not None else "—"

            qtd_sugerida_str = str(l["quantidade_sugerida"]) if l["quantidade_sugerida"] is not None else "-"

            tag_recomendacao = ""
            if "Compra" in l["recomendacao"]:
                tag_recomendacao = "favoravel_compra"
            elif "Venda" in l["recomendacao"]:
                tag_recomendacao = "favoravel_venda"

            tag_final = tag_recomendacao or tag_aporte
            if l["preco_mercado"] is None:
                tag_final = "sem_cotacao"

            self.tree.insert(
                "", "end",
                text=l["ticker"],
                values=(
                    numero_br(l["preco_medio"], 2),
                    preco_mercado_str,
                    l["recomendacao"],
                    qtd_sugerida_str,
                    l["status_periodo_fii"],
                    l["quantidade_total"],
                    moeda_br(l["valor_investido"]),
                    moeda_br(l["valor_atual"]),
                    f"{numero_br(l['percentual_patrimonio'], 2)}%",
                    f"{numero_br(l['percentual_classe'], 2)}%",
                    f"{numero_br(l['percentual_recomendado'], 2)}%",
                    aporte_str,
                ),
                tags=(tag_final,) if tag_final else ()
            )

        self._montar_grafico(linhas_classe, classe_selecionada)

    def _montar_grafico(self, linhas, nome_classe):
        for widget in self.frame_grafico.winfo_children():
            widget.destroy()

        if not linhas:
            ttk.Label(self.frame_grafico, text="Nenhum ativo nessa classe ainda.",
                       bootstyle="secondary").pack(pady=30)
            return

        cores = ttk.Style().colors

        fig = Figure(figsize=(7.5, 3.2), dpi=100)
        fig.patch.set_facecolor(cores.bg)

        ax = fig.add_subplot(111)
        ax.set_facecolor(cores.bg)

        tickers = [l["ticker"] for l in linhas]
        percentuais = [l["percentual_classe"] for l in linhas]

        barras = ax.bar(tickers, percentuais, color=cores.primary)

        ax.set_ylabel("% da classe", color=cores.fg)
        ax.set_title(f"{nome_classe} — participação de cada ativo", color=cores.fg, fontsize=11)
        ax.tick_params(axis="x", colors=cores.fg)
        ax.tick_params(axis="y", colors=cores.fg)

        for spine in ax.spines.values():
            spine.set_color(cores.border)

        ax.set_ylim(0, max(percentuais) * 1.2 if percentuais else 100)

        for barra, pct in zip(barras, percentuais):
            ax.text(barra.get_x() + barra.get_width() / 2, barra.get_height(),
                     f"{numero_br(pct, 1)}%", ha="center", va="bottom", color=cores.fg, fontsize=9)

        fig.tight_layout()

        canvas = FigureCanvasTkAgg(fig, master=self.frame_grafico)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=BOTH, expand=True)

    def salvar_percentual(self):
        ticker = self.combo_ativo_meta.get()
        percentual_texto = self.entry_percentual.get().strip().replace(",", ".")

        if not ticker:
            messagebox.showwarning("Nenhum ativo", "Cadastre um ativo na aba Cadastro primeiro.")
            return

        if not percentual_texto:
            messagebox.showwarning("Campo vazio", "Informe o percentual recomendado.")
            return

        try:
            percentual = float(percentual_texto)
            if not (0 <= percentual < 100):
                raise ValueError
        except ValueError:
            messagebox.showerror("Valor inválido", "O percentual deve ser um número entre 0 e 99,99.")
            return

        ativo_id = next((a["id"] for a in self.ativos if a["ticker"] == ticker), None)
        if ativo_id is None:
            messagebox.showerror("Erro", "Ativo não encontrado. Atualize a aba e tente novamente.")
            return

        atualizar_percentual_recomendado(ativo_id, percentual)
        self.entry_percentual.delete(0, "end")
        self.atualizar()