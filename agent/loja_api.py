"""Fatia representativa para LangGraph Platform / Agent Server.

Sem carrinho, pedidos, nós de escrita ou autorização remota. O servidor
gerencia checkpoints/threads; CLI original conserva SQLite + HITL.
"""
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from typing import TypedDict
import os
from agent.loja_governanca import mascarar_pii
from agent.loja_supervisor import criar_supervisor


class EntradaAPI(TypedDict):
    pergunta: str


class SaidaAPI(TypedDict):
    resposta: dict
    relatorios: list[dict]
    tarefas_a2a: list[dict]
    eventos: list[dict]


class EstadoAPI(EntradaAPI, SaidaAPI):
    pass


def criar_grafo_api(*, modelo=None, juiz=None, ferramentas_por_especialista=None, hierarquico=False):
    # Somente o grafo externo recebe o checkpointer gerenciado do servidor.
    # Para esta fatia, cada chamada é uma consulta independente: não transporta
    # histórico de clientes nos inputs internos, mesmo na mesma thread.
    supervisor = criar_supervisor(modelo=modelo, juiz=juiz,
                                  ferramentas_por_especialista=ferramentas_por_especialista,
                                  governado=True, somente_leitura=True, hierarquico=hierarquico,
                                  checkpointer=False)

    def consultar(state: EntradaAPI, config: RunnableConfig):
        pergunta = state["pergunta"]
        if not isinstance(pergunta, str) or not pergunta.strip() or len(pergunta) > 8000:
            raise ValueError("Pergunta deve ter entre 1 e 8000 caracteres.")
        # API usa subgrafo independente, sem persistir mensagens privadas.
        dados = supervisor.invoke({"messages": [HumanMessage(content=mascarar_pii(pergunta))]}, config)
        return {"resposta": dados["resposta_estruturada"], "relatorios": dados["relatorios"],
                "tarefas_a2a": dados["tarefas_a2a"], "eventos": dados["eventos_governanca"]}

    builder = StateGraph(EstadoAPI, input_schema=EntradaAPI, output_schema=SaidaAPI)
    # Anotação explícita de RunnableConfig permite propagação de tracing/limites.
    builder.add_node("consulta_governada", consultar)
    builder.add_edge(START, "consulta_governada")
    builder.add_edge("consulta_governada", END)
    return builder.compile(name="ShopBotAPIHierarquico" if hierarquico else "ShopBotAPI")


def graph():
    """Factory carregada pelo Agent Server; credenciais só no runtime."""
    if os.getenv("SHOPBOT_API_DUMMY", "").lower() == "true":
        from agent.loja_demo_api import parametros_demo
        return criar_grafo_api(**parametros_demo())
    return criar_grafo_api()


def graph_hierarquico():
    """Fatia da arquitetura final, igualmente sem escrita nem credencial comercial."""
    if os.getenv("SHOPBOT_API_DUMMY", "").lower() == "true":
        from agent.loja_demo_hierarquia import parametros_dummy
        from agent.loja_supervisor import distribuir_ferramentas
        d = parametros_dummy()
        return criar_grafo_api(modelo=d["modelo"], juiz=d["juiz"],
                              ferramentas_por_especialista=distribuir_ferramentas(d["ferramentas_rede"]),
                              hierarquico=True)
    return criar_grafo_api(hierarquico=True)
