## Sem tag, 2026-12-18 (branch pdf-do-plano-endereco-com-acento-2026-12-18)

**Conserto do endereço do PDF do plano anual na leitura da secretaria (PR 168).** Só código e teste: nada publicado nem invocado na nuvem, nenhum pedido ao site da prefeitura a partir do Mac.

- Para que serve: a função `carga-mapa-compras-leitor` baixar o PDF do plano, cujo nome tem "ÇÕ" e espaços. Consome o link da página de transparência da prefeitura. Quem usa: a operação `plano.secretarias` e, depois dela, o painel por secretaria. Prova: disparo simulado na nuvem `{"op":"plano.secretarias","hoje":"2026-12-18"}` com secretaria em 580 de 580 linhas e o segundo disparo mudando 0.
- O erro: no primeiro disparo na nuvem a função falhou com `'ascii' codec can't encode characters`, porque `pdfs_publicados` só trocava espaço por %20 e o urllib recusa letra fora do ASCII. Os testes usavam um `buscar` falso e nunca passavam pelo urllib.
- O conserto (`contato/compras_leitor.py`): `endereco_seguro` codifica em UTF-8 tudo que não é ASCII e o espaço, e deixa como está o que já vem com %XX. Passa por ele a lista de PDFs e o ponto por onde saem a página e o PDF (`buscar_do_portal_da_prefeitura`).
- Conferência de domínio (nota da conferência independente): antes de baixar, o PDF precisa estar em https no mesmo domínio da página oficial (`www.` ignorado), senão a leitura para com erro claro e sem pedir o arquivo. Um redirecionamento para outro domínio também para a leitura.
- Testes (`tests/test_compras_leitor.py`): endereços com acento, espaço, % já codificado e misto, o urllib de verdade contra um servidor local do próprio teste (127.0.0.1, sem internet) conferindo o caminho que chega ao servidor, e o PDF de outro domínio que não chega a ser pedido.
- Identificação do robô: continua `carga-mapa/1.0`, sem contato.
