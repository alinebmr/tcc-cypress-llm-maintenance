"""
Classifica automaticamente os casos de um resultados_<projeto>.json usando
a LLM como "juiz". Responde exatamente as perguntas usadas na planilha:

- Tipo_Mudanca: Estrutural / Renomeação de elemento / Lógica/comportamento / Mista
- LLM_Alterou_Semelhante_Humano: Sim / Não / Parcialmente
- Humano_Deixou_Algo_Importante: Sim / Não / Não se aplica

IMPORTANTE - viés metodológico: como a mesma LLM que gerou o teste também
está julgando, isso é um "juiz" não-independente. Revise manualmente uma
sub-amostra na planilha antes de reportar os números no TCC.

Uso:
    python classificar_com_llm.py --projeto geogebra
    python classificar_com_llm.py --projeto openrefine --limite 30

Gera:
    classificacao_llm_<projeto>.json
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


def montar_prompt_classificacao(diff_codigo: str, teste_before, teste_humano: str, teste_llm: str) -> str:
    return f"""Você é um avaliador (juiz) especialista em testes automatizados E2E.
Compare um teste escrito por um HUMANO com um teste gerado por uma LLM,
para a MESMA mudança de código, e responda de forma objetiva.

### DIFF DA MUDANÇA DE CÓDIGO QUE MOTIVOU A ATUALIZAÇÃO DO TESTE
{diff_codigo}

### TESTE E2E ORIGINAL (ANTES DA MUDANÇA)
{teste_before}

### TESTE ESCRITO PELO HUMANO (referência/gabarito)
{teste_humano}

### TESTE GERADO PELA LLM (a avaliar)
{teste_llm}

Responda três perguntas:

1. "tipo_mudanca": qual o tipo da mudança de código que motivou a
   atualização do teste? Escolha UMA: "Estrutural" (assinatura, parâmetros,
   reorganização de pastas/API), "Renomeação de elemento" (renomeou
   classe/método/variável/seletor de UI sem mudar comportamento),
   "Lógica/comportamento" (mudou regra de negócio/cálculo/fluxo), ou
   "Mista" (combina dois ou mais tipos).

2. "llm_alterou_semelhante_humano": o teste gerado pela LLM tem a mesma
   lógica/intenção do teste do humano (mesmo que o texto não seja
   idêntico)? Escolha UMA: "Sim", "Não", ou "Parcialmente" (acertou parte
   mas errou ou deixou de fazer algo relevante).

3. "humano_deixou_algo_importante": há algum indício, olhando o diff e os
   dois testes, de que o HUMANO pode ter deixado de atualizar algo
   relevante nesse teste (uma lacuna real)? Escolha UMA: "Sim", "Não", ou
   "Não se aplica" (não dá pra avaliar com a informação disponível).

4. "necessidade_real_manutencao": considerando o diff do código de
    produção e o teste humano antes da mudança, era necessário atualizar
    o teste E2E para preservar sua validade diante da mudança? Escolha UMA: 
    "Sim" — o teste precisava de atualização;
    "Não" — o teste continuava válido sem atualização;
    "Incerto" — as evidências não permitem concluir.

Responda em formato JSON, EXATAMENTE neste formato, sem nenhum texto antes
ou depois:
{{"tipo_mudanca": "...", "llm_alterou_semelhante_humano": "...", "humano_deixou_algo_importante": "...", "justificativa": "explicação breve em 1-2 frases cobrindo as três respostas"}}
"""


def extrair_json(resposta_texto: str) -> dict:
    try:
        texto_limpo = re.sub(r"^```(?:json)?\n|```$", "", resposta_texto.strip())
        return json.loads(texto_limpo)
    except (json.JSONDecodeError, AttributeError):
        return {}


def classificar_caso(caso: dict) -> dict:
    prompt = montar_prompt_classificacao(
        caso.get("diff_codigo", ""),
        caso.get("teste_humano_before", ""),
        caso.get("teste_humano_after", ""),
        caso.get("teste_llm_gerado", ""),
    )

    resposta = client.chat.completions.create(
        model=MODEL,
        temperature=TEMPERATURE,
        messages=[{"role": "user", "content": prompt}],
    )

    resposta_texto = resposta.choices[0].message.content
    parsed = extrair_json(resposta_texto)

    return {
        "tipo_mudanca": parsed.get("tipo_mudanca"),
        "llm_alterou_semelhante_humano": parsed.get("llm_alterou_semelhante_humano"),
        "humano_deixou_algo_importante": parsed.get("humano_deixou_algo_importante"),
        "necessidade_real_manutencao": parsed.get("necessidade_real_manutencao"),
        "justificativa_llm_juiz": parsed.get("justificativa"),
        "resposta_bruta_juiz": resposta_texto,
    }


def main():
    parser = argparse.ArgumentParser(description="Classifica automaticamente com LLM-juiz.")
    parser.add_argument("--projeto", required=True)
    parser.add_argument("--entrada", default=None, help="Caminho do resultados_<projeto>.json (padrão: mesma pasta)")
    parser.add_argument("--limite", type=int, default=None, help="Limitar a N casos (padrão: todos)")
    args = parser.parse_args()

    caminho_entrada = args.entrada or f"resultados_{args.projeto}.json"

    with open(caminho_entrada, "r", encoding="utf-8") as f:
        resultados = json.load(f)

    casos_a = [r for r in resultados if r.get("categoria") == "A_codigo_e_teste_mudaram"]

    if args.limite:
        casos_a = casos_a[:args.limite]

    print(f"Classificando {len(casos_a)} casos da Categoria A do projeto '{args.projeto}'...\n")

    classificados = []

    for i, caso in enumerate(casos_a):
        print(f"[{i + 1}/{len(casos_a)}] {caso.get('arquivo_teste', '?')} (commit {caso.get('commit', '?')[:10]})")

        try:
            classificacao = classificar_caso(caso)
        except (RateLimitError, APIError) as e:
            print(f"  [ERRO, pulando: {e}]")
            continue

        registro = dict(caso)
        registro.update(classificacao)
        classificados.append(registro)

        print(f"  Tipo: {classificacao['tipo_mudanca']} | "
              f"LLM semelhante ao humano: {classificacao['llm_alterou_semelhante_humano']} | "
              f"Humano deixou algo importante: {classificacao['humano_deixou_algo_importante']}")

    arquivo_saida = f"classificacao_llm_{args.projeto}.json"
    with open(arquivo_saida, "w", encoding="utf-8") as f:
        json.dump(classificados, f, ensure_ascii=False, indent=2)

    from collections import Counter
    contagem_llm = Counter(c["llm_alterou_semelhante_humano"] for c in classificados)
    contagem_humano = Counter(c["humano_deixou_algo_importante"] for c in classificados)

    print(f"\n{'=' * 60}")
    print("RESUMO")
    print(f"{'=' * 60}")
    print("LLM alterou de forma semelhante ao humano:")
    for cat, qtd in contagem_llm.items():
        print(f"  {cat}: {qtd}")
    print("\nHumano deixou de alterar algo importante:")
    for cat, qtd in contagem_humano.items():
        print(f"  {cat}: {qtd}")
    print(f"\nSalvo em: {arquivo_saida}")


if __name__ == "__main__":
    main()