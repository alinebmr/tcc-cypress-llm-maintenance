import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation


def criar_planilha_base():
    wb = openpyxl.Workbook()

    # Estilos comuns
    font_arial = Font(name="Arial", size=10)
    bold_font = Font(name="Arial", size=10, bold=True)
    header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    header_fill = PatternFill(
        start_color="4F81BD", end_color="4F81BD", fill_type="solid"
    )
    summary_header_fill = PatternFill(
        start_color="D9D9D9", end_color="D9D9D9", fill_type="solid"
    )
    thin_border = Border(
        left=Side(style="thin", color="BFBFBF"),
        right=Side(style="thin", color="BFBFBF"),
        top=Side(style="thin", color="BFBFBF"),
        bottom=Side(style="thin", color="BFBFBF"),
    )
    wrap_alignment = Alignment(wrap_text=True, vertical="top")
    center_alignment = Alignment(
        horizontal="center", vertical="center", wrap_text=True
    )

    # ----------------------------------------------------
    # 1. Configuração da Aba "Classificacao"
    # ----------------------------------------------------
    ws_classificacao = wb.active
    ws_classificacao.title = "Classificacao"

    cabecalhos_classificacao = [
        "Projeto",                  # Coluna A (1)
        "Commit",                   # Coluna B (2)
        "Tipo de Mudança",          # Coluna C (3)
        "Diff do Código",           # Coluna D (4)
        "Arquivo de Teste",         # Coluna E (5)
        "Teste Humano (Before)",    # Coluna F (6) - NOVO
        "Teste LLM Gerado",         # Coluna G (7)
        "Teste Humano (After)",     # Coluna H (8)
        "LLM Alterou Semelhante Humano?", # Coluna I (9)
        "Humano Deixou Algo Importante?", # Coluna J (10)
        "Observações / Justificativa LLM", # Coluna K (11)
    ]

    ws_classificacao.append(cabecalhos_classificacao)
    ws_classificacao.row_dimensions[1].height = 28

    for col_num in range(1, len(cabecalhos_classificacao) + 1):
        cell = ws_classificacao.cell(row=1, column=col_num)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = center_alignment
        cell.border = thin_border

    # Larguras sugeridas para melhor visualização (A até K)
    larguras_colunas = {
        "A": 15,
        "B": 15,
        "C": 25,
        "D": 40,
        "E": 30,
        "F": 40,  # Teste Humano (Before)
        "G": 40,  # Teste LLM Gerado
        "H": 40,  # Teste Humano (After)
        "I": 30,  # LLM Alterou Semelhante Humano?
        "J": 30,  # Humano Deixou Algo Importante?
        "K": 45,  # Observações / Justificativa LLM
    }
    for col_letra, largura in larguras_colunas.items():
        ws_classificacao.column_dimensions[col_letra].width = largura

    # ----------------------------------------------------
    # 2. Validações de Dados (Drop-downs) nas colunas corretas
    # ----------------------------------------------------
    max_linhas_validacao = 1000

    # Coluna C: Tipo de Mudança
    dv_tipo = DataValidation(
        type="list",
        formula1='"Estrutural,Renomeação de elemento,Lógica/comportamento,Mista"',
        allow_blank=True,
    )
    ws_classificacao.add_data_validation(dv_tipo)
    dv_tipo.add(f"C2:C{max_linhas_validacao}")

    # Coluna I: LLM Alterou Semelhante Humano?
    dv_llm = DataValidation(
        type="list", formula1='"Sim,Não,Parcialmente"', allow_blank=True
    )
    ws_classificacao.add_data_validation(dv_llm)
    dv_llm.add(f"I2:I{max_linhas_validacao}")

    # Coluna J: Humano Deixou Algo Importante?
    dv_humano = DataValidation(
        type="list", formula1='"Sim,Não,Não se aplica"', allow_blank=True
    )
    ws_classificacao.add_data_validation(dv_humano)
    dv_humano.add(f"J2:J{max_linhas_validacao}")

    # ----------------------------------------------------
    # 3. Configuração da Aba "Resumo"
    # ----------------------------------------------------
    ws_resumo = wb.create_sheet(title="Resumo")

    ws_resumo["A2"] = "Métrica / Resumo"
    ws_resumo["B2"] = "Valor"
    for col in ["A2", "B2"]:
        cell = ws_resumo[col]
        cell.font = bold_font
        cell.fill = summary_header_fill
        cell.border = thin_border
        cell.alignment = Alignment(horizontal="center", vertical="center")

    ws_resumo.column_dimensions["A"].width = 45
    ws_resumo.column_dimensions["B"].width = 15

    # Fórmulas apontando para as colunas corretas (I e J)
    metricas = [
        ("Total de Casos Analisados", "=COUNTA(Classificacao!B2:B1000)"),
        ('LLM Alterou Semelhante Humano = "Sim"', '=COUNTIF(Classificacao!I2:I1000,"Sim")'),
        (
            'LLM Alterou Semelhante Humano = "Parcialmente"',
            '=COUNTIF(Classificacao!I2:I1000,"Parcialmente")',
        ),
        ('LLM Alterou Semelhante Humano = "Não"', '=COUNTIF(Classificacao!I2:I1000,"Não")'),
        ('Humano Deixou Algo Importante = "Sim"', '=COUNTIF(Classificacao!J2:J1000,"Sim")'),
        ("", ""),  # Linha em branco
        ("Tipos de Mudança:", ""),
        ("  - Estrutural", '=COUNTIF(Classificacao!C2:C1000,"Estrutural")'),
        ("  - Renomeação de elemento", '=COUNTIF(Classificacao!C2:C1000,"Renomeação de elemento")'),
        ("  - Lógica/comportamento", '=COUNTIF(Classificacao!C2:C1000,"Lógica/comportamento")'),
        ("  - Mista", '=COUNTIF(Classificacao!C2:C1000,"Mista")'),
    ]

    row_idx = 4
    for rotulo, formula in metricas:
        cell_a = ws_resumo.cell(row=row_idx, column=1, value=rotulo)
        cell_a.font = bold_font if "Tipos de Mudança" in rotulo else font_arial
        cell_a.border = thin_border

        cell_b = ws_resumo.cell(row=row_idx, column=2, value=formula)
        cell_b.font = font_arial
        cell_b.border = thin_border
        cell_b.alignment = Alignment(horizontal="center", vertical="center")
        row_idx += 1

    # Salvar arquivo
    nome_arquivo = "classificacao_manual_testes.xlsx"
    wb.save(nome_arquivo)
    print(f"Planilha base aprimorada criada com sucesso: {nome_arquivo}")


if __name__ == "__main__":
    criar_planilha_base()