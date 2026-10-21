r"""
Preenche a MESMA planilha (classificacao_manual_testes.xlsx) com os casos
de discordância da Categoria B classificados em 3 tipos, numa aba nova
("Discordancias_B"). Segue o mesmo padrão do preencher_planilha.py: pode
ser rodado para os 3 projetos em sequência, sem sobrescrever.

Uso:
    python preencher_planilha_discordancias.py --projeto openrefine
    python preencher_planilha_discordancias.py --projeto geogebra --planilha "C:\caminho\classificacao_manual_testes.xlsx"
"""

import argparse
import json
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter


COLUNAS = [
    "Nome_Projeto", "Hash_Commit", "Diff_Modificacao",
    "LLM_Justificativa_Original", "Tipo_Discordancia_LLM",
    "Justificativa_Analise", "SUA_Avaliacao (preencha)", "Observacoes",
]


def garantir_aba(wb):
    if "Discordancias_B" not in wb.sheetnames:
        ws = wb.create_sheet("Discordancias_B")
        header_font = Font(name="Arial", size=11, bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="8E44AD", end_color="8E44AD", fill_type="solid")

        ws["A1"] = "Discordâncias da Categoria B classificadas (RQ4): Falso positivo vs. Lacuna real vs. Ambíguo"
        ws["A1"].font = Font(name="Arial", size=13, bold=True)
        ws.merge_cells("A1:D1")

        for c, nome in enumerate(COLUNAS, start=1):
            cell = ws.cell(row=3, column=c)
            cell.value = nome
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")

        larguras = [16, 22, 45, 40, 22, 40, 30, 35]
        for c, larg in enumerate(larguras, start=1):
            ws.column_dimensions[get_column_letter(c)].width = larg
        ws.row_dimensions[3].height = 30
        ws.freeze_panes = "A4"
    return wb["Discordancias_B"]


def main():
    parser = argparse.ArgumentParser(description="Preenche a planilha com as discordâncias classificadas.")
    parser.add_argument("--projeto", required=True)
    parser.add_argument("--entrada", default=None, help="Caminho do classificacao_discordancias_b_<projeto>.json")
    parser.add_argument("--planilha", default="classificacao_manual_testes.xlsx", help="Caminho da planilha")
    args = parser.parse_args()

    caminho_entrada = args.entrada or f"classificacao_discordancias_b_{args.projeto}.json"
    with open(caminho_entrada, "r", encoding="utf-8") as f:
        casos = json.load(f)

    wb = openpyxl.load_workbook(args.planilha)
    ws = garantir_aba(wb)

    normal_font = Font(name="Arial", size=10)
    wrap = Alignment(wrap_text=True, vertical="top")

    linha = 4
    while ws.cell(row=linha, column=2).value not in (None, ""):
        linha += 1
    linha_inicial = linha

    for caso in casos:
        valores = [
            args.projeto,
            caso.get("commit", ""),
            caso.get("diff_codigo", ""),
            caso.get("llm_justificativa", ""),
            caso.get("tipo_discordancia", ""),
            caso.get("justificativa_analise", ""),
            "",  # SUA_Avaliacao - fica em branco
            "",  # Observacoes
        ]
        for c, valor in enumerate(valores, start=1):
            cell = ws.cell(row=linha, column=c)
            cell.value = valor
            cell.font = normal_font
            if c in [3, 4, 6, 8]:
                cell.alignment = wrap
        linha += 1

    linha_final = linha - 1

    dv_tipo = DataValidation(
        type="list",
        formula1='"Falso positivo da LLM,Possível lacuna real,Ambíguo"',
        allow_blank=True,
    )
    ws.add_data_validation(dv_tipo)
    dv_tipo.add(f"G4:G{linha_final}")

    wb.save(args.planilha)

    print(f"Adicionadas {len(casos)} linhas (linhas {linha_inicial} a {linha_final}) do projeto '{args.projeto}'.")
    print(f"Planilha salva em: {args.planilha}")


if __name__ == "__main__":
    main()
