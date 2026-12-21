"""Adaptador AgentTool conforme aula 8.

Cada especialista é um StateGraph completo e isolado; o supervisor
invoca somente a interface StructuredTool, não os recursos internos.
"""
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool


class AgentTool:
    def __init__(self, nome, descricao, grafo):
        self.nome, self.descricao, self.grafo = nome, descricao, grafo

    def as_tool(self):
        from agent.loja_supervisor import extrair_evidencias

        def executar(tarefa: str, config: RunnableConfig) -> dict:
            try:
                dados = self.grafo.invoke({"private_messages": [HumanMessage(content=tarefa)], "rodadas": 0}, config)
                msgs = dados["private_messages"]
                return {"status": "sucesso", "resultado": msgs[-1].text, "evidencias": extrair_evidencias(msgs)}
            except Exception as exc:
                # Falhas não geram resultados fictícios; tool de fronteira não tem escrita real.
                return {"status": "erro", "resultado": "Especialista indisponível. Solicite revisão.",
                        "evidencias": [], "erro_tipo": type(exc).__name__}

        return StructuredTool.from_function(executar, name="agente_" + self.nome, description=self.descricao)
