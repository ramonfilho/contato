## Sem tag, 18/12/2026 (branch ligacao-por-palavras-e-cadeia-2026-12-18)

Item 9 do piloto de compras, pacotes 3b e 5 e o estado "ata assinada". Parte do ramo do PR 174.

**Para que serve.** Cada linha do plano anual de Contagem precisa chegar à secretaria, à compra publicada e ao contrato assinado. O PR 174 liga só pela prova escrita. Este pacote acha candidatos por palavras e valor, liga na ordem certa toda noite e conta a ata assinada.

**O que muda.**
- `contato/ligacao_por_candidato.py`: compara a linha com compras e contratos. Duas palavras em comum com a secretaria igual, ou uma palavra com o valor a 1%. Secretaria desconhecida ou parecida só entra com o valor a 1%. Valor e ano só ordenam, sem teto. Até 5 por linha e tipo. Sempre `situacao = duvida`, `como = comparacao`, `prova_escrita = false` no motivo. Nunca vira certa.
- `contato/rodada_da_noite.py` e a operação `compras.noite`: lê as compras, lê os documentos e só então roda a ligação pela prova e os candidatos, se a cópia dos contratos (03:00) marcou completo no dia. Faltando um passo, não liga e diz qual faltou. O relógio das 03:30 troca `compras.ler` por `compras.noite`.
- Migração 0013: `tipo_alvo` aceita `ata`, tabela `ata_do_cliente` (fica vazia até o leitor de atas existir, entrada 1101) e tabela `rodada_da_noite`. A 0009 (PR 171) e a 0010 (PR 174) precisam estar aplicadas antes.
- `ligacao_pela_prova.contar` ganha `com_ata` e `com_candidato` por ano. O estado de cada linha: contrato, ata, só compra, só dúvida (com ou sem candidato), sem ligação.

**Medido nos dados gravados** (580 linhas, 50 compras, 235 contratos do Tribunal e 100 do portal, secretaria lida do PDF real): 20 linhas ganham candidato (34 candidatos, 1 provável). Conferência à mão das 20: 5 certas, 10 erradas e 5 sem como confirmar. Com uma palavra solta sem valor, o primeiro teste deu 220 linhas e 3 certas em 20, por isso a régua ficou mais estreita.

**Fora daqui.** Leitura por modelo (pacote 4) depende de decisão do Ramon. O leitor de atas ainda não existe. Plano de 2025 não é lido pela rotina (citações de 2025 ficam sem ligação).

**Como se prova.** `pytest tests/test_ligacao_por_candidato.py` (19 testes, dados gravados, sem rede). Na nuvem, depois de publicar: `compras.noite` com `hoje` e conferir `rodada_da_noite` e `ligacao_por_candidato.candidatos`. Nada foi rodado na nuvem.
