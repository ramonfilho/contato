## Sem tag, 27/12/2026 (branch seguranca-2026-12-27)

- Toda resposta da tela leva o cabeçalho Strict-Transport-Security, e o navegador passa a usar só o endereço cifrado por um ano. A regra não alcança os outros endereços do domínio. Teste: `tests/test_seguranca_da_tela.py`.
- O pedido ao modelo que compara as compras leva `inference_geo` com o valor `us`, e o texto passa a ser processado só nos Estados Unidos. O custo gravado conta os 10% a mais dessa escolha. Teste: `tests/test_juiz_da_base_de_leitura.py`.
