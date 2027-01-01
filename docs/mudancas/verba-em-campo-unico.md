## Sem tag, 31/12/2026 (branch verba-em-campo-unico)

**A verba da compra fica num campo só, com uma ou mais verbas, e nenhum documento guarda o código no texto.**

- Troca o jeito do ramo `acertos-da-prova`, em que o código era texto e o programa procurava as cópias dele em cada documento.
- O texto guardado traz a marca `[VERBA DA COMPRA]` (`contato/verba_da_compra.py`). A página, o PDF, a tabela da Previsão de Recursos, o texto para o Sigma e o edital recebem o código na hora de mostrar.
- Complete o pedido: a primeira verba vem com três opções, já com a mais provável marcada. Acrescentar outra verba abre a busca na lista da lei do orçamento, que vem na própria página. Tirar é um clique. A compra aceita até 12 verbas.
- O código sai com a fonte, porque na lei de 2026 há 158 códigos com mais de uma fonte.
- Trocar a verba (`/completar?so=verba`, operação `complemento.trocar_verba`) vale em qualquer etapa em que a compra está com quem escreve. O caminho aparece na página da compra e na parte do documento que diz a verba.
- Quem escreve um código dentro do texto cai no campo, com ele já marcado, e o resto do que escreveu fica gravado. O número que parece verba e que o sistema não lê volta com o texto da pessoa na caixa e com o caminho do campo.
- Depois do sim da CCOAF, a troca leva a compra à requisição, com o motivo. O termo aprovado com a verba de antes volta, já com a nova no texto, e a secretaria só confere e envia.
- A verba que não está na lei do orçamento do banco não é mais sugerida, nem a da folha de pagamento e a de pessoa física. O código inteiro que não está na lei ainda pode ser usado pela busca, com o aviso, porque a lei não traz o crédito aberto depois dela.
- O aviso de que a lei do ano da compra ainda não está no sistema continua na tela depois que o modelo responde.
- A compra de antes passa o código gravado, ou o que está escrito nos documentos dela, para o campo. O que não se lê deixa o campo vazio, e a página pede para escolher.
- O plano anual é uma pergunta de sim ou não. Saem a pergunta ao modelo, as linhas da tela e a operação `complemento.confirmar_linha`. Com o não, a página, o papel e a lista de lembretes dizem que a compra precisa da aprovação do secretário de Planejamento (Decreto 1.316/2024, artigos 13 e 14).
- O motivo da compra não passa por modelo. Ele diz só o que está no pedido, e a página pergunta para que a coisa serve e o que aconteceu.
- A fonte do dinheiro sai da lista oficial, e nunca do que está escrito ao lado do código (`contato/fonte_do_dinheiro.py`). O ano em `33903000/2027` saía na coluna Fonte do PDF. Hoje o leitor do código só aceita como fonte o número que está na lista, e por isso a busca, o texto de cada documento, a compra de antes e o PDF seguem a mesma regra.
- A lista é a da lei do orçamento mais a tabela do Tesouro Nacional (Portaria STN 710/2021, atualizada até a 1.986/2026, 98 códigos). Nas 720 compras publicadas lidas, 329 dizem a fonte, e só a lei recusaria 27 das 51 fontes oficiais delas, quase todas de dinheiro que sobrou de anos anteriores.
- O código que está na lei com uma fonte só a recebe sozinho. Com várias, a pessoa escolhe, e nenhuma vem marcada se ela não escreveu uma delas. O código que não está na lei pede a fonte na lista, e a página avisa. Sem escolha, a verba é guardada sem a fonte, como já era, e a coluna sai em branco.
- No texto de um documento, o número que não é fonte ao lado do código é recusado, com o texto da pessoa na caixa e o caminho do campo.
- A compra de antes que gravou o ano como fonte não o imprime mais. A página da verba pede a fonte que falta.
- Sem migração. A tela e a função do banco sobem juntas. Para voltar atrás basta o código de antes: a primeira verba continua gravada no formato que ele lê, e a marca aparece no texto dos documentos escritos nesse meio tempo.
