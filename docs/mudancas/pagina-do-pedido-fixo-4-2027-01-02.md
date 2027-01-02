# Página do pedido, a pergunta do Avançar (02/01/2027)

- A pergunta "Campos X e Y não preenchidos" só cita o que a pessoa preenche nesta página. Do edital em diante, a verba que só se lê não entra mais nela (`porPreencher`, em `contato/tela_estatica/compra.js`, e `trocar_endereco`, em `contato/endereco_e_motivo.py`).
- Não há migração.

Prova: `tests/test_papel_so_sai_completo.py`, e a página aberta no motor do Safari nas etapas 2 a 9.
