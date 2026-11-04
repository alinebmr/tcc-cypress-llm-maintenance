"""
Script de mineração de commits (PyDriller) — versão parametrizada com contadores
para registar o volume bruto e o funil de filtragem exigido pelo orientador.

Uso:
    python minerar_commits.py --projeto openrefine
    python minerar_commits.py --projeto projeto2
    python minerar_commits.py --projeto projeto3
"""

import argparse
import json
import os
from pydriller import Repository

MAX_FILES = 50
MAX_FILE_LINES = 10000

# Arquivos que nunca devem ser classificados como código ou teste relevante
# Adicionar "package.json" à lista de padrões irrelevantes para evitar ruído de dependências
PADROES_ARQUIVOS_IRRELEVANTES = [
    "package.json",           
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "composer.lock",
    "gemfile.lock",
    ".zip",
    ".tar",
    ".csv",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".woff",
    ".ttf",
    ".svg",
]


def arquivo_e_irrelevante(path):
    path = (path or "").lower()
    return any(padrao in path for padrao in PADROES_ARQUIVOS_IRRELEVANTES)


# --------------------------------
# DETECÇÃO DE TESTES E2E
# --------------------------------

def is_e2e_test(path):
    path = (path or "").lower()

    if arquivo_e_irrelevante(path):
        return False

    return (
        "cypress" in path
        or "/e2e/" in path
        or "\\e2e\\" in path
    )


# --------------------------------
# DETECÇÃO DE CÓDIGO-FONTE
# --------------------------------

def is_source_code(path):
    path = (path or "").lower()

    if arquivo_e_irrelevante(path):
        return False

    return any(k in path for k in [
        ".java",
        ".js",
        ".ts",
        ".jsx",
        ".tsx",
        "/src/",
        "/main/",
        "/backend/",
        "/service/",
        "/controller/",
        "/domain/",
        "/infra/",
        "/api/"
    ])


# --------------------------------
# CLASSIFICAÇÃO INICIAL DA MENSAGEM
# --------------------------------

def is_refactor(msg):
    msg = (msg or "").lower()

    return any(k in msg for k in [
        "refactor",
        "clean",
        "rename",
        "extract",
        "restructure",
        "cleanup"
    ])


# --------------------------------
# MINERAÇÃO COM CONTADORES DE FUNIL
# --------------------------------

def minerar(repo_path="."):
    dados = []
    
    # Contadores para o funil de mineração (antes e depois)
    total_bruto_commits = 0
    descartados_muitos_arquivos = 0
    descartados_sem_codigo_relevante = 0

    print("A analisar o histórico de commits do repositório...")
    for c in Repository(repo_path).traverse_commits():
        total_bruto_commits += 1

        # Filtro: Commits com demasiados ficheiros modificados
        if len(c.modified_files) > MAX_FILES:
            descartados_muitos_arquivos += 1
            continue

        test_changes = []
        code_changes = []

        for f in c.modified_files:
            path = (f.new_path or f.old_path or "").lower()

            before = f.source_code_before or ""
            after = f.source_code or ""

            # Filtro: Ficheiros individuais demasiado longos
            if (
                len(before.splitlines()) > MAX_FILE_LINES
                or len(after.splitlines()) > MAX_FILE_LINES
            ):
                continue

            block = {
                "file": f.filename,
                "path": path,
                "change_type": f.change_type.name,
                "before": before,
                "after": after,
                "diff": f.diff or ""
            }

            if is_e2e_test(path):
                test_changes.append(block)
            elif is_source_code(path):
                code_changes.append(block)

        has_e2e = len(test_changes) > 0
        has_code = len(code_changes) > 0

        # Filtro: Mantém somente commits com alteração de código de produção relevante
        if not has_code:
            descartados_sem_codigo_relevante += 1
            continue

        dados.append({
            "commit": c.hash,
            "parent_commit": c.parents[0] if c.parents else None,
            "message": c.msg,
            "is_refactor_hint": is_refactor(c.msg),
            "has_source_code_change": has_code,
            "has_e2e_test_change": has_e2e,
            "code_changes": code_changes,
            "test_changes": test_changes
        })

    # Relatório detalhado do funil impresso no terminal
    print("\n========================================")
    print("      RELATÓRIO DO FUNIL DE MINERAÇÃO   ")
    print("========================================")
    print(f" Total Bruto de Commits no Repositório: {total_bruto_commits}")
    print(f" Descartados (> {MAX_FILES} ficheiros): {descartados_muitos_arquivos}")
    print(f" Descartados (Sem código de produção): {descartados_sem_codigo_relevante}")
    print(f" Dataset de Facto Consolidado (Válidos): {len(dados)}")
    print("========================================\n")

    return dados


def main():
    parser = argparse.ArgumentParser(description="Minerador de commits com métricas de funil para o experimento LLM.")
    parser.add_argument(
        "--projeto",
        required=True,
        help="Nome do projeto (usado no nome do ficheiro de saída), ex: openrefine, geogebra, cypress-realworld"
    )
    parser.add_argument(
        "--repo-path",
        default=".",
        help="Caminho do repositório a minerar (padrão: pasta atual)"
    )
    parser.add_argument(
        "--saida-dir",
        default=None,
        help="Pasta onde salvar o dataset (padrão: mineracao/datasets/ relativo a este script)"
    )
    args = parser.parse_args()

    print(f"Minerando repositório em: {os.path.abspath(args.repo_path)}")
    print(f"Projeto: {args.projeto}\n")

    dados = minerar(args.repo_path)

    if args.saida_dir:
        pasta_saida = args.saida_dir
    else:
        pasta_saida = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datasets")

    os.makedirs(pasta_saida, exist_ok=True)
    caminho_saida = os.path.join(pasta_saida, f"dataset_{args.projeto}.json")

    with open(caminho_saida, "w", encoding="utf-8") as f:
        json.dump(dados, f, indent=2, ensure_ascii=False)

    print(f"OK! Dataset salvo em: {caminho_saida}")


if __name__ == "__main__":
    main()