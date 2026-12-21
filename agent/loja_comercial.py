"""Etapa 5 — contrato comercial por sessão, PostgreSQL/Supabase ou SQLite offline.

O LLM não conhece a credencial, a sessão nem a versão. O nó autorizado
é o único consumidor de executar(). O backend remoto valida versão e
grava pedido + itens + limpeza do carrinho numa única transação.
"""
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from urllib.parse import urlsplit

import requests
from langchain_core.tools import StructuredTool
from agent.loja_tools import (TOOLS, API_URL, ItemCarrinho, buscar_produtos_catalogo,
                               converter_preco_para_brl)

BASE_DIR = Path(__file__).resolve().parent.parent


def pedido_id():
    return f"PED-{datetime.now(timezone.utc):%Y%m%d%H%M%S}-{uuid4().hex[:4]}"


def estado_vazio():
    return {"status": "sucesso", "versao": 0, "carrinho": [], "pedidos": []}


def bloqueada(mensagem):
    return {"status": "bloqueada", "mensagem": mensagem}


def validar_sessao(sessao):
    if not isinstance(sessao, str) or not 1 <= len(sessao) <= 128:
        raise ValueError("Sessão comercial inválida.")
    return sessao


def calcular_item(item):
    return ItemCarrinho.model_validate(item).model_dump()


def totais(estado):
    estado["carrinho"] = [calcular_item(i) for i in estado["carrinho"]]
    for p in estado["pedidos"]:
        p["itens"] = [calcular_item(i) for i in p["itens"]]
        p["total_usd"] = round(sum(i["subtotal_usd"] for i in p["itens"]), 2)
    return estado


class SQLiteComercial:
    """Backend de demonstração: versão e idempotência no mesmo commit SQLite."""
    def __init__(self, caminho, sessao):
        self.caminho = Path(caminho)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self.sessao = validar_sessao(sessao)
        with closing(sqlite3.connect(self.caminho)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS estados (sessao TEXT PRIMARY KEY, dados TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS operacoes (sessao TEXT, id TEXT, PRIMARY KEY(sessao,id))")

    def _carregar(self, conn):
        r = conn.execute("SELECT dados FROM estados WHERE sessao=?", (self.sessao,)).fetchone()
        return json.loads(r[0]) if r else estado_vazio()

    def estado(self):
        with closing(sqlite3.connect(self.caminho)) as conn:
            return totais(self._carregar(conn))

    def executar(self, acao, args, versao, operacao):
        with closing(sqlite3.connect(self.caminho)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            estado = self._carregar(conn)
            if estado["versao"] != versao or conn.execute(
                "SELECT 1 FROM operacoes WHERE sessao=? AND id=?", (self.sessao, operacao)
            ).fetchone():
                return bloqueada("Estado alterado ou operação já registrada.")
            carrinho, pedidos = estado["carrinho"], estado["pedidos"]
            id = args.get("produto_id")
            item = next((i for i in carrinho if i["id"] == id), None)
            ped = next((p for p in pedidos if p["pedido_id"] == args.get("pedido_id") and p["status"] == "registrado"), None)
            if acao == "adicionar_ao_carrinho":
                qtd = args["quantidade"]
                if not 1 <= qtd <= 1000 or (item and item["quantidade"] + qtd > 1000):
                    return bloqueada("Quantidade inválida.")
                if item:
                    item["quantidade"] += qtd
                else:
                    carrinho.append(calcular_item({"id": id, "titulo": args["titulo"],
                                                    "preco_unitario_usd": args["preco_unitario_usd"], "quantidade": qtd}))
                msg = f"Adicionado: {qtd} unidade(s) de {args['titulo']}."
            elif acao == "atualizar_quantidade_carrinho":
                qtd = args["nova_quantidade"]
                if not item or not 0 <= qtd <= 1000:
                    return bloqueada("Item ou quantidade inválida.")
                if qtd == 0:
                    carrinho.remove(item)
                else:
                    item["quantidade"] = qtd
                msg = f"Quantidade do produto {id} atualizada para {qtd}."
            elif acao == "limpar_carrinho":
                carrinho.clear()
                msg = "Carrinho esvaziado."
            elif acao == "finalizar_compra":
                if not carrinho:
                    return bloqueada("Carrinho vazio.")
                ped_id = args["pedido_id"]
                if any(p["pedido_id"] == ped_id for p in pedidos):
                    return bloqueada("ID de pedido duplicado.")
                pedidos.append({"pedido_id": ped_id, "data_hora": datetime.now(timezone.utc).isoformat(),
                                "status": "registrado", "itens": list(carrinho)})
                carrinho.clear()
                msg = f"Pedido {ped_id} registrado. Nenhum pagamento real processado."
            elif acao == "atualizar_pedido":
                itens = ped["itens"] if ped else []
                item = next((i for i in itens if i["id"] == id), None)
                qtd = args["nova_quantidade"]
                if not item or not 0 <= qtd <= 1000:
                    return bloqueada("Pedido, item ou quantidade inválida.")
                if qtd == 0:
                    itens.remove(item)
                else:
                    item["quantidade"] = qtd
                msg = f"Pedido {ped['pedido_id']} atualizado."
            elif acao == "excluir_pedido":
                if not ped:
                    return bloqueada("Pedido ativo não encontrado.")
                ped["status"] = "cancelado"
                msg = f"Pedido {ped['pedido_id']} cancelado. Nenhum estorno processado."
            elif acao == "limpar_pedidos":
                for p in pedidos:
                    p["status"] = "cancelado"
                msg = "Pedidos ativos cancelados; histórico preservado. Nenhum estorno processado."
            else:
                return bloqueada("Ação desconhecida.")
            estado["versao"] += 1
            totais(estado)
            conn.execute("INSERT INTO operacoes VALUES (?,?)", (self.sessao, operacao))
            conn.execute("INSERT INTO estados VALUES (?,?) ON CONFLICT(sessao) DO UPDATE SET dados=excluded.dados",
                         (self.sessao, json.dumps(estado, ensure_ascii=False)))
            return {**estado, "mensagem": msg}


class SupabaseComercial:
    def __init__(self, sessao):
        self.sessao = validar_sessao(sessao)
        url = os.getenv("SUPABASE_URL", "").rstrip("/")
        chave = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
        if urlsplit(url).scheme != "https" or not urlsplit(url).hostname or not chave:
            raise ValueError("Configure URL HTTPS e chave de backend do Supabase.")
        self.url = url + "/rest/v1/rpc/shopbot_comercial_v1"
        self.headers = {"apikey": chave, "Content-Type": "application/json"}
        if not chave.startswith("sb_secret_"):
            self.headers["Authorization"] = "Bearer " + chave

    def _rpc(self, acao, args, versao=None, operacao=None):
        try:
            resp = requests.post(self.url, headers=self.headers, timeout=30, allow_redirects=False,
                                 json={"p_sessao": self.sessao, "p_acao": acao, "p_args": args,
                                       "p_versao": versao, "p_operacao": operacao})
        except requests.RequestException as exc:
            raise RuntimeError("Falha de comunicação com o banco comercial.") from exc
        if not 200 <= resp.status_code < 300:
            raise RuntimeError(f"Banco comercial HTTP {resp.status_code}. Confira SQL, permissões e registros.")
        resultado = resp.json()
        if not isinstance(resultado, dict) or resultado.get("status") not in {"sucesso", "bloqueada"}:
            raise RuntimeError("Contrato comercial inválido.")
        return resultado

    def estado(self):
        resultado = self._rpc("estado", {})
        if resultado["status"] != "sucesso":
            raise RuntimeError("Estado comercial indisponível.")
        return resultado

    def executar(self, acao, args, versao, operacao):
        return self._rpc(acao, args, versao, operacao)


def criar_repositorio(sessao, *, dummy=False, data_dir=None):
    pasta = Path(data_dir or BASE_DIR / "data")
    if dummy:
        return SQLiteComercial(pasta / "comercial_dummy.sqlite3", sessao)
    backend = os.getenv("SHOPBOT_COMERCIAL_BACKEND", "supabase").lower()
    if backend == "sqlite":
        return SQLiteComercial(pasta / "comercial_hierarquico.sqlite3", sessao)
    if backend == "supabase":
        return SupabaseComercial(sessao)
    raise ValueError("SHOPBOT_COMERCIAL_BACKEND deve ser supabase ou sqlite.")


def produto_real(id):
    r = requests.get(f"{API_URL}/{id}", timeout=8)
    r.raise_for_status()
    p = r.json()
    if p["id"] != id:
        raise ValueError("Produto inválido no catálogo.")
    item = calcular_item({"id": id, "titulo": p["title"], "preco_unitario_usd": round(p["price"], 2), "quantidade": 1})
    return item


def preparar_entrada(acao, args, obter_produto):
    """Enriquece IDs a partir da fonte autoritativa, nunca do modelo."""
    args = dict(args)
    if acao == "adicionar_ao_carrinho":
        p = obter_produto(args["produto_id"])
        dados = calcular_item({**p, "quantidade": 1})
        if dados["id"] != args["produto_id"]:
            raise ValueError("Produto não corresponde ao ID solicitado.")
        args.update(titulo=dados["titulo"], preco_unitario_usd=dados["preco_unitario_usd"])
    elif acao == "finalizar_compra":
        args["pedido_id"] = pedido_id()
    return args


def ferramentas_comerciais(repo):
    """As escritas só fornecem schema; invocá-las diretamente falha fechado."""
    def ver_carrinho():
        """Consultar carrinho da própria sessão."""
        itens = repo.estado()["carrinho"]
        return {"status": "sucesso" if itens else "vazio", "itens": itens,
                "total_itens": sum(i["quantidade"] for i in itens),
                "total_usd": round(sum(i["subtotal_usd"] for i in itens), 2)}

    def ver_pedidos():
        """Consultar pedidos da própria sessão, inclusive cancelados."""
        pedidos = repo.estado()["pedidos"]
        return {"status": "sucesso" if pedidos else "vazio", "pedidos": pedidos, "total_pedidos": len(pedidos)}

    def proibida(**kwargs):
        raise RuntimeError("Escritas só são executadas pelo nó autorizado.")

    leituras = [StructuredTool.from_function(ver_carrinho), StructuredTool.from_function(ver_pedidos)]
    escritas = []
    descricoes = {
        "adicionar_ao_carrinho": "Adicionar produto pelo ID do catálogo e quantidade explícita.",
        "atualizar_quantidade_carrinho": "Definir quantidade total de um produto no carrinho; zero remove.",
        "limpar_carrinho": "Esvaziar o carrinho após confirmação explícita.",
        "finalizar_compra": "Registrar pedido simulado, sem pagamento ou descontos; cliente confirma.",
        "atualizar_pedido": "Modificar quantidade de item de pedido registrado, com autorização do operador.",
        "excluir_pedido": "Cancelar logicamente pedido ativo, sem estorno; operador autoriza.",
        "limpar_pedidos": "Cancelar todos os pedidos ativos da sessão, sem apagar histórico; exige administrador.",
    }
    for t in TOOLS:
        if t.name in descricoes:
            escritas.append(StructuredTool.from_function(proibida, name=t.name, args_schema=t.get_input_schema(),
                                                         description=descricoes[t.name]))
    return [*leituras, *escritas]
