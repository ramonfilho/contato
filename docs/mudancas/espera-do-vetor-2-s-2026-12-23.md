## Sem tag, 23/12/2026 (branch espera-do-vetor-2-s-2026-12-23)

- A espera pelo vetor de sentido do pedido passa de 1 s para 2 s. A espera de 1 s vinha da chamada direta, que repetia o texto. Na página, que
  pede cada texto pela primeira vez, o vetor passou de 1 s em 14 de 33 pedidos, e eles sairiam só pelas palavras, sem aviso na tela.
- Com 2 s a página recebe o vetor em 32 dos 33 (o mais lento levou 1.915 ms). O outro pegou um contêiner frio, que levou 21,7 s.
- O lote de até 64 textos da prova à mão continua com 100 s.
- Testes: `tests/test_vetor_de_sentido.py` e `tests/test_compras_para_escolher.py`.
