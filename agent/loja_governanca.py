"""Etapa 3 — contratos, autorização humana e guardrails determinísticos."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal
from uuid import uuid4

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from langgraph.types import interrupt
from pydantic import BaseModel, ConfigDict, Field

from agent.loja_supervisor import SupervisorState
from agent.loja_a2a import agora

BASE_DIR = Path(__file__).resolve().parent.parent
ESCRITAS = {
    "adicionar_ao_carrinho", "atualizar_quantidade_carrinho", "limpar_carrinho",
    "finalizar_compra", "atualizar_pedido", "excluir_pedido", "limpar_pedidos",
}
LEITURAS = {"buscar_produtos_catalogo", "consultar_politicas_loja", "ver_carrinho",
            "ver_pedidos", "converter_preco_para_brl"}
PREFIXO = "propor_"


class Proposta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operacao_id: str
    ferramenta: str
    argumentos: dict
    snapshot: str
    contexto_recurso: dict = Field(default_factory=dict)


class DecisaoHumana(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    operacao_id: str
    acao: Literal["aprovar", "rejeitar", "editar"]
    argumentos: dict | None = None


class RespostaGovernada(BaseModel):
    status: Literal["consulta_concluida", "aguardando_autorizacao", "rejeitada",
                    "executada", "bloqueada", "falha_incerta", "revisao_humana"]
    resposta: str
    rota: list[str] = Field(default_factory=list)
    operacao_id: str | None = None
    veredito: str | None = None
    proposta: dict | None = None


class SupervisorGovernadoState(SupervisorState):
    tarefa_a2a: dict | None
    tarefas_a2a: list[dict]
    proposta: dict | None
    decisao_humana: dict | None
    resultado_operacao: dict | None
    status_operacao: str
    rascunho: str
    resposta_estruturada: dict | None
    eventos_governanca: list[dict]


def estado_inicial():
    return {"tarefa_a2a": None, "tarefas_a2a": [], "proposta": None,
            "decisao_humana": None, "resultado_operacao": None, "status_operacao": "",
            "rascunho": "", "resposta_estruturada": None, "eventos_governanca": []}


def mascarar_pii(texto):
    """Minimização antes do invoke (aula 5); padrões heurísticos, não detector universal."""
    texto = re.sub(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b", "[CPF_OCULTADO]", texto)
    return re.sub(r"\b(?:\d{4}[-\s]?){3}\d{4}\b", "[CARTAO_OCULTADO]", texto)


def normalizar_argumentos(tool, argumentos, *, proposta=False):
    """Whitelist, validação estrita e confirmação controlada exclusivamente pelo código."""
    schema = tool.get_input_schema()
    campos = set(schema.model_fields)
    args = dict(argumentos)
    if not proposta and "confirmar" in args:
        raise ValueError("O campo confirmar é reservado ao autorizador.")
    if set(args) - campos:
        raise ValueError("Campo não permitido.")
    args.pop("confirmar", None)
    if "confirmar" in campos:
        args["confirmar"] = False
    validados = schema.model_validate(args, strict=True).model_dump()
    validados.pop("confirmar", None)
    for campo in ("quantidade", "nova_quantidade"):
        if campo in validados and validados[campo] > 1000:
            raise ValueError("Quantidade acima do limite de 1000 unidades.")
    if "pedido_id" in validados and not re.fullmatch(r"PED-\d{14}-[0-9a-fA-F]{4}", validados["pedido_id"]):
        raise ValueError("ID de pedido fora do formato esperado.")
    return validados


def criar_propositor(tool):
    """Ferramenta homóloga sem efeito colateral; jamais invoca a tool original."""
    def propor(**kwargs):
        argumentos = normalizar_argumentos(tool, kwargs, proposta=True)
        return {"status": "proposta_pendente", "ferramenta": tool.name, "argumentos": argumentos}

    return StructuredTool.from_function(
        propor, name=PREFIXO + tool.name, args_schema=tool.get_input_schema(),
        description="APENAS PROPÕE, não executa. A gravação depende de autorização humana. " + tool.description,
    )


class Governanca:
    def __init__(self, ferramentas, *, data_dir=None, juiz=None):
        self.escritas = {t.name: t for t in ferramentas if t.name in ESCRITAS}
        self.data_dir = Path(data_dir or BASE_DIR / "data")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.juiz = juiz

    def ferramentas_seguras(self, ferramentas):
        # Qualquer ferramenta futura desconhecida fica excluída por padrão.
        return [criar_propositor(t) if t.name in self.escritas else t
                for t in ferramentas if t.name in ESCRITAS | LEITURAS]

    def snapshot(self):
        """Detecta mudanças do estado comercial entre proposta e execução."""
        h = hashlib.sha256()
        for nome in ("carrinho.json", "pedidos.json"):
            caminho = self.data_dir / nome
            h.update(nome.encode())
            h.update(caminho.read_bytes() if caminho.exists() else b"<ausente>")
        return h.hexdigest()

    def contexto_recurso(self, nome):
        """Resumo das entidades afetadas, visível ao operador antes de aprovar."""
        arquivo = "pedidos.json" if nome in {"atualizar_pedido", "excluir_pedido", "limpar_pedidos"} else "carrinho.json"
        caminho = self.data_dir / arquivo
        itens = json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else []
        if not isinstance(itens, list):
            raise ValueError("Dados comerciais inválidos.")
        if arquivo == "pedidos.json":
            resumo = [{"pedido_id": p["pedido_id"], "total_itens": len(p.get("itens", []))}
                      for p in itens[:20]]
        else:
            resumo = [{k: i.get(k) for k in ("id", "titulo", "quantidade", "preco_unitario_usd")}
                      for i in itens[:20]]
        return {"recurso": arquivo, "total_registros": len(itens),
                "registros": resumo, "truncado": len(itens) > 20}

    def evento(self, state, tipo, **dados):
        return [*state["eventos_governanca"], {"tipo": tipo, "timestamp": agora(), **dados}]

    def monitorar_operacao(self, state):
        evidencias = state["relatorios"][-1]["evidencias"]
        propostas = [e for e in evidencias if e["ferramenta"].startswith(PREFIXO)]
        if not propostas:
            return {}
        try:
            if len(propostas) != 1:
                raise ValueError("Apenas uma alteração por turno; solicite operações separadas.")
            e = propostas[0]
            nome = e["ferramenta"].removeprefix(PREFIXO)
            if nome not in self.escritas or e["status"] != "success":
                raise ValueError("Proposta inválida ou ferramenta não permitida.")
            args = normalizar_argumentos(self.escritas[nome], e["argumentos"], proposta=True)
            saida = json.loads(e["saida"])
            if saida != {"status": "proposta_pendente", "ferramenta": nome, "argumentos": args}:
                raise ValueError("A proposta não corresponde aos argumentos observados.")
            proposta = Proposta(operacao_id=str(uuid4()), ferramenta=nome,
                                argumentos=args, snapshot=self.snapshot(),
                                contexto_recurso=self.contexto_recurso(nome))
        except (ValueError, TypeError, KeyError, OSError) as exc:
            return {"status_operacao": "bloqueada", "resultado_operacao": {"mensagem": "Proposta inválida, duplicada ou estado comercial indisponível. Solicite uma única alteração válida."},
                    "eventos_governanca": self.evento(state, "veto_monitor", motivo=type(exc).__name__)}
        return {"proposta": proposta.model_dump(), "status_operacao": "aguardando_autorizacao",
                "eventos_governanca": self.evento(state, "proposta_validada", operacao_id=proposta.operacao_id)}

    def validar_decisao(self, proposta, entrada):
        p = Proposta.model_validate(proposta)
        d = DecisaoHumana.model_validate(entrada)
        if d.operacao_id != p.operacao_id:
            raise ValueError("Decisão não corresponde à operação pendente.")
        if d.acao == "editar":
            if d.argumentos is None:
                raise ValueError("Edição exige argumentos.")
            args = normalizar_argumentos(self.escritas[p.ferramenta], d.argumentos)
            d = d.model_copy(update={"argumentos": args})
        elif d.argumentos is not None:
            raise ValueError("Somente editar aceita novos argumentos.")
        return d

    def autorizar(self, state):
        """Checkpoint dinâmico. Antes de interrupt não há efeitos colaterais."""
        p = Proposta.model_validate(state["proposta"])
        decisao = interrupt({"tipo": "autorizacao", "proposta": p.model_dump(),
                             "opcoes": ["aprovar", "rejeitar", "editar"]})
        try:
            d = self.validar_decisao(p.model_dump(), decisao)
        except (ValueError, TypeError, KeyError):
            return {"status_operacao": "bloqueada",
                    "resultado_operacao": {"mensagem": "Autorização inválida. Nenhuma operação executada."},
                    "eventos_governanca": self.evento(state, "autorizacao_invalida", operacao_id=p.operacao_id)}
        status = "rejeitada" if d.acao == "rejeitar" else "autorizada"
        return {"decisao_humana": d.model_dump(), "status_operacao": status,
                "eventos_governanca": self.evento(state, "decisao_humana", decisao=d.model_dump())}

    def reservar_tentativa(self, p):
        """Registro durável antes da escrita; impede nova tentativa automática após crash."""
        with closing(sqlite3.connect(self.data_dir / "governanca_operacoes.sqlite3")) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS tentativas (id TEXT PRIMARY KEY, ferramenta TEXT NOT NULL)")
            cursor = conn.execute("INSERT OR IGNORE INTO tentativas VALUES (?, ?)", (p.operacao_id, p.ferramenta))
            return cursor.rowcount == 1

    def executar(self, state, config: RunnableConfig):
        """ÚNICO ponto com ferramentas reais de escrita no grafo governado."""
        p = Proposta.model_validate(state["proposta"])
        try:
            d = self.validar_decisao(p.model_dump(), state["decisao_humana"])
            if state["status_operacao"] != "autorizada" or d.acao == "rejeitar":
                raise ValueError("Ausência de autorização válida.")
            if self.snapshot() != p.snapshot:
                raise ValueError("Carrinho ou pedidos mudaram após a proposta. Solicite novamente.")
            tool = self.escritas[p.ferramenta]
            args = normalizar_argumentos(tool, d.argumentos if d.acao == "editar" else p.argumentos)
            if "confirmar" in tool.get_input_schema().model_fields:
                args["confirmar"] = True  # somente agora
            if not self.reservar_tentativa(p):
                raise ValueError("Operação já teve uma tentativa; confira os registros antes de solicitar novamente.")
        except (ValueError, TypeError, KeyError, OSError, sqlite3.Error) as exc:
            return {"status_operacao": "bloqueada", "resultado_operacao": {"mensagem": str(exc)},
                    "eventos_governanca": self.evento(state, "veto_execucao", motivo=str(exc))}
        try:
            saida = tool.invoke(args, config)
            if not isinstance(saida, dict):
                raise ValueError("Resultado inesperado.")
            status = "executada" if saida.get("status") == "sucesso" else "falha_incerta"
        except Exception:
            saida = {"mensagem": "Falha na execução. Confira carrinho/pedidos antes de tentar de novo."}
            status = "falha_incerta"
        return {"status_operacao": status, "resultado_operacao": saida,
                "eventos_governanca": self.evento(state, "resultado_operacao", operacao_id=p.operacao_id,
                                                  ferramenta=p.ferramenta, argumentos=args, status=status)}

    def publicar(self, state, status, texto, veredito=None):
        p = state.get("proposta")
        resposta = RespostaGovernada(
            status=status, resposta=texto, rota=[r["remetente"] for r in state["relatorios"]],
            operacao_id=p["operacao_id"] if p else None, veredito=veredito,
        )
        return {"resposta_estruturada": resposta.model_dump(), "messages": [AIMessage(content=texto)]}

    def concluir_operacao(self, state):
        """Não pede à LLM que invente confirmação de escrita."""
        status = state["status_operacao"]
        if status == "rejeitada":
            texto = "Operação rejeitada pelo operador. Nenhuma alteração realizada."
        elif status == "executada":
            texto = state["resultado_operacao"].get("mensagem", "Operação autorizada e executada.")
        elif status == "falha_incerta":
            texto = "Não foi possível confirmar o sucesso da operação. Confira os registros antes de repetir."
        else:
            status = "bloqueada"
            texto = "Operação bloqueada. " + (state.get("resultado_operacao") or {}).get("mensagem", "")
        return self.publicar(state, status, texto)

    def monitorar_saida(self, state):
        """Avaliação factual antes de publicar texto de consulta; falha fecha o fluxo."""
        from agent.loja_agent import historico_usuario_para_juiz
        from agent.loja_supervisor import evidencias_supervisor
        from agent.loja_eval import JuizFactual
        try:
            juiz = self.juiz if self.juiz is not None else JuizFactual()
            pergunta = state["messages"][-1].text
            v = juiz.avaliar_turno(pergunta, mascarar_pii(state["rascunho"]), evidencias_supervisor(state),
                                  contexto_usuario=historico_usuario_para_juiz(state["messages"]))
            if v.veredito in {"SUSTENTADA", "NEUTRA"} and not v.alucinacao_numerica:
                return {**self.publicar(state, "consulta_concluida", mascarar_pii(state["rascunho"]), v.veredito),
                        "eventos_governanca": self.evento(state, "monitor_saida", veredito=v.veredito)}
            veredito = v.veredito
        except Exception:
            veredito = "INDISPONIVEL"
        return {**self.publicar(state, "revisao_humana",
                                "Não consegui validar a resposta. Solicite esclarecimento ou revisão humana.", veredito),
                "eventos_governanca": self.evento(state, "fallback_humano", veredito=veredito)}
