"""Execução do grafo real com modelos e ferramentas dummy (sem rede/chaves)."""
import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from agent.loja_agent import conversar_com_trace, criar_agente
from agent.loja_eval import TrajetoriaCallbackHandler
from agent.loja_supervisor import DecisaoSupervisor, distribuir_ferramentas


class RoteadorDummy:
    def __init__(self, repeticao=False):
        self.repeticao = repeticao

    def invoke(self, mensagens, config=None):
        dados = json.loads(mensagens[-1].text)
        pergunta = dados["dialogo"][-1]["texto"]
        usados = [r["remetente"] for r in dados["relatorios"]]
        if "frete" in pergunta:
            destino = "finalizar" if usados else "politicas"
        elif "reais" in pergunta:
            destino = ("catalogo" if self.repeticao or not usados else
                       "comercial" if usados == ["catalogo"] else "finalizar")
        else:
            destino = "finalizar"
        return DecisaoSupervisor(destino=destino, tarefa=pergunta, motivo="Roteamento dummy.")


class EspecialistaDummy:
    def __init__(self, ferramentas, privado):
        self.ferramenta = ferramentas[0].name
        self.privado = privado

    def invoke(self, mensagens, config=None):
        self.privado.append(mensagens)
        if isinstance(mensagens[-1], ToolMessage):
            return AIMessage(content="Relatório obtido. MARCADOR_PRIVADO")
        args = {}
        if self.ferramenta == "converter_preco_para_brl":
            dados = json.loads(mensagens[-1].text.split("relatórios):\n", 1)[1])
            saida = json.loads(dados["relatorios"][0]["evidencias"][0]["saida"])
            args = {"preco_usd": saida["produtos"][0]["preco_usd"]}
        return AIMessage(content="", tool_calls=[
            {"id": "chamada_" + self.ferramenta, "name": self.ferramenta,
             "args": args, "type": "tool_call"}
        ])


class ModeloDummy:
    def __init__(self, repeticao=False):
        self.roteador = RoteadorDummy(repeticao)
        self.privado = []
        self.grupos = []

    def with_structured_output(self, schema):
        assert schema is DecisaoSupervisor
        return self.roteador

    def bind_tools(self, ferramentas):
        self.grupos.append([t.name for t in ferramentas])
        return EspecialistaDummy(ferramentas, self.privado)

    def invoke(self, mensagens, config=None):
        dados = json.loads(mensagens[-1].text)
        relatorios = dados["relatorios"]
        if not relatorios:
            return AIMessage(content="Olá!")
        if relatorios[-1]["remetente"] == "comercial":
            conversao = json.loads(relatorios[-1]["evidencias"][0]["saida"])
            return AIMessage(content=f"Preço: R$ {conversao['preco_brl']:.2f}")
        return AIMessage(content="Consulta concluída.")


@tool
def buscar_produtos_catalogo() -> dict:
    """Busca um produto de teste."""
    return {"status": "sucesso", "produtos": [{"id": 1, "preco_usd": 10}]}


@tool
def converter_preco_para_brl(preco_usd: float) -> dict:
    """Converte utilizando uma taxa fictícia determinística."""
    return {"status": "sucesso", "preco_usd": preco_usd, "preco_brl": preco_usd * 5}


@tool
def consultar_politicas_loja() -> dict:
    """Retorna política fictícia para teste."""
    return {"status": "sucesso", "trecho": "Frete de teste."}


def montar(repeticao=False):
    modelo = ModeloDummy(repeticao)
    agente = criar_agente(
        InMemorySaver(), arquitetura="supervisor", modelo=modelo,
        ferramentas=[buscar_produtos_catalogo, converter_preco_para_brl, consultar_politicas_loja],
    )
    return agente, modelo


def estado(agente, thread="teste"):
    return agente.get_state({"configurable": {"thread_id": thread}}).values


def test_separacao_real_de_ferramentas():
    grupos = distribuir_ferramentas()
    assert set(t.name for t in grupos["catalogo"]) == {"buscar_produtos_catalogo"}
    assert set(t.name for t in grupos["politicas"]) == {"consultar_politicas_loja"}
    assert len(grupos["comercial"]) == 10
    assert "adicionar_ao_carrinho" in {t.name for t in grupos["comercial"]}


def test_cooperacao_e_callbacks():
    agente, modelo = montar()
    handler = TrajetoriaCallbackHandler()
    resposta, tools = conversar_com_trace(agente, "Preço em reais?", "teste", callbacks=[handler])
    assert resposta == "Preço: R$ 50.00"
    assert tools == ["buscar_produtos_catalogo", "converter_preco_para_brl"]
    assert [p["ferramenta"] for p in handler.passos_turno] == tools
    assert all(p["saida"] is not None for p in handler.passos_turno)
    assert modelo.grupos == [["buscar_produtos_catalogo"], ["converter_preco_para_brl"], ["consultar_politicas_loja"]]
    s = estado(agente)
    assert [r["remetente"] for r in s["relatorios"]] == ["catalogo", "comercial"]
    assert s["relatorios"][1]["evidencias"][0]["argumentos"] == {"preco_usd": 10}
    assert s["relatorios"][1]["evidencias"][0]["saida"]
    assert s["relatorios"][0]["task_id"] != s["relatorios"][1]["task_id"]
    assert len(s["messages"]) == 2
    assert isinstance(s["messages"][0], HumanMessage)
    assert isinstance(s["messages"][1], AIMessage)
    assert "private_messages" not in s
    assert "MARCADOR_PRIVADO" not in s["messages"][-1].text


def test_politicas_e_isolamento_de_turnos_e_threads():
    agente, _ = montar()
    conversar_com_trace(agente, "Preço em reais?", "teste")
    _, tools = conversar_com_trace(agente, "Qual o frete?", "teste")
    assert tools == ["consultar_politicas_loja"]
    assert [r["remetente"] for r in estado(agente)["relatorios"]] == ["politicas"]
    assert len(estado(agente)["messages"]) == 4
    conversar_com_trace(agente, "Olá", "outra")
    assert estado(agente, "outra")["relatorios"] == []
    assert len(estado(agente, "outra")["messages"]) == 2
    assert len(estado(agente)["messages"]) == 4


def test_repeticao_bloqueada():
    agente, _ = montar(repeticao=True)
    _, tools = conversar_com_trace(agente, "Preço em reais?", "teste")
    assert tools == ["buscar_produtos_catalogo"]
    assert estado(agente)["encerramento"] == "repeticao_bloqueada"


def test_checkpoints_supervisor_entre_instancias(tmp_path):
    from langgraph.checkpoint.sqlite import SqliteSaver

    caminho = str(tmp_path / "supervisor.sqlite3")
    tools = [buscar_produtos_catalogo, converter_preco_para_brl, consultar_politicas_loja]
    with SqliteSaver.from_conn_string(caminho) as saver:
        primeiro = criar_agente(saver, arquitetura="supervisor", modelo=ModeloDummy(), ferramentas=tools)
        conversar_com_trace(primeiro, "Preço em reais?", "persistente")
    with SqliteSaver.from_conn_string(caminho) as saver:
        segundo = criar_agente(saver, arquitetura="supervisor", modelo=ModeloDummy(), ferramentas=tools)
        s = estado(segundo, "persistente")
        assert [r["remetente"] for r in s["relatorios"]] == ["catalogo", "comercial"]
        conversar_com_trace(segundo, "Olá", "persistente")
        assert len(estado(segundo, "persistente")["messages"]) == 4
        assert estado(segundo, "persistente")["relatorios"] == []


def test_metrica_cooperacao_detecta_preco_incorreto():
    from experiments.avaliar_supervisor import verificar_cooperacao

    relatorios = [
        {"remetente": "catalogo", "evidencias": [{
            "ferramenta": "buscar_produtos_catalogo", "saida": json.dumps({
                "status": "sucesso", "produtos": [{"titulo": "Mens Cotton Jacket", "preco_usd": 55.99}]
            })
        }]},
        {"remetente": "comercial", "evidencias": [{
            "ferramenta": "converter_preco_para_brl", "argumentos": {"preco_usd": 55.99},
            "saida": json.dumps({"status": "sucesso", "preco_usd": 55.99, "preco_brl": 279.95})
        }]},
    ]
    assert verificar_cooperacao(relatorios)["preco_repassado_corretamente"]
    relatorios[1]["evidencias"][0]["argumentos"]["preco_usd"] = 55.90
    assert not verificar_cooperacao(relatorios)["preco_repassado_corretamente"]
