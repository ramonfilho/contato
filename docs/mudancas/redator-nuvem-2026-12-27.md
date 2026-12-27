## Sem tag, 27/12/2026 (branch redator-nuvem-2026-12-27)

- A função `carga-mapa-compras-redator` (`contato/lambdas/redator.py`, `carga_mapa/terraform/compras_redator.tf`) escreve o estudo técnico e o termo de referência na
  nuvem e grava cada parte assim que ela fica pronta. Ela nasce desligada (`redator_ligado`), e desligada a tela recebe o nome vazio em `CONTATO_TELA_FUNCAO_REDATOR`.
- O serviço do modelo caiu: a função espera e tenta sozinha. Caído até o fim dos 15 minutos, ela chama a etapa seguinte, que continua da parte em que parou, e o alarme avisa.
- Só uma rodada escreve cada documento por vez (migração 0059, `documento.pegar_a_vez` e `documento.soltar_a_vez`). Quem grava sem o campo `vez` continua como antes.
- Cada documento grava uma parte de cada vez, porque o banco aceita 10 conexões ao todo e as telas usam as mesmas.
- A tela Custo de IA mostra uma linha por documento, com o nome certo e o custo da chamada que caiu no meio.
- Aviso de crédito (`contato/gasto_da_chave.py`): cada chamada paga na chave da Anthropic deixa o custo numa métrica. Com US$ 150 somados desde 27/12/2026, ou desde a
  troca da chave, sai o e-mail com quanto falta dos US$ 198,10, e de novo a cada US$ 10.
- Trocar a chave é só gravar o valor novo no cofre: a cópia da função que já estava de pé relê a chave em até 10 minutos.
