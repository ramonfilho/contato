## Sem tag, 31/12/2026 (branch orcamento-de-2027)

A compra que se assina em 2027 passa a sugerir a verba com o orçamento de 2027. A lei ainda não saiu em lugar de acesso automático, e até lá vale o projeto dela (Projeto de Lei 019/2026). Não há migração.

- **O arquivo guarda os dois anos** (`contato/dados/dotacoes_de_contagem.json`). Cada um diz se é a lei ou o projeto, a data, a origem e o total. O projeto tem 1.322 dotações e soma R$ 4.476.326.095. A soma
  bate com o total do PDF, com os 30 órgãos do Anexo 9 e com as 55 unidades dos quadros. O órgão 133 é o Iprevicon, que em 2026 era parte da Administração.
- **A carga compara linha por linha.** Antes ela só olhava a quantidade e a soma, e uma emenda que trocasse códigos ficaria de fora. A lei troca o projeto mesmo com menos linhas: a linha que saiu vai para o
  ano negativo (-2027), porque o usuário do ar não apaga. O arquivo vazio, ou que não soma o que declara, é recusado antes da primeira gravação.
- **A tela diz que é o projeto.** Na parte da dotação sai "O código está no projeto da lei do orçamento de 2027, e a lei publicada pode mudar.". A frase é refeita a cada abertura, continua depois que o
  modelo responde e some quando a lei entra.
- **O código de 2026 que saiu é reconhecido** enquanto a pessoa escreve e quando ela volta à página. A verba já confirmada não muda.
- **A compra antiga só sugere o código que o orçamento do ano ainda tem.**
- **Quando a lei sair, o comando é um só**, e está no começo de `contato/orcamento_da_prefeitura.py`. Ele lê o PDF, confere, troca o arquivo e mostra o que mudou em relação ao projeto.
- **Medida no Mac.** Em 28 dos 30 casos da medida da verba o código certo continua em 2027. Nas 3 rodadas com o modelo, ele ficou entre as três opções em 19 desses 28, e em 64 das 84 rodadas.
- **Para conferir com a prefeitura:** o projeto de 2027 dá à ação 2111 da Saúde o nome que a 2112 tinha na lei de 2026, e à 2112 o da 2111. O gasto previsto em cada número segue parecido com o de 2026. Na
  Educação, a 2218 e a 2219 também trocaram de nome. O sistema mostra o que o projeto diz.

Testes: `tests/test_orcamento_do_ano.py` e `tests/test_orcamento_no_navegador.py`.
