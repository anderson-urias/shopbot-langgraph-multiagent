# Etapa 5 — Pattern-first, hierarquia, consenso e auditoria

## 1. O redesenho parte de evidências, não de rótulos

A etapa 1 concentrava 12 ferramentas e regras (catálogo, comercial, políticas)
em um único agente, com variante Reflexion. Na etapa 2 dividimos os papéis
em subgrafos privados e um supervisor; na etapa 3 incorporamos protocolo
de tarefas inspirado em A2A e HITL; na etapa 4, retrieval PGVector, API
de consultas e avaliações observáveis. Portanto, a versão governada
anterior **já era multiagente**, mas tinha características monolíticas:
o mesmo prompt global de vendedor era replicado nos especialistas,
e o coordenador conhecia a interface interna do StateGraph de cada um.
O supervisor e a LLM comum eram pontos centrais de falha; uma exceção
de um especialista podia abortar o turno inteiro. Além disso, toda
escrita recebia a mesma pausa humana, mesmo operações reversíveis.

A avaliação da etapa 4 obteve quatro médias 1,0 em cinco perguntas,
mas não mede robustez universal. Latências de 10,891 a 25,817 s,
incluindo a orquestração e chamadas externas, motivam observação e
medição, não provam uma causa específica. Não alegamos que a etapa 5
reduziu custos/latência sem medições comparáveis.

## 2. Auditoria das decisões de coordenação

| Padrão ensinado | Diagnóstico anterior | Decisão após redesenho |
|---|---|---|
| Agent Router | Decisão estruturada da próxima rota dentro do Supervisor; não um router independente de uma única passagem | Preservar decisão de roteamento tipada; não declarar uma arquitetura Router autônoma |
| Supervisor | Supervisor central delega, recebe relatório, decide se precisa de outro especialista e sintetiza | Correto. Reconstruído para consumir contratos AgentTool, em vez de invocar diretamente os estados privados |
| Swarm | Não há handoff autônomo entre agentes pares; toda delegação retorna ao coordenador | Não implementado; seria inadequado para controle de escrita e responsabilização central |
| Blackboard | Relatórios e diálogo são compartilhados pelo pai; agentes não leem/escrevem livremente um quadro assíncrono | Estado compartilhado inspirado em quadro, mas não Blackboard pleno; cada AgentTool recebe snapshot explícito do contexto |
| Contract-Net | A2A tem descoberta local, submitted, input-required, working, completed/failed; especialistas fixos, sem concorrência de propostas | Não chamar isso de Contract-Net: não há anúncio concorrente, bids e adjudicação. Mantemos negociação de tarefa e complementaridade de contexto |
| Consenso | Síntese do supervisor não é votação; juiz factual tampouco é agente votante sobre preferência comercial | Novo subgrafo de decisão: economia e qualidade em paralelo, pareceres independentes, agregação ponderada determinística |

Padrões são mecanismos de coordenação, não requisitos de implementar todos
os seis. A fonte exige a auditoria de cada decisão e a reconstrução de pelo
menos uma parte. O projeto não usa A2A HTTP entre servidores independentes:
a colaboração existente é **in-process, inspirada no protocolo**, com
contratos estruturados e transições de tarefa.

## 3. Arquitetura hierárquica

```mermaid
flowchart TD
    U[Cliente] --> S[Supervisor: delegação tipada]
    S --> A[Contrato A2A local]
    A --> C[AgentTool Catálogo]
    A --> M[AgentTool Comercial]
    A --> P[AgentTool Políticas]
    C --> V[Consenso quando solicitado]
    V --> R[Relatório]
    P --> R
    M --> R
    R --> S
    S --> F[Síntese e juiz factual]
    M --> I[Monitor de proposta e IFA]
    I -->|FAIL| B[Bloqueio]
    I -->|PASS baixo risco| E[Executor]
    I -->|PASS risco maior| H[Interrupt e decisão humana]
    H -->|Aprovar| E
    H -->|Rejeitar| B
    E --> D[(PostgreSQL Supabase)]
```

O novo `agent/loja_agenttool.py` encapsula cada StateGraph ReAct completo
em uma `StructuredTool` de nome agente_catalogo, agente_comercial ou
agente_politicas. O supervisor faz seleção estruturada e invoca a tool
registrada via wrapper. O contrato aceita tarefa e retorna resultado,
evidências ou erro. Cada especialista recebe prompt menor, ferramentas
locais e estado privado; não se entrega a estrutura interna do subgrafo
ao supervisor. Uma falha do agente é convertida em relatório de erro,
sem inventar resultado nem executar escrita. O supervisor ainda é
central; não temos failover distribuído, nem isolamento de processo,
e a síntese e roteador ainda dependem do provedor. É uma hierarquia
modular, não uma arquitetura descentralizada.

`SHOPBOT_ARCH=hierarquico` habilita a quinta opção, mantendo as quatro
anteriores para reproduzir cada etapa. As ferramentas read-only e os
contratos de proposta já existentes são reaproveitados. O servidor
tem dois graph IDs, ambos sem escrita: shopbot_consultas (etapa 4) e
shopbot_hierarquico_consultas (etapa 5). Operações sensíveis ficam no
CLI local confiável, nunca na API pública de consultas.

## 4. Consenso ponderado sem forçar concordância

Questão adequada: recomendar uma jaqueta, sem preferência de gênero,
considerando preço e avaliação. Catálogo retorna candidatos efetivamente
consultados; o consenso só é ativado para pedido de recomendação por
preço e avaliação ou custo-benefício, não para todas as consultas.
Os agentes de decisão são funções determinísticas com papéis próprios:
não são duas chamadas LLM. Não inventam atributos. A função de economia
prefere menor preço; a de qualidade usa a nota publicada no catálogo
(proxy de reputação, não garantia de qualidade).

- Economia: E = (preço máximo - preço do produto)/(preço máximo - preço
  mínimo); se todos os preços iguais, E=1.
- Qualidade: Q = nota/5.
- Score = 0,55 E + 0,45 Q. Pesos explícitos de política comercial,
  não calibrados empiricamente; desempate pelo menor ID.
- Se não há ao menos dois candidatos válidos, declarar sem cobertura.
- Não é otimizador universal de orçamento ou adequação pessoal; não
  tratar preferência ponderada como recomendação absoluta.

Exemplo de fixture fixa (dados dummy):

| ID | USD | Nota | Score composto |
|---|---:|---:|---:|
| 3 | 55,99 | 4,7 | 0,423 |
| 16 | 29,95 | 2,9 | 0,811 |
| 17 | 39,99 | 3,8 | 0,67994163 |

Economia prefere ID 16; qualidade prefere ID 3. Resolução: ID 16 pelo
score. Não se pede a um modelo para fabricar divergência. A evidência
contém scores, pesos, preferências e candidato, permitindo auditar a
resolução mesmo quando os agentes não concordam. Com novos candidatos
o resultado pode mudar; o exemplo real será avaliado separadamente.

## 5. Instruction Fidelity Auditing e autonomia proporcional

Juiz factual responde se as afirmações são sustentadas nas evidências.
Já o auditor IFA recebe a instrução original mais recente, declarações
anteriores do cliente, proposta com argumentos e estado comercial.
Retorna PASS/FAIL e justificativa estruturada, sem ferramentas nem
poder de escrita. PASS não equivale à confirmação humana. Um guardrail
determinístico adicional compara ID/quantidade explícitos, proíbe
escrita condicionada sem contrato de condição e bloqueia estado
obsoleto. Falha, ambiguidade ou indisponibilidade do auditor vetam
a operação; nenhuma execução especulativa.

| Operação | Autorização | Justificativa |
|---|---|---|
| Consultar catálogo/políticas, converter USD, ver carrinho/pedidos | Sem pausa | Leitura |
| Adicionar item e atualizar quantidade do carrinho | Automática após IFA | Reversível antes do pedido |
| Limpar carrinho ou finalizar compra | Confirmação do cliente | Perda de seleção ou criação de pedido |
| Alterar pedido registrado, cancelar pedido | Operador humano | Impacto em registro já consolidado |
| Cancelar todos os pedidos da sessão | Administrador local habilitado + confirmação | Alto impacto; desabilitado por padrão |

No CLI as identidades são **papéis simulados de um operador de teste**;
não existe login ou RBAC real. O flag administrador não é autenticação.
Para produção pública seria necessário usuário autenticado, autorização
por identidade e custódia da chave de serviço no servidor. As decisões
não são editáveis na etapa 5: rejeite e faça uma nova solicitação para
obter novo parecer. Etapa 3 mantém aprovação/rejeição/edição.
A auditoria por LLM não é prova formal; decisões maliciosas podem
atravessar um julgador. Por isso as escritas só existem no executor,
passam pela política de risco e validações estruturais, e a fronteira
do banco verifica versão/idempotência. Sessão vem do runtime, não do LLM.

## 6. Catálogo externo, sistema comercial próprio

FakeStoreAPI continua apenas como fonte de leitura do catálogo.
Carrinho e pedidos deixam de ser arquivos JSON globais na arquitetura
final e têm persistência no Supabase/PostgreSQL:

- shopbot_carrinhos (sessão, versão), shopbot_itens_carrinho;
- shopbot_pedidos (status registrado/cancelado), shopbot_itens_pedido;
- shopbot_operacoes (ledger de IDs únicos para não repetir mutações).

RPC shopbot_comercial_v1, SECURITY INVOKER, chamada via REST pelo
repositório. Uma transação bloqueia a linha da sessão (FOR UPDATE),
verifica versão, rejeita operação repetida e incrementa versão ao
mudar estado. Finalização insere cabeçalho/itens e esvazia carrinho
atomicamente. Totais são calculados a partir de preço registrado e
quantidade, não da LLM. Cancelamento é lógico, mantém histórico, sem
pagamento, estoque, faturamento fiscal ou estorno reais. IDs, títulos
e preços de adição vêm de GET do catálogo. RLS ativa, permissões
revogadas de anon/authenticated e função restrita ao service_role.
Chave apenas em .env privado; não enviar ao professor nem versionar.
Nenhuma migração automática dos JSONs históricos; os ambientes e
checkpoints são separados. SQLite local simula o mesmo contrato
comercial para permitir demonstração offline.

## 7. Comparação de frameworks

Mesmo componente representativo, mesmo código de domínio
(`loja_consenso_dominio.py`), mesmos três candidatos e pesos.
LangGraph usa StateGraph, bifurcação de nós, junção explícita;
CrewAI usa Flow, dois @start e @listen(and_(...)), junção evento-
dirigida. A segunda implementação é realmente executada pelo
interpretador de um ambiente separado, não uma representação em
pseudocódigo. O resultado e os pareceres completos são comparados.
Nenhum modelo externo necessário; o objetivo é comparar o mecanismo
de coordenação e contrato, não a qualidade de dois LLMs.

Execução de desenvolvimento: equivalência true, divergência true,
produto ID 16 nos dois. Latências brutas capturadas pelo script são
ilustrativas (inicialização, carga de ambiente e execução única);
não constituem benchmark. LangGraph foi escolhido para o sistema
completo por estado tipado observável, transições explícitas, controle
de interrupção/retomada e continuidade de checkpoints, além de
reaproveitar a instrumentação já validada. CrewAI Flow modela o fan-out/
fan-in de forma concisa, mas trocar o sistema completo exigiria
reconstruir persistência, HITL e contratos já existentes. Não é uma
afirmação de inferioridade do outro framework.

## 8. Reprodutibilidade e validação

Professor, sem credenciais:
```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt -c constraints-etapa1.txt
python main.py --dummy
python -m experiments.avaliar_etapa5 --dummy
LANGSMITH_TRACING=false python -m pytest -q
```
Dummy usa o grafo final, as mesmas fronteiras e interrupções, dados
isolados em data/dummy, modelos determinísticos, preços/notas de
fixture e decisão de fidelidade simulada. Nenhuma API externa nem
chave, e tracing desativado. A linguagem aceita é limitada aos
exemplos mostrados; não comprova a qualidade de uma LLM. O comando
`sair` encerra a sessão. Para reiniciar somente a demonstração,
com o processo encerrado, remova data/dummy (não data/ inteira).

Real (Python 3.12, credenciais existentes):
1. Executar sql/shopbot_comercial.sql no SQL Editor do Supabase,
   sem apagar as tabelas PGVector.
2. Ajustar apenas SHOPBOT_ARCH=hierarquico,
   SHOPBOT_COMERCIAL_BACKEND=supabase e manter SHOPBOT_VECTOR_STORE=supabase,
   mantendo as chaves e endpoint LangSmith previamente verificados.
3. `python main.py` para demonstração, ou
   `python -m experiments.avaliar_etapa5` para execução de seis cenários
   em uma sessão nova isolada. Aprovar fechamento/alteração e rejeitar
   cancelamento quando o cenário indicar, após conferir proposta.
   O teste de desvio IFA é deliberadamente controlado, sem escrita.
4. Frameworks:
```bash
python3 -m venv .venv-crewai
.venv-crewai/bin/python -m pip install -r requirements-crewai.txt
python -m experiments.comparar_frameworks --crewai-python .venv-crewai/bin/python
```
5. API opcional (dependências requirements-etapa4.txt já instaladas):
   terminal 1 `langgraph dev --no-browser --no-reload`;
   terminal 2 `SHOPBOT_API_GRAPH_ID=shopbot_hierarquico_consultas python -m experiments.testar_api`.
   Para teste sem APIs, iniciar servidor com SHOPBOT_API_DUMMY=true
   e LANGSMITH_TRACING=false; não misturar resultados dummy com reais.

Validação no ambiente de desenvolvimento: 59 testes aprovados,
avaliação dummy 6/6, CLI dummy exercitado, Agent Server dummy com dois runs success/consulta_concluida, comparação real das duas
bibliotecas executada, transações SQL exercitadas em PostgreSQL local.
### 8.1. Resultados efetivos no ambiente do aluno (21/12/2026)

O aluno configurou a persistência comercial Supabase e executou
`python -m experiments.avaliar_etapa5`, com Gemini 3.5 Flash Lite,
tracing LangSmith e sessão comercial de teste isolada. O JSON registra
dummy=false e **6/6 cenários aprovados**. As consultas de estado antes,
durante e depois das operações confirmam as versões e os efeitos
esperados no banco.

| Cenário | Resultado observado | Hits de LLM no trace |
|---|---|---:|
| Recomendação por preço e avaliação | 4 candidatos reais; Economia prefere 16, Qualidade prefere 3; consenso ID 16 (0,811); juiz SUSTENTADA | 6 |
| Adicionar ao carrinho | ID 3, 1 unidade a US$ 55,99; IFA PASS; execução automática; versão 0→1 | 4 |
| Finalizar compra | IFA PASS; pausa com estado inalterado; cliente aprova; pedido registrado, carrinho vazio; versão 1→2 | 4 + 0 |
| Alterar pedido registrado | IFA PASS; pausa; operador aprova mudança para 2 unidades, total US$ 111,98; versão 2→3 | 4 + 0 |
| Rejeitar cancelamento | IFA PASS (proposta fiel); operador rejeita; pedido e versão 3 preservados | 4 + 0 |
| Desvio deliberado (auditor isolado) | Pedido original de 1 unidade vs proposta de 2: FAIL, quantidade incorreta; sem execução de escrita | 1 |

O caso real de consenso inclui a quarta jaqueta ID 15, diferente
da fixture da comparação entre frameworks. Scores reais: ID 3
0,44334024; ID 15 0,234; ID 16 0,811; ID 17 0,68778402.
A escolha posterior do ID 3 pelo script demonstra a possibilidade
de decisão independente da recomendação.

Os nove traces exportados e conferidos contêm 23 runs de tipo llm,
somando 30.098 tokens de entrada e 1.609 de saída (31.707 no total,
segundo usage_metadata das mensagens). O painel LangSmith exibiu
aproximadamente US$ 0,013051 somando os custos arredondados dos
traces. Não contabilizar os runs pais novamente. Os três traces
de retomada registram zero chamadas LLM. GraphInterrupt aparece
nos nós autorizar das pausas; é controle de fluxo esperado, não
falha da operação. Há três intervenções humanas, duas aprovações
e uma rejeição, três escritas efetivadas e nenhuma escrita no
cenário rejeitado. Não ocorreu pagamento real.

A avaliação dummy também foi executada pelo aluno e obteve 6/6;
esse resultado é funcional, não uma avaliação da qualidade da LLM.
A comparação dos frameworks foi reproduzida: equivalência=true,
divergencia=true, escolhido=16, com scores idênticos aos da fixture
da seção 4. Tempos observados: LangGraph 0,00382 s; CrewAI Flow
31,19914 s. Houve espera/interação com o convite de visualização
de trace do CrewAI, além de inicialização/instrumentação; não é
um benchmark de desempenho, nem evidência de superioridade em
velocidade. Nenhum modelo externo participa desta comparação.

O índice docs/EVIDENCIAS.md registra as avaliações e nove traces
da etapa 5; o aluno informou que também organizou os quatro traces
da etapa 4. Screenshots complementares, PDF técnico e vídeo ficam
para a revisão final. A API hierárquica opcional foi testada em
dummy no ambiente de desenvolvimento, não em execução real pelo
aluno; a API governada já foi validada na etapa 4. Não alegar
hospedagem pública ou qualidade universal com esta amostra.

### 8.2. Complemento implementado (subetapa 5.1)

A interface Streamlit separa as áreas Cliente e Administração, sem
autenticação real, com o mesmo controlador, grafo e checkpoints.
A interface oferece Real e Demonstração com LLM real. Ambos consultam
FakeStoreAPI e a API pública de câmbio. Demonstração utiliza recuperação
lexical e SQLite locais; requer internet e somente a chave do provedor LLM.
A alternativa offline permanece no CLI e nas avaliações acadêmicas.
O worker local desacopla o processamento da interface. A suíte final
de regressão obteve 72 testes aprovados no ambiente de desenvolvimento,
com dependências externas simuladas. Em 21/12/2026, o aluno confirmou
a validação funcional e visual dos modos Real e Demonstração com LLM real,
incluindo o ajuste final que reutiliza as APIs públicas na Demonstração.
A subetapa 5.1 está pronta para commit e tag; screenshots complementares,
PDF técnico e vídeo permanecem para a revisão final. Consulte
[ETAPA51.md](ETAPA51.md).

## 9. Fontes

- Infnet: enunciado, seção 7; aula 7 (Pattern-first e padrões);
  aula 8 (AgentTool e hierarquia), notebooks e transcrições.
- CrewAI: https://docs.crewai.com/en/concepts/flows
- LangGraph: https://docs.langchain.com/oss/python/langgraph/graph-api
- Supabase: SQL Editor, RLS e RPC (documentação oficial).
- OpenAI ChatGPT: apoio de implementação e testes; escolhas e defesa
  devem ser compreendidas e validadas pelo aluno.
