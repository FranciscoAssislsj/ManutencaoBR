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
