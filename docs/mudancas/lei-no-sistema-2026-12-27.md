## Sem tag, 27/12/2026 (branch lei-no-sistema-2026-12-27)

O lugar onde a lei fica guardada inteira no sistema de compras, uma linha por parágrafo, inciso e alínea (Decisão 335).

- Migração 0069: `lei_guardada` (uma linha por norma, com o endereço oficial e o dia da última conferência) e `dispositivo_da_lei` (o texto literal, o
  capítulo, o endereço, a data da leitura, se está em vigor e a impressão digital). As duas só acrescentam e valem para todas as prefeituras.
  A mesma migração fecha a função `documentos_parados` (0059), que atendia a qualquer usuário do banco. Agora só o usuário do ar a chama.
- `contato/leis_fontes.py`: lê a norma no portal oficial (normas.leg.br, Câmara pelo LexML, Anvisa, Ministério do Trabalho, Assembleia de Minas, Bombeiros de
  Minas e TST), com o robots.txt de cada um. `contato/leis_corte.py` corta o texto. A lista das normas fica em `contato/dados/leis/leis.json`.
- `contato/leis_guardadas.py`: grava só o que mudou, abre os artigos de um assunto (`leis.assunto`) e confere um trecho palavra por palavra (`leis.trecho`).
- `contato/leis_conferencia.py`: a conferência de cada semana, dentro da etapa das fontes da leitura da noite. O artigo que mudou sai no aviso com as frases do
  redator que dependem dele (`contato/leis_citadas.py`). Nenhuma peça nova na nuvem.
- O texto compilado decide o que vale. A árvore de artigos do normas.leg.br não tinha o art. 44-A da Lei 14.133 e trazia o art. 193 sem a mudança de 2023, então ela
  só dá o endereço, a pontuação e as redações que saíram.
