## Sem tag, 22/12/2026 (branch releitura-do-decreto-em-pdf-2026-12-22)

Decisão 105: a atualização mensal relê tudo. O Decreto 969/2023 (proteção de dados no município) era o único guardado em PDF, e a
varredura só relê texto. A releitura de 22/12/2026 leu 57 das 59 normas do catálogo por causa dele e da Lei 14.133, que não vem do portal
de Contagem.

- A semente troca o PDF pela página do portal da legislação (id 136451), no formato das outras. Nenhum recurso novo na nuvem.
- `semeia_o_que_falta` manda o PDF do estado para `anteriores/` quando a semente traz a mesma norma em texto. Nada é apagado.
- A página mostra o que o PDF de 2023 não tinha: o Decreto 1.797/2025 deu nova redação ao art. 16 e revogou os arts. 17 e 19. A tabela de
  decisões ganhou as três situações, lidas no texto do 1.797/2025.
- O PDF fica fora da releitura automática porque o robots.txt do portal da prefeitura não aceita robô na pasta dele.
