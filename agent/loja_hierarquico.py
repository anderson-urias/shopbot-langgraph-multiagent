"""Factory da variante final; nenhuma mudança nas arquiteturas históricas."""
import os
from pathlib import Path
from agent.loja_comercial import criar_repositorio, ferramentas_comerciais, produto_real
from agent.loja_supervisor import criar_supervisor, distribuir_ferramentas
from agent.loja_tools import buscar_produtos_catalogo, converter_preco_para_brl
from agent.loja_rag import consultar_politicas_loja

BASE_DIR = Path(__file__).resolve().parent.parent


def criar_hierarquico(checkpointer=None, *, repo=None, sessao=None, dummy=False, data_dir=None,
                      modelo=None, auditor=None, juiz=None, obter_produto=None, ferramentas_rede=None,
                      admin=None):
    sessao = sessao or os.getenv("SHOPBOT_THREAD_ID", "sessao_cliente_01")
    repo = repo or criar_repositorio(sessao, dummy=dummy, data_dir=data_dir)
    if repo.sessao != sessao:
        raise ValueError("Sessão do repositório diverge da thread.")
    if dummy:
        from agent.loja_demo_hierarquia import parametros_dummy
        parametros = parametros_dummy()
        modelo = modelo or parametros["modelo"]
        juiz = juiz or parametros["juiz"]
        auditor = auditor or parametros["auditor"]
        obter_produto = obter_produto or parametros["obter_produto"]
        ferramentas_rede = ferramentas_rede or parametros["ferramentas_rede"]
    ferramentas_rede = ferramentas_rede or [buscar_produtos_catalogo, converter_preco_para_brl, consultar_politicas_loja]
    ferramentas = [*ferramentas_rede, *ferramentas_comerciais(repo)]
    if admin is None:
        admin = not dummy and os.getenv("SHOPBOT_OPERADOR_ADMIN", "").lower() == "true"
    return criar_supervisor(checkpointer, modelo=modelo, juiz=juiz,
                            ferramentas_por_especialista=distribuir_ferramentas(ferramentas),
                            governado=True, hierarquico=True, repo=repo, auditor=auditor,
                            obter_produto=obter_produto or produto_real, admin=admin, data_dir=data_dir)


def executar_cli_hierarquia(*, dummy=False):
    """Interface final; dados dummy e logs separados dos reais."""
    from langgraph.checkpoint.sqlite import SqliteSaver
    from agent.loja_controlador import chat_governado
    from agent.loja_eval import TrajetoriaCallbackHandler
    from langsmith import tracing_context
    import contextlib

    pasta = BASE_DIR / "data" / ("dummy" if dummy else "hierarquico")
    pasta.mkdir(parents=True, exist_ok=True)
    sessao = "shopbot_demo" if dummy else os.getenv("SHOPBOT_THREAD_ID", "sessao_cliente_01")
    try:
        ctx = tracing_context(enabled=False) if dummy else contextlib.nullcontext()
        with ctx, SqliteSaver.from_conn_string(str(pasta / "checkpoints.sqlite3")) as saver:
            repo = criar_repositorio(sessao, dummy=dummy, data_dir=pasta)
            estado = repo.estado()
            print("=" * 65)
            print("ShopBot | Hierarquia AgentTool | " + ("DUMMY OFFLINE (dados fictícios)" if dummy else "REAL"))
            print("Persistência:", type(repo).__name__, "| Sessão:", sessao, "| Versão:", estado["versao"])
            if not dummy:
                from agent.loja_rag import backend_configurado, total_trechos_indexados
                print("RAG:", backend_configurado(), "| Trechos:", total_trechos_indexados())
            grafo = criar_hierarquico(saver, repo=repo, sessao=sessao, dummy=dummy, data_dir=pasta)
            print("Exemplos: Qual o prazo do Sedex? | Recomende uma jaqueta considerando preço e avaliação.")
            print("Adicione exatamente 1 unidade do produto ID 3 ao meu carrinho. | Finalize a compra.")
            return chat_governado(grafo, sessao, TrajetoriaCallbackHandler(), data_dir=pasta,
                                  caminho_log="logs/trajetoria_dummy_etapa5.json" if dummy else "logs/trajetoria_etapa5.json")
    except Exception as exc:
        print(f"[Erro] Hierarquia indisponível: {type(exc).__name__}: {exc}")
        return 1
