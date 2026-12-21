"""Entrada governada: streaming de progresso, rejeição de double-texting e HITL."""
import json
from contextlib import contextmanager
from pathlib import Path

from langchain_core.messages import HumanMessage
from langgraph.types import Command

from agent.loja_governanca import BASE_DIR, DecisaoHumana, RespostaGovernada, mascarar_pii
from agent.loja_atendimento import mensagem_pendencia


class TurnoOcupado(RuntimeError):
    pass


class ControladorGovernado:
    """Política REFUSE, inclusive entre processos governados no Linux.

    O lock cobre cada execução/resume. Durante uma pausa o checkpoint impede
    novas mensagens na mesma thread. Outras threads podem consultar, mas uma
    mudança no estado comercial invalida a proposta antiga.
    """
    def __init__(self, grafo, thread_id, *, data_dir=None, callbacks=None):
        self.grafo = grafo
        self.data_dir = Path(data_dir or BASE_DIR / "data")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config = {"configurable": {"thread_id": thread_id},
                       "recursion_limit": 64, "max_concurrency": 1}
        if callbacks:
            self.config["callbacks"] = callbacks

    @contextmanager
    def lock(self):
        # flock é suportado pelo ambiente Linux do projeto. Falhar fechado
        # em outras plataformas, sem simular exclusão mútua.
        import fcntl
        with (self.data_dir / "governanca.lock").open("a") as arq:
            try:
                fcntl.flock(arq.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise TurnoOcupado("Outra execução governada está ativa. Aguarde e tente novamente.") from exc
            try:
                yield
            finally:
                fcntl.flock(arq.fileno(), fcntl.LOCK_UN)

    def estado(self):
        return self.grafo.get_state(self.config)

    @staticmethod
    def interrupcao(estado):
        pausas = [i for tarefa in estado.tasks for i in tarefa.interrupts]
        return pausas[0].value if pausas else None

    def pendencia(self):
        with self.lock():
            return self.interrupcao(self.estado())

    def _executar(self, entrada, progresso=None):
        # updates, não tokens: nenhuma resposta não auditada chega ao cliente.
        for update in self.grafo.stream(entrada, self.config, stream_mode="updates"):
            if progresso:
                for no, dados in update.items():
                    progresso(no, dados)
        estado = self.estado()
        pausa = self.interrupcao(estado)
        if pausa:
            proposta = pausa["proposta"]
            return RespostaGovernada(
                status="aguardando_autorizacao",
                resposta=mensagem_pendencia(proposta),
                operacao_id=proposta["operacao_id"], proposta=proposta,
                rota=[r["remetente"] for r in estado.values["relatorios"]],
            )
        if estado.next or not estado.values.get("resposta_estruturada"):
            raise RuntimeError("Execução incompleta; verifique o checkpoint antes de continuar.")
        return RespostaGovernada.model_validate(estado.values["resposta_estruturada"])

    def iniciar(self, mensagem, progresso=None):
        with self.lock():
            estado = self.estado()
            if self.interrupcao(estado):
                raise TurnoOcupado("Sessão com autorização pendente. Resolva-a antes de enviar outro pedido.")
            if estado.next:
                raise TurnoOcupado("Checkpoint de execução incompleta. Confira os registros e procure revisão humana.")
            if not mensagem.strip() or len(mensagem) > 8000:
                raise ValueError("Informe uma mensagem entre 1 e 8000 caracteres.")
            # Antes de enviar ao modelo, checkpoints ou tracing.
            return self._executar({"messages": [HumanMessage(content=mascarar_pii(mensagem))]}, progresso)

    def retomar(self, decisao, progresso=None, *, papel=None):
        with self.lock():
            pausa = self.interrupcao(self.estado())
            if not pausa:
                raise ValueError("Nenhuma autorização pendente.")
            d = DecisaoHumana.model_validate(decisao)
            if d.operacao_id != pausa["proposta"]["operacao_id"]:
                raise ValueError("Decisão não pertence à operação pendente.")
            # A interface web declara o papel local; nenhuma mensagem do cliente
            # ou LLM pode selecionar esse papel. CLI histórico mantém o contrato.
            if papel is not None:
                esperado = pausa["proposta"]["contexto_recurso"].get("autorizacao")
                if papel not in {"cliente", "operador"} or papel != esperado:
                    raise ValueError("Este papel não pode decidir sobre a operação pendente.")
                if d.acao not in {"aprovar", "rejeitar"}:
                    raise ValueError("A interface web somente admite aprovação ou rejeição.")
            # A validação de argumentos e a autorização acontecem no nó do grafo.
            return self._executar(Command(resume=d.model_dump()), progresso)


def exibir_progresso(no, dados):
    if no == "__interrupt__":
        print("[HITL] Pausado antes da escrita.")
    elif no in {"a2a_enviar", "a2a_negociar", "a2a_complementar"} and isinstance(dados, dict):
        tarefa = dados.get("tarefa_a2a", {})
        print(f"[A2A] {no}: {tarefa.get('recipient')} | {tarefa.get('status')}")
    else:
        print(f"[GRAFO] {no}")


def solicitar_decisao(proposta):
    """A aprovação vem do terminal, não de texto enviado à LLM."""
    nivel = proposta.get("contexto_recurso", {}).get("autorizacao")
    papel = {"cliente": "CLIENTE", "operador": "OPERADOR HUMANO", "administrador": "ADMINISTRADOR LOCAL"}.get(nivel, "OPERADOR HUMANO")
    print(f"\n[{papel}] Confira a ferramenta e os argumentos da proposta.")
    print(json.dumps({k: v for k, v in proposta.items() if k != "snapshot"}, ensure_ascii=False, indent=2))
    while True:
        escolha = input("aprovar / rejeitar / sair: " if nivel else "aprovar / rejeitar / editar / sair: ").strip().lower()
        if escolha == "sair":
            return None
        if escolha not in ({"aprovar", "rejeitar"} if nivel else {"aprovar", "rejeitar", "editar"}):
            print("Opção inválida.")
            continue
        decisao = {"operacao_id": proposta["operacao_id"], "acao": escolha, "argumentos": None}
        if escolha == "editar":
            try:
                args = json.loads(input("Informe os argumentos completos em JSON: "))
                if not isinstance(args, dict):
                    raise ValueError("Objeto JSON esperado.")
                from agent.loja_governanca import normalizar_argumentos
                from agent.loja_tools import TOOLS
                tool = next(t for t in TOOLS if t.name == proposta["ferramenta"])
                args = normalizar_argumentos(tool, args)
            except (ValueError, TypeError, StopIteration):
                print("Argumentos inválidos. Nenhuma alteração realizada.")
                continue
            print("Argumentos editados:", json.dumps(args, ensure_ascii=False))
            if input("Confirma a edição e execução? (sim/não): ").strip().lower() != "sim":
                continue
            decisao["argumentos"] = args
        return decisao


def exibir_resposta(resposta):
    print(f"\nShopBot: {resposta.resposta}")
    print("[SAÍDA ESTRUTURADA]", json.dumps(resposta.model_dump(exclude_none=True), ensure_ascii=False))


def chat_governado(agente, thread_id, handler, *, data_dir=None, caminho_log="logs/trajetoria_tools.json"):
    """CLI da etapa 3; retoma inclusive após sair/reiniciar o processo."""
    ctrl = ControladorGovernado(agente, thread_id, callbacks=[handler], data_dir=data_dir)
    print("Modo hierárquico: autorização por risco. Digite sair para encerrar." if agente.name == "ShopBotHierarquico"
          else "Modo governado: alterações dependem de autorização humana. Digite sair para encerrar.")
    while True:
        try:
            pausa = ctrl.pendencia()
            if pausa:
                decisao = solicitar_decisao(pausa["proposta"])
                if decisao is None:
                    print("Autorização permanece pendente no checkpoint.")
                    break
                resposta = ctrl.retomar(decisao, exibir_progresso)
            else:
                entrada = input("\nVocê: ").strip()
                if entrada.lower() in {"sair", "exit"}:
                    break
                if not entrada:
                    continue
                if entrada.lower() == "ajuda":
                    print("Exemplos: consulte o catálogo, pergunte o prazo Sedex ou adicione um produto pelo ID.")
                    continue
                resposta = ctrl.iniciar(entrada, exibir_progresso)
            exibir_resposta(resposta)
            handler.salvar_trajetoria(caminho_log)
            if resposta.status != "aguardando_autorizacao":
                handler.limpar_turno()
        except (EOFError, KeyboardInterrupt):
            print("\nEncerrando. Verifique o checkpoint e o estado comercial antes de repetir operações.")
            break
        except (TurnoOcupado, ValueError) as exc:
            print(f"[CONTROLE] {exc}")
        except Exception as exc:
            print(f"[FALLBACK HUMANO] {type(exc).__name__}: execução não concluída. Verifique o checkpoint e os registros.")
            break
    handler.salvar_trajetoria(caminho_log)
    return 0
