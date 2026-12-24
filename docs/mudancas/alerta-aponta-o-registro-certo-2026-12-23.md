## Sem tag, 23/12/2026 (branch alerta-aponta-o-registro-certo-2026-12-23)

- O e-mail do contêiner que parou com erro (`carga_mapa/terraform/alerta.tf`) mandava olhar só o registro da varredura, `/ecs/carga-mapa-fontes`.
  A regra vale para todo contêiner do cluster, e o aviso da leitura das 00:30 fica em `/ecs/carga-mapa-compras-leitura-imagem`.
- O texto passa a dizer qual contêiner parou e o registro de cada um dos dois. Ele também explica o código 3, que é o aviso da atualização
  das fontes.
- Os outros textos do arquivo que citam registro (o dos fluxos e o do laço) estão certos e não mudaram.
- Teste: `tests/test_alarmes.py` confere cada definição de tarefa contra o texto do e-mail.
