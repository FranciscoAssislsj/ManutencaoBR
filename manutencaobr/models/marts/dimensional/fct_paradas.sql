select
    parada_id,
    ordem_servico_id,
    equipamento_id,
    data_parada,
    causa_parada,
    duracao_horas,
    custo_parada,
    eh_valida_kpi,
    eh_falha
from {{ ref('int_paradas') }}
