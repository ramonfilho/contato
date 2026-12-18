## Sem tag, 18/12/2026 (branch ligacao-por-secretaria-2026-12-18)

Item 9 do piloto de compras: a leitura que liga a linha do plano por secretaria. Parte do ramo do PR 177 e traz o ramo do PR 179 dentro, porque a numeração das migrações não aceita salto (a 0012 é dele).

**Para que serve.** Pela prova escrita ligam 3 das 580 linhas do plano de 2026 de Contagem, e a comparação por palavras dá 20 linhas com candidato e erra a maioria. O texto da linha é só o nome da classe em 576 das 580.

**O que muda.**
- `contato/plano_pdf.py` e `contato/secretaria_do_plano.py` leem e gravam o tipo de contratação (408 novas, 142 prorrogações, 21 renovações e 9 nulas) e a prioridade, que só o PDF do plano traz. O item que o portal já trazia com secretaria agora retira da lista a linha do PDF de mesmo número. Antes ele podia retirar a de outro item do mesmo valor.
- `contato/ligacao_por_secretaria.py`: um pedido por secretaria com todas as linhas e todos os alvos dela, e um pedido à parte para o alvo sem secretaria no dado. Entram os contratos de anos anteriores que valeram em algum dia do ano do plano, com o valor dividido pelos anos da vigência. A resposta é conferida contra o pedido, e o que não confere é recusado.
- Tudo é gravado como `situacao = duvida` e `como = modelo`, com o grau (alto ou provável) e o motivo. A ligação pela prova escrita nunca é tocada. Sem DELETE.
- Migração 0013: duas colunas em `secretaria_do_item_do_plano` e a tabela `leitura_da_ligacao_por_secretaria`, que evita ler de novo o pedido que não mudou.
- Função do banco: `ligacao_por_secretaria.pedidos`, `.pedido`, `.gravar` e `.da_linha`. Ela não chama modelo. `ligacao_pela_prova.contar` ganha `com_leitura`.
- `ligacao_por_candidato` não volta a propor o par que a leitura já julgou.

**Medido nos dados da captação, e não no banco do piloto** (817 compras e contratos de Contagem, leitura feita numa sessão, sem chamada paga): 159 das 580 linhas ligam (78 de grau alto e 81 prováveis), que somam R$ 1.271,6 milhões dos R$ 1.643,5 milhões do plano. Nas 20 ligações sorteadas e conferidas, 11 foram confirmadas, 9 ficaram sem confirmação e nenhuma estava comprovadamente errada. Das 11 confirmadas, 9 são das 9 de grau alto da amostra. Quem conferiu foi quem leu. Os pedidos que este código monta com os mesmos dados são 30, somam cerca de 276 mil tokens estimados e contêm 326 dos 329 pares ligados (157 das 159 linhas).

**Fora daqui.** Nenhuma rotina chama a leitura à noite: a chamada paga espera a decisão do Ramon. O valor do termo aditivo do ano não está no banco do piloto, e a leitura da sessão usou esse dado. A medição com as 269 compras do banco do piloto espera a publicação do PR 180.

**Como se prova.** `pytest tests/test_ligacao_por_secretaria.py`, sem rede e com a resposta de quem lê simulada. Na nuvem, depois de publicar: gravar de novo a secretaria do plano (para preencher o tipo de contratação), chamar `ligacao_por_secretaria.pedidos` e gravar a leitura de um pedido. Nada foi rodado na nuvem.
