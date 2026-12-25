## Sem tag, 24/12/2026 (branch bancada-da-busca-no-mac-2026-12-24)

- Nasce `scripts/bancada_da_busca`, o programa que mede no Mac o acerto e o tempo da busca das compras parecidas antes de a versão subir (Decisão 233).
- `copiar` monta a cópia da base do dia num banco próprio, na porta 5499, só com as operações de leitura da função do banco, e a confere. A cópia feita à mão em
  24/12/2026 tinha o texto de outra compra em 461 das 704, e agora o número da compra dentro do documento denuncia a troca. A cópia sai com as tabelas limpas,
  porque a recém-carregada deixava o preparo da busca quatro vezes mais lento.
- `medir` roda um commit ao lado do que está no ar, com os mesmos pedidos, e escreve um arquivo com o commit, a base, os números e o resultado contra as réguas.
- O acerto segue a Decisão 117 (entrada 1297 do registro), o certo em 9 de cada 10 pedidos, em dois números separados: as compras reais e as nunca compradas. A
  soma dos dois sai ao lado e não decide nada. A decisão não diz se o certo é estar entre as 3, no primeiro cartão ou já vir selecionada, nem se os pedidos de coisa
  nunca comprada entram na conta. Quando os números levam a vereditos diferentes, o resultado é DEPENDE DA DECISÃO 281, que está com o Ramon, e a trava para.
- Na coisa nunca comprada, o certo é mostrar a parecida, quando o gabarito diz que Contagem tem uma, e responder "nenhuma", quando ele diz que não tem (Decisão 169).
  Quando ele não diz, o pedido é listado como sem gabarito e não conta. A medida em que nenhum pedido conta para com erro e não escreve nada.
- Certa é a compra que deu origem ao pedido ou outra do mesmo objeto que o gabarito diz que vale (Decisão 133). O número só com a de origem sai ao lado.
- Só `compras.py` olha número de publicação na conta do acerto e na procura do que já foi visto. Ele troca cada publicação pela compra dela, pela base do dia e com
  a regra da página do ar. Cada cartão vale pela compra que ele mostra. A outra publicação da certa é a certa, mesmo que o gabarito a tenha deixado à parte, e o
  conjunto novo com esse engano é recusado.
- A conta tira a compra que o gabarito deixa à parte, venha isso no nome ou no valor do campo. O campo que ela não conhece para o programa.
- O conjunto fixo decide se um pacote sobe, pela régua das compras reais, e compara versões. O fecho da busca para o teste de janeiro só sai de conjunto inédito, que
  decide uma versão só. O que já foi visto, por compra e por texto, é procurado ao guardar e de novo em toda medida, nos conjuntos guardados, na lista das usadas e
  em todo JSON da pasta de dados. A regra é a mesma para a compra certa, a que vale e a parecida, e o texto do pedido vale em qualquer campo. O inédito que já foi
  visto mede e não decide, e o arquivo diz por quê. As compras dele ficam só na pasta fechada. `ineditas` conta as que ainda servem.
- `provar` mede um commit que o ar já respondeu, compara pedido a pedido e guarda a calibração da estimativa do tempo.
- O tempo medido no Mac e o estimado para o ar saem separados. A estimativa refaz as buscas da rodada do ar com os pedidos daquela rodada, e não com os do conjunto,
  e a mesma versão tem o mesmo tempo em toda medida. O commit da calibração é medido junto, para a carga do Mac não entrar na conta. O arquivo diz se a versão
  pode subir pela Decisão 238, quando a comparação é com o que está no ar.
- O resultado sai no bloco RESULTADO do texto, que é o que a trava da publicação lê, e no campo `resultado` do `.json`, com o commit. A linha que `--lote` escreve
  guarda a base do commit ("84fd431 sobre 838fd64") quando ela já estava lá.
- Nada muda no código que vai para a nuvem. O mapa dos bancos ganha a ficha `bancada_da_busca`.
- Testes: `tests/test_bancada_da_busca.py`.
