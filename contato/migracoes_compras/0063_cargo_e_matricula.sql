-- Migração 0063 do banco do piloto de compras (27/12/2026): o cargo e a matrícula de quem pede e de quem aprova.
-- Para que serve: todo documento da compra sai com o nome, o cargo e a matrícula de quem assina, sem ninguém digitar isso em cada compra.
-- Quem grava: a tela Usuários (contato/acesso_do_piloto.py). Quem lê: a compra (contato/compra_em_andamento.py), e dela o documento, a requisição e o PDF.
-- Vazio quer dizer que ninguém preencheu ainda, e o documento mostra que falta.
ALTER TABLE usuario ADD COLUMN cargo TEXT CHECK (length(btrim(cargo)) BETWEEN 1 AND 120);
ALTER TABLE usuario ADD COLUMN matricula TEXT CHECK (length(btrim(matricula)) BETWEEN 1 AND 30);
