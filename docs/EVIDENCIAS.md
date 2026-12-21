# Índice de evidências

Organização adotada pelo aluno após etapa 3. Consulte os relatórios de cada
etapa para o contexto; os JSONs e traces das etapas 4 e 5 foram
conferidos e organizados pelo aluno. Screenshots complementares
listadas abaixo são pendências da revisão final.

| Etapa | Arquivo | Conteúdo |
|---|---|---|
| 1 | evidencias/avaliacoes/comparacao_etapa1.json | ReAct vs Reflexion, quatro perguntas por arquitetura |
| 1 | evidencias/screenshots/erro_juiz_factual.png | Falso positivo factual observado no LangSmith |
| 2 | evidencias/avaliacoes/avaliacao_etapa2.json | Cooperação e respostas |
| 2 | evidencias/traces_langsmith/etapa2/etapa2_cooperacao_supervisor.json | Delegação catálogo/comercial |
| 2 | evidencias/traces_langsmith/etapa2/etapa2_auditoria_factual.json | Auditoria factual |
| 3 | evidencias/avaliacoes/avaliacao_etapa3.json | Casos reais HITL e consulta |
| 3 | evidencias/traces_langsmith/etapa3/etapa3_hitl_pausa.json | Proposta e interrupt sem escrita |
| 3 | evidencias/traces_langsmith/etapa3/etapa3_hitl_retomada.json | Retomada autorizada |
| 4 | evidencias/avaliacoes/avaliacao_etapa4.json | Experimento LangSmith em três granularidades |
| 4 | evidencias/avaliacoes/api_etapa4.json | Runs reais via Agent Server |
| 4 | evidencias/avaliacoes/regressao_juiz_etapa4.json | Comparação controlada dos inputs do incidente |
| 4 | evidencias/traces_langsmith/etapa4/etapa4_api_politicas_pgvector.json | Trace da consulta remota incluindo retriever e monitor |
| 4 | evidencias/traces_langsmith/etapa4/etapa4_api_cooperacao.json | Trace da rota Catálogo→Comercial via API |
| 4 | evidencias/traces_langsmith/etapa4/etapa4_juiz_sem_historico.json | Regressão controlada sem histórico |
| 4 | evidencias/traces_langsmith/etapa4/etapa4_juiz_com_historico.json | Regressão controlada com histórico |
| 4 | evidencias/screenshots/etapa4_langsmith_experimento.png | Painel de métricas |
| 4 | evidencias/screenshots/etapa4_supabase_pgvector.png | Tabela de trechos e metadados (sem chaves) |

Não versionar .env, dados privados, logs brutos de clientes, chaves ou
tokens. Salvar somente evidências inspecionadas e devidamente nomeadas.

## Etapa 5 — avaliações e traces conferidos

| Arquivo | Evidência |
|---|---|
| evidencias/avaliacoes/avaliacao_etapa5.json | Seis cenários reais: consenso, autonomia, confirmação, operador, rejeição e IFA controlado |
| evidencias/avaliacoes/comparacao_frameworks_etapa5.json | Pareceres, divergência, scores e equivalência LangGraph/CrewAI |
| evidencias/avaliacoes/avaliacao_etapa5_dummy.json | 6/6 cenários offline, rotulados dummy |
| evidencias/traces_langsmith/etapa5/etapa5_agenttool_consenso.json | Rota, AgentTool Catálogo, agentes de decisão e consenso ponderado |
| evidencias/traces_langsmith/etapa5/etapa5_ifa_autonomia.json | Auditoria PASS e escrita automática no carrinho |
| evidencias/traces_langsmith/etapa5/etapa5_hitl_cliente_pausa.json | Confirmação antes de criação de pedido |
| evidencias/traces_langsmith/etapa5/etapa5_hitl_cliente_retomada.json | Escrita autorizada e resultado da transação |
| evidencias/traces_langsmith/etapa5/etapa5_modificacao_pausa.json | Proposta de alteração do pedido, IFA e pausa |
| evidencias/traces_langsmith/etapa5/etapa5_modificacao_retomada.json | Operador aprova e altera pedido para duas unidades |
| evidencias/traces_langsmith/etapa5/etapa5_cancelamento_pausa.json | Proposta de cancelamento, IFA e pausa |
| evidencias/traces_langsmith/etapa5/etapa5_cancelamento_rejeicao.json | Operador rejeita; estado inalterado |
| evidencias/traces_langsmith/etapa5/etapa5_ifa_desvio_controlado.json | Input e FAIL do auditor isolado |
| evidencias/screenshots/etapa5_supabase_comercial.png | Tabelas e registros de teste, sem chaves ou dados privados |

Os nove traces da etapa 5 contêm 23 runs LLM; as três retomadas não
contêm chamadas LLM. A API hierárquica real é opcional e não consta
das evidências validadas pelo aluno. Gerar screenshots complementares
na revisão final, conforme combinado.

## Etapa 5.1 — evidências sugeridas (pendentes)

- `evidencias/screenshots/etapa51_cliente_consenso.png`: recomendação, pareceres e scores.
- `evidencias/screenshots/etapa51_cliente_pausa.png`: alteração de pedido aguardando operador.
- `evidencias/screenshots/etapa51_administracao_aprovacao.png`: retomada e pedido atualizado.
- `evidencias/screenshots/etapa51_administracao_rejeicao.png`: cancelamento rejeitado.
- Traces reais da interface, se necessários, em `evidencias/traces_langsmith/etapa51/`.

Capturar apenas após validação e conferir se não há segredos nos dados.
Não substituir nem misturar as evidências reais das etapas anteriores.
