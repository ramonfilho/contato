## Sem tag, 15/12/2026 (branch comparador-unico-entre-fontes-2026-12-15)

**A comparação entre fontes virou uma peça só, para qualquer par de fontes, com os contratos suspeitos na frente.**
Palavras do Ramon, 14/12/2026: "Parece que a gente tá falando Minas, Minas, como se alguma coisa fosse ser feita só
para Minas no sistema, o que na minha visão não é verdade."

- O comparador saiu do leitor do primeiro tribunal (`contato/tce_mg.py`, funções `casar`, `comparar_com_o_portal` e
  `_comparar_fatia`) e mora em `contato/comparacao_entre_fontes.py`. A lista dos pares de fontes fica só em `PARES`,
  hoje com um par (`tce_mg` procurado em `pncp`), e nenhum comando da peça traz nome de fonte. As réguas são as mesmas
  de 12/12/2026: mesmo CNPJ, assinatura a até 31 dias, e depois valor dentro de 1% ou objeto com 5 palavras em comum.
- A operação da função do banco passou a ser `contratos.comparar_entre_fontes`, no lugar de
  `contratos_do_tribunal.comparar_com_o_portal`, que saiu. A fila traz primeiro o contrato suspeito de produto nosso
  (o que a busca por palavras gravou em `contrato_potencial`) que ainda não tem resultado. O resto do arquivo só entra
  com `so_suspeitos` falso, pedido à mão (`python -m contato.tce_mg comparar --com-o-resto`).
- O contrato de fonte que está em `PARES` espera o resultado DELE antes de ir ao modelo
  (`contato/classificacao_do_contrato.py`, `_ESPERA_A_COMPARACAO`). Antes a regra olhava se a fonte tinha alguma linha
  na tabela da comparação, e a fonte nova, sem linha nenhuma, mandava todos os suspeitos ao modelo sem comparar.
- O suspeito de órgão sem CNPJ recebe a linha `orgao_sem_cnpj` pelo mesmo caminho, sem busca.
- A busca dos candidatos passou a ser por contrato (o CNPJ dele e a janela de 31 dias dele), em blocos de 50 contratos.
  Antes a fatia inteira usava uma janela só, da menor à maior assinatura. Cada comando tem teto de 10 s no banco, a
  chamada inteira tem prazo de 13 s, e o que não coube fica para a chamada seguinte.
- O resultado tem um lugar só, a tabela `comparacao_do_contrato_com_outra_fonte`. A gravação da carga do tribunal não
  copia mais o resultado antigo das colunas da tabela do arquivo, que apagaria o resultado novo. A cópia ficou só em
  `contratos_do_tribunal.levar_para_a_tabela_comum`, e ela não troca a linha que já existe.
- O relógio da comparação continua desligado (`comparacao_tce_mg_ligada = false`). Só o pedido dele mudou, para a
  operação nova, sem par e sem posição. Sem migração.

## Sem tag, 15/12/2026 (branch conferencia-de-vencimento-qualquer-fonte-2026-12-15)

**O contrato repetido em duas fontes não vai ao modelo de novo.** A regra é de 15/12/2026: "mas no caso, só os
contratos que não são repetidos, né? Independente da fonte, se o contrato é repetido, não justifica re-classificar ele."

- A fila do modelo (`contato/classificacao_do_contrato.py`, `sem_resposta`) deixa fora o contrato que a comparação
  entre fontes ligou a uma cópia com a marca do mesmo produto. Das cópias sem resposta vai só a de menor chave (fonte e
  chave_origem), e a cópia que já tem resposta dispensa a leitura das outras.
- A conferência de vencimento (`contato/situacao.py`, `_HERDADA`) dá ao contrato sem classificação própria a
  classificação da cópia ligada, do mesmo produto. A evidência ganhou o campo `classificacao_herdada_de_copia`.
- O contrato de fonte que se compara com outra (a fonte tem linha em `comparacao_do_contrato_com_outra_fonte`) espera o
  resultado da comparação dele antes de ir ao modelo. A fonte que ninguém compara do lado dela segue como antes.
- O contrato que a comparação não julga tem duas constantes, num ponto só do código. O de órgão sem CNPJ vai ao modelo
  (`O_ORGAO_SEM_CNPJ_VAI_AO_MODELO = True`, decisão de 15/12/2026 às 11:17: "3.7- se for esse o custo, pode lançar.").
  O não achado sem data de assinatura fica fora da fila, sem gasto, até ter decisão
  (`O_CONTRATO_SEM_DATA_DE_ASSINATURA_VAI_AO_MODELO = False`).
- A primeira página de `classificacoes.sem_resposta` traz `fora_da_fila`, com os pares que cada regra segurou
  (`repetidos`, `esperam_a_comparacao`, `a_comparacao_nao_julga`).
- Sem migração: as ligações saem da chave primária e do índice pela outra fonte da migração 0023
  (`contrato_entre_fontes.ligadas_a`, usada pela conferência e pela fila).

- A conferência de vencimento (`contato/situacao.py`) passa a valer para contrato de qualquer fonte da tabela
  `publicacao`. A fonte fica escrita só na regra do período lido (`FONTE_DO_PERIODO_LIDO`, antes `FONTE`), que continua
  medida nas listas diárias do Portal, e cada lista de `_LISTAS` leva a fonte dela na linha.
- O contrato rescindido com data vale como encerrado na data da rescisão (coluna `rescindido_em`, palavras do Ramon de
  15/12/2026: "5- Entra."). Antes da data ele segue os filtros de tem e vence, e depois dela conta como contrato
  vencido. O rescindido sem data continua vencido desde já.
- O mesmo contrato em duas fontes: a consulta lê `comparacao_do_contrato_com_outra_fonte` nos dois sentidos, usa a
  maior data de fim entre as cópias ("Quando as cópias discordam na data de fim, vale a maior.") e conta o par como um
  contrato só, ficando com a linha de menor chave. As duas linhas continuam na tabela. A evidência ganha
  `rescindido_em` e `copias_em_outra_fonte`.
- A marca de produto deixa de ter lista de fontes: `FONTES_COM_MARCA_DE_PRODUTO` saiu de `contato/marca.py`, e o
  contrato de qualquer fonte que casa com um termo entra na fila da leitura pelo modelo. O leitor de tribunal marca
  cada contrato que grava ou leva para a `publicacao`, na mesma transação (`marca.marcar_as_gravadas`), e a resposta
  dele traz `marcas` e `erro_marca`.
- A leitura diária em lote divide a fila que não cabe no teto de US$ 2,00, em vez de parar com `parou_no_teto`: a
  rodada pede os pares do começo da fila que cabem no teto (`cabem_no_teto`) e o resto fica para o dia seguinte. A
  rodada só para quando nem o mínimo de 100 pares do lote cabe. O modo direto já dividia pelo gasto do dia. O aviso
  do pedido ao modelo deixa de dizer que o texto veio do Portal.
- A operação nova `situacao_do_orgao.contratos_por_fonte` da função do banco conta os contratos da conferência por
  fonte e por situação (tem, vence e contrato vencido). É a prova de que a fonte de tribunal chegou à conferência.
- Nenhuma migração de banco nesta entrega.
