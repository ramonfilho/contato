## Sem tag, 31/12/2026 (branch plano-pelo-portal-nacional)

**O plano anual vem só do portal nacional (PNCP), e nenhum programa baixa mais o PDF do portal da prefeitura.**

- O motivo: o robots.txt de `portal.contagem.mg.gov.br` proíbe `/arquivos/` e `/imgeditor/` (lido em 31/12/2026). O PDF de 2027 está na primeira, e o de 2026 na segunda.
- A rotina do plano continua lendo o ano corrente e o seguinte no portal nacional, e grava o ano, a linha, o texto, o valor e o código do grupo. Medido em 31/12/2026: 580 linhas de 2026 e 510 de 2027, publicadas em 22/12/2026.
- A secretaria: a operação nova `secretaria_do_plano.do_portal` anota a que o portal nacional traz. A linha que vem sem ela mantém a que o banco já tinha, e a que nunca teve fica com o motivo escrito. Nada do que foi lido do PDF de 2026 se apaga.
- O plano revisado: a linha que saiu fica no banco com a data. A resposta traz `mudaram_de_classe`, com as linhas cuja secretaria veio do PDF e que mudaram de classe depois. Uma pessoa confere essas.
- O que o portal nacional NÃO traz: a secretaria de 427 das 580 linhas de 2026 e das 510 de 2027, e o número da demanda (DFD) de todas. O `grupoContratacaoCodigo` (28-2027) é o identificador da futura contratação. Ele é diferente da demanda nas 1.090 linhas, e 156 dos 208 códigos de 2027 são também o número de outra demanda.
- **A trava (01/01/2027):** o plano que traz a secretaria em metade das linhas ou menos ainda não chegou para a tela Complete o pedido (`_ano_do_plano`, em `contato/complemento_do_pedido.py`). Ela segue no último plano que chegou, com o aviso, e passa ao novo sozinha quando a secretaria das linhas entra no banco. Medido no banco de teste, com um pedido para cada uma das 510 linhas de 2027. Antes da trava, 510 saíam "fora do plano" de 2027, sem aviso. Com ela, os 510 usam 2026 com o aviso, e 234 ganham uma linha sugerida. Com a secretaria de 2027 no banco, os 510 usam 2027, e 462 ganham linha.
- O aviso de que o plano do ano ainda não está no sistema sai também quando nenhuma linha serve. Antes, 16 dos 510 pedidos ficavam sem ele.
- A secretaria de 2027 precisa vir num arquivo entregue pela prefeitura, e a operação `secretaria_do_plano.gravar` já o aceita.
- `contato/plano_anual.py` ganha `procurar_demanda`: o número da demanda sem o ano vale para o ano da compra, e o de outro ano volta dito como `de_outro_ano`, com as linhas dele. O formato das demandas é o de `contato/demanda_no_plano.py`.
- Saíram a leitura da página de transparência, o download do PDF e a fila de recusas `pdf_do_plano`. `contato/plano_pdf.py` fica, porque lê o arquivo entregue.
- Sem migração. A função dos leitores e a do banco sobem juntas.
