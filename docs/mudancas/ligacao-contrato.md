## Sem tag, 31/12/2026 (branch ligacao-contrato)

O formato único em que o termo de referência e o estudo técnico chegam ao sistema, e o conversor que o monta (`contato/escrita_da_compra.py`). É a primeira peça da ligação do programa que escreve com o
sistema, e serve às duas versões dele. Este ramo sai do `obra-primeira-parte` e entra depois dele. Não tem migração.

- **O formato.** Partes, perguntas, sugestões e lugares abertos. O lugar aberto é `[FALTA: x]`, e o nome dele é o que liga a pergunta, a resposta e o texto, nos dois documentos.
- **O nome do lugar** diz sozinho o que falta. "Nome, cargo e matrícula" vira o do gestor e o do fiscal, e o preço de cada item é um lugar por item.
- **A pergunta** traz o que cada opção põe no texto. Na dúvida, a opção pede para a pessoa escrever, e o programa não chuta.
- **A sugestão** fica no texto sem a origem, que vai à parte. Assim ela não sai no PDF.
- **Os quadros fecham.** A linha do total da versão sem inteligência artificial vinha com duas colunas numa tabela de seis. O quadro também diz de que item ele é, para a tela o mostrar no lugar.
- **A resposta** já dada entra na escrita nova, e a pergunta respondida não volta.
- **Desligado.** Nenhuma tela e nenhuma função chama o arquivo ainda. A chave e os dois limites de perguntas são valores de configuração.
