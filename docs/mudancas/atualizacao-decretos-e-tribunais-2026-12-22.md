## Sem tag, 22/12/2026 (branch atualizacao-decretos-e-tribunais-2026-12-22)

- Itens 0.1.7 e 0.1.11 do sistema de compras, escritos e testados no Mac, sem publicar e sem agendamento (o lugar de rodar
  espera a escolha do dono). `contato/normas_atualizacao.py` varre o portal da legislação de Contagem: lista o que saiu
  depois da varredura anterior, baixa o decreto que altera ou revoga um decreto da base, relê os decretos guardados,
  guarda a versão anterior do que mudou, recorta pelo corte do item 0.1.6 e avisa só quando falta decreto de Contagem
  citado ou quando a varredura parou. `contato/decisoes_atualizacao.py` lê as edições novas do Diário Oficial de Contas
  do TCE-MG pelas buscas e pela escolha de seções da carga do item 0.1.8 e o CSV do informativo do TCU com pedido
  condicional, e devolve só as linhas novas ou mudadas no formato da gravação das decisões. Testes em
  `tests/test_normas_atualizacao.py` e `tests/test_decisoes_atualizacao.py`.
