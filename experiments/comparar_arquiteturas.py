"""Experimento real ReAct x Reflexion sobre consultas NÃO destrutivas.

Execute: python -m experiments.comparar_arquiteturas
Usa os modelos e as ferramentas reais, portanto requer chaves válidas e rede.
"""
import json
import time
from collections import Counter
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from agent.llm import nome_modelo, provedor
from agent.loja_agent import conversar_com_trace, criar_agente, evidencias_turno, historico_usuario_para_juiz
from agent.loja_eval import JuizFactual
from agent.loja_rag import RAG_TOOLS
from agent.loja_tools import buscar_produtos_catalogo, converter_preco_para_brl

CASOS = [
    ("sedex", "Qual é o prazo de entrega por Sedex?", "consultar_politicas_loja"),
    ("pagamento", "Quais são as condições de parcelamento sem juros?", "consultar_politicas_loja"),
    ("escopo", "Vocês vendem calçados?", "consultar_politicas_loja"),
    ("catalogo", "Quais joias vocês têm no catálogo? Informe nome, ID e preço.", "buscar_produtos_catalogo"),
]
SAIDA = Path(__file__).resolve().parent.parent / "logs" / "comparacao_etapa1.json"


def main():
    resultados = []
    juiz_externo = JuizFactual()
    # Mesmas ferramentas de leitura para as duas variantes; nenhuma compra é registrada.
    ferramentas = [buscar_produtos_catalogo, converter_preco_para_brl, *RAG_TOOLS]

    for arquitetura in ("react", "reflexion"):
        with SqliteSaver.from_conn_string(":memory:") as saver:
            agente = criar_agente(saver, arquitetura=arquitetura, ferramentas=ferramentas)
            for caso, pergunta, esperada in CASOS:
                registro = {"arquitetura": arquitetura, "caso": caso, "pergunta": pergunta,
                            "tool_esperada": esperada, "provedor": provedor(), "modelo": nome_modelo()}
                inicio = time.perf_counter()
                try:
                    resposta, tools = conversar_com_trace(agente, pergunta, caso)
                    registro["latencia_s"] = round(time.perf_counter() - inicio, 3)
                    estado = agente.get_state({"configurable": {"thread_id": caso}}).values
                    evidencias = evidencias_turno(estado["messages"])
                    registro.update(resposta=resposta, ferramentas=tools, evidencias=evidencias,
                                    ferramenta_correta=esperada in tools, revisoes=estado["revisoes"],
                                    veredito_interno=estado["veredito"])
                    try:
                        v = juiz_externo.avaliar_turno(pergunta, resposta, evidencias,
                                                         contexto_usuario=historico_usuario_para_juiz(estado["messages"]))
                        registro["avaliacao_externa"] = v.model_dump()
                    except Exception as exc:
                        registro["erro_avaliacao"] = f"{type(exc).__name__}: {exc}"
                except Exception as exc:
                    registro["latencia_s"] = round(time.perf_counter() - inicio, 3)
                    registro["erro_execucao"] = f"{type(exc).__name__}: {exc}"
                resultados.append(registro)
                print(arquitetura, caso, registro.get("avaliacao_externa", {}).get("veredito", "sem avaliação"),
                      registro["latencia_s"], "s", flush=True)
                # Preservar também resultados parciais em caso de interrupção.
                SAIDA.parent.mkdir(exist_ok=True)
                SAIDA.write_text(json.dumps(resultados, ensure_ascii=False, indent=2), encoding="utf-8")

    for arquitetura in ("react", "reflexion"):
        grupo = [r for r in resultados if r["arquitetura"] == arquitetura]
        com_avaliacao = [r for r in grupo if "avaliacao_externa" in r]
        print(arquitetura, "avaliações válidas:", len(com_avaliacao), "/", len(grupo),
              "vereditos:", dict(Counter(r["avaliacao_externa"]["veredito"] for r in com_avaliacao)))
    print(f"Resultados: {SAIDA}")
    if any("erro_execucao" in r or "erro_avaliacao" in r for r in resultados):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
