"""
Script dedicado para a Categoria A (Código mudou E Teste mudou).
Processa o censo completo e gera os testes baseados na LLM.
"""

import os
import re
import json
import argparse
from dotenv import load_dotenv
from openai import OpenAI, RateLimitError, APIError

load_dotenv()
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

MODEL = "gpt-5.4-mini"
TEMPERATURE = 0
MAX_CARACTERES_DIFF = 40000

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
    diff_lower = diff_codigo.lower()
    if "rename" in diff_lower or "renamed" in diff_lower:
        return "Renomeação de elemento"
    elif "if " in diff_lower or "else" in diff_lower or "switch" in diff_lower or "return" in diff_lower:
        return "Lógica/comportamento"
    elif "class " in diff_lower or "interface " in diff_lower or "struct " in diff_lower or "function " in diff_lower:
        return "Estrutural"
    return "Mista"

def montar_prompt_a(diff_codigo: str, teste_antigo: str) -> str:
    return f"""Você é um assistente especialista em manutenção de testes de software.

Abaixo está o DIFF de uma alteração feita por um desenvolvedor no código de produção, e o teste E2E que cobria a versão ANTERIOR desse código.

Sua tarefa: atualizar o teste para que ele continue válido e passe contra a versão NOVA do código, preservando ao máximo a intenção original do teste. Se o teste já continuar perfeitamente válido sem nenhuma alteração, devolva-o exatamente como está.

### DIFF DA ALTERAÇÃO NO CÓDIGO
{diff_codigo}

### TESTE ANTIGO (BEFORE)
{teste_antigo}

Responda APENAS com o código do teste atualizado, dentro de um bloco de código (```), sem nenhuma explicação antes ou depois.
"""

def extrair_bloco_codigo(resposta_texto: str) -> str:
    match = re.search(r"```(?:\w+)?\n(.*?)```", resposta_texto, re.DOTALL)
    if match:
        return match.group(1).strip()
    return resposta_texto.strip()

def limpar_codigo(texto: str) -> str:
    """Remove comentários, espaços múltiplos e linhas vazias para uma comparação limpa."""
    if not texto:
        return ""
    linhas = [
        linha.strip() for linha in texto.splitlines() 
        if linha.strip() and not linha.strip().startswith("//")
    ]
    return "".join(linhas)

def main():
    parser = argparse.ArgumentParser(description="Executa o experimento da Categoria A.")
    parser.add_argument("--projeto", required=True, help="Nome do projeto (ex: geogebra, openrefine, cypress-real-world)")
    parser.add_argument("--limite", type=int, default=None, help="Limitar a N commits (opcional)")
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
        if c.get("has_source_code_change") and c.get("has_e2e_test_change")
    ]

    if args.limite:
        commits_validos = commits_validos[:args.limite]

    print(f"[Categoria A] Commits válidos a processar: {len(commits_validos)}\n")

    resultados = []

    for i, commit in enumerate(commits_validos):
        print("=" * 80)
        print(f"[Cat A] Commit {i + 1}/{len(commits_validos)}: {commit['commit']}")
        print("=" * 80)

        diff_codigo = montar_diff_do_commit(commit)
        if len(diff_codigo) > MAX_CARACTERES_DIFF:
            print("  [PULANDO: diff acima do limite de caracteres]")
            continue

        tipo_mudanca = inferir_tipo_mudanca(diff_codigo)

        for tc in commit["test_changes"]:
            if not arquivo_e_relevante(tc["path"]):
                continue

            teste_antigo = tc["before"]
            teste_humano = tc["after"]

            if not teste_antigo.strip():
                print(f"  [pulando {tc['file']}: teste 'before' vazio]")
                continue

            print(f"  Gerando teste para: {tc['file']} ...")
            try:
                prompt = montar_prompt_a(diff_codigo, teste_antigo)
                resposta = client.chat.completions.create(
                    model=MODEL, temperature=TEMPERATURE,
                    messages=[{"role": "user", "content": prompt}],
                )
                resposta_bruta = resposta.choices[0].message.content
                teste_llm = extrair_bloco_codigo(resposta_bruta)
            except (RateLimitError, APIError) as e:
                print(f"    [ERRO API: {e}]")
                continue

            antigo_limpo = limpar_codigo(teste_antigo)
            llm_limpo = limpar_codigo(teste_llm)
            
            llm_modificou_teste = (llm_limpo != antigo_limpo)
            llm_identificou = "Sim" if llm_modificou_teste else "Não"

            igual_ao_humano = teste_llm.strip() == teste_humano.strip()
            justificativa = "A LLM atualizou o teste para refletir a nova versão do código de produção." if llm_modificou_teste else "A LLM manteve o teste inalterado por considerá-lo compatível."

            resultados.append({
                "categoria": "A_codigo_e_teste_mudaram",
                "commit": commit["commit"],
                "message": commit["message"],
                "tipo_mudanca": tipo_mudanca,
                "arquivo_teste": tc["file"],
                "diff_codigo": diff_codigo,
                "teste_antigo": teste_antigo,
                "teste_llm_gerado": teste_llm,
                "teste_humano_after": teste_humano,
                "resposta_bruta_llm": resposta_bruta,
                "llm_precisa_mudar_teste": llm_identificou,
                "llm_alterou_o_teste": llm_modificou_teste,
                "igual_ao_humano_exato": igual_ao_humano,
                "justificativa_llm_juiz": justificativa
            })
            
            print(f"    LLM alterou o código do teste? {'Sim' if llm_modificou_teste else 'Não (Manteve igual)'}")
            print(f"    Comparação exata com o humano: {igual_ao_humano}")

    os.makedirs("outputs", exist_ok=True)
    arquivo_saida = os.path.join("outputs", f"resultados_{args.projeto}_categoria_A.json")
    with open(arquivo_saida, "w", encoding="utf-8") as f:
        json.dump(resultados, f, ensure_ascii=False, indent=2)

    print(f"\n[Categoria A Concluída] {len(resultados)} casos salvos em: {arquivo_saida}")

if __name__ == "__main__":
    main()