import argparse
import json
import os
import openpyxl
from openpyxl.styles import Font, Alignment
from openpyxl.worksheet.datavalidation import DataValidation


def main():
    parser = argparse.ArgumentParser(description="Preenche a planilha a partir do JSON do LLM-juiz.")
    parser.add_argument("--projeto", required=True, help="Nome do projeto (ex: geogebra, openrefine)")
    parser.add_argument("--entrada", default=None, help="Caminho personalizado do classificacao_llm_<projeto>.json")
    parser.add_argument("--planilha", default=None, help="Caminho personalizado da planilha")
    args = parser.parse_args()

    caminho_entrada = args.entrada or os.path.join("..", "experimento_llm", "outputs", f"classificacao_llm_{args.projeto}.json")
    caminho_planilha = args.planilha or os.path.join("..", "datasets", "classificacao_manual_testes.xlsx")

    if not os.path.exists(caminho_entrada):
        caminho_entrada = f"../experimento_llm/outputs/classificacao_{args.projeto}.json"
    if not os.path.exists(caminho_planilha):
        caminho_planilha = "classificacao_manual_testes.xlsx"

    print(f"Lendo dados de: {caminho_entrada}")
    with open(caminho_entrada, "r", encoding="utf-8") as f:
        casos = json.load(f)

    print(f"Atualizando planilha: {caminho_planilha}")
    wb = openpyxl.load_workbook(caminho_planilha)
    ws = wb["Classificacao"]

    normal_font = Font(name="Arial", size=10)
    wrap = Alignment(wrap_text=True, vertical="top")

    linha = 2
    while ws.cell(row=linha, column=2).value not in (None, ""):
        linha += 1

    linha_inicial = linha

    for caso in casos:
        ws.cell(row=linha, column=1, value=args.projeto).font = normal_font                  # Coluna A
        ws.cell(row=linha, column=2, value=caso.get("commit", "")).font = normal_font       # Coluna B
        ws.cell(row=linha, column=3, value=caso.get("tipo_mudanca", "")).font = normal_font # Coluna C

        c4 = ws.cell(row=linha, column=4, value=caso.get("diff_codigo", ""))                 # Coluna D
        c4.font = normal_font
        c4.alignment = wrap

        ws.cell(row=linha, column=5, value=caso.get("arquivo_teste", "")).font = normal_font # Coluna E

        c6 = ws.cell(row=linha, column=6, value=caso.get("teste_antigo", ""))               # Coluna F (Before)
        c6.font = normal_font
        c6.alignment = wrap

        c7 = ws.cell(row=linha, column=7, value=caso.get("teste_llm_gerado", ""))           # Coluna G
        c7.font = normal_font
        c7.alignment = wrap

        c8 = ws.cell(row=linha, column=8, value=caso.get("teste_humano_after", ""))         # Coluna H (After)
        c8.font = normal_font
        c8.alignment = wrap

        ws.cell(row=linha, column=9, value=caso.get("llm_alterou_semelhante_humano", "")).font = normal_font  # Coluna I
        ws.cell(row=linha, column=10, value=caso.get("humano_deixou_algo_importante", "")).font = normal_font # Coluna J

        just = caso.get("justificativa_llm_juiz", "")
        c11 = ws.cell(row=linha, column=11, value=f"[Sugestão LLM-juiz] {just}" if just else "") # Coluna K
        c11.font = normal_font
        c11.alignment = wrap

        linha += 1

    linha_final = linha - 1

    # Validações aplicadas às colunas corretas (C, I, J)
    dv_tipo = DataValidation(
        type="list",
        formula1='"Estrutural,Renomeação de elemento,Lógica/comportamento,Mista"',
        allow_blank=True,
    )
    ws.add_data_validation(dv_tipo)
    dv_tipo.add(f"C2:C{linha_final}")

    dv_llm = DataValidation(type="list", formula1='"Sim,Não,Parcialmente"', allow_blank=True)
    ws.add_data_validation(dv_llm)
    dv_llm.add(f"I2:I{linha_final}") # Coluna I

    dv_humano = DataValidation(type="list", formula1='"Sim,Não,Não se aplica"', allow_blank=True)
    ws.add_data_validation(dv_humano)
    dv_humano.add(f"J2:J{linha_final}") # Coluna J

    # Atualiza fórmulas da aba Resumo cobrindo o total real de linhas e colunas corretas
    if "Resumo" in wb.sheetnames:
        ws_resumo = wb["Resumo"]
        ws_resumo["B4"] = f'=COUNTA(Classificacao!B2:B{linha_final})'
        ws_resumo["B5"] = f'=COUNTIF(Classificacao!I2:I{linha_final},"Sim")'
        ws_resumo["B6"] = f'=COUNTIF(Classificacao!I2:I{linha_final},"Parcialmente")'
        ws_resumo["B7"] = f'=COUNTIF(Classificacao!I2:I{linha_final},"Não")'
        ws_resumo["B8"] = f'=COUNTIF(Classificacao!J2:J{linha_final},"Sim")'
        for i, tipo in enumerate(["Estrutural", "Renomeação de elemento", "Lógica/comportamento", "Mista"], start=13):
            ws_resumo[f"B{i}"] = f'=COUNTIF(Classificacao!C2:C{linha_final},"{tipo}")'

    wb.save(caminho_planilha)

    print(f"Sucesso! Adicionadas {len(casos)} linhas (linhas {linha_inicial} a {linha_final}) do projeto '{args.projeto}'.")
    print(f"Planilha salva em: {caminho_planilha}")


if __name__ == "__main__":
    main()