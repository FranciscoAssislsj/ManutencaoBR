select *
from {{ ref('mart_disponibilidade_mensal') }}
where disponibilidade is null or disponibilidade not between 0 and 1
