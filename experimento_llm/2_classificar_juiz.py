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


def montar_prompt_classificacao(caso: dict) -> str:
    categoria = caso.get("categoria", "")
    diff_codigo = caso.get("diff_codigo", "")
    teste_antigo = caso.get("teste_antigo", "")
    teste_humano = caso.get("teste_humano_after", "")
    teste_llm = caso.get("teste_llm_gerado", "")
    
    # Contextualizar se o teste mudou de fato no commit real
    exigia_mudanca_real = "Sim" if categoria == "A_codigo_e_teste_mudaram" else "Não"

    return f"""Você é um avaliador (juiz) especialista em testes automatizados E2E.
Analise a mudança de código e o comportamento da LLM em comparação com o desenvolvedor humano.

### CATEGORIA DO CASO NO REPOSITÓRIO
- Categoria original: {categoria}
- Exigia modificação real no teste segundo o commit?: {exigia_mudanca_real}

### DIFF DA MUDANÇA DE CÓDIGO DE PRODUÇÃO
{diff_codigo}

### TESTE ORIGINAL (ANTES DA MUDANÇA)
{teste_antigo}

### TESTE ESCRITO PELO HUMANO (DEPOIS - Gabarito)
{teste_humano}

### TESTE GERADO PELA LLM
{teste_llm}

Responda às seguintes perguntas de forma objetiva em formato JSON:

1. "tipo_mudanca": qual o tipo da mudança de código que motivou (ou poderia motivar) a atualização do teste? Escolha UMA: "Estrutural", "Renomeação de elemento", "Lógica/comportamento", "Mista", ou "Nenhuma" (se o código não exigia alteração no teste).

2. "llm_acertou_necessidade": a LLM avaliou corretamente se era necessário ou não alterar o teste (comparando se a decisão da LLM de alterar ou manter o teste foi correta frente ao contexto)? Escolha UMA: "Sim" ou "Não".

3. "llm_alterou_semelhante_humano": (Apenas se aplicável) O teste gerado pela LLM tem a mesma lógica/intenção do teste do humano? Escolha UMA: "Sim", "Não", "Parcialmente", ou "Não se aplica" (caso a LLM tenha mantido o teste inalterado corretamente).

4. "humano_deixou_algo_importante": há algum indício de que o HUMANO deixou de atualizar algo importante? Escolha UMA: "Sim", "Não", ou "Não se aplica".

Responda em formato JSON, EXATAMENTE neste formato, sem nenhum texto antes ou depois:
{{"tipo_mudanca": "...", "llm_acertou_necessidade": "...", "llm_alterou_semelhante_humano": "...", "humano_deixou_algo_importante": "...", "justificativa": "explicação breve em 1-2 frases cobrindo as respostas"}}
"""


def extrair_json(resposta_texto: str) -> dict:
    try:
        texto_limpo = re.sub(r"^```(?:json)?\n|```$", "", resposta_texto.strip(), flags=re.MULTILINE)
        return json.loads(texto_limpo)
    except (json.JSONDecodeError, AttributeError):
        return {}


def classificar_caso(caso: dict) -> dict:
    prompt = montar_prompt_classificacao(caso)

    resposta = client.chat.completions.create(
        model=MODEL,
        temperature=TEMPERATURE,
        messages=[{"role": "user", "content": prompt}],
    )

    resposta_texto = resposta.choices[0].message.content
    parsed = extrair_json(resposta_texto)

    return {
        "tipo_mudanca": parsed.get("tipo_mudanca", "Erro"),
        "llm_acertou_necessidade": parsed.get("llm_acertou_necessidade", "Erro"),
        "llm_alterou_semelhante_humano": parsed.get("llm_alterou_semelhante_humano", "Erro"),
        "humano_deixou_algo_importante": parsed.get("humano_deixou_algo_importante", "Erro"),
        "justificativa_llm_juiz": parsed.get("justificativa", ""),
        "resposta_bruta_juiz": resposta_texto,
    }


def main():
    parser = argparse.ArgumentParser(description="Classifica automaticamente com LLM-juiz para RQ2.")
    parser.add_argument("--projeto", required=True)
    parser.add_argument("--entrada", default=None, help="Caminho do resultados_<projeto>.json")
    parser.add_argument("--limite", type=int, default=None, help="Limitar a N casos")
    parser.add_argument("--categoria", default=None, help="Filtrar por categoria específica (opcional: A_codigo_e_teste_mudaram ou B_codigo_mudou_teste_nao_mudou)")
    args = parser.parse_args()

    caminho_entrada = args.entrada or f"outputs/resultados_{args.projeto}.json"

    with open(caminho_entrada, "r", encoding="utf-8") as f:
        resultados = json.load(f)

    # Se o utilizador passou uma categoria específica, filtra; senão, processa todos (A e B)
    if args.categoria:
        resultados = [r for r in resultados if r.get("categoria") == args.categoria]

    if args.limite:
        resultados = resultados[:args.limite]

    print(f"Classificando {len(resultados)} casos do projeto '{args.projeto}' (Abrangendo RQ2)...\n")

    classificados = []

    for i, caso in enumerate(resultados):
        print(f"[{i + 1}/{len(resultados)}] Cat: {caso.get('categoria', '?')} | {caso.get('arquivo_teste', '?')} (commit {caso.get('commit', '?')[:10]})")

        try:
            classificacao = classificar_caso(caso)
        except (RateLimitError, APIError) as e:
            print(f"  [ERRO, pulando: {e}]")
            continue

        registro = dict(caso)
        registro.update(classificacao)
        classificados.append(registro)

        print(f"  Acertou necessidade?: {classificacao['llm_acertou_necessidade']} | Tipo: {classificacao['tipo_mudanca']}")

    arquivo_saida = f"outputs/classificacao_{args.projeto}.json"
    with open(arquivo_saida, "w", encoding="utf-8") as f:
        json.dump(classificados, f, ensure_ascii=False, indent=2)

    from collections import Counter
    contagem_acertos = Counter(c["llm_acertou_necessidade"] for c in classificados)

    print(f"\n{'=' * 60}")
    print("RESUMO RQ2 (Avaliação de Necessidade de Mudança)")
    print(f"{'=' * 60}")
    for cat, qtd in contagem_acertos.items():
        print(f"  LLM acertou necessidade ({cat}): {qtd}")
    print(f"\nSalvo em: {arquivo_saida}")


if __name__ == "__main__":
    main()