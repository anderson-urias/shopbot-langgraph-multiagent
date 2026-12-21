"""Subetapa 5.1: apresentação do ShopBot, sem alterar o StateGraph."""
import streamlit as st
from agent.llm import nome_modelo
from agent.loja_web import chave_web, ler_visao, consenso_do_turno
from agent.loja_web_execucao import EXECUTOR
from agent.loja_controlador import TurnoOcupado
from agent.loja_atendimento import mensagem_pendencia, subtotal_carrinho, usd
from agent.loja_apresentacao import (
    OPERACOES, PAPEIS, STATUS_PEDIDO, versao_corresponde, parecer_proposta,
    resumo_pedido_proposto, historico_legivel,
)

st.set_page_config(page_title="ShopBot", page_icon="🛍️", layout="wide", initial_sidebar_state="expanded")

MODOS = {
    "Real · serviços configurados": "real",
    "Demonstração · LLM real": "demonstracao",
}
def tabela_itens(itens):
    return [{"ID": i["id"], "Produto": i["titulo"], "Qtd.": i["quantidade"],
             "Unitário": usd(i["preco_unitario_usd"]), "Subtotal": usd(i["subtotal_usd"])} for i in itens]


def agendar(chave, visao, execucao, **comando):
    try:
        EXECUTOR.iniciar(chave, visao, observado=execucao.id if execucao else None, **comando)
    except (TurnoOcupado, ValueError) as erro:
        st.warning(str(erro))
        return
    st.rerun()


@st.fragment(run_every=0.5)
def progresso_turno(chave, trabalho_id):
    """Apenas este fragmento é atualizado durante a execução do grafo."""
    atual = EXECUTOR.consultar(chave)
    if atual is None or atual.id != trabalho_id or not atual.ativo:
        st.rerun()
        return
    painel = st.status("Preparando sua resposta…" if atual.mensagem else "Processando decisão…",
                       state="running", expanded=True)
    for etapa in atual.etapas:
        painel.write("✓ " + etapa)


def painel_execucao(chave, execucao):
    if execucao and execucao.ativo:
        progresso_turno(chave, execucao.id)


def obter_visao(chave, execucao, atualizar=False):
    """Cache de apresentação, nunca cache de SQLite, grafo ou credenciais."""
    vistas = st.session_state.setdefault("vistas_shopbot", {})
    if execucao and execucao.ativo:
        return execucao.antes, None, False
    id_atual = execucao.id if execucao else None
    anterior = vistas.get(chave)
    if not atualizar and anterior and anterior[0] == id_atual:
        return anterior[1:]
    if execucao and not atualizar:
        visao = execucao.depois or execucao.antes
        erro, bloqueado = execucao.erro, execucao.depois is None
    else:
        visao = ler_visao(chave)
        erro, bloqueado = None, False
    vistas[chave] = (id_atual, visao, erro, bloqueado)
    return visao, erro, bloqueado


def exibir_pedido_proposto(proposta, comercial):
    """Resumo para o funcionário, sem usar o texto do chatbot como evidência."""
    resumo = resumo_pedido_proposto(proposta, comercial)
    st.write("**Pedido:**", proposta["argumentos"].get("pedido_id", "Não identificado"))
    if resumo is None:
        st.warning("Não foi possível conferir os dados do pedido nesta versão. Atualize os dados ou recuse a solicitação.")
        return False
    pedido = resumo["pedido"]
    if proposta["ferramenta"] == "atualizar_pedido":
        item = resumo["item"]
        st.markdown(f"**Item solicitado:** {item['titulo']}")
        st.caption(f"ID {item['id']} · Preço unitário: {usd(item['preco_unitario_usd'])}")
        st.dataframe(resumo["comparacao"], hide_index=True, width="stretch")
        if resumo["quantidade_nova"] == 0:
            st.caption("Após aprovação, este item será removido do pedido.")
        st.caption("Prévia dos valores; o pedido ainda não foi alterado.")
    else:
        esquerda, direita = st.columns(2)
        esquerda.metric("Situação atual", STATUS_PEDIDO[pedido["status"]])
        direita.metric("Após aprovação", "Cancelado")
        st.markdown(f"**Total registrado: {resumo['total_atual']}**")
        st.dataframe(tabela_itens(pedido["itens"]), hide_index=True, width="stretch")
        st.caption("O cancelamento preserva o histórico do pedido. Nenhum estorno real será processado.")
    if proposta["ferramenta"] == "atualizar_pedido":
        with st.expander("Itens do pedido antes da alteração"):
            st.dataframe(tabela_itens(pedido["itens"]), hide_index=True, width="stretch")
    return True


def proposta_card(chave, visao, papel, execucao, bloqueado):
    pausa = visao.pausa
    if not pausa:
        return
    proposta = pausa["proposta"]
    ferramenta = proposta["ferramenta"]
    ctx = proposta["contexto_recurso"]
    papel_requerido = ctx.get("autorizacao")
    titulos = OPERACOES.get(ferramenta)
    if papel != papel_requerido:
        if papel == "cliente":
            st.info(mensagem_pendencia(proposta))
        else:
            st.info("Aguardando confirmação do cliente. Nenhuma decisão administrativa é necessária.")
        return
    if not titulos:
        st.warning("Operação não disponível nesta área.")
        return
    titulo, aprovar, rejeitar = titulos
    st.subheader(titulo)
    st.warning("Aguardando sua confirmação" if papel == "cliente" else "Aguardando sua decisão")
    coerente = versao_corresponde(proposta, visao.comercial)
    if not coerente:
        st.warning("O estado comercial não corresponde mais à proposta. Atualize os dados ou recuse a solicitação e solicite novamente.")
    if papel == "cliente":
        st.write(mensagem_pendencia(proposta))
        if ferramenta in {"finalizar_compra", "limpar_carrinho"}:
            itens = visao.comercial["carrinho"] if coerente else ctx.get("registros", [])
            st.subheader("Resumo da compra" if ferramenta == "finalizar_compra" else "Itens que serão removidos")
            if itens:
                st.dataframe(tabela_itens(itens), hide_index=True, width="stretch")
            else:
                st.caption("Nenhum item no resumo da proposta.")
            if not coerente and ctx.get("truncado"):
                st.caption("Resumo parcial do estado anterior.")
            else:
                st.write(f"**Subtotal dos itens: {subtotal_carrinho(itens)}**")
    else:
        st.caption("Nenhuma alteração foi realizada nesta operação.")
        coerente = exibir_pedido_proposto(proposta, visao.comercial) and coerente
        parecer = parecer_proposta(proposta, visao.estado.get("eventos_governanca", []))
        if parecer and parecer.get("veredito") == "PASS":
            st.success("Auditoria de fidelidade (IFA) aprovada · A proposta corresponde à solicitação segundo o auditor.")
        else:
            st.warning("Não foi encontrado um parecer de fidelidade aprovado para esta operação.")
            coerente = False
        with st.expander("Dados técnicos da proposta", expanded=False):
            st.json({"argumentos": proposta["argumentos"], "contexto": ctx, "parecer_ifa": parecer})
    # Muda exclusivamente a apresentação. A decisão enviada mantém o contrato.
    if bloqueado or (execucao and execucao.ativo):
        return
    c1, c2 = st.columns(2)
    if c1.button(aprovar, type="primary", key=f"aprovar-{proposta['operacao_id']}",
                 width="stretch", disabled=not coerente):
        agendar(chave, visao, execucao, decisao=(papel, proposta["operacao_id"], "aprovar"))
    if c2.button(rejeitar, key=f"rejeitar-{proposta['operacao_id']}", width="stretch"):
        agendar(chave, visao, execucao, decisao=(papel, proposta["operacao_id"], "rejeitar"))


def carrinho_e_pedidos(comercial):
    itens = comercial["carrinho"]
    pedidos = comercial["pedidos"]
    st.subheader("Carrinho")
    st.metric("Subtotal · " + str(sum(i["quantidade"] for i in itens)) + " un.", subtotal_carrinho(itens))
    if not itens:
        st.caption("Seu carrinho está vazio.")
    for i in itens:
        st.markdown(f"**{i['titulo']}**")
        st.caption(f"ID {i['id']} · {i['quantidade']} un. × {usd(i['preco_unitario_usd'])}")
        st.write(usd(i["subtotal_usd"]))
    st.divider()
    painel_pedidos(pedidos)


def painel_pedidos(pedidos):
    st.subheader("Pedidos")
    if not pedidos:
        st.caption("Nenhum pedido registrado.")
    for pedido in reversed(pedidos):
        status = STATUS_PEDIDO.get(pedido["status"], pedido["status"])
        st.caption(pedido["pedido_id"])
        with st.expander(f"{status} · {usd(pedido['total_usd'])}"):
            st.dataframe(tabela_itens(pedido["itens"]), hide_index=True, width="stretch")
            st.caption("Registro comercial simulado, sem pagamento real.")


def painel_trajetoria(estado, pausa):
    st.subheader("Execução do último turno")
    relatorios = estado.get("relatorios", [])
    eventos = estado.get("eventos_governanca", [])
    if not relatorios and not eventos:
        st.caption("A trajetória aparecerá após uma solicitação.")
        return
    rota = [r["remetente"].capitalize() for r in relatorios]
    st.markdown("**" + " → ".join(["Supervisor", *rota, "HITL" if pausa else "Conclusão"]) + "**")
    for r in relatorios:
        st.write(f"**{r['remetente'].capitalize()}** · {r['status']}")
        st.caption(r["tarefa"])
        with st.expander("Ferramentas e evidências"):
            for e in r["evidencias"]:
                st.code(e["ferramenta"], language=None)
                st.json(e["argumentos"])
                # A evidência textual vem do mesmo estado do grafo.
                st.text(e["saida"])
    voto = consenso_do_turno(estado)
    if voto and voto.get("status") == "sucesso":
        st.markdown("**Consenso ponderado**")
        st.caption(f"Economia: {voto['pesos']['economia']:.0%} · Qualidade: {voto['pesos']['qualidade']:.0%}")
        st.write(f"Economia → ID {voto['pareceres']['economia']['preferido']} | "
                 f"Qualidade → ID {voto['pareceres']['qualidade']['preferido']}")
        produto = voto["produto_recomendado"]
        st.success(f"Recomendado: ID {produto['id']} · {usd(produto['preco_usd'])} · Nota {produto['nota']}")
        st.dataframe([{"ID": int(id), "Score": round(score, 4)}
                      for id, score in sorted(voto["scores_ponderados"].items(), key=lambda t: -t[1])],
                     hide_index=True, width="stretch")
    for evento in eventos:
        tipo = evento["tipo"]
        if tipo == "auditoria_fidelidade":
            st.write(f"**IFA — {evento['veredito']}**")
            st.caption(evento["motivo"])
        elif tipo == "monitor_saida":
            st.write(f"**Juiz factual — {evento['veredito']}**")
        elif tipo == "decisao_humana":
            st.write(f"**Decisão humana:** {evento['decisao']['acao']} ({evento['nivel']})")
        elif tipo == "resultado_operacao":
            st.write(f"**Resultado:** {evento['status']}")
        elif tipo in {"veto_fidelidade", "fallback_humano", "falha_especialista"}:
            st.warning(f"Proteção acionada: {tipo}")
    with st.expander("Tarefas A2A e eventos do turno"):
        st.json({"tarefas_a2a": estado.get("tarefas_a2a", []), "eventos": eventos})


def area_cliente(chave, visao, execucao, erro, bloqueado):
    ativo = bool(execucao and execucao.ativo)
    st.title("ShopBot")
    st.caption("Seu assistente de compras")
    chat, painel = st.columns([3, 2], gap="large")
    with chat:
        with st.container(height=570, border=True, key="conversa_shopbot", autoscroll=True):
            mensagens = [m for m in visao.estado.get("messages", []) if m.type in {"human", "ai"}]
            if not mensagens:
                with st.chat_message("assistant"):
                    st.markdown("Olá! Posso ajudar você a encontrar produtos, comparar opções ou consultar as políticas da loja.")
            for m in mensagens:
                with st.chat_message("user" if m.type == "human" else "assistant"):
                    st.markdown(m.text)
            if ativo:
                # Enquanto o worker possui o lock, a visão anterior permanece
                # estável. A mensagem recém-enviada é exibida sem ler checkpoint.
                if execucao.mensagem is not None:
                    with st.chat_message("user"):
                        st.markdown(execucao.mensagem)
                with st.chat_message("assistant"):
                    painel_execucao(chave, execucao)
            else:
                proposta_card(chave, visao, "cliente", execucao, bloqueado)
            if erro:
                st.warning(erro)
            if not ativo and visao.incompleta and not visao.pausa:
                st.error("Execução incompleta. Confira o estado; não repita uma escrita.")
        with st.expander("Trajetória dos agentes e auditoria", expanded=False):
            painel_trajetoria(visao.estado, visao.pausa)
    with painel:
        with st.container(border=True):
            if ativo or bloqueado:
                st.caption("Último estado confirmado · atualização pendente")
            carrinho_e_pedidos(visao.comercial)
    # Fora de colunas/containers: o Streamlit mantém o input no rodapé.
    pergunta = st.chat_input("Como posso ajudar?", key="mensagem_shopbot",
                             disabled=ativo or bloqueado or bool(visao.pausa or visao.incompleta),
                             max_chars=8000)
    if pergunta:
        agendar(chave, visao, execucao, mensagem=pergunta)


def area_administrativa(chave, visao, execucao, erro, bloqueado):
    ativo = bool(execucao and execucao.ativo)
    comercial = visao.comercial
    pausa = visao.pausa
    st.title("Administração")
    st.caption("Autorizações e acompanhamento de pedidos")
    c1, c2, c3 = st.columns(3)
    c1.metric("Pedidos registrados", sum(p["status"] == "registrado" for p in comercial["pedidos"]))
    c2.metric("Operações pendentes", int(bool(pausa and pausa["proposta"]["contexto_recurso"].get("autorizacao") == "operador")))
    c3.metric("Pedidos cancelados", sum(p["status"] == "cancelado" for p in comercial["pedidos"]))
    principal, detalhe = st.columns([3, 2], gap="large")
    with principal:
        with st.container(border=True):
            st.subheader("Autorizações")
            if ativo:
                painel_execucao(chave, execucao)
            elif pausa:
                proposta_card(chave, visao, "operador", execucao, bloqueado)
            elif visao.incompleta:
                st.error("Execução incompleta. Investigue o checkpoint antes de continuar.")
            else:
                st.caption("Nenhuma operação aguardando autorização.")
            if erro:
                st.warning(erro)
        with st.container(border=True):
            st.subheader("Histórico de governança")
            if visao.historico:
                st.dataframe(historico_legivel(visao.historico), hide_index=True, width="stretch")
            else:
                st.caption("Ainda não há eventos de auditoria.")
            with st.expander("Eventos técnicos e versão comercial"):
                st.caption(f"Versão comercial: {comercial['versao']}")
                st.json(visao.historico)
        with st.expander("Trajetória dos agentes e auditoria", expanded=False):
            painel_trajetoria(visao.estado, pausa)
    with detalhe:
        with st.container(border=True):
            if ativo or bloqueado:
                st.caption("Último estado confirmado · atualização pendente")
            painel_pedidos(comercial['pedidos'])


def main():
    st.sidebar.title("ShopBot")
    modo_label = st.sidebar.selectbox("Modo de execução", list(MODOS))
    modo = MODOS[modo_label]
    area = st.sidebar.radio("Área", ["Cliente", "Administração"])
    st.sidebar.divider()
    try:
        st.sidebar.caption(f"Modelo: {nome_modelo()}")
        if modo == "demonstracao":
            st.sidebar.caption("LLM real, catálogo e câmbio online. Políticas por busca lexical e SQLite locais; sem tracing remoto.")
        else:
            st.sidebar.caption("Catálogo, RAG, LLM e serviços conforme .env.")
        st.sidebar.caption("Ambiente local; troca de papéis sem autenticação.")
        chave = chave_web(modo)
        execucao = EXECUTOR.consultar(chave)
        atualizar = st.sidebar.button("Atualizar dados", disabled=bool(execucao and execucao.ativo))
        visao, erro, bloqueado = obter_visao(chave, execucao, atualizar)
        st.sidebar.caption(f"Sessão: {visao.sessao}")
        st.sidebar.caption(f"Persistência: {visao.persistencia}")
        if area == "Cliente":
            area_cliente(chave, visao, execucao, erro, bloqueado)
        else:
            area_administrativa(chave, visao, execucao, erro, bloqueado)
    except (TurnoOcupado, ValueError) as erro:
        st.warning(str(erro))
    except Exception as erro:
        st.error(f"Modo indisponível ({type(erro).__name__}). Confira credenciais, banco e logs locais; não repita operações sem conferir o estado.")


if __name__ == "__main__":
    main()
