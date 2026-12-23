## Sem tag, 23/12/2026 (branch exigencias-seguem-a-decisao-2026-12-23)

**A lista de exigências que vêm das decisões dos tribunais passa a seguir o texto da decisão.** Decisão 165 do Ramon, 23/12/2026: "165: sim".

- Das 161 exigências, 152 ficam iguais, 6 mudam de documento e 3 saem. A lista fica com 158 (117 do TCE-MG e 41 do TCU).
- Saem as 3 em que o tribunal julgou o ponto improcedente: Denúncias 1156671 e 1157142 e Acórdão 1153/2024 Plenário.
- Ficam também as 2 em que o defeito existiu e a prefeitura o corrigiu antes do julgamento: Denúncia 1144902 e Representação 1199776.
  Decisão 168 do Ramon, 23/12/2026 às 12:47: "168 SIM".
- Outras 4 iam sair e ficam, porque o texto completo mostra que o tribunal confirmou o ponto: Denúncia 1153907, Representação 1114666,
  Acórdão 2666/2025 Plenário e Acórdão 3332/2024 Segunda Câmara.
- Mudam de documento as Denúncias 1160275, 1161109 e 1167029, as Representações 1101701 e 1119850 e a Tomada de Contas Especial 1120000.
- A classe que a entrada da lista guarda pode diferir da que `contato/rotulos_das_decisoes.py` grava em `decisao_do_tribunal`. É esperado:
  o banco guarda a classe da decisão, e a lista escolhe o documento pelo defeito de que a frase fala. A classe da entrada não vai para o banco.
  Pela mesma razão, as 4 que ficam estão no banco como "sem causa escrita", porque aquele rótulo saiu da leitura só da ementa ou da tese.
- Nenhum banco nem tabela nasce. A função da migração marca as 3 como retiradas em `exigencia_do_documento_da_compra` na publicação.
