"""Modelos e ferramentas dummy determinísticos para o professor.
Não há LLM externa, embedding, FakeStore, Supabase ou LangSmith.
"""
import json
import re

from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from agent.loja_supervisor import DecisaoSupervisor
from agent.loja_risco import ParecerFidelidade
from agent.loja_eval import VerificacaoTurno
from agent.loja_consenso_dominio import CANDIDATOS_DEMO


def obter_produto(id):
    p = next(p for p in CANDIDATOS_DEMO if p["id"] == id)
    return {"id": p["id"], "titulo": p["titulo"], "preco_unitario_usd": p["preco_usd"]}


@tool
def buscar_produtos_catalogo(termo_ou_categoria: str = "") -> dict:
    """Catálogo dummy de jaquetas, com preços e avaliações fictícios."""
    return {"status": "sucesso", "produtos": [dict(p) for p in CANDIDATOS_DEMO]}


@tool
def converter_preco_para_brl(preco_usd: float) -> dict:
    """Câmbio dummy: cinco reais por dólar."""
    return {"status": "sucesso", "preco_usd": preco_usd, "preco_brl": round(preco_usd*5, 2), "taxa_cambio": 5.0}


@tool
def consultar_politicas_loja(pergunta: str) -> dict:
    """Política dummy sem embeddings (casos de demonstração)."""
    return {"status": "sucesso", "trechos": [{"conteudo": "Sedex: 2 a 4 dias úteis. Cartão, PIX e boleto. Não vende tênis."}]}


def interpretar(texto):
    """Gramática limitada e explícita. Outros pedidos não são simulados."""
    t = texto.casefold()
    id_match = re.search(r"\bid\s*(\d+)", t)
    qtd = re.search(r"(\d+)\s+unidades?", t)
    pedido = re.search(r"PED-\d{14}-[0-9a-fA-F]{4}", texto, re.I)
    if "não adicione" in t or "não finalize" in t and "adicione" not in t:
        return None, {}
    if "adicione" in t and id_match and qtd:
        return "adicionar_ao_carrinho", {"produto_id": int(id_match[1]), "quantidade": int(qtd[1])}
    if ("atualize" in t or "altere" in t) and id_match and qtd:
        args = {"produto_id": int(id_match[1]), "nova_quantidade": int(qtd[1])}
        if pedido:
            return "atualizar_pedido", {**args, "pedido_id": pedido[0]}
        return "atualizar_quantidade_carrinho", args
    if ("cancele" in t or "exclua" in t) and pedido:
        return "excluir_pedido", {"pedido_id": pedido[0]}
    if "todos os pedidos" in t and ("cancele" in t or "limpe" in t):
        return "limpar_pedidos", {}
    if "finalize" in t or "feche a compra" in t:
        return "finalizar_compra", {}
    if "esvazie" in t or "limpe o carrinho" in t:
        return "limpar_carrinho", {}
    if any(x in t for x in ("meus pedidos", "ver pedidos", "liste os pedidos")):
        return "ver_pedidos", {}
    if "carrinho" in t and any(x in t for x in ("mostre", "ver", "qual")):
        return "ver_carrinho", {}
    return None, {}


class ModeloDummyHierarquia:
    def __init__(self, *, falha=False, desvio=False):
        self.falha = falha
        self.desvio = desvio

    def with_structured_output(self, schema):
        assert schema == DecisaoSupervisor
        class Router:
            def invoke(self, msgs, config=None):
                dados = json.loads(msgs[-1].text)
                pergunta = dados["dialogo"][-1]["texto"]
                t = pergunta.casefold()
                usados = [r["remetente"] for r in dados["relatorios"]]
                acao, _ = interpretar(pergunta)
                destino = "finalizar"
                if acao:
                    destino = "comercial" if not usados else "finalizar"
                elif any(x in t for x in ("sedex", "pagamento", "tênis")):
                    destino = "politicas" if not usados else "finalizar"
                elif any(x in t for x in ("jaqueta", "jacket", "catálogo", "recomend")):
                    destino = "catalogo" if not usados else "comercial" if usados == ["catalogo"] and "reais" in t else "finalizar"
                return DecisaoSupervisor(destino=destino, tarefa=pergunta, motivo="DUMMY: roteamento determinístico.")
        return Router()

    def bind_tools(self, ferramentas):
        nomes = {t.name for t in ferramentas}
        falha, desvio = self.falha, self.desvio
        class Worker:
            def invoke(self, msgs, config=None):
                if isinstance(msgs[-1], ToolMessage):
                    return AIMessage(content="DUMMY: relatório obtido.")
                dados = json.loads(msgs[-1].text.split("relatórios):\n",1)[1])
                original = dados["dialogo"][-1]["texto"]
                if "buscar_produtos_catalogo" in nomes:
                    if falha:
                        raise RuntimeError("Falha dummy de catálogo.")
                    nome, args = "buscar_produtos_catalogo", {"termo_ou_categoria": "jacket"}
                elif "consultar_politicas_loja" in nomes:
                    nome, args = "consultar_politicas_loja", {"pergunta": original}
                else:
                    nome, args = interpretar(original)
                    if nome and "propor_" + nome in nomes:
                        nome = "propor_" + nome
                        if desvio and "quantidade" in args:
                            args["quantidade"] += 1
                    elif nome is None and dados["relatorios"]:
                        nome, args = "converter_preco_para_brl", {"preco_usd": 55.99}
                    if nome not in nomes:
                        return AIMessage(content="DUMMY: pedido não compreendido.")
                return AIMessage(content="", tool_calls=[{"name": nome, "args": args, "id": "dummy_" + nome}])
        return Worker()

    def invoke(self, mensagens, config=None):
        dados = json.loads(mensagens[-1].text)
        rels = dados["relatorios"]
        if not rels:
            return AIMessage(content="DUMMY: use os exemplos de demonstração.")
        evs = [e for r in rels for e in r["evidencias"]]
        if not evs:
            return AIMessage(content="DUMMY: sem evidência; solicite esclarecimento.")
        e = evs[-1]
        saida = json.loads(e["saida"])
        if e["ferramenta"] == "consenso_recomendacao" and saida["status"] == "sucesso":
            p = saida["produto_recomendado"]
            return AIMessage(content=f"DUMMY: recomendo {p['titulo']} (ID {p['id']}), US$ {p['preco_usd']:.2f}, nota {p['nota']}. Consenso por preço e avaliação.")
        if e["ferramenta"] == "consultar_politicas_loja":
            return AIMessage(content="DUMMY: Sedex 2 a 4 dias úteis; pagamento por cartão, PIX e boleto; não vende tênis.")
        return AIMessage(content="DUMMY: " + json.dumps(saida, ensure_ascii=False))


class AuditorDummy:
    def avaliar(self, pedido, historico, proposta, contexto):
        acao, args = interpretar(pedido)
        ok = acao == proposta["ferramenta"] and args == proposta["argumentos"]
        return ParecerFidelidade(veredito="PASS" if ok else "FAIL",
                                motivo="DUMMY: comparação determinística da instrução e proposta.",
                                restricao_violada=None if ok else "Operação ou argumentos divergentes.")


class JuizDummy:
    def avaliar_turno(self, *args, **kwargs):
        return VerificacaoTurno(afirmacoes=[], veredito="SUSTENTADA", alucinacao_numerica=False,
                                justificativa="DUMMY: juiz simulado; não mede factualidade real.")


def parametros_dummy():
    return {"modelo": ModeloDummyHierarquia(), "auditor": AuditorDummy(), "juiz": JuizDummy(),
            "obter_produto": obter_produto,
            "ferramentas_rede": [buscar_produtos_catalogo, converter_preco_para_brl, consultar_politicas_loja]}
