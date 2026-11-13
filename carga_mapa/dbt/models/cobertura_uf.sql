-- Quanto do Brasil a carga já cobriu, uma linha por UF: municípios gravados, quantos têm população, prefeitura e
-- câmara. É a conferência da decisão "5.1- é Brasil." (Ramon, 13/11/2026): a UF que falta aparece com zero.
with municipios as (
    select uf, ibge, populacao from {{ source('contato', 'municipio') }}
),

orgaos as (
    select
        ibge,
        count(*) filter (where tipo = 'prefeitura') as prefeituras,
        count(*) filter (where tipo = 'camara') as camaras,
        count(*) as orgaos
    from {{ source('contato', 'orgao') }}
    group by ibge
)

select
    m.uf,
    count(*) as municipios,
    count(m.populacao) as municipios_com_populacao,
    coalesce(sum(m.populacao), 0) as populacao,
    count(*) filter (where coalesce(o.prefeituras, 0) > 0) as municipios_com_prefeitura,
    count(*) filter (where coalesce(o.camaras, 0) > 0) as municipios_com_camara,
    coalesce(sum(o.orgaos), 0) as orgaos
from municipios as m
left join orgaos as o on o.ibge = m.ibge
group by m.uf
