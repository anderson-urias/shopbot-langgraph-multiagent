# Etapa 3 — Interoperabilidade, confiabilidade e governança ética

## 1. Continuidade e escopo

A versão `SHOPBOT_ARCH=governado` reutiliza o Supervisor e os especialistas da etapa 2.
As configurações `react`, `reflexion` e `supervisor` permanecem reproduzíveis para
comparação. O novo modo estende o grafo pai sem reescrever ferramentas ou o RAG.
Ele usa um checkpoint SQLite próprio (`data/checkpoints_governado.sqlite3`).
A interface governada é o caminho autorizado de entrada; as versões históricas não
têm esses controles e não devem rodar simultaneamente sobre os mesmos dados.

## 2. Interoperabilidade A2A interna (aula 4)

Em `agent/loja_a2a.py`, há contratos Pydantic de Agent Card, Skill e A2ATask.
O registro local descobre o destinatário por tag e valida sua habilidade. Cada card
declara nome, descrição, URI local, versão, capacidades, skills e formatos JSON.
Não há autenticação ou endpoint de rede: os agentes pertencem ao mesmo runtime.

A comunicação utiliza um mailbox no estado persistido, com nós distintos de envio,
recepção, resposta e execução. Enviar não invoca o destinatário imediatamente:
o nó retorna uma tarefa `submitted` e o agendador LangGraph executa a recepção no
passo seguinte. Assim, as partes negociam em mensagens desacopladas no tempo
(modelo assíncrono interno), embora o scheduler deste protótipo seja sequencial.
Não é uma implementação distribuída do protocolo, não usa HTTP/SSE ou SDK A2A,
nem pretende conformidade integral da especificação de rede.

Exemplo validado no experimento real de 20/12/2026: Supervisor delega uma tarefa comercial. O agente receptor
requer o contexto original e evidências para não executar uma descrição isolada
sem conhecer seu escopo. O remetente complementa o mesmo task_id, o receptor
aceita a tarefa, executa seu subgrafo e retorna o relatório.

```mermaid
sequenceDiagram
    participant S as Supervisor
    participant C as Comercial
    S->>C: submitted (tarefa e skill_id)
    C-->>S: input-required (solicita contexto)
    S->>C: submitted (mesmo task_id + contexto)
    C-->>S: working (aceita)
    C-->>S: completed (relatório)
```

Em caso de falha observada nas tools a tarefa termina com failed; exceções do runtime
interrompem a execução e demandam inspeção do checkpoint. O histórico guarda
remetente, destinatário, estado, mensagem e horário de cada transição.
Ao finalizar uma tarefa comercial de escrita, completed significa que o especialista
concluiu a **proposta**, não que a operação foi aprovada ou executada.
O arquivo de avaliação inclui cards, tarefas, histórico e resultados.

## 3. ACP: avaliação de aplicabilidade (aula 4)

O ACP (Agent Commerce Protocol, no sentido econômico abordado na aula) é apropriado
quando agentes independentes negociam e formalizam serviços com obrigações econômicas,
incluindo mecanismos de custódia, avaliação de entrega e liquidação.

| Critério | Aplicabilidade ao ShopBot |
|---|---|
| Negociação entre contrapartes independentes | Não: especialistas pertencem à mesma loja e ao mesmo sistema. |
| Contrato, custódia ou liquidação verificável | Não: pedidos são registros locais simulados; não há processador financeiro. |
| Identidade e autorização econômica | A autoridade é o operador humano local; não há carteiras ou identidade criptográfica. |
| Custo/benefício | Infraestrutura de contratos, chaves, reconciliação e oráculos seria complexidade sem benefício mensurável no protótipo. |
| Evolução possível | Avaliar novamente se houver marketplaces independentes contratando serviços ou pagamentos entre agentes, com identidade, preço acordado, regras de disputa e avaliação de segurança. |

**Decisão negativa fundamentada:** não implementar ACP nesta etapa. Não confundir
registro de pedido com pagamento ou estorno. Não alegar que há assinatura econômica,
custódia, reembolso ou liquidação real. A aplicação preserva a autoridade humana.

## 4. Checkpoint humano: interrupt, authorize e resume

Em `agent/loja_governanca.py`, toda ferramenta mutável (7) é substituída por
uma ferramenta `propor_...` **sem efeito colateral**. A lista autorizada é explícita;
ferramentas desconhecidas não são vinculadas. No especialista Comercial coexistem
consultas (3) e propostas (7), enquanto Catálogo e Políticas mantêm o isolamento.

```mermaid
flowchart TD
    U[Pedido] --> S[Supervisor]
    S --> A[A2A: envio, negociação e contexto]
    A --> C[Subgrafo Comercial]
    C --> M[Monitor de operação]
    M -->|sem proposta| S
    M -->|proposta inválida| F[Resposta bloqueada]
    M -->|proposta válida| I[autorizar: interrupt]
    I --> H{Operador local}
    H -->|rejeitar| F
    H -->|aprovar ou editar| V[Revalidar argumentos e snapshot]
    V -->|veto| F
    V -->|válida| E[executar_autorizada: tool real]
    E --> R[Resposta estruturada]
```

- **Interrupt:** nó autorizar chama `interrupt(payload)` após monitorar a proposta.
  O controle retorna ao operador e o checkpointer preserva identificador e estado.
- **Authorize:** o operador recebe o nome da operação, os argumentos e resumo do
  recurso afetado. Aprova, rejeita ou edita apenas os argumentos da mesma ferramenta.
  O controlador envia uma DecisaoHumana tipada, vinculada ao operacao_id.
  Edição é validada e requer confirmação adicional no terminal; não aceita campos
  extras, tipos ambíguos, quantidades acima de 1000 ou ID de pedido inválido.
- **Resume:** `Command(resume=decisao)` é aplicado à mesma thread. Aprovação e
  edição autorizada levam ao nó separado executar_autorizada; rejeição termina sem escrever.
  O parâmetro confirmar das ferramentas destrutivas só se torna True nesse nó.
- Antes de executar, o snapshot SHA-256 dos arquivos comerciais deve coincidir com
  o observado na proposta; caso contrário, a operação é bloqueada. Um ledger SQLite
  com chave única de operação reserva uma tentativa antes da chamada externa.
  Não há retry automático de escrita. Após uma falha, verificar registros antes
  de realizar outra operação. O ledger evita repetição da mesma tentativa,
  mas não garante transação atômica entre SQLite e os arquivos JSON.

O mecanismo usa interrupção dinâmica da seção 4 da aula 4, e não breakpoint de
depuração. Não há efeitos colaterais comerciais dentro do nó autorizar:
o nó será reexecutado quando retomar, conforme o funcionamento de interrupt.

## 5. Saída estruturada, concorrência e streaming (aulas 4 e 5)

`RespostaGovernada` (Pydantic) é o contrato da saída, com status, texto, rota,
identificador de operação quando aplicável, veredito e proposta na pausa. Um resultado
pendente não pode ser confundido com sucesso. Em operações mutáveis, a confirmação
final vem da ferramenta (texto determinístico de status). Em consultas, a síntese
é submetida ao juiz factual antes da publicação; veredito contraditório, alucinação
numérica ou juiz indisponível geram status revisao_humana e mensagem segura.
Um turno com escrita termina após a decisão humana; pedidos compostos que solicitam
outras ações além da escrita devem ser separados.

`agent/loja_controlador.py` define a política **REFUSE**:
- Lock não bloqueante de arquivo (`flock`, Linux), compartilhado por todos os
  turnos do modo governado no mesmo diretório. Outra execução simultânea é rejeitada.
- Enquanto uma thread está pausada por HITL, qualquer novo pedido dessa thread é
  rejeitado. Só o comando de decisão com identificador correspondente pode retomar.
- Outras threads podem executar depois que a primeira pausou, pois não há execução
  ativa. Se alterarem dados comerciais, o snapshot invalida a autorização antiga.
- Checkpoint com execução incompleta, mas sem pausa de autorização, exige revisão
  humana. Não retomar cegamente nem apagar data/ enquanto houver operações pendentes.

O terminal recebe streaming de `updates`, mostrando os nós e estados A2A
à medida que concluem. Não transmite tokens do rascunho ao cliente: seria incompatível
com a validação prévia da saída. A escolha é progresso incremental + resposta
estruturada validada no final. O tráfego de dados não é um servidor SSE.

## 6. Guardrails e riscos específicos

| Risco concreto | Restrição / monitor / fallback | Limitação residual |
|---|---|---|
| LLM induzida por prompt injection a excluir pedidos ou criar compra | Lista explícita de tools, propostas sem efeito, monitor de argumentos e autorização de todas as escritas | Operador pode aprovar proposta inadequada; inspecionar dados e intenção |
| Decepção: agente diz que adicionou ou finalizou sem gravar | Status da proposta/execução separado; confirmação determinística; juiz prévio para consultas | Juiz baseado em LLM pode errar; auditoria e supervisão ainda necessárias |
| Operação duplicada por double-texting, replay ou falha | REFUSE, snapshot, UUID, reserva durável de uma tentativa por operação, sem retry | Nova operação pode repetir intenção; JSON não transacional, uso isolado do modo governado |
| Preço/estado desatualizado durante aprovação | Revalidação de arquivos antes da escrita; consulta de produto pela ferramenta real | Catálogo externo pode variar; não há reserva de preço ou estoque e nenhum pagamento real |
| Dados pessoais enviados à LLM sem necessidade | Regex para CPF e cartão antes de invoke; limite de entrada de 8000 caracteres; mascaramento da resposta publicada | Heurística não cobre todo dado sensível, e tracing de estados internos pode conter dados; não use dados pessoais reais |
| Falha do juiz ou da execução | Fallback seguro, status revisao_humana/falha_incerta, solicitação de verificação manual dos registros e LangSmith | Não existe fila de suporte ou atendente remoto; operador local é responsável |
| Especialista recebe tarefa fora de seu papel | Descoberta por card/skill e whitelist de ferramentas | Instruções de linguagem natural ainda podem desviar a seleção |
| Uso indevido de pedidos por clientes distintos | Sessões do diálogo separadas, execução governada única por vez | Carrinho/pedidos ainda são globais; protótipo não autentica clientes nem isola dados. Não expor a múltiplos usuários. |

**Autonomia e controle:** consultas são autônomas mas auditadas; o agente não tem
autoridade independente para alterar registros. O operador local controla a decisão
e responde pela autorização, e o desenvolvedor mantém a responsabilidade pela
configuração, isolamento e auditoria. Em cenários de falha, o sistema não deve
garantir sucesso nem incentivar uma nova tentativa sem revisar os registros.
Guarde as evidências das transições, decisões, argumentos efetivos e resultados,
mas não publique traces com informações pessoais ou segredos.

## 7. Validação e evidências

```bash
LANGSMITH_TRACING=false python -m pytest -q
python -m experiments.avaliar_governanca
SHOPBOT_ARCH=governado SHOPBOT_THREAD_ID=demo_etapa3 python main.py
```

Testes automatizados (ambiente de desenvolvimento, sem API): 35 aprovados, incluindo
as 15 verificações anteriores. Exercitam o grafo real com modelos dummy, três
decisões humanas, retomada do SQLite após reiniciar, tentativa duplicada,
identificador inválido, alterações obsoletas, edição fora dos limites,
contorno de ferramenta, monitor de saída, PII, cooperação e callback de escrita.

O experimento interativo utilizou a LLM e ferramentas reais com arquivos comerciais
**temporários**, preservando data/carrinho.json e data/pedidos.json da aplicação.
Resultado em 20/12/2026: **4/4 cenários aprovados**, sem erro de execução registrado.

| Cenário | Antes | Durante a pausa | Depois | Resultado |
|---|---:|---:|---:|---|
| Rejeição | 0 un. | 0 un. | 0 un. | Rejeitada, sem alteração |
| Edição de 1 para 2 unidades | 0 un. | 0 un. | 2 un. | Executada após edição |
| Aprovação de 1 unidade | 2 un. | 2 un. | 3 un. | Executada |
| Consulta Sedex | — | Sem pausa | — | SUSTENTADA: 2 a 4 dias úteis |

Nos três cenários comerciais, o estado não mudou durante a pausa e o double-texting
foi rejeitado. O carrinho de teste terminou com três unidades do produto ID 3,
totalizando US$ 167,97. A decisão humana e o resultado estão no JSON.
O histórico de todas as quatro tarefas A2A registrou
submitted → input-required → submitted → working → completed,
e os três Agent Cards foram incluídos no relatório. A consulta de políticas
foi validada pelo juiz factual antes da publicação.

Além disso, o aluno executou o CLI normal no modo governado: o terminal mostrou
a negociação A2A, a pausa antes da escrita com carrinho inicialmente vazio, a
aprovação humana e a retomada pelos nós autorizar, executar_autorizada e
concluir_operacao. A saída estruturada confirmou uma unidade de Mens Cotton Jacket
com o mesmo identificador de operação apresentado na pausa.

Os resultados reais validam os quatro cenários avaliados, não todos os possíveis
comportamentos da aplicação. A retomada após reinício do processo e as demais
restrições continuam cobertas pelos testes automatizados; não se afirma que foram
exercitadas ao vivo sem evidência específica.

Evidências a preservar:
- `evidencias/avaliacoes/avaliacao_etapa3.json`: resultado real analisado.
- `evidencias/traces_langsmith/etapa3/etapa3_hitl_pausa.json` e `evidencias/traces_langsmith/etapa3/etapa3_hitl_retomada.json`:
  exportações do LangSmith da execução no CLI, preservadas pelo aluno. A pausa
  deve conter a proposta, sem tool real de escrita; na retomada aprovada deve
  existir executar_autorizada, com seus argumentos e resultado.

Não apagar data/ enquanto houver decisão pendente. O diretório temporário do
experimento foi descartado; não usar simultaneamente as arquiteturas antigas
sobre os mesmos dados.

## 8. Fontes

- Infnet. Arquiteturas Multiagentes com LangGraph, notebook aula 4: A2A,
  Agent Cards, negociação, ACP, saída estruturada, streaming e HITL; notebook
  aula 5: double-texting, guardrails e riscos éticos; enunciado da etapa 3.
- LangChain. Documentação LangGraph: Interrupts, Streaming.
  https://docs.langchain.com/oss/python/langgraph/interrupts
  https://docs.langchain.com/oss/python/langgraph/streaming
- Agent2Agent Protocol. Key concepts (Agent Cards e tasks).
  https://a2a-protocol.org/v0.1.0/topics/key-concepts/
- OpenAI ChatGPT. Apoio à implementação, documentação e testes (20/12/2026).
  Revisão, execução real e validação sob responsabilidade do aluno.
