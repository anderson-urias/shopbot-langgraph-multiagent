"""Subetapa 5.1: fronteiras de modo, papel, checkpoint e widgets.
Os testes deste módulo não usam credenciais nem serviços externos.
"""
import pytest
from agent.loja_web import abrir_sessao_web, decidir, resumo_checkpoint
from agent.loja_demo_local import consultar_politicas_loja
from agent.loja_tools import buscar_produtos_catalogo, converter_preco_para_brl
from agent.loja_comercial import produto_real
from agent.loja_demo_hierarquia import parametros_dummy

ADD = "Adicione exatamente 1 unidade do produto ID 3 ao meu carrinho."


@pytest.fixture
def api_publica_teste(monkeypatch):
    """Respostas HTTP de teste; as ferramentas reais são executadas sem rede."""
    import requests
    from agent import loja_tools

    produtos = [
        (3, "Mens Cotton Jacket", 55.99, "men's clothing", 4.7),
        (4, "Mens Casual Slim Fit", 15.99, "men's clothing", 2.1),
        (15, "BIYLACLESEN Women's 3-in-1 Snowboard Jacket Winter Coats", 56.99, "women's clothing", 2.6),
        (16, "Lock and Love Women's Removable Hooded Faux Leather Moto Biker Jacket", 29.95, "women's clothing", 2.9),
        (17, "Rain Jacket Women Windbreaker Striped Climbing Raincoats", 39.99, "women's clothing", 3.8),
    ]
    dados = [{"id": id, "title": titulo, "description": titulo,
              "price": preco, "category": categoria, "rating": {"rate": nota}}
             for id, titulo, preco, categoria, nota in produtos]
    chamadas = []

    class Resposta:
        def __init__(self, dados):
            self.dados = dados

        def raise_for_status(self):
            pass

        def json(self):
            return self.dados

    def get(url, *, timeout):
        chamadas.append(url)
        if url == loja_tools.API_URL:
            return Resposta(dados)
        if url.startswith(loja_tools.API_URL + "/"):
            return Resposta(next(p for p in dados if url.endswith("/" + str(p["id"]))))
        if url == loja_tools.CAMBIO_URL:
            return Resposta({"rates": {"BRL": 5.42}})
        raise AssertionError(f"URL inesperada no teste: {url}")

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(loja_tools, "_cache_cambio", {"taxa": None, "ts": 0.0})
    return chamadas


@pytest.fixture
def modelo_teste(monkeypatch, tmp_path, api_publica_teste):
    """Substituição dos modelos e serviços externos no ambiente de testes."""
    import agent.loja_web as web
    from agent.loja_hierarquico import criar_hierarquico
    from agent.loja_comercial import SQLiteComercial

    monkeypatch.setattr(web, "BASE", tmp_path)
    monkeypatch.setattr(web, "chave_configurada", lambda: True)
    monkeypatch.setattr(web, "criar_repositorio", lambda sessao, data_dir:
                        SQLiteComercial(data_dir / "teste_real.sqlite3", sessao))

    def factory(*args, **kwargs):
        d = parametros_dummy()
        kwargs.update(modelo=d["modelo"], auditor=d["auditor"], juiz=d["juiz"])
        return criar_hierarquico(*args, **kwargs)

    monkeypatch.setattr(web, "criar_hierarquico", factory)
    return web


def test_catalogo_e_cambio_usam_apis_publicas(api_publica_teste):
    from agent.loja_tools import API_URL, CAMBIO_URL

    r = buscar_produtos_catalogo.invoke({"termo_ou_categoria": "jacket"})
    assert len(r["produtos"]) == 4 and r["status"] == "sucesso"
    r = buscar_produtos_catalogo.invoke({"termo_ou_categoria": "Mens Casual Slim Fit"})
    assert r["produtos"][0]["id"] == 4
    assert r["produtos"][0]["nota"] == 2.1
    assert produto_real(4)["preco_unitario_usd"] == r["produtos"][0]["preco_usd"]
    assert produto_real(3)["preco_unitario_usd"] == 55.99
    r = buscar_produtos_catalogo.invoke({"termo_ou_categoria": "women's clothing"})
    assert {p["id"] for p in r["produtos"]} == {15, 16, 17}
    assert buscar_produtos_catalogo.invoke({"termo_ou_categoria": "television"})["status"] == "vazio"
    r = converter_preco_para_brl.invoke({"preco_usd": 100})
    assert r["taxa_cambio"] == 5.42 and r["preco_brl"] == 542.0
    assert {API_URL, API_URL + "/4", API_URL + "/3", CAMBIO_URL} <= set(api_publica_teste)


def test_falha_das_apis_nao_inventa_dados(monkeypatch, api_publica_teste):
    import requests

    def indisponivel(*args, **kwargs):
        raise requests.Timeout("timeout de teste")

    monkeypatch.setattr(requests, "get", indisponivel)
    assert buscar_produtos_catalogo.invoke({"termo_ou_categoria": ""})["status"] == "erro"
    assert converter_preco_para_brl.invoke({"preco_usd": 10})["status"] == "erro"
    with pytest.raises(requests.Timeout):
        produto_real(4)


def test_recuperacao_local_da_politica_real():
    r = consultar_politicas_loja.invoke({"pergunta": "Qual é o prazo do Sedex?"})
    assert r["status"] == "sucesso" and any("2 a 4 dias úteis" in t["conteudo"] for t in r["trechos"])
    r = consultar_politicas_loja.invoke({"pergunta": "Vocês vendem tênis?"})
    assert any("calçados" in t["conteudo"] for t in r["trechos"])
    assert consultar_politicas_loja.invoke({"pergunta": "Qual é a capital da França?"})["status"] == "sem_cobertura"


def test_checkpoint_papel_e_reabertura(tmp_path, modelo_teste):
    with abrir_sessao_web("demonstracao", base_dir=tmp_path, sessao_base="teste") as (ctrl, repo):
        assert ctrl.iniciar(ADD).status == "executada"
        pausa = ctrl.iniciar("Finalize a compra.")
        assert pausa.status == "aguardando_autorizacao"
        antes = repo.estado()
        with pytest.raises(ValueError, match="papel"):
            decidir(ctrl, "operador", pausa.proposta, "aprovar")
        assert repo.estado() == antes
    # Nova conexão SQLite em uma reexecução Streamlit. Mesma sessão e operação.
    with abrir_sessao_web("demonstracao", base_dir=tmp_path, sessao_base="teste") as (ctrl, repo):
        _, pendencia, _ = resumo_checkpoint(ctrl)
        assert pendencia["proposta"]["operacao_id"] == pausa.operacao_id
        assert decidir(ctrl, "cliente", pendencia["proposta"], "aprovar").status == "executada"
        pid = repo.estado()["pedidos"][0]["pedido_id"]
        p = ctrl.iniciar(f"Altere o pedido {pid} produto ID 3 para 2 unidades.")
        assert p.status == "aguardando_autorizacao"
        with pytest.raises(ValueError, match="papel"):
            decidir(ctrl, "cliente", p.proposta, "aprovar")
        assert repo.estado()["pedidos"][0]["total_usd"] == 55.99
        assert decidir(ctrl, "operador", p.proposta, "aprovar").status == "executada"
        assert repo.estado()["pedidos"][0]["total_usd"] == 111.98
        with pytest.raises(ValueError, match="Nenhuma autorização"):
            decidir(ctrl, "operador", p.proposta, "aprovar")
        p = ctrl.iniciar(f"Cancele o pedido {pid}.")
        assert decidir(ctrl, "operador", p.proposta, "rejeitar").status == "rejeitada"
        assert repo.estado()["pedidos"][0]["status"] == "registrado"


def test_modo_demonstracao_injeta_apis_publicas_sem_ativar_dummy(monkeypatch, tmp_path, api_publica_teste):
    import agent.loja_web as web
    from agent.loja_hierarquico import criar_hierarquico
    chamadas = []
    monkeypatch.setattr(web, "chave_configurada", lambda: True)

    def factory_test(*args, **kwargs):
        chamadas.append(kwargs.copy())
        # Stub exclusivamente no teste, para exercitar o grafo sem a chave do aluno.
        d = parametros_dummy()
        kwargs.update(modelo=d["modelo"], auditor=d["auditor"], juiz=d["juiz"])
        return criar_hierarquico(*args, **kwargs)

    monkeypatch.setattr(web, "criar_hierarquico", factory_test)
    with abrir_sessao_web("demonstracao", base_dir=tmp_path, sessao_base="teste") as (ctrl, repo):
        assert repo.sessao == "web_demonstracao_teste"
        assert not chamadas[-1]["dummy"]
        assert chamadas[-1]["ferramentas_rede"] == [
            buscar_produtos_catalogo, converter_preco_para_brl, consultar_politicas_loja]
        assert chamadas[-1]["obter_produto"] == produto_real
        assert ctrl.iniciar("Adicione exatamente 1 unidade do produto ID 4 ao meu carrinho.").status == "executada"
        assert repo.estado()["versao"] == 1
        assert repo.estado()["carrinho"][0]["id"] == 4
        assert repo.estado()["carrinho"][0]["preco_unitario_usd"] == 15.99
        from agent.loja_tools import API_URL
        assert API_URL + "/4" in api_publica_teste
    with abrir_sessao_web("demonstracao", base_dir=tmp_path, sessao_base="outra") as (ctrl, repo):
        assert repo.sessao == "web_demonstracao_outra"
        assert repo.estado()["versao"] == 0
    with pytest.raises(ValueError, match="Modo inválido"):
        with abrir_sessao_web("dummy", base_dir=tmp_path):
            pass


def test_ui_streamlit_fluxo_cliente_e_operador(monkeypatch, tmp_path, modelo_teste):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    from pathlib import Path
    from agent.loja_web import chave_web
    from agent.loja_web_execucao import EXECUTOR
    import time
    monkeypatch.setenv("SHOPBOT_WEB_SESSION", "teste_ui")
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=20)
    at.run()
    assert not at.exception and not at.error, at.error
    assert "ShopBot" in at.title[0].value
    assert at.selectbox[0].options == ["Real · serviços configurados", "Demonstração · LLM real"]
    at.selectbox[0].set_value("Demonstração · LLM real").run()
    chave = chave_web("demonstracao")

    def concluir():
        limite = time.monotonic() + 15
        while (t := EXECUTOR.consultar(chave)) and t.ativo and time.monotonic() < limite:
            time.sleep(0.02)
        assert t and not t.ativo and not t.erro, t
        at.run()
        assert not at.exception and not at.error, at.error

    def enviar(texto):
        at.chat_input[0].set_value(texto).run()
        concluir()

    def botao(nome):
        return next((b for b in at.button if b.label == nome), None)

    enviar("Recomende uma jaqueta considerando preço e avaliação.")
    assert any("ID 16" in m.value for m in at.markdown)
    enviar(ADD)
    assert any(m.value == "US$ 55,99" for m in at.metric)
    assert any("Prefere continuar comprando ou finalizar a compra?" in m.value for m in at.markdown)
    enviar("Finalize a compra.")
    assert any("Resumo da compra" in h.value for h in at.subheader)
    assert any("Subtotal dos itens: US$ 55,99" in m.value for m in at.markdown)
    assert botao("Confirmar compra") is not None
    assert botao("Continuar comprando") is not None
    # Administrador não pode aprovar o fechamento, reservado ao cliente.
    at.radio[0].set_value("Administração").run()
    assert botao("Confirmar compra") is None and not at.chat_input
    assert not any(h.value == "Carrinho" for h in at.subheader)
    at.radio[0].set_value("Cliente").run()
    botao("Continuar comprando").click().run()
    concluir()
    assert not at.chat_input[0].disabled
    with abrir_sessao_web("demonstracao", base_dir=tmp_path, sessao_base="teste_ui") as (_, repo):
        assert repo.estado()["carrinho"][0]["quantidade"] == 1
        assert not repo.estado()["pedidos"]
    enviar("Limpe o carrinho.")
    assert botao("Esvaziar carrinho") and botao("Manter meus itens")
    botao("Manter meus itens").click().run()
    concluir()
    enviar("Finalize a compra.")
    botao("Confirmar compra").click().run()
    concluir()
    assert not at.exception and not at.error, at.error
    with abrir_sessao_web("demonstracao", base_dir=tmp_path, sessao_base="teste_ui") as (_, repo):
        pedido = repo.estado()["pedidos"][0]["pedido_id"]
    enviar(f"Altere o pedido {pedido} produto ID 3 para 2 unidades.")
    assert botao("Autorizar alteração") is None and at.chat_input[0].disabled
    at.radio[0].set_value("Administração").run()
    assert botao("Autorizar alteração") is not None and not botao("Autorizar alteração").disabled
    assert botao("Recusar alteração") is not None and not at.chat_input
    assert any("Mens Cotton Jacket" in m.value for m in at.markdown)
    assert any("Após aprovação" in d.value.columns and "US$ 111,98" in d.value["Após aprovação"].tolist()
               for d in at.dataframe)
    assert any("Auditoria de fidelidade" in m.value for m in at.success)
    botao("Autorizar alteração").click().run()
    concluir()
    assert not at.exception and not at.error, at.error
    with abrir_sessao_web("demonstracao", base_dir=tmp_path, sessao_base="teste_ui") as (_, repo):
        assert repo.estado()["pedidos"][0]["total_usd"] == 111.98
    at.radio[0].set_value("Cliente").run()
    enviar(f"Cancele o pedido {pedido}.")
    assert botao("Autorizar cancelamento") is None
    at.radio[0].set_value("Administração").run()
    assert botao("Autorizar cancelamento") and not botao("Autorizar cancelamento").disabled
    assert any(m.label == "Após aprovação" and m.value == "Cancelado" for m in at.metric)
    assert any("Total registrado: US$ 111,98" in m.value for m in at.markdown)
    botao("Recusar cancelamento").click().run()
    concluir()
    assert not at.exception and not at.error, at.error
    with abrir_sessao_web("demonstracao", base_dir=tmp_path, sessao_base="teste_ui") as (_, repo):
        assert repo.estado()["pedidos"][0]["status"] == "registrado"
    at.radio[0].set_value("Cliente").run()
    enviar(f"Cancele o pedido {pedido}.")
    at.radio[0].set_value("Administração").run()
    botao("Autorizar cancelamento").click().run()
    concluir()
    assert any(m.label == "Pedidos cancelados" and m.value == "1" for m in at.metric)


def test_real_preserva_dependencias_configuradas_e_sem_chave_falha(monkeypatch, tmp_path):
    import agent.loja_web as web
    from agent.loja_comercial import SQLiteComercial
    from agent.loja_hierarquico import criar_hierarquico
    chamadas = []
    monkeypatch.setattr(web, "chave_configurada", lambda: False)
    for modo in ("real", "demonstracao"):
        with pytest.raises(ValueError, match="chave"):
            with abrir_sessao_web(modo, base_dir=tmp_path):
                pass
    monkeypatch.setattr(web, "chave_configurada", lambda: True)
    # Stub do banco remoto e do provedor apenas neste teste.
    monkeypatch.setattr(web, "criar_repositorio", lambda sessao, data_dir:
                        SQLiteComercial(data_dir/"teste_real.sqlite3", sessao))
    def factory_test(*args, **kwargs):
        chamadas.append(kwargs.copy())
        d = parametros_dummy()
        kwargs.update(modelo=d["modelo"], auditor=d["auditor"], juiz=d["juiz"],
                      ferramentas_rede=d["ferramentas_rede"], obter_produto=d["obter_produto"])
        return criar_hierarquico(*args, **kwargs)
    monkeypatch.setattr(web, "criar_hierarquico", factory_test)
    with abrir_sessao_web("real", base_dir=tmp_path, sessao_base="teste") as (ctrl, repo):
        assert repo.sessao == "web_real_teste" and not chamadas[-1]["dummy"]
        assert "ferramentas_rede" not in chamadas[-1]
        assert "obter_produto" not in chamadas[-1]
        assert ctrl.iniciar(ADD).status == "executada"


def test_continuidade_comercial_e_totais_confirmados(tmp_path, modelo_teste):
    with abrir_sessao_web("demonstracao", base_dir=tmp_path, sessao_base="venda") as (ctrl, repo):
        r = ctrl.iniciar(ADD)
        assert r.status == "executada"
        assert "1 unidade" in r.resposta and "Mens Cotton Jacket" in r.resposta
        assert "Preço unitário: US$ 55,99" in r.resposta
        assert "Subtotal do carrinho: US$ 55,99" in r.resposta
        assert "finalizar a compra?" in r.resposta
        assert r.resposta == ctrl.estado().values["messages"][-1].text
        r = ctrl.iniciar(ADD)
        assert "1 unidade" in r.resposta and "US$ 111,98" in r.resposta
        assert repo.estado()["carrinho"][0]["quantidade"] == 2
        pausa = ctrl.iniciar("Finalize a compra.")
        assert "confirme o registro" in pausa.resposta
        assert pausa.proposta["contexto_recurso"]["registros"][0]["subtotal_usd"] == 111.98
        assert not repo.estado()["pedidos"]
        nos = []
        r = decidir(ctrl, "cliente", pausa.proposta, "aprovar", lambda no, dados: nos.append(no))
        pedido = repo.estado()["pedidos"][0]
        assert pedido["pedido_id"] in r.resposta and "US$ 111,98" in r.resposta
        assert "Nenhum pagamento real" in r.resposta
        assert nos == ["autorizar", "executar_autorizada", "concluir_operacao"]
        assert r.resposta == ctrl.estado().values["messages"][-1].text
        p = ctrl.iniciar(f"Altere o pedido {pedido['pedido_id']} produto ID 3 para 3 unidades.")
        assert "operador na área administrativa" in p.resposta
        assert repo.estado()["pedidos"][0]["total_usd"] == 111.98
        r = decidir(ctrl, "operador", p.proposta, "aprovar")
        assert "US$ 167,97" in r.resposta and "aprovação do operador" in r.resposta
        p = ctrl.iniciar(f"Cancele o pedido {pedido['pedido_id']}.")
        antes = repo.estado()
        r = decidir(ctrl, "operador", p.proposta, "rejeitar")
        assert r.status == "rejeitada" and "permanece inalterado" in r.resposta
        assert repo.estado() == antes


def test_continuidade_nao_oferece_checkout_com_carrinho_vazio(tmp_path, modelo_teste):
    with abrir_sessao_web("demonstracao", base_dir=tmp_path, sessao_base="vazio") as (ctrl, repo):
        ctrl.iniciar(ADD)
        r = ctrl.iniciar("Atualize o produto ID 3 para 0 unidades.")
        assert r.status == "executada" and not repo.estado()["carrinho"]
        assert "carrinho está vazio" in r.resposta and "finalizar" not in r.resposta
        ctrl.iniciar(ADD)
        p = ctrl.iniciar("Finalize a compra.")
        r = decidir(ctrl, "cliente", p.proposta, "rejeitar")
        assert "Você não confirmou" in r.resposta
        assert repo.estado()["carrinho"] and not repo.estado()["pedidos"]


def test_formatacao_sem_evidencia_nao_inventa_valores():
    from agent.loja_atendimento import mensagem_executada, subtotal_carrinho
    state = {
        "proposta": {"ferramenta": "adicionar_ao_carrinho", "operacao_id": "x"},
        "resultado_operacao": {"status": "sucesso", "mensagem": "Adicionado."},
        "eventos_governanca": [{"tipo": "resultado_operacao", "status": "executada",
                               "operacao_id": "x", "ferramenta": "adicionar_ao_carrinho",
                               "argumentos": {"produto_id": 3, "quantidade": 1}}],
    }
    assert mensagem_executada(state) == "Adicionado."
    assert subtotal_carrinho([{"subtotal_usd": 0.1}, {"subtotal_usd": 0.2}]) == "US$ 0,30"


def test_ui_exibe_mensagem_durante_worker_e_recusa_envio_duplicado(monkeypatch, tmp_path, modelo_teste):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    from pathlib import Path
    from threading import Event
    from time import monotonic, sleep
    from agent.loja_web import chave_web
    from agent.loja_web_execucao import EXECUTOR
    from agent.loja_controlador import ControladorGovernado, TurnoOcupado

    monkeypatch.setenv("SHOPBOT_WEB_SESSION", "teste_lento")
    chegou, liberar = Event(), Event()
    original = ControladorGovernado.iniciar

    def iniciar_lento(self, mensagem, progresso=None):
        def feedback(no, dados):
            if progresso:
                progresso(no, dados)
            if no == "preparar":
                chegou.set()
                if not liberar.wait(15):
                    raise TimeoutError("Teste não liberou o worker.")
        return original(self, mensagem, feedback)

    monkeypatch.setattr(ControladorGovernado, "iniciar", iniciar_lento)
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=10)
    at.run()
    at.selectbox[0].set_value("Demonstração · LLM real").run()
    chave = chave_web("demonstracao")
    try:
        # O grafo fica deliberadamente suspenso com seu lock em outro thread.
        at.chat_input[0].set_value(ADD).run()
        assert chegou.wait(5)
        at.run()
        t = EXECUTOR.consultar(chave)
        assert t.ativo
        assert not at.exception and not at.error
        assert at.chat_input[0].disabled
        assert sum(m.value == ADD for m in at.markdown) == 1
        assert any("Solicitação recebida" in m.value for m in at.markdown)
        with pytest.raises(TurnoOcupado, match="turno em execução"):
            EXECUTOR.iniciar(chave, t.antes, observado=t.id, mensagem=ADD)
        # O estado anterior é mantido enquanto o grafo está suspenso.
        assert any(m.value == "US$ 0,00" for m in at.metric)
    finally:
        liberar.set()
        limite = monotonic() + 10
        while (t := EXECUTOR.consultar(chave)) and t.ativo and monotonic() < limite:
            sleep(0.02)
    assert t and not t.ativo and not t.erro, t
    at.run()
    assert not at.exception and not at.error
    assert not at.chat_input[0].disabled
    assert sum(m.value == ADD for m in at.markdown) == 1
    assert any("Prefere continuar comprando" in m.value for m in at.markdown)
    assert any(m.value == "US$ 55,99" for m in at.metric)
    # Uma aba que conservou a visão anterior não dispara novamente o turno.
    with pytest.raises(TurnoOcupado, match="sessão foi atualizada"):
        EXECUTOR.iniciar(chave, t.antes, observado=None, mensagem=ADD)


def test_worker_falha_na_atualizacao_nao_repete_escrita(monkeypatch, tmp_path, modelo_teste):
    from time import monotonic, sleep
    from agent.loja_web import chave_web, ler_visao
    import agent.loja_web_execucao as execucao

    chave = chave_web("demonstracao", sessao_base="falha_snapshot")
    antes = ler_visao(chave)
    executor = execucao.ExecutorWeb()

    def indisponivel(*args):
        raise RuntimeError("falha de leitura após commit")

    monkeypatch.setattr(execucao, "capturar_visao", indisponivel)
    executor.iniciar(chave, antes, mensagem=ADD)
    limite = monotonic() + 10
    while (t := executor.consultar(chave)) and t.ativo and monotonic() < limite:
        sleep(0.02)
    assert t and not t.ativo and t.depois is None and "Atualizar dados" in t.erro
    # A confirmação ocorreu uma vez. Uma leitura manual recupera o estado.
    depois = ler_visao(chave)
    assert depois.comercial["versao"] == 1
    assert depois.comercial["carrinho"][0]["quantidade"] == 1


def test_previa_pedido_sem_mutacao_e_sem_dados_de_versao_diferente():
    from copy import deepcopy
    from agent.loja_apresentacao import resumo_pedido_proposto, parecer_proposta, historico_legivel

    item_a = {"id": 3, "titulo": "Jaqueta", "quantidade": 1,
              "preco_unitario_usd": 55.99, "subtotal_usd": 55.99}
    item_b = {"id": 16, "titulo": "Outra jaqueta", "quantidade": 2,
              "preco_unitario_usd": 29.95, "subtotal_usd": 59.90}
    pedido = {"pedido_id": "PED-X", "status": "registrado",
              "itens": [item_a, item_b], "total_usd": 115.89}
    comercial = {"versao": 2, "pedidos": [pedido], "carrinho": []}
    p = {"operacao_id": "op", "ferramenta": "atualizar_pedido", "snapshot": "2",
         "argumentos": {"pedido_id": "PED-X", "produto_id": 3, "nova_quantidade": 2},
         "contexto_recurso": {"versao": 2, "registros": [pedido], "truncado": False}}
    antes = deepcopy((p, comercial))
    r = resumo_pedido_proposto(p, comercial)
    assert r["comparacao"][-1] == {"Informação": "Total dos itens do pedido",
                                  "Atual": "US$ 115,89", "Após aprovação": "US$ 171,88"}
    assert (p, comercial) == antes
    p["argumentos"]["nova_quantidade"] = 0
    r = resumo_pedido_proposto(p, comercial)
    assert r["comparacao"][-1]["Após aprovação"] == "US$ 59,90"
    p["contexto_recurso"].update(registros=[], truncado=True)
    assert resumo_pedido_proposto(p, comercial)["pedido"]["pedido_id"] == "PED-X"
    assert resumo_pedido_proposto(p, {**comercial, "versao": 3}) is None
    p["argumentos"]["produto_id"] = 999
    assert resumo_pedido_proposto(p, comercial) is None
    p["ferramenta"] = "excluir_pedido"
    assert resumo_pedido_proposto(p, comercial)["total_atual"] == "US$ 115,89"
    eventos = [{"tipo": "auditoria_fidelidade", "operacao_id": "outra", "veredito": "PASS"}]
    assert parecer_proposta(p, eventos) is None
    eventos.append({"tipo": "auditoria_fidelidade", "operacao_id": "op", "veredito": "FAIL"})
    assert parecer_proposta(p, eventos)["veredito"] == "FAIL"
    assert historico_legivel(eventos)[-1]["Resultado"] == "Reprovada"
