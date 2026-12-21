# Etapa 1 — Reimplementação como StateGraph

## Diagnóstico e classificação
O ShopBot original usa LangChain create_agent, que abstrai um ciclo ReAct e opera sobre LangGraph. No espectro estudado na aula 1, não é um LLM Call isolado nem uma Chain puramente linear. Classificamos o comportamento como **Router iterativo/agente ReAct**: o modelo escolhe encerrar ou solicitar ferramentas (roteamento), recebe os resultados e decide novamente. A reconstrução explícita torna a decisão e as transições inspecionáveis.

## Decisões
- MessagesState oferece o reducer add_messages; ShopState acrescenta dados de reflexão.
- Grafo ReAct: START -> preparar -> agent -> tools -> agent (ou END).
- ToolNode executa as 12 ferramentas já existentes; tools_condition escolhe a rota conforme tool_calls.
- SqliteSaver guarda checkpoints no disco, separados por arquitetura; thread_id indexa conversas. A retomada foi testada com novo grafo e conexão. Não confundir isso com isolamento do carrinho, dos pedidos e do perfil: os arquivos originais continuam globais e o isolamento de dados comerciais será tratado antes de expor o sistema.
- Trimming usa contagem aproximada de tokens + começo em HumanMessage para preservar o turno completo. Se o turno atual exceder o limite, não se envia contexto incompleto ao modelo; o usuário recebe um aviso. O histórico permanece íntegro no checkpoint. Os 12.000 tokens configurados são orçamento estimado para mensagens, não a janela total do modelo (há system prompt e schemas de tools).
- Limite de recursão e concorrência de tools em uma chamada. A estratégia de double-texting da etapa 3 ainda não foi implementada.
- Reflexion: agent -> refletir -> revisar -> refletir, com uma revisão por padrão. A revisão não tem tools vinculadas e substitui o rascunho, preservando as chamadas originais no estado. Em falha do juiz ou esgotamento do limite, resposta conservadora. A auditoria da etapa 3/5 deverá ocorrer antes de ações críticas; Reflexion não reverte ações já executadas.
- Gemini é padrão. OpenAI é opção para modelos de chat (agente, juiz, extrator de perfil); embeddings continuam Google/FAISS nessa etapa, para não reconstruir nem recalibrar prematuramente o RAG.
- O prompt foi corrigido para não prometer cálculo de cupom/juros que a ferramenta finalizar_compra ainda não realiza. Nenhuma política ou regra de compra foi criada nesta etapa.
- Não foi ampliado o conjunto de tools; portanto não presumimos benefício de pré-seleção semântica nem latência menor por ordem fixa. Reavaliaremos a necessidade quando houver especialização e evidência.
- O perfil de longo prazo foi preservado; sua atualização no fluxo e isolamento por cliente ainda não foram implementados.

## Executar
1. Python 3.12 foi o ambiente usado para os testes. Instale dependências:
   `python -m pip install -r requirements.txt -c constraints-etapa1.txt`
2. Testes sem APIs: `python -m pytest -q`.
3. Configure o .env (consulte .env.example), preserve a chave Google de embeddings.
4. CLI ReAct: `SHOPBOT_ARCH=react python main.py`.
5. Teste persistência: diga "Meu nome é Ana" e saia. Abra de novo com o mesmo SHOPBOT_THREAD_ID e pergunte "Qual meu nome?". Mude SHOPBOT_THREAD_ID e repita para demonstrar isolamento conversacional. Use dados fictícios; não teste operações de compra com threads distintas enquanto o armazenamento comercial estiver global.
6. CLI Reflexion: `SHOPBOT_ARCH=reflexion python main.py`.
7. Comparação real: `python -m experiments.comparar_arquiteturas`. O script executa as duas arquiteturas com o mesmo conjunto de consultas e ferramentas de leitura, grava resultados, latência, ferramentas, evidências, revisões e avaliação factual externa. Não executa compras.
8. LangSmith: habilite LANGSMITH_TRACING=true, LANGSMITH_PROJECT=shopbot-langgraph e chave LANGSMITH_API_KEY. Não publique segredos ou dados pessoais. Capture os traces gerados.

## Comparação e critério de decisão
O teste controlado usa um modelo dummy que produz uma resposta de prazo errada. ReAct entrega a saída, Reflexion revisa com o parecer do juiz e as evidências; a ferramenta não é repetida. Isso demonstra diferença de controle em teste determinístico, não prova superioridade de um modelo real. A comparação real deve considerar quantidade de respostas sustentadas, aderência às tools esperadas, latência e número de revisões. A hipótese inicial é ReAct como padrão por economia de chamadas, com reflexão/auditoria seletiva em situações críticas. Não crie resultados fictícios; preencha a decisão após executar o experimento.

## Fontes
- INFNET, Arquiteturas Multiagentes com LangGraph, Gabriel Caldas: aula 1 (16/11/2026) e aula 2 (18/11/2026), notebooks e transcrições fornecidos.
- Enunciado da disciplina, requisitos_projeto_langgraph.md.
- Código do ShopBot original, disciplina Criação de Agentes Cognitivos com LangChain.
- LangGraph, documentação e API de ToolNode/tools_condition: https://reference.langchain.com/python/langgraph.prebuilt/tool_node
- OpenAI ChatGPT, assistência no desenho, geração e revisão desta implementação e testes. Cabe ao aluno executar, compreender e validar a solução.

## Diagnóstico de erro real — contexto do juiz factual
Em 20/12/2026, após informar o nome em uma mensagem anterior, o cliente perguntou seu nome e solicitou a adição de um produto ao carrinho. O ReAct lembrou o nome corretamente e executou `adicionar_ao_carrinho`. O juiz classificou o resultado como CONTRADITA (alucinação numérica: false) porque a ferramenta não comprovava o nome. O trace RunnableSequence no LangSmith (captura `evidencias/screenshots/erro_juiz_factual.png`) confirmou que seu input não continha a declaração anterior do cliente. Trata-se de falso positivo provocado por contexto insuficiente, não por falha de persistência.

Correção incremental: separar a seção de histórico de mensagens humanas (autodeclarações e intenções) das evidências de ferramentas (fatos comerciais e operações). O mesmo princípio vale para o juiz externo e o ciclo Reflexion, incluindo revisão. Respostas anteriores do agente não são fontes da verdade. O contexto humano segue o trimming; não há garantia de identidade real do usuário. O teste de regressão usa juiz dummy para verificar passagem de contexto, não para provar o desempenho do LLM real. O aluno executou novamente o CLI real após a aplicação da correção: à pergunta “qual é meu nome?”, o ShopBot respondeu Anderson e recebeu SUSTENTADA, sem tools e sem alucinação numérica. A etapa 4 acrescenta reprodução controlada do incidente completo, sem repetir a escrita.
