
create table if not exists public.shopbot_carrinhos (
    sessao text primary key check (length(sessao) between 1 and 128),
    versao bigint not null default 0 check (versao >= 0)
);
create table if not exists public.shopbot_itens_carrinho (
    sessao text not null references public.shopbot_carrinhos(sessao),
    produto_id integer not null check (produto_id > 0),
    titulo text not null check (length(titulo) between 1 and 500),
    preco_unitario_usd numeric(12,2) not null check (preco_unitario_usd >= 0),
    quantidade integer not null check (quantidade between 1 and 1000),
    primary key (sessao, produto_id)
);
create table if not exists public.shopbot_pedidos (
    sessao text not null references public.shopbot_carrinhos(sessao),
    pedido_id text not null,
    data_hora timestamptz not null default now(),
    status text not null default 'registrado' check (status in ('registrado','cancelado')),
    primary key (sessao, pedido_id)
);
create table if not exists public.shopbot_itens_pedido (
    sessao text not null,
    pedido_id text not null,
    produto_id integer not null check (produto_id > 0),
    titulo text not null,
    preco_unitario_usd numeric(12,2) not null check (preco_unitario_usd >= 0),
    quantidade integer not null check (quantidade between 1 and 1000),
    primary key (sessao, pedido_id, produto_id),
    foreign key (sessao, pedido_id) references public.shopbot_pedidos(sessao, pedido_id)
);
create table if not exists public.shopbot_operacoes (
    sessao text not null references public.shopbot_carrinhos(sessao),
    operacao_id uuid not null,
    acao text not null,
    primary key (sessao, operacao_id)
);

alter table public.shopbot_carrinhos enable row level security;
alter table public.shopbot_itens_carrinho enable row level security;
alter table public.shopbot_pedidos enable row level security;
alter table public.shopbot_itens_pedido enable row level security;
alter table public.shopbot_operacoes enable row level security;
revoke all on public.shopbot_carrinhos, public.shopbot_itens_carrinho, public.shopbot_pedidos,
    public.shopbot_itens_pedido, public.shopbot_operacoes from public, anon, authenticated;
grant select, insert, update, delete on public.shopbot_carrinhos, public.shopbot_itens_carrinho,
    public.shopbot_pedidos, public.shopbot_itens_pedido, public.shopbot_operacoes to service_role;

-- Única fronteira comercial: chamada -> transação. A sessão vem do runtime,
-- nunca do LLM. SELECT FOR UPDATE serializa operações sobre a mesma sessão.
create or replace function public.shopbot_comercial_v1(
    p_sessao text, p_acao text, p_args jsonb, p_versao bigint, p_operacao uuid
) returns jsonb
language plpgsql security invoker
set search_path = public, pg_temp
as $$
declare
    v bigint;
    id integer;
    qtd integer;
    ped text;
    carrinho jsonb;
    pedidos jsonb;
    msg text;
begin
    if p_sessao is null or length(p_sessao) not between 1 and 128 then
        raise exception 'Sessão inválida';
    end if;
    insert into public.shopbot_carrinhos(sessao) values (p_sessao) on conflict do nothing;
    select versao into v from public.shopbot_carrinhos where sessao=p_sessao for update;

    if p_acao <> 'estado' then
        if p_operacao is null or p_versao is null or p_versao <> v then
            return jsonb_build_object('status','bloqueada','mensagem','Estado comercial alterado; solicite novamente.');
        end if;
        if exists(select 1 from public.shopbot_operacoes where sessao=p_sessao and operacao_id=p_operacao) then
            return jsonb_build_object('status','bloqueada','mensagem','Operação já registrada.');
        end if;
        id := (p_args->>'produto_id')::integer;
        qtd := coalesce((p_args->>'quantidade')::integer,(p_args->>'nova_quantidade')::integer);
        ped := p_args->>'pedido_id';

        case p_acao
        when 'adicionar_ao_carrinho' then
            if id is null or id<1 or qtd is null or qtd not between 1 and 1000
                or (p_args->>'titulo') is null or (p_args->>'preco_unitario_usd') is null then
                return jsonb_build_object('status','bloqueada','mensagem','Produto ou quantidade inválida.');
            end if;
            insert into public.shopbot_itens_carrinho(sessao,produto_id,titulo,preco_unitario_usd,quantidade)
            values(p_sessao,id,p_args->>'titulo',(p_args->>'preco_unitario_usd')::numeric,qtd)
            on conflict(sessao,produto_id) do update set quantidade=shopbot_itens_carrinho.quantidade+excluded.quantidade;
            msg := format('Adicionado: %s unidade(s) de %s.',qtd,p_args->>'titulo');
        when 'atualizar_quantidade_carrinho' then
            if qtd is null or qtd not between 0 and 1000 or not exists(
                select 1 from public.shopbot_itens_carrinho where sessao=p_sessao and produto_id=id) then
                return jsonb_build_object('status','bloqueada','mensagem','Item ou quantidade inválida.');
            end if;
            if qtd=0 then delete from public.shopbot_itens_carrinho where sessao=p_sessao and produto_id=id;
            else update public.shopbot_itens_carrinho set quantidade=qtd where sessao=p_sessao and produto_id=id; end if;
            msg := format('Quantidade do produto %s atualizada para %s.',id,qtd);
        when 'limpar_carrinho' then
            delete from public.shopbot_itens_carrinho where sessao=p_sessao;
            msg := 'Carrinho esvaziado.';
        when 'finalizar_compra' then
            if not exists(select 1 from public.shopbot_itens_carrinho where sessao=p_sessao) then
                return jsonb_build_object('status','bloqueada','mensagem','Carrinho vazio.');
            end if;
            -- Identificador gerado pelo backend, não pela LLM.
            ped := p_args->>'pedido_id';
            if ped is null or ped !~ '^PED-[0-9]{14}-[0-9a-f]{4}$' then
                return jsonb_build_object('status','bloqueada','mensagem','ID de pedido inválido.');
            end if;
            insert into public.shopbot_pedidos(sessao,pedido_id) values(p_sessao,ped);
            insert into public.shopbot_itens_pedido(sessao,pedido_id,produto_id,titulo,preco_unitario_usd,quantidade)
            select sessao,ped,produto_id,titulo,preco_unitario_usd,quantidade
            from public.shopbot_itens_carrinho where sessao=p_sessao;
            delete from public.shopbot_itens_carrinho where sessao=p_sessao;
            msg := format('Pedido %s registrado. Nenhum pagamento real processado.',ped);
        when 'atualizar_pedido' then
            if qtd is null or qtd not between 0 and 1000 or not exists(
                select 1 from public.shopbot_itens_pedido i join public.shopbot_pedidos p
                    using(sessao,pedido_id)
                where i.sessao=p_sessao and i.pedido_id=ped and i.produto_id=id and p.status='registrado') then
                return jsonb_build_object('status','bloqueada','mensagem','Pedido, item ou quantidade inválida.');
            end if;
            if qtd=0 then delete from public.shopbot_itens_pedido where sessao=p_sessao and pedido_id=ped and produto_id=id;
            else update public.shopbot_itens_pedido set quantidade=qtd where sessao=p_sessao and pedido_id=ped and produto_id=id; end if;
            msg := format('Pedido %s atualizado.',ped);
        when 'excluir_pedido' then
            -- Cancelamento lógico: mantém o registro histórico. Não implica estorno.
            update public.shopbot_pedidos set status='cancelado' where sessao=p_sessao and pedido_id=ped and status='registrado';
            if not found then return jsonb_build_object('status','bloqueada','mensagem','Pedido ativo não encontrado.'); end if;
            msg := format('Pedido %s cancelado. Nenhum estorno processado.',ped);
        when 'limpar_pedidos' then
            update public.shopbot_pedidos set status='cancelado' where sessao=p_sessao and status='registrado';
            msg := 'Pedidos ativos cancelados; histórico preservado. Nenhum estorno processado.';
        else
            return jsonb_build_object('status','bloqueada','mensagem','Ação desconhecida.');
        end case;
        insert into public.shopbot_operacoes values(p_sessao,p_operacao,p_acao);
        update public.shopbot_carrinhos set versao=versao+1 where sessao=p_sessao returning versao into v;
    end if;

    select coalesce(jsonb_agg(jsonb_build_object('id',produto_id,'titulo',titulo,'preco_unitario_usd',preco_unitario_usd,
        'quantidade',quantidade,'subtotal_usd',preco_unitario_usd*quantidade) order by produto_id),'[]'::jsonb)
    into carrinho from public.shopbot_itens_carrinho where sessao=p_sessao;
    select coalesce(jsonb_agg(jsonb_build_object('pedido_id',p.pedido_id,'data_hora',p.data_hora,'status',p.status,
        'itens',coalesce(i.itens,'[]'::jsonb),'total_usd',coalesce(i.total,0)) order by p.pedido_id),'[]'::jsonb)
    into pedidos from public.shopbot_pedidos p
    left join lateral (
        select jsonb_agg(jsonb_build_object('id',produto_id,'titulo',titulo,'preco_unitario_usd',preco_unitario_usd,
            'quantidade',quantidade,'subtotal_usd',preco_unitario_usd*quantidade) order by produto_id) itens,
            sum(preco_unitario_usd*quantidade) total
        from public.shopbot_itens_pedido where sessao=p.sessao and pedido_id=p.pedido_id
    ) i on true where p.sessao=p_sessao;
    return jsonb_build_object('status','sucesso','mensagem',coalesce(msg,'Estado comercial consultado.'),
        'versao',v,'carrinho',carrinho,'pedidos',pedidos);
end
$$;
revoke all on function public.shopbot_comercial_v1(text,text,jsonb,bigint,uuid) from public,anon,authenticated;
grant execute on function public.shopbot_comercial_v1(text,text,jsonb,bigint,uuid) to service_role;
