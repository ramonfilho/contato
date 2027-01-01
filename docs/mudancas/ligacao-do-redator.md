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
- **A exigência da Anvisa sai inteira.** A versão sem inteligência artificial partia a frase na vírgula e juntava só um pedaço.
- **Saiu** a regra que obrigava a passar de novo pela requisição quando a forma muda. O ramo da obra já faz isso, com a chave ligada ou não.
- **A prova do caminho inteiro** está em `tests/test_ligacao_do_redator.py`, com quem escreve inventado e as duas versões da chave.
