"""
Script dedicado para a Categoria B (Código mudou, teste não mudou).
Filtra os testes por proximidade modular/nome e envia para a LLM 
avaliar a necessidade de lacunas de teste (com prints de depuração).
"""

import os
import re
import json
import random
import argparse
from dotenv import load_dotenv
from openai import OpenAI, RateLimitError, APIError

load_dotenv()
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

MODEL = "gpt-5.4-mini"
TEMPERATURE = 0
SEED_AMOSTRA = 42
MAX_CARACTERES_DIFF = 20000

PADROES_ARQUIVOS_IRRELEVANTES = [
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "composer.lock",
    "gemfile.lock", ".zip", ".tar", ".csv", ".png", ".jpg", ".jpeg",
    ".gif", ".ico", ".woff", ".ttf", ".svg",
]

def arquivo_e_relevante(caminho: str) -> bool:
    caminho_lower = (caminho or "").lower()
    return not any(padrao in caminho_lower for padrao in PADROES_ARQUIVOS_IRRELEVANTES)

def montar_diff_do_commit(commit: dict) -> str:
    partes = []
    for cc in commit["code_changes"]:
        if not arquivo_e_relevante(cc["path"]):
            continue
        partes.append(f"# Arquivo: {cc['file']}\n{cc['diff']}")
    return "\n\n".join(partes)

def inferir_tipo_mudanca(diff_codigo: str) -> str:
    """Classifica heurísticamente o tipo de mudança com base no diff."""
    diff_lower = (diff_codigo or "").lower()
    if "rename" in diff_lower or "renamed" in diff_lower:
        return "Renomeação de elemento"
    elif "if " in diff_lower or "else" in diff_lower or "switch" in diff_lower or "return" in diff_lower:
        return "Lógica/comportamento"
    elif "class " in diff_lower or "interface " in diff_lower or "struct " in diff_lower or "function " in diff_lower:
        return "Estrutural"
    return "Mista"

def montar_prompt_b(diff_codigo: str, suite_testes_filtrada: str) -> str:
    return f"""Você é um assistente especialista em garantia de qualidade e testes de software.

Abaixo está o DIFF de uma alteração de produção e os testes E2E do projeto relacionados ao módulo alterado.

Analise se a alteração de produção exige alteração ou criação de testes nos arquivos fornecidos para garantir que o comportamento permaneça coberto.

### TESTES DO MÓDULO RELACIONADO
{suite_testes_filtrada}

### DIFF DA ALTERAÇÃO NO CÓDIGO
{diff_codigo}

Responda em formato JSON puro, EXATAMENTE neste formato, sem nenhum texto antes ou depois:
{{"precisa_mudar_teste": "SIM" ou "NAO" ou "TESTE_NOVO", "justificativa": "explicação breve"}}
"""

def extrair_modulo_do_caminho(caminho: str) -> str:
    """Extrai palavras-chave úteis do caminho do arquivo para modularização."""
    if not caminho:
        return ""
    partes = caminho.replace("\\", "/").lower().split("/")
    partes_filtradas = [p for p in partes if p not in ["src", "main", "test", "java", "resources", "com", "org", "net", "io", "e2e", "cypress"]]
    return partes_filtradas[-2] if len(partes_filtradas) > 1 else (partes_filtradas[0] if partes_filtradas else "")

def selecionar_testes_por_modulo(commit: dict, todos_os_testes: dict, nome_projeto: str) -> str:
    """
    Estratégia híbrida:
    - Se for GeoGebra (suíte pequena de 6 arquivos), envia a suíte completa.
    - Se for OpenRefine ou CRWA, aplica o filtro modular inteligente.
    """
    if "geogebra" in nome_projeto.lower():
        print(f"    [MODO HÍBRIDO] Projeto GeoGebra detetado: Enviando suíte completa ({len(todos_os_testes)} arquivos).")
        partes_suite = []
        for arquivo, codigo in todos_os_testes.items():
            partes_suite.append(f"// ==========================================\n// ARQUIVO DE TESTE: {arquivo}\n// ==========================================\n{codigo}")
        return "\n\n".join(partes_suite)

    modulos_producao = set()
    nomes_arquivos_prod = set()

    for cc in commit.get("code_changes", []):
        path = cc.get("path", "")
        file_name = cc.get("file", "").lower().replace(".java", "").replace(".ts", "").replace(".js", "").replace(".tsx", "").replace(".jsx", "")
        if file_name:
            nomes_arquivos_prod.add(file_name)
        mod = extrair_modulo_do_caminho(path)
        if mod:
            modulos_producao.add(mod)

    testes_filtrados = {}

    for caminho_teste, conteudo_teste in todos_os_testes.items():
        caminho_lower = caminho_teste.lower()
        match_modulo = any(mod in caminho_lower for mod in modulos_producao if len(mod) > 2)
        match_nome = any(nome in caminho_lower for nome in nomes_arquivos_prod if len(nome) > 3)

        if match_modulo or match_nome:
            testes_filtrados[caminho_teste] = conteudo_teste

    print(f"    [DEBUG] Módulos/Nomes de produção identificados: {list(modulos_producao)} | {list(nomes_arquivos_prod)}")
    print(f"    [DEBUG] Arquivos de teste selecionados: {list(testes_filtrados.keys()) if testes_filtrados else '[Nenhum - Usou Fallback]'}")

    if not testes_filtrados:
        testes_filtrados = dict(list(todos_os_testes.items())[:15])

    partes_suite = []
    for arquivo, codigo in testes_filtrados.items():
        partes_suite.append(f"// ==========================================\n// ARQUIVO DE TESTE: {arquivo}\n// ==========================================\n{codigo}")

    return "\n\n".join(partes_suite) if partes_suite else "[Nenhum teste E2E relevante encontrado]"

def main():
    parser = argparse.ArgumentParser(description="Executa o experimento da Categoria B.")
    parser.add_argument("--projeto", required=True, help="Nome do projeto (ex: geogebra, openrefine, cypress-real-world)")
    parser.add_argument("--amostra", type=int, default=150, help="Tamanho da amostra da Categoria B (padrão: 150)")
    args = parser.parse_args()

    caminho_dataset = os.path.join("datasets", f"dataset_{args.projeto}.json")
    if not os.path.exists(caminho_dataset):
        caminho_dataset = f"../mineracao/datasets/dataset_{args.projeto}.json"

    print(f"Lendo dataset de: {os.path.abspath(caminho_dataset)}")
    with open(caminho_dataset, "r", encoding="utf-8") as f:
        conteudo = json.load(f)
    
    commits = conteudo.get("commits", conteudo) if isinstance(conteudo, dict) else conteudo

    commits_validos = [
        c for c in commits
        if c.get("has_source_code_change") and not c.get("has_e2e_test_change")
    ]

    random.Random(SEED_AMOSTRA).shuffle(commits_validos)
    amostra = commits_validos[:args.amostra]

    print(f"[Categoria B] Candidatos: {len(commits_validos)} | Amostra a processar: {len(amostra)}\n")

    todos_os_testes_projeto = {}
    for c in commits:
        for tc in c.get("test_changes", []):
            caminho = tc.get("file")
            conteudo_t = tc.get("before") or tc.get("after")
            if caminho and conteudo_t:
                todos_os_testes_projeto[caminho] = conteudo_t

    print(f"[Categoria B] Total de arquivos de teste únicos mapeados no projeto: {len(todos_os_testes_projeto)}\n")

    resultados = []

    for i, commit in enumerate(amostra):
        print("=" * 80)
        print(f"[Cat B] Commit {i + 1}/{len(amostra)}: {commit['commit']}")
        print("=" * 80)

        diff_codigo = montar_diff_do_commit(commit)
        if not diff_codigo.strip() or len(diff_codigo) > MAX_CARACTERES_DIFF:
            print("  [PULANDO: diff vazio ou acima do limite]")
            continue

        tipo_mudanca = inferir_tipo_mudanca(diff_codigo)
        suite_modulo = selecionar_testes_por_modulo(commit, todos_os_testes_projeto, args.projeto)
        
        try:
            prompt = montar_prompt_b(diff_codigo, suite_modulo)
            resposta = client.chat.completions.create(
                model=MODEL, temperature=TEMPERATURE,
                messages=[{"role": "user", "content": prompt}],
            )
            resposta_bruta = resposta.choices[0].message.content
            
            texto_limpo = re.sub(r"^```(?:json)?\n|```$", "", resposta_bruta.strip())
            parsed = json.loads(texto_limpo)
            precisa_mudar = parsed.get("precisa_mudar_teste")
            justificativa = parsed.get("justificativa")
        except (RateLimitError, APIError, json.JSONDecodeError) as e:
            print(f"    [ERRO na chamada ou parse: {e}]")
            continue

        resultados.append({
            "categoria": "B_codigo_mudou_teste_nao_mudou",
            "commit": commit["commit"],
            "message": commit["message"],
            "tipo_mudanca": tipo_mudanca,
            "diff_codigo": diff_codigo,
            "llm_precisa_mudar_teste": precisa_mudar,
            "llm_justificativa": justificativa,
            "resposta_bruta_llm": resposta_bruta,
            "esperado_humano": "NAO",
            "concorda_com_humano": precisa_mudar == "NAO"
        })

        print(f"  LLM indicou necessidade: {precisa_mudar}")
        print(f"  Justificativa: {justificativa}")
        print(f"  Concorda com o humano (não alterou): {precisa_mudar == 'NAO'}")

    os.makedirs("outputs", exist_ok=True)
    arquivo_saida = os.path.join("outputs", f"resultados_{args.projeto}_categoria_B.json")
    with open(arquivo_saida, "w", encoding="utf-8") as f:
        json.dump(resultados, f, ensure_ascii=False, indent=2)

    print(f"\n[Categoria B Concluída] {len(resultados)} casos salvos em: {arquivo_saida}")

if __name__ == "__main__":
    main()