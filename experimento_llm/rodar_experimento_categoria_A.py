"""
Script dedicado para a Categoria A (Código mudou E Teste mudou).
Processa o censo completo, apenas commits com múltiplos arquivos de teste,
ou uma lista específica de hashes (--commits), gerando os testes baseados na LLM
com contexto de arquivos de referência (commands, support, helpers, utils) e
outros arquivos de teste alterados no mesmo commit.
"""

import os
import re
import json
import shutil
import argparse
from dotenv import load_dotenv
from openai import OpenAI, RateLimitError, APIError

load_dotenv()
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

MODEL = "gpt-5.4-mini"
TEMPERATURE = 0
MAX_CARACTERES_DIFF = 40000
MAX_CARACTERES_REFERENCIAS = 15000

PADROES_ARQUIVOS_IRRELEVANTES = [
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "composer.lock",
    "gemfile.lock", ".zip", ".tar", ".csv", ".png", ".jpg", ".jpeg",
    ".gif", ".ico", ".woff", ".ttf", ".svg",
]

PADROES_ARQUIVOS_REFERENCIA = [
    "command",
    "commands",
    "support",
    "helper",
    "helpers",
    "util",
    "utils",
]

# Evita inflar o prompt com arquivos JSON gigantes de fixtures/dados
PADROES_IGNORAR_CONTEXTO_TESTE = [".json"]


def arquivo_e_relevante(caminho: str) -> bool:
    caminho_lower = (caminho or "").lower()
    return not any(padrao in caminho_lower for padrao in PADROES_ARQUIVOS_IRRELEVANTES)


def eh_arquivo_referencia(caminho: str) -> bool:
    caminho_lower = (caminho or "").lower()
    return any(padrao in caminho_lower for padrao in PADROES_ARQUIVOS_REFERENCIA)


def formatar_bloco_tc(tc: dict, rotulo: str) -> str:
    arquivo = tc.get("file", tc.get("path", ""))
    caminho = tc.get("path", "")
    diff_tc = tc.get("diff", "")
    after_tc = tc.get("after", "")
    conteudo = diff_tc if diff_tc.strip() else after_tc
    if not conteudo or not conteudo.strip():
        return ""
    return f"# {rotulo}: {arquivo} ({caminho})\n{conteudo}"


def montar_diff_do_commit(commit: dict) -> str:
    partes = []
    for cc in commit.get("code_changes", []):
        if not arquivo_e_relevante(cc.get("path", "")):
            continue
        partes.append(f"# Arquivo: {cc['file']}\n{cc['diff']}")
    return "\n\n".join(partes)


def montar_contexto_referencias_e_testes(commit: dict, arquivo_atual_path: str) -> tuple[str, str]:
    """
    Retorna (referencias_criticas, outros_testes_relacionados).
    Prioriza arquivos de referência (commands, support, helpers, utils) que podem
    afetar ou quebrar o comportamento esperado pelo teste atual.
    """
    test_changes = [
        tc for tc in commit.get("test_changes", [])
        if arquivo_e_relevante(tc.get("path", ""))
    ]
    if len(test_changes) <= 1:
        return "", ""

    refs_blocos = []
    outros_blocos = []
    total_chars = 0

    for tc in test_changes:
        caminho = tc.get("path", "")
        if caminho == arquivo_atual_path:
            continue

        caminho_lower = caminho.lower()
        if any(ext in caminho_lower for ext in PADROES_IGNORAR_CONTEXTO_TESTE):
            continue

        if eh_arquivo_referencia(caminho):
            bloco = formatar_bloco_tc(tc, "Arquivo de referência (command/suporte)")
            if not bloco:
                continue
            if total_chars + len(bloco) > MAX_CARACTERES_REFERENCIAS:
                restante = MAX_CARACTERES_REFERENCIAS - total_chars
                if restante > 200:
                    refs_blocos.append(bloco[:restante] + "\n... [truncado por limite de contexto]")
                break
            refs_blocos.append(bloco)
            total_chars += len(bloco)
        else:
            bloco = formatar_bloco_tc(tc, "Outro arquivo de teste co-alterado")
            if not bloco:
                continue
            if total_chars + len(bloco) > MAX_CARACTERES_REFERENCIAS:
                restante = MAX_CARACTERES_REFERENCIAS - total_chars
                if restante > 200:
                    outros_blocos.append(bloco[:restante] + "\n... [truncado por limite de contexto]")
                break
            outros_blocos.append(bloco)
            total_chars += len(bloco)

    return "\n\n".join(refs_blocos), "\n\n".join(outros_blocos)


def inferir_tipo_mudanca(diff_codigo: str) -> str:
    """Classifica heuristicamente o tipo de mudança com base no diff."""
    diff_lower = diff_codigo.lower()
    if "rename" in diff_lower or "renamed" in diff_lower:
        return "Renomeação de elemento"
    elif "if " in diff_lower or "else" in diff_lower or "switch" in diff_lower or "return" in diff_lower:
        return "Lógica/comportamento"
    elif "class " in diff_lower or "interface " in diff_lower or "struct " in diff_lower or "function " in diff_lower:
        return "Estrutural"
    return "Mista"


def montar_prompt_a(
    diff_codigo: str,
    teste_antigo: str,
    referencias_criticas: str = "",
    outros_testes_relacionados: str = "",
) -> str:
    secao_refs = ""
    if referencias_criticas.strip():
        secao_refs = f"""
### ARQUIVOS DE REFERÊNCIA (EX.: COMMANDS, SUPPORT, HELPERS) QUE PODEM AFETAR OU QUEBRAR ESTE TESTE
{referencias_criticas}
"""

    secao_outros = ""
    if outros_testes_relacionados.strip():
        secao_outros = f"""
### OUTROS ARQUIVOS DE TESTE CO-ALTERADOS NO MESMO COMMIT
{outros_testes_relacionados}
"""

    return f"""Você é um assistente especialista em manutenção de testes de software.

Abaixo está o DIFF de uma alteração feita por um desenvolvedor no código de produção, o teste E2E que cobria a versão ANTERIOR desse código e, quando houver, arquivos de referência (como commands/suporte) ou outros testes alterados no mesmo commit que podem impactar ou quebrar o teste.

Sua tarefa: atualizar o teste para que ele continue válido e passe contra a versão NOVA do código, ajustando chamadas, seletores ou argumentos caso algum comando/helper/referência tenha mudado ou sido removido, e preservando ao máximo a intenção original do teste. Se o teste já continuar perfeitamente válido sem nenhuma alteração, devolva-o exatamente como está.

### DIFF DA ALTERAÇÃO NO CÓDIGO
{diff_codigo}
{secao_refs}{secao_outros}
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


def mesclar_no_json_existente(arquivo_saida: str, novos_resultados: list[dict]) -> tuple[int, int]:
    """
    Atualiza apenas os registros correspondentes a (commit, arquivo_teste) no JSON
    já existente, adicionando novos se não existirem e preservando todo o restante.
    Retorna (atualizados, adicionados).
    """
    if not os.path.exists(arquivo_saida):
        return 0, len(novos_resultados)

    with open(arquivo_saida, "r", encoding="utf-8") as f:
        existente = json.load(f)

    if not isinstance(existente, list):
        return 0, len(novos_resultados)

    shutil.copy2(arquivo_saida, arquivo_saida + ".bak")

    indice_por_chave = {
        (item.get("commit"), item.get("arquivo_teste")): idx
        for idx, item in enumerate(existente)
    }

    atualizados = 0
    adicionados = 0

    for novo in novos_resultados:
        chave = (novo.get("commit"), novo.get("arquivo_teste"))
        if chave in indice_por_chave:
            existente[indice_por_chave[chave]] = novo
            atualizados += 1
        else:
            existente.append(novo)
            indice_por_chave[chave] = len(existente) - 1
            adicionados += 1

    with open(arquivo_saida, "w", encoding="utf-8") as f:
        json.dump(existente, f, ensure_ascii=False, indent=2)

    return atualizados, adicionados


def main():
    parser = argparse.ArgumentParser(description="Executa o experimento da Categoria A.")
    parser.add_argument("--projeto", required=True, help="Nome do projeto (ex: geogebra, openrefine, cypress-real-world)")
    parser.add_argument("--limite", type=int, default=None, help="Limitar a N commits (opcional)")
    parser.add_argument(
        "--apenas-multi-arquivos",
        action="store_true",
        help="Processa apenas commits com mais de 1 arquivo relevante em test_changes",
    )
    parser.add_argument(
        "--commits",
        nargs="+",
        default=None,
        help="Lista de hashes de commits específicos para reprocessar e atualizar no JSON existente",
    )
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

    if args.commits:
        hashes_alvo = {h.strip() for h in args.commits}
        commits_validos = [
            c for c in commits_validos
            if c.get("commit", "").strip() in hashes_alvo
        ]

    if args.apenas_multi_arquivos:
        commits_validos = [
            c for c in commits_validos
            if len([
                tc for tc in c.get("test_changes", [])
                if arquivo_e_relevante(tc.get("path", ""))
            ]) > 1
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

        for tc in commit.get("test_changes", []):
            if not arquivo_e_relevante(tc.get("path", "")):
                continue

            teste_antigo = tc.get("before", "")
            teste_humano = tc.get("after", "")

            if not teste_antigo.strip():
                print(f"  [pulando {tc['file']}: teste 'before' vazio]")
                continue

            refs_criticas, outros_testes = montar_contexto_referencias_e_testes(commit, tc.get("path", ""))
            tem_referencia = bool(refs_criticas.strip())
            tem_contexto_extra = bool(refs_criticas.strip() or outros_testes.strip())

            print(
                f"  Gerando teste para: {tc['file']} "
                f"(referência: {'Sim' if tem_referencia else 'Não'} | "
                f"contexto extra: {'Sim' if tem_contexto_extra else 'Não'}) ..."
            )
            try:
                prompt = montar_prompt_a(
                    diff_codigo=diff_codigo,
                    teste_antigo=teste_antigo,
                    referencias_criticas=refs_criticas,
                    outros_testes_relacionados=outros_testes,
                )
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
            justificativa = (
                "A LLM atualizou o teste para refletir a nova versão do código de produção."
                if llm_modificou_teste
                else "A LLM manteve o teste inalterado por considerá-lo compatível."
            )

            resultados.append({
                "categoria": "A_codigo_e_teste_mudaram",
                "commit": commit["commit"],
                "message": commit["message"],
                "tipo_mudanca": tipo_mudanca,
                "arquivo_teste": tc["file"],
                "teve_arquivo_referencia": tem_referencia,
                "contexto_outros_testes_incluido": tem_contexto_extra,
                "diff_codigo": diff_codigo,
                "teste_antigo": teste_antigo,
                "teste_llm_gerado": teste_llm,
                "teste_humano_after": teste_humano,
                "resposta_bruta_llm": resposta_bruta,
                "llm_precisa_mudar_teste": llm_identificou,
                "llm_alterou_o_teste": llm_modificou_teste,
                "igual_ao_humano_exato": igual_ao_humano,
                "justificativa_llm_juiz": justificativa,
            })

            print(f"    LLM alterou o código do teste? {'Sim' if llm_modificou_teste else 'Não (Manteve igual)'}")
            print(f"    Comparação exata com o humano: {igual_ao_humano}")

    os.makedirs("outputs", exist_ok=True)
    sufixo = "_multi" if (args.apenas_multi_arquivos and not args.commits) else ""
    arquivo_saida = os.path.join("outputs", f"resultados_{args.projeto}_categoria_A{sufixo}.json")

    if args.commits and os.path.exists(arquivo_saida):
        atualizados, adicionados = mesclar_no_json_existente(arquivo_saida, resultados)
        print(
            f"\n[Categoria A Concluída] Atualizados: {atualizados} | "
            f"Adicionados: {adicionados} em: {arquivo_saida} (backup salvo em .bak)"
        )
    else:
        with open(arquivo_saida, "w", encoding="utf-8") as f:
            json.dump(resultados, f, ensure_ascii=False, indent=2)
        print(f"\n[Categoria A Concluída] {len(resultados)} casos salvos em: {arquivo_saida}")


if __name__ == "__main__":
    main()