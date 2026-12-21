"""Adaptador das interfaces. O grafo e o banco continuam sendo a fonte da verdade."""
import os
import re
from contextlib import contextmanager, nullcontext
from pathlib import Path
from dataclasses import dataclass
from langsmith import tracing_context
from langgraph.checkpoint.sqlite import SqliteSaver
from agent.llm import chave_configurada
from agent.loja_comercial import SQLiteComercial, criar_repositorio, produto_real
from agent.loja_controlador import ControladorGovernado
from agent.loja_hierarquico import criar_hierarquico
from agent.loja_demo_local import consultar_politicas_loja
from agent.loja_tools import buscar_produtos_catalogo, converter_preco_para_brl

BASE = Path(__file__).resolve().parent.parent / "data" / "interface"
MODOS = ("real", "demonstracao")


def chave_web(modo, *, base_dir=None, sessao_base=None):
    """Identidade imutável do worker, incluindo a raiz dos dados."""

    if modo not in MODOS:
        raise ValueError("Modo inválido.")
    sessao_base = sessao_base or os.getenv("SHOPBOT_WEB_SESSION", "shopbot01")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", sessao_base):
        raise ValueError("SHOPBOT_WEB_SESSION deve ter 1 a 80 letras, números, hífens ou underscores.")
    return (modo, str(Path(base_dir or BASE).resolve()), sessao_base)


@contextmanager
def abrir_sessao_web(modo, *, base_dir=None, sessao_base=None):
    """Conexões próprias por chamada (inclusive na thread de trabalho)."""
    modo, base_dir, sessao_base = chave_web(modo, base_dir=base_dir, sessao_base=sessao_base)
    sessao = f"web_{modo}_{sessao_base}"
    raiz = Path(base_dir) / modo
    raiz.mkdir(parents=True, exist_ok=True)
    if not chave_configurada():
        raise ValueError("Configure a chave do provedor LLM no .env.")
    # O modo demonstração possui LLM real, mas tracing remoto é dispensado.
    ctx = nullcontext() if modo == "real" else tracing_context(enabled=False)
    with ctx, SqliteSaver.from_conn_string(str(raiz / "checkpoints.sqlite3")) as saver:
        if modo == "real":
            repo = criar_repositorio(sessao, data_dir=raiz)
            parametros = {}
        else:
            repo = SQLiteComercial(raiz / "comercial.sqlite3", sessao)
            parametros = {
                "ferramentas_rede": [buscar_produtos_catalogo, converter_preco_para_brl,
                                     consultar_politicas_loja],
                "obter_produto": produto_real
            }
        grafo = criar_hierarquico(saver, repo=repo, sessao=sessao, dummy=False,
                                  admin=False, data_dir=raiz, **parametros)
        yield ControladorGovernado(grafo, sessao, data_dir=raiz), repo


def decidir(ctrl, papel, proposta, acao, progresso=None):
    """Decisão explícita da área autorizada; nunca chama uma tool de escrita."""
    if papel not in {"cliente", "operador"} or acao not in {"aprovar", "rejeitar"}:
        raise ValueError("Decisão inválida.")
    return ctrl.retomar({"operacao_id": proposta["operacao_id"], "acao": acao,
                        "argumentos": None}, progresso, papel=papel)


def resumo_checkpoint(ctrl):
    """Consulta o checkpoint com o mesmo lock da execução, evitando estado parcial."""
    with ctrl.lock():
        estado = ctrl.estado()
        return estado.values, ctrl.interrupcao(estado), bool(estado.next)


def consenso_do_turno(estado):
    import json
    for r in estado.get("relatorios", []):
        for e in r.get("evidencias", []):
            if e["ferramenta"] == "consenso_recomendacao":
                try:
                    return json.loads(e["saida"])
                except (TypeError, ValueError):
                    return None
    return None


def _historico_checkpoint(ctrl, *, limite=20):
    """Chamado somente sob o lock do controlador."""
    tipos = {"auditoria_fidelidade", "decisao_humana", "resultado_operacao",
             "veto_fidelidade", "monitor_saida", "fallback_humano", "falha_especialista"}
    vistos = {}
    for checkpoint in ctrl.grafo.get_state_history(ctrl.config, limit=120):
        for evento in checkpoint.values.get("eventos_governanca", []):
            if evento.get("tipo") in tipos:
                chave = (evento.get("timestamp"), evento.get("tipo"), evento.get("operacao_id"))
                vistos[chave] = evento
        if len(vistos) >= limite:
            break
    return sorted(vistos.values(), key=lambda e: e["timestamp"], reverse=True)[:limite]


def historico_governanca(ctrl, *, limite=20):
    """Eventos recentes dos checkpoints (não um ledger de auditoria integral)."""
    with ctrl.lock():
        return _historico_checkpoint(ctrl, limite=limite)


@dataclass(frozen=True)
class VisaoWeb:
    """Snapshot somente para renderização; nunca serve de autorização."""
    estado: dict
    pausa: dict | None
    incompleta: bool
    comercial: dict
    historico: list[dict]
    sessao: str
    persistencia: str


def capturar_visao(ctrl, repo):
    """Leitura fora do turno ativo, sob o mesmo lock; nenhuma escrita."""
    with ctrl.lock():
        estado = ctrl.estado()
        return VisaoWeb(estado=estado.values, pausa=ctrl.interrupcao(estado),
                        incompleta=bool(estado.next), comercial=repo.estado(),
                        historico=_historico_checkpoint(ctrl), sessao=repo.sessao,
                        persistencia=type(repo).__name__)


def ler_visao(chave):
    modo, base_dir, sessao_base = chave
    with abrir_sessao_web(modo, base_dir=base_dir, sessao_base=sessao_base) as (ctrl, repo):
        return capturar_visao(ctrl, repo)
