-- Migração 0036 (25/12/2026): a marca do item que o Portal recusa, na linha da publicação.
--
-- O problema: a conferência diária (carga_mapa/prorrogacao.py) relê no Portal os contratos perto do fim e as compras abertas. A recusa do Portal
-- não deixava nada anotado. A rodada do dia seguinte começava pelo mesmo item, parava nele outra vez, e os de trás não eram lidos.
-- O que muda: a publicacao ganha uma coluna de texto, vazia em toda linha que já existe. Ela guarda a marca da regra comum das filas
-- (carga_mapa/recusa_do_portal.py): "o portal recusou 2 vezes, a última em 2026-12-25T08:45:10-03:00: HTTP 403 ao pedir a compra".
-- Quem grava é a operação publicacoes.anotar_recusa, e a leitura boa apaga (prorrogacoes.gravar e compras_abertas.gravar_situacao).
-- Quem lê: as duas filas (prorrogacoes.a_conferir e compras_abertas.a_conferir). Uma coluna só serve às duas, porque cada linha é de uma etapa só.
-- O que não muda: nenhuma linha é trocada nem apagada, e o leitor das listas não toca na coluna.
--
-- Trava: coluna de texto sem valor padrão só muda o cadastro da tabela e não regrava linha.

ALTER TABLE publicacao ADD COLUMN recusa_do_portal TEXT;
