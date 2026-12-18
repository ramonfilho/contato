## Sem tag, 18/12/2026 (branch ligacao-pela-prova-2026-12-18)

Item 9 do cartão do sistema 1 do piloto de compras de Contagem: "Ligar cada linha do plano à secretaria, à compra publicada e ao
contrato assinado." Esta PR é o pacote 3 do desenho (`desenho_item9_ligacao_do_plano_2026-12-18.md`), na parte que tem prova escrita.
Ela sai do ramo da PR 171 (pacotes 1 e 2) e aponta para ele. Escrito e testado no Mac, **não publicado**, nada rodou na nuvem, nenhum
modelo foi chamado e a tela não foi tocada.

**O que passa a ser ligado.**
- `contato/ligacao_pela_prova.py`: cada linha do plano liga à compra que o edital cita (regra "edital": plano, ano e item que a citação
  do pacote 1 traz) ou que cita o código do grupo (regra "grupo"), e ao contrato que traz a chave da compra (regra "identificador").
  Certa quando a classe e o grupo que o edital cita batem com os da linha. Dúvida quando um não bate ou o edital cita o item sem
  nenhum código para conferir. O plano citado pode ser de qualquer ano (entrada 1100 do registro).
- Linha sem prova fica sem ligação. A comparação por palavras e valor e o modelo não entram aqui (pacotes 3b e 4). A citação que não
  liga vira motivo contado (`compra_fora_do_banco`, `item_fora_do_plano_lido`, `item_sem_plano_citado`, `grupo_sem_linhas`,
  `outro_orgao`, `citacao_sem_item_nem_grupo`).
- Cada ligação guarda de onde veio a prova: o documento (compra, arquivo e ordem da citação), as frases do edital, o código conferido
  e, no contrato, a chave da compra e a prova da compra.

**Migração 0010** (só a tabela `ligacao_do_plano_anual`, vazia na nuvem): `como` aceita "edital" e "grupo", a coluna `prova` nova
(o banco recusa "edital" ou "grupo" sem ela) e a coluna `vigente`. O papel da nuvem não tem DELETE, então a ligação que a prova de hoje
não sustenta mais fica com `vigente` falso, e a segunda rodada seguida muda 0 linhas. `situacao_das_linhas` (a consulta do painel
antigo) passou a ignorar a ligação não vigente.

**Três operações novas da função do banco do piloto:** `ligacao_pela_prova.ligar` (recebe `cnpj`), `.contar` (recebe `cnpj`, só lê) e
`.provas` (recebe `id_pca` e `numero_item`, só lê). Nenhum `.tf`, permissão, papel ou relógio muda.

**O que a publicação muda na nuvem.** A migração 0012, depois da 0011 da PR 171, antes do código novo da função do banco. Nada mais.

**A prova na nuvem, depois de publicado (nada disso foi rodado).** Com o pacote 1 já lido (`compras.documentos` até `completo`): o evento
`{"op":"ligacao_pela_prova.ligar","cnpj":"18715508000131"}` à mão, e `ligacao_pela_prova.contar` mostra as linhas por estado. Os itens
208, 125 e 549 têm de aparecer com a compra do café, a do papel higiênico e a do credenciamento (`ligacao_pela_prova.provas`, com o
trecho do edital). A segunda rodada seguida devolve `mudadas` = 0.
