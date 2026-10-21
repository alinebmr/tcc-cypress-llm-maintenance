r"""
Preenche automaticamente a planilha de classificação
(classificacao_manual_testes.xlsx) com os dados de um
classificacao_llm_<projeto>.json.

Preenche TODAS as colunas, incluindo a sugestão da LLM-juiz para
Tipo_Mudanca, LLM_Alterou_Semelhante_Humano e Humano_Deixou_Algo_Importante
(com a justificativa em Observacoes). Você revisa e corrige diretamente
na célula quando discordar.

Uso:
    python preencher_planilha.py --projeto geogebra
    python preencher_planilha.py --projeto openrefine --planilha "C:\caminho\classificacao_manual_testes.xlsx"

Por padrão, procura:
    - entrada:  classificacao_llm_<projeto>.json  (na pasta atual)
    - planilha: classificacao_manual_testes.xlsx  (na pasta atual)
Este script ADICIONA linhas depois da última já preenchida (não sobrescreve).
"""

import argparse
import json
import openpyxl
from openpyxl.styles import Font, Alignment
from openpyxl.worksheet.datavalidation import DataValidation


def main():
    parser = argparse.ArgumentParser(description="Preenche a planilha a partir do JSON do LLM-juiz.")
    parser.add_argument("--projeto", required=True)
    parser.add_argument("--entrada", default=None, help="Caminho do classificacao_llm_<projeto>.json")
    parser.add_argument("--planilha", default="classificacao_manual_testes.xlsx", help="Caminho da planilha")
    args = parser.parse_args()

    caminho_entrada = args.entrada or f"classificacao_llm_{args.projeto}.json"
    with open(caminho_entrada, "r", encoding="utf-8") as f:
        casos = json.load(f)

    wb = openpyxl.load_workbook(args.planilha)
    ws = wb["Classificacao"]

    normal_font = Font(name="Arial", size=10)
    wrap = Alignment(wrap_text=True, vertical="top")

    linha = 2
    while ws.cell(row=linha, column=2).value not in (None, ""):
        linha += 1

    linha_inicial = linha

    for caso in casos:
        ws.cell(row=linha, column=1, value=args.projeto).font = normal_font
        ws.cell(row=linha, column=2, value=caso.get("commit", "")).font = normal_font
        ws.cell(row=linha, column=3, value=caso.get("tipo_mudanca", "")).font = normal_font

        c4 = ws.cell(row=linha, column=4, value=caso.get("diff_codigo", ""))
        c4.font = normal_font
        c4.alignment = wrap

        ws.cell(row=linha, column=5, value=caso.get("arquivo_teste", "")).font = normal_font

        c6 = ws.cell(row=linha, column=6, value=caso.get("teste_llm_gerado", ""))
        c6.font = normal_font
        c6.alignment = wrap

        c7 = ws.cell(row=linha, column=7, value=caso.get("teste_humano_after", ""))
        c7.font = normal_font
        c7.alignment = wrap

        ws.cell(row=linha, column=8, value=caso.get("llm_alterou_semelhante_humano", "")).font = normal_font
        ws.cell(row=linha, column=9, value=caso.get("humano_deixou_algo_importante", "")).font = normal_font

        just = caso.get("justificativa_llm_juiz", "")
        c10 = ws.cell(row=linha, column=10, value=f"[Sugestão LLM-juiz] {just}" if just else "")
        c10.font = normal_font
        c10.alignment = wrap

        linha += 1

    linha_final = linha - 1

    dv_tipo = DataValidation(
        type="list",
        formula1='"Estrutural,Renomeação de elemento,Lógica/comportamento,Mista"',
        allow_blank=True,
    )
    ws.add_data_validation(dv_tipo)
    dv_tipo.add(f"C2:C{linha_final}")

    dv_llm = DataValidation(type="list", formula1='"Sim,Não,Parcialmente"', allow_blank=True)
    ws.add_data_validation(dv_llm)
    dv_llm.add(f"H2:H{linha_final}")

    dv_humano = DataValidation(type="list", formula1='"Sim,Não,Não se aplica"', allow_blank=True)
    ws.add_data_validation(dv_humano)
    dv_humano.add(f"I2:I{linha_final}")

    # Atualiza fórmulas da aba Resumo para cobrir o total real de linhas
    ws_resumo = wb["Resumo"]
    ws_resumo["B4"] = f'=COUNTA(Classificacao!B2:B{linha_final})'
    ws_resumo["B5"] = f'=COUNTIF(Classificacao!H2:H{linha_final},"Sim")'
    ws_resumo["B6"] = f'=COUNTIF(Classificacao!H2:H{linha_final},"Parcialmente")'
    ws_resumo["B7"] = f'=COUNTIF(Classificacao!H2:H{linha_final},"Não")'
    ws_resumo["B8"] = f'=COUNTIF(Classificacao!I2:I{linha_final},"Sim")'
    for i, tipo in enumerate(["Estrutural", "Renomeação de elemento", "Lógica/comportamento", "Mista"], start=13):
        ws_resumo[f"B{i}"] = f'=COUNTIF(Classificacao!C2:C{linha_final},"{tipo}")'

    wb.save(args.planilha)

    print(f"Adicionadas {len(casos)} linhas (linhas {linha_inicial} a {linha_final}) do projeto '{args.projeto}'.")
    print(f"Planilha salva em: {args.planilha}")
    print("Revise cada linha e corrija diretamente as colunas C, H e I quando discordar da sugestão da LLM-juiz.")


if __name__ == "__main__":
    main()