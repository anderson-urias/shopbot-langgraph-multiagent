"""Domínio puro da recomendação ponderada, reutilizado pelos dois frameworks.

Não estima preços. Duas autoridades avaliam os mesmos produtos
independentemente. A agregação de preferências é uma decisão discreta.
"""
import math

PESOS = {"economia": 0.55, "qualidade": 0.45}
CANDIDATOS_DEMO = [
    {"id": 3, "titulo": "Mens Cotton Jacket", "preco_usd": 55.99, "nota": 4.7},
    {"id": 16, "titulo": "Lock and Love Women's Removable Hooded Faux Leather Moto Biker Jacket", "preco_usd": 29.95, "nota": 2.9},
    {"id": 17, "titulo": "Rain Jacket Women Windbreaker Striped Climbing Raincoats", "preco_usd": 39.99, "nota": 3.8},
]


def candidatos_validos(produtos):
    unicos = {}
    for p in produtos:
        try:
            id = int(p["id"])
            preco, nota = float(p["preco_usd"]), float(p["nota"])
            if id < 1 or not math.isfinite(preco) or preco < 0 or not math.isfinite(nota) or not 0 <= nota <= 5:
                continue
            unicos[id] = {"id": id, "titulo": str(p["titulo"]), "preco_usd": preco, "nota": nota}
        except (KeyError, ValueError, TypeError):
            continue
    return sorted(unicos.values(), key=lambda p: p["id"])


def avaliar_economia(produtos):
    """Agente de decisão econômico: menor preço recebe maior nota normalizada."""
    precos = [p["preco_usd"] for p in produtos]
    minimo, maximo = min(precos), max(precos)
    scores = {str(p["id"]): (maximo-p["preco_usd"])/(maximo-minimo) if maximo != minimo else 1.0 for p in produtos}
    return parecer("economia", scores, "Menor preço em USD; normalização relativa ao conjunto.")


def avaliar_qualidade(produtos):
    """Agente de decisão reputacional: nota publicada pelo catálogo."""
    scores = {str(p["id"]): p["nota"]/5 for p in produtos}
    return parecer("qualidade", scores, "Maior avaliação publicada no catálogo (0–5). Não é garantia de qualidade.")


def parecer(agente, scores, justificativa):
    preferido = max(scores, key=lambda id: (scores[id], -int(id)))
    return {"agente": agente, "scores": scores, "preferido": int(preferido), "justificativa": justificativa}


def consolidar(produtos, pareceres):
    if set(pareceres) != set(PESOS):
        raise ValueError("Pareceres incompletos.")
    agregados = {str(p["id"]): round(sum(PESOS[n] * pareceres[n]["scores"][str(p["id"])] for n in PESOS), 8)
                 for p in produtos}
    escolhido = max(agregados, key=lambda id: (agregados[id], -int(id)))
    return {"status": "sucesso", "pesos": PESOS, "pareceres": pareceres, "scores_ponderados": agregados,
            "divergencia": len({p["preferido"] for p in pareceres.values()}) > 1,
            "produto_recomendado": next(p for p in produtos if str(p["id"]) == escolhido),
            "criterio": "Máximo score ponderado; desempate pelo menor ID. Pesos normativos, não calibrados.",
            "candidatos": produtos}
