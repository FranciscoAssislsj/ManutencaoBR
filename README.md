# ManutencaoBR

Pipeline de dados de manutenção industrial e facilities no Google Cloud. Ele leva arquivos JSON até o BigQuery e os transforma, com dbt, em indicadores sobre parada de equipamentos, custos e ordens de serviço.

> Projeto de portfólio para estudo de engenharia de dados. **Todos os dados são sintéticos**: os indicadores demonstram o cálculo e não descrevem uma operação real.

## Arquitetura

```mermaid
flowchart LR
    gcs[("GCS<br/>raw/")] --> run["Cloud Run<br/>ingestão"]
    run --> stg
    run -.->|arquivos lidos| arq[("GCS<br/>processed/ e error/")]
    subgraph BigQuery
        stg["staging<br/>tabelas carregadas e stg_*"] -->|dbt| int["intermediate<br/>regras de negócio"]
        int -->|dbt| marts["marts<br/>modelo dimensional e KPIs"]
    end
```

| Dataset | Conteúdo |
|---|---|
| `staging` | Tabelas carregadas pelo Cloud Run, logs de ingestão e views `stg_*`, com a última versão de cada registro |
| `intermediate` | Views com as regras de negócio: canceladas, falhas, prazo e custos |
| `marts` | Dimensões, fatos e os marts de KPI |

**Tecnologias:** Python, Cloud Run, Cloud Build, Cloud Storage, BigQuery e dbt.

## Resultados

Valores do período de 28/12/2024 a 29/11/2026, conferidos por um teste automático a cada `dbt build`:

| KPI | Definição | Resultado |
|---|---|---|
| Disponibilidade | (horas do período − horas paradas) ÷ horas do período | 98,91% |
| MTTR | Horas paradas por falha ÷ número de falhas | 16,19 horas |
| MTBF | (horas do período − horas paradas por falha) ÷ número de falhas | 2.701,2 horas |
| Custo da parada | Horas paradas × custo por hora parada do equipamento | R$ 31.968.772,44 |
| Custo de manutenção | Material + mão de obra das ordens concluídas | R$ 4.518.424,95 |
| Conclusão no prazo | Ordens concluídas no prazo ÷ ordens concluídas | 52,5% |
| Proporção de preventivas | Ordens preventivas ÷ ordens não canceladas | 23,5% |
| Backlog | Ordens em aberto, em execução ou aguardando peças | 2.992 ordens |

### Marts por público

| Público | Mart | Responde |
|---|---|---|
| Stakeholders | `mart_disponibilidade_mensal` | Quanto cada equipamento ficou disponível e quanto custou parado, por mês |
| Stakeholders | `mart_custos_mensal` | Quanto custam a manutenção e as paradas, por setor e mês |
| Time técnico | `mart_backlog` | Quais ordens estão pendentes e há quanto tempo |
| Time técnico | `mart_desempenho_tecnicos` | Quantas ordens cada técnico concluiu, em quantas horas e quantas no prazo |

### Limitações

- A origem não informa quando a parada começou. Usa-se a data de abertura da ordem.
- A disponibilidade considera operação 24 horas por dia, 7 dias por semana.
- O backlog é artificialmente alto: só 20% das ordens geradas estão concluídas.
- As datas do período são fixas, em `manutencaobr/dbt_project.yml`, para os resultados não mudarem a cada execução.

## Decisões de projeto

- **Reenviar um arquivo não altera os KPIs.** A carga só acrescenta linhas, e o staging mantém a versão mais recente de cada `id`, pela hora de ingestão.
- **Cada regra de negócio fica em um só lugar.** Os sinais de cancelada, falha e prazo são definidos em `int_ordens_servico` e reutilizados pelos marts.
- **Os marts de KPI têm contrato.** O `dbt build` falha se uma coluna ou um tipo mudar sem que a documentação seja atualizada.
- **Sem modelos incrementais.** Com cerca de 6.600 registros, reconstruir tudo é rápido e barato.

O contexto completo está no [PRD](prd.md). A execução está no [plano geral](docs/superpowers/plans/2026-12-29-manutencaobr-plan.md) e no [plano do dbt](docs/superpowers/plans/2026-12-29-dbt-transformacoes-plan.md).

## Estrutura do repositório

| Pasta | Conteúdo |
|---|---|
| [files/](files/) | Dados sintéticos e o schema em YAML |
| [ingestion/](ingestion/) | Serviço de ingestão do Cloud Run |
| [manutencaobr/](manutencaobr/) | Projeto dbt |
| [tests/](tests/) | Testes da ingestão |

## Como executar

Você precisa de Python 3.12, do [Google Cloud CLI](https://cloud.google.com/sdk/docs/install) e de um projeto no Google Cloud com faturamento ativo. Os comandos são para bash; no Windows, use o Git Bash ou o WSL.

### 1. Preparar o ambiente

```bash
python -m venv .venv
source .venv/bin/activate        # no Git Bash: source .venv/Scripts/activate
pip install -r requirements.txt -r ingestion/requirements.txt pytest pyyaml

gcloud auth login
gcloud auth application-default login

PROJECT=seu-projeto
BUCKET=seu-bucket
REGION=us-central1
SERVICE=ingestao-manutencaobr
SA=ingestao-manutencao@$PROJECT.iam.gserviceaccount.com

gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com bigquery.googleapis.com --project $PROJECT
gcloud storage buckets create gs://$BUCKET --project $PROJECT --location US
```

### 2. Publicar a ingestão

```bash
gcloud iam service-accounts create ingestao-manutencao --project $PROJECT
gcloud projects add-iam-policy-binding $PROJECT --member "serviceAccount:$SA" --role roles/bigquery.user
gcloud storage buckets add-iam-policy-binding gs://$BUCKET --member "serviceAccount:$SA" --role roles/storage.objectUser

gcloud run deploy $SERVICE --project $PROJECT --region $REGION \
  --source ingestion \
  --service-account $SA --no-allow-unauthenticated \
  --concurrency 1 --max-instances 1 --timeout 900 \
  --set-env-vars GCP_PROJECT=$PROJECT,GCS_BUCKET=$BUCKET,BQ_DATASET=staging,BQ_LOCATION=US
```

Se o dataset já existir, dê também à conta de serviço o papel `roles/bigquery.dataEditor` nele.

Neste repositório, um gatilho do Cloud Build publica o serviço a cada push na `main`.

### 3. Carregar os dados

```bash
for t in equipamentos tecnicos ordens_servico paradas_equipamento; do
  gcloud storage cp files/$t.json gs://$BUCKET/raw/gestao_manutencao_industrial/$t/$t.json
done

URL=$(gcloud run services describe $SERVICE --project $PROJECT --region $REGION --format 'value(status.url)')
curl -X POST -H "Authorization: Bearer $(gcloud auth print-identity-token)" -d '' "$URL"
```

O serviço retorna 200 se tudo deu certo e 500 se algum arquivo falhou.

### 4. Transformar com dbt

Crie o arquivo `~/.dbt/profiles.yml`, que não deve ir para o repositório:

```yaml
manutencaobr:
  target: dev
  outputs:
    dev:
      type: bigquery
      method: oauth
      project: seu-projeto
      dataset: staging
      location: US
      threads: 8
```

```bash
cd manutencaobr
dbt debug    # testa a conexão
dbt build    # cria os modelos e roda todos os testes
```

O `dbt build` termina com `ERROR=0` e cria os datasets `intermediate` e `marts`. Rode-o de novo depois de cada carga.

### 5. Ver a documentação dos modelos

```bash
dbt docs generate
dbt docs serve
```

O navegador abre com a descrição de cada modelo e coluna e o grafo de linhagem.

As mesmas descrições aparecem no BigQuery: o `dbt run` e o `dbt build` as gravam como comentários nas tabelas carregadas, nos modelos e nas colunas. Para mudar um texto, edite o `.yml` correspondente e rode o dbt de novo.

### Testes da ingestão

Na raiz do repositório:

```bash
pytest tests
```

## Referência da ingestão

Função HTTP no Cloud Run ([ingestion/main.py](ingestion/main.py)). Cada chamada processa todos os arquivos em `raw/gestao_manutencao_industrial/`.

| Pasta no bucket | Conteúdo |
|---|---|
| `raw/gestao_manutencao_industrial/<tabela>/` | Arquivos a ingerir (`.json`); a pasta define a tabela |
| `processed/gestao_manutencao_industrial/<tabela>/AAAA-MM-DD/` | Arquivos carregados com sucesso |
| `error/gestao_manutencao_industrial/<tabela>/AAAA-MM-DD/` | Arquivos rejeitados (pasta, extensão ou dados inválidos) |

- **Formato:** um objeto JSON por linha (NDJSON), em UTF-8, com os campos de [ingestion/schemas.py](ingestion/schemas.py).
- **Mudança de schema:** o YAML de `files/` não é enviado no deploy. Ao alterá-lo, atualize também `schemas.py`; os testes acusam divergência. O serviço não altera tabelas que já existem.
- **Arquivo rejeitado:** corrija-o e envie de novo para a pasta da tabela em `raw/`.
- **Correção de um registro:** envie a nova versão em uma hora diferente da carga anterior. As tabelas são particionadas por hora de ingestão, e duas versões na mesma hora não podem ser ordenadas com segurança.

| Variável | Obrigatória | Padrão |
|---|---|---|
| `GCP_PROJECT` | sim | |
| `GCS_BUCKET` | sim | |
| `DOMAIN` | não | `gestao_manutencao_industrial` |
| `BQ_DATASET` | não | valor de `DOMAIN` (este projeto usa `staging`) |
| `BQ_LOCATION` | não | `US` (deve ser compatível com a região do bucket) |
| `GCS_INPUT_PREFIX` | não | `raw/` |
| `GCS_PROCESSED_PREFIX` | não | `processed/` |
| `GCS_ERROR_PREFIX` | não | `error/` |

Consulta aos logs:

```sql
SELECT started_at, status, source_file, table_name, rows_loaded, error_message
FROM staging.ingestion_logs
ORDER BY started_at DESC;
```
