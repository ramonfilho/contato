## Sem tag, 27/12/2026 (branch item-candidatos-2026-12-27)

**O item certo chega à lista.** Cada uma das 12 mil famílias do Catálogo que algum órgão já comprou ganhou os nomes do dia a dia dela (`contato/dados/nomes_das_familias.txt`, feito por
`scripts/nomes_das_familias.py`). "Pasta de dente" acha DENTIFRÍCIO e "oficina de dança" acha TREINAMENTO - AREA ARTISTICA, sem pergunta nenhuma na hora. Os nomes que o modelo barato diz também
procuram nas compras do país (`contato/compras_por_item.py`), e os pesos da nota foram aprendidos de novo nos 160 pedidos do ajuste.

**Uma leitura só, com mais do Catálogo dentro (28/12/2026).** O modelo maior lê vinte finalistas, com até 240 letras da descrição de cada um, e responde na hora, sem pensar
(`contato/escolha_do_item.py`, escolher). A segunda leitura saiu, porque nunca trocou o primeiro item nas 60 compras da prova. Pensar antes de escolher foi medido de cinco jeitos e não acertou mais em
nenhum, e a descrição mais comprida acertou. Nos três conjuntos já gastos o acerto de primeira foi de 51 para 55 em 60, de 50 para 51 em 60 e de 84 para 87 em 100, com 1,1 segundo no meio, 2,8 no pior
e 0,99 centavo de dólar no pior caso. Os três serviram para escolher a forma, e só uma prova com compras novas diz o acerto de verdade.

**O serviço certo não cai mais para o fim da lista** (`contato/compras_por_item.py`). "Publicação de editais" virava jornal, porque um material começa pela mesma palavra e mandava todo serviço para
o fim. Agora, quando as compras do país dizem com folga que o nome é de um serviço, a ordem fica como veio.

**A dúvida é a certeza que o modelo diz na mesma resposta, de 0 a 100.** Abaixo de 70 as opções ficam à vista, quando são coisas diferentes. Isso acontece em 47 dos 220 pedidos, e 12 das 27 erradas
ainda saem sem aviso (antes eram ao menos 23 de 35).

**A busca no Catálogo faz metade das idas ao banco** (`contato/encaixe_no_catalogo.py`), com a mesma lista de antes. Os nomes do dia a dia vão do pacote para as tabelas das compras por item, na
carga semanal do Catálogo (`compras_por_item.nomes`), e a função não lê mais o arquivo ao acordar.
