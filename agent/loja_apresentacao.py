"""Visões comerciais determinísticas. Não autorizam nem executam operações."""
from decimal import Decimal, InvalidOperation

from agent.loja_atendimento import usd

OPERACOES = {
    "finalizar_compra": ("Confirmação de compra", "Confirmar compra", "Continuar comprando"),
    "limpar_carrinho": ("Esvaziar carrinho", "Esvaziar carrinho", "Manter meus itens"),
    "atualizar_pedido": ("Solicitação de alteração de pedido", "Autorizar alteração", "Recusar alteração"),
    "excluir_pedido": ("Solicitação de cancelamento", "Autorizar cancelamento", "Recusar cancelamento"),
}
PAPEIS = {
    "cliente": "Cliente", "operador": "Operador administrativo",
    "administrador": "Administrador", "automatico": "Automático",
}
STATUS_PEDIDO = {"registrado": "Registrado", "cancelado": "Cancelado"}


def versao_corresponde(proposta, comercial):
    """O snapshot e a versão dos dados exibidos precisam corresponder."""
    ctx = proposta.get("contexto_recurso", {})
    versao = comercial.get("versao")
    return (versao is not None and ctx.get("versao") is not None
            and str(versao) == str(ctx["versao"]) == str(proposta.get("snapshot")))


def parecer_proposta(proposta, eventos):
    """Não exibe PASS relativo a uma outra operação."""
    return next((e for e in reversed(eventos)
                 if e.get("tipo") == "auditoria_fidelidade"
                 and e.get("operacao_id") == proposta.get("operacao_id")), None)


def resumo_pedido_proposto(proposta, comercial):
    """Prévia sem efeitos colaterais: snapshot validado + quantidade proposta.

    Se o snapshot truncar a lista, só usa o estado comercial completo quando
    as versões coincidem. Não inventa valores quando faltam registros.
    """
    args = proposta.get("argumentos", {})
    ctx = proposta.get("contexto_recurso", {})
    id_pedido = args.get("pedido_id")
    if not id_pedido or not versao_corresponde(proposta, comercial):
        return None
    pedidos = comercial.get("pedidos", []) if ctx.get("truncado") else ctx.get("registros", [])
    pedido = next((p for p in pedidos if p.get("pedido_id") == id_pedido
                   and p.get("status") == "registrado"), None)
    if not pedido:
        return None
    try:
        total = Decimal(str(pedido["total_usd"]))
        if not total.is_finite() or total < 0:
            return None
        resultado = {"pedido": pedido, "total_atual": usd(total)}
        if proposta.get("ferramenta") == "excluir_pedido":
            return resultado
        if proposta.get("ferramenta") != "atualizar_pedido":
            return None
        item = next((i for i in pedido["itens"] if i["id"] == args.get("produto_id")), None)
        qtd = args.get("nova_quantidade")
        if not item or type(qtd) is not int or not 0 <= qtd <= 1000:
            return None
        subtotal_atual = Decimal(str(item["subtotal_usd"]))
        preco = Decimal(str(item["preco_unitario_usd"]))
        subtotal_novo = preco * qtd
        total_novo = total - subtotal_atual + subtotal_novo
        resultado.update(item=item, quantidade_nova=qtd, comparacao=[
            {"Informação": "Quantidade do item", "Atual": str(item["quantidade"]),
             "Após aprovação": str(qtd)},
            {"Informação": "Subtotal do item", "Atual": usd(subtotal_atual),
             "Após aprovação": usd(subtotal_novo)},
            {"Informação": "Total dos itens do pedido", "Atual": usd(total),
             "Após aprovação": usd(total_novo)},
        ])
        return resultado
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return None


EVENTOS = {
    "auditoria_fidelidade": "Conferência da solicitação (IFA)",
    "decisao_humana": "Decisão de autorização",
    "resultado_operacao": "Execução da operação",
    "monitor_saida": "Verificação factual da resposta",
    "veto_fidelidade": "Operação bloqueada",
    "fallback_humano": "Revisão humana necessária",
    "falha_especialista": "Especialista indisponível",
}
RESULTADOS = {
    "PASS": "Aprovada", "FAIL": "Reprovada",
    "SUSTENTADA": "Resposta sustentada", "NEUTRA": "Sem afirmações verificáveis",
    "CONTRADITA": "Resposta não sustentada", "INDISPONIVEL": "Indisponível",
    "aprovar": "Aprovada", "rejeitar": "Recusada", "executada": "Concluída",
    "bloqueada": "Bloqueada", "falha_incerta": "Resultado incerto",
    "revisao_humana": "Revisão necessária",
}


def historico_legivel(eventos):
    linhas = []
    for e in eventos:
        tipo = e.get("tipo")
        resultado = e.get("veredito") or e.get("status") or e.get("decisao", {}).get("acao")
        linhas.append({
            "Horário (UTC)": e.get("timestamp", ""),
            "Evento": EVENTOS.get(tipo, "Evento técnico"),
            "Resultado": RESULTADOS.get(resultado, "—"),
            "Responsável": PAPEIS.get(e.get("nivel"), "—"),
        })
    return linhas
