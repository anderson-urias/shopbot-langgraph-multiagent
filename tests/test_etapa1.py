"""Testes determinísticos; não chamam Gemini, OpenAI, HTTP ou embeddings."""
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver

from agent.llm import nome_modelo
from agent.loja_agent import conversar_com_trace, contexto_para_modelo, criar_agente
from agent.loja_eval import VerificacaoTurno


class ModeloDummy:
    """Simula decisão de tool calling; não é uma avaliação de qualidade de LLM."""
    def __init__(self, errado=False):
        self.errado = errado
        self.revisoes = 0

    def bind_tools(self, ferramentas):
        return self

    def invoke(self, mensagens, config=None):
        ultima = mensagens[-1]
        if str(mensagens[0].content).startswith("Revise a resposta"):
            self.revisoes += 1
            return AIMessage(content="O prazo oficial é 2 a 4 dias úteis.")
        if isinstance(ultima, ToolMessage):
            return AIMessage(content="1 dia útil." if self.errado else "O prazo oficial é 2 a 4 dias úteis.")
        if "frete" in ultima.text:
            return AIMessage(content="", tool_calls=[
                {"name": "consulta_politica", "args": {"pergunta": ultima.text},
                 "id": "call_frete", "type": "tool_call"}
            ])
        if "meu nome" in ultima.text:
            anterior = next((m.text for m in mensagens[:-1]
                            if isinstance(m, HumanMessage) and "Me chamo" in m.text), None)
            return AIMessage(content=anterior or "Não sei seu nome.")
        return AIMessage(content="Entendido.")


class JuizDummy:
    def __init__(self, sempre_reprova=False):
        self.sempre_reprova = sempre_reprova
        self.chamadas = 0

    def avaliar_turno(self, pergunta, resposta, evidencias, *, contexto_usuario=None):
        self.chamadas += 1
        errado = self.sempre_reprova or "2 a 4" not in resposta
        return VerificacaoTurno(afirmacoes=[resposta], veredito="CONTRADITA" if errado else "SUSTENTADA",
                                alucinacao_numerica=errado, justificativa="O prazo é 2 a 4 dias úteis.")


def ferramenta_dummy(chamadas):
    @tool
    def consulta_politica(pergunta: str) -> str:
        """Consulta política simulada."""
        chamadas.append(pergunta)
        return "Sedex: 2 a 4 dias úteis."
    return consulta_politica


def test_react_percorre_toolnode():
    chamadas = []
    agente = criar_agente(InMemorySaver(), modelo=ModeloDummy(), ferramentas=[ferramenta_dummy(chamadas)],
                          arquitetura="react")
    resposta, tools = conversar_com_trace(agente, "Qual o frete Sedex?", "test")
    assert tools == ["consulta_politica"]
    assert resposta == "O prazo oficial é 2 a 4 dias úteis."
    assert len(chamadas) == 1
    assert {"agent", "tools", "preparar"} <= set(agente.get_graph().nodes)


def test_sqlite_retoma_e_isola_threads(tmp_path):
    caminho = str(tmp_path / "sessao.sqlite3")
    tools = [ferramenta_dummy([])]
    with SqliteSaver.from_conn_string(caminho) as saver:
        agente = criar_agente(saver, modelo=ModeloDummy(), ferramentas=tools, arquitetura="react")
        conversar_com_trace(agente, "Me chamo Ana", "ana")
    # Conexão anterior encerrada; novo grafo abre o mesmo banco.
    with SqliteSaver.from_conn_string(caminho) as saver:
        agente = criar_agente(saver, modelo=ModeloDummy(), ferramentas=tools, arquitetura="react")
        resposta, _ = conversar_com_trace(agente, "qual meu nome?", "ana")
        outro, _ = conversar_com_trace(agente, "qual meu nome?", "outro")
        assert resposta == "Me chamo Ana"
        assert outro == "Não sei seu nome."


def test_trimming_preserva_turno_atual():
    mensagens = [HumanMessage(content="Antiga " * 500, id="1"), AIMessage(content="Resposta", id="2"),
                 HumanMessage(content="pergunta recente", id="3")]
    resultado = contexto_para_modelo(mensagens, 40)
    assert [m.id for m in resultado] == ["3"]


def test_reflexion_corrige_sem_reexecutar_tools():
    chamadas = []
    modelo = ModeloDummy(errado=True)
    juiz = JuizDummy()
    agente = criar_agente(InMemorySaver(), modelo=modelo, ferramentas=[ferramenta_dummy(chamadas)],
                          arquitetura="reflexion", juiz=juiz)
    resposta, tools = conversar_com_trace(agente, "Qual o frete Sedex?", "reflexion")
    assert resposta == "O prazo oficial é 2 a 4 dias úteis."
    assert tools == ["consulta_politica"]
    assert len(chamadas) == 1
    assert juiz.chamadas == 2 and modelo.revisoes == 1
    estado = agente.get_state({"configurable": {"thread_id": "reflexion"}}).values
    assert estado["revisoes"] == 1 and estado["veredito"] == "APROVADO"
    assert len([m for m in estado["messages"] if isinstance(m, AIMessage)]) == 2


def test_reflexion_fallback_limitado():
    chamadas = []
    juiz = JuizDummy(sempre_reprova=True)
    modelo = ModeloDummy(errado=True)
    agente = criar_agente(InMemorySaver(), modelo=modelo, ferramentas=[ferramenta_dummy(chamadas)],
                          arquitetura="reflexion", juiz=juiz, max_revisoes=1)
    resposta, _ = conversar_com_trace(agente, "Qual o frete Sedex?", "fallback")
    assert "Não consegui validar" in resposta
    assert len(chamadas) == 1 and juiz.chamadas == 2 and modelo.revisoes == 1


def test_configuracao_provedor(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o-mini")
    monkeypatch.delenv("OPENAI_JUDGE_MODEL", raising=False)
    assert nome_modelo() == "gpt-4o-mini"
    assert nome_modelo("judge") == "gpt-4o-mini"
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    assert nome_modelo() == "gemini-3.5-flash-lite"


def test_comparacao_controlada():
    """Mesmo modelo dummy falho e mesmas evidências, com e sem revisão."""
    respostas = {}
    for variante in ("react", "reflexion"):
        modelo, chamadas = ModeloDummy(errado=True), []
        agente = criar_agente(InMemorySaver(), arquitetura=variante, modelo=modelo,
                              ferramentas=[ferramenta_dummy(chamadas)], juiz=JuizDummy())
        respostas[variante] = conversar_com_trace(agente, "Qual o frete Sedex?", "caso")[0]
        assert len(chamadas) == 1
    assert respostas["react"] == "1 dia útil."
    assert respostas["reflexion"] == "O prazo oficial é 2 a 4 dias úteis."


def test_juiz_recebe_autodeclaracao_anterior(tmp_path):
    """Regressão do erro real identificado no trace RunnableSequence."""
    from langchain_core.runnables import RunnableLambda
    from agent.loja_agent import historico_usuario_para_juiz
    from agent.loja_eval import JuizFactual

    mensagens = [
        HumanMessage(content="Meu nome é Ana.", id="1"),
        AIMessage(content="Você mora em Curitiba.", id="2"),
        HumanMessage(content="Qual é meu nome? Adicione o produto.", id="3"),
        AIMessage(content="Seu nome é Ana. Produto adicionado.", id="4"),
    ]
    historico = historico_usuario_para_juiz(mensagens)
    assert historico == ["Meu nome é Ana."]
    chamadas = []

    def avaliador(entrada):
        chamadas.append(entrada)
        # Dummy verifica o caminho do contexto, não infere qualidade de um LLM real.
        sustentado = "Meu nome é Ana." in entrada[-1].text
        return VerificacaoTurno(
            afirmacoes=["Seu nome é Ana.", "Produto adicionado."],
            veredito="SUSTENTADA" if sustentado else "CONTRADITA",
            alucinacao_numerica=False, justificativa="Contexto fornecido.",
        )

    juiz = JuizFactual(avaliador=RunnableLambda(avaliador), caminho_log=str(tmp_path / "juiz.log"))
    dados = ("Qual é meu nome? Adicione o produto.", "Seu nome é Ana. Produto adicionado.", "Produto adicionado.")
    assert juiz.avaliar_turno(*dados).veredito == "CONTRADITA"
    assert juiz.avaliar_turno(*dados, contexto_usuario=historico).veredito == "SUSTENTADA"
    assert "Você mora em Curitiba." not in chamadas[-1][-1].text
    assert "NÃO comprova um fato comercial" in chamadas[-1][0].text
    assert "HISTÓRICO DE MENSAGENS DO CLIENTE" in chamadas[-1][-1].text


def test_reflexion_passa_historico_ao_juiz():
    class JuizContextual:
        def __init__(self):
            self.historicos = []

        def avaliar_turno(self, pergunta, resposta, evidencias, *, contexto_usuario=None):
            self.historicos.append(contexto_usuario)
            return VerificacaoTurno(afirmacoes=[], veredito="SUSTENTADA",
                                    alucinacao_numerica=False, justificativa="Dummy.")

    juiz = JuizContextual()
    agente = criar_agente(InMemorySaver(), arquitetura="reflexion", modelo=ModeloDummy(),
                          ferramentas=[ferramenta_dummy([])], juiz=juiz)
    conversar_com_trace(agente, "Me chamo Ana", "regressao")
    resposta, _ = conversar_com_trace(agente, "qual meu nome?", "regressao")
    assert resposta == "Me chamo Ana"
    assert juiz.historicos == [[], ["Me chamo Ana"]]
