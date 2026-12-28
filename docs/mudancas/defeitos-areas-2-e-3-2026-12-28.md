## Sem tag, 28/12/2026 (branch defeitos-areas-2-e-3-2026-12-28)

- A procura de compras parecidas lê até 2.000 letras do pedido, e só linhas inteiras (eram 500, cortadas onde caísse). Quando sobra linha, a página diz
  quantas leu das que o pedido tem. O limite do envio do formulário subiu junto (`TAMANHO_DA_LISTA_DAS_COMPRAS`), e a barreira do CPF passou a olhar o corte novo.
- `regras_da_publicacao.py`: o número do edital, do processo, do pregão e do SEI é achado pelo nome dele no alto da capa, em qualquer jeito de escrever a
  linha, e só o número muda. Uma data na mesma linha não é lida como número.
- `ficha_guardada.py`: a caixa das frases não marca mais a linha cujo complemento não é da compra ("Vigência do registro de preços"), e mostra as frases do
  próprio dado que não apareciam ("vigência contratual", "O prazo do contrato é de"). Das 48 linhas de outro assunto da medida, as marcadas caem de 35 para 3.
- `documentos_do_processo.py` e `tela_do_documento.py`: com o limite de tentativas do dia batido, "Descartar e escrever de novo" some da página, e o pedido
  que chega assim mesmo não muda nada. Vale também para escrever uma parte de novo.
- Teste novo pela página: a etapa que acabou recusa o responsável e o prazo mandados de uma página que ficou aberta.
- Sem mudança no banco.
