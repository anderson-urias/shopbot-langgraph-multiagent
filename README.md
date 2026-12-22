# ShopBot — Assistente Multiagente de E-commerce (evolução em andamento)

O ShopBot é um assistente de e-commerce com interface web e CLI que consulta produtos, auxilia no carrinho e responde dúvidas sobre as políticas da loja. O projeto usa LangChain/LangGraph, Google Gemini, ferramentas externas, RAG com Supabase/PGVector (FAISS histórico) e auditoria das respostas.

## Interface visual (etapa 5.1)

Com Python 3.12 e o venv principal ativo, instale e execute:

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Abra http://localhost:8501. O aplicativo começa em **Real · serviços
configurados**, com o .env completo da etapa 5. Selecione
**Demonstração · LLM real** com apenas a chave Gemini ou OpenAI
(FakeStoreAPI e câmbio online, políticas por busca lexical e SQLite locais).
O modo Demonstração requer internet, mas dispensa credenciais de Supabase
e LangSmith. A alternativa offline
acadêmica permanece no CLI e nos scripts de avaliação, não na interface. A barra lateral separa
Cliente de Administração; confirmação de compra é do cliente, alterações
e cancelamentos de pedidos registrados são do operador. A interface
reutiliza o grafo hierárquico e os checkpoints, sem alterar os modos do
CLI. O processamento ocorre em segundo plano, com mensagem imediata e
progresso real do grafo; respostas só aparecem após validação. Trata-se
de uma simulação local de papéis, sem autenticação.
Veja [docs/ETAPA51.md](docs/ETAPA51.md) para configuração, roteiro e limites.

## Execução rápida do CLI para avaliação (sem chaves)

Python 3.12, Linux. A variante final possui um modo offline que não
requer conta, conexão externa nem arquivo .env.

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
python main.py --dummy
```

Digite, por exemplo: `Recomende uma jaqueta considerando preço e avaliação.`,
`Adicione exatamente 1 unidade do produto ID 3 ao meu carrinho.`,
`Finalize a compra.` (aprovar ou rejeitar), `Mostre meus pedidos.` e `sair`.
O modo dummy simula LLM, catálogo e RAG, mas executa o StateGraph, AgentTools,
consenso, guardrails, checkpoints, HITL e persistência local. Não é
evidência de qualidade de modelo ou execução real. Dados em data/dummy,
separados dos dados reais. Também: `python -m experiments.avaliar_etapa5 --dummy`.

Para execução real, siga [docs/ETAPA5.md](docs/ETAPA5.md), em particular o
SQL comercial para Supabase e a configuração privada do .env.

## Pré-requisitos e configuração

Use Python com `pip` e uma chave da API Google Gemini. Na raiz do projeto, instale as dependências:

```bash
python -m pip install -r requirements.txt
```

Crie o arquivo `.env` — você pode copiar `.env.example` — e configure:

```dotenv
GOOGLE_API_KEY=sua_chave_aqui
RAG_LIMIAR_DISTANCIA=0.882
```

O modelo do agente é configurável pela variável `LLM_MODEL`; sem ela, o código usa `gemini-3.5-flash-lite`.

## Executar o bot

Inicie a aplicação a partir da raiz do repositório:

```bash
python main.py
```

No chat, use os comandos:

| Comando | Descrição |
|---|---|
| `ajuda` | Exibe exemplos de perguntas e testes. |
| `carrinho` | Consulta o carrinho salvo em `data/carrinho.json`. |
| `pedidos` | Lista os pedidos faturados em `data/pedidos.json`. |
| `limpar_logs` | Solicita confirmação e limpa os arquivos locais em `logs/`. |
| `sair` / `exit` | Encerra a sessão e salva os logs. |

## Módulos

- `main.py`: interface de chat no terminal.
- `agent/loja_agent.py`: grafo explícito ReAct com `StateGraph`, `ToolNode`, `tools_condition` e `SqliteSaver`; variante Reflexion.
- `agent/loja_tools.py`: 11 ferramentas para catálogo (FakeStoreAPI), conversão cambial e gestão local de carrinho e pedidos.
- `agent/loja_rag.py`: consulta políticas em `knowledge/politica_loja.md` usando PGVector ou FAISS e limiar L2 quadrático configurável.
- `agent/loja_eval.py`: registra trajetórias em `logs/trajetoria_tools.json` e avaliações do Juiz Factual em `logs/avaliacao_juiz.log`.
- `agent/loja_memory.py`: implementa o perfil persistente do cliente, armazenado em `data/perfil_cliente.json`.

## Estrutura do repositório

```text
.
├── agent/
│   ├── loja_agent.py
│   ├── loja_eval.py
│   ├── loja_memory.py
│   ├── loja_rag.py
│   └── loja_tools.py
├── data/                 # carrinho, pedidos e perfil local
├── evidencias/
├── knowledge/
│   └── politica_loja.md
├── logs/                 # auditoria local
├── main.py
├── requirements.txt
└── .env.example
```


## Etapa 1 — StateGraph e Reflexion

A versão inicial do LangGraph ainda é um único agente. As duas arquiteturas preservam as tools existentes.
Configuração em `.env` (consulte `.env.example`):

- `LLM_PROVIDER=gemini` (padrão) ou `openai` para o modelo de chat.
- `OPENAI_MODEL=gpt-4o-mini` e `OPENAI_API_KEY` quando usar OpenAI.
- O RAG ainda usa embeddings Google, independentemente do modelo de chat.
- `SHOPBOT_ARCH=react` (padrão) ou `reflexion`.
- `SHOPBOT_THREAD_ID`: identificador de conversa; persistência SQLite em data/.
- O isolamento nesta etapa é conversacional, não dos dados comerciais (JSON ainda global).

```bash
python -m pytest -q
SHOPBOT_ARCH=react python main.py
SHOPBOT_ARCH=reflexion python main.py
python -m experiments.comparar_arquiteturas
```

Os testes Pytest usam dependências dummy sem APIs. A comparação real exige credenciais/serviços disponíveis.
Consulte `docs/ETAPA1.md` e `docs/REQUISITOS.md` para critérios e evidências.

## Etapa 4 — Infraestrutura, avaliação e monitoramento

- `agent/loja_pgvector.py` e `sql/shopbot_pgvector.sql`: corpus versionado e busca vetorial persistente.
- `agent/loja_api.py` e `langgraph.json`: Agent Server LangGraph, fatia governada somente leitura.
- `experiments/avaliar_etapa4.py`: dataset registrado no LangSmith, resposta, ferramentas e trajetória A2A.
- `experiments/testar_api.py`: smoke test de Assistants, Threads e Runs.
- `experiments/regressao_juiz.py`: reprodução controlada do incidente factual real identificado na etapa 1.

Instalação e configuração completas: [docs/ETAPA4.md](docs/ETAPA4.md).
Requisitos e evidências: [docs/REQUISITOS_ETAPA4.md](docs/REQUISITOS_ETAPA4.md).
O servidor de desenvolvimento é privado/local; não exponha ao público sem autenticação e autorização.


## Etapa 5 — Síntese Pattern-First

Cinco arquiteturas preservadas por SHOPBOT_ARCH: react, reflexion,
supervisor, governado, hierarquico. Na configuração final, use hierarquico,
SHOPBOT_VECTOR_STORE=supabase e SHOPBOT_COMERCIAL_BACKEND=supabase.
As variantes anteriores continuam com dados comerciais históricos
em JSON. A arquitetura final usa banco próprio, não POST da FakeStoreAPI;
não realiza pagamento real. Confirme o fechamento de compra, e delegue
mudanças em pedidos registrados a um operador humano. Leia a auditoria
de padrões, arquitetura, comparação e limites em
[docs/ETAPA5.md](docs/ETAPA5.md).
Matriz de requisitos: [docs/REQUISITOS_ETAPA5.md](docs/REQUISITOS_ETAPA5.md).
Índice das evidências: [docs/EVIDENCIAS.md](docs/EVIDENCIAS.md).

Avaliação real: `python -m experiments.avaliar_etapa5`. O `requirements-crewai.txt` é opcional e deve ser instalado somente no ambiente virtual separado da comparação.
Comparação CrewAI (ambiente isolado) e API hierárquica somente leitura:
consulte a seção 8 do relatório da etapa 5.
