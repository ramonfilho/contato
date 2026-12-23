## Sem tag, 23/12/2026 (branch tribunal-minas-caixa-vazia-2026-12-23)

**A visita diária ao Tribunal de Contas de Minas abre o portal de novo, uma vez, no dia seguinte ao da caixa vazia.**
Decisão 154 do Ramon, 23/12/2026: "154, sim." Ela muda a regra de 11/12/2026 de nunca recarregar a página.

- Em 23/12/2026 a página do teste de robô, que fica em outro servidor do Tribunal, não carregou. O aviso mandava o Ramon
  resolver um teste que não existia, e a rotina ficaria parada até alguém recarregar a aba.
- A situação nova `caixa_do_teste_vazia` separa esse caso do teste na tela. O programa só confere se o quadro ainda está
  na página em branco em que nasce, e nunca lê o teste.
- Na primeira rodada do dia seguinte, com a caixa ainda vazia por 60 segundos, o portal é aberto uma vez. Essa abertura é a
  entrada do dia. Se a caixa vier vazia de novo, a rotina para e repete no outro dia.
- Com um teste na tela nada muda: o programa não clica, não recarrega e espera uma pessoa.
- A janela de trabalho criada na própria rodada passa a contar como a entrada do dia.
- O aviso do chat, o e-mail de atraso e o runbook dizem o que aconteceu e o que a rotina vai fazer.
