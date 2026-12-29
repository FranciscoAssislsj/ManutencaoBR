select
    tecnico_id,
    nome,
    especialidade,
    nivel_experiencia,
    custo_hora
from {{ ref('stg_tecnicos') }}
