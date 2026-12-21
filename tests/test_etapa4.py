"""Testes offline da migração vetorial, API isolada e granularidades."""
import json
from copy import deepcopy
import pytest
from langchain_core.documents import Document
from agent.loja_pgvector import SupabasePGVector, DIMENSAO, id_corpus
from agent.loja_api import criar_grafo_api
from agent.loja_demo_api import parametros_demo
from agent.loja_supervisor import criar_supervisor, distribuir_ferramentas
from agent.loja_tools import TOOLS
from agent.loja_rag import RAG_TOOLS
from experiments.avaliar_etapa4 import CASOS, avaliar_passos, avaliar_resposta, avaliar_trajetoria


class Resp:
    def __init__(self, dados=None, status_code=200):
        self.dados, self.status_code = dados, status_code

    def json(self):
        return self.dados


class SessionDummy:
    def __init__(self):
        self.chamadas = []
        self.linhas = []

    def request(self, metodo, url, **kwargs):
        self.chamadas.append((metodo, url, kwargs))
        if metodo == "POST" and "/rpc/" not in url:
            self.linhas = kwargs["json"]
            return Resp(status_code=201)
        if metodo == "GET":
            return Resp([{"chunk_id": x["chunk_id"]} for x in self.linhas])
        return Resp([{"content": x["content"], "metadata": x["metadata"], "distancia_l2": 0.1}
                     for x in self.linhas[:kwargs["json"]["match_count"]]])


class EmbeddingsDummy:
    def embed_documents(self, textos, *, output_dimensionality):
        return [[1.] * output_dimensionality for _ in textos]

    def embed_query(self, texto, *, output_dimensionality):
        return [1.] * output_dimensionality


def test_pgvector_indexacao_idempotente_consulta(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://teste.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "sb_secret_dummy")
    docs = [Document(page_content="Política", metadata={"secao": "frete"})]
    session = SessionDummy()
    store = SupabasePGVector(docs, EmbeddingsDummy(), "modelo", session=session)
    with pytest.raises(RuntimeError, match="Corpus"):
        store.total_trechos()
    assert store.indexar() == store.indexar() == 1
    assert len(session.linhas) == 1
    assert len(session.linhas[0]["embedding"]) == DIMENSAO
    assert session.linhas[0]["corpus_id"] == id_corpus(docs, "modelo")
    assert id_corpus(docs, "outro") != store.corpus
    assert store.similarity_search_with_score("frete") == [(docs[0], 0.1)]
    _, url, kwargs = session.chamadas[-1]
    assert url.endswith("/rpc/shopbot_buscar_politicas_v1")
    assert kwargs["json"]["filtro_corpus"] == store.corpus
    assert "Authorization" not in kwargs["headers"]
    assert kwargs["headers"]["apikey"] == "sb_secret_dummy"


def test_pgvector_falha_sem_vazar_chave(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://teste.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "chave-teste")
    session = SessionDummy()
    session.request = lambda *args, **kwargs: Resp(status_code=403)
    store = SupabasePGVector([Document(page_content="Teste")], EmbeddingsDummy(), "modelo", session=session)
    with pytest.raises(RuntimeError, match="HTTP 403") as exc:
        store.total_trechos()
    assert "chave-teste" not in str(exc.value)


@pytest.mark.parametrize("caso", CASOS)
def test_api_dummy_e_avaliadores(caso):
    grafo = criar_grafo_api(**parametros_demo())
    resultado = grafo.invoke(caso["inputs"], {"recursion_limit": 64})
    esperado = caso["outputs"]
    assert avaliar_resposta(resultado, esperado)["score"] == 1
    assert avaliar_passos(resultado, esperado)["score"] == 1
    assert avaliar_trajetoria(resultado, esperado)["score"] == 1
    assert resultado["resposta"]["status"] == "consulta_concluida"


def test_api_remove_capacidades_de_escrita():
    parametros = parametros_demo()
    modelo = parametros["modelo"]
    grupos = []
    original = modelo.bind_tools
    def bind(ts):
        grupos.extend(t.name for t in ts)
        return original(ts)
    modelo.bind_tools = bind
    grafo = criar_supervisor(checkpointer=False, modelo=modelo, juiz=parametros["juiz"], governado=True,
                             somente_leitura=True, ferramentas_por_especialista=distribuir_ferramentas([*TOOLS, *RAG_TOOLS]))
    assert set(grupos) == {"buscar_produtos_catalogo", "converter_preco_para_brl", "consultar_politicas_loja"}
    assert not {"autorizar", "executar_autorizada", "monitorar_operacao"} & set(grafo.get_graph().nodes)
    api = criar_grafo_api(**parametros_demo())
    resposta = api.invoke({"pergunta": "Adicione um produto ao carrinho"})
    assert not resposta["relatorios"]
    assert "somente leitura" in resposta["resposta"]["resposta"]


def test_avaliadores_rejeitam_handoff_incorreto():
    caso = CASOS[-1]
    resultado = criar_grafo_api(**parametros_demo()).invoke(caso["inputs"], {"recursion_limit": 64})
    alterado = deepcopy(resultado)
    alterado["relatorios"][1]["evidencias"][0]["argumentos"]["preco_usd"] = 500
    assert avaliar_passos(alterado, caso["outputs"])["score"] == 0.5
    alterado["tarefas_a2a"][0]["status"] = "failed"
    assert avaliar_trajetoria(alterado, caso["outputs"])["score"] == 0
    alterado["resposta"]["resposta"] = "Mens Cotton Jacket R$ 1,99"
    assert avaliar_resposta(alterado, caso["outputs"])["score"] == 0
