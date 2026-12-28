## Sem tag, 28/12/2026 (branch defeitos-area-4-2026-12-28)

- Novo pedido: a palavra escrita sem o acento vale a que o resto do pedido confirma. "MACA FUJI" vinha com a maca de resgate já escolhida, e agora vem com a
  maçã. "maca" e "maca de resgate" continuam na maca (`contato/encaixe_no_catalogo.py`).
- Aba Fornecedores: a data de fim dos contratos do cliente passa a ser relida no portal nacional, mesmo sem marca de produto. A operação
  `prorrogacoes.a_conferir` ganha o campo opcional `orgaos_do_cliente`, e a função da conferência lê os CNPJs da variável `CARGA_ORGAOS_DO_CLIENTE`
  (`orgaos_do_cliente_na_prorrogacao` no Terraform). O teto de 120 pedidos por noite não muda. A explicação no alto da aba diz que a data é a última que o
  sistema leu.
- Varredura dos decretos: a norma nova que não abriu (erro 500, queda, página sem o texto) fica em `varredura.json`, sai no aviso e volta a ser pedida até
  abrir. Antes ela era pedida uma vez só (`contato/normas_atualizacao.py`, `contato/atualizacao_da_noite.py`).
- Conferência das leis: o portal que não responde fecha naquela noite, em vez de gastar 60 segundos por norma, e o que não entregou nenhuma página sai no aviso
  da segunda noite (`contato/leis_fontes.py`, `contato/leis_conferencia.py`).
- Nenhum banco, tabela ou migração nova. Na publicação, a função do banco entra antes da função da conferência de prorrogação.
- Testes: `tests/test_encaixe_gabarito.py`, `tests/test_pedido_pelo_catalogo.py`, `tests/test_prorrogacao.py`, `tests/test_situacao_do_contrato.py`,
  `tests/test_norma_que_nao_abriu.py` e `tests/test_leis_guardadas.py`.
