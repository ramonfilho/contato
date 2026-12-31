## Sem tag, 31/12/2026 (branch ligacao-do-redator)

A escrita nova do termo de referência e do estudo técnico, com as quatro peças num ramo só (`ligacao-contrato`, `ligacao-entrada`, `ligacao-nascimento` e `ligacao-tela`, cada uma com a nota dela). A base é o
`obra-primeira-parte`, e este ramo entra depois dele. Não tem migração. A chave `CONTATO_ESCRITA_DA_COMPRA` nasce desligada, e com ela desligada as páginas e as respostas do sistema são as de antes.

- **O programa que escreve ainda não está aqui.** Há duas versões dele, e a escolha é do Ramon. Ligar a chave antes disso faz o documento nascer sozinho, com o texto do programa de hoje e sem as perguntas.
- **O aviso do texto novo.** Quando o sistema escreve de novo, a página diz por quê. A parte corrigida à mão que não existe mais no texto novo aparece no aviso, com o que estava nela.
- **Confirmar não é mudar.** Quem só confirma a forma que o sistema já tinha sugerido não faz o termo aprovado voltar.
- **O número da versão** do documento segue a conta do ramo da obra, em que cada forma da compra tem as versões dela.
- **Saiu** a regra que obrigava a passar de novo pela requisição quando a forma muda. O ramo da obra já faz isso, com a chave ligada ou não.
- **A prova do caminho inteiro** está em `tests/test_ligacao_do_redator.py`, com quem escreve inventado e as duas versões da chave.
