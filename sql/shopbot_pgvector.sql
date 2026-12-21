create extension if not exists vector with schema extensions;
set search_path to public, extensions;

create table if not exists public.shopbot_politicas_v1 (
    corpus_id text not null,
    chunk_id integer not null,
    content text not null,
    metadata jsonb not null,
    embedding vector(768) not null,
    primary key (corpus_id, chunk_id)
);

alter table public.shopbot_politicas_v1 enable row level security;
revoke all on table public.shopbot_politicas_v1 from public, anon, authenticated;
grant select, insert, update on table public.shopbot_politicas_v1 to service_role;

create or replace function public.shopbot_buscar_politicas_v1(
    query_embedding vector(768), filtro_corpus text, match_count integer
)
returns table (content text, metadata jsonb, distancia_l2 double precision)
language sql stable security invoker
set search_path = public, extensions
as $$
    select p.content, p.metadata, 2.0 * (p.embedding <=> query_embedding)
    from public.shopbot_politicas_v1 p
    where p.corpus_id = filtro_corpus
    order by p.embedding <=> query_embedding, p.chunk_id
    limit greatest(0, least(match_count, 50))
$$;

revoke all on function public.shopbot_buscar_politicas_v1(vector, text, integer)
    from public, anon, authenticated;
grant execute on function public.shopbot_buscar_politicas_v1(vector, text, integer)
    to service_role;
