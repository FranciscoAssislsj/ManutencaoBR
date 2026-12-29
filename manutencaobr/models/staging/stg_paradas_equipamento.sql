with source as (
    select *, _PARTITIONTIME as _ingerido_em
    from {{ source('ingestao', 'paradas_equipamento') }}
),

ultima_versao as (
    select * from source
    {{ ultima_versao('source') }}
),

renamed as (
    select
        id as parada_id,
        ordem_servico_id,
        trim(causa_parada) as causa_parada,
        cast(duracao_horas as numeric) as duracao_horas,
        _ingerido_em
    from ultima_versao
)

select * from renamed
