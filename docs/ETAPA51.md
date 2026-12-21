# Etapa 5.1 — Interface visual do ShopBot

Complemento da etapa 5, aprovado para a apresentação e para facilitar a
avaliação do professor. Não constitui uma sexta arquitetura ou um novo
requisito acadêmico. O CLI, os cinco modos de arquitetura, a API somente
leitura e os experimentos anteriores continuam disponíveis.

## Arquitetura

```mermaid
flowchart TD
    C[Área do cliente: chat e confirmação] --> W[Adaptador Streamlit]
    A[Área administrativa: aprovação ou rejeição] --> W
    W --> J[Worker local por sessão]
    J --> K[Controlador governado]
    K --> G[StateGraph hierárquico da etapa 5]
    G --> S[(Checkpoints SQLite)]
    G --> B[(Banco comercial)]
    G --> D[Supervisor, AgentTools, consenso, IFA e juiz]
    G -->|interrupt| K
    K -->|Command resume| G
```

- `app.py`: apresentação, seleção de modo, área do cliente e área do
  operador, chat, estado do carrinho/pedidos, decisões e trajetória.
- `agent/loja_web.py`: abre o mesmo grafo hierárquico e o controlador
  com sessão persistente, identifica o modo e lê checkpoints; não
  implementa regras comerciais nem escreve diretamente no banco.
- `agent/loja_web_execucao.py`: worker em thread de segundo plano; recebe
  comandos explícitos, publica progresso e obtém visão confirmada após
  o turno. O Streamlit consulta apenas o estado de apresentação enquanto
  o worker executa, sem procurar cada checkpoint intermediário.
- `agent/loja_controlador.py`: a retomada aceita um papel explícito e
  verifica o ID e o papel esperado sob lock. A autorização e validação
  do estado comercial continuam no grafo. O CLI conserva seu contrato.
- `agent/loja_demo_local.py`: recuperação lexical das políticas para avaliação com
  LLM verdadeira e sem obrigação de configurar Supabase ou LangSmith.

O cliente pode consultar e modificar o carrinho conforme as regras IFA,
confirmar limpeza do carrinho e fechamento. Alterações e cancelamentos
de pedidos registrados são destinados exclusivamente ao operador da
área administrativa. Ao trocar de área, o mesmo checkpoint e a mesma
sessão comercial são retomados. O botão não chama uma ferramenta
diretamente: envia a decisão ao controlador, que usa Command(resume=...)
e permite ao executor do grafo proceder, ou bloquear. Enquanto existe
pausa pendente, o chat fica indisponível. Cancelamento em massa e edição
de argumentos não estão disponíveis na interface.

## Modos de execução

| Modo | Modelos | Catálogo, políticas e câmbio | Persistência comercial | Tracing |
|---|---|---|---|---|
| Demonstração · LLM real | Provedor escolhido; juiz e IFA reais | FakeStoreAPI, recuperação lexical do documento de políticas, câmbio online | SQLite | Desativado |
| Real · serviços configurados | Provedor escolhido; juiz e IFA reais | FakeStoreAPI, RAG e câmbio reais | Backend do .env (Supabase na configuração final) | Conforme .env |

A demonstração é uma alternativa intermediária, não uma avaliação da
integração PGVector e não um substituto da evidência real da etapa 5.
Os dois modos consultam as mesmas APIs públicas de catálogo e câmbio,
sem credenciais adicionais. A busca no catálogo mantém o limite
de resultados das ferramentas existentes (até seis itens por consulta).
A recuperação lexical não tem a mesma cobertura nem a mesma semântica do
retriever vetorial. A demonstração exige conexão à internet; se uma API
falhar, não substitui seus dados por registros ou cotações fictícias.
A alternativa offline acadêmica (seção 8.1 do enunciado) permanece
no CLI e nos experimentos de avaliação da etapa 5, não na interface web.

## Instalação e execução

No ambiente virtual principal do ShopBot (não no .venv-crewai):

```bash
python -m pip install -r requirements-streamlit.txt -c constraints-etapa1.txt
python -m pip check
LANGSMITH_TRACING=false python -m pytest -q
python -m streamlit run app.py
```

Abra http://localhost:8501. A barra lateral permite escolher o modo e a
área. O modo inicial é Real, que exige os serviços configurados.
Para demonstração com OpenAI (com acesso à internet),
configure no .env privado:

```dotenv
LLM_PROVIDER=openai
OPENAI_API_KEY=sua_chave_real
OPENAI_MODEL=gpt-4o-mini
```

Para Gemini, use LLM_PROVIDER=gemini e GOOGLE_API_KEY, com LLM_MODEL
apropriado. Para o modo real, mantenha toda a configuração da etapa 5,
inclusive RAG, banco e observabilidade. O RAG vetorial ainda requer
embeddings Google, mesmo com chat OpenAI. A interface usa a arquitetura
hierárquica independentemente de SHOPBOT_ARCH, sem alterar esse valor no
CLI. Não versionar .env nem divulgar segredos em screenshots.

## Roteiro de validação funcional

Teste Real e Demonstração com uma chave real do provedor.
Em Demonstração, consulte também outros produtos do catálogo, por exemplo
Mens Casual Slim Fit, e solicite a conversão de preço para reais.
Trabalhe em uma sessão de teste, sem dados reais
de clientes.

1. Área Cliente: "Recomende uma jaqueta considerando preço e avaliação."
   Confira rota, escolhas distintas de economia/qualidade e scores.
2. "Adicione exatamente 1 unidade do produto ID 3 ao meu carrinho."
   Confira IFA PASS e subtotal de US$ 55,99 se o preço não mudou.
3. "Finalize a compra." Confira a pausa e o carrinho ainda preenchido.
   Aprove na área Cliente; o pedido registrado deve aparecer.
4. Copie o identificador real do pedido exibido. No chat:
   "Altere o pedido PED-... produto ID 3 para 2 unidades." Substitua
   PED-... pelo ID correto. O cliente não terá botão de aprovação.
5. Troque para Administração, sem mudar de modo. Confira os argumentos,
   o estado anterior e a autorização pendente. Aprove. Confira 2 unidades,
   US$ 111,98 (se o preço unitário for US$ 55,99), e nova versão comercial.
6. Volte ao Cliente: "Cancele o pedido PED-...". Troque para Administração
   e rejeite. Confira que o pedido permanece registrado e que o histórico
   indica a rejeição, sem nova escrita comercial.
7. Volte ao Cliente e consulte "Qual é o prazo do Sedex?" (2 a 4 dias úteis).
   No modo real, confira também os traces gerados no LangSmith.

Para iniciar uma nova sessão isolada sem apagar os resultados anteriores,
encerre o servidor com Ctrl+C e execute, por exemplo:

```bash
SHOPBOT_WEB_SESSION=video_defesa python -m streamlit run app.py
```

O identificador será prefixado por web_ e pelo modo escolhido. Os
checkpoints e o SQLite local ficam em data/interface/ (ignorado pelo Git).
No modo real o backend Supabase mantém o registro sob o ID da nova sessão;
a troca do identificador não apaga pedidos antigos.

## Validação e limites

Testes de regressão das etapas anteriores e novos testes da interface
incluem consultas às APIs públicas com HTTP simulado nos testes,
recuperação lexical, isolamento, retomada após
reabertura, restrições de papel, idempotência e fluxo dos widgets
Streamlit. Os testes dos modos Real e Demonstração usam stubs
de dependências externas, sem chamadas reais a LLM, Supabase, FakeStoreAPI
ou serviço de câmbio. A execução via AppTest não substitui a revisão
visual nem a integração real: o aluno confirmou a validação funcional
e visual dos dois modos no seu ambiente em 21/12/2026.

Servidor associado a localhost; uma única sessão demonstrativa
configurável por modo. A seleção de área simula o papel dos participantes,
não é autenticação nem RBAC de produção. Não publicar esta interface
na Internet. A leitura dos últimos eventos dos checkpoints é limitada
a 120 snapshots/20 eventos, não um histórico de auditoria integral.
Não há pagamento verdadeiro. Para produção multiusuário seria necessário
autenticação, autorização por identidade, isolamento por usuário, gestão
de segredos e política de auditoria.

## Refinamento da experiência comercial

A validação visual pelo aluno mostrou que a inclusão no carrinho era
confirmada apenas com a mensagem técnica do banco. O nó determinístico
concluir_operacao encerrava o turno sem a síntese da LLM.

Mantemos o mesmo grafo e a mesma política de autorização. As instruções
dos especialistas, roteador e composição final da arquitetura hierárquica
passam a contemplar descoberta, recomendação, intenção explícita,
continuidade e pós-venda. Sugestões são não vinculantes, sem pressão
comercial e sem novas escritas automáticas por sugestão; ambiguidade
exige esclarecimento. A API somente leitura mantém seu limite.

O módulo loja_atendimento.py formata mensagens usando registros
confirmados devolvidos pela transação, e os argumentos do evento de
execução da operação correspondente. Mostra preço unitário e subtotal
do carrinho, próximo passo, confirmação de pedido e novo total após
alteração. Não faz uma nova chamada à LLM, ao catálogo ou ao banco.
Se faltarem dados, mantém a mensagem original sem inventar valores.
A confirmação de compra exibe o resumo do snapshot da proposta antes
do interrupt ser retomado; se o resumo for truncado, indica a limitação
e não apresenta seu subtotal parcial como total do carrinho.

A rejeição distingue cliente e operador; as respostas de bloqueio e
falha incerta permanecem como antes. As versões, IFA, idempotência,
limites de risco e critérios de autorização permanecem inalterados.

Validação offline do refinamento: 68 testes aprovados, incluindo o
fluxo Streamlit, mensagens persistidas, totais, próxima etapa de venda,
pausa/rejeição e retomada sem nós de LLM. O comportamento comercial
também foi exercitado pelo aluno com LLM real durante a validação da interface.


## Acabamento visual e execução em segundo plano

A interface não oferece mais um modo totalmente simulado. O professor
pode usar Demonstração com sua chave de LLM; a alternativa acadêmica sem
chaves continua disponível no CLI e nos experimentos existentes.

O worker abre suas próprias conexões SQLite e de repositório. Não chama
funções Streamlit. Enfileira a mensagem ou decisão uma única vez e
captura o estado persistido após concluir o turno ou atingir interrupt.
A interface exibe imediatamente a mensagem mascarada e o último estado
comercial confirmado, sem consultar o checkpoint enquanto o worker
detém o lock. O fragmento Streamlit de progresso consulta somente os
eventos em memória a cada 0,5 s. A resposta final provém do checkpoint;
não há streaming de tokens não auditados, nem texto de especialista
publicado prematuramente. O campo de entrada fica no rodapé.

O worker não altera o StateGraph, a autorização, IFA, juiz, AgentTools
ou os contratos SQL. O registro em memória impede novo trabalho para a
mesma identidade de sessão/modo no processo; o lock do controlador e os
guardrails existentes continuam a impedir execução concorrente indevida.
Um erro de atualização não dispara nova escrita: a interface bloqueia
novas solicitações até Atualizar dados. A troca das áreas permanece
possível, e os botões de aprovação não aparecem durante processamento.
O carrinho e os pedidos mostram explicitamente que o estado exibido
é o último confirmado enquanto há processamento.

Limites: uma instância local; worker em memória, sem fila durável nem
cancelamento de execução; não encerre o servidor durante um turno ativo.
Em caso de encerramento inesperado, verificar checkpoint e banco antes
de prosseguir. Atualizações externas ao processo requerem Atualizar dados.
A reexecução inicial e a atualização final ainda podem produzir uma breve
transição visual nativa; não há reexecução de toda a página a cada etapa
do grafo. Nesse refinamento, a suíte alcançou 70 testes offline, incluindo
um teste AppTest com um turno
deliberadamente lento com mensagem visível antes da conclusão, rejeição
de envio duplicado e recuperação após falha de leitura pós-escrita.
A revisão funcional e visual no navegador foi confirmada pelo aluno.

## Apresentação das autorizações para cliente e funcionário

A interface diferencia os rótulos dos botões por operação e papel:
Confirmar compra / Continuar comprando, Esvaziar carrinho / Manter meus
itens, Autorizar alteração / Recusar alteração e Autorizar cancelamento /
Recusar cancelamento. O comando encaminhado ao controlador continua
aprovar/rejeitar, associado ao ID da operação e ao papel permitido.

O funcionário recebe uma visão de negócio: identificador do pedido,
nome e preço do item afetado, comparação de quantidade e subtotal,
total antes e previsto após aprovação, ou a transição Registrado →
Cancelado e seus itens. A prévia usa aritmética Decimal sobre os dados
da proposta, sem chamada ao banco ou à LLM durante a renderização. A
lista completa é usada para complementar snapshots truncados apenas
quando as versões coincidem. Dados incoerentes ou parecer IFA ausente
impedem que a tela ofereça aprovação; a decisão continua submetida
ao controlador e aos guardrails originais. A prévia jamais efetiva
a operação. Cancelar não implica estorno.

Na área administrativa, o painel de carrinho dá lugar ao de pedidos;
indicadores mostram pedidos registrados, pendências administrativas
e pedidos cancelados. A versão comercial e o JSON ficam nos detalhes
técnicos. O histórico de eventos tem rótulos traduzidos e os dados
originais continuam disponíveis em painel expansível.

Validação offline: 71 testes aprovados. A sequência de widgets inclui
recusar fechamento, manter itens, confirmar compra, aprovar alteração,
recusar e aprovar cancelamento, e bloqueio dos botões para o papel
incorreto. A prévia foi testada com vários itens, remoção (quantidade
zero), versão divergente, snapshot truncado e parecer de outra operação.
A apresentação e o fluxo no navegador foram conferidos pelo aluno.

## Catálogo e câmbio no modo Demonstração

Os dois modos reutilizam as ferramentas de consulta de loja_tools.py.
A inclusão no carrinho também consulta o produto por ID na FakeStoreAPI
por meio de produto_real; carrinho e pedidos continuam sob o controle
do repositório comercial correspondente. Não há escrita na FakeStoreAPI.

Validação offline: 72 testes aprovados, incluindo consulta de catálogo,
recuperação de preço e nota, conversão de moeda, inclusão do produto ID 4
no SQLite e falha de HTTP sem substituir dados. As respostas HTTP foram
simuladas exclusivamente nos testes. O aluno confirmou a validação online
do ajuste final em 21/12/2026. A validação relatada pelo aluno não substitui
os relatórios e traces de avaliação das etapas anteriores.

## Fechamento da subetapa 5.1

- Implementação concluída: interface Streamlit, processamento em segundo
  plano, continuidade comercial, áreas Cliente e Administração, controle
  humano conforme o papel e consultas online de catálogo e câmbio.
- Suíte final: 72 testes aprovados no ambiente de desenvolvimento, com
  serviços externos simulados; permanece o aviso de descontinuação de
  langchain-community já conhecido do projeto.
- Validação funcional e visual dos modos Real e Demonstração confirmada
  pelo aluno em 21/12/2026. Mantêm-se os limites documentados: simulação
  local de papéis sem autenticação, ausência de pagamento real e
  recuperação lexical de políticas na Demonstração.
- Código e documentação prontos para commit e tag da subetapa.
- Pendências da entrega: revisão do índice de evidências, captura de
  screenshots complementares, PDF técnico, slides e gravação do vídeo
  (limite de 10 minutos informado pelo professor).
