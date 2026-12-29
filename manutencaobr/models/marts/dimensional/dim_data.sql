with dias as (
    select dia
    from unnest(generate_date_array(
        date '{{ var("periodo_inicio") }}',
        date '{{ var("data_referencia") }}'
    )) as dia
)

select
    dia as data,
    extract(year from dia) as ano,
    extract(month from dia) as numero_mes,
    date_trunc(dia, month) as mes,
    dia <= date '{{ var("periodo_fim") }}' as dentro_periodo_kpi,
    -- operação 24x7; dias fora do período de KPI não somam horas
    if(dia <= date '{{ var("periodo_fim") }}', 24, 0) as horas_periodo
from dias
