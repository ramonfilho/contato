## Sem tag, 27/12/2026 (branch redator-final-2026-12-27)

- As quatro frentes do redator num ramo só: a junção dos documentos (um valor, uma regra por assunto, frase inteira), as perguntas à secretaria, o valor em reais na nuvem e a
  escrita na nuvem com a troca de um dado por clique. A escrita usa o Opus 5.6, e a pesquisa das perguntas usa o Sonnet 5.6.
- A parte do valor no estudo é sempre do programa (`contato/valor_preliminar.py`). Com três preços de cada item ela traz o total. Sem eles, traz o previsto na linha do plano anual, dito
  como previsão, e a faixa das compras parecidas de cada item, que agora também vem do banco da nuvem (`pesquisa_de_precos.preliminar`, campo `perto`).
- A página Complete o pedido e a página da compra mostram o mesmo bloco: até três perguntas e a lista do que o sistema já preencheu. O botão confirma tudo o que está na tela.
- O que está no pedido vence a conta do sistema: a sugestão do raticida dizia 625 porta-iscas, e o pedido comprava 800. Agora ela diz os 800 e quanto cabe a cada um (`perguntas_da_compra._no_pedido`).
- A estimativa sem documento sai escrita como "estimativa do sistema", também no aviso do documento, e a pergunta concorda com o nome: "Quantas piscinas esta compra atende".
- Quem confirma o pedido antes de a linha do plano anual chegar segue na hora, e o estudo começa. A linha espera na página da compra, com o botão Confirmar a linha, e entra sozinha quando o sistema a acha (`etapas_da_compra.o_que_completa`, `tela_da_compra.linha_que_falta`).
- O edital lê o termo aprovado como está gravado. Nada do que a IA ou a pessoa escreveu muda sem um clique.
