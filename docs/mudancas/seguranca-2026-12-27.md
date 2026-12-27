## Sem tag, 27/12/2026 (branch seguranca-2026-12-27)

- Toda resposta da tela leva o cabeçalho Strict-Transport-Security, e o navegador passa a usar só o endereço cifrado por um ano. A regra não alcança os outros endereços do domínio. Teste: `tests/test_seguranca_da_tela.py`.
- O pedido ao modelo que compara as compras leva `inference_geo` com o valor `us`, e o texto passa a ser processado só nos Estados Unidos. O custo gravado conta os 10% a mais dessa escolha. Teste: `tests/test_juiz_da_base_de_leitura.py`.
- Todo pedido de quem está dentro do sistema de compras, e toda tentativa de entrar, deixa uma linha na tabela nova `registro_de_acesso` (migração 0060): quem, quando, de que endereço, a página, a compra e o que aconteceu. A linha fica 6 meses. Senha, e-mail e texto digitado não entram, e o próprio banco recusa. A página não espera a gravação, e a nuvem repete sozinha a que falhou. Teste: `tests/test_registro_de_acesso.py`.
- A página nova Registro de acesso (`/acessos`) mostra, filtra e baixa em planilha as linhas do registro, 50 por página. O setor de compras vê a prefeitura inteira, e quem cria os acessos de uma secretaria vê só a dela. Para os outros a página não existe.
