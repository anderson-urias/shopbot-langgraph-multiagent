"""Mesmo domínio, mesmos candidatos, dois motores de orquestração reais.

python -m experiments.comparar_frameworks --crewai-python .venv-crewai/bin/python
"""
import argparse
import json
import os
import subprocess
from pathlib import Path
from time import perf_counter
from agent.loja_consenso import criar_consenso
from agent.loja_consenso_dominio import CANDIDATOS_DEMO, candidatos_validos

PASTA = Path(__file__).resolve().parent.parent / "logs"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--crewai-python", required=True, help="Python do ambiente separado CrewAI")
    args = parser.parse_args()
    PASTA.mkdir(exist_ok=True)
    caminho = PASTA / "consenso_crewai_etapa5.json"
    if caminho.exists():
        caminho.unlink()  # nunca aceitar resultado antigo após falha do subprocesso
    inicio = perf_counter()
    lg = criar_consenso().invoke({"produtos": candidatos_validos(CANDIDATOS_DEMO)})["consenso"]
    langgraph = {"framework": "LangGraph", "latencia_s": round(perf_counter()-inicio, 5), "resultado": lg}
    subprocess.run([args.crewai_python, "-m", "experiments.consenso_crewai"], check=True,
                   env={**os.environ, "OTEL_SDK_DISABLED": "true", "CREWAI_DISABLE_TELEMETRY": "true",
                        "LANGSMITH_TRACING": "false"})
    crew = json.loads(caminho.read_text(encoding="utf-8"))
    iguais = lg == crew["resultado"]
    recebido = {"fixture": "Candidatos de teste fixos, sem APIs/LLM; comparação de mecanismos de coordenação",
                "equivalencia": iguais, "langgraph": langgraph, "crewai": crew,
                "criterio": "Mesmo contrato, pesos, pareceres, divergência e seleção; latências ilustrativas."}
    destino = PASTA / "comparacao_frameworks_etapa5.json"
    destino.write_text(json.dumps(recebido, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Equivalência:", iguais, "| divergência:", lg["divergencia"], "| escolhido:", lg["produto_recomendado"]["id"])
    print("Resultados:", destino)
    if not iguais:
        raise RuntimeError("Frameworks retornaram decisões divergentes.")


if __name__ == "__main__":
    main()
