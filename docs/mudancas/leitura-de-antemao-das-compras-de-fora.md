## Sem tag, 21/12/2026 (branch leitura-de-antemao-das-compras-de-fora)

- O leitor da noite ganha a etapa 4, a leitura de antemão das compras de outros órgãos (Decisão 66, a metade da noite): depois das
  três etapas de Contagem, ele pergunta à captação as compras parecidas com cada compra de Contagem, cada linha do plano e cada pedido
  do dia, e lê no portal federal o edital de cada uma, para a tela de compras parecidas mostrar o texto sem baixar nada na hora. A ordem
  é: as compras de pedido do dia, as 3 primeiras de cada lista, as 15 que a tela mostra e, por último, as que já têm texto mandado pelo
  navegador. O 3 e o 15 ficam em `instancias/compras.toml`, na seção `[leitura_de_antemao]`, com o tempo da etapa por noite (4 horas) e
  a hora-limite (04:40).
- A migração 0036 do banco do piloto cria `objeto_buscado_de_antemao` e `compra_de_fora_a_ler`, e a função do banco ganha seis
  operações `leitura_de_antemao.*`. O PR 234 também traz uma migração 0036: quem entrar depois troca o número para o próximo livre.
- A gravação do texto usa `texto_de_fora.quais_tem` e `texto_de_fora.gravar_da_noite`, que nascem com o PR 234. Sem elas a etapa só
  faz a busca e não manda nenhum pedido ao portal. Sem a tabela `pedido_sem_compra_parecida` (também do PR 234) a etapa segue sem os
  pedidos do dia.
- A recusa do portal (401, 403, 429, 451, 5xx ou página de verificação) para o robô naquela noite e não grava nada que a tela leia. O
  PDF escaneado e o arquivo acima de 20 MiB não vão a serviço pago nem ao OCR: a compra fica anotada com as páginas.
- No Terraform (não aplicado), o papel do contêiner da noite passa a poder chamar a função do banco da captação, e a etapa ganha a
  chave `LEITURA_DE_ANTEMAO_LIGADA`. A mudança só vale depois da publicação.
- Medido em 21/12/2026 com 25 pedidos ao portal de verdade (`scripts/prova_da_leitura_de_antemao.py`): 11 compras de outros órgãos em
  103,3 s, 9,4 s por compra e 8,6 s por arquivo com texto.
