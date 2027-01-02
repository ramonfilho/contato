## Sem tag, 01/01/2027 (branch tres-ajustes-do-complemento)

**Três ajustes em Complete o pedido, aprovados pelo Ramon. Nenhuma IA muda, e não há migração.** O ramo sai do PR 529.

- **O endereço da entrega e o motivo mudam até a compra ficar pronta para publicar.** Da pesquisa de preços em diante, a rota `/completar` mostra só os dois, e a página da compra ganha o botão Mudar o endereço ou o motivo.
  O dia, o prazo, as entregas, os tamanhos e o plano continuam fechados na pesquisa de preços. A operação nova é `complemento.trocar_endereco` (`contato/endereco_e_motivo.py`).
- **O documento já aprovado não muda sozinho, e a página diz qual é.** A página que troca os dois lista os aprovados e os que estão com quem aprova. Depois da troca, a página da compra mostra, embaixo do endereço e do motivo,
  cada documento enviado quando o dado era outro, com o que valia. O endereço novo entra na ficha da compra, e por isso o termo aprovado que diz o de antes segura o edital até alguém o devolver ou dizer que está certo
  assim, como já era com os outros dados. O documento do pedido muda na hora, porque ninguém o aprova.
- **O limite.** A publicação acontece fora do sistema. O último ponto que ele vê antes dela são os números do edital gravados (`pode_mudar_o_endereco`, em `contato/etapas_da_compra.py`).
- **A data sugerida cai em dia útil.** É a parte da data do commit 12c45b1f, do PR 523 (nota em `acertos-da-virada.md`). O texto novo sobre PIS e Cofins daquele commit ficou de fora. Um pedido aberto em 04/01/2027 sugere 05/04/2027, uma segunda-feira.
- **O item do plano anual aparece na resposta, sem IA** (`contato/demanda_no_plano.py`, com a parte do PR 516 que acha o número. A verba e a pergunta à IA daquele PR ficaram de fora).
  Com o número da demanda (DFD), a pergunta vira "Está no plano anual de 2027, no item 106?", com a citação, o valor previsto e o sim marcado. Sem ele, até três itens da secretaria aparecem como lugares possíveis, pela classe
  do Catálogo Federal e pelas palavras do pedido, e nenhum vem marcado. Quando nada serve, a página diz que não encontrou.
- Só é certeza a demanda da própria secretaria, do ano da compra, com todos os itens no banco e com o valor do PDF. A de outro ano é lugar possível. O número que não se acha não vai a papel nenhum.
- `ler_demanda`, em `contato/plano_anual.py`, lia "517 de 2026" como 517 do ano da compra e "630 e 517" como 630. Agora o ano escrito nunca se perde, e dois números no campo não são lidos.
- O mapa da demanda para o item (`contato/dados/demandas_do_plano.json`) tem só números e vem do PDF já lido em dezembro. Nenhum programa baixa o PDF: quando o plano mudar, alguém entrega o arquivo a `scripts/mapa_das_demandas.py`.
- No celular, o Safari perdia o clique no botão do fim quando a pessoa saía do campo do endereço, porque a página media de novo a altura do motivo (`oMotivo`, em `compra.js`). Agora ela só mede quando o texto muda.
- Medido em 24 compras de 2025 a 2027 que estão no plano, só com as palavras do pedido e sem a classe do catálogo: o item certo aparece entre os possíveis em 9. Por isso a frase de quando não acha diz que a compra pode estar lá com outro nome.

Como se prova: `tests/test_endereco_e_motivo.py`, `tests/test_demanda_no_plano.py`, `tests/test_numero_da_demanda.py` e `tests/test_plano_e_endereco_no_navegador.py`. A função do banco e a tela sobem juntas.
