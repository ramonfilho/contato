## Sem tag, 23/12/2026 (branch leitura-do-pdf-misto-2026-12-23)

- A leitura das 00:30 reconhece o arquivo misto, que tem páginas de texto e páginas escaneadas. A regra antiga olhava a média do arquivo
  inteiro (menos de 50 caracteres por página), e a página escaneada no meio do texto ficava vazia sem aviso. Agora a decisão é página a
  página (`contato/referencia_ao_plano.py`), e o ZIP segue a mesma regra, inclusive com um PDF escaneado ao lado de um PDF de texto.
- Vai à leitura de imagem a página com menos de 50 caracteres que mostra conteúdo: imagem em pelo menos 10% da página que não seja folha
  em branco, ou letras desenhadas em curvas. Os cortes saíram de 1.408 páginas sem texto de Contagem: as 6 que a regra chama de branco
  não deram texto nenhum no OCR.
- O leitor manda `paginas_sem_texto` com o texto, e `documentos_da_compra.gravar_texto` põe o arquivo na fila da leitura de imagem
  (`leitura_de_imagem_do_documento`, motivo `escaneado`) enquanto essas páginas estiverem vazias no texto guardado.
- A leitura de imagem lê só essas páginas (`texto_do_misto`, método `pdfminer+ocr_das_paginas_sem_texto`). O texto das outras não muda.
- Não há migração, tabela, coluna, operação nova nem mudança no Terraform. A função do banco e a imagem do contêiner sobem juntas, porque a
  função antiga recusa o campo `paginas_sem_texto`.
