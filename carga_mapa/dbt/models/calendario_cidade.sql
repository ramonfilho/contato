-- A visão calendario_cidade da migração 0001 do repositório contato, portada para o dbt sem mudar a conta: a semana
-- de venda de cada cidade é a segunda-feira do início da onda 1 mais 7 dias por onda, a janela fecha 60 dias depois
-- e o partido fica liberado 150 dias depois.
select
    m.ibge,
    m.nome,
    m.uf,
    m.nota,
    m.onda,
    (i.segunda + (m.onda - 1) * 7)::text as semana_venda,
    (i.segunda + ((m.onda - 1) * 7 + 60))::text as fim_janela,
    (i.segunda + ((m.onda - 1) * 7 + 150))::text as liberado_partido_em
from {{ source('contato', 'municipio') }} as m
cross join (
    select date_trunc('week', valor::date)::date as segunda
    from {{ source('contato', 'identidade_do_banco_e_ponto_de_parada_de_cada_fonte') }}
    where chave = 'calendario.inicio_onda_1'
) as i
where m.onda is not null
