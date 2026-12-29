{# Grava no BigQuery as descrições das sources, porque o persist_docs do dbt só cobre models.
   Roda ao fim de dbt run e dbt build, ou com: dbt run-operation documentar_sources #}
{% macro documentar_sources() -%}
    {%- if execute and flags.WHICH in ('run', 'build', 'run-operation') -%}
        {%- for tabela in graph.sources.values() | selectattr('package_name', 'equalto', project_name) -%}
            {%- set relacao = api.Relation.create(
                database=tabela.database, schema=tabela.schema, identifier=tabela.identifier
            ) -%}
            {%- do adapter.update_table_description(
                tabela.database, tabela.schema, tabela.identifier, tabela.description
            ) -%}
            {%- do adapter.update_columns(relacao, tabela.columns) -%}
        {%- endfor -%}
    {%- endif -%}
{%- endmacro %}
