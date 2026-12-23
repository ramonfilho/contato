## Sem tag, 23/12/2026 (branch aviso-compra-mais-proxima-2026-12-23)

- Página das compras parecidas (Decisão 179): quando o modelo diz "nenhuma" e há compras de Contagem para mostrar, o aviso passa a ser "Não
  encontramos uma compra igual em Contagem. As mais próximas estão abaixo.". Antes ele dizia que não havia parecidas e mostrava as compras embaixo.
- Com a lista vazia, o aviso continua "Não encontramos compras parecidas em Contagem.".
- Não cria banco nem tabela: muda só o texto que a página monta.
- Testes: `tests/test_compras_para_escolher.py`.
