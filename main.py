from database import (
    criar_tabelas, criar_tabela_opcoes, criar_tabela_notas_importadas,
    salvar_operacao_opcao, listar_opcoes, nota_ja_importada, registrar_nota_importada
)
from nota_corretagem import extrair_dados_nota, consolidar_negocios, formatar_posicao

if __name__ == "__main__":
    criar_tabelas()
    criar_tabela_opcoes()
    criar_tabela_notas_importadas()

    caminho = input("Caminho do PDF da nota de corretagem: ").strip().strip('"')

    dados = extrair_dados_nota(caminho)
    numero_nota = dados["numero_nota"]

    print(f"\nNúmero da nota: {numero_nota}")
    print(f"Data do pregão: {dados['data_pregao']}")

    if numero_nota and nota_ja_importada(numero_nota):
        print(f"\n🚫 Esta nota (nº {numero_nota}) já foi importada anteriormente. "
              "Importação cancelada para evitar duplicidade.")
    else:
        consolidado = consolidar_negocios(dados["negocios"])

        print("\nOperações identificadas nesta nota:")
        for n in consolidado:
            print(f"  {formatar_posicao(n)}  ({n['tipo_opcao']}, {n['operacao']}, preço_médio={n['preco']})")

        confirmar = input("\nConfirmar e salvar essas operações na carteira real? (s/n): ").strip().lower()

        if confirmar == "s":
            for n in consolidado:
                salvar_operacao_opcao(n, origem='real')

            if numero_nota:
                registrar_nota_importada(numero_nota, dados["data_pregao"])

            print("\n✅ Operações salvas com sucesso!")
        else:
            print("\n❌ Importação cancelada, nada foi salvo.")

    print("\n--- Posição atual em opções (carteira real) ---")
    for op in listar_opcoes(origem='real'):
        sinal_str = f"{op['quantidade']:+d}".replace("+", "")
        print(f"  {sinal_str:>6} {op['ticker']:15} ({op['tipo_opcao']}) preço_médio={op['preco_medio']}")