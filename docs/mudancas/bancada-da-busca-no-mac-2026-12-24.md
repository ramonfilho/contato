## Sem tag, 24/12/2026 (branch bancada-da-busca-no-mac-2026-12-24)

- Nasce `scripts/bancada_da_busca`, o programa que mede no Mac o acerto e o tempo da busca das compras parecidas antes de a versão subir (Decisão 233).
- `copiar` monta a cópia da base do dia num banco próprio, na porta 5499, só com as operações de leitura da função do banco, e a confere. A cópia feita à mão em
  24/12/2026 tinha o texto de outra compra em 461 das 704, e agora o número da compra dentro do documento denuncia a troca. A cópia sai com as tabelas limpas,
  porque a recém-carregada deixava o preparo da busca quatro vezes mais lento.
- `medir` roda um commit ao lado do que está no ar, com os mesmos pedidos, e escreve um arquivo com o commit, a base, os números e o resultado contra as réguas.
- O acerto conta a compra que deu origem ao pedido e as outras do mesmo objeto que o gabarito diz que valem (Decisão 133). O número só com a de origem sai ao lado.
- Cada cartão vale pela compra que ele mostra. Que publicações são a mesma compra quem diz é a base do dia, com a regra da página do ar, e não a versão medida.
- A conta tira a compra que o gabarito deixa à parte, venha isso no nome ou no valor do campo. O campo que ela não conhece para o programa.
- O conjunto inédito decide uma versão só. Ele recusa a compra que já foi resposta certa de um pedido, a outra publicação dela, a que vale e já foi usada e o texto
  repetido. O programa acha sozinho os gabaritos em JSON da pasta de dados, e `ineditas` conta as compras que ainda servem.
- `provar` mede um commit que o ar já respondeu, compara pedido a pedido e guarda a calibração da estimativa do tempo.
- O tempo medido no Mac e o estimado para o ar saem separados. A estimativa refaz as buscas da rodada do ar com os pedidos daquela rodada, e não com os do conjunto,
  e a mesma versão tem o mesmo tempo em toda medida. O commit da calibração é medido junto, para a carga do Mac não entrar na conta. O arquivo diz se a versão
  pode subir pela Decisão 238.
- Nada muda no código que vai para a nuvem. O mapa dos bancos ganha a ficha `bancada_da_busca`.
- Testes: `tests/test_bancada_da_busca.py`.
