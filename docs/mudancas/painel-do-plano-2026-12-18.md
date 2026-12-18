## Sem tag, 18/12/2026 (branch painel-do-plano-2026-12-18)

**A tela do piloto de compras passa a mostrar o plano anual por secretaria, com o que virou compra, o que virou contrato e o que está atrasado, e a exportar a tabela para planilha.**
Itens 10 e 11 do cartão do sistema 1, 18/12/2026: "Mostrar o painel do plano por secretaria, com o que virou compra, o que virou contrato e o que está atrasado." e "Exportar a tabela do painel para planilha." O painel e o detalhe liam dados de exemplo e agora leem o banco, pelas operações `painel.plano` e `painel.detalhe`.

- A situação da linha é uma só: com contrato, com compra publicada ou "Sem compra encontrada". Nunca aparece "não comprada".
- Só a ligação com prova escrita conta como "virou compra" ou "virou contrato". Candidato em dúvida (por palavras e valor) nem sai do banco: não entra em contagem, total, filtro nem planilha, e a linha que só tem candidato aparece como "Sem compra encontrada". A tela não mostra o candidato nesta versão.
- "Atrasada" é marca à parte, conforme o desenho do item 9 ("se passou da data desejada sem compra"): data desejada anterior a hoje e nenhuma ligação certa. Linha só com candidato em dúvida também conta, porque não tem prova.
- Lê toda ligação vigente, de qualquer regra, então ligação nova de outro pacote aparece sem mudar a tela.
- Cada secretaria vê só as linhas dela e o setor central vê tudo, inclusive as linhas sem secretaria. A planilha (`/plano-anual/exportar`) segue a mesma regra e o mesmo filtro da tela, em CSV com ponto e vírgula ou em XLSX (`?formato=xlsx`), e traz o total por secretaria (no fim do CSV e na aba "Totais" do XLSX). O XLSX tem cabeçalho fixo, datas e valores em formato de data e de número, e o texto vai como texto com a mesma aspa do CSV contra fórmula. Ele é escrito por `contato/planilha_xlsx.py` só com a biblioteca padrão (zipfile), então nenhum pacote entra e o tamanho da função não muda.
- O resultado do plano na busca tem link para o detalhe, que mostra as compras e contratos ligados com a prova.
- No custo de IA, um cartão com uma chamada diz "1 chamada" (dizia "1 chamadas").
- Na tela de celular, a tabela "Por secretaria" vira um cartão por secretaria com todas as situações, e os campos de data e os botões de exportação não passam da borda.

`scripts/imagens_do_painel.py` sobe a tela num banco local de teste e tira as imagens. A secretaria e as ligações extras dele são inventadas só para o ensaio.
