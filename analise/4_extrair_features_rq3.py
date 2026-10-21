"""
Extrai features (características) de cada caso da Categoria B, a partir do
resultados_<projeto>.json já existente - SEM chamar a API de novo (grátis).

Features extraídas:
- tamanho_diff_caracteres: tamanho do diff em caracteres
- tamanho_diff_linhas: número de linhas do diff
- qtd_arquivos_alterados: quantos arquivos de código mudaram nesse commit
- extensoes_arquivos: quais extensões de arquivo foram alteradas (.java, .js, .ts etc)
- tem_arquivo_teste_unitario: heurística simples (contém "test" ou "spec" no
  caminho de algum arquivo de código, sugerindo teste unitário fora do
  escopo E2E)

Junta essas features com o resultado da LLM (llm_precisa_mudar_teste,
concorda_com_humano) para permitir análise estatística (RQ3).

Uso:
    python extrair_features_categoria_b.py --projeto openrefine --entrada resultados_openrefine.json
    (repita para cada projeto, ou rode para vários de uma vez com --entrada glob)

Gera:
    features_categoria_b_<projeto>.json
    features_categoria_b_<projeto>.csv  (mais fácil de abrir/analisar depois)
"""

import argparse
import csv
import json
import re


def extrair_features(caso):
    diff = caso.get("diff_codigo", "")

    tamanho_caracteres = len(diff)
    tamanho_linhas = diff.count("\n") + 1 if diff else 0

    # Conta quantos blocos "# Arquivo: ..." existem (cada um = 1 arquivo alterado)
    arquivos = re.findall(r"# Arquivo: (.+)", diff)
    qtd_arquivos = len(arquivos)

    extensoes = set()
    for arq in arquivos:
        m = re.search(r"\.(\w+)$", arq.strip())
        if m:
            extensoes.add(m.group(1).lower())

    tem_teste_unitario = any(
        ("test" in a.lower() or "spec" in a.lower()) for a in arquivos
    )

    # Conta linhas adicionadas (+) e removidas (-) no diff, como proxy de magnitude da mudança
    linhas_add = len(re.findall(r"^\+[^+]", diff, re.MULTILINE))
    linhas_rem = len(re.findall(r"^-[^-]", diff, re.MULTILINE))

    return {
        "tamanho_diff_caracteres": tamanho_caracteres,
        "tamanho_diff_linhas": tamanho_linhas,
        "qtd_arquivos_alterados": qtd_arquivos,
        "extensoes_arquivos": ",".join(sorted(extensoes)) if extensoes else "",
        "tem_arquivo_teste_unitario_no_diff": tem_teste_unitario,
        "linhas_adicionadas": linhas_add,
        "linhas_removidas": linhas_rem,
        "total_linhas_alteradas": linhas_add + linhas_rem,
    }


def main():
    parser = argparse.ArgumentParser(description="Extrai features da Categoria B para análise (RQ3).")
    parser.add_argument("--projeto", required=True)
    parser.add_argument("--entrada", default=None, help="Caminho do resultados_<projeto>.json")
    args = parser.parse_args()

    caminho_entrada = args.entrada or f"../experimento_llm/outputs/resultados_{args.projeto}.json"

    with open(caminho_entrada, "r", encoding="utf-8") as f:
        resultados = json.load(f)

    casos_b = [r for r in resultados if r.get("categoria") == "B_codigo_mudou_teste_nao_mudou"]

    print(f"Extraindo features de {len(casos_b)} casos de Categoria B do projeto '{args.projeto}'...")

    registros = []
    for caso in casos_b:
        features = extrair_features(caso)
        registro = {
            "projeto": args.projeto,
            "commit": caso.get("commit", ""),
            "llm_precisa_mudar_teste": caso.get("llm_precisa_mudar_teste", ""),
            "concorda_com_humano": caso.get("concorda_com_humano", ""),
            "llm_justificativa": caso.get("llm_justificativa", ""),
            **features,
            "Decisao_LLM_Necessidade_Manutencao": caso.get(
            "llm_precisa_mudar_teste", ""
            ),
            "Necessidade_Real_Manutencao": "",
        }
        registros.append(registro)

    arquivo_json = f"processed_outputs/features_categoria_b_{args.projeto}.json"
    with open(arquivo_json, "w", encoding="utf-8") as f:
        json.dump(registros, f, ensure_ascii=False, indent=2)

    arquivo_csv = f"processed_outputs/features_categoria_b_{args.projeto}.csv"
    if registros:
        with open(arquivo_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(registros[0].keys()))
            writer.writeheader()
            writer.writerows(registros)

    print(f"Salvo: {arquivo_json}")
    print(f"Salvo: {arquivo_csv}")

    # Resumo rápido: tamanho médio do diff por SIM/NAO
    from collections import defaultdict
    grupos = defaultdict(list)
    for r in registros:
        grupos[r["llm_precisa_mudar_teste"]].append(r["tamanho_diff_linhas"])

    print("\nTamanho médio do diff (linhas) por decisão da LLM:")
    for grupo, valores in grupos.items():
        media = sum(valores) / len(valores) if valores else 0
        print(f"  {grupo}: média={media:.1f} linhas (n={len(valores)})")


if __name__ == "__main__":
    main()
