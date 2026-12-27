## Sem tag, 27/12/2026 (branch pdf-e-avisos-2026-12-27)

A pessoa baixa cada documento da compra em PDF, ou todos os prontos de uma vez, para pôr no SEI, o sistema oficial de processos da prefeitura.

- **O PDF tem o papel da prefeitura.** O brasão, o nome da secretaria, a faixa com o nome do documento e "Página 1 de 70" seguem os editais, estudos e termos que Contagem publicou em 2026. Saem assim o documento do pedido, o estudo técnico, o mapa de preços, o termo de referência, a requisição, o edital e a minuta, com os campos de assinatura no fim.
- **O texto é o da tela.** Um teste lê o PDF com o leitor do Chrome e compara palavra por palavra. O dado que falta sai sobre amarelo, e o documento que ainda não foi enviado leva a palavra Rascunho em toda página.
- **A tabela sai inteira.** A linha não se parte entre duas páginas, a cabeça volta em cada uma, e a tabela larga ganha folha deitada.
- **Baixar todos os prontos** (`/documento/baixar?tipo=todos`, em `contato/baixar_documentos.py`) entrega um arquivo .zip com os PDFs numerados na ordem do processo. O rascunho fica de fora.
- **Sem biblioteca nova.** A reportlab só abre com a Pillow, e as duas somam 8,5 MB. O pacote da função da tela tem 45,2 MB dos 52,4 MB que a nuvem aceita. Quem escreve o PDF é `contato/escrita_em_pdf.py`, com a letra livre Carlito, que tem as medidas da Calibri.
- **Avisos de prazo no alto da lista Compras** (`contato/avisos_da_compra.py`): o que voltou para corrigir, com o motivo, o que passou do prazo anotado para a etapa, e há quantos dias a compra mais antiga espera pela pessoa. A faixa do alto de toda página da compra diz os dias também. Nada sai por e-mail, e nada fica gravado.
- **O mapa de preços sai em PDF com um botão.** O botão "Baixar em PDF" fica no fim da pesquisa de preços e na tabela para o processo, e o mapa entra também em "Baixar todos os prontos". A descrição que ninguém escreveu deixou de aparecer como "None" na tabela e na planilha dos preços.
