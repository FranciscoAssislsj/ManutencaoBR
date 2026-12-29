# PRD: ManutencaoBR

| | |
|---|---|
| **Status** | Aprovado |
| **Data** | 2026-12-29 |
| **Escopo** | Da ingestão até a camada marts |

## 1. Resumo

O ManutencaoBR é um produto de dados de manutenção industrial e facilities. Ele leva arquivos do Google Cloud Storage (GCS) ao BigQuery e os transforma, com dbt, em indicadores sobre parada de equipamentos, custos e ordens de serviço.

É um projeto de portfólio para estudo de engenharia de dados. **Todos os dados são sintéticos**: os indicadores demonstram o cálculo e não descrevem uma operação real.

## 2. Problema e público

Ordens de serviço, equipamentos, técnicos e paradas ficam em arquivos separados. Sem uma camada comum, cada pessoa calcula disponibilidade ou custo de um jeito.

| Público | Perguntas que o produto responde |
|---|---|
| **Stakeholders** | Quanto os equipamentos ficam disponíveis? Quanto custam as paradas e a manutenção, por setor e mês? |
| **Time técnico** | Quais equipamentos mais param? Quais ordens estão pendentes, e há quanto tempo? Como as ordens se distribuem entre os técnicos? |

## 3. Objetivos

1. Ingerir as quatro tabelas do domínio, com registro de cada carga.
2. Calcular os KPIs da seção 6 com uma única definição para cada um.
3. Entregar marts testados e documentados, prontos para uma ferramenta de BI.
4. Permitir que outra pessoa execute o projeto seguindo o README.

### Fora do escopo

- Dashboard ou aplicação.
- Snapshots e modelos incrementais (seção 11).
- Processamento em tempo real e previsão de falhas.

### O que seria um fracasso

- O mesmo KPI ter resultados diferentes em dois marts.
- Um arquivo reenviado alterar os KPIs por duplicar linhas.
- Resultados apresentados sem avisar que os dados são sintéticos.

## 4. Situação atual

| Componente | Estado |
|---|---|
| Ingestão no Cloud Run, com logs e testes | Pronta para o schema antigo, de três tabelas |
| Novo dataset e schema YAML, em `files/` | Prontos e conferidos |
| `ingestion/schemas.py` | Desatualizado em relação ao YAML |
| Projeto dbt em `manutencaobr/` | Só com os modelos de exemplo |

## 5. Dados de origem

| Tabela | Linhas | Conteúdo |
|---|---|---|
| `equipamentos` | 100 | Setor, criticidade e custo por hora parada |
| `tecnicos` | 20 | Especialidade, nível e custo por hora |
| `ordens_servico` | 5.000 | Tipo, status, abertura, prazo, horas e custo de material |
| `paradas_equipamento` | 1.500 | Causa e duração, ligadas a uma ordem |

```text
equipamentos 1 ── N ordens_servico N ── 1 tecnicos
                        1
                        │
                        N
               paradas_equipamento
```

O contrato completo está em `files/gestao_manutencao_industrial_schema.yaml`.

### Limitações conhecidas

- A parada não tem data própria: usa-se a data de abertura da ordem. A duração inteira conta no mês da abertura, mesmo que atravesse a virada do mês.
- Não é possível detectar paradas sobrepostas de um mesmo equipamento.
- Só 20% das ordens estão concluídas, o que deixa o backlog artificialmente alto. Na data de referência, todas as ordens pendentes já passaram do prazo.
- A causa da parada pode não combinar com o tipo da ordem.

## 6. Regras de negócio e KPIs

### Regras

| # | Regra |
|---|---|
| R1 | O backlog alto é aceito como característica dos dados sintéticos e deve constar na documentação. |
| R2 | Ordens canceladas, e as paradas ligadas a elas, ficam fora dos KPIs. |
| R3 | Quando uma ordem tem várias paradas, as durações são somadas, e cada parada conta como um evento. |
| R4 | Falha é a parada ligada a uma ordem Corretiva ou Emergencial, qualquer que seja a causa informada. |
| R5 | `dias_ate_conclusao` só vale para ordens com status Concluída. Nas demais, a data de conclusão é nula. |

### Datas usadas no cálculo

Os dados são estáticos, por isso as datas são variáveis do dbt, e não a data do dia. Assim, os resultados não mudam a cada execução.

| Variável | Valor | Uso |
|---|---|---|
| `periodo_inicio` | 2024-12-28 | Início do período de disponibilidade |
| `periodo_fim` | 2026-11-29 | Fim do período de disponibilidade |
| `data_referencia` | 2026-12-29 | Idade das ordens pendentes |

As horas do período consideram operação 24 horas por dia, 7 dias por semana, com início e fim inclusos: 16.848 horas por equipamento. Dezembro de 2024 e novembro de 2026 são meses parciais e contam só os dias dentro do período.

### KPIs

| KPI | Definição | Mês de referência |
|---|---|---|
| **Horas paradas** | Soma de `duracao_horas` | Abertura da ordem |
| **Disponibilidade** | (horas do período − horas paradas) ÷ horas do período | Abertura da ordem |
| **MTTR** (tempo médio de reparo) | Horas paradas por falha ÷ número de falhas | Abertura da ordem |
| **MTBF** (tempo médio entre falhas) | (horas do período − horas paradas por falha) ÷ número de falhas | Abertura da ordem |
| **Custo da parada** | Horas paradas × `custo_hora_parada` do equipamento | Abertura da ordem |
| **Custo de manutenção** | Material + (`horas_trabalhadas` × `custo_hora` do técnico), só em ordens concluídas | Conclusão da ordem |
| **Conclusão no prazo** | Ordens com `dias_ate_conclusao` ≤ `prazo_dias` ÷ ordens concluídas | Conclusão da ordem |
| **Proporção de preventivas** | Ordens preventivas ÷ ordens não canceladas | Abertura da ordem |
| **Backlog** | Ordens Em Aberto, Em Execução ou Aguardando Peças | Situação na `data_referencia` |

- Material nulo conta como zero, e a quantidade de ordens sem esse custo é exibida.
- Se o denominador for zero, o KPI é nulo.
- Médias e proporções nunca são calculadas a partir de outras médias. Os marts trazem numerador e denominador para permitir novas agregações.

## 7. Arquitetura

```text
GCS (raw/) → Cloud Run → BigQuery: staging → intermediate → marts (dbt)
                 │
                 └→ ingestion_logs; arquivos vão para processed/ ou error/
```

### Abordagens consideradas

| Abordagem | Ponto forte | Ponto fraco | Decisão |
|---|---|---|---|
| Duas camadas (staging e marts) | Menos modelos | Regras repetidas em cada mart | Descartada |
| **Três camadas com modelo dimensional** | Regras em um só lugar e marts por público | Mais modelos para manter | **Escolhida** |
| Três camadas com snapshots e carga incremental | Guarda o histórico | Sem benefício com uma única carga de cerca de 6.600 linhas | Evolução |

### Modelos dbt

| Camada | Modelo | Grão e função |
|---|---|---|
| Staging | `stg_equipamentos`, `stg_tecnicos`, `stg_ordens_servico`, `stg_paradas_equipamento` | Uma linha por `id`; limpeza e remoção de duplicatas |
| Intermediate | `int_ordens_servico` | Uma linha por ordem; sinaliza canceladas (R2) e falhas (R4), aplica R5 e calcula prazo e custo |
| Intermediate | `int_paradas` | Uma linha por parada; herda os sinais de `int_ordens_servico` e calcula o custo da parada |
| Marts | `dim_equipamento`, `dim_tecnico`, `dim_data` | Uma linha por equipamento, técnico e dia |
| Marts | `fct_ordens_servico` | Uma linha por ordem, com indicador de cancelada |
| Marts | `fct_paradas` | Uma linha por parada, com indicador de válida para KPI |
| Marts (stakeholders) | `mart_disponibilidade_mensal` | Equipamento e mês, inclusive meses sem parada: horas, falhas, MTTR, MTBF e custo da parada |
| Marts (stakeholders) | `mart_custos_mensal` | Setor e mês: custo de manutenção, custo da parada e proporção de preventivas |
| Marts (time técnico) | `mart_backlog` | Uma linha por ordem pendente: idade, prazo, prioridade, equipamento e técnico |
| Marts (time técnico) | `mart_desempenho_tecnicos` | Técnico e mês de conclusão: ordens concluídas, horas e conclusão no prazo |

As canceladas permanecem nas tabelas fato, sinalizadas, para que a exclusão possa ser auditada. Os marts de KPI as removem.

## 8. Requisitos

### Ingestão

| ID | Requisito |
|---|---|
| I1 | `schemas.py` corresponde ao YAML, incluindo `paradas_equipamento`. |
| I2 | As tabelas carregadas são particionadas por hora de ingestão. |
| I3 | Arquivos inválidos vão para `error/`, e o motivo fica em `ingestion_logs`. |
| I4 | Os testes existentes continuam passando. |

O código atual não altera tabelas existentes. Se as tabelas antigas já estiverem no BigQuery, elas devem ser recriadas ou a carga deve usar um dataset novo.

### Transformação

| ID | Requisito |
|---|---|
| T1 | O staging mantém, para cada `id`, a linha da partição de ingestão mais recente. |
| T2 | Os sinais de cancelada, falha e prazo são definidos só em `int_ordens_servico`; os demais modelos os reutilizam. |
| T3 | `staging`, `intermediate` e `marts` ficam em três datasets. O Cloud Run carrega direto em `staging`, sem um dataset bruto separado. |
| T4 | Os modelos de exemplo do dbt são removidos. |
| T5 | E-mail e telefone dos técnicos não chegam aos marts. |

Sobre T1: duas versões diferentes do mesmo `id` carregadas na mesma hora não podem ser ordenadas com segurança. Correções devem ser enviadas em horas diferentes.

### Qualidade e documentação

| ID | Requisito |
|---|---|
| Q1 | Toda chave primária tem testes de unicidade e de valor não nulo. |
| Q2 | Toda chave estrangeira tem teste de relacionamento. |
| Q3 | Status, tipo, prioridade, criticidade e setor têm teste de valores aceitos. |
| Q4 | Testes próprios garantem disponibilidade entre 0% e 100% e durações positivas. |
| Q5 | Todos os modelos, e as colunas dos marts, têm descrição. |
| Q6 | O README explica como configurar o dbt e executar o projeto do início ao fim, sem expor credenciais. |

## 9. Critérios de aceite

1. Uma carga dos quatro arquivos registra quatro sucessos em `ingestion_logs`.
2. `dbt build` termina sem erros.
3. Reenviar os mesmos arquivos e repetir o `dbt build` não altera nenhum KPI.
4. Os marts reproduzem os valores abaixo, calculados diretamente dos arquivos de origem. Diferenças de arredondamento na última casa são aceitas.

| Indicador, no período completo | Valor esperado |
|---|---|
| Paradas válidas | 1.195 |
| Horas paradas | 18.403,07 |
| Disponibilidade | 98,91% |
| Falhas | 620 |
| MTTR | 16,19 horas |
| MTBF | 2.701,2 horas |
| Custo da parada | R$ 31.968.772,44 |
| Ordens concluídas | 997 |
| Concluídas no prazo | 523 (52,5%) |
| Custo de material | R$ 4.173.062,67 |
| Custo de mão de obra | R$ 345.362,28 |
| Ordens concluídas sem custo de material | 96 |
| Preventivas entre as não canceladas | 937 de 3.989 (23,5%) |
| Backlog | 2.992 ordens |

Se o dataset for gerado de novo, esses valores e as datas da seção 6 precisam ser recalculados.

## 10. Entregas

| Fase | Entrega | Pronta quando |
|---|---|---|
| 1. Ingestão | Schema novo, partição e carga dos quatro arquivos | Critério 1 atendido |
| 2. Staging | Fontes, quatro modelos e testes | Reenvio não duplica linhas |
| 3. Intermediate e dimensional | Regras, dimensões e fatos | Totais de paradas e ordens conferem |
| 4. Marts | Quatro marts de KPI | Critérios 2, 3 e 4 atendidos |
| 5. Documentação | README e documentação do dbt | Outra pessoa consegue executar o projeto |

Na primeira versão, o `dbt build` é executado manualmente.

## 11. Evoluções

- Agendar a ingestão e o dbt com Cloud Scheduler e Cloud Run.
- Executar os testes automaticamente a cada pull request.
- Adicionar snapshots e carga incremental quando houver novas cargas.
- Registrar início e fim da parada na origem.
- Criar um dashboard sobre os marts.

## 12. Decisões em aberto para quem implementar

- Materialização de cada modelo (view ou tabela).
- Uso de pacotes do dbt, como `dbt_utils`.
