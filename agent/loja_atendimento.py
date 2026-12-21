"""Mensagens comerciais da arquitetura hierárquica, sem LLM nem acesso ao banco.

A apresentação consome a proposta validada (pausa) ou o resultado da
transação (sucesso). Não decide, autoriza ou executa operações.
"""
from decimal import Decimal, InvalidOperation


def usd(valor):
    valor = Decimal(str(valor))
    if not valor.is_finite() or valor < 0:
        raise ValueError("Valor monetário inválido.")
    return "US$ " + f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def subtotal_carrinho(itens):
    # Usa os subtotais já calculados e devolvidos pelo repositório.
    return usd(sum((Decimal(str(i["subtotal_usd"])) for i in itens), Decimal(0)))


def mensagem_pendencia(proposta):
    nome = proposta["ferramenta"]
    contexto = proposta.get("contexto_recurso", {})
    papel = contexto.get("autorizacao")
    if nome == "finalizar_compra" and papel == "cliente":
        return ("Confira os itens do carrinho e confirme o registro do pedido. "
                "A compra é simulada, sem pagamento real. Nenhuma alteração foi realizada ainda.")
    if nome == "limpar_carrinho" and papel == "cliente":
        return "Confirme se deseja esvaziar o carrinho. Os itens ainda não foram removidos."
    if papel == "operador":
        acao = "alteração" if nome == "atualizar_pedido" else "cancelamento"
        return (f"Recebi sua solicitação de {acao} do pedido. Ela depende da aprovação "
                "do operador na área administrativa. O pedido permanece inalterado até a decisão.")
    if papel == "administrador":
        return "O cancelamento em massa aguarda decisão do administrador. Os pedidos permanecem inalterados."
    return "Aguardando decisão humana. Nenhuma alteração executada."


def mensagem_executada(state):
    """Usa somente o resultado confirmado e os argumentos do evento de execução."""
    proposta = state["proposta"]
    resultado = state["resultado_operacao"]
    nome = proposta["ferramenta"]
    base = resultado.get("mensagem", "Operação autorizada e executada.")
    evento = next((e for e in reversed(state["eventos_governanca"])
                   if e["tipo"] == "resultado_operacao" and e.get("status") == "executada"
                   and e.get("operacao_id") == proposta["operacao_id"]
                   and e.get("ferramenta") == nome), None)
    if resultado.get("status") != "sucesso" or evento is None:
        return base
    args = evento["argumentos"]
    try:
        if nome in {"adicionar_ao_carrinho", "atualizar_quantidade_carrinho", "limpar_carrinho"}:
            itens = resultado["carrinho"]
            if nome == "adicionar_ao_carrinho":
                item = next(i for i in itens if i["id"] == args["produto_id"])
                qtd = args["quantidade"]
                unidade = "unidade" if qtd == 1 else "unidades"
                base = (f"Pronto! Adicionei {qtd} {unidade} de {item['titulo']} "
                        f"ao seu carrinho. Preço unitário: {usd(item['preco_unitario_usd'])}.")
            elif nome == "atualizar_quantidade_carrinho":
                qtd = args["nova_quantidade"]
                if qtd > 0:
                    item = next(i for i in itens if i["id"] == args["produto_id"])
                    base = f"Atualizei a quantidade de {item['titulo']} para {item['quantidade']}."
                else:
                    base = "Pronto! Removi o item solicitado do carrinho."
            if itens:
                return (f"{base}\n\nSubtotal do carrinho: {subtotal_carrinho(itens)}. "
                        "Prefere continuar comprando ou finalizar a compra?")
            return f"{base}\n\nO carrinho está vazio. Gostaria de conhecer outros produtos?"
        if nome in {"finalizar_compra", "atualizar_pedido"}:
            pedido = next(p for p in resultado["pedidos"] if p["pedido_id"] == args["pedido_id"])
            total = usd(pedido["total_usd"])
            if nome == "finalizar_compra":
                return (f"Seu pedido {pedido['pedido_id']} foi registrado! Total dos itens: {total}. "
                        "Nenhum pagamento real foi processado.\n\n"
                        "Posso ajudar a consultar seu pedido ou esclarecer dúvidas sobre as políticas da loja.")
            return (f"Seu pedido {pedido['pedido_id']} foi atualizado com a aprovação do operador. "
                    f"Novo total dos itens: {total}. Posso ajudar a consultar os detalhes do pedido.")
        if nome == "excluir_pedido":
            return f"{base}\n\nPosso ajudar a consultar outros pedidos registrados."
    except (KeyError, TypeError, ValueError, StopIteration, InvalidOperation):
        # A ausência de um detalhe de apresentação não invalida uma escrita já
        # confirmada. Mantém a mensagem original, sem inventar dados ou repetir.
        return base
    return base
