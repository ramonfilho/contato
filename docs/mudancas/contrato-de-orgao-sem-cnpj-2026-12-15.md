## Sem tag, 15/12/2026 (branch contrato-de-orgao-sem-cnpj-2026-12-15)

**O contrato de outro fornecedor não é mais ligado como cópia, o contrato que chegou sem o CNPJ do órgão também é
procurado na outra fonte, e o relógio da comparação volta a rodar.**
Palavras do Ramon, 15/12/2026 às 11:53:49: "contrato único é contado uma vez só, independente da fonte." e, sobre o
contrato sem CNPJ, "como é que a gente faz essa ligação? Para deduplicar e todas as outras comparações?". Sobre o
relógio, no mesmo dia: "ligar".

- A procura pelo CNPJ do órgão (`casar`, em `contato/comparacao_entre_fontes.py`) recusa o contrato de outro fornecedor,
  para qualquer par de fontes. A matriz e a filial valem como o mesmo fornecedor (a raiz do CNPJ). Quando um dos lados
  veio sem fornecedor, o valor e o objeto têm de bater juntos. O objeto sozinho passa a pedir 80% das palavras do texto
  mais curto (antes era metade), e não liga quando dois contratos do mesmo fornecedor, do mesmo dia, têm o texto-padrão.
  No empate de dia vale o valor mais próximo, depois o texto com mais palavras em comum, depois a menor chave.
- A medição, só com leitura, sobre os 319 suspeitos ligados até 15/12/2026: 286 continuam ligados e 33 perdem a ligação.
  Dos 286, 282 ficam com a mesma cópia, 3 passam para a cópia certa (3760389, 3967087 e 4054112) e 1 (4003471) passa para
  a outra linha do mesmo contrato, que o Portal publicou duas vezes. Os 33 foram lidos, e nenhum era par certo: 32
  apontavam para outro fornecedor, e o 3859859, de Janaúba, para uma linha do Portal que veio sem fornecedor.
- Há mais 81 ligações em que só a linha do Portal é suspeita, e 20 delas também são recusadas. Elas contam porque o
  suspeito do Portal usa a data de fim do contrato ligado a ele.
- O contrato de órgão sem CNPJ é procurado, para qualquer par de fontes, na mesma cidade e no mesmo fornecedor, com a
  assinatura a até 31 dias (`casar_sem_cnpj`, em `contato/comparacao_entre_fontes.py`). Ele só é ligado quando o nome do
  órgão concorda nos dois lados e o valor é igual até 1%. O objeto liga sem o valor só quando o fornecedor tem um
  contrato só naquele órgão, assinado a até 3 dias, com 80% das palavras em comum. Na dúvida o contrato não é ligado.
- A medição, só com leitura, sobre os 294 suspeitos do primeiro tribunal que estavam como `orgao_sem_cnpj`: 37 têm cópia
  no Portal (34 pelo valor e 3 pelo objeto), 254 foram procurados e não achados, e 3 não têm o fornecedor. Os 37 pares
  foram lidos e são o mesmo contrato. Preencher o CNPJ pelo cadastro, por cidade e tipo de órgão, achou 25 cópias: 23
  são as mesmas e 2 eram de outro fornecedor. Por isso o cadastro não entrou.
- O controle: em 719 suspeitos com CNPJ conhecido, a regra sem CNPJ ligou 280, todos no órgão certo.
- O resultado `orgao_sem_cnpj` agora quer dizer que o contrato também veio sem a cidade, o fornecedor ou a data, e não
  foi procurado. O que foi procurado e não achado sai como `nao_tem`. Os dois continuam indo ao modelo.
- `python -m contato.tce_mg comparar --refazer-resultado tem` (na operação, `refazer_resultado`) compara de novo só os
  contratos que já saíram com aquele resultado e que são suspeitos ou têm a cópia suspeita, por posição. A ligação errada
  sai ou é trocada na mesma linha, e repetir não cria linha. Com `orgao_sem_cnpj`, ele refaz os 294 que saíram sem busca.
  Os dois comandos e o resultado esperado de cada um estão em `docs/runbook.md`.
- A migração 0026 cria o índice `idx_publicacao_contrato_por_cidade_fornecedor_e_assinatura`, que serve qualquer fonte
  procurada. A montagem segura a gravação na `publicacao` enquanto dura, e por isso o deploy sai logo depois de uma
  rodada da coleta.
- O relógio da comparação está ligado (`comparacao_tce_mg_ligada = true`), aos 14, 29, 44 e 59 minutos de cada hora,
  menos na hora das 06:00. O `rate(2 minutes)` de antes batia com o leitor do Portal, com a leitura do modelo e com o
  fluxo diário. Cada chamada compara até 200 suspeitos, e o resto do arquivo não entra.
- O relógio também procura de novo, uma vez por dia e depois dos suspeitos novos, o suspeito que saiu como `nao_tem`
  (`DIAS_ATE_PROCURAR_DE_NOVO = 1`), para qualquer par de fontes. Antes, quem saía como `nao_tem` não voltava à fila, e a
  cópia que chegasse ao Portal dias depois ficava sem ligação. Na simulação de 15/12/2026, só com leitura, os 1.140
  suspeitos comparados em 12 e 13/12 ganhariam uma ligação: o contrato 2536524, de Conquista, que o Portal só
  trouxe em 14/12, com o mesmo fornecedor, o mesmo valor e a mesma data.
- Cada chamada da comparação escreve as contagens numa linha do log da função do banco, porque o relógio não guarda a
  resposta. A conferência na nuvem está em `docs/runbook.md`.
- A forma de gravar a ligação não mudou: uma linha só, lida nos dois sentidos.
