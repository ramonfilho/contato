## Sem tag, 23/12/2026 (branch diario-minas-por-sao-paulo-2026-12-23)

**A leitura das 00:30 passa a pedir o diário do Tribunal de Contas de Minas por uma função em São Paulo.** Decisão 174 do Ramon,
23/12/2026: "174: sim".

- O diário recusa a nuvem dos Estados Unidos com HTTP 403 e respondeu 200 a São Paulo no teste de 23/12/2026, às 11:50.
- `contato/repasse_do_diario.py` tem as duas pontas: a função, que faz um pedido por chamada e só atende doc.tce.mg.gov.br, e o abridor que
  o cliente do diário já aceitava. A pausa de 3 s, os cookies e a parada na recusa continuam no leitor.
- A função `carga-mapa-compras-diario-de-minas` nasce em sa-east-1 com 256 MB e um papel sem permissão. Não há programa agendado novo,
  banco nem tabela.
- A resposta acima de 4.600.000 bytes não cabe no limite de 6 MB da AWS. Ela não viaja, e nada dela é gravado.
- A edição cujo PDF não veio (tamanho, rede ou tempo) passa a sair no aviso, com o número, a data e o motivo. Antes ela sumia sem aviso.
- O número dela fica no `lido_ate.json`, no estado que a leitura já guarda, e ela é pedida de novo toda noite, mesmo fora da janela, até
  ser lida. Não há limite de noites, e o aviso sai em cada uma. O dia lido anda, porque a lista já segura a edição.
- A chave `diario_do_tce_mg_bloqueado_sem_alarme` passa a nascer desligada: a recusa do diário volta ao aviso e ao e-mail.
- O papel da publicação passa a ler, criar e trocar só esta função em sa-east-1. O teto já aceitava.
- Para voltar ao pedido direto, uma PR põe `diario_do_tce_mg_por_sao_paulo` em `false`.
- Testes: `tests/test_repasse_do_diario.py`, com um site de mentira na própria máquina. A função ainda não rodou em São Paulo.
