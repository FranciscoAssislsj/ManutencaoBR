# Plano: ManutencaoBR, da ingestão aos marts

**Spec:** [prd.md](../../../prd.md)
**Data:** 2026-12-29

## Visão geral

Atualizar a ingestão para o novo dataset, carregar as quatro tabelas no BigQuery e construir o projeto dbt em três camadas: staging, intermediate e marts. No fim, um teste automático confere os KPIs com os valores de referência do PRD.

### Situação encontrada na nuvem (2026-12-29)

| Item | Estado |
|---|---|
| Projeto e bucket | `manutencaobr` e `manutencaobr-landing-dev` (US) |
| Serviço no Cloud Run | `ingestao-manutencaobr`, em `us-central1` (o README cita outro nome) |
| Dataset `staging` | Contém dados brutos antigos: 50 equipamentos, 20 técnicos e 5.000 ordens |
| Pasta `raw/` do bucket | Já contém os quatro arquivos novos |

> **Atenção:** não chame o serviço antes do Passo 4. A versão publicada usa o schema antigo e moveria os arquivos novos para `error/`. Se acontecer, reenvie-os a partir de `files/`.

### Decisões deste plano

| Decisão | Escolha |
|---|---|
| Dataset bruto | `gestao_manutencao_industrial` (novo; é o padrão do código) |
| Dataset de staging e intermediate | `manutencao_staging`, com views |
| Dataset de marts | `manutencao_marts`, com tabelas |
| Dataset `staging` antigo | Não é alterado. Apagá-lo é opcional e fica fora do plano |
| Pacotes do dbt | Nenhum; bastam os testes nativos e testes em SQL |

O SQL abaixo ainda não foi executado. A verificação de cada passo é o que confirma que ele funciona.

## Pré-requisitos

- [ ] Trabalhar na branch `feature/develop`, com o PowerShell aberto na raiz do repositório.
- [ ] Ter o `gcloud` autenticado com acesso ao projeto `manutencaobr`.
- [ ] Instalar as dependências de teste:
  ```powershell
  .venv\Scripts\python -m pip install -r ingestion/requirements.txt pytest pyyaml
  ```
- [x] Verificar o deploy contínuo: está ativo, a cada push na `main` (ver Passo 3).

Os commits sugeridos são um por fase: ingestão, staging, intermediate e dimensional, marts e documentação.

---

## Fase 1: Ingestão

### Passo 1: Atualizar o schema (concluído)

**Arquivo(s):** `ingestion/schemas.py`

**O que fazer:**
1. Em `EQUIPAMENTOS`, acrescentar ao final:
   ```python
   SchemaField("custo_hora_parada", "FLOAT64", "REQUIRED"),
   ```
2. Em `TECNICOS`, acrescentar ao final:
   ```python
   SchemaField("custo_hora", "FLOAT64", "REQUIRED"),
   ```
3. Substituir `ORDENS_SERVICO` e criar `PARADAS_EQUIPAMENTO`:
   ```python
   ORDENS_SERVICO = (
       SchemaField("id", "INT64", "REQUIRED"),
       SchemaField("equipamento_id", "INT64", "REQUIRED"),
       SchemaField("tecnico_id", "INT64", "REQUIRED"),
       SchemaField("tipo_manutencao", "STRING", "REQUIRED"),
       SchemaField("prioridade", "STRING", "REQUIRED"),
       SchemaField("status", "STRING", "REQUIRED"),
       SchemaField("data_abertura", "DATE", "REQUIRED"),
       SchemaField("prazo_dias", "INT64", "REQUIRED"),
       SchemaField("dias_ate_conclusao", "INT64", "REQUIRED"),
       SchemaField("horas_trabalhadas", "FLOAT64", "REQUIRED"),
       SchemaField("custo_material", "FLOAT64", "NULLABLE"),
       SchemaField("descricao_servico", "STRING", "NULLABLE"),
   )

   PARADAS_EQUIPAMENTO = (
       SchemaField("id", "INT64", "REQUIRED"),
       SchemaField("ordem_servico_id", "INT64", "REQUIRED"),
       SchemaField("causa_parada", "STRING", "REQUIRED"),
       SchemaField("duracao_horas", "FLOAT64", "REQUIRED"),
   )
   ```
4. Em `TABLES`, acrescentar `"paradas_equipamento": PARADAS_EQUIPAMENTO`.

**Como verificar:** antes da mudança, `test_schema_matches_yaml` falha; depois, todos os testes passam:
```powershell
.venv\Scripts\python -m pytest tests -q
```

### Passo 2: Particionar as tabelas brutas por hora de ingestão (concluído)

**Arquivo(s):** `tests/test_main.py`, `ingestion/main.py`

**O que fazer:**
1. Escrever primeiro o teste, no fim de `tests/test_main.py`:
   ```python
   def test_raw_tables_are_partitioned_by_ingestion_hour():
       bq = MagicMock()
       main.ensure_dataset_and_tables(bq, f"p.{DOMAIN}", "US", TABLES)
       created = {c.args[0].table_id: c.args[0] for c in bq.create_table.call_args_list}
       for name in TABLES:
           assert created[name].time_partitioning.type_ == "HOUR"
           assert created[name].time_partitioning.field is None
   ```
2. Em `ensure_dataset_and_tables`, trocar o laço de criação por:
   ```python
   for name, schema in tables.items():
       table = bigquery.Table(f"{dataset_id}.{name}", schema=schema)
       # Sem field: partição pela hora da carga (_PARTITIONTIME), usada para deduplicar no dbt.
       table.time_partitioning = bigquery.TimePartitioning(type_=bigquery.TimePartitioningType.HOUR)
       bq.create_table(table, exists_ok=True)
   ```

**Como verificar:** o teste novo falha antes da mudança em `main.py` e passa depois. Rodar todos os testes.

### Passo 3: Publicar a ingestão

**Arquivo(s):** nenhum; altera o serviço `ingestao-manutencaobr`

O serviço tem deploy contínuo: um gatilho do Cloud Build publica a pasta `ingestion/` a cada push na `main`. As variáveis do serviço são mantidas. Um push em `feature/develop` não publica nada.

**O que fazer, nesta ordem:**
1. Configurar o serviço uma única vez (feito em 2026-12-29):
   ```powershell
   gcloud run services update ingestao-manutencaobr --project manutencaobr --region us-central1 --update-env-vars BQ_DATASET=gestao_manutencao_industrial --concurrency 1 --timeout 900 --invoker-iam-check
   ```
   - `BQ_DATASET` aponta para o novo dataset bruto.
   - `--concurrency 1` evita que duas execuções processem os mesmos arquivos. O máximo de uma instância já está configurado.
   - `--invoker-iam-check` exige autenticação para chamar o serviço.
2. Fazer commit dos Passos 1 e 2 em `feature/develop`, enviar ao GitHub e abrir um pull request para a `main`.
3. Fazer o merge. O Cloud Build publica a nova versão.

**Como verificar:**
1. O build do commit do merge termina com `SUCCESS`:
   ```powershell
   gcloud builds list --project manutencaobr --limit 3
   ```
2. A imagem do serviço termina com o hash desse commit, e `BQ_DATASET` está atualizado:
   ```powershell
   gcloud run services describe ingestao-manutencaobr --project manutencaobr --region us-central1 --format="yaml(spec.template.spec.containers[0].image,spec.template.spec.containers[0].env)"
   ```
3. Uma chamada sem token é recusada com erro 403. Fazer este teste só depois de confirmar os dois itens acima:
   ```powershell
   $url = gcloud run services describe ingestao-manutencaobr --project manutencaobr --region us-central1 --format="value(status.url)"
   Invoke-WebRequest -UseBasicParsing -Method Post -Uri $url
   ```

### Passo 4: Carregar os dados

**Arquivo(s):** nenhum; cria o dataset `gestao_manutencao_industrial`

**O que fazer:**
1. Confirmar que os arquivos do bucket são os de `files/`, comparando os hashes MD5:
   ```powershell
   gcloud storage hash files/*.json
   gcloud storage hash "gs://manutencaobr-landing-dev/raw/gestao_manutencao_industrial/**"
   ```
2. Chamar o serviço:
   ```powershell
   $url = gcloud run services describe ingestao-manutencaobr --project manutencaobr --region us-central1 --format="value(status.url)"
   $token = gcloud auth print-identity-token
   Invoke-RestMethod -Method Post -Uri $url -Headers @{Authorization="Bearer $token"} -TimeoutSec 900
   ```

**Como verificar:** a resposta traz `success = 4` e `errors = 0`. Os logs devem mostrar 100, 20, 5.000 e 1.500 linhas (critério de aceite 1):
```powershell
bq --project_id=manutencaobr query --nouse_legacy_sql "select status, table_name, rows_loaded, error_message from gestao_manutencao_industrial.ingestion_logs order by started_at desc limit 4"
```
Se houver erro de permissão ao criar o dataset, conceder `roles/bigquery.user` à conta de serviço.

---

## Fase 2: Staging

### Passo 5: Configurar o projeto dbt

**Arquivo(s):** `manutencaobr/dbt_project.yml`, `manutencaobr/macros/generate_schema_name.sql`, `manutencaobr/macros/ultima_versao.sql`; remover `manutencaobr/models/example/`

**O que fazer:**
1. Remover os três arquivos de `models/example/`.
2. Em `dbt_project.yml`, trocar o bloco `models:` e os comentários acima dele por:
   ```yaml
   vars:
     periodo_inicio: '2024-12-28'
     periodo_fim: '2026-11-29'
     data_referencia: '2026-12-29'

   models:
     manutencaobr:
       staging:
         +materialized: view
         +schema: manutencao_staging
       intermediate:
         +materialized: view
         +schema: manutencao_staging
       marts:
         +materialized: table
         +schema: manutencao_marts
   ```
3. Criar `macros/generate_schema_name.sql`. Sem ele, o dbt criaria `staging_manutencao_marts`:
   ```sql
   {% macro generate_schema_name(custom_schema_name, node) -%}
       {{ (custom_schema_name or target.schema) | trim }}
   {%- endmacro %}
   ```
4. Criar `macros/ultima_versao.sql`:
   ```sql
   {# Mantém uma linha por id: a da carga mais recente. O JSON só desempata de forma estável. #}
   {% macro ultima_versao(alias) -%}
       qualify row_number() over (
           partition by {{ alias }}.id
           order by {{ alias }}._PARTITIONTIME desc, to_json_string({{ alias }})
       ) = 1
   {%- endmacro %}
   ```

**Como verificar:** dentro de `manutencaobr/`, a conexão e o projeto são validados sem erro:
```powershell
..\.venv\Scripts\dbt debug
..\.venv\Scripts\dbt parse
```

### Passo 6: Criar fontes e modelos de staging

**Arquivo(s):** em `manutencaobr/models/staging/`: `_sources.yml`, `stg_equipamentos.sql`, `stg_tecnicos.sql`, `stg_ordens_servico.sql`, `stg_paradas_equipamento.sql`

**O que fazer:**

`_sources.yml`:
```yaml
version: 2
sources:
  - name: bruto
    schema: gestao_manutencao_industrial
    description: Dados sintéticos carregados pelo Cloud Run, em modo append.
    tables:
      - name: equipamentos
      - name: tecnicos
      - name: ordens_servico
      - name: paradas_equipamento
```

`stg_equipamentos.sql`:
```sql
select
    t.id as equipamento_id,
    trim(t.nome) as nome,
    trim(t.tag) as tag,
    trim(t.setor) as setor,
    trim(t.criticidade) as criticidade,
    t.data_aquisicao,
    cast(t.custo_hora_parada as numeric) as custo_hora_parada
from {{ source('bruto', 'equipamentos') }} as t
{{ ultima_versao('t') }}
```

`stg_tecnicos.sql` (sem e-mail e telefone, conforme T5):
```sql
select
    t.id as tecnico_id,
    trim(t.nome) as nome,
    trim(t.especialidade) as especialidade,
    trim(t.nivel_experiencia) as nivel_experiencia,
    cast(t.custo_hora as numeric) as custo_hora
from {{ source('bruto', 'tecnicos') }} as t
{{ ultima_versao('t') }}
```

`stg_ordens_servico.sql`:
```sql
select
    t.id as ordem_servico_id,
    t.equipamento_id,
    t.tecnico_id,
    trim(t.tipo_manutencao) as tipo_manutencao,
    trim(t.prioridade) as prioridade,
    trim(t.status) as status,
    t.data_abertura,
    t.prazo_dias,
    t.dias_ate_conclusao,
    cast(t.horas_trabalhadas as numeric) as horas_trabalhadas,
    cast(t.custo_material as numeric) as custo_material,
    t.descricao_servico
from {{ source('bruto', 'ordens_servico') }} as t
{{ ultima_versao('t') }}
```

`stg_paradas_equipamento.sql`:
```sql
select
    t.id as parada_id,
    t.ordem_servico_id,
    trim(t.causa_parada) as causa_parada,
    cast(t.duracao_horas as numeric) as duracao_horas
from {{ source('bruto', 'paradas_equipamento') }} as t
{{ ultima_versao('t') }}
```

**Como verificar:** `..\.venv\Scripts\dbt run --select staging` cria quatro views em `manutencao_staging`.

### Passo 7: Testar o staging

**Arquivo(s):** `manutencaobr/models/staging/_staging.yml`, `manutencaobr/tests/assert_duracao_positiva.sql`

**O que fazer:** descrever os quatro modelos no YAML e aplicar estes testes:

| Modelo | Coluna | Testes |
|---|---|---|
| Todos | Chave primária | `unique`, `not_null` |
| `stg_equipamentos` | `setor` | `accepted_values`: Produção, Almoxarifado, Escritório Central, Oficina, Logística, TI |
| `stg_equipamentos` | `criticidade` | `accepted_values`: Baixa, Média, Alta, Crítica |
| `stg_ordens_servico` | `equipamento_id`, `tecnico_id` | `not_null`, `relationships` |
| `stg_ordens_servico` | `status` | `accepted_values`: Concluída, Em Execução, Em Aberto, Aguardando Peças, Cancelada |
| `stg_ordens_servico` | `tipo_manutencao` | `accepted_values`: Preventiva, Corretiva, Preditiva, Emergencial |
| `stg_ordens_servico` | `prioridade` | `accepted_values`: Baixa, Média, Alta, Urgente |
| `stg_paradas_equipamento` | `ordem_servico_id` | `not_null`, `relationships` |

Formato a seguir, com os parâmetros dentro de `arguments`:
```yaml
version: 2
models:
  - name: stg_ordens_servico
    description: Uma linha por ordem de serviço, na versão da carga mais recente.
    columns:
      - name: ordem_servico_id
        data_tests: [unique, not_null]
      - name: equipamento_id
        data_tests:
          - not_null
          - relationships:
              arguments:
                to: ref('stg_equipamentos')
                field: equipamento_id
      - name: prioridade
        data_tests:
          - accepted_values:
              arguments:
                values: ['Baixa', 'Média', 'Alta', 'Urgente']
```

`assert_duracao_positiva.sql`:
```sql
select * from {{ ref('stg_paradas_equipamento') }} where duracao_horas <= 0
```

**Como verificar:** `..\.venv\Scripts\dbt build --select staging` termina sem falhas.

---

## Fase 3: Intermediate e dimensional

### Passo 8: Centralizar as regras de negócio

**Arquivo(s):** em `manutencaobr/models/intermediate/`: `int_ordens_servico.sql`, `int_paradas.sql`, `_intermediate.yml`

**O que fazer:**

`int_ordens_servico.sql`:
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
)

select
    o.* except (dias_ate_conclusao),
    date_add(o.data_abertura, interval o.prazo_dias day) as data_limite,
    -- R5: só vale para ordens concluídas
    if(o.eh_concluida, o.dias_ate_conclusao, null) as dias_ate_conclusao,
    if(o.eh_concluida, date_add(o.data_abertura, interval o.dias_ate_conclusao day), null) as data_conclusao,
    if(o.eh_concluida, o.dias_ate_conclusao <= o.prazo_dias, null) as concluida_no_prazo,
    if(o.eh_concluida, coalesce(o.custo_material, 0), 0) as custo_material_realizado,
    if(o.eh_concluida, o.horas_trabalhadas * t.custo_hora, 0) as custo_mao_obra,
    o.eh_concluida and o.custo_material is null as sem_custo_material
from ordens as o
left join {{ ref('stg_tecnicos') }} as t using (tecnico_id)
```

`int_paradas.sql`:
```sql
select
    p.parada_id,
    p.ordem_servico_id,
    o.equipamento_id,
    o.data_abertura as data_parada,
    p.causa_parada,
    p.duracao_horas,
    not o.eh_cancelada as eh_valida_kpi,
    o.eh_falha,
    p.duracao_horas * e.custo_hora_parada as custo_parada
from {{ ref('stg_paradas_equipamento') }} as p
left join {{ ref('int_ordens_servico') }} as o using (ordem_servico_id)
left join {{ ref('stg_equipamentos') }} as e on e.equipamento_id = o.equipamento_id
```

`_intermediate.yml`: descrição dos dois modelos e testes `unique` e `not_null` em `ordem_servico_id` e `parada_id`, respectivamente. Acrescentar `not_null` em `custo_mao_obra` e `custo_parada`, que acusa técnico ou equipamento sem correspondência.

**Como verificar:** depois de `..\.venv\Scripts\dbt build --select intermediate`, a consulta retorna `1195 | 18403.07 | 620`:
```powershell
bq --project_id=manutencaobr query --nouse_legacy_sql "select countif(eh_valida_kpi) paradas, sum(if(eh_valida_kpi, duracao_horas, 0)) horas, countif(eh_valida_kpi and eh_falha) falhas from manutencao_staging.int_paradas"
```

### Passo 9: Criar as dimensões

**Arquivo(s):** em `manutencaobr/models/marts/dimensional/`: `dim_equipamento.sql`, `dim_tecnico.sql`, `dim_data.sql`

**O que fazer:**

`dim_equipamento.sql`:
```sql
select equipamento_id, nome, tag, setor, criticidade, data_aquisicao, custo_hora_parada
from {{ ref('stg_equipamentos') }}
```

`dim_tecnico.sql`:
```sql
select tecnico_id, nome, especialidade, nivel_experiencia, custo_hora
from {{ ref('stg_tecnicos') }}
```

`dim_data.sql`:
```sql
select
    data,
    extract(year from data) as ano,
    extract(month from data) as mes_numero,
    date_trunc(data, month) as mes,
    data <= date '{{ var("periodo_fim") }}' as dentro_periodo_kpi,
    -- operação 24x7; dias fora do período não contam horas
    if(data <= date '{{ var("periodo_fim") }}', 24, 0) as horas_periodo
from unnest(generate_date_array(
    date '{{ var("periodo_inicio") }}',
    date '{{ var("data_referencia") }}'
)) as data
```

**Como verificar:** depois de `..\.venv\Scripts\dbt run --select marts.dimensional`, a soma de `horas_periodo` em `manutencao_marts.dim_data` é 16.848. As dimensões têm 100 equipamentos e 20 técnicos.

### Passo 10: Criar as tabelas fato

**Arquivo(s):** em `manutencaobr/models/marts/dimensional/`: `fct_ordens_servico.sql`, `fct_paradas.sql`, `_dimensional.yml`

**O que fazer:**

`fct_ordens_servico.sql`:
```sql
select
    ordem_servico_id, equipamento_id, tecnico_id,
    tipo_manutencao, prioridade, status,
    data_abertura, data_limite, data_conclusao,
    prazo_dias, dias_ate_conclusao, horas_trabalhadas,
    custo_material_realizado, custo_mao_obra,
    eh_cancelada, eh_concluida, eh_pendente, eh_falha, eh_preventiva,
    concluida_no_prazo, sem_custo_material
from {{ ref('int_ordens_servico') }}
```

`fct_paradas.sql`:
```sql
select
    parada_id, ordem_servico_id, equipamento_id, data_parada,
    causa_parada, duracao_horas, custo_parada, eh_valida_kpi, eh_falha
from {{ ref('int_paradas') }}
```

`_dimensional.yml`: descrição dos cinco modelos e de todas as colunas, com estes testes:
- `unique` e `not_null` em `equipamento_id` (na dimensão), `tecnico_id` (na dimensão), `data`, `ordem_servico_id` (em `fct_ordens_servico`) e `parada_id`.
- `relationships` das fatos para as dimensões: `equipamento_id`, `tecnico_id`, `data_abertura`, `data_conclusao` e `data_parada` (as datas apontam para `dim_data.data`).
- `relationships` de `fct_paradas.ordem_servico_id` para `fct_ordens_servico`.

**Como verificar:** `..\.venv\Scripts\dbt build --select marts.dimensional` termina sem falhas, com 5.000 ordens e 1.500 paradas nas fatos.

---

## Fase 4: Marts de KPI

### Passo 11: Criar os marts dos stakeholders

**Arquivo(s):** em `manutencaobr/models/marts/stakeholders/`: `mart_disponibilidade_mensal.sql`, `mart_custos_mensal.sql`

**O que fazer:**

`mart_disponibilidade_mensal.sql`:
```sql
with meses as (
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
    group by 1, 2
),

base as (
    -- todos os equipamentos em todos os meses, inclusive sem parada
    select
        e.equipamento_id, e.nome, e.tag, e.setor, e.criticidade,
        m.mes, m.horas_periodo,
        coalesce(p.qtd_paradas, 0) as qtd_paradas,
        coalesce(p.horas_paradas, 0) as horas_paradas,
        coalesce(p.qtd_falhas, 0) as qtd_falhas,
        coalesce(p.horas_paradas_falha, 0) as horas_paradas_falha,
        coalesce(p.custo_parada, 0) as custo_parada
    from {{ ref('dim_equipamento') }} as e
    cross join meses as m
    left join paradas as p on p.equipamento_id = e.equipamento_id and p.mes = m.mes
)

select
    concat(cast(equipamento_id as string), '-', format_date('%Y%m', mes)) as equipamento_mes_id,
    *,
    safe_divide(horas_periodo - horas_paradas, horas_periodo) as disponibilidade,
    safe_divide(horas_paradas_falha, qtd_falhas) as mttr_horas,
    safe_divide(horas_periodo - horas_paradas_falha, qtd_falhas) as mtbf_horas
from base
```

`mart_custos_mensal.sql`:
```sql
with grade as (
    select s.setor, m.mes
    from (select distinct setor from {{ ref('dim_equipamento') }}) as s
    cross join (select distinct mes from {{ ref('dim_data') }}) as m
),

concluidas as (
    select
        e.setor,
        date_trunc(o.data_conclusao, month) as mes,
        count(*) as qtd_concluidas,
        countif(o.concluida_no_prazo) as qtd_no_prazo,
        countif(o.sem_custo_material) as qtd_sem_custo_material,
        sum(o.custo_material_realizado) as custo_material,
        sum(o.custo_mao_obra) as custo_mao_obra
    from {{ ref('fct_ordens_servico') }} as o
    inner join {{ ref('dim_equipamento') }} as e using (equipamento_id)
    where o.eh_concluida
    group by 1, 2
),

abertas as (
    select
        e.setor,
        date_trunc(o.data_abertura, month) as mes,
        count(*) as qtd_ordens,
        countif(o.eh_preventiva) as qtd_preventivas
    from {{ ref('fct_ordens_servico') }} as o
    inner join {{ ref('dim_equipamento') }} as e using (equipamento_id)
    where not o.eh_cancelada
    group by 1, 2
),

paradas as (
    select setor, mes, sum(custo_parada) as custo_parada
    from {{ ref('mart_disponibilidade_mensal') }}
    group by 1, 2
),

base as (
    select
        setor,
        mes,
        coalesce(c.qtd_concluidas, 0) as qtd_concluidas,
        coalesce(c.qtd_no_prazo, 0) as qtd_no_prazo,
        coalesce(c.qtd_sem_custo_material, 0) as qtd_sem_custo_material,
        coalesce(c.custo_material, 0) as custo_material,
        coalesce(c.custo_mao_obra, 0) as custo_mao_obra,
        coalesce(p.custo_parada, 0) as custo_parada,
        coalesce(a.qtd_ordens, 0) as qtd_ordens,
        coalesce(a.qtd_preventivas, 0) as qtd_preventivas
    from grade
    left join concluidas as c using (setor, mes)
    left join abertas as a using (setor, mes)
    left join paradas as p using (setor, mes)
)

select
    concat(setor, '-', format_date('%Y%m', mes)) as setor_mes_id,
    *,
    custo_material + custo_mao_obra as custo_manutencao,
    safe_divide(qtd_no_prazo, qtd_concluidas) as taxa_no_prazo,
    safe_divide(qtd_preventivas, qtd_ordens) as proporcao_preventivas
from base
```

**Como verificar:** depois de `..\.venv\Scripts\dbt run --select marts.stakeholders`, `mart_disponibilidade_mensal` tem 2.400 linhas (100 equipamentos × 24 meses), e `mart_custos_mensal` tem 150 (6 setores × 25 meses).

### Passo 12: Criar os marts do time técnico

**Arquivo(s):** em `manutencaobr/models/marts/tecnico/`: `mart_backlog.sql`, `mart_desempenho_tecnicos.sql`

**O que fazer:**

`mart_backlog.sql`:
```sql
select
    o.ordem_servico_id, o.status, o.prioridade, o.tipo_manutencao,
    o.data_abertura, o.data_limite,
    date_diff(date '{{ var("data_referencia") }}', o.data_abertura, day) as idade_dias,
    greatest(date_diff(date '{{ var("data_referencia") }}', o.data_limite, day), 0) as dias_atraso,
    e.equipamento_id, e.nome as equipamento, e.tag, e.setor, e.criticidade,
    t.tecnico_id, t.nome as tecnico, t.especialidade
from {{ ref('fct_ordens_servico') }} as o
inner join {{ ref('dim_equipamento') }} as e on e.equipamento_id = o.equipamento_id
inner join {{ ref('dim_tecnico') }} as t on t.tecnico_id = o.tecnico_id
where o.eh_pendente
```

`mart_desempenho_tecnicos.sql`:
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
    group by 1, 2
)

select
    concat(cast(m.tecnico_id as string), '-', format_date('%Y%m', m.mes)) as tecnico_mes_id,
    m.tecnico_id, t.nome as tecnico, t.especialidade, t.nivel_experiencia,
    m.mes, m.qtd_concluidas, m.qtd_no_prazo, m.horas_trabalhadas,
    safe_divide(m.qtd_no_prazo, m.qtd_concluidas) as taxa_no_prazo
from mensal as m
inner join {{ ref('dim_tecnico') }} as t on t.tecnico_id = m.tecnico_id
```

**Como verificar:** depois de `..\.venv\Scripts\dbt run --select marts.tecnico`, `mart_backlog` tem 2.992 linhas, e a soma de `qtd_concluidas` em `mart_desempenho_tecnicos` é 997.

### Passo 13: Testar os marts e conferir os KPIs

**Arquivo(s):** `manutencaobr/models/marts/_marts.yml`, `manutencaobr/tests/assert_disponibilidade_valida.sql`, `manutencaobr/tests/assert_kpis_referencia.sql`

**O que fazer:**

1. Em `_marts.yml`, descrever os quatro marts e todas as colunas, usando as definições da seção 6 do PRD. Aplicar `unique` e `not_null` em `equipamento_mes_id`, `setor_mes_id`, `ordem_servico_id` (em `mart_backlog`) e `tecnico_mes_id`. As descrições devem avisar que os dados são sintéticos e que o backlog é artificialmente alto (R1).

2. `assert_disponibilidade_valida.sql`:
   ```sql
   select * from {{ ref('mart_disponibilidade_mensal') }}
   where disponibilidade is null or disponibilidade not between 0 and 1
   ```

3. `assert_kpis_referencia.sql`:
   ```sql
   -- Valores da seção 9 do PRD. Recalcular se o dataset for gerado de novo.
   with disponibilidade as (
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

   comparacao as (
       select 'paradas' as kpi, cast(paradas as float64) as obtido, 1195.0 as esperado, 0.0 as tolerancia from disponibilidade
       union all select 'horas paradas', cast(horas as float64), 18403.07, 0.01 from disponibilidade
       union all select 'falhas', cast(falhas as float64), 620.0, 0.0 from disponibilidade
       union all select 'disponibilidade', cast(disponibilidade as float64), 98.91, 0.01 from disponibilidade
       union all select 'mttr', cast(mttr as float64), 16.19, 0.01 from disponibilidade
       union all select 'mtbf', cast(mtbf as float64), 2701.2, 0.1 from disponibilidade
       union all select 'custo parada (disponibilidade)', cast(custo_parada as float64), 31968772.44, 0.01 from disponibilidade
       union all select 'custo parada (custos)', cast(custo_parada as float64), 31968772.44, 0.01 from custos
       union all select 'concluidas', cast(concluidas as float64), 997.0, 0.0 from custos
       union all select 'no prazo', cast(no_prazo as float64), 523.0, 0.0 from custos
       union all select 'sem custo de material', cast(sem_material as float64), 96.0, 0.0 from custos
       union all select 'custo de material', cast(material as float64), 4173062.67, 0.01 from custos
       union all select 'custo de mao de obra', cast(mao_obra as float64), 345362.28, 0.01 from custos
       union all select 'ordens nao canceladas', cast(ordens as float64), 3989.0, 0.0 from custos
       union all select 'preventivas', cast(preventivas as float64), 937.0, 0.0 from custos
       union all select 'concluidas (tecnicos)', cast(concluidas as float64), 997.0, 0.0 from tecnicos
       union all select 'no prazo (tecnicos)', cast(no_prazo as float64), 523.0, 0.0 from tecnicos
       union all select 'backlog', cast(count(*) as float64), 2992.0, 0.0 from {{ ref('mart_backlog') }}
   )

   select * from comparacao
   where obtido is null or abs(obtido - esperado) > tolerancia
   ```

**Como verificar:** `..\.venv\Scripts\dbt build` termina sem falhas (critérios 2 e 4). Se o teste de referência falhar, `dbt test --select assert_kpis_referencia --store-failures` grava os KPIs divergentes em uma tabela.

### Passo 14: Provar que o reenvio não altera os KPIs

**Arquivo(s):** nenhum; altera o bucket e as tabelas brutas

**O que fazer:**
1. Reenviar os arquivos:
   ```powershell
   foreach ($t in 'equipamentos','tecnicos','ordens_servico','paradas_equipamento') {
     gcloud storage cp "files/$t.json" "gs://manutencaobr-landing-dev/raw/gestao_manutencao_industrial/$t/$t.json"
   }
   ```
2. Chamar o serviço como no Passo 4.
3. Rodar `..\.venv\Scripts\dbt build` de novo, dentro de `manutencaobr/`.

**Como verificar:** a tabela bruta `ordens_servico` passa a ter 10.000 linhas, `stg_ordens_servico` continua com 5.000, e o `dbt build` termina sem falhas (critério 3).

---

## Fase 5: Documentação

### Passo 15: Atualizar o README

**Arquivo(s):** `README.md`, `manutencaobr/README.md`

**O que fazer:**
1. No `README.md`:
   - Abrir com um resumo do projeto, o diagrama da arquitetura, o aviso de dados sintéticos e o link para o PRD.
   - Trocar o nome do serviço `ingestao-manutencao` por `ingestao-manutencaobr` nos comandos de deploy e execução.
   - Explicar que o deploy é feito pelo Cloud Build a cada push na `main`.
   - Explicar que as tabelas brutas são particionadas por hora de ingestão e que correções do mesmo registro devem ir em horas diferentes.
   - Acrescentar a seção "Transformação (dbt)", com `dbt debug`, `dbt build`, os três datasets e este exemplo de `~/.dbt/profiles.yml`:
     ```yaml
     manutencaobr:
       target: dev
       outputs:
         dev:
           type: bigquery
           method: oauth
           project: seu-projeto
           dataset: manutencao_staging
           location: US
           threads: 8
     ```
   - Listar os KPIs, com suas definições e limitações.
2. Substituir o texto padrão de `manutencaobr/README.md` por uma descrição das camadas e um link para o README principal.

**Como verificar:** seguir o README do início ao fim, em um terminal novo, sem consultar este plano. Nenhum arquivo versionado pode conter credenciais.

### Passo 16: Gerar a documentação do dbt

**Arquivo(s):** nenhum; a saída vai para `manutencaobr/target/`, que não é versionada

**O que fazer:** dentro de `manutencaobr/`:
```powershell
..\.venv\Scripts\dbt docs generate
..\.venv\Scripts\dbt docs serve
```

**Como verificar:** o grafo de linhagem vai das quatro fontes aos quatro marts, e todos os modelos têm descrição (Q5).

---

## Rastreabilidade

| Requisitos do PRD | Passos |
|---|---|
| I1 a I4 | 1 a 4 |
| T1, T3, T4, T5 | 5, 6 e 9 |
| T2 | 8 |
| Q1 a Q4 | 7, 8, 10 e 13 |
| Q5 e Q6 | 7, 8, 10, 13, 15 e 16 |
| Critérios de aceite 1 a 4 | 4, 13 e 14 |
