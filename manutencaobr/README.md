# Projeto dbt do ManutencaoBR

Transforma as tabelas carregadas pelo Cloud Run em um modelo dimensional e em marts de KPI. Para configurar e executar, veja o [README principal](../README.md).

| Pasta | Dataset | Conteúdo |
|---|---|---|
| `models/staging/` | `staging` | Views `stg_*`: última versão de cada registro, com nomes e tipos ajustados |
| `models/intermediate/` | `intermediate` | Views `int_*`: regras de negócio |
| `models/marts/dimensional/` | `marts` | Tabelas `dim_*` e `fct_*` |
| `models/marts/stakeholders/` | `marts` | Disponibilidade e custos |
| `models/marts/tecnico/` | `marts` | Backlog e desempenho dos técnicos |
| `tests/` | | Testes em SQL, incluindo a conferência dos KPIs com o PRD |

Se o dataset sintético for gerado de novo, atualize as datas em `dbt_project.yml` e os valores em `tests/assert_kpis_referencia.sql`.
