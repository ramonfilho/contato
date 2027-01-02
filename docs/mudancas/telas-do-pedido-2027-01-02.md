## Sem tag, 02/01/2027 (branch telas-do-pedido-2027-01-02)

**Quem avança com a página do pedido aberta desde antes dos preços vê, pelo nome, o que não foi gravado.**

- O caso: a pessoa deixa a página aberta na etapa 1, a compra chega aos preços por outra aba ou por outra pessoa, e ela clica em Avançar. O endereço, o motivo e o que ainda estava vazio são gravados, como na página de hoje nessa etapa.
- A data, as entregas, o prazo, os tamanhos, o plano, a verba e a compra que serve de modelo não mudam mais ali. Os que ela escreveu diferente do que vale aparecem num aviso no alto da página, com o que ela escreveu (`_que_nao_mudam_mais` e `_aviso_do_que_nao_mudou`, em `contato/tela_do_complemento.py`).
- Sem nada diferente, a página segue adiante, sem aviso. Só a tela muda, sem migração.
