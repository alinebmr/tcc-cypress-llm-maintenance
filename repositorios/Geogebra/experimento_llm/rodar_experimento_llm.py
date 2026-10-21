"""
Script de integração: lê o dataset de um projeto (extraído com
minerar_commits.py) e roda o experimento com a LLM.

Por padrão, roda SOMENTE a Categoria A (código + teste mudaram) de forma
COMPLETA (censo, sem amostra) - é o núcleo da pesquisa e o volume é
pequeno o suficiente para processar tudo.

A Categoria B (código mudou, teste não mudou) fica DESLIGADA por padrão,
já que envolve muito mais commits e custo. Ative com --incluir-categoria-b
quando decidir investir mais crédito nela.

Uso:
    python rodar_experimento_llm.py --projeto openrefine
    python rodar_experimento_llm.py --projeto geogebra
    python rodar_experimento_llm.py --projeto cypress-real-world

    # Para rodar Categoria B também (amostra), com custo adicional:
    python rodar_experimento_llm.py --projeto openrefine --incluir-categoria-b --amostra-b 150

Requisitos:
    pip install openai python-dotenv

Configuração:
    Arquivo .env na mesma pasta, com:
    OPENAI_API_KEY=sua_chave_aqui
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

# Limite de tamanho do diff (em caracteres) enviado para a LLM. Diffs
# maiores que isso são pulados, para não estourar limite de tokens da API
# nem gastar crédito à toa em arquivos gerados automaticamente.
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


def montar_prompt(diff_codigo: str, teste_antigo: str) -> str:
    return f"""Você é um assistente especialista em manutenção de testes de software.

Abaixo está o DIFF (saída de "git diff") de uma alteração feita por um
desenvolvedor no código de produção, e o teste E2E que cobria a versão
ANTERIOR desse código (antes da alteração representada pelo diff).

Sua tarefa: atualizar o teste para que ele continue válido e passe contra a
versão NOVA do código, preservando ao máximo a intenção original do teste.
Faça apenas as mudanças necessárias para compatibilizar o teste com a nova
versão do código. Se o teste já continuar válido sem nenhuma alteração,
devolva-o exatamente como está.

### DIFF DA ALTERAÇÃO NO CÓDIGO
{diff_codigo}

### TESTE ANTIGO (E2E)
{teste_antigo}

Responda APENAS com o código do teste atualizado, dentro de um bloco de código
(```), sem nenhuma explicação antes ou depois.
"""


def montar_prompt_avaliacao(diff_codigo: str) -> str:
    return f"""Você é um assistente especialista em manutenção de testes de software.

Abaixo está o DIFF (saída de "git diff") de uma alteração feita por um
desenvolvedor no código de produção de um projeto.

Analise se essa alteração, por si só, exigiria alguma mudança em testes
automatizados (unitários ou E2E) que cobrem esse código, para que os
testes continuem passando corretamente.

### DIFF DA ALTERAÇÃO NO CÓDIGO
{diff_codigo}

Responda em formato JSON, EXATAMENTE neste formato, sem nenhum texto antes
ou depois:
{{"precisa_mudar_teste": "SIM" ou "NAO", "justificativa": "explicação breve em uma frase"}}
"""


def extrair_bloco_codigo(resposta_texto: str) -> str:
    match = re.search(r"```(?:\w+)?\n(.*?)```", resposta_texto, re.DOTALL)
    if match:
        return match.group(1).strip()
    return resposta_texto.strip()


def chamar_llm(diff_codigo: str, teste_antigo: str) -> dict:
    prompt = montar_prompt(diff_codigo, teste_antigo)
    resposta = client.chat.completions.create(
        model=MODEL, temperature=TEMPERATURE,
        messages=[{"role": "user", "content": prompt}],
    )
    resposta_texto = resposta.choices[0].message.content
    return {
        "prompt": prompt,
        "resposta_bruta": resposta_texto,
        "teste_gerado": extrair_bloco_codigo(resposta_texto),
    }


def chamar_llm_avaliacao(diff_codigo: str) -> dict:
    prompt = montar_prompt_avaliacao(diff_codigo)
    resposta = client.chat.completions.create(
        model=MODEL, temperature=TEMPERATURE,
        messages=[{"role": "user", "content": prompt}],
    )
    resposta_texto = resposta.choices[0].message.content
    precisa_mudar = None
    justificativa = None
    try:
        texto_limpo = re.sub(r"^```(?:json)?\n|```$", "", resposta_texto.strip())
        parsed = json.loads(texto_limpo)
        precisa_mudar = parsed.get("precisa_mudar_teste")
        justificativa = parsed.get("justificativa")
    except (json.JSONDecodeError, AttributeError):
        pass
    return {
        "prompt": prompt,
        "resposta_bruta": resposta_texto,
        "precisa_mudar_teste": precisa_mudar,
        "justificativa": justificativa,
    }


def processar_categoria_a(commits: list, limite: int = None) -> list:
    """Código mudou E teste mudou. Por padrão roda TODOS (censo)."""
    commits_validos = [
        c for c in commits
        if c.get("has_source_code_change") and c.get("has_e2e_test_change")
    ]

    if limite is not None:
        random.Random(SEED_AMOSTRA).shuffle(commits_validos)
        commits_validos = commits_validos[:limite]

    print(f"[Categoria A] Commits a processar: {len(commits_validos)}\n")

    resultados = []

    for i, commit in enumerate(commits_validos):
        print("=" * 80)
        print(f"[Categoria A] Commit {i + 1}/{len(commits_validos)}: {commit['commit']}")
        print("=" * 80)

        diff_codigo = montar_diff_do_commit(commit)

        if len(diff_codigo) > MAX_CARACTERES_DIFF:
            print(f"  [PULANDO commit inteiro: diff com {len(diff_codigo)} caracteres, "
                  f"acima do limite de {MAX_CARACTERES_DIFF}]")
            continue

        for tc in commit["test_changes"]:
            if not arquivo_e_relevante(tc["path"]):
                continue

            teste_antigo = tc["before"]
            teste_humano = tc["after"]

            if not teste_antigo.strip():
                print(f"  [pulando {tc['file']}: teste 'before' vazio, provavelmente teste novo]")
                continue

            print(f"  Gerando teste para: {tc['file']} ...")

            try:
                resultado_llm = chamar_llm(diff_codigo, teste_antigo)
            except (RateLimitError, APIError) as e:
                print(f"    [ERRO na chamada à API, pulando este caso: {e}]")
                continue

            resultados.append({
                "categoria": "A_codigo_e_teste_mudaram",
                "commit": commit["commit"],
                "message": commit["message"],
                "arquivo_teste": tc["file"],
                "diff_codigo": diff_codigo,
                "teste_antigo": teste_antigo,
                "teste_humano_after": teste_humano,
                "teste_llm_gerado": resultado_llm["teste_gerado"],
                "resposta_bruta_llm": resultado_llm["resposta_bruta"],
            })

            igual_ao_humano = resultado_llm["teste_gerado"].strip() == teste_humano.strip()
            print(f"    Igual ao teste do humano (comparação exata de texto)? {igual_ao_humano}")

    return resultados


def processar_categoria_b(commits: list, limite: int) -> list:
    """Código mudou mas NENHUM teste E2E foi alterado. Roda AMOSTRA (limite obrigatório)."""
    commits_validos = [
        c for c in commits
        if c.get("has_source_code_change") and not c.get("has_e2e_test_change")
    ]

    random.Random(SEED_AMOSTRA).shuffle(commits_validos)
    amostra = commits_validos[:limite]

    print(f"\n[Categoria B] Commits candidatos: {len(commits_validos)}")
    print(f"[Categoria B] Processando amostra de {len(amostra)}...\n")

    resultados = []

    for i, commit in enumerate(amostra):
        print("=" * 80)
        print(f"[Categoria B] Commit {i + 1}/{len(amostra)}: {commit['commit']}")
        print("=" * 80)

        diff_codigo = montar_diff_do_commit(commit)

        if not diff_codigo.strip():
            print("  [pulando: diff vazio após filtro de arquivos irrelevantes]")
            continue

        if len(diff_codigo) > MAX_CARACTERES_DIFF:
            print(f"  [PULANDO commit: diff com {len(diff_codigo)} caracteres, "
                  f"acima do limite de {MAX_CARACTERES_DIFF}]")
            continue

        try:
            avaliacao = chamar_llm_avaliacao(diff_codigo)
        except (RateLimitError, APIError) as e:
            print(f"  [ERRO na chamada à API, pulando este commit: {e}]")
            continue

        resultados.append({
            "categoria": "B_codigo_mudou_teste_nao_mudou",
            "commit": commit["commit"],
            "message": commit["message"],
            "diff_codigo": diff_codigo,
            "llm_precisa_mudar_teste": avaliacao["precisa_mudar_teste"],
            "llm_justificativa": avaliacao["justificativa"],
            "resposta_bruta_llm": avaliacao["resposta_bruta"],
            "esperado": "NAO",
            "concorda_com_humano": avaliacao["precisa_mudar_teste"] == "NAO",
        })

        print(f"  LLM acha que precisa mudar teste? {avaliacao['precisa_mudar_teste']}")
        print(f"  Concorda com a decisão do humano (não mudar)? "
              f"{avaliacao['precisa_mudar_teste'] == 'NAO'}")

    return resultados


def main():
    parser = argparse.ArgumentParser(description="Roda o experimento com a LLM para um projeto.")
    parser.add_argument("--projeto", required=True, help="Nome do projeto, ex: openrefine, geogebra, cypress-real-world")
    parser.add_argument("--dataset", default=None, help="Caminho direto do dataset (opcional, sobrepõe --projeto)")
    parser.add_argument("--incluir-categoria-b", action="store_true", help="Também roda a Categoria B (custo adicional)")
    parser.add_argument("--somente-b", action="store_true", help="Roda SÓ a Categoria B, pulando a A (use quando a A já foi processada antes, para não pagar de novo)")
    parser.add_argument("--amostra-b", type=int, default=150, help="Tamanho da amostra da Categoria B (padrão: 150)")
    parser.add_argument("--limite-a", type=int, default=None, help="Limitar Categoria A a N commits (padrão: todos)")
    args = parser.parse_args()

    if args.dataset:
        caminho_dataset = args.dataset
    else:
        pasta_base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mineracao", "datasets")
        caminho_dataset = os.path.join(pasta_base, f"dataset_{args.projeto}.json")

    print(f"Lendo dataset de: {os.path.abspath(caminho_dataset)}")

    with open(caminho_dataset, "r", encoding="utf-8") as f:
        commits = json.load(f)

    print(f"Total de commits no dataset: {len(commits)}\n")

    arquivo_saida = f"resultados_{args.projeto}.json"

    if args.somente_b:
        # Carrega resultados já existentes (Categoria A já processada antes)
        # em vez de reprocessar e pagar de novo.
        if os.path.exists(arquivo_saida):
            with open(arquivo_saida, "r", encoding="utf-8") as f:
                resultados_existentes = json.load(f)
            resultados_a = [r for r in resultados_existentes if r.get("categoria") == "A_codigo_e_teste_mudaram"]
            print(f"[--somente-b] Carregados {len(resultados_a)} casos de Categoria A já existentes "
                  f"de {arquivo_saida} (não reprocessados).")
        else:
            print(f"[--somente-b] AVISO: {arquivo_saida} não encontrado. Categoria A ficará vazia.")
            resultados_a = []
    else:
        resultados_a = processar_categoria_a(commits, limite=args.limite_a)
        # Salva progresso parcial logo após a Categoria A
        with open(arquivo_saida, "w", encoding="utf-8") as f:
            json.dump(resultados_a, f, ensure_ascii=False, indent=2)

    resultados_b = []
    if args.incluir_categoria_b:
        resultados_b = processar_categoria_b(commits, limite=args.amostra_b)

    resultados = resultados_a + resultados_b

    with open(arquivo_saida, "w", encoding="utf-8") as f:
        json.dump(resultados, f, ensure_ascii=False, indent=2)

    print(f"\nConcluído.")
    print(f"  Categoria A: {len(resultados_a)} casos processados")
    print(f"  Categoria B: {len(resultados_b)} casos processados"
          f"{' (não executada - use --incluir-categoria-b para ativar)' if not args.incluir_categoria_b else ''}")
    print(f"Resultados salvos em: {arquivo_saida}")


if __name__ == "__main__":
    main()