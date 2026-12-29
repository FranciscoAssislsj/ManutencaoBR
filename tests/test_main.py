import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml
from google.api_core.exceptions import BadRequest, Conflict, ServiceUnavailable

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "ingestion"))
# Lidas ao importar main
os.environ.update(GCP_PROJECT="p", GCS_BUCKET="bkt")
import main  # noqa: E402

DOMAIN = main.GestaoManutencaoIndustrial.DATASET
TABLES = main.GestaoManutencaoIndustrial.TABLES
YAML_FILE = ROOT / "files" / "gestao_manutencao_industrial_schema.yaml"
RAW = "raw/gestao_manutencao_industrial/"


def make_blob(name=RAW + "equipamentos/equipamentos.json", size=100):
    blob = MagicMock(size=size, generation=123)
    blob.name = name
    blob.bucket.name = "bkt"
    return blob


def make_job(rows=1, exc=None, errors=None):
    job = MagicMock(output_rows=rows, job_id="job", errors=errors, error_result=errors and errors[0])
    job.result.side_effect = exc
    return job


def run(bq, bucket, blob):
    return main.process_file(bq, bucket, blob, f"p.{DOMAIN}", TABLES, "loc", "run")


def test_schema_matches_yaml():
    config = yaml.safe_load(YAML_FILE.read_text(encoding="utf-8"))
    types = {"int_seq": "INT64", "int": "INT64", "float": "FLOAT64", "date": "DATE"}
    expected = {
        table: [
            (
                name,
                types.get(col["dtype"], "STRING"),
                "NULLABLE" if col.get("nullable") else "REQUIRED",
            )
            for name, col in spec["columns"].items()
        ]
        for table, spec in config["tables"].items()
    }
    actual = {t: [(f.name, f.field_type, f.mode) for f in fields] for t, fields in TABLES.items()}
    assert DOMAIN == config["domain"]
    assert actual == expected


@pytest.mark.parametrize("name", ["ordens_servico.json", "lote_2.JSON", "2026/12/x.json"])
def test_table_comes_from_folder(name):
    assert main.table_for(make_blob(f"{RAW}ordens_servico/{name}"), TABLES) == "ordens_servico"


@pytest.mark.parametrize(
    "name, size",
    [("clientes/a.json", 9), ("tecnicos.json", 9), ("tecnicos/a.csv", 9), ("tecnicos/a.json", 0)],
)
def test_invalid_file_goes_to_error(name, size):
    bq = MagicMock()
    log = run(bq, MagicMock(), make_blob(RAW + name, size))
    assert log["status"] == "ERROR" and log["error_message"]
    assert log["destination_file"].startswith("error/gestao_manutencao_industrial/")
    bq.load_table_from_uri.assert_not_called()


def test_success_appends_and_moves():
    bq, bucket, blob = MagicMock(), MagicMock(), make_blob()
    bq.load_table_from_uri.return_value = make_job(rows=50)
    log = run(bq, bucket, blob)
    assert (log["status"], log["rows_loaded"], log["error_message"]) == ("SUCCESS", 50, None)
    assert bq.load_table_from_uri.call_args.args == (
        "gs://bkt/raw/gestao_manutencao_industrial/equipamentos/equipamentos.json",
        f"p.{DOMAIN}.equipamentos",
    )
    config = bq.load_table_from_uri.call_args.kwargs["job_config"]
    assert config.write_disposition == "WRITE_APPEND"
    assert config.source_format == "NEWLINE_DELIMITED_JSON"
    assert re.fullmatch(
        r"processed/gestao_manutencao_industrial/equipamentos/\d{4}-\d\d-\d\d/equipamentos_123\.json",
        log["destination_file"],
    )
    assert bucket.rename_blob.call_args.args == (blob, log["destination_file"])


def test_failed_job_goes_to_error_with_details():
    bq = MagicMock()
    bq.load_table_from_uri.return_value = make_job(exc=BadRequest("x"), errors=[{"message": "linha 7"}])
    log = run(bq, MagicMock(), make_blob())
    assert log["status"] == "ERROR" and "linha 7" in log["error_message"]
    assert log["destination_file"].startswith("error/")


def test_infra_failure_keeps_file_in_raw():
    bq, bucket = MagicMock(), MagicMock()
    bq.load_table_from_uri.side_effect = ServiceUnavailable("fora")
    log = run(bq, bucket, make_blob())
    assert log["status"] == "ERROR" and log["destination_file"] is None
    bucket.rename_blob.assert_not_called()


def test_retry_after_failed_move_does_not_duplicate():
    bq, bucket = MagicMock(), MagicMock()
    bq.load_table_from_uri.return_value = make_job(rows=50)
    bucket.rename_blob.side_effect = ServiceUnavailable("fora")
    first = run(bq, bucket, make_blob())
    assert first["status"] == "ERROR" and first["rows_loaded"] == 50

    first_id = bq.load_table_from_uri.call_args.kwargs["job_id"]
    bq.load_table_from_uri.side_effect = Conflict("existe")
    bq.get_job.return_value = make_job(rows=50)
    bucket.rename_blob.side_effect = None
    assert run(bq, bucket, make_blob())["status"] == "SUCCESS"
    bq.get_job.assert_called_once_with(first_id, location="loc")


def test_ingest_end_to_end(monkeypatch):
    bq, gcs = MagicMock(), MagicMock()
    monkeypatch.setattr(main.bigquery, "Client", lambda project: bq)
    monkeypatch.setattr(main, "storage", SimpleNamespace(Client=lambda project: gcs))
    bq.load_table_from_uri.return_value = make_job()
    gcs.bucket.return_value.list_blobs.return_value = [
        make_blob(RAW), make_blob(), make_blob(RAW + "clientes/a.json")
    ]
    body, status = main.ingest(None)
    gcs.bucket.assert_called_with("bkt")
    assert (status, body["success"], body["errors"]) == (500, 1, 1)
    assert bq.create_dataset.call_args.args[0].dataset_id == DOMAIN
    created = [c.args[0].table_id for c in bq.create_table.call_args_list]
    assert created == [*TABLES, "ingestion_logs"]
    assert all(c.kwargs["exists_ok"] for c in bq.create_table.call_args_list)
    log_fields = {f.name for f in main.LOG_SCHEMA}
    assert bq.load_table_from_json.call_count == 2
    for call in bq.load_table_from_json.call_args_list:
        assert set(call.args[0][0]) == log_fields


def test_raw_tables_are_partitioned_by_ingestion_hour():
    bq = MagicMock()
    main.ensure_dataset_and_tables(bq, f"p.{DOMAIN}", "US", TABLES)
    created = {c.args[0].table_id: c.args[0] for c in bq.create_table.call_args_list}
    for name in TABLES:
        assert created[name].time_partitioning.type_ == "HOUR"
        assert created[name].time_partitioning.field is None
