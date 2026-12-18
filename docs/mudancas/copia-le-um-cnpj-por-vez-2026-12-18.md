## Sem tag, 2026-12-18 (branch copia-le-um-cnpj-por-vez-2026-12-18)

**A cópia noturna lê a captação um CNPJ por vez e repete com metade da página quando o banco corta a consulta por tempo.**

- Causa medida: a função `carga-mapa-compras-copia` falhou com `QueryCanceled: statement timeout` às 16:01 e 16:02 (9,4 s e 5,5 s de duração, uma única chamada de leitura de 5,0 s no banco da captação), depois do PR 170 publicado às 15:39. Antes, às 14:55 e 14:56, a lista tinha 1 CNPJ e a rodada durou 38,6 s e 27,7 s. A lista de 25 CNPJs numa consulta só passa do teto de 5 s por consulta.
- Conserto: um pedido por CNPJ (o IBGE só no primeiro, para o contrato sem CNPJ não voltar repetido), resultado sem repetição e na ordem da chave, e página que o banco corta repetida com metade das linhas, até 5.
- Medido na nuvem, só leitura: os 25 CNPJs em sequência levam 102 s (Município 71 s em 51 pedidos, os outros 24 de 1,2 a 1,4 s cada). O limite da leitura é 150 s e o da função 420 s.
- Sem mudança de banco, de lista de órgãos nem de tempo.
