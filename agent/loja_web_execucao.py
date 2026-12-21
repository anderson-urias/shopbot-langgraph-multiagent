"""Worker local de turnos e retomadas. Nenhuma chamada a Streamlit na thread.

Uma tarefa ativa por identidade de sessão/modo no processo; o controlador
continua responsável pelo lock entre processos, checkpoints e autorização.
"""
from dataclasses import dataclass, field
from threading import Lock, Thread
from uuid import uuid4

from agent.loja_controlador import TurnoOcupado
from agent.loja_governanca import mascarar_pii
from agent.loja_web import abrir_sessao_web, capturar_visao, decidir, VisaoWeb

ETAPAS = {
    "preparar": "Solicitação recebida",
    "supervisor": "Supervisor definiu a próxima etapa",
    "catalogo": "Relatório do catálogo recebido",
    "politicas": "Relatório de políticas recebido",
    "comercial": "Relatório comercial recebido",
    "monitorar_operacao": "Proposta comercial verificada",
    "auditar_fidelidade": "Auditoria de fidelidade concluída",
    "sintetizar": "Resposta preparada",
    "monitorar_saida": "Verificação factual concluída",
    "autorizar": "Decisão humana recebida",
    "executar_autorizada": "Resultado da operação recebido",
    "concluir_operacao": "Resposta comercial concluída",
    "__interrupt__": "Autorização humana solicitada",
}


@dataclass(frozen=True)
class Execucao:
    id: str
    antes: VisaoWeb
    mensagem: str | None
    etapas: tuple[str, ...]
    ativo: bool
    depois: VisaoWeb | None
    erro: str | None


@dataclass
class _Trabalho:
    antes: VisaoWeb
    mensagem: str | None = None
    id: str = field(default_factory=lambda: uuid4().hex)
    etapas: list[str] = field(default_factory=list)
    ativo: bool = True
    depois: VisaoWeb | None = None
    erro: str | None = None


class ExecutorWeb:
    def __init__(self):
        self._lock = Lock()
        self._tarefas = {}

    def consultar(self, chave):
        with self._lock:
            t = self._tarefas.get(chave)
            return (Execucao(t.id, t.antes, t.mensagem, tuple(t.etapas),
                             t.ativo, t.depois, t.erro) if t else None)

    def iniciar(self, chave, antes, *, observado=None, mensagem=None, decisao=None):
        """Enfileira apenas um comando explícito; o widget não escreve no banco."""
        if antes.sessao != f"web_{chave[0]}_{chave[2]}":
            raise ValueError("Visão comercial pertence a outra sessão.")
        if (mensagem is None) == (decisao is None):
            raise ValueError("Envie uma mensagem ou uma decisão, não ambas.")
        if mensagem is not None and (antes.pausa or antes.incompleta or not mensagem.strip()
                                     or len(mensagem) > 8000):
            raise ValueError("Mensagem inválida ou solicitação pendente.")
        if decisao is not None:
            papel, operacao_id, acao = decisao
            p = (antes.pausa or {}).get("proposta", {})
            if (p.get("operacao_id") != operacao_id or
                p.get("contexto_recurso", {}).get("autorizacao") != papel or
                papel not in {"cliente", "operador"} or acao not in {"aprovar", "rejeitar"}):
                raise ValueError("Decisão não pertence a esta autorização.")
        with self._lock:
            anterior = self._tarefas.get(chave)
            if anterior and anterior.ativo:
                raise TurnoOcupado("Há um turno em execução.")
            if (anterior.id if anterior else None) != observado:
                raise TurnoOcupado("A sessão foi atualizada. Confira o estado antes de enviar novamente.")
            t = _Trabalho(antes, mascarar_pii(mensagem) if mensagem is not None else None)
            self._tarefas[chave] = t
            thread = Thread(target=self._executar, args=(chave, t, decisao), daemon=True,
                            name="shopbot-turno")
            try:
                thread.start()
            except Exception:
                t.ativo = False
                t.erro = "Não foi possível iniciar o processamento."
                t.depois = antes
                raise TurnoOcupado(t.erro)
            return t.id

    def _executar(self, chave, t, decisao):
        depois, erro = None, None

        def progresso(no, _dados):
            etapa = ETAPAS.get(no)
            if etapa:
                with self._lock:
                    if not t.etapas or t.etapas[-1] != etapa:
                        t.etapas.append(etapa)

        try:
            modo, base_dir, sessao_base = chave
            with abrir_sessao_web(modo, base_dir=base_dir, sessao_base=sessao_base) as (ctrl, repo):
                try:
                    if t.mensagem is not None:
                        ctrl.iniciar(t.mensagem, progresso)
                    else:
                        papel, operacao_id, acao = decisao
                        decidir(ctrl, papel, {"operacao_id": operacao_id}, acao, progresso)
                except (TurnoOcupado, ValueError):
                    erro = "Solicitação não concluída. Confira a conversa e o estado antes de reenviar."
                except Exception as exc:
                    erro = f"Processamento não concluído ({type(exc).__name__}). Confira os registros; não repita automaticamente."
                # Capturado mesmo em caso de exceção: a escrita pode já ter
                # ocorrido e o checkpoint pode estar incompleto. Nunca repetir.
                depois = capturar_visao(ctrl, repo)
        except Exception as exc:
            erro = (f"Não foi possível atualizar o estado ({type(exc).__name__}). "
                    "Use Atualizar dados antes de continuar; não repita operações.")
        finally:
            with self._lock:
                t.depois = depois
                t.erro = erro
                t.ativo = False


EXECUTOR = ExecutorWeb()
