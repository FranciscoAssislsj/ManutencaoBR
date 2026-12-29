with source as (
    select *, _PARTITIONTIME as _ingerido_em
    from {{ source('ingestao', 'equipamentos') }}
),

ultima_versao as (
    select * from source
    {{ ultima_versao('source') }}
),

renamed as (
    select
        id as equipamento_id,
        trim(nome) as nome,
        trim(tag) as tag,
        trim(setor) as setor,
        trim(criticidade) as criticidade,
        data_aquisicao,
        cast(custo_hora_parada as numeric) as custo_hora_parada,
        _ingerido_em
    from ultima_versao
)

select * from renamed
