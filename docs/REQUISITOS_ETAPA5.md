# Rastreabilidade — etapa 5

Fonte: requisitos_projeto_langgraph.md, seção 7.

| Requisito | Implementação e evidência | Situação |
|---|---|---|
| Auditar roteamento, delegação, estado e divergências nos seis padrões | ETAPA5.md §2: identifica mecanismos reais e padrões não implementados | Documentado |
| Descompassos entre rótulos e código | ETAPA5.md §1–2: router interno; quadro parcial; A2A não é Contract-Net; síntese não é consenso; sem Swarm | Documentado |
| Reconstruir parte para corresponder ao padrão | loja_agenttool.py e loja_supervisor.py: fronteira StructuredTool, prompts locais, erro estruturado | Implementado e testado; confirmado nos traces reais |
| Consenso ponderado com divergência genuína | loja_consenso.py, loja_consenso_dominio.py; avaliações economia/qualidade independentes | Validado real: 4 candidatos, divergência ID 16 vs ID 3; seleção ID 16 (0,811) |
| Critério de resolução | ETAPA5.md §4, scores, pesos, desempate e limites | Documentado e testado |
| IFA ou watchdog | loja_risco.py: AuditorFidelidade antes de escrita; bloqueio em erro; teste controlado de desvio | Validado real: 4 PASS e FAIL no desvio controlado; guardrails testados offline |
| Diagnóstico do monolitismo anterior | ETAPA5.md §1 e §3: centralização e prompt global, sem negar multiagentes existentes | Documentado |
| Redesenho hierárquico AgentTool | loja_agenttool.py, loja_hierarquico.py e loja_supervisor.py; cada especialista encapsulado | Implementado e testado; confirmado nos traces reais |
| Dois frameworks e justificativa | loja_consenso.py, experiments/consenso_crewai.py, experiments/comparar_frameworks.py, ETAPA5.md §7 | Reproduzido pelo aluno: equivalência=true, divergencia=true, ID 16; tempos não comparáveis |
| Alternativas dummy funcionais, seção 8.1 | main.py --dummy, loja_demo_hierarquia.py, avaliação dummy, backend SQLite separado, dependências declaradas | 6/6 cenários dummy no ambiente do aluno, sem serviços externos |

## Validação final

- [x] Código e testes offline, regressões das etapas 1–4.
- [x] Comparação real dos frameworks (fixture offline).
- [x] PostgreSQL local: transação, concorrência por versão e isolamento.
- [x] Configurar SQL no Supabase do aluno e validar os seis cenários reais.
- [x] Analisar avaliações real e dummy, comparação e nove traces (23 runs LLM); evidências organizadas pelo aluno.
- [x] Atualizar esta tabela e ETAPA5.md com resultados efetivos.
- [x] Commit e tag da etapa 5 pelo aluno.
- [x] Subetapa 5.1 complementar: interface e modo demonstração implementados; testes offline.
- [x] Validação visual e execução Real/Demonstração da interface confirmadas pelo aluno em 21/12/2026; 72 testes aprovados no ambiente de desenvolvimento.
- [x] Código e documentação da subetapa 5.1 finalizados para commit e tag.
- [ ] Revisão global de evidências, screenshots, PDF técnico e vídeo (seção 8).

Não considerar documentação de implementação equivalente a prova de execução real.
