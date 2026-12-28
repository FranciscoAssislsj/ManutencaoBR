"""Schema das tabelas no BigQuery, equivalente a files/gestao_manutencao_industrial_schema.yaml.

O YAML não é enviado no deploy; tests/test_main.py garante que os dois não divirjam.
"""

from google.cloud.bigquery import SchemaField


class GestaoManutencaoIndustrial:
    DATASET = "gestao_manutencao_industrial"

    EQUIPAMENTOS = (
        SchemaField("id", "INT64", "REQUIRED"),
        SchemaField("nome", "STRING", "REQUIRED"),
        SchemaField("tag", "STRING", "REQUIRED"),
        SchemaField("setor", "STRING", "REQUIRED"),
        SchemaField("criticidade", "STRING", "REQUIRED"),
        SchemaField("data_aquisicao", "DATE", "REQUIRED"),
    )

    TECNICOS = (
        SchemaField("id", "INT64", "REQUIRED"),
        SchemaField("nome", "STRING", "REQUIRED"),
        SchemaField("especialidade", "STRING", "REQUIRED"),
        SchemaField("email", "STRING", "REQUIRED"),
        SchemaField("telefone", "STRING", "REQUIRED"),
        SchemaField("nivel_experiencia", "STRING", "REQUIRED"),
    )

    ORDENS_SERVICO = (
        SchemaField("id", "INT64", "REQUIRED"),
        SchemaField("equipamento_id", "INT64", "REQUIRED"),
        SchemaField("tecnico_id", "INT64", "REQUIRED"),
        SchemaField("tipo_manutencao", "STRING", "REQUIRED"),
        SchemaField("status", "STRING", "REQUIRED"),
        SchemaField("data_abertura", "DATE", "REQUIRED"),
        SchemaField("data_conclusao", "DATE", "NULLABLE"),
        SchemaField("custo_material", "FLOAT64", "NULLABLE"),
        SchemaField("horas_trabalhadas", "FLOAT64", "REQUIRED"),
        SchemaField("descricao_servico", "STRING", "NULLABLE"),
    )

    TABLES = {
        "equipamentos": EQUIPAMENTOS,
        "tecnicos": TECNICOS,
        "ordens_servico": ORDENS_SERVICO,
    }
