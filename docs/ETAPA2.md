# Etapa 2 — Composição multiagente

## 1. Evolução do ShopBot

A etapa 1 reconstruiu o agente único (ReAct) e comparou Reflexion. O agente tinha uma única
persona com 12 ferramentas. A etapa 2 preserva ambas as versões e oferece uma terceira:
`SHOPBOT_ARCH=supervisor`. Nenhuma dependência nova é necessária.

O domínio e as funções existentes não mudam. Há agora três especialistas, coordenados
por um Supervisor que decide a ordem de atuação e produz a resposta final.

| Papel | Ferramentas disponíveis | Benefício concreto |
|---|---|---|
| Catálogo | `buscar_produtos_catalogo` | Foco em IDs, identificação e preços USD; não pode modificar pedidos. |
| Comercial | Conversão de moeda, carrinho e pedidos (10 ferramentas) | Reutiliza preço/ID encontrados e concentra operações comerciais. |
| Políticas | `consultar_politicas_loja` (RAG) | Isola consulta à documentação oficial; não possui ferramentas de escrita comercial. |
| Supervisor | Nenhuma ferramenta direta | Decide delegação e compõe uma resposta com as evidências. |

Todos podem usar o mesmo modelo de linguagem (Gemini, ou OpenAI pela variável
`LLM_PROVIDER`). A especialização é definida pelas instruções, ferramentas e contexto,
não pela obrigatoriedade de modelos diferentes.

## 2. Arquitetura e workflow

```mermaid
flowchart TD
  A([START]) --> P[Preparar turno]
  P --> S[Supervisor]
  S -->|catalogo| C[Subgrafo Catálogo]
  S -->|comercial| V[Subgrafo Comercial]
  S -->|politicas| R[Subgrafo Políticas]
  C --> S
  V --> S
  R --> S
  S -->|finalizar| F[Sintetizar]
  F --> Z([END])
```

O padrão principal é **Supervisor (hierárquico)**. Há sequenciamento dinâmico de tarefas
dependentes: catálogo encontra preço em USD → comercial usa o preço para a conversão →
supervisor reúne as duas evidências. Cada especialista tem um ciclo ReAct próprio
(`agent → tools → agent`), utilizando `StateGraph`, `ToolNode` e `tools_condition`.

Implementação em `agent/loja_supervisor.py`, seguindo o exemplo Supervisor + wrapper de
estado privado do notebook da aula 3: a LLM estruturada com `DecisaoSupervisor` (Pydantic)
seleciona uma aresta de um conjunto finito de destinos. Cada wrapper traduz o estado
global em entrada do subgrafo, chama o subgrafo compilado e devolve um relatório.
O código impede a mesma delegação duas vezes no turno e limita o ciclo de tools de
cada especialista a quatro rodadas. Não há execução paralela dos especialistas.

## 3. Protocolo de cooperação e memória

- Registro de papéis: `PAPEIS` e `distribuir_ferramentas`. O código restringe a vinculação
  das ferramentas de cada especialista, não somente o prompt.
- Tarefa (`Tarefa`): `task_id` (único no turno), remetente Supervisor, destinatário,
  descrição, motivo, status pending e timestamp UTC.
- Relatório (`Relatorio`): mesmo task_id, remetente especialista, destinatário Supervisor,
  descrição, motivo, status done/error, resultado, evidências de tools e timestamp.
  Done indica conclusão do processamento, não garantia de acerto factual; error marca
  falhas explícitas das tools. Exceções não tratadas interrompem a execução.
- Evidência: ferramenta, argumentos, saída efetivamente retornada e status.
  Especialistas subsequentes recebem os relatórios anteriores por meio do Supervisor.
- Memória compartilhada: `SupervisorState.messages` (diálogo cliente/resposta final)
  e `relatorios` do turno; o checkpointer SQLite do pai persiste por thread em
  `data/checkpoints_supervisor.sqlite3`. O nó preparar reinicializa relatórios, destino
  e delegação a cada novo turno. O diálogo passa pelo trimming da etapa 1.
- Memória privada: `SpecialistPrivateState.private_messages` (tarefas, chamadas e
  resultados durante a execução daquele especialista). Cada delegação começa com um
  estado novo, sem checkpoint privado (`checkpointer=False`). Apenas relatório e
  evidências cruzam a fronteira; a sequência interna de mensagens não se torna
  histórico público. Tracing pode registrar mensagens privadas para auditoria: isolamento
  de estado não significa sigilo perante observadores autorizados.
- O catálogo, RAG e armazenamento comercial continuam sendo as fontes de verdade
  externas. O carrinho e os pedidos locais não são isolados por thread nesta versão.
  A memória de perfil anterior continua como estava; este protocolo não implementa
  novo armazenamento de longo prazo.

## 4. Comparação objetiva de orquestradores

Comparação arquitetural qualitativa, baseada em recursos documentados, não benchmark
de desempenho. A alternativa escolhida é OpenAI Agents SDK, que também oferece
orquestração por código e por LLM.

| Critério verificável | LangGraph (implementado aqui) | OpenAI Agents SDK (documentação) |
|---|---|---|
| Representação do fluxo | Nós, canais de estado e arestas explícitas via StateGraph. | Agent/Runner; gestão por chamadas a agentes como tools, handoffs ou código Python. |
| Supervisor compõe resultado | Wrappers de subgrafos retornam relatórios e arestas levam à síntese. | Agent.as_tool permite um agente gerente chamar especialistas e continuar responsável pela resposta. Handoffs transferem o controle. |
| Estado/persistência | Checkpointer por thread; SQLite já implementado na etapa 1. | O SDK oferece mecanismos de sessões/contexto e execução; o protocolo de estados deste projeto teria de ser adaptado a esses mecanismos. |
| Controle da terminação | Arestas e guardas de repetição explícitas, limites por grafo. | Limites de execução e fluxo por código/Runner; não exige representar a aplicação como StateGraph. |
| Observabilidade | LangSmith já configurado e testado pelo aluno, com trajetória dos nós e tools. | Tracing integrado de chamadas a modelos, tools, handoffs e guardrails. |
| Reutilização da base | Mantém tools LangChain, RAG, callbacks, checkpointer e experimentos existentes. | A migração requer adaptadores e nova composição de agentes; não foi medida nem executada nesta etapa. |
| HITL / fluxo futuro | Checkpoints e interrupt/resume ajustam-se à etapa 3. | Possui mecanismos de interrupção/aprovação; o estado e a retomada seguiriam o modelo do SDK. |

**Decisão:** permanecer com LangGraph devido ao requisito acadêmico de StateGraph,
à reutilização da base funcional e ao controle explícito do fluxo de compras. O custo é
mais código de estado, roteamento e transições. Não se afirma que LangGraph é mais
rápido, mais barato ou superior em todos os cenários. O SDK é uma alternativa legítima
para coordenação compacta via agentes como ferramentas. A implementação comparativa
de um componente em dois frameworks fica para a etapa 5, conforme enunciado.

## 5. Avaliação do roteamento supervisionado

```bash
LANGSMITH_TRACING=false python -m pytest -q
python -m experiments.avaliar_supervisor
SHOPBOT_ARCH=supervisor python main.py
```

Os testes dummy não usam APIs e verificam separação, percurso, callbacks, fluxo de preço,
limite de repetição e persistência. O experimento usa modelos e ferramentas reais, mas
somente catálogo, conversão e RAG (não cria pedidos nem altera carrinho).
Testa uma consulta de catálogo, uma de política e uma consulta composta sobre Mens Cotton
Jacket. Compara a rota esperada com a observada, confere ferramentas e avalia a resposta
com o juiz factual. No caso composto, verifica também se o valor USD retornado pela
busca foi exatamente o argumento e o valor USD registrado pela tool de conversão.
Esse é o cenário de roteamento supervisionado ponta a ponta escolhido (alternativa
à verificação cruzada exigida pelo enunciado). O resultado comercial em BRL depende
de dois especialistas, e não de uma resposta isolada do Catálogo.

### Resultados obtidos em 20/12/2026

| Cenário | Roteamento observado | Veredito factual | Latência |
|---|---|---|---:|
| Catálogo | Catálogo | SUSTENTADA | 20,423 s |
| Políticas | Políticas | SUSTENTADA | 11,021 s |
| Cooperação | Catálogo → Comercial | SUSTENTADA | 17,205 s |

Os 15 testes automatizados passaram (9 anteriores e 6 novos). Os três cenários reais
atenderam a todos os critérios de avaliação, com roteamento correto, ferramentas esperadas
e sem alucinações numéricas.

A execução supervisionada foi confirmada no LangSmith: o agente Comercial recebeu
o relatório do Catálogo e usou o preço de US$ 55,99 como argumento da ferramenta
de conversão, obtendo R$ 317,46 (cotação de R$ 5,67 por dólar). O Supervisor
compôs a resposta final a partir das evidências de ambos os especialistas.

A comparação das duas traces reais da mesma consulta (ReAct e Supervisor) mostrou
duas e oito chamadas à LLM, respectivamente, excluindo a avaliação factual externa.
O resultado evidencia maior número de chamadas associado à coordenação nesse cenário,
sem constituir um benchmark conclusivo de custo ou latência.

Evidências (na pasta do projeto):

- `evidencias/traces_langsmith/etapa2/etapa2_cooperacao_supervisor.json`
- `evidencias/traces_langsmith/etapa2/etapa2_auditoria_factual.json`
- `evidencias/avaliacoes/avaliacao_etapa2.json`

Os resultados validam os cenários avaliados, mas não garantem ausência de falhas
em outros contextos. A avaliação factual não garante completude absoluta.

## 6. Limitações e etapas seguintes

Separação de capacidade reduz ferramentas expostas a cada papel, mas não é autorização
de ações nem isolamento de dados multiusuário. Guardrails em prompt não são garantia de
segurança. A etapa 3 tratará intervenção humana e estratégia de concorrência. Cada
especialista é acionado no máximo uma vez por turno; perguntas que precisem revisitar
um especialista podem ficar incompletas. Falha durante uma operação comercial não
justifica repetir a operação às cegas; verificar carrinho/pedidos. O subgrafo privado
não é retomável no meio da execução nesta etapa. Há maior número de chamadas de LLM
que no ReAct monolítico; a comparação de custo/latência real demanda dados. A política
de síntese depende do modelo e do juiz, portanto ainda há risco de roteamento equivocado
ou de afirmações sem evidência. Não se anuncia prontidão para produção.

## 7. Fontes e autoria

- Infnet. Arquiteturas Multiagentes com LangGraph. Notebook da aula 3, seções de
  Supervisor, subgraphs, seleção de orquestradores e protocolo de cooperação; enunciado
  do projeto (etapa 2).
- LangChain. Documentação LangGraph: Subgraphs e Persistence.
  https://docs.langchain.com/oss/python/langgraph/use-subgraphs
  https://docs.langchain.com/oss/python/langgraph/persistence
- OpenAI. Agents SDK for Python: Agent orchestration, Tracing.
  https://openai.github.io/openai-agents-python/multi_agent/
  https://openai.github.io/openai-agents-python/tracing/
  https://openai.github.io/openai-agents-python/sessions/
  https://openai.github.io/openai-agents-python/human_in_the_loop/
  https://openai.github.io/openai-agents-python/ref/run/
- OpenAI ChatGPT. Apoio à elaboração da arquitetura, implementação, testes e documentação
  (20/12/2026). Decisões de escopo aprovadas pelo aluno; execução e validação a cargo do aluno.
