with source as (
    select *, _PARTITIONTIME as _ingerido_em
    from {{ source('ingestao', 'ordens_servico') }}
),

ultima_versao as (
    select * from source
    {{ ultima_versao('source') }}
),

renamed as (
    select
        id as ordem_servico_id,
        equipamento_id,
        tecnico_id,
        trim(tipo_manutencao) as tipo_manutencao,
        trim(prioridade) as prioridade,
        trim(status) as status,
        data_abertura,
        prazo_dias,
        dias_ate_conclusao,
        cast(horas_trabalhadas as numeric) as horas_trabalhadas,
        cast(custo_material as numeric) as custo_material,
        descricao_servico,
        _ingerido_em
    from ultima_versao
)

select * from renamed
