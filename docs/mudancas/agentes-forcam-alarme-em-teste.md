## Sem tag, 22/12/2026 (branch agentes-forcam-alarme-em-teste)

- O perfil agentes (o usuário agentes-captacao) ganha a política gerenciada `agentes-prova-de-alarme`, em
  `infra/github/agentes.tf`, com uma ação só: `cloudwatch:SetAlarmState`, nos alarmes cujo nome começa por `carga-mapa-`.
  Com ela o agente põe um alarme em ALARM, confere que o e-mail chegou pelo tópico `carga-mapa-alerta` e o devolve a OK,
  sem mexer na métrica, na regra nem na função.
- Vem da Decisão 94 do Ramon (22/12/2026, "Decisão 94: sim"). A publicação aplica a pasta `infra/github` antes da carga,
  sempre por baixo do teto dos agentes, que já libera `cloudwatch:*`. IAM não tem custo.
- O teste `test_os_agentes_so_forcam_o_estado_dos_alarmes_do_projeto` (`tests/test_alarmes.py`) falha se a política ganhar
  outra ação ou outro recurso.
