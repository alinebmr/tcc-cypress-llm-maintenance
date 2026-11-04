import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter
import pandas as pd
import os

def criar_ou_atualizar_planilha_separada():
    nome_arquivo = "classificacao_manual_testes.xlsx"

    # 1. Tentar ler dados existentes se o ficheiro já existir
    df_cat_a = pd.DataFrame()
    df_cat_b = pd.DataFrame()

    if os.path.exists(nome_arquivo):
        try:
            df_cat_a = pd.read_excel(nome_arquivo, sheet_name="Categoria A")
        except Exception:
            pass
        try:
            df_cat_b = pd.read_excel(nome_arquivo, sheet_name="Categoria B")
        except Exception:
            pass

    if df_cat_a.empty and df_cat_b.empty:
        try:
            df_class = pd.read_excel(nome_arquivo, sheet_name="Classificacao")
            if "Teste LLM Gerado" in df_class.columns:
                df_cat_a = df_class[df_class["Teste LLM Gerado"].notna() & (df_class["Teste LLM Gerado"].astype(str).str.strip() != "")].copy()
                df_cat_b = df_class[~df_class.index.isin(df_cat_a.index)].copy()
            else:
                df_cat_a = df_class.iloc[:min(len(df_class), 73)].copy()
                df_cat_b = df_class.iloc[73:].copy()
        except Exception:
            pass

    if df_cat_a.empty:
        amostra_cat_a = pd.DataFrame(columns=[
            "Projeto", "Commit", "Tipo de Mudança", "Diff do Código", 
            "LLM Identificou Necessidade de Ajuste de Teste", "Arquivo de Teste", 
            "Teste Humano (Before)", "Teste LLM Gerado", "Teste Humano (After)", 
            "Observações / Justificativa LLM",
            "IA Gerou Teste Semelhante (Manual)", "Humano Deixou Lacuna Importante (Manual)", 
            "Teste Executou Sem Erro (Manual)", 
            "Teste Passou No Codigo Novo (Manual)", "Notas Da Validação (Manual)"
        ])
    else:
        amostra_cat_a = df_cat_a

    if df_cat_b.empty:
        amostra_cat_b = pd.DataFrame(columns=[
            "Projeto", "Commit", "Tipo de Mudança", "Diff do Código", 
            "LLM Identificou Necessidade de Ajuste de Teste / Teste Novo", 
            "Observações / Justificativa LLM",
            "Humano Deixou Lacuna Importante (Manual)", 
            "Notas Da Validação (Manual)"
        ])
    else:
        amostra_cat_b = df_cat_b

    wb = openpyxl.Workbook()
    default_sheet = wb.active

    font_arial = Font(name="Arial", size=10)
    bold_font = Font(name="Arial", size=10, bold=True)
    header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="4F81BD", end_color="4F81BD", fill_type="solid")
    summary_header_fill = PatternFill(start_color="D9D9D9", end_color="D9D9D9", fill_type="solid")
    thin_border = Border(
        left=Side(style="thin", color="BFBFBF"), right=Side(style="thin", color="BFBFBF"),
        top=Side(style="thin", color="BFBFBF"), bottom=Side(style="thin", color="BFBFBF")
    )
    header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    content_alignment_top = Alignment(horizontal="left", vertical="top", wrap_text=True)
    content_alignment_center_top = Alignment(horizontal="center", vertical="top", wrap_text=True)

    def criar_aba(titulo, df_subset, larguras, tipo_aba="A"):
        ws = wb.create_sheet(title=titulo)
        
        for col_idx, col_name in enumerate(df_subset.columns, 1):
            cell = ws.cell(row=1, column=col_idx, value=col_name)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_alignment
            cell.border = thin_border

        ws.row_dimensions[1].height = 28

        for row_idx, row_data in enumerate(df_subset.values, 2):
            for col_idx, val in enumerate(row_data, 1):
                cell = ws.cell(row=row_idx, column=col_idx, value=val)
                cell.font = font_arial
                cell.border = thin_border
                if col_idx in [1, 2]:
                    cell.alignment = content_alignment_center_top
                else:
                    cell.alignment = content_alignment_top

        for idx, larg in enumerate(larguras, start=1):
            if idx <= len(df_subset.columns):
                ws.column_dimensions[get_column_letter(idx)].width = larg

        max_linha = max(len(df_subset) + 1, 100)
        if max_linha >= 2:
            dv_tipo = DataValidation(type="list", formula1='"Estrutural,Renomeação de elemento,Lógica/comportamento,Mista"', allow_blank=True)
            ws.add_data_validation(dv_tipo)
            dv_tipo.add(f"C2:C{max_linha}")

            dv_manual = DataValidation(type="list", formula1='"Sim,Não,Parcialmente,Não se aplica"', allow_blank=True)
            ws.add_data_validation(dv_manual)
            
            num_cols = len(df_subset.columns)
            if tipo_aba == "A":
                dv_manual.add(f"K2:O{max_linha}")
            else:
                c1 = get_column_letter(num_cols - 1)
                c2 = get_column_letter(num_cols)
                dv_manual.add(f"{c1}2:{c2}{max_linha}")

    # Largura ajustada da coluna de Observações/Justificativa LLM para 45
    larguras_a = [16, 18, 25, 50, 35, 35, 50, 50, 50, 55, 25, 25, 25, 25, 35]
    criar_aba("Categoria A", amostra_cat_a, larguras_a, tipo_aba="A")

    larguras_b = [16, 18, 25, 50, 35, 55, 25, 35]
    criar_aba("Categoria B", amostra_cat_b, larguras_b, tipo_aba="B")

    ws_resumo = wb.create_sheet(title="Resumo")
    ws_resumo["A2"] = "Métrica / Resumo"
    ws_resumo["B2"] = "Valor"
    for col in ["A2", "B2"]:
        cell = ws_resumo[col]
        cell.font = bold_font
        cell.fill = summary_header_fill
        cell.border = thin_border
        cell.alignment = header_alignment

    ws_resumo.column_dimensions["A"].width = 45
    ws_resumo.column_dimensions["B"].width = 15

    metricas = [
        ("Total de Casos na Categoria A", "=COUNTA('Categoria A'!B2:B1000)"),
        ("Total de Casos na Categoria B", "=COUNTA('Categoria B'!B2:B1000)"),
    ]

    row_idx = 4
    for rotulo, formula in metricas:
        cell_a = ws_resumo.cell(row=row_idx, column=1, value=rotulo)
        cell_a.font = font_arial
        cell_a.border = thin_border
        cell_a.alignment = Alignment(horizontal="left", vertical="center")

        cell_b = ws_resumo.cell(row=row_idx, column=2, value=formula)
        cell_b.font = font_arial
        cell_b.border = thin_border
        cell_b.alignment = Alignment(horizontal="center", vertical="center")
        row_idx += 1

    wb.remove(default_sheet)
    wb.save(nome_arquivo)
    print(f"Planilha atualizada com colunas ajustadas: {nome_arquivo}")

if __name__ == "__main__":
    criar_ou_atualizar_planilha_separada()