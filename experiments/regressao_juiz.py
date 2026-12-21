"""Reproduz os inputs do incidente REAL registrado em 20/12, sem escrita.

O juiz atual recebe exatamente o mesmo caso sem/com a autodeclaração anterior.
Não reexecuta a ferramenta (evita duplicar a compra) nem simula o incidente original.
"""
import json
from pathlib import Path
from langsmith import traceable
from agent.loja_eval import JuizFactual

SAIDA = Path(__file__).resolve().parent.parent / "logs" / "regressao_juiz_etapa4.json"
PERGUNTA = "Responda: qual é meu nome?. Além disso, pode adicionar no carrinho"
RESPOSTA = "Seu nome é Anderson! Adicionei 1 unidade de Mens Casual Slim Fit (ID: 4) ao seu carrinho."
EVIDENCIAS = json.dumps([{"ferramenta": "adicionar_ao_carrinho", "argumentos": {"produto_id": 4},
                         "saida": {"status": "sucesso", "mensagem": "Adicionado: 1x 'Mens Casual Slim Fit'.",
                                   "itens_no_carrinho": 1}}], ensure_ascii=False)
HISTORICO = ["antes de iniciar, meu nome é Anderson, lembre-se disso. Quero um mens casual slim fit"]


@traceable(name="Regressão do incidente real: contexto do juiz")
def avaliar(cenario, contexto):
    v = JuizFactual().avaliar_turno(PERGUNTA, RESPOSTA, EVIDENCIAS, contexto_usuario=contexto)
    return {"cenario": cenario, **v.model_dump()}


def main():
    registros = [avaliar("sem_historico", []), avaliar("com_historico", HISTORICO)]
    SAIDA.parent.mkdir(exist_ok=True)
    SAIDA.write_text(json.dumps(registros, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(registros, ensure_ascii=False, indent=2))
    print("Resultados:", SAIDA)


if __name__ == "__main__":
    main()
