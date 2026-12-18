## Sem tag, 18/12/2026 (branch ligacao-plano-compra-contrato-2026-12-18)

- Entra a ligação da linha do plano anual à compra publicada e ao contrato assinado (`contato/ligacao_do_plano.py`), o passo
  13 do sistema 1 do piloto de compras. A base é o ramo do leitor do plano e das compras (PR 155). O órgão é dado, e o
  contrato de qualquer fonte entra convertido para `Alvo` (há a conversão do contrato do Tribunal de Contas de Minas, com a
  unidade da migração 0027 do PR 154, que este ramo não traz: o teste usa o arquivo de 17/12/2026 já convertido).
- A regra não chama modelo de IA. Identificador primeiro (contrato que traz a chave da compra). Depois, comparação por
  secretaria (nomes normalizados: mesma, outra, parecida, desconhecida), palavras do objeto sem plural, valor (o candidato
  acima de 110% da linha sai) e ano. "Certa" exige a secretaria igual nos dois lados e o valor igual ao da linha (1 real), ou
  texto forte de 3 palavras. Sinal mais fraco fica como "dúvida", com o motivo em JSON, no máximo 5 por linha e por tipo.
  Nada incerto é gravado como certo.
- Tabela nova `ligacao_do_plano_anual` no arquivo de esquema do piloto (ainda não é migração, como as outras cinco) e a
  consulta `situacao_das_linhas`, que o painel do plano vai ler: secretaria do plano, estado (contrato, compra, em dúvida,
  sem ligação) e se a data desejada já passou.
- Medido nas 580 linhas de Contagem de 2026, com as 50 compras de pregão eletrônico gravadas e os 235 contratos de 2026 do
  Tribunal: 1 linha com contrato certo, 7 em dúvida, 572 sem ligação, nenhuma por identificador (nenhuma fonte gravada
  traz o plano na compra nem a compra no contrato), nenhuma com compra. Limites: 427 linhas vêm sem secretaria (passo 12), a
  linha do plano é uma categoria ampla, e só 50 das 70 compras de uma das 13 modalidades estão gravadas.

**Continuação (18/12/2026): contratos do Portal e leitura por IA**

- Segunda fonte de contrato: `alvo_do_contrato_do_portal` converte o contrato da consulta pública do Portal e leva a chave da
  compra. Gravadas 2 páginas (100 de 308 contratos de Contagem em 2026), com pausa entre os pedidos, identificação genérica e sem
  a rota `api/search`. 13 contratos apontam para as 50 compras gravadas, mas nenhuma linha do plano liga a essas compras. A
  contagem das 580 linhas ficou igual: 1 contrato, 7 em dúvida, 572 sem ligação. Os contratos do Tribunal e do Portal podem ser o
  mesmo contrato (a comparação entre as duas fontes é o passo 7), e aqui não são unidos.
- Compra em dúvida leva o contrato dela como dúvida (antes o contrato nem aparecia). O caminho `modelo` entrou no esquema.
- `contato/leitura_da_ligacao.py` lê por IA as linhas sem ligação certa: 403 das 580 têm ao menos um candidato (média de 2,8). O
  pedido leva a linha e até 5 candidatos, a resposta é JSON com veredito (certo, duvida, nenhum), candidato e motivo, e cada
  linha tem uma chamada com o documento `id_pca#item` e o passo `ligar_plano`. Nenhum modelo foi chamado: os testes simulam a
  resposta. O fio com o gateway (`chamada_pelo_gateway`) usa `contato.modelo.chamar` e o registro do PR 153, e só roda depois
  que o PR 153 entrar. A instância precisa desta seção (o campo `formato` não vem do TOML, por isso a resposta é lida como texto):

      [modelo.tarefas.ligar_plano]
      modelo = "claude-haiku-5-5"
      max_tokens = 1024
      esforco = "low"
      tipo = "leitura"

- Custo estimado das 580 linhas (580 pedidos, uns 1.600 caracteres cada mais um bloco fixo de 791), Haiku 5.5, que está na tabela
  de preços do PR 153 (conferida em 06/11/2026), sem cache de prompt: 462 mil tokens de entrada a 3 letras por token (346 mil a 4
  letras, 554 mil a 2,5), 70 mil de saída (120 por chamada, suposição). Preço normal US$ 0,08 (0,07 a 0,09), em lote US$ 0,04
  (0,03 a 0,05). Com Sonnet 5.5 seria US$ 1,62 normal e US$ 0,81 em lote. Estimativa: o tamanho real em tokens só sai da contagem do
  modelo, e a taxa de acerto da leitura não foi medida (sem chamada).
- Nada foi publicado, migrado nem provado na nuvem.
