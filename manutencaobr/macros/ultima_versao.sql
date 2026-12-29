{# Mantém uma linha por id: a da carga mais recente. O JSON só torna o desempate estável. #}
{% macro ultima_versao(relacao) -%}
    qualify row_number() over (
        partition by {{ relacao }}.id
        order by {{ relacao }}._ingerido_em desc, to_json_string({{ relacao }})
    ) = 1
{%- endmacro %}
