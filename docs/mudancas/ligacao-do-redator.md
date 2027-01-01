## Sem tag, 31/12/2026 (branch ligacao-do-redator)

A escrita nova do termo de referência e do estudo técnico, com as quatro peças num ramo só (`ligacao-contrato`, `ligacao-entrada`, `ligacao-nascimento` e `ligacao-tela`, cada uma com a nota dela). A base é o
`obra-primeira-parte`, e este ramo entra depois dele. Não tem migração. A chave `CONTATO_ESCRITA_DA_COMPRA` nasce desligada, e com ela desligada as páginas e as respostas do sistema são as de antes.

- **O programa que escreve ainda não está aqui.** Há duas versões dele, e a escolha é do Ramon. Ligar a chave antes disso faz o documento nascer sozinho, com o texto do programa de hoje e sem as perguntas.
- **O aviso do texto novo.** Quando o sistema escreve de novo, a página diz por quê. A parte corrigida à mão que não existe mais no texto novo aparece no aviso, com o que estava nela.
- **Confirmar não é mudar.** Quem só confirma a forma que o sistema já tinha sugerido não faz o termo aprovado voltar.
- **O número da versão** do documento segue a conta do ramo da obra, em que cada forma da compra tem as versões dela.
- **O Enviar espera a resposta entrar.** Quando a resposta é recusada, quando outra pessoa respondeu antes ou quando o texto mudou com a página aberta, o documento não vai. A página diz por quê, e o que a
  pessoa escreveu no campo recusado continua nele. `documento.responder` ganhou o campo `sobre`, que é opcional e diz qual texto estava na tela.
- **A resposta muda sempre.** Ela também muda depois de o documento ser escrito de novo, na tabela e no termo. A ficha guarda o texto sem as respostas, e saiu a lista de linhas que fazia isso só para a primeira escrita.
- **O número com palavra.** "3 mil" entra na conta como 3.000. Com "2 dúzias", "3 e meia" ou "50 centavos" o sistema não faz a conta, e a página pede o total.
- **O texto e a tabela têm cada um a sua resposta (01/01/2027).** Quem corrige a frase de uma parte continua mudando o número da tabela dela pelo campo, e o total acompanha. Antes a tabela ficava sem campo.
  Quando o sistema escreve de novo, a frase corrigida continua, e a tabela da parte é a nova.
- **`documento.responder` só diz `gravada` quando a resposta entrou.** A que não tem mais lugar no texto volta em `sairam`, e a página diz isso com o que a pessoa tinha respondido.
- **A resposta dada durante a escrita não se perde.** Ela fica na ficha da compra, com quem a deu, a página mostra, e `documento.terminar` a põe no texto novo. A que não cabe mais aparece na página do texto novo,
  com o que a pessoa tinha respondido. Não tem migração.
- **A opção vale pelo texto que a pessoa leu, e não pelo número.** A mesma pergunta pode ser escrita de novo com as opções noutra ordem. O campo `lida`, opcional, leva a marca do texto.
- **O termo diferente do estudo aprovado** ganha uma frase na página do termo, que some quando os dois voltam a dizer o mesmo. Não pede clique.
- **Pequenos.** "1,200" na quantidade não entra na conta, e a página pede o total. O preço "10,5" sai como "R$ 10,50". A caixa Corrigir não diz mais que foi outra pessoa quando foi a própria, e não para quando só a
  tabela mudou. A página do estudo abre sozinha quando os preços acabam.
- **A prova** está em `tests/test_resposta_durante_a_escrita.py`, `tests/test_resposta_no_documento.py` e `tests/test_perguntas_no_navegador.py`.
- **A exigência da Anvisa sai inteira.** A versão sem inteligência artificial partia a frase na vírgula e juntava só um pedaço.
- **Saiu** a regra que obrigava a passar de novo pela requisição quando a forma muda. O ramo da obra já faz isso, com a chave ligada ou não.
- **A prova do caminho inteiro** está em `tests/test_ligacao_do_redator.py`, com quem escreve inventado e as duas versões da chave.
