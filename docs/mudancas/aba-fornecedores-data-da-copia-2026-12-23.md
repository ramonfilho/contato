## Sem tag, 23/12/2026 (branch aba-fornecedores-data-da-copia-2026-12-23)

- A aba `/fornecedores` mostra o dia e a hora da última cópia boa dos contratos.
- A cópia das 23:50 chama a operação nova `contratos_do_cliente.marcar_copia` depois de gravar e conferir os contratos. A cópia que falha não
  muda a data. A hora fica na tabela `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`, que já existe. Sem migração.
