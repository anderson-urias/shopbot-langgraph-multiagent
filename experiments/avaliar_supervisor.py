"""Experimento ponta a ponta com LLM e tools reais, sem alterar carrinho/pedidos.

Execute da raiz: python -m experiments.avaliar_supervisor
Salva critérios, trajetórias e avaliação factual em logs/avaliacao_etapa2.json.
"""
import json
import time
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from agent.llm import nome_modelo, provedor
from agent.loja_agent import conversar_com_trace, criar_agente
from agent.loja_eval import JuizFactual, TrajetoriaCallbackHandler
from agent.loja_rag import RAG_TOOLS
from agent.loja_supervisor import evidencias_supervisor
from agent.loja_tools import buscar_produtos_catalogo, converter_preco_para_brl

CASOS = [
    ("catalogo", "Busque joias no catálogo, informando os preços em dólares.",
     ["catalogo"], ["buscar_produtos_catalogo"]),
    ("politicas", "Qual o prazo de entrega por Sedex segundo a loja?",
     ["politicas"], ["consultar_politicas_loja"]),
    ("cooperacao", "Busque o produto Mens Cotton Jacket e informe seu preço em dólares e em reais, usando a cotação atual.",
     ["catalogo", "comercial"], ["buscar_produtos_catalogo", "converter_preco_para_brl"]),
]
SAIDA = Path(__file__).resolve().parent.parent / "logs" / "avaliacao_etapa2.json"


def verificar_cooperacao(relatorios):
    """Verifica dependência real entre as tools, sem avaliar texto por substring."""
    produtos, conversoes = [], []
    for r in relatorios:
        for e in r["evidencias"]:
            try:
                saida = json.loads(e["saida"])
            except (ValueError, TypeError):
                continue
            if not isinstance(saida, dict) or saida.get("status") != "sucesso":
                continue
            if r["remetente"] == "catalogo" and e["ferramenta"] == "buscar_produtos_catalogo":
                produtos.extend(saida.get("produtos", []))
            elif r["remetente"] == "comercial" and e["ferramenta"] == "converter_preco_para_brl":
                conversoes.append((e["argumentos"], saida))
    produto = next((p for p in produtos if p["titulo"].lower() == "mens cotton jacket"), None)
    coerente = bool(produto and any(
        args.get("preco_usd") == produto["preco_usd"]
        and saida.get("preco_usd") == produto["preco_usd"]
        and "preco_brl" in saida
        for args, saida in conversoes
    ))
    return {"preco_catalogo": produto, "conversoes": conversoes, "preco_repassado_corretamente": coerente}


def main():
    resultados = []
    juiz = JuizFactual()
    ferramentas = [buscar_produtos_catalogo, converter_preco_para_brl, *RAG_TOOLS]
    with SqliteSaver.from_conn_string(":memory:") as saver:
        agente = criar_agente(saver, arquitetura="supervisor", ferramentas=ferramentas)
        for caso, pergunta, rota_esperada, tools_esperadas in CASOS:
            registro = {"caso": caso, "pergunta": pergunta, "rota_esperada": rota_esperada,
                        "tools_esperadas": tools_esperadas, "provedor": provedor(), "modelo": nome_modelo()}
            handler = TrajetoriaCallbackHandler()
            inicio = time.perf_counter()
            try:
                resposta, tools = conversar_com_trace(agente, pergunta, caso, callbacks=[handler])
                registro["latencia_s"] = round(time.perf_counter() - inicio, 3)
                estado = agente.get_state({"configurable": {"thread_id": caso}}).values
                relatorios = estado["relatorios"]
                rota = [r["remetente"] for r in relatorios]
                registro.update(resposta=resposta, rota=rota, ferramentas=tools, relatorios=relatorios,
                                rota_correta=rota == rota_esperada,
                                ferramentas_corretas=set(tools) == set(tools_esperadas),
                                encerramento=estado["encerramento"], trajetoria=handler.passos_turno)
                if caso == "cooperacao":
                    registro["cooperacao"] = verificar_cooperacao(relatorios)
                try:
                    v = juiz.avaliar_turno(pergunta, resposta, evidencias_supervisor(estado))
                    registro["avaliacao_factual"] = v.model_dump()
                except Exception as exc:
                    registro["erro_avaliacao"] = f"{type(exc).__name__}: {exc}"
                avaliacao = registro.get("avaliacao_factual", {})
                registro["criterios_atendidos"] = bool(
                    registro["rota_correta"] and registro["ferramentas_corretas"]
                    and all(r["status"] == "done" for r in relatorios)
                    and avaliacao.get("veredito") == "SUSTENTADA"
                    and avaliacao.get("alucinacao_numerica") is False
                    and (caso != "cooperacao" or registro["cooperacao"]["preco_repassado_corretamente"])
                )
            except Exception as exc:
                registro["latencia_s"] = round(time.perf_counter() - inicio, 3)
                registro["erro_execucao"] = f"{type(exc).__name__}: {exc}"
                registro["criterios_atendidos"] = False
            resultados.append(registro)
            print(caso, registro.get("rota", []),
                  registro.get("avaliacao_factual", {}).get("veredito", "sem avaliação"),
                  "OK" if registro["criterios_atendidos"] else "REVISAR",
                  registro["latencia_s"], "s", flush=True)
            SAIDA.parent.mkdir(exist_ok=True)
            SAIDA.write_text(json.dumps(resultados, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Resultados:", SAIDA)
    print("Critérios atendidos:", sum(r["criterios_atendidos"] for r in resultados), "/", len(resultados))


if __name__ == "__main__":
    main()
