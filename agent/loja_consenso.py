"""Orquestração LangGraph de agentes de decisão independentes e votação."""
from typing import TypedDict
from langgraph.graph import START, END, StateGraph
from langchain_core.tools import tool
from agent.loja_consenso_dominio import candidatos_validos, avaliar_economia, avaliar_qualidade, consolidar


class EstadoConsenso(TypedDict):
    produtos: list[dict]
    economia: dict
    qualidade: dict
    consenso: dict


def criar_consenso():
    def economia(s):
        return {"economia": avaliar_economia(s["produtos"])}

    def qualidade(s):
        return {"qualidade": avaliar_qualidade(s["produtos"])}

    def voto(s):
        return {"consenso": consolidar(s["produtos"], {"economia": s["economia"], "qualidade": s["qualidade"]})}
    builder = StateGraph(EstadoConsenso)
    builder.add_node("agente_economia", economia)
    builder.add_node("agente_qualidade", qualidade)
    builder.add_node("consenso_ponderado", voto)
    builder.add_edge(START, "agente_economia")
    builder.add_edge(START, "agente_qualidade")
    builder.add_edge(["agente_economia", "agente_qualidade"], "consenso_ponderado")
    builder.add_edge("consenso_ponderado", END)
    return builder.compile(name="ConsensoShopBot", checkpointer=False)


@tool
def consenso_recomendacao(produtos: list[dict]) -> dict:
    """Recomenda entre produtos efetivamente consultados, por preço e avaliação."""
    candidatos = candidatos_validos(produtos)
    if len(candidatos) < 2:
        return {"status": "sem_cobertura", "mensagem": "Necessários ao menos dois candidatos com preço e nota."}
    return criar_consenso().invoke({"produtos": candidatos})["consenso"]
