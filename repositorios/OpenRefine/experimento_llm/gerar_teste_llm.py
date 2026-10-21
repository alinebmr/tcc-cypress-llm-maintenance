"""
Script de integração: lê o dataset extraído com PyDriller
(dataset_e2e_llm_refactor.json) e roda DOIS experimentos separados:

CATEGORIA A - código mudou E teste mudou:
    Pede para a LLM gerar o teste atualizado a partir do diff do código +
    teste antigo, e compara com o que o humano realmente escreveu
    (test_changes[i]["after"]).

CATEGORIA B - código mudou mas NENHUM teste E2E foi alterado pelo humano:
    Pergunta à LLM, dado apenas o diff do código, se ela acha que algum
    teste precisaria ser modificado. O esperado (segundo a decisão do
    humano) é que ela responda "NAO". Se ela responder "SIM", é um caso
    a investigar: ou a LLM está sendo excessivamente cautelosa (falso
    positivo), ou o humano de fato esqueceu de atualizar um teste que
    deveria ter mudado (nesse caso, vale rodar o teste de verdade para
    confirmar se ele ainda passa contra o código novo - ver observação
    no final do arquivo sobre validação empírica).

Requisitos:
    pip install openai python-dotenv

Configuração:
    Arquivo .env na mesma pasta, com:
    OPENAI_API_KEY=sua_chave_aqui

Uso:
    python rodar_experimento_llm.py
"""

import os
import re
import json
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

MODEL = "gpt-5.4-mini"
TEMPERATURE = 0

ARQUIVO_DATASET = "dataset_e2e_llm_refactor.json"
ARQUIVO_SAIDA = "resultados_llm.json"

# Limite de commits a processar nesta rodada (comece pequeno para não gastar
# crédito à toa enquanto valida o fluxo; aumente depois)
LIMITE_COMMITS = 3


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
    """Prompt da Categoria B: pergunta se a mudança de código exige mudança em teste."""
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
        model=MODEL,
        temperature=TEMPERATURE,
        messages=[{"role": "user", "content": prompt}],
    )

    resposta_texto = resposta.choices[0].message.content
    teste_gerado = extrair_bloco_codigo(resposta_texto)

    return {
        "prompt": prompt,
        "resposta_bruta": resposta_texto,
        "teste_gerado": teste_gerado,
    }


def chamar_llm_avaliacao(diff_codigo: str) -> dict:
    """Categoria B: pergunta à LLM se ela acha que o diff exige mudança em teste."""
    prompt = montar_prompt_avaliacao(diff_codigo)

    resposta = client.chat.completions.create(
        model=MODEL,
        temperature=TEMPERATURE,
        messages=[{"role": "user", "content": prompt}],
    )

    resposta_texto = resposta.choices[0].message.content

    # Tenta parsear o JSON da resposta; se a LLM não seguir o formato à risca,
    # guarda a resposta bruta mesmo assim para não perder o dado.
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


def processar_categoria_a(commits: list) -> list:
    """Código mudou E teste mudou: LLM gera teste e comparamos com o humano."""
    commits_validos = [
        c for c in commits
        if c.get("has_source_code_change") and c.get("has_e2e_test_change")
    ]

    print(f"[Categoria A] Commits com código E teste E2E alterados: {len(commits_validos)}")
    print(f"[Categoria A] Processando os primeiros {LIMITE_COMMITS}...\n")

    resultados = []

    for i, commit in enumerate(commits_validos[:LIMITE_COMMITS]):
        print("=" * 80)
        print(f"[Categoria A] Commit {i + 1}/{LIMITE_COMMITS}: {commit['commit']}")
        print("=" * 80)

        diff_codigo = "\n\n".join(
            f"# Arquivo: {cc['file']}\n{cc['diff']}"
            for cc in commit["code_changes"]
        )

        for tc in commit["test_changes"]:
            teste_antigo = tc["before"]
            teste_humano = tc["after"]

            if not teste_antigo.strip():
                print(f"  [pulando {tc['file']}: teste 'before' vazio, provavelmente teste novo]")
                continue

            print(f"  Gerando teste para: {tc['file']} ...")

            resultado_llm = chamar_llm(diff_codigo, teste_antigo)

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


def processar_categoria_b(commits: list) -> list:
    """Código mudou mas NENHUM teste E2E foi alterado: LLM deveria concordar
    que nenhuma mudança de teste era necessária."""
    commits_validos = [
        c for c in commits
        if c.get("has_source_code_change") and not c.get("has_e2e_test_change")
    ]

    print(f"\n[Categoria B] Commits com código mudado e NENHUM teste E2E alterado: {len(commits_validos)}")
    print(f"[Categoria B] Processando os primeiros {LIMITE_COMMITS}...\n")

    resultados = []

    for i, commit in enumerate(commits_validos[:LIMITE_COMMITS]):
        print("=" * 80)
        print(f"[Categoria B] Commit {i + 1}/{LIMITE_COMMITS}: {commit['commit']}")
        print("=" * 80)

        diff_codigo = "\n\n".join(
            f"# Arquivo: {cc['file']}\n{cc['diff']}"
            for cc in commit["code_changes"]
        )

        if not diff_codigo.strip():
            print("  [pulando: diff vazio]")
            continue

        avaliacao = chamar_llm_avaliacao(diff_codigo)

        resultados.append({
            "categoria": "B_codigo_mudou_teste_nao_mudou",
            "commit": commit["commit"],
            "message": commit["message"],
            "diff_codigo": diff_codigo,
            "llm_precisa_mudar_teste": avaliacao["precisa_mudar_teste"],
            "llm_justificativa": avaliacao["justificativa"],
            "resposta_bruta_llm": avaliacao["resposta_bruta"],
            # esperado = NAO, já que o humano não alterou nenhum teste
            "esperado": "NAO",
            "concorda_com_humano": avaliacao["precisa_mudar_teste"] == "NAO",
        })

        print(f"  LLM acha que precisa mudar teste? {avaliacao['precisa_mudar_teste']}")
        print(f"  Concorda com a decisão do humano (não mudar)? "
              f"{avaliacao['precisa_mudar_teste'] == 'NAO'}")

    return resultados


def main():
    with open(ARQUIVO_DATASET, "r", encoding="utf-8") as f:
        commits = json.load(f)

    print(f"Total de commits no dataset: {len(commits)}\n")

    resultados_a = processar_categoria_a(commits)
    resultados_b = processar_categoria_b(commits)

    resultados = resultados_a + resultados_b

    with open(ARQUIVO_SAIDA, "w", encoding="utf-8") as f:
        json.dump(resultados, f, ensure_ascii=False, indent=2)

    print(f"\nConcluído.")
    print(f"  Categoria A (código+teste mudaram): {len(resultados_a)} casos processados")
    print(f"  Categoria B (só código mudou): {len(resultados_b)} casos processados")
    print(f"Resultados salvos em: {ARQUIVO_SAIDA}")

    # ------------------------------------------------------------------
    # OBSERVAÇÃO sobre validação empírica (rodar o teste de verdade):
    #
    # O que este script faz na Categoria B é perguntar a OPINIÃO da LLM
    # sobre se o teste precisaria mudar. Isso mede se a LLM CONCORDA com
    # a decisão do humano, mas não confirma empiricamente se o teste de
    # fato passaria ou quebraria contra o código novo.
    #
    # Para essa validação empírica, o caminho é: dar checkout no commit
    # ANTES da alteração, rodar a suíte de testes E2E (ex: npx cypress run),
    # depois dar checkout no commit DEPOIS da alteração, rodar de novo, e
    # comparar quantos testes passaram/falharam nos dois momentos. Isso
    # precisa ser feito no repositório real (fora deste script), já que
    # exige ambiente do projeto rodando (servidor, dependências, etc.).
    # Se quiser, podemos montar um script separado (ex: com subprocess e
    # git checkout) para automatizar essa parte também.
    # ------------------------------------------------------------------


if __name__ == "__main__":
    main()