## Sem tag, 18/12/2026 (branch busca-global-e-custo-de-ia-2026-12-18)

**A tela do piloto de compras passa a buscar de verdade em toda a tela e a mostrar o relatório de custo de IA com os números gravados.**
Itens 12 e 13 do cartão do sistema 1, 18/12/2026: "Buscar em toda a tela por objeto, secretaria, fornecedor ou número da compra." e
"Mostrar na tela o relatório de custo de IA por passo, documento, leitura ou redação e modelo." Os dois já existiam na tela com dados de
exemplo (faixa "Dados de exemplo"). Agora leem o banco do piloto, e a faixa saiu dessas duas páginas.

- `contato/busca_do_piloto.py` (novo): a operação `busca.buscar`. Procura o texto, sem acento e sem maiúscula, no plano anual (descrição,
  categoria, número do plano e secretaria), nas compras publicadas (objeto, número da compra com o ano, processo, número no portal e
  unidade) e nos contratos (objeto, fornecedor, CNPJ do fornecedor, secretaria e chave). A permissão vem do banco: as secretarias que o
  usuário alcança são lidas no papel `compras_acesso` (a regra de acesso por linha da migração 0004), e a lista entra no WHERE de cada
  busca. Quem é de secretaria só acha o que é da secretaria dele (plano pela secretaria lida do PDF, compra pela unidade que a publicou ou
  por ligação certa a uma linha do plano dela, contrato pelo nome de secretaria da cópia noturna). Coisa sem secretaria reconhecida só
  aparece para o setor central. Devolve até 25 itens por grupo e o total real.
- `contato/chamadas_de_ia.py`: `relatorio` ganha `por_linha` (uma linha por passo, documento, tipo e modelo, cuja soma é o total), `opcoes`
  (passos, tipos e modelos do período, para os filtros) e os filtros opcionais `passo`, `tipo` e `modelo`. A linha de simulação continua
  fora, como já estava. `contato/lambdas/compras_banco.py` aceita os três filtros novos e a operação `busca.buscar`.
- `contato/tela_do_piloto.py` e `contato/tela_visual.py`: `/busca` mostra os três grupos com link para a fonte quando há, e `/custo-ia`
  (só o setor central, 404 para as secretarias) mostra o total em R$ e em US$, as chamadas, o custo de leitura, de redação e de
  conferência, a tabela com filtros de período, passo, tipo e modelo, e a planilha. O dólar é R$ 5,40, o mesmo do repositório. O custo
  aparece com quatro casas porque uma chamada barata custa frações de centavo, e o total do rodapé é a soma das linhas da tabela.
- `contato/tela_exemplo.py`: saem as chamadas inventadas do relatório. O painel do plano anual segue com os dados de exemplo (item 10).

**Escolhas técnicas, sem custo e sem risco:** a busca não cria tabela nem migração (a permissão é filtro de código sobre a regra de acesso
já existente, para não disputar número de migração com o PR 171), o resultado do plano não leva link porque a página de detalhe do plano
ainda é a de exemplo, e a busca só vê o que o banco do piloto tem.

**O que não muda:** permissão, papel e agenda da AWS (nenhum arquivo do Terraform), a função do banco continua com a lista fechada de operações
(nenhuma aceita SQL), a migração do banco e o site no ar. Realiza a decisão 1076 do registro (relatório de custo na tela) e a de 18/12 às 11:30:16
(custo de IA como planilha), e não muda decisão registrada.

**O que espera a nuvem:** publicar o pacote, e a prova no endereço com os dois usuários de teste. A busca só acha plano, compra e contrato depois
que o PR 170, o 171 e a cópia noturna tiverem gravado esses dados na nuvem.

Testes: `tests/test_busca_e_custo_do_piloto.py` (21 casos, banco de teste com dados inventados, nenhuma chamada de modelo) e
`tests/test_tela_do_piloto.py` (ajustado).
