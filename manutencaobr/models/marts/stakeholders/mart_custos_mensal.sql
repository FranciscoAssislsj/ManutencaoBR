with ordens as (
    select ordens.*, equipamentos.setor
    from {{ ref('fct_ordens_servico') }} as ordens
    inner join {{ ref('dim_equipamento') }} as equipamentos using (equipamento_id)
),

grade as (
    select setores.setor, meses.mes
    from (select distinct setor from {{ ref('dim_equipamento') }}) as setores
    cross join (select distinct mes from {{ ref('dim_data') }}) as meses
),

-- pelo mês de conclusão
concluidas as (
    select
        setor,
        date_trunc(data_conclusao, month) as mes,
        count(*) as qtd_concluidas,
        countif(concluida_no_prazo) as qtd_no_prazo,
        countif(sem_custo_material) as qtd_sem_custo_material,
        sum(custo_material_realizado) as custo_material,
        sum(custo_mao_obra) as custo_mao_obra
    from ordens
    where eh_concluida
    group by setor, mes
),

-- pelo mês de abertura
abertas as (
    select
        setor,
        date_trunc(data_abertura, month) as mes,
        count(*) as qtd_ordens,
        countif(eh_preventiva) as qtd_preventivas
    from ordens
    where not eh_cancelada
    group by setor, mes
),

-- reaproveita o custo já calculado, para os dois marts nunca divergirem
paradas as (
    select setor, mes, sum(custo_parada) as custo_parada
    from {{ ref('mart_disponibilidade_mensal') }}
    group by setor, mes
),

base as (
    select
        setor,
        mes,
        coalesce(concluidas.qtd_concluidas, 0) as qtd_concluidas,
        coalesce(concluidas.qtd_no_prazo, 0) as qtd_no_prazo,
        coalesce(concluidas.qtd_sem_custo_material, 0) as qtd_sem_custo_material,
        coalesce(concluidas.custo_material, 0) as custo_material,
        coalesce(concluidas.custo_mao_obra, 0) as custo_mao_obra,
        coalesce(paradas.custo_parada, 0) as custo_parada,
        coalesce(abertas.qtd_ordens, 0) as qtd_ordens,
        coalesce(abertas.qtd_preventivas, 0) as qtd_preventivas
    from grade
    left join concluidas using (setor, mes)
    left join abertas using (setor, mes)
    left join paradas using (setor, mes)
)

select
    concat(setor, '-', format_date('%Y%m', mes)) as setor_mes_id,
    *,
    custo_material + custo_mao_obra as custo_manutencao,
    safe_divide(qtd_no_prazo, qtd_concluidas) as taxa_no_prazo,
    safe_divide(qtd_preventivas, qtd_ordens) as proporcao_preventivas
from base
