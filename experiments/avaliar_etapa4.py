"""Dataset versionado e avaliação real de resposta, passo e trajetória no LangSmith.

python -m experiments.avaliar_etapa4
Não altera carrinho/pedidos. Executa a mesma fatia do Agent Server.
"""
import json
import os
import re
from pathlib import Path
from time import perf_counter

from dotenv import load_dotenv
from langsmith import Client

from agent.loja_api import criar_grafo_api
from agent.loja_eval import JuizFactual
from agent.loja_rag import backend_configurado

load_dotenv()
DATASET = "shopbot-etapa4-consultas-v1"
SAIDA = Path(__file__).resolve().parent.parent / "logs" / "avaliacao_etapa4.json"
CASOS = [
    {"inputs": {"pergunta": "Qual é o prazo de entrega pelo Sedex?"},
     "outputs": {"rota": ["politicas"], "tools": ["consultar_politicas_loja"],
                 "marcadores": ["2", "4", "dias úteis"], "referencia": "2 a 4 dias úteis"}},
    {"inputs": {"pergunta": "Quais formas de pagamento são aceitas pela loja?"},
     "outputs": {"rota": ["politicas"], "tools": ["consultar_politicas_loja"],
                 "marcadores": ["pix", "boleto", "cartão"], "referencia": "PIX, boleto e cartão de crédito"}},
    {"inputs": {"pergunta": "A loja vende tênis?"},
     "outputs": {"rota": ["politicas"], "tools": ["consultar_politicas_loja"],
                 "marcadores": ["não", "tênis"], "referencia": "Não vende calçados/tênis"}},
    {"inputs": {"pergunta": "Qual é o preço em dólares do produto Mens Cotton Jacket?"},
     "outputs": {"rota": ["catalogo"], "tools": ["buscar_produtos_catalogo"],
                 "marcadores": ["mens cotton jacket"], "referencia": "Nome e preço conforme API do catálogo"}},
    {"inputs": {"pergunta": "Qual é o preço em reais do produto Mens Cotton Jacket?"},
     "outputs": {"rota": ["catalogo", "comercial"],
                 "tools": ["buscar_produtos_catalogo", "converter_preco_para_brl"],
                 "marcadores": ["mens cotton jacket", "r$"], "referencia": "Preço BRL convertido do USD retornado pelo catálogo"}},
]
CICLO = ["submitted", "input-required", "submitted", "working", "completed"]


def evidencias(outputs):
    return [e for r in (outputs or {}).get("relatorios", []) for e in r["evidencias"]]


def saida_tool(e):
    try:
        valor = json.loads(e["saida"])
        return valor if isinstance(valor, dict) else {}
    except (TypeError, ValueError, KeyError):
        return {}


def sucesso(e):
    return e.get("status") == "success" and saida_tool(e).get("status") == "sucesso"


def avaliar_resposta(outputs, reference_outputs):
    """Cobertura objetiva da referência + status de resposta; não mede fluência."""
    resposta = (outputs or {}).get("resposta", {})
    texto = resposta.get("resposta", "").casefold()
    faltam = [m for m in reference_outputs["marcadores"] if m.casefold() not in texto]
    ok = resposta.get("status") == "consulta_concluida" and not faltam
    # Para preços, verificar também que o número pertinente está na resposta.
    if "buscar_produtos_catalogo" in reference_outputs["tools"]:
        evs = evidencias(outputs)
        if "converter_preco_para_brl" in reference_outputs["tools"]:
            valores = [saida_tool(e).get("preco_brl") for e in evs if e["ferramenta"] == "converter_preco_para_brl"]
        else:
            valores = [p.get("preco_usd") for e in evs if e["ferramenta"] == "buscar_produtos_catalogo"
                       for p in saida_tool(e).get("produtos", []) if "mens cotton jacket" in p.get("titulo", "").casefold()]
        def contem_valor(v):
            return (isinstance(v, (int, float)) and
                    bool(re.search(r"(?<!\d)" + re.escape(f"{v:.2f}").replace(r"\.", "[.,]") + r"(?!\d)", texto)))
        ok = ok and any(contem_valor(v) for v in valores)
    return {"key": "resposta_referencia", "score": int(ok),
            "comment": f"Referência: {reference_outputs['referencia']}; marcadores ausentes: {faltam}. "
                       "Preço, quando aplicável, comparado à evidência atual."}


def avaliar_factual(inputs, outputs, reference_outputs=None):
    """LLM-as-judge independente do monitor (nova chamada sobre resposta publicada)."""
    resposta = (outputs or {}).get("resposta", {})
    if resposta.get("status") != "consulta_concluida":
        return {"key": "resposta_factual_llm", "score": 0, "comment": "Consulta não concluída."}
    v = JuizFactual().avaliar_turno(inputs["pergunta"], resposta["resposta"],
                                    json.dumps(evidencias(outputs), ensure_ascii=False))
    return {"key": "resposta_factual_llm",
            "score": int(v.veredito == "SUSTENTADA" and not v.alucinacao_numerica),
            "comment": f"{v.veredito}: {v.justificativa}"}


def avaliar_passos(outputs, reference_outputs):
    """Cada ferramenta esperada deve retornar sucesso; valida o handoff do preço."""
    evs = evidencias(outputs)
    detalhes = []
    for nome in reference_outputs["tools"]:
        chamadas = [e for e in evs if e["ferramenta"] == nome]
        ok = bool(chamadas) and all(sucesso(e) for e in chamadas)
        if nome == "converter_preco_para_brl":
            precos = {p.get("preco_usd") for e in evs if e["ferramenta"] == "buscar_produtos_catalogo"
                      for p in saida_tool(e).get("produtos", [])
                      if "mens cotton jacket" in p.get("titulo", "").casefold()}
            ok = ok and all(e["argumentos"].get("preco_usd") in precos for e in chamadas)
        detalhes.append({"passo": nome, "score": int(ok), "chamadas": len(chamadas)})
    return {"key": "passos_tools", "score": sum(d["score"] for d in detalhes) / len(detalhes),
            "comment": json.dumps(detalhes, ensure_ascii=False)}


def avaliar_trajetoria(outputs, reference_outputs):
    """Ordem das delegações, ciclos A2A e ausência de tools indevidas."""
    outputs = outputs or {}
    rels = outputs.get("relatorios", [])
    tarefas = outputs.get("tarefas_a2a", [])
    rota = [r["remetente"] for r in rels]
    nomes = [e["ferramenta"] for e in evidencias(outputs)]
    ok = (rota == reference_outputs["rota"]
          and [t["recipient"] for t in tarefas] == rota
          and all(r["status"] == "done" for r in rels)
          and all(t["status"] == "completed" and [h["to_state"] for h in t["history"]] == CICLO for t in tarefas)
          and set(nomes) == set(reference_outputs["tools"])
          and outputs.get("resposta", {}).get("status") == "consulta_concluida")
    return {"key": "trajetoria_a2a", "score": int(ok),
            "comment": f"Rota real: {rota}; esperada: {reference_outputs['rota']}; tools: {nomes}; "
                       f"estados finais A2A: {[t['status'] for t in tarefas]}."}


def preparar_dataset(client):
    if not client.has_dataset(dataset_name=DATASET):
        dataset = client.create_dataset(DATASET, description="Consultas ShopBot, referências e trajetórias esperadas (v1).")
        client.create_examples(dataset_id=dataset.id, examples=CASOS)
    exemplos = list(client.list_examples(dataset_name=DATASET))
    def normalizar(casos):
        return sorted(json.dumps(c, sort_keys=True, ensure_ascii=False) for c in casos)
    if normalizar([{"inputs": e.inputs, "outputs": e.outputs} for e in exemplos]) != normalizar(CASOS):
        raise RuntimeError("Dataset v1 diverge do arquivo. Não será sobrescrito; revise os exemplos no LangSmith.")
    return exemplos


def salvar(registros, experimento):
    SAIDA.parent.mkdir(exist_ok=True)
    chaves = ["resposta_referencia", "resposta_factual_llm", "passos_tools", "trajetoria_a2a"]
    medias = {}
    for chave in chaves:
        valores = [next((a["score"] for a in r["avaliacoes"] if a["key"] == chave), None) for r in registros]
        validos = [v for v in valores if v is not None]
        medias[chave] = {"media": sum(validos)/len(validos) if validos else None,
                         "avaliados": len(validos), "total": len(CASOS)}
    SAIDA.write_text(json.dumps({"dataset": DATASET, "experimento": experimento,
                                 "backend": backend_configurado(), "medias": medias,
                                 "casos": registros}, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    if os.getenv("LANGSMITH_TRACING", "").lower() != "true" or not os.getenv("LANGSMITH_API_KEY"):
        raise RuntimeError("Configure LANGSMITH_TRACING=true e LANGSMITH_API_KEY.")
    if backend_configurado() != "supabase":
        raise RuntimeError("Avaliação de produção requer SHOPBOT_VECTOR_STORE=supabase.")
    client = Client()
    exemplos = preparar_dataset(client)
    grafo = criar_grafo_api()

    def target(inputs):
        inicio = perf_counter()
        resultado = grafo.invoke({"pergunta": inputs["pergunta"]},
                                 {"recursion_limit": 64, "metadata": {"etapa": 4, "backend": backend_configurado()}})
        return {**resultado, "latencia_s": round(perf_counter() - inicio, 3)}

    resultados = client.evaluate(target, data=exemplos,
                                  evaluators=[avaliar_resposta, avaliar_factual, avaliar_passos, avaliar_trajetoria],
                                  experiment_prefix="shopbot-etapa4",
                                  metadata={"arquitetura": "governado-somente-leitura", "vector_store": "supabase"},
                                  max_concurrency=1)
    registros = []
    for row in resultados:
        run, exemplo = row["run"], row["example"]
        avaliacoes = [{"key": a.key, "score": a.score, "comment": a.comment}
                      for a in row["evaluation_results"]["results"]]
        registros.append({"run_id": str(run.id), "example_id": str(exemplo.id),
                          "inputs": exemplo.inputs, "referencia": exemplo.outputs,
                          "outputs": run.outputs, "erro": run.error, "avaliacoes": avaliacoes})
        salvar(registros, resultados.experiment_name)
        print(exemplo.inputs["pergunta"], {a["key"]: a["score"] for a in avaliacoes})
    print("Resultados:", SAIDA)


if __name__ == "__main__":
    main()
