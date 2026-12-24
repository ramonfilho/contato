## Sem tag, 24/12/2026 (branch busca-junta-e-preambulo-2026-12-24)

- A mesma compra publicada duas vezes no portal entra uma vez só na lista, mesmo com o objeto reescrito. A função `mesma_compra` passa de
  `contato/compras_para_escolher.py` para `contato/base_de_leitura.py` e pede mesmo órgão, processo, número, modalidade e registro de preços, ano
  compatível e 60% das palavras do objeto mais curto, sem as que todo objeto traz (aquisição, secretaria, município). Antes ela pedia 98% das letras
  iguais. Lote ou item de número diferente continua sendo outra compra.
- A junção acontece antes do corte da lista, na página (20 compras) e na busca do redator (10). A publicação repetida deixa de ocupar vaga.
- O modelo lê o objeto a partir do que a compra comprou: `sem_preambulo` tira o preâmbulo do edital antes do corte de 400 caracteres. Na base de
  24/12/2026 ela muda 28 dos 891 objetos.
- Quando as três respostas do modelo citam compras diferentes, vale a que teve voto de igual e depois a primeira da busca. Antes valia a que chegasse
  primeiro. O veredito não muda.
- A tela da escolha e o redator leem o objeto inteiro da compra de Contagem, sem CPF, em vez da cópia de 400 caracteres. A cópia também passa a ser
  limpa antes do corte. A de outro órgão continua com o texto que veio na lista, porque ela não está neste banco.
- Nos 33 pedidos de 23/12/2026, fora do ar, o texto que o modelo lê cresce 2% (de 5.470 para 5.584 caracteres), e o tempo da conta não muda (2 ms).
- Nenhum banco, tabela, migração ou recurso novo na nuvem.
- Testes: `tests/test_compras_para_escolher.py` e `tests/test_juiz_da_base_de_leitura.py`.
- Teste: `tests/test_entrega_do_edital_de_fora.py` espera a terceira pergunta ao modelo, que às vezes caía na conta do teste seguinte (2 falhas em 25 na linha principal).
