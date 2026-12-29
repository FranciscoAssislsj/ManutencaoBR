with mensal as (
    select
        tecnico_id,
        date_trunc(data_conclusao, month) as mes,
        count(*) as qtd_concluidas,
        countif(concluida_no_prazo) as qtd_no_prazo,
        sum(horas_trabalhadas) as horas_trabalhadas
    from {{ ref('fct_ordens_servico') }}
    where eh_concluida
    group by tecnico_id, mes
),

tecnicos as (
    select * from {{ ref('dim_tecnico') }}
)

select
    concat(cast(mensal.tecnico_id as string), '-', format_date('%Y%m', mensal.mes)) as tecnico_mes_id,
    mensal.tecnico_id,
    tecnicos.nome as tecnico,
    tecnicos.especialidade,
    tecnicos.nivel_experiencia,
    mensal.mes,
    mensal.qtd_concluidas,
    mensal.qtd_no_prazo,
    mensal.horas_trabalhadas,
    safe_divide(mensal.qtd_no_prazo, mensal.qtd_concluidas) as taxa_no_prazo
from mensal
inner join tecnicos on tecnicos.tecnico_id = mensal.tecnico_id
