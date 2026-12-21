"""Vector store remoto via PostgREST/RPC, sem dependência de um ORM.

O corpus é versionado pelo conteúdo, metadados e modelo. A leitura nunca usa
um índice de outro corpus nem faz fallback silencioso para FAISS.
"""
import hashlib
import json
import math
import os
from urllib.parse import urlsplit

import requests
from langchain_core.documents import Document

DIMENSAO = 768
TABELA = "shopbot_politicas_v1"
RPC = "shopbot_buscar_politicas_v1"


def id_corpus(documentos, modelo):
    dados = {"modelo": modelo, "dimensao": DIMENSAO,
             "documentos": [{"content": d.page_content, "metadata": d.metadata} for d in documentos]}
    return hashlib.sha256(json.dumps(dados, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def validar_vetor(vetor):
    if len(vetor) != DIMENSAO or not all(math.isfinite(v) for v in vetor) or not any(vetor):
        raise ValueError(f"Embedding inválido: esperado vetor não nulo de {DIMENSAO} dimensões.")
    return [float(v) for v in vetor]


class SupabasePGVector:
    def __init__(self, documentos, embeddings, modelo, *, session=None):
        url = os.getenv("SUPABASE_URL", "").rstrip("/")
        chave = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
        if urlsplit(url).scheme != "https" or not urlsplit(url).hostname or not chave:
            raise ValueError("Configure SUPABASE_URL (HTTPS) e SUPABASE_SERVICE_ROLE_KEY no .env.")
        self.url = url + "/rest/v1/"
        self.session = session or requests.Session()
        self.headers = {"apikey": chave, "Content-Type": "application/json"}
        # Chaves sb_secret_* usam apikey; a antiga service_role é um JWT.
        if not chave.startswith("sb_secret_"):
            self.headers["Authorization"] = "Bearer " + chave
        self.documentos = documentos
        self.embeddings = embeddings
        self.corpus = id_corpus(documentos, modelo)

    def _request(self, method, path, **kwargs):
        headers = {**self.headers, **kwargs.pop("headers", {})}
        try:
            resposta = self.session.request(method, self.url + path, headers=headers,
                                            timeout=30, allow_redirects=False, **kwargs)
        except requests.RequestException as exc:
            raise RuntimeError("Supabase indisponível; confira rede e URL.") from exc
        if not 200 <= resposta.status_code < 300:
            # Não propagar headers, chaves ou payloads para logs/traces.
            raise RuntimeError(f"Supabase HTTP {resposta.status_code}: confira SQL, URL e permissões.")
        return resposta

    def total_trechos(self):
        resposta = self._request("GET", TABELA, params={"corpus_id": "eq." + self.corpus,
                                                        "select": "chunk_id", "order": "chunk_id"})
        ids = [r["chunk_id"] for r in resposta.json()]
        if ids != list(range(len(self.documentos))):
            raise RuntimeError("Corpus ausente/incompleto. Execute python -m agent.loja_rag --indexar.")
        return len(ids)

    def indexar(self):
        vetores = self.embeddings.embed_documents([d.page_content for d in self.documentos],
                                                  output_dimensionality=DIMENSAO)
        if len(vetores) != len(self.documentos):
            raise ValueError("Quantidade de embeddings não corresponde aos trechos.")
        linhas = [{"corpus_id": self.corpus, "chunk_id": i, "content": d.page_content,
                   "metadata": d.metadata, "embedding": validar_vetor(v)}
                  for i, (d, v) in enumerate(zip(self.documentos, vetores))]
        # Uma requisição transacional e idempotente para o corpus inteiro.
        self._request("POST", TABELA, params={"on_conflict": "corpus_id,chunk_id"},
                      headers={"Prefer": "resolution=merge-duplicates,return=minimal"}, json=linhas)
        return self.total_trechos()

    def similarity_search_with_score(self, pergunta, k=3):
        self.total_trechos()
        vetor = validar_vetor(self.embeddings.embed_query(pergunta, output_dimensionality=DIMENSAO))
        linhas = self._request("POST", "rpc/" + RPC, json={
            "query_embedding": vetor, "filtro_corpus": self.corpus, "match_count": k,
        }).json()
        if not linhas:
            raise RuntimeError("Corpus não encontrado. Execute --indexar.")
        resultados = [(Document(page_content=r["content"], metadata=r["metadata"]),
                        float(r["distancia_l2"])) for r in linhas]
        return resultados
