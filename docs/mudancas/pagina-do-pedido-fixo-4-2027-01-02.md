## Sem tag, 02/01/2027 (branch pagina-do-pedido-fixo-4-2027-01-02)

- A pergunta "Campos X e Y não preenchidos" só cita o que a pessoa preenche nesta página. Do edital em diante, a verba que só se lê não entra mais nela (`porPreencher`, em `contato/tela_estatica/compra.js`, e `trocar_endereco`, em `contato/endereco_e_motivo.py`).
- O botão "Completar o pedido" só leva ao campo que a pessoa preenche ali, e some quando não sobra nenhum, na página do pedido e na lista Compras. No lugar dele fica "O PDF ainda não sai. Falta preencher: Verba." (`se_preenchem_no_pedido`, em `contato/tela_da_compra.py`, e `tem_o_que_completar`, em `contato/baixar_documentos.py`).
- Não há migração.

Prova: `tests/test_papel_so_sai_completo.py`, e a página aberta no motor do Safari nas etapas 2 a 9.
