## Sem tag, 2026-12-23 (branch apostila-do-tribunal-2026-12-23)

**O leitor do Tribunal de Contas de Minas passa a gravar a apostila de cada contrato, o registro simples do reajuste e do empenho.** Só código e teste: nada foi publicado, migrado nem carregado na nuvem. É o item 14.2.1 do pós-compra do sistema de compras (entrada 1090 do registro de decisões, 18/12/2026).

- Para que serve: a base passa a saber a data do último reajuste de cada contrato, que hoje não está em lugar nenhum.
- O que consome: o `apostContrato.csv`, que já vem no pacote de contratos que a carga baixa, e a tabela `termo_do_contrato`.
- Quem usa: a mudança de prazo ou de valor de um contrato (item 14.2.2), que ainda não existe. A cadeia só fecha com ela.
- Como se prova: no ar, 1.367 apostilas de Contagem, o número do arquivo de 17/12/2026 (373 de 2026), a segunda rodada grava 0, e o fim, os aditivos e a rescisão dos contratos ficam iguais.
- Migração 0033: a regra do tipo aceita `apostila`, e a tabela ganha a coluna `descricao`. Nenhuma linha muda. O caminho de volta está em `contato/migrations/volta/`.
- A apostila nunca escreve na `publicacao`. A ligação (`_LIGAR`), o estado do contrato que só veio em aditivo e o encerramento da linha dele olham só o aditivo e a rescisão (`TIPOS_QUE_MUDAM_O_CONTRATO`), e o contrato que só tem apostila fica como estava.
- `termos_do_contrato.gravar` ganha a opção `so_o_que_mudou`, e a resposta ganha `apostilas` e `iguais`.
- Comando novo `python -m contato.tce_mg apostilas`: grava as apostilas dos arquivos que já entraram, em lotes com pausa, com as cidades pedidas primeiro. A carga das 21:00 grava a apostila nova da pasta nova, e também a antiga que o comando não tiver gravado.
- Provado no Mac com o arquivo real de 17/12/2026, num banco de teste: Contagem teve 1.367 gravadas na primeira rodada e 0 na segunda, com os 2.161 contratos e os 1.106 aditivos e rescisões idênticos antes e depois. São 199 contratos com reajuste, e 147 deles estão no arquivo de contratos. O estado inteiro tem 150.052, e o maior lote levou 0,21 s no Mac.
- Fica para a publicação: publicar, rodar o comando e provar no ar. Nenhum banco nem tabela nasce, e a frase da tabela `termo_do_contrato` no mapa dos bancos (`contato/bancos.toml`) passou a citar a apostila.
- Arquivos: `contato/tce_mg.py`, `contato/termo_do_contrato.py`, `contato/lambdas/banco.py`, a migração 0033 com a volta, os testes, `docs/banco_de_dados.md`, `docs/runbook.md` e `O_QUE_EXISTE.md`.
