{# Grava cada camada no dataset do seu +schema, sem o prefixo que o dbt põe por padrão #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ (custom_schema_name or target.schema) | trim }}
{%- endmacro %}
