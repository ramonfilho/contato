"""A bancada da busca das compras parecidas: mede no Mac, antes de publicar, o acerto e o tempo de uma versão (Decisão 233, 24/12/2026).

Para que serve: até 24/12/2026 a busca só era medida depois de publicada, e o erro aparecia horas depois. A bancada roda o commit pedido numa cópia da base
do dia, ao lado da versão que está no ar, com os mesmos pedidos e a mesma conta.
O que consome: a base do piloto, só com leitura (copia.py), os conjuntos de pedidos com gabarito, que ficam fora do repositório (conjuntos.py), o modelo de
vetores que a função da nuvem usa (vetores.py) e o modelo que escolhe, pelo programa do Claude no Mac (roda.py).
Quem usa: quem confere uma versão antes de publicar. O arquivo de cada medida entra em vereditos_do_lote_<N>.txt, que o roteiro da publicação lê.
Como se prova: tests/test_bancada_da_busca.py, e o comando provar, que mede uma versão que já esteve no ar e compara com o que o ar respondeu.

O que decide, sempre com a frase do Ramon ao lado no arquivo da medida: o acerto é o certo em 9 de cada 10 pedidos (Decisão 117), com as
compras reais e as nunca compradas em dois números separados. Certa é a compra que deu origem ao pedido ou outra do mesmo objeto que o gabarito diz que vale
(Decisão 133). Na coisa nunca comprada, o certo é mostrar a parecida, quando há uma, e responder "nenhuma", quando não há (Decisão 169). O pedido cujo gabarito
não diz se há parecida é listado como sem gabarito e não conta. Quando os números levam a vereditos diferentes, o resultado DEPENDE DA DECISÃO 281, que está com
o Ramon, e a trava da publicação para. A medida em que nenhum pedido entra na conta para com erro, e não escreve nada. Quem diz que duas
publicações são a mesma compra é a base do dia, num lugar só (compras.py), e nunca a versão medida nem o gabarito. O tempo é o da versão, medido sempre com os
pedidos da última rodada do ar, e não muda com o conjunto. O conjunto fixo decide se um pacote sobe, pela régua das compras reais, e compara versões. O fecho da
busca para o teste de janeiro só sai de conjunto inédito, que é conferido de novo em toda medida e deixa de decidir quando uma compra ou um texto dele aparece em
outro lugar. A trava da publicação lê o bloco RESULTADO do texto, e os mesmos valores saem no campo "resultado" do .json.

Uso, da raiz do repositório, sempre em primeiro plano. Cada chamada para sozinha em até 170 segundos, porque o Claude Code passa para segundo plano o comando
que chega a 180. Quando o trabalho não coube, ela diz isso e sai com o código 4: chame de novo o mesmo comando, e ele continua de onde parou.
  python3 scripts/bancada_da_busca copiar
  python3 scripts/bancada_da_busca ineditas [--gravar]
  python3 scripts/bancada_da_busca guardar --nome <nome> --tipo <fixo ou inedito> --pedidos <pedidos.json> --gabarito <gabarito.json>
  python3 scripts/bancada_da_busca medir --commit <commit> --conjunto <nome> [--lote <N> --pacote <número>]
  python3 scripts/bancada_da_busca provar --commit <commit que esteve no ar> --conjunto <nome> --saidas <saidas.jsonl da rodada no ar>
"""
