"# ManutencaoBR" 

## Ingestão (GCS → BigQuery)

Função HTTP no Cloud Run ([ingestion/main.py](ingestion/main.py)). Cada chamada processa todos os arquivos em `raw/gestao_manutencao_industrial/`.

| Pasta no bucket | Conteúdo |
|---|---|
| `raw/gestao_manutencao_industrial/<tabela>/` | Arquivos a ingerir (`.json`); a pasta define a tabela |
| `processed/gestao_manutencao_industrial/<tabela>/AAAA-MM-DD/` | Arquivos carregados com sucesso |
| `error/gestao_manutencao_industrial/<tabela>/AAAA-MM-DD/` | Arquivos rejeitados (pasta, extensão ou dados inválidos) |

Os arquivos devem ter um objeto JSON por linha (NDJSON), em UTF-8, com os campos de [ingestion/schemas.py](ingestion/schemas.py).
O YAML fica em `files/` e não é enviado no deploy. Ao alterá-lo, atualize também `schemas.py`; os testes acusam divergência.
Para reprocessar um arquivo rejeitado, corrija-o e envie de novo para a pasta da tabela em `raw/`.

| Variável | Obrigatória | Padrão |
|---|---|---|
| `GCP_PROJECT` | sim | |
| `GCS_BUCKET` | sim | |
| `DOMAIN` | não | `gestao_manutencao_industrial` |
| `BQ_DATASET` | não | valor de `DOMAIN` |
| `BQ_LOCATION` | não | `US` (deve ser compatível com a região do bucket) |
| `GCS_INPUT_PREFIX` | não | `raw/` |
| `GCS_PROCESSED_PREFIX` | não | `processed/` |
| `GCS_ERROR_PREFIX` | não | `error/` |

### Deploy (bash)

A imagem é construída a partir de [ingestion/Dockerfile](ingestion/Dockerfile).

```bash
PROJECT=seu-projeto
BUCKET=manutencaobr-landing-dev
REGION=us-central1
SA=ingestao-manutencao@$PROJECT.iam.gserviceaccount.com

gcloud iam service-accounts create ingestao-manutencao --project $PROJECT
gcloud projects add-iam-policy-binding $PROJECT --member "serviceAccount:$SA" --role roles/bigquery.user
gcloud storage buckets add-iam-policy-binding gs://$BUCKET --member "serviceAccount:$SA" --role roles/storage.objectUser

gcloud run deploy ingestao-manutencao --project $PROJECT --region $REGION \
  --source ingestion \
  --service-account $SA --no-allow-unauthenticated \
  --concurrency 1 --max-instances 1 --timeout 900 \
  --set-env-vars GCP_PROJECT=$PROJECT,GCS_BUCKET=$BUCKET,BQ_LOCATION=US
```

Se o dataset já existir, dê também à service account o papel `roles/bigquery.dataEditor` nele.

### Executar

```bash
URL=$(gcloud run services describe ingestao-manutencao --project $PROJECT --region $REGION --format 'value(status.url)')
curl -X POST -H "Authorization: Bearer $(gcloud auth print-identity-token)" "$URL"
```

Retorna 200 se tudo deu certo e 500 se algum arquivo falhou. Consulta aos logs:

```sql
SELECT started_at, status, source_file, table_name, rows_loaded, error_message
FROM gestao_manutencao_industrial.ingestion_logs
ORDER BY started_at DESC;
```

### Testes

```bash
pip install -r ingestion/requirements.txt pytest pyyaml
pytest tests
```
