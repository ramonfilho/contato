## Sem tag, 22/12/2026 (branch conferencia-de-contagem-da-copia)

- A cópia noturna das 23:50 (`carga-mapa-compras-copia`) passa a conferir no banco do piloto, depois de gravar, cada chave que
  mandou: os contratos lidos da captação, as compras dos órgãos da lista e as compras de órgão de fora. A conferência é a operação
  nova `copia.conferir` da função do banco do piloto (`contato/conferencia_da_copia.py`), que só lê, numa transação só de leitura.
- A chave que não está no piloto faz a parte dela (contratos ou compras) falhar com até 50 chaves no texto do erro. A outra parte
  continua gravando, a rodada levanta o erro no fim e o alarme `carga-mapa-compras-copia-com-erro` manda o e-mail.
- A rodada que dá certo traz as contagens em `conferencia` (contratos) e em `compras.conferencia` (compras e de fora).
- Item 0.1.19 do sistema de compras de Contagem, Decisão 80 do Ramon (22/12/2026 às 11:24:08). Sem migração, sem recurso novo
  na nuvem e sem mudança no Terraform.
