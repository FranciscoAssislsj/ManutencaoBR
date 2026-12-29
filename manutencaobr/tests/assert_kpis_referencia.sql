-- Valores da seção 9 do PRD. Recalcular se o dataset for gerado de novo.
with resumo as (
    select
        sum(qtd_paradas) as paradas,
        sum(horas_paradas) as horas,
        sum(qtd_falhas) as falhas,
        sum(custo_parada) as custo_parada,
        100 * (1 - sum(horas_paradas) / sum(horas_periodo)) as disponibilidade,
        sum(horas_paradas_falha) / sum(qtd_falhas) as mttr,
        (sum(horas_periodo) - sum(horas_paradas_falha)) / sum(qtd_falhas) as mtbf
    from {{ ref('mart_disponibilidade_mensal') }}
),

custos as (
    select
        sum(qtd_concluidas) as concluidas,
        sum(qtd_no_prazo) as no_prazo,
        sum(qtd_sem_custo_material) as sem_material,
        sum(custo_material) as material,
        sum(custo_mao_obra) as mao_obra,
        sum(custo_parada) as custo_parada,
        sum(qtd_ordens) as ordens,
        sum(qtd_preventivas) as preventivas
    from {{ ref('mart_custos_mensal') }}
),

tecnicos as (
    select sum(qtd_concluidas) as concluidas, sum(qtd_no_prazo) as no_prazo
    from {{ ref('mart_desempenho_tecnicos') }}
),

backlog as (
    select count(*) as ordens from {{ ref('mart_backlog') }}
),

comparacao as (
    select 'paradas' as kpi, cast(paradas as float64) as obtido, 1195 as esperado, 0 as tolerancia from resumo
    union all select 'horas paradas', cast(horas as float64), 18403.07, 0.01 from resumo
    union all select 'falhas', cast(falhas as float64), 620, 0 from resumo
    union all select 'disponibilidade (%)', cast(disponibilidade as float64), 98.91, 0.01 from resumo
    union all select 'mttr', cast(mttr as float64), 16.19, 0.01 from resumo
    union all select 'mtbf', cast(mtbf as float64), 2701.2, 0.1 from resumo
    union all select 'custo da parada', cast(custo_parada as float64), 31968772.44, 0.01 from resumo
    union all select 'custo da parada (mart de custos)', cast(custo_parada as float64), 31968772.44, 0.01 from custos
    union all select 'concluidas', cast(concluidas as float64), 997, 0 from custos
    union all select 'no prazo', cast(no_prazo as float64), 523, 0 from custos
    union all select 'sem custo de material', cast(sem_material as float64), 96, 0 from custos
    union all select 'custo de material', cast(material as float64), 4173062.67, 0.01 from custos
    union all select 'custo de mao de obra', cast(mao_obra as float64), 345362.28, 0.01 from custos
    union all select 'ordens nao canceladas', cast(ordens as float64), 3989, 0 from custos
    union all select 'preventivas', cast(preventivas as float64), 937, 0 from custos
    union all select 'concluidas (mart de tecnicos)', cast(concluidas as float64), 997, 0 from tecnicos
    union all select 'no prazo (mart de tecnicos)', cast(no_prazo as float64), 523, 0 from tecnicos
    union all select 'backlog', cast(ordens as float64), 2992, 0 from backlog
)

select *
from comparacao
-- a folga de 0.000001 evita falso erro de ponto flutuante
where obtido is null or abs(obtido - esperado) > tolerancia + 0.000001
