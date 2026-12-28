## Sem tag, 27/12/2026 (branch item-candidatos-2026-12-27)

**O item certo chega à lista.** Cada uma das 12 mil famílias do Catálogo que algum órgão já comprou ganhou os nomes do dia a dia dela (`contato/dados/nomes_das_familias.txt`, feito por
`scripts/nomes_das_familias.py`). "Pasta de dente" acha DENTIFRÍCIO e "oficina de dança" acha TREINAMENTO - AREA ARTISTICA, sem pergunta nenhuma na hora. Os nomes que o modelo barato diz também
procuram nas compras do país (`contato/compras_por_item.py`), e os pesos da nota foram aprendidos de novo nos 160 pedidos do ajuste.

**A primeira escolha chega em 1 segundo, e a segunda leitura vem depois.** O modelo maior lê dezesseis finalistas que o banco separa sozinho e responde sem pensar (`contato/escolha_do_item.py`,
escolher). A página põe a escolha na linha e faz outro pedido, em que o modelo médio lê a lista com os nomes que o modelo barato disse (conferir). Quando ele diz outro item, a linha ganha as opções,
e só se a pessoa ainda não mexeu nela. Nas 60 compras de estudo o acerto de primeira foi de 39 para 51 e nos 100 do ajuste de 76 para 84, com até 1 centavo de dólar no pior caso.

**A busca no Catálogo faz metade das idas ao banco** (`contato/encaixe_no_catalogo.py`), com a mesma lista de antes. Os nomes do dia a dia vão do pacote para as tabelas das compras por item, na
carga semanal do Catálogo (`compras_por_item.nomes`), e a função não lê mais o arquivo ao acordar.
