"""
Ingestão no Cloud Run: lê arquivos JSON (um objeto por linha) do GCS, faz append no
BigQuery, move os arquivos processados e registra o resultado em uma tabela de logs.

Variáveis de ambiente obrigatórias:
  GCP_PROJECT          - ID do projeto no Google Cloud
  GCS_BUCKET           - Nome do bucket, sem gs:// (ex.: "manutencaobr-landing-dev")

Variáveis de ambiente opcionais:
  DOMAIN               - Domínio: subpasta dos arquivos, também gravado nos logs
                         (padrão: "gestao_manutencao_industrial")
  BQ_DATASET           - Dataset de destino no BigQuery (padrão: o valor de DOMAIN)
  BQ_LOCATION          - Região do dataset, compatível com a do bucket (padrão: "US")
  GCS_INPUT_PREFIX     - Pasta com os arquivos a ingerir (padrão: "raw/")
  GCS_PROCESSED_PREFIX - Pasta de destino após a ingestão (padrão: "processed/")
  GCS_ERROR_PREFIX     - Pasta de destino dos arquivos rejeitados (padrão: "error/")

Os arquivos são lidos de <GCS_INPUT_PREFIX>/<DOMAIN>/<tabela>/<arquivo>.json
"""

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import PurePosixPath

import functions_framework
from google.api_core.exceptions import Conflict
from google.cloud import bigquery, storage

from schemas import GestaoManutencaoIndustrial

GCP_PROJECT = os.environ["GCP_PROJECT"]
GCS_BUCKET = os.environ["GCS_BUCKET"]
DOMAIN = os.environ.get("DOMAIN", GestaoManutencaoIndustrial.DATASET)
BQ_DATASET = os.environ.get("BQ_DATASET", DOMAIN)
BQ_LOCATION = os.environ.get("BQ_LOCATION", "US")
GCS_INPUT_PREFIX = os.environ.get("GCS_INPUT_PREFIX", "raw/")
GCS_PROCESSED_PREFIX = os.environ.get("GCS_PROCESSED_PREFIX", "processed/")
GCS_ERROR_PREFIX = os.environ.get("GCS_ERROR_PREFIX", "error/")

# Pastas do domínio dentro do bucket, ex.: raw/gestao_manutencao_industrial/
RAW = f"{GCS_INPUT_PREFIX.strip('/')}/{DOMAIN}/"
PROCESSED = f"{GCS_PROCESSED_PREFIX.strip('/')}/{DOMAIN}/"
ERROR = f"{GCS_ERROR_PREFIX.strip('/')}/{DOMAIN}/"
LOG_TABLE = "ingestion_logs"

LOG_SCHEMA = [
    bigquery.SchemaField("run_id", "STRING", "REQUIRED"),
    bigquery.SchemaField("domain", "STRING", "REQUIRED"),
    bigquery.SchemaField("status", "STRING", "REQUIRED", description="SUCCESS ou ERROR"),
    bigquery.SchemaField("source_file", "STRING", "REQUIRED"),
    bigquery.SchemaField("destination_file", "STRING", description="Nulo se o arquivo não foi movido"),
    bigquery.SchemaField("table_name", "STRING"),
    bigquery.SchemaField("rows_loaded", "INT64"),
    bigquery.SchemaField("job_id", "STRING"),
    bigquery.SchemaField("error_message", "STRING"),
    bigquery.SchemaField("started_at", "TIMESTAMP", "REQUIRED"),
    bigquery.SchemaField("finished_at", "TIMESTAMP", "REQUIRED"),
]


class RejectedFile(Exception):
    """O arquivo em si é inválido: tentar de novo sem corrigi-lo não resolve."""


def ensure_dataset_and_tables(bq, dataset_id, location, tables):
    dataset = bigquery.Dataset(dataset_id)
    dataset.location = location
    bq.create_dataset(dataset, exists_ok=True)

    for name, schema in tables.items():
        table = bigquery.Table(f"{dataset_id}.{name}", schema=schema)
        # Sem field: partição pela hora da carga (_PARTITIONTIME), usada para deduplicar no dbt.
        table.time_partitioning = bigquery.TimePartitioning(type_=bigquery.TimePartitioningType.HOUR)
        bq.create_table(table, exists_ok=True)

    logs = bigquery.Table(f"{dataset_id}.{LOG_TABLE}", schema=LOG_SCHEMA)
    logs.time_partitioning = bigquery.TimePartitioning(field="started_at")
    bq.create_table(logs, exists_ok=True)


def table_for(blob, tables):
    """raw/gestao_manutencao_industrial/tecnicos/tecnicos.json -> tecnicos."""
    path = PurePosixPath(blob.name.removeprefix(RAW))
    if len(path.parts) < 2 or path.parts[0] not in tables:
        raise RejectedFile(f"O arquivo não está na pasta de uma tabela conhecida: {list(tables)}")
    if path.suffix.lower() != ".json":
        raise RejectedFile(f"Extensão não suportada: '{path.suffix}' (esperado .json)")
    if not blob.size:
        raise RejectedFile("Arquivo vazio")
    return path.parts[0]


def load_file(bq, blob, table_id, schema, location):
    """Carrega o arquivo em modo append e devolve o job concluído.

    O job_id é derivado da versão do arquivo e o BigQuery não aceita IDs repetidos.
    Assim, se uma execução anterior carregou os dados mas não conseguiu mover o
    arquivo, a seguinte reaproveita o job em vez de duplicar as linhas.
    """
    uri = f"gs://{blob.bucket.name}/{blob.name}"
    digest = hashlib.sha256(f"{table_id}|{uri}|{blob.generation}".encode()).hexdigest()
    job_id = f"ingestion_{digest[:40]}"
    config = bigquery.LoadJobConfig(
        schema=schema,
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
        write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
    )
    try:
        job = bq.load_table_from_uri(uri, table_id, job_id=job_id, location=location, job_config=config)
    except Conflict:
        job = bq.get_job(job_id, location=location)

    try:
        job.result()
    except Exception as exc:
        if job.error_result:  # o job terminou com falha; nada foi gravado
            details = job.errors or [job.error_result]
            message = " | ".join(e.get("message", "") for e in details)
            raise RejectedFile(f"Job {job_id}: {message}") from exc
        raise
    return job


def move_file(bucket, blob, prefix, now):
    """Move o arquivo; a generation no nome evita sobrescrever envios de mesmo nome."""
    path = PurePosixPath(blob.name.removeprefix(RAW))
    folder = PurePosixPath(prefix) / path.parent / f"{now:%Y-%m-%d}"
    target = f"{folder}/{path.stem}_{blob.generation}{path.suffix}"
    bucket.rename_blob(blob, target, if_source_generation_match=blob.generation)
    return target


def process_file(bq, bucket, blob, dataset_id, tables, location, run_id):
    """Processa um arquivo e devolve a linha de log; nunca propaga exceções."""
    started = datetime.now(timezone.utc)
    log = {
        "run_id": run_id,
        "domain": DOMAIN,
        "status": "ERROR",
        "source_file": blob.name,
        "destination_file": None,
        "table_name": None,
        "rows_loaded": 0,
        "job_id": None,
        "error_message": None,
        "started_at": started.isoformat(),
    }
    try:
        try:
            table = table_for(blob, tables)
            log["table_name"] = table
            job = load_file(bq, blob, f"{dataset_id}.{table}", tables[table], location)
            log["job_id"] = job.job_id
            log["rows_loaded"] = job.output_rows
        except RejectedFile as exc:
            log["error_message"] = str(exc)
            log["destination_file"] = move_file(bucket, blob, ERROR, started)
        else:
            log["destination_file"] = move_file(bucket, blob, PROCESSED, started)
            log["status"] = "SUCCESS"
    except Exception as exc:  # falha de infraestrutura: o arquivo fica na pasta de entrada
        parts = [log["error_message"], f"{type(exc).__name__}: {exc}"]
        log["error_message"] = " | ".join(p for p in parts if p)
    log["finished_at"] = datetime.now(timezone.utc).isoformat()
    return log


def write_log(bq, dataset_id, location, log):
    severity = "INFO" if log["status"] == "SUCCESS" else "ERROR"
    message = f"{log['status']}: {log['source_file']}"
    print(json.dumps({"severity": severity, "message": message, **log}, ensure_ascii=False), flush=True)
    # Load job em vez de streaming: streaming em tabela recém-criada pode falhar.
    bq.load_table_from_json(
        [log],
        f"{dataset_id}.{LOG_TABLE}",
        location=location,
        job_config=bigquery.LoadJobConfig(schema=LOG_SCHEMA, write_disposition="WRITE_APPEND"),
    ).result()


@functions_framework.http
def ingest(request):
    tables = GestaoManutencaoIndustrial.TABLES
    run_id = str(uuid.uuid4())

    bq = bigquery.Client(project=GCP_PROJECT)
    bucket = storage.Client(project=GCP_PROJECT).bucket(GCS_BUCKET)
    dataset_id = f"{GCP_PROJECT}.{BQ_DATASET}"

    ensure_dataset_and_tables(bq, dataset_id, BQ_LOCATION, tables)

    # list(): materializa antes de mover arquivos dentro do mesmo bucket.
    blobs = [b for b in list(bucket.list_blobs(prefix=RAW)) if not b.name.endswith("/")]
    logs = []
    for blob in blobs:
        log = process_file(bq, bucket, blob, dataset_id, tables, BQ_LOCATION, run_id)
        write_log(bq, dataset_id, BQ_LOCATION, log)
        logs.append(log)

    errors = sum(log["status"] == "ERROR" for log in logs)
    body = {"run_id": run_id, "success": len(logs) - errors, "errors": errors, "files": logs}
    return body, 500 if errors else 200
