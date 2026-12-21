## Sem tag, 21/12/2026 (branch pausa-rotinas-para-indice-2026-12-21)

- Pacote de pausa da carga para a instalação do índice da busca de fora (PRs 231 e 240, migrações 0028 e 0029 da captação, que pedem o banco sem gravação na `publicacao` por 10 a 14 minutos). O padrão de cinco chaves do Terraform vai de true para false em `carga_mapa/terraform/variables.tf`: `laco_ligado`, `leitor_pregao_concorrencia_inexigibilidade_ligado`, `leitor_lento_contratos_ligado`, `comparacao_tce_mg_ligada` e `conferencia_prorrogacao_ligada`. `historico_contratos_ligado` já era false e não muda.
- O efeito no ar é só o campo `state` dos relógios do EventBridge Scheduler (ENABLED para DISABLED) e a variável `CARGA_LEITOR_LENTO` da função do leitor lento (de 1 para 0). Nenhum recurso é criado nem apagado, então a trava de destruição da publicação não para o plano.
- Três testes que conferiam o padrão true agora conferem false. A volta é `git revert` deste commit, que devolve os testes e as chaves juntos.
