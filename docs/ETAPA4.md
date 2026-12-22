# Etapa 4 — Infraestrutura de produção, testes e monitoramento

## 1. Decisões arquiteturais

Aula 6: persistir vetores, expor um grafo, instrumentar e medir a qualidade em
granularidades diferentes. Preservamos as quatro arquiteturas das etapas anteriores.
Agora o backend de RAG é selecionado independentemente de SHOPBOT_ARCH.

| Componente | Antes | Etapa 4 |
|---|---|---|
| Conhecimento | FAISS em memória (vetores recriados) | Supabase PostgreSQL + extensão PGVector |
| Entrada | CLI com SQLite/HITL | CLI mantido + Agent Server representativo somente leitura |
| Observabilidade | Traces e logs | Traces do grafo, ferramentas, retrieval, juiz, experimentos e runs da API |
| Avaliação | Experimentos por arquitetura | Dataset versionado no LangSmith, métricas por resposta, passo, trajetória |

O servidor é uma fatia do Supervisor governado, com os mesmos subgrafos ReAct,
delegação A2A e monitor factual. Seu grafo externo possui input `pergunta` e output
estruturado com `resposta`, relatórios, tarefas e eventos. A lista de tools fica
restrita a catálogo, câmbio e políticas. Nós de autorização e escrita sequer
existem nesta fatia. Os dados comerciais globais (carrinho e pedidos) e a memória
do perfil não são expostos via API. O CLI governado continua sendo o caminho para
escrita com intervenção humana.

## 2. Supabase e PGVector

Execute `sql/shopbot_pgvector.sql` no SQL Editor de um projeto Supabase de sua
propriedade (preferencialmente dedicado ao ShopBot). A tabela
`shopbot_politicas_v1` contém texto, metadados, embedding de 768 dimensões,
corpus_id e chunk_id. O corpus_id é hash do texto, metadados, modelo e dimensão:
mudança nessas entradas exige nova indexação, sem misturar versões antigas.

A extensão PGVector executa busca exata por distância de cosseno com filtro
de corpus. Não criamos HNSW para apenas 11 trechos; a chave primária indexa
o filtro e a identificação de chunks. O RPC retorna 2 vezes a distância de
cosseno, equivalente ao L2 quadrático entre vetores unitários. Isso preserva
a semântica do guardrail do FAISS, mas **não** garante o mesmo limiar:
a dimensionalidade original do FAISS não foi alterada, a versão remota usa
768 dimensões e precisa de recalibração.

Apenas a role de serviço tem acesso à tabela e à função (RLS, REVOKE e
GRANT); não use a chave no navegador. O código utiliza PostgREST via requests
(RPC, upsert) em vez do wrapper de vector store, para manter compatibilidade
com o limiar e dependências já testadas. Erro de rede ou corpus ausente
retorna falha explícita da tool. Não faz fallback automático para FAISS,
não reindexa na inicialização e não deleta corpus anterior.

### Configuração e validação

Na raiz do repositório, com venv ativo:

```bash
python -m pip install -r requirements.txt
LANGSMITH_TRACING=false python -m pytest -q
```

No painel Supabase, copie a Project URL e uma chave de backend secret ou
service_role. Edite o .env local, sem substituir as chaves já funcionais:

```dotenv
SHOPBOT_ARCH=governado
SHOPBOT_VECTOR_STORE=supabase
SUPABASE_URL=https://seu-projeto.supabase.co
SUPABASE_SERVICE_ROLE_KEY=sua-chave-de-backend
LANGSMITH_TRACING=true
LANGSMITH_PROJECT=shopbot-langgraph
# Use o endpoint LangSmith compatível com a região de sua conta.
```

O SQL precisa estar aplicado antes de executar:

```bash
python -m agent.loja_rag --indexar
python -m agent.loja_rag --calibrar
```

Copie o limiar sugerido para RAG_LIMIAR_DISTANCIA no .env e teste:

```bash
python -m agent.loja_rag --consulta "Qual é o prazo do Sedex?"
python -m agent.loja_rag --consulta "Qual é a capital da França?"
```

Esperamos sucesso com evidência do prazo e sem_cobertura para pergunta fora da
base. Se houver sobreposição das distâncias, documente o resultado e não force
um limiar que faça todos os casos parecerem bons. A calibração é um conjunto
de desenvolvimento, não um benchmark independente. O dataset da seção 4 é
uma avaliação de regressão funcional, não uma estimativa imparcial em produção.
Execute `python main.py` para verificar o status remoto e a versão governada.

Para reproduzir as etapas históricas, escolha explicitamente
SHOPBOT_VECTOR_STORE=faiss e use o limiar histórico (0,882 no ambiente do
aluno antes da migração). Não rode escrita histórica simultaneamente ao modo
governado.

## 3. Deployment LangGraph Platform (Agent Server)

`langgraph.json` registra `shopbot_consultas`, a factory do grafo, as
dependências e o arquivo local de ambiente. Usamos Agent Server em vez de
LangServe porque queremos exercitar seus recursos nativos de execução e
checkpointing (Assistants, Threads, Runs). O servidor administra checkpoints
do grafo externo; as consultas internas são independentes por pedido, sem
memória conversacional do cliente no subgrafo.

Terminal 1:

```bash
langgraph dev --no-browser --no-reload
```

Terminal 2, mesmo venv:

```bash
python -m experiments.testar_api
```

O script localiza o Assistant, cria uma Thread e inicia dois Runs distintos
na mesma Thread. `runs.join` espera a execução e `threads.get_state` consulta
o estado persistido pelo servidor. Os dois runs têm estratégia reject para
requisições simultâneas à mesma thread. Confirme status success, resposta
consulta_concluida e rota correta; consulte http://127.0.0.1:2024/docs.

O modo `dev` é servidor de desenvolvimento (não é hospedagem em produção).
Para uma futura construção de imagem, restaure um `.dockerignore` que exclua segredos, ambientes virtuais e dados locais. O manifesto também permite geração de Dockerfile via `langgraph dockerfile
/tmp/shopbot.Dockerfile` e implantação em Agent Server gerenciado. Para
produção real: usar credenciais como variáveis seguras, autenticação e
autorização por usuário/thread, limites de uso, infraestrutura persistente,
monitoramento, retenção de dados e políticas de rede. Não usar --tunnel,
0.0.0.0 ou publicar o servidor dev na internet. Não afirmar que houve
deployment remoto sem fazê-lo. Tracing deve continuar ativado ao testar a API
real; os dados de entrada e estado são visíveis na observabilidade. Usar
somente dados de teste, nunca informações privadas de clientes.

### Alternativa dummy sem credenciais

```bash
SHOPBOT_API_DUMMY=true LANGSMITH_TRACING=false langgraph dev --no-browser --no-reload
# em outro terminal:
LANGSMITH_TRACING=false python -m experiments.testar_api
```

O modo dummy utiliza ferramentas locais, câmbio fictício e juiz simulado;
os textos são marcados DUMMY. Demonstra o mecanismo, não resultados de LLM,
Supabase ou LangSmith reais. Não use os resultados dummy como evidência
de qualidade de produção. Desabilite a variável para o modo real.

## 4. Dataset e avaliadores

`experiments/avaliar_etapa4.py` cria o dataset shopbot-etapa4-consultas-v1
uma vez e verifica que seu conteúdo coincide com os cinco exemplos versionados
no código. Não sobrescreve exemplos alterados. Faz chamadas reais à fatia
de leitura (mesmo grafo da API) com backend Supabase e envia os resultados e
scores ao LangSmith por Client.evaluate; experimentos têm prefixo shopbot-etapa4.

| Granularidade | Avaliador | Critério |
|---|---|---|
| Resposta final | Heurístico (resposta_referencia) | Status, marcadores da referência e preço real nas evidências |
| Resposta final | LLM-as-judge (resposta_factual_llm) | Novo julgamento factual da resposta publicada contra as tools, sem alucinação |
| Passo individual | Heurístico (passos_tools) | Cada ferramenta esperada teve sucesso; no handoff, preço USD provém do produto correto |
| Trajetória completa | Heurístico (trajetoria_a2a) | Ordem das delegações, ciclos A2A completos, ferramentas esperadas, status final |

Os resultados de passos individuais ficam detalhados no comentário e a métrica
é a fração dos passos esperados aprovados em cada exemplo. Rota e ordem são
deliberadamente estritas para este projeto; outras trajetórias equivalentes
podem ser rejeitadas. O LLM-as-judge é independente da chamada do monitor,
mas não necessariamente de outro modelo/família, e tem erro próprio. Os
marcadores lexicais não substituem avaliação semântica humana. Latência
é registrada; preços e câmbio são dinâmicos, por isso não se congela valor
BRL do catálogo no gabarito. Um operador humano deve revisar divergências
e as decisões HITL (evidências etapa 3). Nenhum cenário da etapa 4 faz escrita.

```bash
python -m experiments.avaliar_etapa4
```

No LangSmith: Datasets & Experiments → shopbot-etapa4-consultas-v1 → experimento
shopbot-etapa4-...; abra as colunas dos quatro avaliadores, clique numa linha,
veja Input/Output e trace completo. A média é calculada somente sobre
scores válidos, com denominador avaliado explícito. Falhas e avaliações
ausentes não são escondidas. Preserve `logs/avaliacao_etapa4.json`.

## 5. Monitoramento e erro real

Em 20/12/2026, no CLI real, o juiz marcou CONTRADITA uma resposta correta
que lembrava o nome Anderson e acrescentava um item ao carrinho. O trace
RunnableSequence mostrou que o juiz recebia somente pergunta atual,
resposta e ferramenta de carrinho. A autodeclaração anterior não chegava
ao juiz. Isso causou um falso positivo de alucinação, embora o checkpoint
tivesse preservado o histórico do agente.

Correção entregue na etapa 1 (mantida nas seguintes): passar separadamente
as HumanMessages anteriores; admitir autodeclarações somente como declarações
do cliente, nunca como prova de preço, estoque ou operação. O reteste real
do aluno “qual é meu nome?” recebeu SUSTENTADA sem tools. A screenshot
documenta o erro original; consulte docs/ETAPA1.md. A correção não muda
a autoridade das tools.

```bash
python -m experiments.regressao_juiz
```

O script reproduz os inputs observados do incidente, com e sem histórico
(o juiz atual nos dois casos). Não executa a ferramenta de carrinho.
Espera-se CONTRADITA sem histórico e SUSTENTADA com histórico; registre o
que de fato acontecer e preserve logs/regressao_juiz_etapa4.json e os
dois traces. Isso não recria uma nova falha real nem altera o registro
anterior: é teste controlado de regressão da causa identificada.

Durante o uso da API real, examine Tracing → ShopBotAPI/execução do Agent
Server. Verifique status/latência, tokens/custo, rota, recuperação de
políticas (documentos e distâncias), ferramentas e nó monitorar_saida.
Compare erros/revisao_humana com resultados esperados. Se surgirem falhas
reais, inspecione entrada/saída do nó, preserve trace, corrija, execute de
novo e acrescente caso ao dataset versionado. O servidor de desenvolvimento foi exercitado com APIs reais pelo aluno; hospedagem remota não foi realizada.

## 6. Validação de desenvolvimento

44 testes automatizados passaram sem APIs, incluindo regressões das etapas 1–3,
busca PGVector mockada, validação de permissões e erros, API dummy e critérios
dos avaliadores. Agent Server local iniciou com langgraph-cli 0.5.2; smoke
test dummy realizou dois runs success na mesma thread (políticas e cooperação
Catálogo→Comercial). O CLI gerou o Dockerfile a partir do manifesto. Não
foi construído nem publicado container remoto. Em 20/12/2026 (horário local), a execução real do aluno confirmou:
- Dataset shopbot-etapa4-consultas-v1, experimento shopbot-etapa4-0a37e7db: cinco consultas, backend Supabase; quatro métricas com média 1,0 (5/5 cada), sem erro. Latência no JSON: 10,891 a 25,817 s, mediana 16,576 s; painel LangSmith P50 16,61 s e 46.437 tokens totais. Amostra pequena, não prova ausência de falhas.
- Dois runs success no mesmo Assistant/Thread via servidor local com LLM e tools reais: Sedex (2 a 4 dias úteis, três trechos, distância 0,6257) e Mens Cotton Jacket (US$ 55,99, taxa 5,68, R$ 318,02; Catálogo → Comercial). Ambos consulta_concluida, SUSTENTADA e tarefas A2A completed.
- Regressão: sem histórico CONTRADITA; com a autodeclaração SUSTENTADA, alucinação numérica false nas duas avaliações. Não foi repetida a escrita original.
- Limitação observada: a síntese oferece adicionar produto ao carrinho mesmo na fatia somente leitura. Não houve alteração indevida; a comunicação deve explicitar o escopo.
- JSONs reais analisados: evidencias/avaliacoes/avaliacao_etapa4.json, api_etapa4.json e regressao_juiz_etapa4.json. Quatro traces exportados e conferidos em 21/12/2026: dois runs do Agent Server e dois cenários de regressão com/sem histórico, organizados conforme docs/EVIDENCIAS.md. Screenshots complementares serão reunidas na revisão final. Não afirmar hospedagem pública.

## 7. Fontes

- Infnet, Arquiteturas Multiagentes com LangGraph, notebook aula 6, blocos 1–4;
  enunciado seção 6.
- LangChain: https://docs.langchain.com/langsmith/application-structure
- LangChain: https://docs.langchain.com/langsmith/use-threads
- LangChain: https://docs.langchain.com/langsmith/manage-datasets
- Supabase: https://supabase.com/docs/guides/ai/vector-columns
- OpenAI ChatGPT: assistência de implementação, revisão e testes em 20/12/2026.
  O aluno deve executar, examinar os resultados e justificar as decisões.
