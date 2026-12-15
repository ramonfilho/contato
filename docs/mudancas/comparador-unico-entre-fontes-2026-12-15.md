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
