## Sem tag, 22/12/2026 (branch atualizacao-decretos-e-tribunais-2026-12-22)

- Itens 0.1.7 e 0.1.11 do sistema de compras, escritos e testados no Mac, sem publicar e sem agendamento (o lugar de rodar
  espera a escolha do dono). `contato/normas_atualizacao.py` varre o portal da legislação de Contagem: lista o que saiu
  depois da varredura anterior, baixa o decreto que altera ou revoga um decreto da base, relê os decretos guardados,
  guarda a versão anterior do que mudou, recorta pelo corte do item 0.1.6 e avisa só quando falta decreto de Contagem
  citado ou quando a varredura parou. `contato/decisoes_atualizacao.py` lê as edições novas do Diário Oficial de Contas
  do TCE-MG pelas buscas e pela escolha de seções da carga do item 0.1.8 e o CSV do informativo do TCU com pedido
  condicional, e devolve só as linhas novas ou mudadas no formato da gravação das decisões. Testes em
  `tests/test_normas_atualizacao.py` e `tests/test_decisoes_atualizacao.py`.
- As duas atualizações passam a rodar dentro do leitor da noite das 00:30 (Decisões 97 e 98), como o passo 0, com teto
  de 900 s dentro dos 6.300 s da tarefa (`contato/atualizacao_da_noite.py`). O estado mora no balde da carga, no objeto
  `atualizacao_das_fontes/estado.tar.gz`, e a primeira noite parte da semente em `contato/dados/base_dos_decretos` e
  `contato/dados/atualizacao_das_decisoes`. Os decretos rodam a cada 30 dias ou pela caixa `decretos` do disparo à mão,
  e o decreto de compras novo que não altera nenhum guardado entra inteiro e avisa (Decisão 100). O aviso de norma de
  fora fica desligado pela variável AVISO_DE_NORMA_DE_FORA (Decisão 99 aberta). As decisões novas entram pela operação
  `decisoes.gravar`, depois da operação nova `decisoes.chaves`, e a classificação delas (`contato/classificador_das_decisoes.py`,
  Decisão 101) fica na regra da carga: o Haiku rotulou igual 189 de 302 decisões guardadas (62,6%, abaixo da régua de
  9 em 10), e a decisão que a regra não classifica entra como "aguardando classificação". A migração
  `0039_decisao_classificada_pelo_modelo.sql` aceita a causa vinda do modelo. O papel da tarefa ganha leitura e escrita
  só no prefixo `atualizacao_das_fontes/` do balde, e a saída 3 do leitor (aviso) conta como disparo bom. Testes em
  `tests/test_atualizacao_da_noite.py`, `tests/test_classificador_das_decisoes.py` e nos testes do leitor e do disparo.

- Em 23/12/2026, no ramo par-de-modelos-decisoes-2026-12-23: item 0.1.11, Decisão 120 (Ramon, 23/12/2026: "decisão 120. Entra o par."). A decisão nova de tribunal
  que a regra escrita não rotula é lida inteira pelo Haiku 5.5 e pelo Sonnet 5.5, e o rótulo só vale quando os dois dão o mesmo
  grupo e a mesma causa (`contato/classificador_das_decisoes.py`, modo `regra_e_par`, ligado no Terraform). A que os dois
  rotulam diferente entra como "sem classe: os dois modelos discordam", com a causa em branco, e fica fora do ranking das causas
  e da lista de exigências. O custo medido em 367 decisões foi de US$ 0,0022 por decisão.
- A frase que dizia que decisões tinham sido lidas por gente saiu do código, dos testes, das notas e dos documentos: o rótulo
  guardado veio de regra escrita ou de modelo (Sonnet 5.5). O filtro de `decisoes.buscar` passa a se chamar
  `so_rotuladas_por_modelo`, e `decisoes.estado` conta também as sem classe e as que aguardam. Nenhum rótulo guardado mudou.
- Em 23/12/2026, no ramo rotulos-modelo-forte-2026-12-23: 365 decisões que o Sonnet 5.5 tinha rotulado recebem o rótulo do
  Fable 5.2 no banco do piloto (`contato/rotulos_das_decisoes.py`, migração 0043), com a origem escrita. A lista de exigências
  não muda.
