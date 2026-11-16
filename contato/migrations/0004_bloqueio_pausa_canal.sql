-- 0004_bloqueio_pausa_canal.sql: a pausa do canal pela fila de envio (16/11/2026).
-- Quando a plataforma avisa que a nossa conta foi bloqueada, a fila pausa só o canal dessa conta, sem prazo fixo, e a
-- conferência de 30 em 30 minutos solta o canal quando a plataforma mostra a conta liberada (contato/envio.py,
-- pausar_canal e conferir_bloqueios). Nenhuma das quatro ações de antes descreve isso (a pausa_48h tem prazo), então a
-- lista ganha a ação pausa_canal, com fim nulo enquanto o bloqueio dura. As linhas que já existem passam na regra nova
-- sem mudar nada. Vale igual para o banco venda e o banco partido.

ALTER TABLE bloqueio DROP CONSTRAINT bloqueio_acao_check;
ALTER TABLE bloqueio ADD CONSTRAINT bloqueio_acao_check CHECK (acao IN (
  'pausa_48h', 'teto_metade', 'aposentada', 'reserva_assumiu', 'pausa_canal'));
