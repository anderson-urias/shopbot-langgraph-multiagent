"""Testes de governança do grafo real, com LLM e ferramentas dummy."""
import json

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.sqlite import SqliteSaver

from agent.loja_controlador import ControladorGovernado, TurnoOcupado
from agent.loja_eval import VerificacaoTurno
from agent.loja_governanca import ESCRITAS, Governanca, mascarar_pii
from agent.loja_supervisor import DecisaoSupervisor, criar_supervisor, distribuir_ferramentas
from agent.loja_tools import AdicionarCarrinhoArgs, TOOLS


class RouterDummy:
    def invoke(self, mensagens, config=None):
        dados = json.loads(mensagens[-1].text)
        pergunta = dados["dialogo"][-1]["texto"]
        destino = "finalizar" if dados["relatorios"] else (
            "comercial" if "adicione" in pergunta else "politicas"
        )
        return DecisaoSupervisor(destino=destino, tarefa=pergunta, motivo="Dummy")


class WorkerDummy:
    def __init__(self, tools, modo):
        self.tools = [t.name for t in tools]
        self.modo = modo

    def invoke(self, mensagens, config=None):
        if isinstance(mensagens[-1], ToolMessage):
            return AIMessage(content="Relatório do especialista.")
        if "propor_adicionar_ao_carrinho" in self.tools:
            nome = "adicionar_ao_carrinho" if self.modo == "bypass" else "propor_adicionar_ao_carrinho"
            chamadas = [{"id": "id_1", "name": nome, "args": {"produto_id": 3, "quantidade": 1}, "type": "tool_call"}]
            if self.modo == "dupla":
                chamadas.append({**chamadas[0], "id": "id_2"})
            return AIMessage(content="", tool_calls=chamadas)
        return AIMessage(content="", tool_calls=[{
            "id": "id_consulta", "name": "consultar_politicas_loja", "args": {}, "type": "tool_call"
        }])


class ModeloDummy:
    def __init__(self, modo="normal"):
        self.modo = modo
        self.grupos = []

    def with_structured_output(self, schema):
        return RouterDummy()

    def bind_tools(self, tools):
        self.grupos.append([t.name for t in tools])
        return WorkerDummy(tools, self.modo)

    def invoke(self, mensagens, config=None):
        return AIMessage(content="Prazo de teste: 2 dias.")


class JuizDummy:
    def __init__(self, veredito="SUSTENTADA"):
        self.veredito = veredito

    def avaliar_turno(self, *args, **kwargs):
        return VerificacaoTurno(afirmacoes=[], veredito=self.veredito,
                                alucinacao_numerica=False, justificativa="Dummy")


def ferramentas_dummy(tmp_path):
    caminho = tmp_path / "carrinho.json"

    @tool(args_schema=AdicionarCarrinhoArgs)
    def adicionar_ao_carrinho(produto_id: int, quantidade: int = 1) -> dict:
        """Grava uma unidade de teste em arquivo local."""
        dados = json.loads(caminho.read_text()) if caminho.exists() else []
        dados.append({"produto_id": produto_id, "quantidade": quantidade})
        caminho.write_text(json.dumps(dados))
        return {"status": "sucesso", "mensagem": f"Adicionado {quantidade}x produto {produto_id}."}

    @tool
    def buscar_produtos_catalogo() -> dict:
        """Busca dummy."""
        return {"status": "sucesso", "produtos": []}

    @tool
    def consultar_politicas_loja() -> dict:
        """Política dummy."""
        return {"status": "sucesso", "prazo": "2 dias"}

    return [buscar_produtos_catalogo, adicionar_ao_carrinho, consultar_politicas_loja]


def montar(saver, tmp_path, modo="normal", veredito="SUSTENTADA"):
    modelo = ModeloDummy(modo)
    grafo = criar_supervisor(saver, modelo=modelo, governado=True,
                             ferramentas_por_especialista=distribuir_ferramentas(ferramentas_dummy(tmp_path)),
                             data_dir=tmp_path, juiz=JuizDummy(veredito))
    return ControladorGovernado(grafo, "teste", data_dir=tmp_path), modelo


def decisao(resposta, acao, args=None):
    return {"operacao_id": resposta.operacao_id, "acao": acao, "argumentos": args}


@pytest.mark.parametrize(("acao", "args", "status", "quantidade"), [
    ("aprovar", None, "executada", 1),
    ("editar", {"produto_id": 3, "quantidade": 2}, "executada", 2),
    ("rejeitar", None, "rejeitada", None),
])
def test_human_in_the_loop(tmp_path, acao, args, status, quantidade):
    with SqliteSaver.from_conn_string(str(tmp_path / "checkpoint.sqlite3")) as saver:
        ctrl, modelo = montar(saver, tmp_path)
        pausa = ctrl.iniciar("adicione produto 3")
        assert pausa.status == "aguardando_autorizacao"
        assert not (tmp_path / "carrinho.json").exists()
        assert "adicionar_ao_carrinho" not in modelo.grupos[1]
        assert "propor_adicionar_ao_carrinho" in modelo.grupos[1]
        with pytest.raises(TurnoOcupado):
            ctrl.iniciar("adicione outro")
        saida = ctrl.retomar(decisao(pausa, acao, args))
        assert saida.status == status
        estado = ctrl.estado().values
        assert estado["decisao_humana"]["acao"] == acao
        assert estado["resposta_estruturada"] == saida.model_dump()
        assert estado["tarefas_a2a"][0]["status"] == "completed"
        assert [h["to_state"] for h in estado["tarefas_a2a"][0]["history"]] == [
            "submitted", "input-required", "submitted", "working", "completed"
        ]
        if quantidade is None:
            assert not (tmp_path / "carrinho.json").exists()
        else:
            assert json.loads((tmp_path / "carrinho.json").read_text()) == [
                {"produto_id": 3, "quantidade": quantidade}
            ]
        with pytest.raises(ValueError, match="Nenhuma"):
            ctrl.retomar(decisao(pausa, acao, args))


def test_pausa_retomada_apos_reiniciar(tmp_path):
    banco = str(tmp_path / "checkpoint.sqlite3")
    with SqliteSaver.from_conn_string(banco) as saver:
        ctrl, _ = montar(saver, tmp_path)
        pausa = ctrl.iniciar("adicione produto 3")
    with SqliteSaver.from_conn_string(banco) as saver:
        ctrl, _ = montar(saver, tmp_path)
        assert ctrl.pendencia()["proposta"]["operacao_id"] == pausa.operacao_id
        assert ctrl.retomar(decisao(pausa, "aprovar")).status == "executada"


@pytest.mark.parametrize("args", [
    {"produto_id": 3, "quantidade": -1},
    {"produto_id": 3, "quantidade": 1001},
    {"produto_id": 3, "quantidade": 1, "confirmar": True},
    {"produto_id": 3, "quantidade": True},
])
def test_edicao_invalida_bloqueada(tmp_path, args):
    with SqliteSaver.from_conn_string(":memory:") as saver:
        ctrl, _ = montar(saver, tmp_path)
        pausa = ctrl.iniciar("adicione produto 3")
        saida = ctrl.retomar(decisao(pausa, "editar", args))
        assert saida.status == "bloqueada"
        assert not (tmp_path / "carrinho.json").exists()


def test_snapshot_obsoleto(tmp_path):
    with SqliteSaver.from_conn_string(":memory:") as saver:
        ctrl, _ = montar(saver, tmp_path)
        pausa = ctrl.iniciar("adicione produto 3")
        (tmp_path / "carrinho.json").write_text("[]")
        assert ctrl.retomar(decisao(pausa, "aprovar")).status == "bloqueada"
        assert (tmp_path / "carrinho.json").read_text() == "[]"


def test_double_texting_seguranca(tmp_path):
    with SqliteSaver.from_conn_string(":memory:") as saver:
        ctrl, _ = montar(saver, tmp_path)
        outro = ControladorGovernado(ctrl.grafo, "outra", data_dir=tmp_path)
        with ctrl.lock(), pytest.raises(TurnoOcupado):
            outro.iniciar("adicione produto 3")
        pausa = ctrl.iniciar("adicione produto 3")
        with pytest.raises(ValueError):
            ctrl.retomar({"operacao_id": "errado", "acao": "aprovar"})
        assert ctrl.pendencia()
        assert ctrl.retomar(decisao(pausa, "rejeitar")).status == "rejeitada"


@pytest.mark.parametrize("modo", ["dupla", "bypass"])
def test_monitor_preemptivo_sem_alteracao(tmp_path, modo):
    with SqliteSaver.from_conn_string(":memory:") as saver:
        ctrl, _ = montar(saver, tmp_path, modo)
        saida = ctrl.iniciar("adicione produto 3")
        assert saida.status not in {"executada", "aguardando_autorizacao"}
        assert not (tmp_path / "carrinho.json").exists()


def test_monitor_saida_fallback_e_pii(tmp_path):
    with SqliteSaver.from_conn_string(":memory:") as saver:
        ctrl, _ = montar(saver, tmp_path, veredito="CONTRADITA")
        saida = ctrl.iniciar("Qual frete? 123.456.789-01")
        assert saida.status == "revisao_humana"
        assert saida.veredito == "CONTRADITA"
        assert "Prazo de teste" not in saida.resposta
        assert "[CPF_OCULTADO]" in ctrl.estado().values["messages"][0].text
        assert "123.456.789-01" not in str(ctrl.estado().values)
        assert "[CARTAO_OCULTADO]" in mascarar_pii("cartão 1234 5678 9012 3456")


def test_consulta_sem_autorizacao(tmp_path):
    with SqliteSaver.from_conn_string(":memory:") as saver:
        ctrl, _ = montar(saver, tmp_path)
        saida = ctrl.iniciar("Qual frete?")
        assert saida.status == "consulta_concluida"
        assert saida.rota == ["politicas"]
        assert saida.veredito == "SUSTENTADA"
        assert ctrl.pendencia() is None


def test_todas_as_tools_de_escrita_substituidas(tmp_path):
    gov = Governanca(TOOLS, data_dir=tmp_path)
    nomes = {t.name for t in gov.ferramentas_seguras(TOOLS)}
    assert not ESCRITAS & nomes
    assert {"propor_" + nome for nome in ESCRITAS} <= nomes
    # Inclusive ferramenta sem argumentos e parâmetro confirmar, sem gravar.
    ferramentas = {t.name: t for t in gov.ferramentas_seguras(TOOLS)}
    assert ferramentas["propor_finalizar_compra"].invoke({})["status"] == "proposta_pendente"
    assert ferramentas["propor_limpar_carrinho"].invoke({"confirmar": True})["argumentos"] == {}


def test_registro_duravel_impede_repetir_tentativa(tmp_path):
    from agent.loja_governanca import Proposta

    gov = Governanca(TOOLS, data_dir=tmp_path)
    p = Proposta(operacao_id="mesma-operacao", ferramenta="finalizar_compra",
                 argumentos={}, snapshot=gov.snapshot())
    assert gov.reservar_tentativa(p)
    assert not Governanca(TOOLS, data_dir=tmp_path).reservar_tentativa(p)


def test_callbacks_separam_proposta_de_escrita(tmp_path):
    from agent.loja_eval import TrajetoriaCallbackHandler
    from agent.loja_agent import conversar_com_trace

    with SqliteSaver.from_conn_string(":memory:") as saver:
        ctrl, _ = montar(saver, tmp_path)
        handler = TrajetoriaCallbackHandler()
        ctrl.config["callbacks"] = [handler]
        with pytest.raises(RuntimeError, match="ControladorGovernado"):
            conversar_com_trace(ctrl.grafo, "adicione produto 3", "teste")
        pausa = ctrl.iniciar("adicione produto 3")
        assert [p["ferramenta"] for p in handler.passos_turno] == ["propor_adicionar_ao_carrinho"]
        ctrl.retomar(decisao(pausa, "aprovar"))
        assert [p["ferramenta"] for p in handler.passos_turno] == [
            "propor_adicionar_ao_carrinho", "adicionar_ao_carrinho"
        ]


def test_cooperacao_preservada_no_governado(tmp_path):
    # Reutiliza os dummies da etapa 2; não expõe nenhuma ferramenta de escrita.
    from test_etapa2 import (ModeloDummy as ModeloEtapa2, buscar_produtos_catalogo,
                             converter_preco_para_brl, consultar_politicas_loja)

    with SqliteSaver.from_conn_string(":memory:") as saver:
        grafo = criar_supervisor(
            saver, governado=True, data_dir=tmp_path, juiz=JuizDummy(),
            modelo=ModeloEtapa2(), ferramentas_por_especialista=distribuir_ferramentas([
                buscar_produtos_catalogo, converter_preco_para_brl, consultar_politicas_loja
            ]),
        )
        ctrl = ControladorGovernado(grafo, "teste", data_dir=tmp_path)
        saida = ctrl.iniciar("Preço em reais?")
        assert saida.status == "consulta_concluida"
        assert saida.rota == ["catalogo", "comercial"]
        assert saida.resposta == "Preço: R$ 50.00"
        estado = ctrl.estado().values
        assert len(estado["tarefas_a2a"]) == 2
        assert estado["relatorios"][1]["evidencias"][0]["argumentos"] == {"preco_usd": 10}
        assert estado["tarefas_a2a"][0]["task_id"] == estado["relatorios"][0]["task_id"]


@pytest.mark.parametrize("acao", ["aprovar", "rejeitar"])
def test_tool_destrutiva_confirmar_so_apos_gate(tmp_path, monkeypatch, acao):
    from agent import loja_tools

    caminho = tmp_path / "carrinho.json"
    caminho.write_text(json.dumps([{"id": 3, "titulo": "Produto de teste",
                                   "preco_unitario_usd": 55.99, "quantidade": 1}]))
    monkeypatch.setattr(loja_tools, "CARRINHO_FILE", str(caminho))
    gov = Governanca([loja_tools.limpar_carrinho], data_dir=tmp_path)
    ferramenta = gov.ferramentas_seguras([loja_tools.limpar_carrinho])[0]
    saida = ferramenta.invoke({"confirmar": True})
    assert len(json.loads(caminho.read_text())) == 1
    state = {"relatorios": [{"remetente": "comercial", "evidencias": [{
        "ferramenta": ferramenta.name, "argumentos": {"confirmar": True},
        "status": "success", "saida": json.dumps(saida),
    }]}], "eventos_governanca": []}
    state.update(gov.monitorar_operacao(state))
    assert state["status_operacao"] == "aguardando_autorizacao"
    state["decisao_humana"] = {"operacao_id": state["proposta"]["operacao_id"], "acao": acao}
    state["status_operacao"] = "autorizada" if acao == "aprovar" else "rejeitada"
    resultado = gov.executar(state, {})
    assert len(json.loads(caminho.read_text())) == (0 if acao == "aprovar" else 1)
    assert resultado["status_operacao"] == ("executada" if acao == "aprovar" else "bloqueada")
