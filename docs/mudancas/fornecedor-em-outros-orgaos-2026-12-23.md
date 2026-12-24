## Sem tag, 23/12/2026 (branch fornecedor-em-outros-orgaos-2026-12-23)

- Na aba `/fornecedores`, ao abrir uma empresa, a tela busca na hora os contratos dela em outros órgãos (item 4.3, parte 2, Decisão 205): os
  100 mais recentes, com órgão, cidade, objeto, valor, datas, situação e link. Sem JavaScript, o botão abre `/fornecedores?empresa=<CNPJ>`.
- O contrato que está no portal nacional e no Tribunal de Contas de Minas aparece uma vez.
- A página diz desde que dia os contratos estão guardados e o período que ainda está sendo copiado. A frase do período some quando a cópia acaba.
- Operação nova `contratos.da_empresa_em_outros_orgaos` na função do banco da captação, só leitura. A tela chega a ela pela função
  `carga-mapa-compras-edital-de-fora` (`contratos_de_fora.da_empresa`), que ela já podia chamar. Nenhuma permissão nova.
- Migração 0035 da captação: o índice `idx_publicacao_contrato_por_fornecedor_e_assinatura`, montado sem travar a gravação das coletas. Enquanto
  ele não existe, a operação recusa o pedido em vez de varrer a tabela.
