"""
Classifica os casos de DISCORDÂNCIA da Categoria B (onde a LLM discordou da
decisão do humano de não alterar nenhum teste) em 3 tipos, respondendo à
RQ4 do professor:

- "Falso positivo da LLM": a LLM sinalizou necessidade de mudança de teste
  sem motivo real; o código mudou de um jeito que não afeta nenhum teste
  existente.
- "Possível lacuna real": há indício real de que o humano deveria ter
  atualizado algum teste e não atualizou.
- "Ambíguo": não é possível determinar com a informação disponível.

Uso:
    python classificar_discordancias_b.py --projeto openrefine
    python classificar_discordancias_b.py --projeto geogebra --entrada resultados_geogebra.json

Gera:
    classificacao_discordancias_b_<projeto>.json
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


def montar_prompt(diff_codigo, justificativa_original):
    return f"""Você é um avaliador especialista em manutenção de software e testes
automatizados E2E.

Em um commit real, um desenvolvedor alterou código de produção e NÃO
alterou nenhum teste E2E. Uma LLM analisou o diff dessa mudança e concluiu
que, na opinião dela, algum teste DEVERIA ter sido atualizado (ou seja, ela
discordou da decisão do desenvolvedor).

Sua tarefa é avaliar essa discordância e classificá-la em UMA categoria:

- "Falso positivo da LLM": a mudança de código, analisada com cuidado, não
  parece exigir nenhuma atualização real de teste E2E - a LLM foi
  excessivamente cautelosa ou interpretou mal o impacto da mudança.

- "Possível lacuna real": há indício real, olhando o diff, de que algum
  teste E2E deveria ter sido atualizado (ex: mudança de comportamento
  visível ao usuário, mudança de fluxo, mudança de API que testes E2E
  tipicamente cobririam) e o desenvolvedor pode ter deixado passar.

- "Ambíguo": não é possível determinar com segurança, com a informação
  disponível (ex: falta contexto do restante da aplicação, mudança é muito
  específica de implementação interna sem clareza de impacto externo).

### DIFF DA MUDANÇA DE CÓDIGO
{diff_codigo}

### JUSTIFICATIVA ORIGINAL DA LLM (quando ela decidiu que precisava mudar teste)
{justificativa_original}

Responda em formato JSON, EXATAMENTE neste formato, sem nenhum texto antes
ou depois:
{{"tipo_discordancia": "Falso positivo da LLM" ou "Possível lacuna real" ou "Ambíguo", "justificativa": "explicação breve em 1-2 frases"}}
"""


def extrair_json(resposta_texto):
    try:
        texto_limpo = re.sub(r"^```(?:json)?\n|```$", "", resposta_texto.strip())
        return json.loads(texto_limpo)
    except (json.JSONDecodeError, AttributeError):
        return {}


def classificar_caso(caso):
    prompt = montar_prompt(
        caso.get("diff_codigo", ""),
        caso.get("llm_justificativa", ""),
    )
    resposta = client.chat.completions.create(
        model=MODEL, temperature=TEMPERATURE,
        messages=[{"role": "user", "content": prompt}],
    )
    resposta_texto = resposta.choices[0].message.content
    parsed = extrair_json(resposta_texto)
    return {
        "tipo_discordancia": parsed.get("tipo_discordancia"),
        "justificativa_analise": parsed.get("justificativa"),
        "resposta_bruta": resposta_texto,
    }


def main():
    parser = argparse.ArgumentParser(description="Classifica discordâncias da Categoria B em 3 tipos (RQ4).")
    parser.add_argument("--projeto", required=True)
    parser.add_argument("--entrada", default=None, help="Caminho do resultados_<projeto>.json")
    args = parser.parse_args()

    caminho_entrada = args.entrada or f"resultados_{args.projeto}.json"

    with open(caminho_entrada, "r", encoding="utf-8") as f:
        resultados = json.load(f)

    discordancias = [
        r for r in resultados
        if r.get("categoria") == "B_codigo_mudou_teste_nao_mudou"
        and r.get("concorda_com_humano") is False
    ]

    print(f"Discordâncias encontradas no projeto '{args.projeto}': {len(discordancias)}\n")

    classificados = []
    for i, caso in enumerate(discordancias):
        print(f"[{i + 1}/{len(discordancias)}] commit {caso.get('commit', '?')[:10]}")

        try:
            classificacao = classificar_caso(caso)
        except (RateLimitError, APIError) as e:
            print(f"  [ERRO, pulando: {e}]")
            continue

        registro = dict(caso)
        registro.update(classificacao)
        classificados.append(registro)

        print(f"  Tipo: {classificacao['tipo_discordancia']}")

    arquivo_saida = f"classificacao_discordancias_b_{args.projeto}.json"
    with open(arquivo_saida, "w", encoding="utf-8") as f:
        json.dump(classificados, f, ensure_ascii=False, indent=2)

    from collections import Counter
    contagem = Counter(c["tipo_discordancia"] for c in classificados)
    print(f"\n{'=' * 50}")
    print("RESUMO")
    print(f"{'=' * 50}")
    for tipo, qtd in contagem.items():
        print(f"  {tipo}: {qtd}")
    print(f"\nSalvo em: {arquivo_saida}")


if __name__ == "__main__":
    main()
