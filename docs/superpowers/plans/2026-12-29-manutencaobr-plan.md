# Plano: ManutencaoBR, da ingestão aos marts

**Spec:** [prd.md](../../../prd.md)
**Data:** 2026-12-29

## Visão geral

Atualizar a ingestão para o novo dataset, carregar as quatro tabelas no BigQuery e construir o projeto dbt em três camadas: staging, intermediate e marts. No fim, um teste automático confere os KPIs com os valores de referência do PRD.

### Situação encontrada na nuvem antes da carga (2026-12-29)

| Item | Estado |
|---|---|
| Projeto e bucket | `manutencaobr` e `manutencaobr-landing-dev` (US) |
| Serviço no Cloud Run | `ingestao-manutencaobr`, em `us-central1` (o README cita outro nome) |
| Dataset `staging` | Contém dados brutos antigos: 50 equipamentos, 20 técnicos e 5.000 ordens |
| Pasta `raw/` do bucket | Já contém os quatro arquivos novos |

### Decisões deste plano

| Decisão | Escolha |
|---|---|
| Dataset `staging` | Tabelas carregadas pelo Cloud Run (variável `BQ_DATASET`) e as views `stg_*` do dbt |
| Dataset `intermediate` | Views com as regras de negócio |
| Dataset `marts` | Tabelas do modelo dimensional e dos KPIs |
| Dados antigos do `staging` | Removidos em 2026-12-29 |
| Pacotes do dbt | Nenhum; bastam os testes nativos e testes em SQL |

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

### Passo 2: Particionar as tabelas carregadas por hora de ingestão (concluído)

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

### Passo 3: Publicar a ingestão (concluído)

**Arquivo(s):** nenhum; altera o serviço `ingestao-manutencaobr`

O serviço tem deploy contínuo: um gatilho do Cloud Build publica a pasta `ingestion/` a cada push na `main`. As variáveis do serviço são mantidas. Um push em `feature/develop` não publica nada.

**O que fazer, nesta ordem:**
1. Configurar o serviço uma única vez (feito em 2026-12-29):
   ```powershell
   gcloud run services update ingestao-manutencaobr --project manutencaobr --region us-central1 --update-env-vars BQ_DATASET=staging --concurrency 1 --timeout 900 --invoker-iam-check
   ```
   - `BQ_DATASET` define o dataset onde os arquivos são carregados.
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

### Passo 4: Carregar os dados (concluído)

**Arquivo(s):** nenhum; cria as tabelas no dataset `staging`

**O que fazer:**
1. Confirmar que os arquivos do bucket têm os mesmos dados de `files/` (feito em 2026-12-29: conteúdo idêntico). O MD5 não serve para comparar, porque as quebras de linha são diferentes no Windows e no bucket.
2. Chamar o serviço:
   ```powershell
   $url = gcloud run services describe ingestao-manutencaobr --project manutencaobr --region us-central1 --format="value(status.url)"
   $token = gcloud auth print-identity-token
   Invoke-RestMethod -Method Post -Uri $url -Headers @{Authorization="Bearer $token"} -TimeoutSec 900
   ```

**Como verificar:** a resposta traz `success = 4` e `errors = 0`. Os logs devem mostrar 100, 20, 5.000 e 1.500 linhas (critério de aceite 1):
```powershell
bq --project_id=manutencaobr query --nouse_legacy_sql "select status, table_name, rows_loaded, error_message from staging.ingestion_logs order by started_at desc limit 4"
```
Se houver erro de permissão ao criar o dataset, conceder `roles/bigquery.user` à conta de serviço.

---

## Fases 2, 3 e 4: Transformação em dbt

### Passos 5 a 13: Construir o projeto dbt (concluído)

**Arquivo(s):** detalhados no [plano das transformações em dbt](2026-12-29-dbt-transformacoes-plan.md)

**O que fazer:** executar os 10 passos daquele plano, que cobrem staging, intermediate, modelo dimensional, marts.

**Como verificar:** `dbt build` termina sem erros, e o teste `assert_kpis_referencia` confirma os valores do PRD (critérios 2 e 4).

### Passo 14: Provar que o reenvio não altera os KPIs (concluído)

**Arquivo(s):** nenhum; altera o bucket e as tabelas carregadas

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

### Passo 15: Atualizar o README (escrito; falta executar do zero em um projeto novo)

**Arquivo(s):** `README.md`, `manutencaobr/README.md`

**O que fazer:**
1. No `README.md`:
   - Abrir com um resumo do projeto, o diagrama da arquitetura, o aviso de dados sintéticos e o link para o PRD.
   - Trocar o nome do serviço `ingestao-manutencao` por `ingestao-manutencaobr` nos comandos de deploy e execução.
   - Explicar que o deploy é feito pelo Cloud Build a cada push na `main`.
   - Explicar que as tabelas carregadas são particionadas por hora de ingestão e que correções do mesmo registro devem ir em horas diferentes.
   - Acrescentar a seção "Transformação (dbt)", com `dbt debug`, `dbt build`, os três datasets e um exemplo de `profiles.yml` com `type: bigquery`, `method: oauth`, `project: seu-projeto`, `dataset: staging`, `location: US` e `threads: 8`.
   - Listar os KPIs, com suas definições e limitações.
2. Substituir o texto padrão de `manutencaobr/README.md` por uma descrição das camadas e um link para o README principal.

**Como verificar:** seguir o README do início ao fim, em um terminal novo, sem consultar este plano. Nenhum arquivo versionado pode conter credenciais.

### Passo 16: Gerar a documentação do dbt (concluído)

**Arquivo(s):** nenhum; a saída vai para `manutencaobr/target/`, que não é versionada

**O que fazer:** dentro de `manutencaobr/`:
```powershell
..\.venv\Scripts\dbt docs generate
..\.venv\Scripts\dbt docs serve
```

**Como verificar:** o grafo de linhagem vai das quatro fontes aos quatro marts, e todos os modelos têm descrição (Q5).

---

## Rastreabilidade

| Requisitos do PRD | Onde |
|---|---|
| I1 a I4 e critério de aceite 1 | Passos 1 a 4 |
| T1 a T5, Q1 a Q5 e critérios 2 e 4 | Plano das transformações em dbt |
| Critério de aceite 3 | Passo 14 |
| Q6 | Passo 15 |
