## Sem tag, 02/01/2027 (branch pagina-do-pedido-fixo-4-2027-01-02)

- A pergunta "Campos X e Y não preenchidos" só cita o que a pessoa preenche nesta página. Do edital em diante, a verba que só se lê não entra mais nela (`porPreencher`, em `contato/tela_estatica/compra.js`, e `trocar_endereco`, em `contato/endereco_e_motivo.py`).
- O botão "Completar o pedido" só leva ao campo que a pessoa preenche ali, e some quando não sobra nenhum, na página do pedido e na lista Compras. No lugar dele fica "O PDF ainda não sai. Falta preencher: Verba." (`se_preenchem_no_pedido`, em `contato/tela_da_compra.py`, e `tem_o_que_completar`, em `contato/baixar_documentos.py`).
- "Sim, seguir" sempre segue. O campo que não passa na conferência conta como vazio, e o que a pessoa escreveu volta a ele: tamanhos com a soma errada, data que já passou, endereço curto, várias entregas sem o intervalo, e demanda de outro item do plano (`confirmar` e `_pela_metade`, em `contato/complemento_do_pedido.py`, e `trocar_endereco`). A verba e o item do plano de outra secretaria continuam recusados.
- Mudar a quantidade derruba a confirmação dos tamanhos. A sugestão do sistema se refaz para a quantidade nova. Os números que a pessoa escreveu ficam, e a página pede que ela acerte a soma (`e_a_sugestao`, em `contato/complemento_do_pedido.py`, e `_acertar_as_quantidades`, em `contato/troca_do_item.py`).
- A divisão que não soma a quantidade do pedido não sai em documento nenhum (`no_formato` e `tamanhos_no_papel`).
- Depois dos preços, o envio sem o nome do botão e a data que não é data não quebram mais a página.
- Não há migração.

Prova: `tests/test_papel_so_sai_completo.py`, e a página aberta no motor do Safari nas etapas 2 a 9.
