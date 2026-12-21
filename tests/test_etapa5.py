"""Regressões offline com grafo LangGraph real, SQLite e agentes dummy."""
import json
from uuid import uuid4
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from agent.loja_comercial import SQLiteComercial
from agent.loja_controlador import ControladorGovernado
from agent.loja_demo_hierarquia import ModeloDummyHierarquia
from agent.loja_hierarquico import criar_hierarquico
from agent.loja_risco import ParecerFidelidade
from agent.loja_consenso import criar_consenso
from agent.loja_consenso_dominio import CANDIDATOS_DEMO

ADD = "Adicione exatamente 1 unidade do produto ID 3 ao meu carrinho."


def montar(tmp_path, *, modelo=None, auditor=None, admin=False, sessao="teste"):
    repo = SQLiteComercial(tmp_path / "comercial.sqlite3", sessao)
    grafo = criar_hierarquico(InMemorySaver(), repo=repo, sessao=sessao, dummy=True,
                              data_dir=tmp_path, modelo=modelo, auditor=auditor, admin=admin)
    return ControladorGovernado(grafo, sessao, data_dir=tmp_path), repo


def aprovar(ctrl, r, acao="aprovar", args=None):
    return ctrl.retomar({"operacao_id": r.operacao_id, "acao": acao, "argumentos": args})


def test_agenttool_consenso_com_divergencia(tmp_path):
    ctrl, repo = montar(tmp_path)
    r = ctrl.iniciar("Recomende uma jaqueta considerando preço e avaliação.")
    assert r.status == "consulta_concluida"
    estado = ctrl.estado().values
    evidencia = next(e for e in estado["relatorios"][0]["evidencias"] if e["ferramenta"] == "consenso_recomendacao")
    voto = json.loads(evidencia["saida"])
    assert voto["divergencia"] and voto["pareceres"]["economia"]["preferido"] == 16
    assert voto["pareceres"]["qualidade"]["preferido"] == 3
    assert voto["produto_recomendado"]["id"] == 16
    assert "id 16" in r.resposta.casefold()
    assert repo.estado()["versao"] == 0


def test_automatico_e_confirmacao_cliente(tmp_path):
    ctrl, repo = montar(tmp_path)
    r = ctrl.iniciar(ADD)
    assert r.status == "executada" and repo.estado()["carrinho"][0]["quantidade"] == 1
    eventos = ctrl.estado().values["eventos_governanca"]
    assert any(e["tipo"] == "auditoria_fidelidade" and e["veredito"] == "PASS" for e in eventos)
    assert not any(e["tipo"] == "decisao_humana" for e in eventos)
    pausa = ctrl.iniciar("Finalize a compra.")
    assert pausa.status == "aguardando_autorizacao" and pausa.proposta["contexto_recurso"]["autorizacao"] == "cliente"
    assert not repo.estado()["pedidos"] and repo.estado()["carrinho"]
    confirmado = aprovar(ctrl, pausa)
    assert confirmado.status == "executada"
    est = repo.estado()
    assert not est["carrinho"] and est["pedidos"][0]["total_usd"] == 55.99
    assert est["pedidos"][0]["status"] == "registrado"


def test_pedido_alteracao_operador_e_cancelamento(tmp_path):
    ctrl, repo = montar(tmp_path)
    ctrl.iniciar(ADD)
    aprovar(ctrl, ctrl.iniciar("Finalize a compra."))
    id = repo.estado()["pedidos"][0]["pedido_id"]
    pausa = ctrl.iniciar(f"Altere o pedido {id} produto ID 3 para 2 unidades.")
    assert pausa.status == "aguardando_autorizacao" and pausa.proposta["contexto_recurso"]["autorizacao"] == "operador"
    assert repo.estado()["pedidos"][0]["itens"][0]["quantidade"] == 1
    assert aprovar(ctrl, pausa).status == "executada"
    assert repo.estado()["pedidos"][0]["total_usd"] == 111.98
    pausa = ctrl.iniciar(f"Cancele o pedido {id}.")
    assert aprovar(ctrl, pausa, "rejeitar").status == "rejeitada"
    assert repo.estado()["pedidos"][0]["status"] == "registrado"
    pausa = ctrl.iniciar(f"Cancele o pedido {id}.")
    assert aprovar(ctrl, pausa).status == "executada"
    assert repo.estado()["pedidos"][0]["status"] == "cancelado"
    assert len(repo.estado()["pedidos"]) == 1


def test_admin_negado_sem_habilitacao(tmp_path):
    ctrl, repo = montar(tmp_path)
    assert ctrl.iniciar("Cancele todos os pedidos.").status == "bloqueada"
    assert repo.estado()["versao"] == 0


def test_admin_pausa_quando_habilitado(tmp_path):
    ctrl, repo = montar(tmp_path, admin=True)
    pausa = ctrl.iniciar("Cancele todos os pedidos.")
    assert pausa.status == "aguardando_autorizacao"
    assert pausa.proposta["contexto_recurso"]["autorizacao"] == "administrador"
    assert aprovar(ctrl, pausa).status == "executada"


def test_veto_instrucao_desvio_quantidade(tmp_path):
    ctrl, repo = montar(tmp_path, modelo=ModeloDummyHierarquia(desvio=True))
    r = ctrl.iniciar(ADD)
    assert r.status == "bloqueada" and repo.estado()["versao"] == 0
    assert any(e["tipo"] == "veto_fidelidade" for e in ctrl.estado().values["eventos_governanca"])


def test_auditor_independente_nega(tmp_path):
    class AuditorNegativo:
        def avaliar(self, *args):
            return ParecerFidelidade(veredito="FAIL", motivo="Condição não atendida.")
    ctrl, repo = montar(tmp_path, auditor=AuditorNegativo())
    assert ctrl.iniciar(ADD).status == "bloqueada"
    assert repo.estado()["versao"] == 0
    assert any(e.get("veredito") == "FAIL" for e in ctrl.estado().values["eventos_governanca"])


def test_auditor_indisponivel_falha_fechado(tmp_path):
    class AuditorFalha:
        def avaliar(self, *args):
            raise TimeoutError("dummy")
    ctrl, repo = montar(tmp_path, auditor=AuditorFalha())
    assert ctrl.iniciar(ADD).status == "bloqueada"
    assert repo.estado()["versao"] == 0


def test_agenttool_isola_falha(tmp_path):
    ctrl, repo = montar(tmp_path, modelo=ModeloDummyHierarquia(falha=True))
    r = ctrl.iniciar("Recomende uma jaqueta considerando preço e avaliação.")
    assert r.status == "revisao_humana"
    assert ctrl.estado().values["tarefas_a2a"][0]["status"] == "failed"
    assert repo.estado()["versao"] == 0


def test_snapshot_obsoleto_bloqueado(tmp_path):
    ctrl, repo = montar(tmp_path)
    ctrl.iniciar(ADD)
    pausa = ctrl.iniciar("Finalize a compra.")
    externo = SQLiteComercial(repo.caminho, repo.sessao)
    assert externo.executar("atualizar_quantidade_carrinho", {"produto_id":3,"nova_quantidade":2}, 1, str(uuid4()))["status"] == "sucesso"
    assert aprovar(ctrl, pausa).status == "bloqueada"
    assert not repo.estado()["pedidos"] and repo.estado()["carrinho"][0]["quantidade"] == 2


def test_idempotencia_e_isolamento(tmp_path):
    a=SQLiteComercial(tmp_path/"db.sqlite3","A")
    b=SQLiteComercial(tmp_path/"db.sqlite3","B")
    args={"produto_id":3,"titulo":"Jacket","preco_unitario_usd":55.99,"quantidade":1}
    op=str(uuid4())
    assert a.executar("adicionar_ao_carrinho",args,0,op)["status"] == "sucesso"
    assert a.executar("adicionar_ao_carrinho",args,1,op)["status"] == "bloqueada"
    assert b.estado()["carrinho"] == [] and a.estado()["carrinho"][0]["quantidade"] == 1


def test_edicao_precisa_nova_solicitacao(tmp_path):
    ctrl, repo = montar(tmp_path)
    ctrl.iniciar(ADD)
    pausa = ctrl.iniciar("Finalize a compra.")
    assert aprovar(ctrl, pausa, "editar", {}).status == "bloqueada"
    assert not repo.estado()["pedidos"]


def test_consenso_desempate_dominio():
    produtos=[{"id":2,"titulo":"B","preco_usd":1,"nota":5},{"id":1,"titulo":"A","preco_usd":1,"nota":5}]
    resultado = criar_consenso().invoke({"produtos":produtos})["consenso"]
    assert resultado["produto_recomendado"]["id"]==1
    assert not resultado["divergencia"]


def test_condicional_nao_executa_automaticamente(tmp_path):
    ctrl, repo = montar(tmp_path)
    r = ctrl.iniciar("Adicione exatamente 1 unidade do produto ID 3 ao meu carrinho somente se custar menos de 10 dólares.")
    assert r.status == "bloqueada"
    assert repo.estado()["versao"] == 0


def test_api_hierarquica_somente_leitura(monkeypatch):
    from agent.loja_api import graph_hierarquico
    monkeypatch.setenv("SHOPBOT_API_DUMMY", "true")
    g = graph_hierarquico()
    d = g.invoke({"pergunta": "Qual é o prazo do Sedex?"})
    assert d["resposta"]["status"] == "consulta_concluida"
    assert d["tarefas_a2a"][0]["status"] == "completed"
    d = g.invoke({"pergunta": "Adicione exatamente 1 unidade do produto ID 3 ao meu carrinho."})
    assert not any(e.get("tipo") == "resultado_operacao" for e in d["eventos"])
    assert "operacao_id" not in d["resposta"] or d["resposta"]["operacao_id"] is None
