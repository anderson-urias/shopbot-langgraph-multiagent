"""Demonstração offline da fatia da API; dados e juiz explicitamente simulados."""
import json
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from agent.loja_eval import VerificacaoTurno
from agent.loja_supervisor import DecisaoSupervisor, distribuir_ferramentas


@tool
def buscar_produtos_catalogo(termo_ou_categoria: str = "") -> dict:
    """Catálogo dummy, sem rede."""
    return {"status": "sucesso", "produtos": [{"id": 3, "titulo": "Mens Cotton Jacket", "preco_usd": 55.99}]}


@tool
def converter_preco_para_brl(preco_usd: float) -> dict:
    """Câmbio fictício de 5 BRL/USD, sem rede."""
    return {"status": "sucesso", "preco_usd": preco_usd, "preco_brl": round(preco_usd * 5, 2)}


@tool
def consultar_politicas_loja(pergunta: str) -> dict:
    """Política de teste, sem embeddings ou rede."""
    return {"status": "sucesso", "trechos": [{"conteudo": "Sedex: 2 a 4 dias úteis; cartão, PIX e boleto; não vende tênis."}]}


class ModeloDemo:
    def with_structured_output(self, schema):
        return self.Roteador()

    class Roteador:
        def invoke(self, mensagens, config=None):
            dados = json.loads(mensagens[-1].text)
            texto = dados["dialogo"][-1]["texto"].casefold()
            usados = [r["remetente"] for r in dados["relatorios"]]
            destino = "finalizar"
            if "mens cotton jacket" in texto:
                if not usados:
                    destino = "catalogo"
                elif usados == ["catalogo"] and "reais" in texto:
                    destino = "comercial"
            elif any(x in texto for x in ("sedex", "pagamento", "tênis")) and not usados:
                destino = "politicas"
            return DecisaoSupervisor(destino=destino, tarefa=texto, motivo="Roteamento DUMMY")

    def bind_tools(self, ferramentas):
        class Worker:
            def invoke(self, mensagens, config=None):
                if isinstance(mensagens[-1], ToolMessage) or not ferramentas:
                    return AIMessage(content="Relatório DUMMY.")
                ferramenta = ferramentas[0].name
                args = {"pergunta": "Política de teste"} if ferramenta == "consultar_politicas_loja" else {}
                if ferramenta == "converter_preco_para_brl":
                    contexto = json.loads(mensagens[-1].text.split("relatórios):\n", 1)[1])
                    ev = contexto["relatorios"][0]["evidencias"][0]
                    args = {"preco_usd": json.loads(ev["saida"])["produtos"][0]["preco_usd"]}
                return AIMessage(content="", tool_calls=[{"name": ferramenta, "args": args, "id": "dummy_" + ferramenta}])
        return Worker()

    def invoke(self, mensagens, config=None):
        dados = json.loads(mensagens[-1].text)
        texto = dados["dialogo"][-1]["texto"].casefold()
        relatorios = dados["relatorios"]
        if not relatorios:
            resposta = "DUMMY: API somente leitura; consulte catálogo, câmbio ou políticas."
        elif relatorios[-1]["remetente"] == "comercial":
            valor = json.loads(relatorios[-1]["evidencias"][0]["saida"])["preco_brl"]
            resposta = f"DUMMY: Mens Cotton Jacket custa R$ {valor:.2f} (câmbio fictício)."
        elif relatorios[-1]["remetente"] == "catalogo":
            resposta = "DUMMY: Mens Cotton Jacket custa US$ 55,99."
        elif "pagamento" in texto:
            resposta = "DUMMY: cartão, PIX e boleto."
        elif "tênis" in texto:
            resposta = "DUMMY: não vendemos tênis."
        else:
            resposta = "DUMMY: Sedex leva 2 a 4 dias úteis."
        return AIMessage(content=resposta)


class JuizDemo:
    def avaliar_turno(self, *args, **kwargs):
        return VerificacaoTurno(afirmacoes=[], veredito="SUSTENTADA", alucinacao_numerica=False,
                               justificativa="DUMMY: juiz simulado, não mede qualidade factual.")


def parametros_demo():
    return {"modelo": ModeloDemo(), "juiz": JuizDemo(),
            "ferramentas_por_especialista": distribuir_ferramentas(
                [buscar_produtos_catalogo, converter_preco_para_brl, consultar_politicas_loja])}
