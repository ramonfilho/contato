## Sem tag, 28/12/2026 (branch trigesimo-sexto-lote-36-2026-12-28)

Junta os documentos em PDF com os avisos de prazo (#444) e a escolha do item do pedido (#483) em cima do lote 35 (#481). O que cada pacote faz está na nota dele. Aqui fica o que só a junção mudou.

**O item que a pessoa escolheu só troca com um clique dela.** Quando ela escolhe um item e depois muda o texto da linha, o item continua, e a resposta do modelo para o texto novo vira uma sugestão
embaixo dele, com o botão "Trocar por este item". Se o modelo não responde, a linha diz: "Confira o item desta linha, porque o texto mudou depois da sua escolha." O texto que já tem resposta guardada
também vira sugestão, sem pagar de novo. Isso vale para o item que veio de Procurar outro, para a página que voltou com erro e para o rascunho aberto de novo. O item que só o sistema sugeriu, ou o da
linha que ela deixou em branco, não passa para o texto novo (`contato/tela_estatica/tela.js` e `_escolher_pelo_modelo`, em `contato/tela_do_piloto.py`).

**A compra sem data abre as páginas dela.** A data vazia, ou gravada com um texto que não é data, derrubava a lista e a página da compra. Agora o tempo some da frase, ou a página diz "em data não
registrada", e nenhum prazo é inventado. O documento do pedido marca a data como o que falta. A espera pelas perguntas do preço não segura a compra que não tem de onde contar
(`contato/avisos_da_compra.py`).

**A linha da pesquisa de preços fica no lugar quando o preço chega.** A interface monta as tabelas depois da conta da rolagem, e elas crescem 48 pixels. A conta agora é refeita antes de a janela ser
pintada, e um clique dado nesse intervalo acha a linha certa (`contato/tela_estatica/compra.js`).

**Uma operação do banco pode chamar outra nos testes.** A fonte direta, usada nos testes e no ensaio local, espera a operação de outra linha de execução, e não mais a dela mesma.
