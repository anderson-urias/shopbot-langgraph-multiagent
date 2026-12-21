"""Componente representativo real em CrewAI Flow, sem credenciais."""
import os
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")

import json
from pathlib import Path
from time import perf_counter
from crewai.flow.flow import Flow, start, listen, and_
from pydantic import BaseModel, Field
from agent.loja_consenso_dominio import (CANDIDATOS_DEMO, candidatos_validos,
                                          avaliar_economia, avaliar_qualidade, consolidar)


class Estado(BaseModel):
    produtos: list[dict] = Field(default_factory=list)
    economia: dict = Field(default_factory=dict)
    qualidade: dict = Field(default_factory=dict)


class ConsensoFlow(Flow[Estado]):
    @start()
    def agente_economia(self):
        self.state.economia = avaliar_economia(self.state.produtos)

    @start()
    def agente_qualidade(self):
        self.state.qualidade = avaliar_qualidade(self.state.produtos)

    @listen(and_(agente_economia, agente_qualidade))
    def consenso_ponderado(self):
        return consolidar(self.state.produtos, {"economia": self.state.economia, "qualidade": self.state.qualidade})


def main():
    inicio = perf_counter()
    resultado = ConsensoFlow().kickoff(inputs={"produtos": candidatos_validos(CANDIDATOS_DEMO)})
    if not isinstance(resultado, dict) or resultado.get("status") != "sucesso":
        raise RuntimeError("CrewAI Flow não devolveu o contrato esperado.")
    saida = Path(__file__).resolve().parent.parent / "logs" / "consenso_crewai_etapa5.json"
    saida.parent.mkdir(exist_ok=True)
    saida.write_text(json.dumps({"framework": "CrewAI Flow", "latencia_s": round(perf_counter()-inicio, 5),
                                 "resultado": resultado}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Resultados:", saida)


if __name__ == "__main__":
    main()
