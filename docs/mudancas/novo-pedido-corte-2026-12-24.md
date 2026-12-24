## Sem tag, 24/12/2026 (branch novo-pedido-corte-2026-12-24)

- Na tela Novo pedido, a tabela ocupa a linha inteira do formulário. Antes ela ficava numa coluna da grade dos filtros, com 207 a 373 pontos de largura, e
  escondia o item do catálogo federal e o campo Trocar por outro item, também num monitor de 1920 pontos.
- O item do catálogo tem até 1.048 letras, e a lista fechada mostra só o começo. Quando ele não cabe, o texto inteiro do escolhido fica embaixo dela.
- A explicação de cada passo, que o estilo da tabela escondia, aparece acima dela. O texto é o mesmo.
- Até 640 pontos de largura, a regra do celular escondia toda tabela, e só o plano anual tinha cartões no lugar. Agora a tabela sem cartões vira blocos,
  com o nome da coluna em cima de cada valor: Início, Novo pedido, Processos, Usuários, Fornecedores e Custo de IA.
- O nome comprido do usuário não vaza mais do topo, e o botão Sair cabe na janela também para a secretaria de nome comprido.
- A palavra muito comprida no título do processo quebra, e não esconde mais o link Compras parecidas.
- Só a função da tela muda. Nenhum banco, tabela, migração ou recurso novo na nuvem.
- Testes: `tests/test_telas_sem_corte_no_navegador.py` (Chromium sem janela, pulado onde ele não está instalado).
