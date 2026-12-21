# Rastreabilidade — etapa 4

Fonte: requisitos_projeto_langgraph.md, seção 6.

| Requisito | Implementação / evidência | Situação |
|---|---|---|
| Configurar deployment LangServe ou LangGraph Platform | langgraph.json; agent/loja_api.py; experiments/testar_api.py | Manifesto validado; dois runs locais reais success; sem hospedagem remota |
| Observabilidade LangSmith em todo o sistema | Tracing das etapas anteriores, retrieval traceable, grafo/API, Client.evaluate | Experimento real registrado; quatro traces selecionados exportados e conferidos |
| Datasets e avaliadores | experiments/avaliar_etapa4.py (cinco exemplos versionados) | Dataset criado e cinco exemplos avaliados no LangSmith |
| Escolher tipo de avaliação conforme critério | LLM-as-judge independente, referência e heurísticas; revisão humana HITL da etapa 3 | Documentado e testado offline |
| Resposta final, passo individual e trajetória | Quatro métricas de três níveis; JSON com detalhes e médias | 5/5 nas quatro métricas, médias 1,0 |
| Monitorar com tracing | docs/ETAPA4.md §5 e execução real Agent Server instrumentada | Servidor local real testado; LangSmith ativo; sem hospedagem pública |
| Diagnosticar/corrigir erro real observado | Screenshot etapa 1; correção do histórico humano; reteste real CLI; experiments/regressao_juiz.py | Erro real corrigido; regressão real reproduziu CONTRADITA → SUSTENTADA |
| Assistants, threads e runs | SDK experiments/testar_api.py | Dois runs reais success na mesma thread e assistant |
| Supabase/PGVector no lugar do FAISS | sql/shopbot_pgvector.sql, agent/loja_pgvector.py, loja_rag.py | Backend supabase registrado e retrieval real validado |

Não declarar resultados ainda não obtidos. Consultar docs/EVIDENCIAS.md.
