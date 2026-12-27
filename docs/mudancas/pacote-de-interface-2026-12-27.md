## Sem tag, 27/12/2026 (branch pacote-de-interface-2026-12-27)

O pacote de interface nas telas do sistema de compras, primeira parte: o que vale para todas as telas. Ele entra depois dos pacotes 431 e 432.

- O pacote (`interface.js` e `interface.css`, versão 1.0.1, cópia fiel do repositório pacote_interface) entra pela base comum, e a tela nova já nasce com ele. O alto de `contato/tela_visual.py` diz como usar cada comportamento.
- Todo botão, link do menu e busca responde na hora do clique: fica cinza, com uma roda girando, e o segundo clique não faz nada. A troca de página que demora mais de 0,3 segundo mostra o desenho cinza.
- Em Abrir pedido, a espera do último item aparece no próprio botão, com o texto "Procurando o item". Antes, a página esperava e só uma frase pequena dizia isso.
- O erro sai embaixo do campo, quando a pessoa deixa o campo ou envia, e com vários erros uma caixa no alto leva a cada um. O erro que só o servidor acha também volta no campo dele.
- O pedido aberto e a mudança no usuário ganham um aviso com o número ou o nome, e o caminho até o que foi gravado. Em Usuários, o aviso traz o botão Desfazer. O aviso não volta quando a página é recarregada.
- O Novo pedido guarda um rascunho sozinho, com todas as linhas e o item escolhido. Texto com cara de CPF não fica guardado, e quem sai do sistema apaga o rascunho.
- O pedido enviado de novo depois de uma queda leva o mesmo número, e o banco devolve o que já gravou.
- A sessão avisa um minuto antes do fim e oferece mais 8 horas (`POST /renovar`). O acesso é lido de novo no banco, e quem foi bloqueado não renova. Quem entra de novo cai na página em que estava.
- "Procurar de novo" só acende quando o pedido mudou. O dia do filtro de Custo de IA se escreve 31/12/2026 também num computador em inglês.
- Nenhuma letra fica abaixo de 14, e todas seguem o tamanho escolhido no navegador. No celular, o botão de texto comprido e o nome de arquivo sem espaço não esticam mais a página.
- A prova das telas (`scripts/prova_das_telas`) roda no GitHub quando a mensagem do commit traz `[telas]`.
