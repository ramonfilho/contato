## Sem tag, 02/01/2027 (branch consulta-das-intencoes-2027-01-02)

- A página do estudo técnico diz sozinha se outro órgão está abrindo registro de preços do mesmo item (Decisão 424). O link para o site do governo saiu.
- A cópia das intenções vem dos dados abertos do Compras.gov.br (`contato/copia_das_intencoes.py`). Ela vai na carona do relógio dos pagamentos, às 5 horas, de segunda a sexta. Só quando falha ela tenta de novo às 7, 9 e 11 horas. A falha não segura os pagamentos, e o alarme toca quando a das 11 também falha.
- A procura é pelo código do Catálogo Federal, sem IA (`contato/intencoes_de_registro.py`). Sem ninguém, sai uma frase com a data da consulta. Quando a cópia falhou, a frase diz de quando é a última que deu certo.
- Com alguém, a pessoa responde Entrar ou Não entrar (`contato/tela_das_intencoes.py`). Com a entrega só em outro estado, Não entrar já vem sugerido.
- Passado o prazo, a página e o estudo que ainda está com a secretaria dizem "O prazo para entrar terminou em <data>.". Quem clica Entrar numa que venceu com a página aberta lê a mesma frase, e nada é gravado. O estudo já enviado não muda.
- A resposta vai num quadro do estudo técnico, com a data, o órgão e o número. Na compra que segue sem estudo, ela vai na justificativa (`contato/frases_das_intencoes.py`).
- Antes da migração 0081 as páginas abrem normais, sem a pergunta, com a frase "A consulta a outros órgãos que estão comprando o mesmo item ainda não foi feita.", e o relógio da manhã não pede nada ao governo. Testes em `tests/test_intencoes_de_registro.py`, com respostas de verdade do governo.
- Primeira carga, à mão: `{"op": "intencoes.copiar"}` na função `carga-mapa-compras-leitor`, repetida até a resposta trazer `"completo": true`.
