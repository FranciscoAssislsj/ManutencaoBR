with source as (
    select *, _PARTITIONTIME as _ingerido_em
    from {{ source('ingestao', 'tecnicos') }}
),

ultima_versao as (
    select * from source
    {{ ultima_versao('source') }}
),

renamed as (
    select
        -- e-mail e telefone ficam só na tabela carregada pelo Cloud Run
        id as tecnico_id,
        trim(nome) as nome,
        trim(especialidade) as especialidade,
        trim(nivel_experiencia) as nivel_experiencia,
        cast(custo_hora as numeric) as custo_hora,
        _ingerido_em
    from ultima_versao
)

select * from renamed
