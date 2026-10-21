"""
Script SEM custo: apenas conta quantos casos existem no dataset, em cada
categoria, para você saber o tamanho real do experimento ANTES de rodar
a LLM e gastar créditos.

Uso:
    python contar_casos.py
"""

import json

ARQUIVO_DATASET = r"C:\projeto_tcc\repositorios\openrefine\mineracao\datasets\dataset_openrefine.json"


def main():
    with open(ARQUIVO_DATASET, "r", encoding="utf-8") as f:
        commits = json.load(f)

    total = len(commits)

    categoria_a = [
        c for c in commits
        if c.get("has_source_code_change") and c.get("has_e2e_test_change")
    ]

    categoria_b = [
        c for c in commits
        if c.get("has_source_code_change") and not c.get("has_e2e_test_change")
    ]

    # Dentro da Categoria A, conta quantos arquivos de teste individuais existem
    # (cada arquivo de teste = 1 chamada à LLM), descontando os que têm "before" vazio
    total_chamadas_categoria_a = 0
    for c in categoria_a:
        for tc in c["test_changes"]:
            if tc["before"].strip():
                total_chamadas_categoria_a += 1

    # Na Categoria B, é 1 chamada por commit (avaliação única do diff)
    total_chamadas_categoria_b = len(categoria_b)

    total_chamadas = total_chamadas_categoria_a + total_chamadas_categoria_b

    print("=" * 60)
    print("CONTAGEM DO DATASET (sem custo, não chama a API)")
    print("=" * 60)
    print(f"Total de commits no dataset:               {total}")
    print(f"Commits Categoria A (código+teste mudaram): {len(categoria_a)}")
    print(f"Commits Categoria B (só código mudou):      {len(categoria_b)}")
    print()
    print(f"Chamadas à API estimadas - Categoria A:     {total_chamadas_categoria_a}")
    print(f"Chamadas à API estimadas - Categoria B:      {total_chamadas_categoria_b}")
    print(f"TOTAL DE CHAMADAS À API SE RODAR TUDO:      {total_chamadas}")
    print("=" * 60)


if __name__ == "__main__":
    main()