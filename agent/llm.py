"""Configuração compartilhada dos modelos de chat (embeddings permanecem no RAG)."""
import os

from dotenv import load_dotenv

load_dotenv()


def provedor() -> str:
    valor = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    if valor not in {"gemini", "openai"}:
        raise ValueError("LLM_PROVIDER deve ser gemini ou openai.")
    return valor


def nome_modelo(papel: str = "agent") -> str:
    if papel not in {"agent", "judge", "memory"}:
        raise ValueError(f"Papel de modelo desconhecido: {papel}")
    if provedor() == "openai":
        variavel = {"agent": "OPENAI_MODEL", "judge": "OPENAI_JUDGE_MODEL",
                    "memory": "OPENAI_MEMORY_MODEL"}[papel]
        return os.getenv(variavel) or os.getenv("OPENAI_MODEL") or "gpt-4o-mini"
    variavel = {"agent": "LLM_MODEL", "judge": "JUIZ_MODEL", "memory": "MEMORY_MODEL"}[papel]
    return os.getenv(variavel) or os.getenv("LLM_MODEL") or "gemini-3.5-flash-lite"


def chave_configurada() -> bool:
    if provedor() == "openai":
        return bool(os.getenv("OPENAI_API_KEY"))
    return bool(os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY"))


def criar_llm(papel: str = "agent"):
    """Factory única para o agente, o juiz factual e o extrator de memória."""
    modelo = nome_modelo(papel)
    if provedor() == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model=modelo, temperature=0, max_retries=1, timeout=60)
    from langchain_google_genai import ChatGoogleGenerativeAI
    return ChatGoogleGenerativeAI(model=modelo, temperature=0, max_retries=1, timeout=60)
