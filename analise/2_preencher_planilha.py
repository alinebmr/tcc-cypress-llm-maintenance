import argparse
import json
import os
import openpyxl
from openpyxl.styles import Alignment, Font


def main():
    parser = argparse.ArgumentParser(
        description="Preenche as planilhas a partir dos JSONs de resultados (Categorias A e B)."
    )
    parser.add_argument(
        "--projeto",
        required=True,
        help="Nome do projeto (ex: geogebra, openrefine, cypress-real-world)",
    )
    parser.add_argument(
        "--planilha", default=None, help="Caminho personalizado da planilha"
    )
    args = parser.parse_args()

    caminho_planilha = args.planilha or os.path.join(
        "..", "datasets", "classificacao_manual_testes.xlsx"
    )
    if not os.path.exists(caminho_planilha):
        caminho_planilha = "classificacao_manual_testes.xlsx"

    dir_outputs = os.path.join("..", "experimento_llm", "outputs")
    if not os.path.exists(dir_outputs):
        dir_outputs = "experimento_llm/outputs"

    path_json_a = os.path.join(dir_outputs, f"resultados_{args.projeto}_categoria_A.json")
    path_json_b = os.path.join(dir_outputs, f"resultados_{args.projeto}_categoria_B.json")

    print(f"Atualizando planilha: {caminho_planilha}")
    wb = openpyxl.load_workbook(caminho_planilha)

    normal_font = Font(name="Arial", size=10)
    
    # Alinhamentos definidos
    content_top_left = Alignment(horizontal="left", vertical="top", wrap_text=True)
    content_top_center = Alignment(horizontal="center", vertical="top", wrap_text=True)
    content_top_center_col5 = Alignment(horizontal="center", vertical="top", wrap_text=True)

    total_inseridos_a = 0
    total_inseridos_b = 0

    # Função auxiliar para buscar chaves alternativas no JSON
    def get_first(d, keys, default=""):
        for k in keys:
            if k in d and d[k] is not None:
                return d[k]
        return default

    # ----------------------------------------------------
    # Processar Categoria A
    # ----------------------------------------------------
    if os.path.exists(path_json_a) and "Categoria A" in wb.sheetnames:
        print(f"Lendo dados da Categoria A: {path_json_a}")
        with open(path_json_a, "r", encoding="utf-8") as f:
            casos_a = json.load(f)
        
        ws_a = wb["Categoria A"]
        linha_a = 2
        while ws_a.cell(row=linha_a, column=2).value not in (None, ""):
            linha_a += 1

        for caso in casos_a:
            ws_a.cell(row=linha_a, column=1, value=args.projeto).alignment = content_top_center
            ws_a.cell(row=linha_a, column=2, value=get_first(caso, ["commit", "commit_id", "sha"])).alignment = content_top_center
            
            # Tipo de Mudança
            tipo_m = get_first(caso, ["tipo_mudanca", "tipo", "classification", "change_type"])
            ws_a.cell(row=linha_a, column=3, value=tipo_m).alignment = content_top_left
            
            # Diff do Código
            diff = get_first(caso, ["diff_codigo", "diff", "code_diff", "patch"])
            ws_a.cell(row=linha_a, column=4, value=diff).alignment = content_top_left
            
            # LLM Identificou Necessidade de Ajuste (Coluna 5: Alinhado no topo e centralizado)
            val_nec = get_first(caso, ["llm_precisa_mudar_teste", "llm_acertou_necessidade", "precisa_ajuste", "necessidade_ajuste"])
            ws_a.cell(row=linha_a, column=5, value=val_nec).alignment = content_top_center_col5
            
            # Arquivo de Teste
            arq_t = get_first(caso, ["arquivo_teste", "test_file", "path_test"])
            ws_a.cell(row=linha_a, column=6, value=arq_t).alignment = content_top_left
            
            # Testes (Before, LLM, After)
            ws_a.cell(row=linha_a, column=7, value=get_first(caso, ["teste_antigo", "test_before", "before"])).alignment = content_top_left
            ws_a.cell(row=linha_a, column=8, value=get_first(caso, ["teste_llm_gerado", "test_llm", "generated_test"])).alignment = content_top_left
            ws_a.cell(row=linha_a, column=9, value=get_first(caso, ["teste_humano_after", "test_after", "after"])).alignment = content_top_left
            
            # Justificativa LLM
            just = get_first(caso, ["justificativa_llm_juiz", "justificativa", "reasoning", "explanation"])
            ws_a.cell(row=linha_a, column=10, value=f"[Sugestão LLM-juiz] {just}" if just else "").alignment = content_top_left
            
            for col in range(1, 11):
                ws_a.cell(row=linha_a, column=col).font = normal_font

            linha_a += 1
            total_inseridos_a += 1

    # ----------------------------------------------------
    # Processar Categoria B
    # ----------------------------------------------------
    if os.path.exists(path_json_b) and "Categoria B" in wb.sheetnames:
        print(f"Lendo dados da Categoria B: {path_json_b}")
        with open(path_json_b, "r", encoding="utf-8") as f:
            casos_b = json.load(f)
        
        ws_b = wb["Categoria B"]
        linha_b = 2
        while ws_b.cell(row=linha_b, column=2).value not in (None, ""):
            linha_b += 1

        for caso in casos_b:
            ws_b.cell(row=linha_b, column=1, value=args.projeto).alignment = content_top_center
            ws_b.cell(row=linha_b, column=2, value=get_first(caso, ["commit", "commit_id", "sha"])).alignment = content_top_center
            
            tipo_m = get_first(caso, ["tipo_mudanca", "tipo", "classification", "change_type"])
            ws_b.cell(row=linha_b, column=3, value=tipo_m).alignment = content_top_left
            
            diff = get_first(caso, ["diff_codigo", "diff", "code_diff", "patch"])
            ws_b.cell(row=linha_b, column=4, value=diff).alignment = content_top_left
            
            # LLM Identificou Necessidade de Ajuste (Coluna 5: Alinhado no topo e centralizado)
            val_nec = get_first(caso, ["llm_precisa_mudar_teste", "llm_acertou_necessidade", "precisa_ajuste", "necessidade_ajuste"])
            ws_b.cell(row=linha_b, column=5, value=val_nec).alignment = content_top_center_col5
            
            just = get_first(caso, ["justificativa_llm_juiz", "justificativa", "reasoning", "explanation"])
            ws_b.cell(row=linha_b, column=6, value=f"[Sugestão LLM-juiz] {just}" if just else "").alignment = content_top_left
            
            for col in range(1, 7):
                ws_b.cell(row=linha_b, column=col).font = normal_font

            linha_b += 1
            total_inseridos_b += 1

    wb.save(caminho_planilha)

    print(f"\nSucesso!")
    print(f"- Adicionados {total_inseridos_a} casos na aba 'Categoria A'.")
    print(f"- Adicionados {total_inseridos_b} casos na aba 'Categoria B'.")
    print(f"Planilha salva em: {caminho_planilha}")


if __name__ == "__main__":
    main()