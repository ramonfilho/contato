## Sem tag, 22/12/2026 (branch diario-tce-mg-sem-alarme-2026-12-22)

- A recusa do diário do TCE-MG (403, 429 ou captcha) sai do aviso do leitor da noite e vai para a nota do relatório quando
  a variável DIARIO_DO_TCE_MG_BLOQUEADO_SEM_ALARME vale 1, ligada pelo Terraform (`carga_mapa/terraform/compras_leitura_de_imagem.tf`).
  Na prova de 22/12/2026 o diário recusou a nuvem dos Estados Unidos com HTTP 403, e o aviso faria a tarefa sair com código 3
  e mandar e-mail de alarme toda noite. A Decisão 113 (Ramon, 22/12/2026: "Sim, pode testar SP.") tirou esse alarme até a leitura
  funcionar. A outra falha do diário, a do TCU, a dos decretos e a da gravação continuam no aviso
  (`contato/atualizacao_da_noite.py`, testes em `tests/test_atualizacao_da_noite.py` e `tests/test_leitor_da_noite.py`).
