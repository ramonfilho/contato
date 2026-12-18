## Sem tag, 18/12/2026 (branch secretaria-contrato-tribunal-2026-12-18)

- O leitor do Tribunal de Contas de Minas (`contato/tce_mg.py`) passa a carregar a unidade (a secretaria) que assinou cada
  contrato, uma coluna a mais e mais nada. Palavras do Ramon, 18/12/2026: "O leitor do Tribunal de Contas, vamos com a opção
  A." O leitor continua um só, e o dado serve a qualquer cidade.
- `ler_orgaos` lê também o `orgaoUnidade.csv` do pacote de órgãos (código de 5 dígitos e nome da unidade, por órgão). O
  `cod_unidade` do contrato (4 ou 5 dígitos) é completado com zeros e casado com esse cadastro. O contrato cujo código o
  cadastro não tem fica com `unidade_codigo` e `unidade` nulo, sem erro.
- A migração 0027 põe `unidade_codigo` e `unidade` só na tabela do arquivo `contrato_do_tribunal_de_contas_de_minas`, vazias
  em toda linha que existe (duas colunas de texto sem valor padrão: muda o cadastro da tabela e não regrava linha). O
  caminho de volta está em `contato/migrations/volta/0027_unidade_do_contrato_do_tribunal.sql`.
- A `publicacao` não recebe a unidade do Tribunal. Quem lê `publicacao.unidade` hoje: `contato/situacao.py` (linha 354, o
  campo `unidade_que_assinou`), `contato/contrato_potencial.py` (linha 32, o campo `unidade` da lista) e
  `contato/comparacao_entre_fontes.py` (linhas 237 e 344, só no candidato, que hoje é sempre do Portal, porque o único par
  é tce_mg contra pncp). `contato/medicao.py` (linha 38) só cita o nome da coluna num texto. Por isso o resultado de nenhum
  desses leitores muda. O painel do piloto lê a unidade da tabela do arquivo do Tribunal.
- A unidade fica fora da comparação que decide se o contrato mudou (`CAMPOS_FORA_DA_COMPARACAO`). A carga das 21:00 não
  regrava os contratos antigos na primeira noite. O contrato novo e o que muda por outro motivo levam a unidade.
- O contrato antigo recebe a unidade pelo passo à parte, que não roda sozinho e só vale para as cidades pedidas:
  `python -m contato.tce_mg preencher-unidade <pasta ou s3://...> --cidades 3118601` (operação
  `contratos_do_tribunal.preencher_unidade`). O `--cidades` é obrigatório, o passo nunca varre o estado, e o cliente de
  agora é Contagem. Lotes de 500, 2 s de pausa, sem janela de hora. Para no lote que passa de 8 s ou na falha. Só escreve
  onde a unidade ainda é nula, então repetir é seguro. No arquivo de 17/12/2026, Contagem tem 2.156 contratos de todos
  os órgãos em 2022 a 2026, 1.757 deles da prefeitura, e a unidade casa com o cadastro em 100% dos da prefeitura.
- Ordem de publicação: a função do banco rejeita operação e campo que não conhece, então o código novo da nuvem (com a
  migração 0027) tem de estar publicado antes de o Mac rodar a carga ou o passo.
- A prova na nuvem, depois de publicado, é a contagem dos contratos da tabela do arquivo com `unidade` preenchida.
