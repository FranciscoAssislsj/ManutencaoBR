# Plano: Transformações em dbt

**Spec:** [prd.md](../../../prd.md)
**Plano geral:** [2026-12-29-manutencaobr-plan.md](2026-12-29-manutencaobr-plan.md); este documento detalha as fases 2, 3 e 4
**Data:** 2026-12-29

## Visão geral

Construir o projeto dbt que transforma as quatro tabelas carregadas em um modelo dimensional e quatro marts de KPI. São 15 modelos em três camadas, com testes de dados, testes unitários e contratos nos marts.

```text
staging: tabelas do Cloud Run (4)
  └─ staging: stg_* (4)            limpeza e última versão de cada id
       └─ intermediate: int_* (2)  regras de negócio R2, R4 e R5, prazo e custo
            └─ marts/dimensional   dim_* (3) e fct_* (2)
                 ├─ marts/stakeholders   mart_disponibilidade_mensal, mart_custos_mensal
                 └─ marts/tecnico        mart_backlog, mart_desempenho_tecnicos
```

### Decisões

| Tema | Escolha | Motivo |
|---|---|---|
| Ambientes | Um só, gravando em `staging`, `intermediate` e `marts` | Projeto de uma pessoa, com três datasets. Em troca, um modelo com erro pode afetar os marts até ser corrigido |
| Materialização | Views em staging e intermediate; tabelas em marts | As tabelas carregadas já ficam em `staging`; as views não duplicam os dados e estão sempre atualizadas |
| Incremental | Não usar | São cerca de 6.600 linhas; reconstruir tudo é rápido e barato |
| Testes unitários | Em `int_ordens_servico` e `mart_disponibilidade_mensal` | É onde está a lógica mais sujeita a erro |
| Contratos | Só nos quatro marts de KPI | São os modelos que outras pessoas e ferramentas vão consumir |
| Pacotes | Nenhum | Os testes nativos e em SQL cobrem os requisitos |
| Nomes | `stg_equipamentos`, sem o nome da fonte | Há uma única fonte, e são os nomes do PRD |

### Resultado da execução (2026-12-29)

O `dbt build` completo passou: 15 modelos, 65 testes de dados e 2 testes unitários, sem erros. O teste `assert_kpis_referencia` confirmou os valores do PRD.

## Pré-requisitos

- [x] **Passo 4 do plano geral concluído:** as quatro tabelas existem no dataset `staging`.
- [ ] Branch `feature/develop` atualizada com a `main`.
- [ ] Terminal PowerShell em `manutencaobr/`, com o ambiente virtual ativo:
  ```powershell
  ..\.venv\Scripts\Activate.ps1
  ```

Todos os caminhos abaixo são relativos a `manutencaobr/`. Até o Passo 7, o dbt pode avisar que há configurações sem uso em `dbt_project.yml`: são as pastas que ainda não existem.

---

## Passos

### Passo 1: Conferir a conexão (concluído)

**Arquivo(s):** nenhum

**O que fazer:** nada a alterar. O `profiles.yml` existente serve: cada camada define o próprio dataset em `dbt_project.yml`.

**Como verificar:** `dbt debug` termina com `All checks passed!`.

### Passo 2: Configurar o projeto (concluído)

**Arquivo(s):** `dbt_project.yml`, `macros/generate_schema_name.sql`, `macros/ultima_versao.sql`; remover `models/example/`

**O que fazer:**
1. Apagar a pasta `models/example/`, que só tem os modelos de demonstração do dbt.
2. Em `dbt_project.yml`, trocar tudo a partir do comentário `# Configuring models` por:
```yaml
vars:
  periodo_inicio: '2024-12-28'
  periodo_fim: '2026-11-29'
  data_referencia: '2026-12-29'

models:
  manutencaobr:
    staging:
      +materialized: view
      +schema: staging
    intermediate:
      +materialized: view
      +schema: intermediate
    marts:
      +materialized: table
      +schema: marts
      # Contrato só nos marts consumidos por outras pessoas ou ferramentas
      stakeholders:
        +contract:
          enforced: true
      tecnico:
        +contract:
          enforced: true
```
3. Criar as duas macros.

`macros/generate_schema_name.sql`:
```sql
{# Grava cada camada no dataset do seu +schema, sem o prefixo que o dbt põe por padrão #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ (custom_schema_name or target.schema) | trim }}
{%- endmacro %}
```

`macros/ultima_versao.sql`:
```sql
{# Mantém uma linha por id: a da carga mais recente. O JSON só torna o desempate estável. #}
{% macro ultima_versao(relacao) -%}
    qualify row_number() over (
        partition by {{ relacao }}.id
        order by {{ relacao }}._ingerido_em desc, to_json_string({{ relacao }})
    ) = 1
{%- endmacro %}
```

**Como verificar:** `dbt parse` termina sem erros.

### Passo 3: Criar as fontes e os modelos de staging (concluído)

**Arquivo(s):** `models/staging/_sources.yml`, `models/staging/stg_equipamentos.sql`, `models/staging/stg_tecnicos.sql`, `models/staging/stg_ordens_servico.sql`, `models/staging/stg_paradas_equipamento.sql`

**O que fazer:** cada modelo lê uma fonte, mantém a última versão de cada `id`, ajusta nomes e tipos e não faz joins.

`models/staging/_sources.yml`:
```yaml
version: 2

sources:
  - name: ingestao
    description: Dados sintéticos carregados do GCS pelo Cloud Run, em modo append.
    schema: staging
    loader: Cloud Run (ingestao-manutencaobr)
    config:
      loaded_at_field: _PARTITIONTIME
      freshness:
        # Carga manual e dados estáticos: apenas avisa
        warn_after: {count: 35, period: day}
    tables:
      - name: equipamentos
        description: Cadastro de equipamentos. Pode repetir o id após um reenvio.
      - name: tecnicos
        description: Cadastro de técnicos, com e-mail e telefone fictícios.
      - name: ordens_servico
        description: Ordens de serviço.
      - name: paradas_equipamento
        description: Paradas de equipamentos, ligadas a uma ordem.
```

`models/staging/stg_equipamentos.sql`:
```sql
with source as (
    select *, _PARTITIONTIME as _ingerido_em
    from {{ source('ingestao', 'equipamentos') }}
),

ultima_versao as (
    select * from source
    {{ ultima_versao('source') }}
),

renamed as (
    select
        id as equipamento_id,
        trim(nome) as nome,
        trim(tag) as tag,
        trim(setor) as setor,
        trim(criticidade) as criticidade,
        data_aquisicao,
        cast(custo_hora_parada as numeric) as custo_hora_parada,
        _ingerido_em
    from ultima_versao
)

select * from renamed
```

`models/staging/stg_tecnicos.sql`:
```sql
with source as (
    select *, _PARTITIONTIME as _ingerido_em
    from {{ source('ingestao', 'tecnicos') }}
),

ultima_versao as (
    select * from source
    {{ ultima_versao('source') }}
),

renamed as (
    select
        -- e-mail e telefone ficam só na tabela carregada pelo Cloud Run
        id as tecnico_id,
        trim(nome) as nome,
        trim(especialidade) as especialidade,
        trim(nivel_experiencia) as nivel_experiencia,
        cast(custo_hora as numeric) as custo_hora,
        _ingerido_em
    from ultima_versao
)

select * from renamed
```

`models/staging/stg_ordens_servico.sql`:
```sql
with source as (
    select *, _PARTITIONTIME as _ingerido_em
    from {{ source('ingestao', 'ordens_servico') }}
),

ultima_versao as (
    select * from source
    {{ ultima_versao('source') }}
),

renamed as (
    select
        id as ordem_servico_id,
        equipamento_id,
        tecnico_id,
        trim(tipo_manutencao) as tipo_manutencao,
        trim(prioridade) as prioridade,
        trim(status) as status,
        data_abertura,
        prazo_dias,
        dias_ate_conclusao,
        cast(horas_trabalhadas as numeric) as horas_trabalhadas,
        cast(custo_material as numeric) as custo_material,
        descricao_servico,
        _ingerido_em
    from ultima_versao
)

select * from renamed
```

`models/staging/stg_paradas_equipamento.sql`:
```sql
with source as (
    select *, _PARTITIONTIME as _ingerido_em
    from {{ source('ingestao', 'paradas_equipamento') }}
),

ultima_versao as (
    select * from source
    {{ ultima_versao('source') }}
),

renamed as (
    select
        id as parada_id,
        ordem_servico_id,
        trim(causa_parada) as causa_parada,
        cast(duracao_horas as numeric) as duracao_horas,
        _ingerido_em
    from ultima_versao
)

select * from renamed
```

**Como verificar:**
- `dbt run --select staging` cria quatro views em `staging`.
- `dbt source freshness` termina sem erros.
- As contagens são 100, 20, 5.000 e 1.500:
  ```powershell
  bq --project_id=manutencaobr query --nouse_legacy_sql "select (select count(*) from staging.stg_equipamentos) equipamentos, (select count(*) from staging.stg_tecnicos) tecnicos, (select count(*) from staging.stg_ordens_servico) ordens, (select count(*) from staging.stg_paradas_equipamento) paradas"
  ```

### Passo 4: Testar o staging (concluído)

**Arquivo(s):** `models/staging/_staging.yml`, `tests/assert_duracao_positiva.sql`

**O que fazer:** testar chaves, relacionamentos e valores aceitos (Q1 a Q3) e a duração das paradas (Q4).

`models/staging/_staging.yml`:
```yaml
version: 2

models:
  - name: stg_equipamentos
    description: Uma linha por equipamento, na versão da carga mais recente.
    columns:
      - name: equipamento_id
        description: Chave primária.
        data_tests: [unique, not_null]
      - name: setor
        description: Setor onde o equipamento está instalado.
        data_tests:
          - not_null
          - accepted_values:
              arguments:
                values: ['Produção', 'Almoxarifado', 'Escritório Central', 'Oficina', 'Logística', 'TI']
      - name: criticidade
        description: Importância do equipamento para a operação.
        data_tests:
          - not_null
          - accepted_values:
              arguments:
                values: ['Baixa', 'Média', 'Alta', 'Crítica']

  - name: stg_tecnicos
    description: Uma linha por técnico, na versão da carga mais recente. Não inclui e-mail nem telefone.
    columns:
      - name: tecnico_id
        description: Chave primária.
        data_tests: [unique, not_null]

  - name: stg_ordens_servico
    description: Uma linha por ordem de serviço, na versão da carga mais recente.
    columns:
      - name: ordem_servico_id
        description: Chave primária.
        data_tests: [unique, not_null]
      - name: equipamento_id
        description: Equipamento atendido.
        data_tests:
          - not_null
          - relationships:
              arguments:
                to: ref('stg_equipamentos')
                field: equipamento_id
      - name: tecnico_id
        description: Técnico responsável.
        data_tests:
          - not_null
          - relationships:
              arguments:
                to: ref('stg_tecnicos')
                field: tecnico_id
      - name: tipo_manutencao
        description: Tipo da manutenção.
        data_tests:
          - not_null
          - accepted_values:
              arguments:
                values: ['Preventiva', 'Corretiva', 'Preditiva', 'Emergencial']
      - name: prioridade
        description: Prioridade da ordem.
        data_tests:
          - not_null
          - accepted_values:
              arguments:
                values: ['Baixa', 'Média', 'Alta', 'Urgente']
      - name: status
        description: Situação da ordem.
        data_tests:
          - not_null
          - accepted_values:
              arguments:
                values: ['Concluída', 'Em Execução', 'Em Aberto', 'Aguardando Peças', 'Cancelada']
      - name: dias_ate_conclusao
        description: Vem preenchido em todas as ordens, mas só vale para as concluídas (R5).

  - name: stg_paradas_equipamento
    description: Uma linha por parada, na versão da carga mais recente.
    columns:
      - name: parada_id
        description: Chave primária.
        data_tests: [unique, not_null]
      - name: ordem_servico_id
        description: Ordem ligada à parada. Uma ordem pode ter várias paradas.
        data_tests:
          - not_null
          - relationships:
              arguments:
                to: ref('stg_ordens_servico')
                field: ordem_servico_id
```

`tests/assert_duracao_positiva.sql`:
```sql
select *
from {{ ref('stg_paradas_equipamento') }}
where duracao_horas is null or duracao_horas <= 0
```

**Como verificar:** `dbt build --select staging` termina sem erros.

### Passo 5: Centralizar as regras de negócio (concluído)

**Arquivo(s):** `models/intermediate/_unit_tests.yml`, `models/intermediate/int_ordens_servico.sql`, `models/intermediate/int_paradas.sql`, `models/intermediate/_intermediate.yml`

**O que fazer:** escrever primeiro o teste unitário, que descreve o resultado esperado para cada situação da ordem, e depois os modelos.

`models/intermediate/_unit_tests.yml`:
```yaml
version: 2

unit_tests:
  - name: test_regras_da_ordem
    description: Prazo, conclusão, custo e sinais para cada situação da ordem.
    model: int_ordens_servico
    given:
      - input: ref('stg_tecnicos')
        rows:
          - {tecnico_id: 1, custo_hora: 100}
      - input: ref('stg_ordens_servico')
        rows:
          # concluída no prazo, sem custo de material
          - {ordem_servico_id: 1, tecnico_id: 1, tipo_manutencao: Corretiva, status: Concluída, data_abertura: '2025-01-30', prazo_dias: 5, dias_ate_conclusao: 5, horas_trabalhadas: 2, custo_material: null}
          # concluída com atraso
          - {ordem_servico_id: 2, tecnico_id: 1, tipo_manutencao: Preventiva, status: Concluída, data_abertura: '2025-01-10', prazo_dias: 5, dias_ate_conclusao: 6, horas_trabalhadas: 1.5, custo_material: 300}
          # pendente: dias_ate_conclusao e custos são ignorados
          - {ordem_servico_id: 3, tecnico_id: 1, tipo_manutencao: Preditiva, status: Em Aberto, data_abertura: '2025-01-10', prazo_dias: 5, dias_ate_conclusao: 3, horas_trabalhadas: 4, custo_material: 50}
          # cancelada
          - {ordem_servico_id: 4, tecnico_id: 1, tipo_manutencao: Emergencial, status: Cancelada, data_abertura: '2025-01-10', prazo_dias: 5, dias_ate_conclusao: 3, horas_trabalhadas: 4, custo_material: null}
    expect:
      rows:
        - {ordem_servico_id: 1, data_limite: '2025-02-04', data_conclusao: '2025-02-04', concluida_no_prazo: true, custo_material_realizado: 0, custo_mao_obra: 200, sem_custo_material: true, eh_cancelada: false, eh_pendente: false, eh_falha: true, eh_preventiva: false}
        - {ordem_servico_id: 2, data_limite: '2025-01-15', data_conclusao: '2025-01-16', concluida_no_prazo: false, custo_material_realizado: 300, custo_mao_obra: 150, sem_custo_material: false, eh_cancelada: false, eh_pendente: false, eh_falha: false, eh_preventiva: true}
        - {ordem_servico_id: 3, data_limite: '2025-01-15', data_conclusao: null, concluida_no_prazo: null, custo_material_realizado: 0, custo_mao_obra: 0, sem_custo_material: false, eh_cancelada: false, eh_pendente: true, eh_falha: false, eh_preventiva: false}
        - {ordem_servico_id: 4, data_limite: '2025-01-15', data_conclusao: null, concluida_no_prazo: null, custo_material_realizado: 0, custo_mao_obra: 0, sem_custo_material: false, eh_cancelada: true, eh_pendente: false, eh_falha: true, eh_preventiva: false}
```

`models/intermediate/int_ordens_servico.sql`:
```sql
with ordens as (
    select
        *,
        status = 'Cancelada' as eh_cancelada,
        status = 'Concluída' as eh_concluida,
        status in ('Em Aberto', 'Em Execução', 'Aguardando Peças') as eh_pendente,
        tipo_manutencao in ('Corretiva', 'Emergencial') as eh_falha,
        tipo_manutencao = 'Preventiva' as eh_preventiva
    from {{ ref('stg_ordens_servico') }}
),

tecnicos as (
    select tecnico_id, custo_hora
    from {{ ref('stg_tecnicos') }}
),

final as (
    select
        ordens.ordem_servico_id,
        ordens.equipamento_id,
        ordens.tecnico_id,
        ordens.tipo_manutencao,
        ordens.prioridade,
        ordens.status,
        ordens.data_abertura,
        ordens.prazo_dias,
        date_add(ordens.data_abertura, interval ordens.prazo_dias day) as data_limite,
        ordens.horas_trabalhadas,

        -- R5: dias_ate_conclusao só vale para ordens concluídas
        if(ordens.eh_concluida, ordens.dias_ate_conclusao, null) as dias_ate_conclusao,
        if(
            ordens.eh_concluida,
            date_add(ordens.data_abertura, interval ordens.dias_ate_conclusao day),
            null
        ) as data_conclusao,
        if(ordens.eh_concluida, ordens.dias_ate_conclusao <= ordens.prazo_dias, null) as concluida_no_prazo,

        -- custo de manutenção: só ordens concluídas; material nulo conta como zero
        if(ordens.eh_concluida, coalesce(ordens.custo_material, 0), 0) as custo_material_realizado,
        if(ordens.eh_concluida, ordens.horas_trabalhadas * tecnicos.custo_hora, 0) as custo_mao_obra,
        ordens.eh_concluida and ordens.custo_material is null as sem_custo_material,

        ordens.eh_cancelada,
        ordens.eh_concluida,
        ordens.eh_pendente,
        ordens.eh_falha,
        ordens.eh_preventiva
    from ordens
    left join tecnicos using (tecnico_id)
)

select * from final
```

`models/intermediate/int_paradas.sql`:
```sql
with paradas as (
    select * from {{ ref('stg_paradas_equipamento') }}
),

ordens as (
    select ordem_servico_id, equipamento_id, data_abertura, eh_cancelada, eh_falha
    from {{ ref('int_ordens_servico') }}
),

equipamentos as (
    select equipamento_id, custo_hora_parada
    from {{ ref('stg_equipamentos') }}
),

final as (
    select
        paradas.parada_id,
        paradas.ordem_servico_id,
        ordens.equipamento_id,
        -- a origem não informa a data da parada
        ordens.data_abertura as data_parada,
        paradas.causa_parada,
        paradas.duracao_horas,
        paradas.duracao_horas * equipamentos.custo_hora_parada as custo_parada,
        not ordens.eh_cancelada as eh_valida_kpi,
        ordens.eh_falha
    from paradas
    left join ordens on ordens.ordem_servico_id = paradas.ordem_servico_id
    left join equipamentos on equipamentos.equipamento_id = ordens.equipamento_id
)

select * from final
```

`models/intermediate/_intermediate.yml`:
```yaml
version: 2

models:
  - name: int_ordens_servico
    description: >
      Uma linha por ordem, com os sinais de cancelada (R2) e falha (R4), a data de
      conclusão (R5), o prazo e os custos. É o único lugar onde essas regras são definidas.
    columns:
      - name: ordem_servico_id
        description: Chave primária.
        data_tests: [unique, not_null]
      - name: custo_mao_obra
        description: Horas trabalhadas × custo por hora do técnico. Zero se não concluída.
        data_tests: [not_null]

  - name: int_paradas
    description: Uma linha por parada, com os sinais herdados da ordem e o custo da parada.
    columns:
      - name: parada_id
        description: Chave primária.
        data_tests: [unique, not_null]
      - name: custo_parada
        description: Duração × custo por hora parada do equipamento.
        data_tests: [not_null]
      - name: eh_valida_kpi
        description: Falso quando a ordem foi cancelada.
        data_tests: [not_null]
```

**Como verificar:**
- `dbt build --select intermediate` termina sem erros, incluindo `test_regras_da_ordem`.
- A consulta retorna 1.195 paradas, 18.403,07 horas e 620 falhas:
  ```powershell
  bq --project_id=manutencaobr query --nouse_legacy_sql "select countif(eh_valida_kpi) paradas, sum(if(eh_valida_kpi, duracao_horas, 0)) horas, countif(eh_valida_kpi and eh_falha) falhas from intermediate.int_paradas"
  ```

### Passo 6: Criar as dimensões e os fatos (concluído)

**Arquivo(s):** `models/marts/dimensional/dim_equipamento.sql`, `models/marts/dimensional/dim_tecnico.sql`, `models/marts/dimensional/dim_data.sql`, `models/marts/dimensional/fct_ordens_servico.sql`, `models/marts/dimensional/fct_paradas.sql`, `models/marts/dimensional/_dimensional.yml`

**O que fazer:** as fatos mantêm as ordens canceladas, sinalizadas. O filtro fica nos marts de KPI.

`models/marts/dimensional/dim_equipamento.sql`:
```sql
select
    equipamento_id,
    nome,
    tag,
    setor,
    criticidade,
    data_aquisicao,
    custo_hora_parada
from {{ ref('stg_equipamentos') }}
```

`models/marts/dimensional/dim_tecnico.sql`:
```sql
select
    tecnico_id,
    nome,
    especialidade,
    nivel_experiencia,
    custo_hora
from {{ ref('stg_tecnicos') }}
```

`models/marts/dimensional/dim_data.sql`:
```sql
with dias as (
    select dia
    from unnest(generate_date_array(
        date '{{ var("periodo_inicio") }}',
        date '{{ var("data_referencia") }}'
    )) as dia
)

select
    dia as data,
    extract(year from dia) as ano,
    extract(month from dia) as numero_mes,
    date_trunc(dia, month) as mes,
    dia <= date '{{ var("periodo_fim") }}' as dentro_periodo_kpi,
    -- operação 24x7; dias fora do período de KPI não somam horas
    if(dia <= date '{{ var("periodo_fim") }}', 24, 0) as horas_periodo
from dias
```

`models/marts/dimensional/fct_ordens_servico.sql`:
```sql
select
    ordem_servico_id,
    equipamento_id,
    tecnico_id,
    tipo_manutencao,
    prioridade,
    status,
    data_abertura,
    data_limite,
    data_conclusao,
    prazo_dias,
    dias_ate_conclusao,
    concluida_no_prazo,
    horas_trabalhadas,
    custo_material_realizado,
    custo_mao_obra,
    sem_custo_material,
    eh_cancelada,
    eh_concluida,
    eh_pendente,
    eh_falha,
    eh_preventiva
from {{ ref('int_ordens_servico') }}
```

`models/marts/dimensional/fct_paradas.sql`:
```sql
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
```

`models/marts/dimensional/_dimensional.yml`:
```yaml
version: 2

models:
  - name: dim_equipamento
    description: "Uma linha por equipamento."
    columns:
      - name: equipamento_id
        description: "Chave primária. Equipamento."
        data_tests: [unique, not_null]
      - name: nome
        description: "Nome do equipamento."
      - name: tag
        description: "Código do equipamento em campo."
      - name: setor
        description: "Setor do equipamento."
      - name: criticidade
        description: "Importância do equipamento para a operação."
      - name: data_aquisicao
        description: "Data de compra."
      - name: custo_hora_parada
        description: "Custo, em reais, de cada hora parada."

  - name: dim_tecnico
    description: "Uma linha por técnico, sem e-mail nem telefone."
    columns:
      - name: tecnico_id
        description: "Chave primária. Técnico responsável."
        data_tests: [unique, not_null]
      - name: nome
        description: "Nome do equipamento."
      - name: especialidade
        description: "Especialidade do técnico."
      - name: nivel_experiencia
        description: "Nível de experiência do técnico."
      - name: custo_hora
        description: "Custo, em reais, da hora de trabalho."

  - name: dim_data
    description: "Um dia por linha, do início do período de KPI até a data de referência."
    columns:
      - name: data
        description: "Chave primária. Um dia do calendário."
        data_tests: [unique, not_null]
      - name: ano
        description: "Ano."
      - name: numero_mes
        description: "Mês, de 1 a 12."
      - name: mes
        description: "Primeiro dia do mês."
      - name: dentro_periodo_kpi
        description: "Se o dia entra no cálculo de disponibilidade."
      - name: horas_periodo
        description: "Horas de operação consideradas (24 por dia, dentro do período de KPI)."

  - name: fct_ordens_servico
    description: "Uma linha por ordem, inclusive as canceladas, que vêm sinalizadas."
    columns:
      - name: ordem_servico_id
        description: "Chave primária. Ordem de serviço."
        data_tests: [unique, not_null]
      - name: equipamento_id
        description: "Equipamento."
        data_tests:
          - not_null
          - relationships:
              arguments:
                to: ref('dim_equipamento')
                field: equipamento_id
      - name: tecnico_id
        description: "Técnico responsável."
        data_tests:
          - not_null
          - relationships:
              arguments:
                to: ref('dim_tecnico')
                field: tecnico_id
      - name: tipo_manutencao
        description: "Preventiva, Corretiva, Preditiva ou Emergencial."
      - name: prioridade
        description: "Prioridade da ordem."
      - name: status
        description: "Situação da ordem."
      - name: data_abertura
        description: "Data de abertura."
        data_tests:
          - not_null
          - relationships:
              arguments:
                to: ref('dim_data')
                field: data
      - name: data_limite
        description: "Abertura mais o prazo combinado."
      - name: data_conclusao
        description: "Data de conclusão. Nula se a ordem não foi concluída."
        data_tests:
          - relationships:
              arguments:
                to: ref('dim_data')
                field: data
      - name: prazo_dias
        description: "Prazo combinado, em dias."
      - name: dias_ate_conclusao
        description: "Dias entre abertura e conclusão. Nulo se não concluída."
      - name: concluida_no_prazo
        description: "Se foi concluída dentro do prazo. Nulo se não concluída."
      - name: horas_trabalhadas
        description: "Horas de trabalho registradas na ordem."
      - name: custo_material_realizado
        description: "Custo de material. Zero se não concluída ou não informado."
      - name: custo_mao_obra
        description: "Horas trabalhadas × custo por hora do técnico, só de ordens concluídas."
      - name: sem_custo_material
        description: "Ordem concluída sem custo de material informado."
      - name: eh_cancelada
        description: "Ordem cancelada, excluída dos KPIs (R2)."
      - name: eh_concluida
        description: "Ordem concluída."
      - name: eh_pendente
        description: "Ordem Em Aberto, Em Execução ou Aguardando Peças."
      - name: eh_falha
        description: "Ligada a uma ordem Corretiva ou Emergencial (R4)."
      - name: eh_preventiva
        description: "Ordem Preventiva."

  - name: fct_paradas
    description: "Uma linha por parada, inclusive as de ordens canceladas, que vêm sinalizadas."
    columns:
      - name: parada_id
        description: "Chave primária."
        data_tests: [unique, not_null]
      - name: ordem_servico_id
        description: "Ordem de serviço."
        data_tests:
          - not_null
          - relationships:
              arguments:
                to: ref('fct_ordens_servico')
                field: ordem_servico_id
      - name: equipamento_id
        description: "Equipamento."
        data_tests:
          - not_null
          - relationships:
              arguments:
                to: ref('dim_equipamento')
                field: equipamento_id
      - name: data_parada
        description: "Data de abertura da ordem, porque a origem não informa a data da parada."
        data_tests:
          - not_null
          - relationships:
              arguments:
                to: ref('dim_data')
                field: data
      - name: causa_parada
        description: "Causa informada. Não define se é falha."
      - name: duracao_horas
        description: "Duração da parada, em horas."
      - name: custo_parada
        description: "Horas paradas × custo por hora parada, em reais."
      - name: eh_valida_kpi
        description: "Falso quando a ordem foi cancelada (R2)."
      - name: eh_falha
        description: "Ligada a uma ordem Corretiva ou Emergencial (R4)."
```

**Como verificar:**
- `dbt build --select marts.dimensional` termina sem erros.
- `fct_ordens_servico` tem 5.000 linhas, e `fct_paradas`, 1.500.
- A soma de `horas_periodo` em `dim_data` é 16.848.

### Passo 7: Criar os marts dos stakeholders (concluído)

**Arquivo(s):** `models/marts/stakeholders/mart_disponibilidade_mensal.sql`, `models/marts/stakeholders/mart_custos_mensal.sql`, `models/marts/stakeholders/_stakeholders.yml`, `models/marts/stakeholders/_unit_tests.yml`, `tests/assert_disponibilidade_valida.sql`

**O que fazer:** criar os dois marts, com contrato e teste unitário. O contrato faz o `dbt build` falhar se uma coluna ou um tipo mudar sem que o YAML seja atualizado.

`models/marts/stakeholders/mart_disponibilidade_mensal.sql`:
```sql
with equipamentos as (
    select * from {{ ref('dim_equipamento') }}
),

meses as (
    select mes, sum(horas_periodo) as horas_periodo
    from {{ ref('dim_data') }}
    where dentro_periodo_kpi
    group by mes
),

paradas as (
    select
        equipamento_id,
        date_trunc(data_parada, month) as mes,
        count(*) as qtd_paradas,
        sum(duracao_horas) as horas_paradas,
        countif(eh_falha) as qtd_falhas,
        sum(if(eh_falha, duracao_horas, 0)) as horas_paradas_falha,
        sum(custo_parada) as custo_parada
    from {{ ref('fct_paradas') }}
    where eh_valida_kpi
    group by equipamento_id, mes
),

-- todos os equipamentos em todos os meses, inclusive os meses sem parada
base as (
    select
        equipamentos.equipamento_id,
        equipamentos.nome,
        equipamentos.tag,
        equipamentos.setor,
        equipamentos.criticidade,
        meses.mes,
        meses.horas_periodo,
        coalesce(paradas.qtd_paradas, 0) as qtd_paradas,
        coalesce(paradas.horas_paradas, 0) as horas_paradas,
        coalesce(paradas.qtd_falhas, 0) as qtd_falhas,
        coalesce(paradas.horas_paradas_falha, 0) as horas_paradas_falha,
        coalesce(paradas.custo_parada, 0) as custo_parada
    from equipamentos
    cross join meses
    left join paradas
        on paradas.equipamento_id = equipamentos.equipamento_id
        and paradas.mes = meses.mes
)

select
    concat(cast(equipamento_id as string), '-', format_date('%Y%m', mes)) as equipamento_mes_id,
    *,
    safe_divide(horas_periodo - horas_paradas, horas_periodo) as disponibilidade,
    safe_divide(horas_paradas_falha, qtd_falhas) as mttr_horas,
    safe_divide(horas_periodo - horas_paradas_falha, qtd_falhas) as mtbf_horas
from base
```

`models/marts/stakeholders/mart_custos_mensal.sql`:
```sql
with ordens as (
    select ordens.*, equipamentos.setor
    from {{ ref('fct_ordens_servico') }} as ordens
    inner join {{ ref('dim_equipamento') }} as equipamentos using (equipamento_id)
),

grade as (
    select setores.setor, meses.mes
    from (select distinct setor from {{ ref('dim_equipamento') }}) as setores
    cross join (select distinct mes from {{ ref('dim_data') }}) as meses
),

-- pelo mês de conclusão
concluidas as (
    select
        setor,
        date_trunc(data_conclusao, month) as mes,
        count(*) as qtd_concluidas,
        countif(concluida_no_prazo) as qtd_no_prazo,
        countif(sem_custo_material) as qtd_sem_custo_material,
        sum(custo_material_realizado) as custo_material,
        sum(custo_mao_obra) as custo_mao_obra
    from ordens
    where eh_concluida
    group by setor, mes
),

-- pelo mês de abertura
abertas as (
    select
        setor,
        date_trunc(data_abertura, month) as mes,
        count(*) as qtd_ordens,
        countif(eh_preventiva) as qtd_preventivas
    from ordens
    where not eh_cancelada
    group by setor, mes
),

-- reaproveita o custo já calculado, para os dois marts nunca divergirem
paradas as (
    select setor, mes, sum(custo_parada) as custo_parada
    from {{ ref('mart_disponibilidade_mensal') }}
    group by setor, mes
),

base as (
    select
        setor,
        mes,
        coalesce(concluidas.qtd_concluidas, 0) as qtd_concluidas,
        coalesce(concluidas.qtd_no_prazo, 0) as qtd_no_prazo,
        coalesce(concluidas.qtd_sem_custo_material, 0) as qtd_sem_custo_material,
        coalesce(concluidas.custo_material, 0) as custo_material,
        coalesce(concluidas.custo_mao_obra, 0) as custo_mao_obra,
        coalesce(paradas.custo_parada, 0) as custo_parada,
        coalesce(abertas.qtd_ordens, 0) as qtd_ordens,
        coalesce(abertas.qtd_preventivas, 0) as qtd_preventivas
    from grade
    left join concluidas using (setor, mes)
    left join abertas using (setor, mes)
    left join paradas using (setor, mes)
)

select
    concat(setor, '-', format_date('%Y%m', mes)) as setor_mes_id,
    *,
    custo_material + custo_mao_obra as custo_manutencao,
    safe_divide(qtd_no_prazo, qtd_concluidas) as taxa_no_prazo,
    safe_divide(qtd_preventivas, qtd_ordens) as proporcao_preventivas
from base
```

`models/marts/stakeholders/_stakeholders.yml`:
```yaml
version: 2

models:
  - name: mart_disponibilidade_mensal
    description: "Disponibilidade, MTTR, MTBF e custo da parada por equipamento e mês, inclusive meses sem parada. Para agregar, some numeradores e denominadores; não tire média das taxas. Dados sintéticos."
    columns:
      - name: equipamento_mes_id
        description: "Chave primária: equipamento e mês."
        data_type: string
        data_tests: [unique, not_null]
      - name: equipamento_id
        description: "Equipamento."
        data_type: int64
      - name: nome
        description: "Nome do equipamento."
        data_type: string
      - name: tag
        description: "Código do equipamento em campo."
        data_type: string
      - name: setor
        description: "Setor do equipamento."
        data_type: string
      - name: criticidade
        description: "Importância do equipamento para a operação."
        data_type: string
      - name: mes
        description: "Primeiro dia do mês."
        data_type: date
      - name: horas_periodo
        description: "Horas de operação consideradas (24 por dia, dentro do período de KPI)."
        data_type: int64
      - name: qtd_paradas
        description: "Quantidade de paradas válidas."
        data_type: int64
      - name: horas_paradas
        description: "Soma da duração das paradas válidas."
        data_type: numeric
      - name: qtd_falhas
        description: "Quantidade de paradas por falha."
        data_type: int64
      - name: horas_paradas_falha
        description: "Horas paradas por falha."
        data_type: numeric
      - name: custo_parada
        description: "Horas paradas × custo por hora parada, em reais."
        data_type: numeric
      - name: disponibilidade
        description: "(horas do período − horas paradas) ÷ horas do período, de 0 a 1."
        data_type: numeric
      - name: mttr_horas
        description: "Horas paradas por falha ÷ falhas. Nulo se não houve falha."
        data_type: numeric
      - name: mtbf_horas
        description: "(horas do período − horas paradas por falha) ÷ falhas. Nulo se não houve falha."
        data_type: numeric

  - name: mart_custos_mensal
    description: "Custos e proporção de preventivas por setor e mês. Conclusões e custo de manutenção contam no mês de conclusão; ordens, preventivas e custo da parada, no mês de abertura. Dados sintéticos."
    columns:
      - name: setor_mes_id
        description: "Chave primária: setor e mês."
        data_type: string
        data_tests: [unique, not_null]
      - name: setor
        description: "Setor do equipamento."
        data_type: string
      - name: mes
        description: "Primeiro dia do mês."
        data_type: date
      - name: qtd_concluidas
        description: "Ordens concluídas no mês."
        data_type: int64
      - name: qtd_no_prazo
        description: "Ordens concluídas no mês dentro do prazo."
        data_type: int64
      - name: qtd_sem_custo_material
        description: "Ordens concluídas sem custo de material informado."
        data_type: int64
      - name: custo_material
        description: "Custo de material das ordens concluídas no mês."
        data_type: numeric
      - name: custo_mao_obra
        description: "Horas trabalhadas × custo por hora do técnico, só de ordens concluídas."
        data_type: numeric
      - name: custo_parada
        description: "Horas paradas × custo por hora parada, em reais."
        data_type: numeric
      - name: qtd_ordens
        description: "Ordens não canceladas abertas no mês."
        data_type: int64
      - name: qtd_preventivas
        description: "Ordens preventivas não canceladas abertas no mês."
        data_type: int64
      - name: custo_manutencao
        description: "Material mais mão de obra."
        data_type: numeric
      - name: taxa_no_prazo
        description: "Ordens no prazo ÷ concluídas. Nula se não houve conclusão."
        data_type: float64
      - name: proporcao_preventivas
        description: "Preventivas ÷ ordens não canceladas. Nula se não houve ordem."
        data_type: float64
```

`models/marts/stakeholders/_unit_tests.yml`:
```yaml
version: 2

unit_tests:
  - name: test_disponibilidade_mttr_mtbf
    description: >
      Ignora parada inválida e dia fora do período, separa falha de parada
      programada e mantém o mês sem parada com MTTR e MTBF nulos.
    model: mart_disponibilidade_mensal
    given:
      - input: ref('dim_equipamento')
        rows:
          - {equipamento_id: 1, setor: TI}
      - input: ref('dim_data')
        rows:
          - {data: '2025-01-01', mes: '2025-01-01', dentro_periodo_kpi: true, horas_periodo: 24}
          - {data: '2025-01-02', mes: '2025-01-01', dentro_periodo_kpi: true, horas_periodo: 24}
          - {data: '2025-02-01', mes: '2025-02-01', dentro_periodo_kpi: true, horas_periodo: 24}
          - {data: '2025-03-01', mes: '2025-03-01', dentro_periodo_kpi: false, horas_periodo: 0}
      - input: ref('fct_paradas')
        rows:
          - {parada_id: 1, equipamento_id: 1, data_parada: '2025-01-01', duracao_horas: 12, custo_parada: 120, eh_valida_kpi: true, eh_falha: true}
          - {parada_id: 2, equipamento_id: 1, data_parada: '2025-01-02', duracao_horas: 6, custo_parada: 60, eh_valida_kpi: true, eh_falha: false}
          - {parada_id: 3, equipamento_id: 1, data_parada: '2025-01-02', duracao_horas: 10, custo_parada: 100, eh_valida_kpi: false, eh_falha: true}
    expect:
      rows:
        - {equipamento_mes_id: '1-202501', horas_periodo: 48, qtd_paradas: 2, horas_paradas: 18, qtd_falhas: 1, custo_parada: 180, disponibilidade: 0.625, mttr_horas: 12, mtbf_horas: 36}
        - {equipamento_mes_id: '1-202502', horas_periodo: 24, qtd_paradas: 0, horas_paradas: 0, qtd_falhas: 0, custo_parada: 0, disponibilidade: 1, mttr_horas: null, mtbf_horas: null}
```

`tests/assert_disponibilidade_valida.sql`:
```sql
select *
from {{ ref('mart_disponibilidade_mensal') }}
where disponibilidade is null or disponibilidade not between 0 and 1
```

**Como verificar:**
- `dbt build --select marts.stakeholders` termina sem erros, incluindo `test_disponibilidade_mttr_mtbf`.
- `mart_disponibilidade_mensal` tem 2.400 linhas (100 equipamentos × 24 meses), e `mart_custos_mensal`, 150 (6 setores × 25 meses).

### Passo 8: Criar os marts do time técnico (concluído)

**Arquivo(s):** `models/marts/tecnico/mart_backlog.sql`, `models/marts/tecnico/mart_desempenho_tecnicos.sql`, `models/marts/tecnico/_tecnico.yml`

`models/marts/tecnico/mart_backlog.sql`:
```sql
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
```

`models/marts/tecnico/mart_desempenho_tecnicos.sql`:
```sql
with mensal as (
    select
        tecnico_id,
        date_trunc(data_conclusao, month) as mes,
        count(*) as qtd_concluidas,
        countif(concluida_no_prazo) as qtd_no_prazo,
        sum(horas_trabalhadas) as horas_trabalhadas
    from {{ ref('fct_ordens_servico') }}
    where eh_concluida
    group by tecnico_id, mes
),

tecnicos as (
    select * from {{ ref('dim_tecnico') }}
)

select
    concat(cast(mensal.tecnico_id as string), '-', format_date('%Y%m', mensal.mes)) as tecnico_mes_id,
    mensal.tecnico_id,
    tecnicos.nome as tecnico,
    tecnicos.especialidade,
    tecnicos.nivel_experiencia,
    mensal.mes,
    mensal.qtd_concluidas,
    mensal.qtd_no_prazo,
    mensal.horas_trabalhadas,
    safe_divide(mensal.qtd_no_prazo, mensal.qtd_concluidas) as taxa_no_prazo
from mensal
inner join tecnicos on tecnicos.tecnico_id = mensal.tecnico_id
```

`models/marts/tecnico/_tecnico.yml`:
```yaml
version: 2

models:
  - name: mart_backlog
    description: "Uma linha por ordem pendente na data de referência. Dados sintéticos. O volume é artificialmente alto, porque o gerador concluiu só 20% das ordens (R1)."
    columns:
      - name: ordem_servico_id
        description: "Chave primária. Ordem de serviço."
        data_type: int64
        data_tests: [unique, not_null]
      - name: status
        description: "Situação da ordem."
        data_type: string
      - name: prioridade
        description: "Prioridade da ordem."
        data_type: string
      - name: tipo_manutencao
        description: "Preventiva, Corretiva, Preditiva ou Emergencial."
        data_type: string
      - name: data_abertura
        description: "Data de abertura."
        data_type: date
      - name: data_limite
        description: "Abertura mais o prazo combinado."
        data_type: date
      - name: idade_dias
        description: "Dias da abertura até a data de referência."
        data_type: int64
      - name: dias_atraso
        description: "Dias após o prazo, na data de referência. Zero se ainda no prazo."
        data_type: int64
      - name: equipamento_id
        description: "Equipamento."
        data_type: int64
      - name: equipamento
        description: "Nome do equipamento."
        data_type: string
      - name: tag
        description: "Código do equipamento em campo."
        data_type: string
      - name: setor
        description: "Setor do equipamento."
        data_type: string
      - name: criticidade
        description: "Importância do equipamento para a operação."
        data_type: string
      - name: tecnico_id
        description: "Técnico responsável."
        data_type: int64
      - name: tecnico
        description: "Nome do técnico."
        data_type: string
      - name: especialidade
        description: "Especialidade do técnico."
        data_type: string

  - name: mart_desempenho_tecnicos
    description: "Ordens concluídas por técnico e mês de conclusão. Meses sem conclusão não aparecem. Dados sintéticos."
    columns:
      - name: tecnico_mes_id
        description: "Chave primária: técnico e mês de conclusão."
        data_type: string
        data_tests: [unique, not_null]
      - name: tecnico_id
        description: "Técnico responsável."
        data_type: int64
      - name: tecnico
        description: "Nome do técnico."
        data_type: string
      - name: especialidade
        description: "Especialidade do técnico."
        data_type: string
      - name: nivel_experiencia
        description: "Nível de experiência do técnico."
        data_type: string
      - name: mes
        description: "Primeiro dia do mês."
        data_type: date
      - name: qtd_concluidas
        description: "Ordens concluídas no mês."
        data_type: int64
      - name: qtd_no_prazo
        description: "Ordens concluídas no mês dentro do prazo."
        data_type: int64
      - name: horas_trabalhadas
        description: "Horas de trabalho registradas na ordem."
        data_type: numeric
      - name: taxa_no_prazo
        description: "Ordens no prazo ÷ concluídas. Nula se não houve conclusão."
        data_type: float64
```

**Como verificar:**
- `dbt build --select marts.tecnico` termina sem erros.
- `mart_backlog` tem 2.992 linhas.
- A soma de `qtd_concluidas` em `mart_desempenho_tecnicos` é 997.

### Passo 9: Conferir os KPIs com o PRD (concluído)

**Arquivo(s):** `tests/assert_kpis_referencia.sql`

**O que fazer:** criar o teste que compara os marts com a seção 9 do PRD e falha se algum valor divergir.

`tests/assert_kpis_referencia.sql`:
```sql
-- Valores da seção 9 do PRD. Recalcular se o dataset for gerado de novo.
with resumo as (
    select
        sum(qtd_paradas) as paradas,
        sum(horas_paradas) as horas,
        sum(qtd_falhas) as falhas,
        sum(custo_parada) as custo_parada,
        100 * (1 - sum(horas_paradas) / sum(horas_periodo)) as disponibilidade,
        sum(horas_paradas_falha) / sum(qtd_falhas) as mttr,
        (sum(horas_periodo) - sum(horas_paradas_falha)) / sum(qtd_falhas) as mtbf
    from {{ ref('mart_disponibilidade_mensal') }}
),

custos as (
    select
        sum(qtd_concluidas) as concluidas,
        sum(qtd_no_prazo) as no_prazo,
        sum(qtd_sem_custo_material) as sem_material,
        sum(custo_material) as material,
        sum(custo_mao_obra) as mao_obra,
        sum(custo_parada) as custo_parada,
        sum(qtd_ordens) as ordens,
        sum(qtd_preventivas) as preventivas
    from {{ ref('mart_custos_mensal') }}
),

tecnicos as (
    select sum(qtd_concluidas) as concluidas, sum(qtd_no_prazo) as no_prazo
    from {{ ref('mart_desempenho_tecnicos') }}
),

backlog as (
    select count(*) as ordens from {{ ref('mart_backlog') }}
),

comparacao as (
    select 'paradas' as kpi, cast(paradas as float64) as obtido, 1195 as esperado, 0 as tolerancia from resumo
    union all select 'horas paradas', cast(horas as float64), 18403.07, 0.01 from resumo
    union all select 'falhas', cast(falhas as float64), 620, 0 from resumo
    union all select 'disponibilidade (%)', cast(disponibilidade as float64), 98.91, 0.01 from resumo
    union all select 'mttr', cast(mttr as float64), 16.19, 0.01 from resumo
    union all select 'mtbf', cast(mtbf as float64), 2701.2, 0.1 from resumo
    union all select 'custo da parada', cast(custo_parada as float64), 31968772.44, 0.01 from resumo
    union all select 'custo da parada (mart de custos)', cast(custo_parada as float64), 31968772.44, 0.01 from custos
    union all select 'concluidas', cast(concluidas as float64), 997, 0 from custos
    union all select 'no prazo', cast(no_prazo as float64), 523, 0 from custos
    union all select 'sem custo de material', cast(sem_material as float64), 96, 0 from custos
    union all select 'custo de material', cast(material as float64), 4173062.67, 0.01 from custos
    union all select 'custo de mao de obra', cast(mao_obra as float64), 345362.28, 0.01 from custos
    union all select 'ordens nao canceladas', cast(ordens as float64), 3989, 0 from custos
    union all select 'preventivas', cast(preventivas as float64), 937, 0 from custos
    union all select 'concluidas (mart de tecnicos)', cast(concluidas as float64), 997, 0 from tecnicos
    union all select 'no prazo (mart de tecnicos)', cast(no_prazo as float64), 523, 0 from tecnicos
    union all select 'backlog', cast(ordens as float64), 2992, 0 from backlog
)

select *
from comparacao
-- a folga de 0.000001 evita falso erro de ponto flutuante
where obtido is null or abs(obtido - esperado) > tolerancia + 0.000001
```

**Como verificar:** `dbt build` completo termina sem erros. Para ver quais KPIs divergem, se houver falha:
```powershell
dbt show --select assert_kpis_referencia
```

### Passo 10: Conferir os datasets (concluído)

**Arquivo(s):** nenhum

**Como verificar:** `staging` tem as cinco tabelas do Cloud Run e quatro views `stg_*`; `intermediate`, duas views; e `marts`, nove tabelas:
```powershell
bq --project_id=manutencaobr ls staging
bq --project_id=manutencaobr ls intermediate
bq --project_id=manutencaobr ls marts
```

Depois, seguir para o Passo 14 do plano geral, que prova que reenviar os arquivos não altera os KPIs.

---

## Rastreabilidade

| Requisito do PRD | Passos |
|---|---|
| T1: última versão de cada registro | 2 e 3 |
| T2: regras em um só lugar | 5 |
| T3: datasets separados | 2 e 10 |
| T4: remover modelos de exemplo | 2 |
| T5: sem e-mail e telefone | 3 e 6 |
| Q1 a Q4: testes | 4 a 9 |
| Q5: descrições | 3 a 8 |
| Critérios de aceite 2 e 4 | 9 e 10 |
