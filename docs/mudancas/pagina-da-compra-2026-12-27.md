## Sem tag, 27/12/2026 (branch pagina-da-compra-2026-12-27)

A compra passa a andar dentro de uma página só, do pedido até o edital pronto para publicar.

- **O menu tem um lugar para as compras.** Compras fica no lugar de Novo pedido e de Processos de compra, e a compra nova começa no botão Nova compra. A lista mostra primeiro as que esperam por quem entrou. O endereço antigo, `/processos`, abre a mesma lista.
- **A página da compra** (`/compra`, em `contato/tela_da_compra.py`) mostra as 9 etapas, a situação de cada uma, com quem está a vez, o responsável e o prazo, que a pessoa preenche ali, o número do processo no SEI, os documentos, o histórico com quem fez cada ação, e os itens pedidos.
- **A página de cada documento** (`/documento`, em `contato/tela_do_documento.py`) mostra o texto por partes enquanto ele é escrito. A pessoa corrige uma parte, manda escrever de novo, envia, aprova ou devolve com o motivo, no fim do documento e na barra que acompanha a leitura.
- **As regras das etapas** moram em `contato/etapas_da_compra.py`, sem banco e sem tela. A secretaria envia, o setor de compras aprova ou devolve, e registra o sim do orçamento, do jurídico e da autoridade. Na compra que o setor de compras abre em nome de uma secretaria, ele faz também a parte dela, e o histórico mostra os dois nomes.
- **O banco** ganha quatro tabelas na migração 0057: as versões de cada documento, as partes de cada um, quem enviou, aprovou ou devolveu, e os campos que a pessoa preenche. Nada é corrigido por cima, e a regra de acesso por linha é a do processo.
- **O programa que escreve os documentos** grava pelas operações `documento.*`, na ordem que está no alto de `contato/documentos_do_processo.py`. Não existe fila: a tela chama na hora, e chama de novo sozinha quando a escrita para por 2 minutos. Enquanto ele não está ligado (`CONTATO_TELA_FUNCAO_REDATOR`), o botão fica apagado e diz por quê. O texto de exemplo (`contato/redator_de_exemplo.py`) só existe fora da nuvem.
- **A prova** é `tests/test_compra_no_navegador.py`: um navegador leva a compra pelas 9 etapas clicando nos botões, nos dois perfis, em 1280 e em 1800, e procura botão morto, volta errada e peça cortada.
