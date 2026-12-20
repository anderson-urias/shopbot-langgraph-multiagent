# Rastreabilidade — etapa 2

Fonte: requisitos_projeto_langgraph.md, seção 4.

| Requisito | Local / evidência | Situação |
|---|---|---|
| Identificar papel especializado com benefício real | docs/ETAPA2.md §1; registro PAPEIS | Implementado e justificado |
| Segundo agente especializado coordenado pelo principal | agent/loja_supervisor.py: três especialistas | Validado em execução real |
| Supervisor com subgraphs delegando e compondo | StateGraph pai, subgrafos, wrappers e sintetizar | Validado no LangSmith |
| Padrão de workflow | docs/ETAPA2.md §2: hierárquico e sequencial | Implementado e validado |
| Comparar outro orquestrador por critérios objetivos | docs/ETAPA2.md §4: OpenAI Agents SDK | Comparação documental concluída |
| Justificar permanência no LangGraph | docs/ETAPA2.md §4 | Justificado |
| Protocolo explícito, memória compartilhada e privada | Tarefa, Relatorio, Evidencia, SupervisorState, SpecialistPrivateState | Validado por testes e tracing |
| Verificação cruzada ou roteamento supervisionado ponta a ponta | experiments/avaliar_supervisor.py | Validado: 3/3 cenários aprovados |

**Evidências:** resultados dos experimentos e traces reais na pasta `evidencias/`.
A execução real demonstrou o repasse correto do preço do Catálogo ao Comercial
e a síntese apoiada pelas duas saídas de ferramenta. Os 15 testes automatizados
passaram. As evidências e screenshots pertinentes devem integrar o relatório final.

A implementação comparativa de um componente em dois frameworks será realizada na
etapa 5, conforme o enunciado.
