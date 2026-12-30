"""Cria/migra as tabelas do banco ao abrir o app (o mesmo para a interface Tk e a Qt)."""

from database import (
    remover_tabelas_obsoletas, limpar_opcoes_zeradas, criar_tabela_cotacoes_cache,
    criar_tabela_opcoes, criar_tabela_notas_importadas,
    criar_tabela_classes, migrar_classes_padrao, criar_tabela_ativos_cadastrados, criar_tabela_lotes,
    migrar_ativos_cadastrados, criar_tabela_configuracoes, criar_tabela_fii_periodos,
    migrar_proventos, criar_tabela_proventos, limpar_proventos_duplicados, criar_tabela_pvp, criar_tabela_margem_garantia,
    criar_tabela_segmento_fii, criar_tabela_resumo_ativo, criar_tabela_resumo_ia,
    criar_tabela_classe_acao, criar_tabela_indicadores_acao, criar_tabela_classe_percentual,
    criar_tabela_catalogo_ativos, popular_catalogo_ativos, criar_tabela_valor_manual,
    criar_tabela_exterior, criar_tabela_margem_opcoes, migrar_sufixo_exterior_classe,
    criar_tabela_planejamento_vencimentos, criar_tabela_planejamento_rolagens,
    criar_tabela_yield_ignorado, criar_tabela_yield_manual,
    criar_tabela_wheel,
    criar_tabela_saldo_corretora, criar_tabela_gastos,
)
from rentabilidade import criar_tabelas_rentabilidade


def preparar_banco():
    criar_tabela_opcoes()
    criar_tabela_notas_importadas()
    criar_tabela_classes()
    migrar_classes_padrao()
    criar_tabela_ativos_cadastrados()
    migrar_ativos_cadastrados()
    criar_tabela_lotes()
    criar_tabela_configuracoes()
    criar_tabela_fii_periodos()
    migrar_proventos()
    criar_tabela_proventos()
    limpar_proventos_duplicados()
    criar_tabela_pvp()
    criar_tabela_margem_garantia()
    criar_tabela_segmento_fii()
    criar_tabela_resumo_ativo()
    criar_tabela_resumo_ia()
    criar_tabela_classe_acao()
    criar_tabela_indicadores_acao()
    criar_tabela_classe_percentual()
    migrar_sufixo_exterior_classe()
    criar_tabela_catalogo_ativos()
    popular_catalogo_ativos()
    criar_tabela_valor_manual()
    criar_tabela_exterior()
    criar_tabela_margem_opcoes()
    criar_tabela_planejamento_vencimentos()
    criar_tabela_planejamento_rolagens()
    criar_tabela_yield_ignorado()
    criar_tabela_yield_manual()
    criar_tabela_wheel()
    criar_tabela_saldo_corretora()
    criar_tabela_gastos()
    criar_tabela_cotacoes_cache()
    criar_tabelas_rentabilidade()
    # Manutenção: tabelas de versões antigas e posições de opções zeradas
    remover_tabelas_obsoletas()
    limpar_opcoes_zeradas()
