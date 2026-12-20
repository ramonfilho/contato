## Sem tag, 20/12/2026 (branch compras-de-contagem-pela-lista-2026-12-20)

- A cópia das 03:00 do piloto de compras passa a trazer também as compras de Contagem, lendo da tabela `publicacao` da captação
  (a mesma lista que a captação já lê do Brasil inteiro) em vez do leitor próprio. A função de fora da rede pede à captação a
  operação `compras.ler_do_cliente` e grava no piloto pela operação `compras_do_cliente.gravar`, com as mesmas colunas que o leitor
  gravava. Só entram compras de órgão incluído em `orgao_do_cliente`, e órgão novo da cidade cai em dúvida na mesma noite.
- A migração 0030 da captação guarda o número da compra e a hora de atualização no portal, que o piloto usa na busca por número e
  na releitura de documentos. Valor vazio vindo da captação não apaga o que o piloto já tinha.
- Os relógios das 03:30 e 04:15 do leitor de compras saem, e o tempo máximo da função de cópia sobe de 420 para 600 segundos.
  A operação `compras.ler` fica só para disparo manual. Só vale depois da publicação, e a publicação espera o pacote que faz a
  captação ler credenciamento e concurso.
- A reserva diária do PNCP (`carga_mapa/laco.py`, rota atualizacao) passa a gravar também na tabela `publicacao`, pelo mesmo
  caminho do laço (`publicacao.linhas` e `gravar_publicacoes`), depois do evento e antes do cursor. É por ela que a hora nova de
  atualização de uma compra antiga chega à cópia das 03:00 e ao leitor de documentos, agora que o relógio das 03:30 saiu. O
  terraform da reserva ganha `CARGA_FUNCAO_BANCO`, `CARGA_GRAVA_PUBLICACAO` e `CARGA_GRAVA_MARCA`. A reserva lê só a modalidade 8
  (dispensa), então a atualização das outras modalidades de Contagem (pregão, concorrência, inexigibilidade) ainda não chega por ela.
