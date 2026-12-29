with equipamentos as (
    select * from {{ ref('dim_equipamento') }}
),

meses as (
    select mes, sum(horas_periodo) as horas_periodo
    from {{ ref('dim_data') }}
    where dentro_periodo_kpi
    group by mes
),

paradas as (
    select
        equipamento_id,
        date_trunc(data_parada, month) as mes,
        count(*) as qtd_paradas,
        sum(duracao_horas) as horas_paradas,
        countif(eh_falha) as qtd_falhas,
        sum(if(eh_falha, duracao_horas, 0)) as horas_paradas_falha,
        sum(custo_parada) as custo_parada
    from {{ ref('fct_paradas') }}
    where eh_valida_kpi
    group by equipamento_id, mes
),

-- todos os equipamentos em todos os meses, inclusive os meses sem parada
base as (
    select
        equipamentos.equipamento_id,
        equipamentos.nome,
        equipamentos.tag,
        equipamentos.setor,
        equipamentos.criticidade,
        meses.mes,
        meses.horas_periodo,
        coalesce(paradas.qtd_paradas, 0) as qtd_paradas,
        coalesce(paradas.horas_paradas, 0) as horas_paradas,
        coalesce(paradas.qtd_falhas, 0) as qtd_falhas,
        coalesce(paradas.horas_paradas_falha, 0) as horas_paradas_falha,
        coalesce(paradas.custo_parada, 0) as custo_parada
    from equipamentos
    cross join meses
    left join paradas
        on paradas.equipamento_id = equipamentos.equipamento_id
        and paradas.mes = meses.mes
)

select
    concat(cast(equipamento_id as string), '-', format_date('%Y%m', mes)) as equipamento_mes_id,
    *,
    safe_divide(horas_periodo - horas_paradas, horas_periodo) as disponibilidade,
    safe_divide(horas_paradas_falha, qtd_falhas) as mttr_horas,
    safe_divide(horas_periodo - horas_paradas_falha, qtd_falhas) as mtbf_horas
from base
