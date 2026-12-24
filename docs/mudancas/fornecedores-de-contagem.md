## Sem tag, 23/12/2026 (branch fornecedores-de-contagem)

- A tela do piloto de compras ganha `/fornecedores` (item 4.3 do cartão Pesquisa de preços, parte 1): as empresas que já têm contrato com
  Contagem, com os contratos de cada uma, lidas de `contrato_do_cliente`. Todo usuário logado vê a mesma lista (decisão 1088).
- A página diz quantos contratos ficaram fora por não trazerem o CNPJ da empresa. O CPF escrito no nome do microempreendedor e no objeto não
  aparece.
- A operação `fornecedores.listar` entra na função do banco do piloto, só leitura. Sem migração, tabela ou permissão nova.
- Os contratos da mesma empresa em outros órgãos (parte 2) ficam para depois. A mudança só vale depois da publicação.
