"""Smoke test real via Assistants, Threads e Runs: servidor em outro terminal."""
import json
import os
from pathlib import Path
from langgraph_sdk import get_sync_client

SAIDA = Path(__file__).resolve().parent.parent / "logs" / "api_etapa4.json"


def main():
    client = get_sync_client(url=os.getenv("SHOPBOT_API_URL", "http://127.0.0.1:2024"))
    assistants = client.assistants.search(graph_id="shopbot_consultas")
    if not assistants:
        raise RuntimeError("Assistant não encontrado; verifique langgraph.json.")
    assistant_id = assistants[0]["assistant_id"]
    thread = client.threads.create(metadata={"etapa": 4, "tipo": "smoke"})
    thread_id = thread["thread_id"]
    registros = []
    for pergunta in ["Qual é o prazo do Sedex?", "Qual é o preço em reais do Mens Cotton Jacket?"]:
        run = client.runs.create(thread_id, assistant_id, input={"pergunta": pergunta},
                                 config={"recursion_limit": 64}, multitask_strategy="reject",
                                 metadata={"etapa": 4, "tipo": "smoke_api"})
        resultado = client.runs.join(thread_id, run["run_id"])
        estado = client.threads.get_state(thread_id)
        run_final = client.runs.get(thread_id, run["run_id"])
        registro = {"thread_id": thread_id, "assistant_id": assistant_id, "run_id": run["run_id"],
                    "pergunta": pergunta, "status_run": run_final["status"], "resultado": resultado,
                    "estado": estado["values"]}
        registros.append(registro)
        SAIDA.parent.mkdir(exist_ok=True)
        SAIDA.write_text(json.dumps(registros, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(json.dumps(registro, ensure_ascii=False, indent=2, default=str))
    print("Resultados:", SAIDA)


if __name__ == "__main__":
    main()
