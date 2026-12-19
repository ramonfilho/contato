-- Migração 0020 do banco do piloto de compras de Contagem (19/12/2026): a lista de exigências (0019) passa a aceitar a requisição, o
-- aviso de dispensa, a ata de registro de preços e a ata da sessão.
-- NÚMERO: 0020, o próximo livre na main depois da 0019 (lista de exigências, PR 189).
--
-- Para que serve: a lista ganha o que a lei e os decretos mandam a requisição (o pedido de compra da secretaria), o aviso de dispensa
-- (o anúncio da compra sem licitação) e as duas atas conterem. A conferência dos documentos (item 6.1) usa a lista.
-- O que acontece: a lista fechada de documento mora na conferência exigencia_do_documento_da_compra_documento_check, escrita na 0018
-- junto da coluna, e por isso a conferência é refeita com os quatro valores novos. Nenhuma linha é copiada, apagada nem regravada.
-- Saída: a mesma tabela, que a função da migração preenche com contato/dados/exigencias_da_lei_e_dos_decretos.jsonl.
ALTER TABLE exigencia_do_documento_da_compra DROP CONSTRAINT exigencia_do_documento_da_compra_documento_check;

ALTER TABLE exigencia_do_documento_da_compra ADD CONSTRAINT exigencia_do_documento_da_compra_documento_check CHECK (documento IN (
  'estudo_tecnico', 'termo_de_referencia', 'pesquisa_de_precos', 'edital', 'contrato', 'processo', 'requisicao', 'aviso_de_dispensa',
  'ata_de_registro_de_precos', 'ata_da_sessao'));
