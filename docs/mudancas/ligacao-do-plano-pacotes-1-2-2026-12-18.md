## Sem tag, 18/12/2026 (branch ligacao-do-plano-pacotes-1-2-2026-12-18)

Item 9 do cartão do sistema 1 do piloto de compras de Contagem: "Ligar cada linha do plano à secretaria, à compra publicada e ao
contrato assinado." Esta PR traz os pacotes 1 e 2 do desenho (`desenho_item9_ligacao_do_plano_2026-12-18.md`). A ligação em si
(o ano, o casamento e a escolha entre as opções ainda abertas com o Ramon) fica para o pacote 3, e nada aqui chama modelo nem
usa OCR. Escrito e testado no Mac, **não publicado**. Nenhum `.tf`, nenhuma permissão, nenhum papel e nenhum relógio mudam.

**Pacote 1, a leitura dos documentos das compras.**
- `contato/referencia_ao_plano.py`: a regra de texto. Os editais de Contagem escrevem a linha do plano em quatro frases
  ("ID PCA no PNCP", "ID do item no PCA", "Classe/Grupo", "Identificador da Futura Contratação"). A regra junta as frases
  que aparecem até 800 caracteres uma da outra e devolve o plano, o ano, os itens (um, faixa "62 a 67" ou lista), o grupo, a
  classe e as frases da citação. Do edital só sai isso: nada de assinatura, nome de servidor ou PDF.
- Biblioteca: pdfminer.six (a mesma do `plano_pdf.py`, já no pacote desde a PR 168). pypdf não entrou, porque a pdfminer leu
  os 25 documentos locais sem falha.
- `contato/documentos_da_compra_leitor.py` e a operação `compras.documentos` da função dos leitores: para cada compra sem leitura,
  1 pedido da lista de arquivos e 1 por edital, termo de referência, projeto básico ou estudo técnico (sem nenhum, o aviso ou o
  ato de contratação direta). Cada arquivo ganha uma de seis situações: citou, nao_citou, escaneado, formato_nao_lido,
  grande_demais ou falhou. A leitura retoma entre chamadas: cada chamada faz o que cabe nos 900 s e devolve `completo` e
  `pendentes`, e o arquivo de situação final nunca é baixado de novo, então a segunda rodada seguida não faz pedido nenhum.
  Teto por arquivo: 20 MiB (a função tem 256 MB, e o pico medido com PDF escaneado de 16,5 MB foi de 66 MB).
- Robô honesto: User-Agent `carga-mapa/1.0` (sem e-mail nem contato), 3 s depois da resposta anterior antes de cada pedido, e
  parada no primeiro 401, 403, 429, 451 ou 5xx e na primeira página de verificação, sem tentar de novo.
- Nada é apagado: o papel `compras_app` da nuvem só tem SELECT, INSERT e UPDATE. A releitura de um arquivo marca as citações dele como não vigentes
  (`referencia_ao_plano_na_compra.vigente`, por UPDATE) e as que acha de novo voltam a valer pela mesma chave. Um teste roda a gravação com um papel
  criado pela mesma `conceder` da função de migração, e outro confirma que o DELETE é recusado.
- Lista de arquivos que dá 404, resposta que não é JSON ou erro de rede (nunca recusa) é gravada com a situação `erro` e o motivo
  (`leitura_de_documentos_da_compra.lista_motivo`), e a compra só volta depois de `espera_da_lista_com_erro_dias` = 7, chave da seção
  `[leitor]` de `instancias/compras.toml`. Ela não trava o resto do lote.
- A busca do portal passa o caminho em ASCII (`endereco_seguro`), porque o http.client recusa acento cru. Um teste usa o urllib de verdade contra
  um servidor local (200, 404, tamanho declarado acima do teto, corpo acima do teto sem tamanho e caminho com acento).
- `contato/documentos_da_compra.py` e cinco operações novas da função do banco do piloto: `documentos_da_compra.pendentes`,
  `.gravar`, `.contar`, `.citacoes` e `plano_anual.contar`.

**Pacote 2, o código do grupo no plano e a chave da compra no contrato.**
- `plano_anual.linha_do_item` passa a guardar `grupoContratacaoCodigo` ("928040-119/2026") em `grupo_contratacao_codigo`. A coluna
  não conta como mudança do órgão: as 580 linhas já lidas são completadas sem linha de histórico, e o resultado do plano ganha
  `completados`.
- A cópia noturna passa a guardar em `contrato_do_cliente.chave_da_compra` a chave da compra de origem do contrato
  (`publicacao.chave_compra`, que a captação já tinha desde a migração 0007 dela e a cópia descartava).

**O que a publicação muda na nuvem (lista completa).**
1. Migração 0009 do banco do piloto (aplicada pela função de migração do piloto): 3 tabelas novas
   (`leitura_de_documentos_da_compra`, `documento_da_compra`, `referencia_ao_plano_na_compra`), 2 colunas novas e vazias em tabelas que já existem
   (`item_do_plano_anual.grupo_contratacao_codigo` e `contrato_do_cliente.chave_da_compra`) e 2 índices. Nenhuma linha existente
   é reescrita pela migração. A visão `contrato_do_cliente_sem_duplicado` (criada com `SELECT c.*` na 0006) não mostra a coluna
   nova: a visão não foi recriada.
2. O pacote do piloto de compras (um zip só para as funções banco, migração, leitores e cópia) sobe com o código novo. Tamanho
   medido: 42,83 MB compactados de 50 e 98,2 MB descompactados de 250. Memória (256 MB), tempo (900 s) e papéis não mudam.
3. A função da captação `contato-venda-banco` passa a devolver mais um campo, `chave_compra`, na operação que já existe
   `contratos.ler_do_cliente` (um nome a mais no SELECT de `contato/contratos_do_cliente.py`). Não há coluna, operação nem
   migração nova na captação. Sem essa publicação a cópia continua funcionando e `chave_da_compra` fica vazio.
4. Ordem: a migração 0009 antes do código novo da função do banco, porque a gravação do plano passa a escrever a coluna nova.
   A função dos leitores e a do banco estão no mesmo zip e sobem juntas, e um plano mandado sem o código do grupo é recusado.

**A prova na nuvem, depois de publicado (nada disso foi rodado).**
- Pacote 2: o evento `plano.ler` à mão grava 580 linhas com o código do grupo (`completados` = 580, `alterados` = 0, nenhuma linha em
  `mudanca_do_plano_anual`), e `plano_anual.contar` confere. A cópia mandada à mão grava `chave_da_compra` nos contratos que vêm
  do portal, e `contratos_do_cliente.contar` mostra `com_chave_da_compra`.
- Pacote 1: o evento `{"op": "compras.documentos", "limite_de_compras": 500}` à mão, repetido até `completo` = true. Uma
  leitura `documentos_da_compra.contar` conta as compras por situação, e `documentos_da_compra.citacoes` com `item` 208, 125 e
  549 mostra as compras do café, do papel higiênico e do credenciamento. A segunda rodada seguida devolve `pedidos` = 0.
- O primeiro passe das 244 compras faz uns 535 pedidos ao portal federal (244 listas e uns 290 arquivos) e baixa uns 490 MB
  (entre 350 e 700), em 3 a 4 invocações de 900 s, com 3 s entre pedidos.
