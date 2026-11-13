-- O esquema das visões é o nome escrito no dbt_project.yml (derivado), sem o prefixo do esquema do perfil. Sem esta
-- macro o dbt monta public_derivado. O esquema derivado é criado pelo dono do banco, que dá USAGE e CREATE nele ao
-- usuário restrito da carga.
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}{{ target.schema }}{%- else -%}{{ custom_schema_name | trim }}{%- endif -%}
{%- endmacro %}
