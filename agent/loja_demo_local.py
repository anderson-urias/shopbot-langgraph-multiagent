"""Recuperação lexical das políticas para o modo demonstração.
Catálogo e câmbio continuam usando as mesmas APIs públicas do modo real.
"""
import re
import unicodedata
from pathlib import Path
from langchain_core.tools import tool

POLITICA = Path(__file__).resolve().parent.parent / "knowledge" / "politica_loja.md"
STOPWORDS = set("a o os as s de da do das dos e em no na nas nos por para um uma qual quais quanto como que se meu minha pelo pela eu voce voces loja produto produtos sobre funciona tem vende vendeu aceitam aceita posso gostaria quero saber existe existem me prazo valor".split())


def tokens(texto):
    normal = unicodedata.normalize("NFKD", texto.casefold())
    normal = "".join(c for c in normal if not unicodedata.combining(c))
    return set(re.findall(r"[a-z0-9]+", normal)) - STOPWORDS


@tool
def consultar_politicas_loja(pergunta: str) -> dict:
    """Recupera trechos da política comercial oficial local por palavras-chave.
    Não invente regras ausentes; se sem cobertura, declare a limitação.
    """
    # Seções completas preservam tabelas, condições e exceções.
    texto = POLITICA.read_text(encoding="utf-8")
    secoes = re.split(r"(?m)^## ", texto)[1:]
    consulta = tokens(pergunta)
    # Sinônimos transparentes; não dependem de embeddings ou serviços externos.
    sinonimos = {"entrega": {"frete", "envio"}, "conserta": {"manutencao", "assistencia"},
                 "conserto": {"manutencao", "assistencia"}, "reparo": {"manutencao", "assistencia"},
                 "devolver": {"devolucao", "devolucoes", "arrependimento"},
                 "trocar": {"troca", "trocas"}, "parcelar": {"parcelamento", "parcelas"},
                 "pagamentos": {"pagamento"}, "cupom": {"cupons"}, "calcado": {"calcados"},
                 "internacional": {"internacional"}}
    consulta |= {v for t in consulta for v in sinonimos.get(t, set())}
    encontrados = []
    for secao in secoes:
        titulo, _, conteudo = secao.partition("\n")
        score = len(consulta & tokens(secao)) + 2 * len(consulta & tokens(titulo))
        if score:
            encontrados.append((score, titulo, conteudo.strip().removesuffix("---").strip()))
    encontrados.sort(key=lambda x: -x[0])
    trechos = [{"secao": titulo, "conteudo": conteudo} for _, titulo, conteudo in encontrados[:2]]
    return {"status": "sucesso" if trechos else "sem_cobertura", "trechos": trechos,
            "total_trechos": len(trechos), "fonte": "knowledge/politica_loja.md",
            "metodo": "Recuperação lexical local, não PGVector.",
            "mensagem": "Examine os trechos; coincidência lexical não garante cobertura." if trechos
            else "Não encontrei evidência relevante na política local."}
