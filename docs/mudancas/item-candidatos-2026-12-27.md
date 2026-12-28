## Sem tag, 27/12/2026 (branch item-candidatos-2026-12-27)

**O item certo chega à lista.** Cada uma das 12 mil famílias do Catálogo que algum órgão já comprou ganhou os nomes do dia a dia dela (`contato/dados/nomes_das_familias.txt`, feito por
`scripts/nomes_das_familias.py`). "Pasta de dente" acha DENTIFRÍCIO e "oficina de dança" acha TREINAMENTO - AREA ARTISTICA, sem pergunta nenhuma na hora. Os nomes que o modelo barato diz também
procuram nas compras do país (`contato/compras_por_item.py`), e os pesos da nota foram aprendidos de novo nos 160 pedidos do ajuste.

**A escolha na hora não é mais cortada no teto.** O modelo maior lê dez finalistas em minúscula e responde sem pensar, em 14 pedaços de palavra (`contato/escolha_do_item.py`). O médio é a segunda
leitura, e as três opções aparecem quando o maior não tem certeza, quando as duas leituras discordam ou quando a resposta dele não chega a tempo. Nas 60 compras que viraram estudo, o item
equivalente de primeira passou de 39 para 51, e nos 100 do ajuste de 76 para 81. A régua de 9 em 10 ainda não passou.
