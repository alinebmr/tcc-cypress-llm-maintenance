"""
Roda o experimento da Categoria A apenas para commits (e arquivos) específicos,
gerando um novo arquivo JSON com guardrails rígidos contra alucinação e desvio de formato.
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

PADROES_IGNORAR_CONTEXTO_TESTE = [".json"]


def arquivo_e_relevante(caminho: str) -> bool:
    caminho_lower = (caminho or "").lower()
    return not any(padrao in caminho_lower for padrao in PADROES_ARQUIVOS_IRRELEVANTES)


def eh_arquivo_referencia(caminho: str) -> bool:
    caminho_lower = (caminho or "").lower()
    return any(padrao in caminho_lower for padrao in PADROES_ARQUIVOS_REFERENCIA)


def descrever_papel_arquivo(nome_arq: str, caminho_arq: str) -> str:
    alvo = (caminho_arq or nome_arq).lower()
    if alvo.endswith(".json"):
        return (
            "ARQUIVO DE DADOS / CONFIGURAÇÃO JSON (.json). "
            "Você DEVE retornar estritamente JSON válido mantendo a mesma estrutura do arquivo original. "
            "NUNCA escreva código JavaScript/TypeScript, imports, describe() ou it()."
        )
    if alvo.endswith(".d.ts"):
        return (
            "ARQUIVO DE DECLARAÇÃO DE TIPOS TYPESCRIPT (.d.ts). "
            "Mantenha estritamente declarações de tipos/interfaces, sem casos de teste executáveis."
        )
    if eh_arquivo_referencia(alvo):
        return (
            "ARQUIVO DE SUPORTE / COMANDOS CUSTOMIZADOS DO CYPRESS (ex.: commands.js/ts, helpers, utils). "
            "Você DEVE manter estritamente o formato de definições de comandos/funções auxiliares do arquivo original. "
            "NUNCA transforme este arquivo em uma suíte de testes (NÃO crie blocos describe(), it() nem fixtures JSON de exemplo como 'donut'). "
            "Se nenhum comando existente precisar ser alterado por causa do diff (ou se o diff exigir apenas um novo teste em outro arquivo), devolva o arquivo original exatamente como está."
        )
    return (
        "ARQUIVO DE TESTE E2E CYPRESS (*.spec.ts / *.cy.js). "
        "Atualize apenas os seletores, chamadas ou asserções impactados pelo diff, preservando a estrutura e a intenção do arquivo original."
    )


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
    diff_lower = diff_codigo.lower()
    if "rename" in diff_lower or "renamed" in diff_lower:
        return "Renomeação de elemento"
    elif "if " in diff_lower or "else" in diff_lower or "switch" in diff_lower or "return" in diff_lower:
        return "Lógica/comportamento"
    elif "class " in diff_lower or "interface " in diff_lower or "struct " in diff_lower or "function " in diff_lower:
        return "Estrutural"
    return "Mista"


def montar_prompt_a(
    nome_arquivo: str,
    caminho_arquivo: str,
    diff_codigo: str,
    teste_antigo: str,
    referencias_criticas: str = "",
    outros_testes_relacionados: str = "",
) -> str:
    regra_arquivo = descrever_papel_arquivo(nome_arquivo, caminho_arquivo)

    secao_refs = ""
    if referencias_criticas.strip():
        secao_refs = f"""
### ARQUIVOS DE REFERÊNCIA (EX.: COMMANDS, SUPPORT, HELPERS) QUE PODEM AFETAR OU QUEBRAR ESTE ARQUIVO
{referencias_criticas}
"""

    secao_outros = ""
    if outros_testes_relacionados.strip():
        secao_outros = f"""
### OUTROS ARQUIVOS DE TESTE CO-ALTERADOS NO MESMO COMMIT (APENAS CONTEXTO — NÃO COPIE O CONTEÚDO DELES PARA ESTE ARQUIVO)
{outros_testes_relacionados}
"""

    return f"""Você é um assistente especialista em manutenção de suítes de testes Cypress.

### ARQUIVO ALVO QUE VOCÊ ESTÁ ATUALIZANDO
- Nome do arquivo: `{nome_arquivo}`
- Caminho: `{caminho_arquivo or nome_arquivo}`
- Regra obrigatória de formato e escopo: {regra_arquivo}

### REGRAS ESTRITAS ANTI-ALUCINAÇÃO
1. Preserve 100% da linguagem, extensão, estrutura e propósito do `CONTEÚDO ORIGINAL (BEFORE)` abaixo.
2. NÃO invente fixtures JSON fictícias, NÃO crie suítes `describe()`/`it()` dentro de arquivos de suporte (`commands.js`, `helpers`, `.json`, `.d.ts`) e NÃO copie código de outros arquivos para substituir este arquivo.
3. Edite APENAS o que for estritamente necessário no conteúdo original para compatibilizá-lo com o `DIFF DA ALTERAÇÃO NO CÓDIGO`.
4. Se o conteúdo original já estiver válido ou se a alteração do diff exigir apenas criação de teste em outro arquivo (e não mudança neste arquivo), devolva o `CONTEÚDO ORIGINAL (BEFORE)` exatamente idêntico, sem alterar uma única linha.

### DIFF DA ALTERAÇÃO NO CÓDIGO
{diff_codigo}
{secao_refs}{secao_outros}
### CONTEÚDO ORIGINAL (BEFORE) DE `{nome_arquivo}`
{teste_antigo}

Responda APENAS com o conteúdo atualizado de `{nome_arquivo}`, dentro de um bloco de código (```), sem nenhuma explicação antes ou depois.
"""


def extrair_bloco_codigo(resposta_texto: str) -> str:
    match = re.search(r"```(?:\w+)?\n(.*?)```", resposta_texto, re.DOTALL)
    if match:
        return match.group(1).strip()
    return resposta_texto.strip()


def limpar_codigo(texto: str) -> str:
    if not texto:
        return ""
    linhas = [
        linha.strip() for linha in texto.splitlines()
        if linha.strip() and not linha.strip().startswith("//")
    ]
    return "".join(linhas)


def carregar_commits_dataset(projeto: str) -> list[dict]:
    caminhos_candidatos = [
        os.path.join("datasets", f"dataset_{projeto}.json"),
        f"../mineracao/datasets/dataset_{projeto}.json",
    ]
    caminho_dataset = next((p for p in caminhos_candidatos if os.path.exists(p)), caminhos_candidatos[0])
    with open(caminho_dataset, "r", encoding="utf-8") as f:
        conteudo = json.load(f)
    return conteudo.get("commits", conteudo) if isinstance(conteudo, dict) else conteudo


def main():
    parser = argparse.ArgumentParser(
        description="Reexecuta o experimento da Categoria A apenas para commits especificados, gerando um novo JSON."
    )
    parser.add_argument(
        "--projeto",
        required=True,
        help="Nome do projeto (ex: openrefine, cypress-real-world, geogebra)",
    )
    parser.add_argument(
        "--commits",
        nargs="+",
        required=True,
        help="Lista de hashes de commits para reexecutar",
    )
    parser.add_argument(
        "--arquivos",
        nargs="+",
        default=None,
        help="Filtra apenas arquivos específicos dentro dos commits (opcional)",
    )
    parser.add_argument(
        "--saida",
        default=None,
        help="Caminho completo do novo JSON de saída (opcional)",
    )
    args = parser.parse_args()

    commits = carregar_commits_dataset(args.projeto)
    hashes_alvo = {h.strip().lower() for h in args.commits}
    arquivos_alvo = {a.strip() for a in args.arquivos} if args.arquivos else None

    commits_filtrados = [
        c for c in commits
        if c.get("has_source_code_change")
        and c.get("has_e2e_test_change")
        and str(c.get("commit", "")).strip().lower() in hashes_alvo
    ]

    novos_resultados = []

    for commit in commits_filtrados:
        diff_codigo = montar_diff_do_commit(commit)
        if len(diff_codigo) > MAX_CARACTERES_DIFF:
            print(f"[PULANDO {commit['commit']}]: diff acima do limite de caracteres")
            continue

        tipo_mudanca = inferir_tipo_mudanca(diff_codigo)

        for tc in commit.get("test_changes", []):
            if not arquivo_e_relevante(tc.get("path", "")):
                continue

            nome_arq = str(tc.get("file", "")).strip()
            caminho_arq = str(tc.get("path", "")).strip()
            if arquivos_alvo and nome_arq not in arquivos_alvo and caminho_arq not in arquivos_alvo:
                continue

            teste_antigo = tc.get("before", "")
            teste_humano = tc.get("after", "")
            if not teste_antigo.strip():
                continue

            refs_criticas, outros_testes = montar_contexto_referencias_e_testes(commit, caminho_arq)
            tem_referencia = bool(refs_criticas.strip())
            tem_contexto_extra = bool(refs_criticas.strip() or outros_testes.strip())

            print(f"Reexecutando {commit['commit'][:10]} -> {nome_arq}...")
            try:
                prompt = montar_prompt_a(
                    nome_arquivo=nome_arq,
                    caminho_arquivo=caminho_arq,
                    diff_codigo=diff_codigo,
                    teste_antigo=teste_antigo,
                    referencias_criticas=refs_criticas,
                    outros_testes_relacionados=outros_testes,
                )
                resposta = client.chat.completions.create(
                    model=MODEL,
                    temperature=TEMPERATURE,
                    messages=[{"role": "user", "content": prompt}],
                )
                resposta_bruta = resposta.choices[0].message.content
                teste_llm = extrair_bloco_codigo(resposta_bruta)
            except (RateLimitError, APIError) as e:
                print(f"  [ERRO API: {e}]")
                continue

            llm_modificou_teste = (limpar_codigo(teste_llm) != limpar_codigo(teste_antigo))
            novos_resultados.append({
                "categoria": "A_codigo_e_teste_mudaram",
                "projeto": args.projeto,
                "commit": commit["commit"],
                "message": commit.get("message", ""),
                "tipo_mudanca": tipo_mudanca,
                "arquivo_teste": nome_arq,
                "caminho_arquivo": caminho_arq,
                "teve_arquivo_referencia": tem_referencia,
                "contexto_outros_testes_incluido": tem_contexto_extra,
                "diff_codigo": diff_codigo,
                "teste_antigo": teste_antigo,
                "teste_llm_gerado": teste_llm,
                "teste_humano_after": teste_humano,
                "resposta_bruta_llm": resposta_bruta,
                "llm_precisa_mudar_teste": "Sim" if llm_modificou_teste else "Não",
                "llm_alterou_o_teste": llm_modificou_teste,
                "igual_ao_humano_exato": teste_llm.strip() == teste_humano.strip(),
                "justificativa_llm_juiz": (
                    "A LLM atualizou o teste para refletir a nova versão do código de produção."
                    if llm_modificou_teste
                    else "A LLM manteve o teste inalterado por considerá-lo compatível."
                ),
            })

    os.makedirs("outputs", exist_ok=True)
    arquivo_saida = args.saida or os.path.join("outputs", f"reexecucao_{args.projeto}_categoria_A.json")
    with open(arquivo_saida, "w", encoding="utf-8") as f:
        json.dump(novos_resultados, f, ensure_ascii=False, indent=2)

    print(f"\nConcluído: {len(novos_resultados)} itens salvos em {arquivo_saida}")


if __name__ == "__main__":
    main()