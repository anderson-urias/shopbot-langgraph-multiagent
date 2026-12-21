"""Convenções A2A internas (aula 4): cartões, descoberta, tarefas e mensagens.

O transporte é o estado persistido do grafo: enviar e receber acontecem em nós
distintos. Não implementa servidor HTTP, SDK A2A nem autenticação de rede.
"""
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field


def agora():
    return datetime.now(timezone.utc).isoformat()


class AgentSkill(BaseModel):
    id: str
    name: str
    description: str
    tags: list[str]
    examples: list[str] = Field(default_factory=list)


class AgentCard(BaseModel):
    name: str
    description: str
    url: str
    version: str = "1.0.0"
    authentication: dict = Field(default_factory=lambda: {"schemes": []})  # local, sem endpoint de rede
    capabilities: dict = Field(default_factory=lambda: {
        "streaming": False, "pushNotifications": False, "stateTransitionHistory": True,
    })
    defaultInputModes: list[str] = Field(default_factory=lambda: ["application/json"])
    defaultOutputModes: list[str] = Field(default_factory=lambda: ["application/json"])
    skills: list[AgentSkill]


EstadoTarefa = Literal["submitted", "input-required", "working", "completed", "failed"]


class A2ATask(BaseModel):
    task_id: str = Field(default_factory=lambda: str(uuid4()))
    sender: str
    recipient: str
    skill_id: str
    status: EstadoTarefa = "submitted"
    payload: dict
    clarification_prompt: str | None = None
    result: dict | None = None
    history: list[dict] = Field(default_factory=list)

    def transition(self, novo: EstadoTarefa, mensagem: str, sender: str, recipient: str):
        permitidos = {
            "submitted": {"input-required", "working", "failed"},
            "input-required": {"submitted", "failed"},
            "working": {"completed", "failed"},
            "completed": set(), "failed": set(),
        }
        if novo not in permitidos[self.status]:
            raise ValueError(f"Transição A2A inválida: {self.status} -> {novo}")
        self.history.append({
            "from_state": self.status, "to_state": novo, "sender": sender,
            "recipient": recipient, "message": mensagem, "timestamp": agora(),
        })
        self.status = novo


class A2ADiscoveryRegistry:
    """Registro local de cartões; sem endpoint de rede."""
    def __init__(self, papeis):
        papeis = dict(papeis)
        papeis["comercial"] += " Neste modo, alterações são apenas propostas; a escrita exige autorização humana."
        self.cards = {
            papel: AgentCard(
                name=papel, description=descricao, url=f"local://shopbot/{papel}",
                skills=[AgentSkill(id=f"{papel}.atender", name=papel,
                                   description=descricao, tags=[papel],
                                   examples={"catalogo": ["Buscar produto pelo nome"],
                                             "comercial": ["Propor inclusão no carrinho"],
                                             "politicas": ["Consultar prazo Sedex"]}[papel])],
            ) for papel, descricao in papeis.items()
        }

    def discover_by_tag(self, tag):
        return [card for card in self.cards.values()
                if any(tag in skill.tags for skill in card.skills)]

    def enviar(self, papel, tarefa):
        card, = self.discover_by_tag(papel)
        task = A2ATask(sender="supervisor", recipient=card.name, skill_id=card.skills[0].id,
                       payload={"tarefa": tarefa})
        task.history.append({"from_state": None, "to_state": "submitted", "sender": "supervisor",
                             "recipient": card.name, "message": "Solicitação de tarefa",
                             "timestamp": agora()})
        return task

    def negociar(self, task):
        """Recepção pelo destinatário: solicita contexto antes de aceitar trabalho."""
        card = self.cards[task.recipient]
        if task.status != "submitted" or task.skill_id not in {s.id for s in card.skills}:
            raise ValueError("Skill ou estado A2A inválido")
        if not task.payload.get("contexto"):
            task.clarification_prompt = "Envie o pedido original e as evidências das tarefas anteriores."
            task.transition("input-required", task.clarification_prompt, task.recipient, task.sender)
        else:
            task.clarification_prompt = None
            task.transition("working", "Contexto recebido; tarefa aceita.", task.recipient, task.sender)
        return task

    def complementar(self, task, contexto):
        """Resposta do remetente à negociação; mantém o mesmo identificador."""
        if task.status != "input-required":
            raise ValueError("Não há pedido de clarificação pendente")
        task.payload["contexto"] = contexto
        task.transition("submitted", "Contexto e dependências fornecidos.", task.sender, task.recipient)
        return task
