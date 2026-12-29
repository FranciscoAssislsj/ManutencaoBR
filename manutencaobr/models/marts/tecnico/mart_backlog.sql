with ordens as (
    select * from {{ ref('fct_ordens_servico') }}
    where eh_pendente
),

equipamentos as (
    select * from {{ ref('dim_equipamento') }}
),

tecnicos as (
    select * from {{ ref('dim_tecnico') }}
)

select
    ordens.ordem_servico_id,
    ordens.status,
    ordens.prioridade,
    ordens.tipo_manutencao,
    ordens.data_abertura,
    ordens.data_limite,
    date_diff(date '{{ var("data_referencia") }}', ordens.data_abertura, day) as idade_dias,
    greatest(date_diff(date '{{ var("data_referencia") }}', ordens.data_limite, day), 0) as dias_atraso,
    equipamentos.equipamento_id,
    equipamentos.nome as equipamento,
    equipamentos.tag,
    equipamentos.setor,
    equipamentos.criticidade,
    tecnicos.tecnico_id,
    tecnicos.nome as tecnico,
    tecnicos.especialidade
from ordens
inner join equipamentos on equipamentos.equipamento_id = ordens.equipamento_id
inner join tecnicos on tecnicos.tecnico_id = ordens.tecnico_id
