select
    equipamento_id,
    nome,
    tag,
    setor,
    criticidade,
    data_aquisicao,
    custo_hora_parada
from {{ ref('stg_equipamentos') }}
