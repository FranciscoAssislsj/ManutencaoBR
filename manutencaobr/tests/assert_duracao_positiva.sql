select *
from {{ ref('stg_paradas_equipamento') }}
where duracao_horas is null or duracao_horas <= 0
