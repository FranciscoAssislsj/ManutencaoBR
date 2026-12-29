with paradas as (
    select * from {{ ref('stg_paradas_equipamento') }}
),

ordens as (
    select ordem_servico_id, equipamento_id, data_abertura, eh_cancelada, eh_falha
    from {{ ref('int_ordens_servico') }}
),

equipamentos as (
    select equipamento_id, custo_hora_parada
    from {{ ref('stg_equipamentos') }}
),

final as (
    select
        paradas.parada_id,
        paradas.ordem_servico_id,
        ordens.equipamento_id,
        -- a origem não informa a data da parada
        ordens.data_abertura as data_parada,
        paradas.causa_parada,
        paradas.duracao_horas,
        paradas.duracao_horas * equipamentos.custo_hora_parada as custo_parada,
        not ordens.eh_cancelada as eh_valida_kpi,
        ordens.eh_falha
    from paradas
    left join ordens on ordens.ordem_servico_id = paradas.ordem_servico_id
    left join equipamentos on equipamentos.equipamento_id = ordens.equipamento_id
)

select * from final
