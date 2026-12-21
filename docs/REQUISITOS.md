# Matriz de rastreabilidade — ShopBot LangGraph

Status: implementação inicial da etapa 1. As demais etapas serão detalhadas quando iniciadas.
**Não marcar como concluída uma execução que ainda depende de validação com APIs reais.**

| Requisito — etapa 1 (enunciado) | Implementação | Evidência | Situação |
|---|---|---|---|
| StateGraph, estado, nós e arestas | agent/loja_agent.py, ShopState e criar_agente | test_react_percorre_toolnode | Teste determinístico disponível |
| Checkpointer persistente, threads e retomada | SqliteSaver, SHOPBOT_THREAD_ID | test_sqlite_retoma_e_isola_threads; reinício da CLI | Validar CLI real |
| Gerenciamento do histórico | contexto_para_modelo e trim_messages | test_trimming_preserva_turno_atual | Teste determinístico disponível |
| Classificar arquitetura em LLM Call, Chain ou Router | docs/ETAPA1.md | Justificativa escrita | Documentado |
| ReAct explícito com ToolNode e tools_condition | criar_agente(arquitetura="react") | test_react_percorre_toolnode; traces reais | Validar trace real |
| Alternativa Reflexion ou Plan-and-Execute | criar_agente(arquitetura="reflexion") | test_reflexion_corrige_sem_reexecutar_tools e test_reflexion_fallback_limitado | Teste determinístico disponível |
| Comparar e justificar | experiments/comparar_arquiteturas.py | test_comparacao_controlada e evidencias/avaliacoes/comparacao_etapa1.json | Executada: 4/4 SUSTENTADA em cada arquitetura |
| Otimização condicional de ferramentas | Mantidas as 12 ferramentas originais | Justificativa em docs/ETAPA1.md | Reavaliar se houver crescimento |
| Regressão do juiz factual (erro de contexto real) | histórico de HumanMessages e distinção de fontes em agent/loja_eval.py | test_juiz_recebe_autodeclaracao_anterior e test_reflexion_passa_historico_ao_juiz; trace anterior salvo | Confirmar novo trace real |
| Citação das fontes | docs/ETAPA1.md | Referências do curso e IA | Registrado |

## Marcos cumulativos seguintes

- Etapa 2: supervisor e especialistas.
- Etapa 3: interoperabilidade, confiabilidade e governança ética.
- Etapa 4: produção, testes e monitoramento.
- Etapa 5: síntese Pattern-First e redesenho arquitetural.
