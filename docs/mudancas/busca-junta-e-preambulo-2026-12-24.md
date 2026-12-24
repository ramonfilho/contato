## Sem tag, 24/12/2026 (branch busca-junta-e-preambulo-2026-12-24)

- A função que reconhece a mesma compra publicada duas vezes, `mesma_compra`, passa de `contato/compras_para_escolher.py` para
  `contato/base_de_leitura.py`. Ela pede mesmo órgão, processo, número, modalidade e registro de preços, ano compatível (até um de diferença) e o
  mesmo objeto, sem o preâmbulo, a menos de espaço, pontuação, acento e caixa. Antes ela pedia 98% das letras iguais. Na dúvida ficam as duas.
- Lote, item, grupo, etapa ou parcela de número diferente nunca junta. O número é procurado no texto inteiro, com o preâmbulo, em qualquer escrita
  ("lote: 1", "LOTE-01", "item 1.2", "2ª etapa").
- A junção acontece antes do corte da lista, na página (20 compras) e na busca do redator (10). A publicação repetida deixa de ocupar vaga.
- O modelo lê o objeto a partir do que a compra comprou: `sem_preambulo` tira o preâmbulo do edital antes do corte de 400 caracteres. Na base de
  24/12/2026 ela muda 28 dos 891 objetos.
- Quando as três respostas do modelo citam compras diferentes, vale a que teve voto de igual e depois a primeira da busca. Antes valia a que chegasse
  primeiro. O veredito não muda.
- A tela da escolha e o redator leem o objeto inteiro da compra de Contagem, sem CPF, em vez da cópia de 400 caracteres. A cópia também passa a ser
  limpa antes do corte. A de outro órgão continua com o texto que veio na lista, porque ela não está neste banco.
- Nenhum banco, tabela, migração ou recurso novo na nuvem.
- Testes: `tests/test_compras_para_escolher.py` e `tests/test_juiz_da_base_de_leitura.py`.
- Teste: `tests/test_entrega_do_edital_de_fora.py` espera a terceira pergunta ao modelo, que às vezes caía na conta do teste seguinte (2 falhas em 25 na linha principal).
