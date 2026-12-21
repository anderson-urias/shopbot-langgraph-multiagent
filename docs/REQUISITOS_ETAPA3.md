# Rastreabilidade — etapa 3

Fonte: requisitos_projeto_langgraph.md, seção 5.

| Requisito | Local / evidência | Situação |
|---|---|---|
| Troca segundo convenções A2A, cards e negociação assíncrona | agent/loja_a2a.py; nós a2a_enviar, a2a_negociar, a2a_complementar e wrapper; histórico de tarefas | Validado nas quatro execuções reais; transporte interno, sem servidor A2A |
| Avaliar aplicabilidade ACP | docs/ETAPA3.md §3 | Avaliado; conclusão negativa fundamentada |
| Saída estruturada | RespostaGovernada; CLI e monitor | Validado por testes, JSON e terminal |
| Interrupt, authorize, resume; aprovar, rejeitar e editar | Governanca.autorizar, executar_autorizada, ControladorGovernado.retomar | Validado em execução real: aprovação, rejeição e edição; retomada SQLite testada |
| Estratégia de concorrência/double-texting | ControladorGovernado, REFUSE, lock, checkpoint pendente | Double-texting rejeitado nos 3 cenários comerciais; lock testado |
| Guardrails preemptivos, monitores e fallback humano | Whitelist, propostas, máscara PII, monitor, snapshot, ledger, revisão humana | Implementado e testado |
| Análise de riscos específica | docs/ETAPA3.md §6 | Documentada |
| Streaming quando pertinente | ControladorGovernado: stream_mode=updates | Validado no terminal; progresso em vez de tokens não auditados |

**Evidências:** 4/4 cenários reais aprovados em 20/12/2026, com checkpoint
humano exercitado no experimento e no CLI normal. Resultado analisado:
`evidencias/avaliacoes/avaliacao_etapa3.json`. As exportações de pausa e retomada foram preservadas pelo aluno em evidencias/traces_langsmith/etapa3/.
Os 35 testes automatizados no ambiente de desenvolvimento passaram.
A análise específica de riscos e limitações permanece em docs/ETAPA3.md §6.
