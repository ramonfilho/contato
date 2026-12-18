## Sem tag, 18/12/2026 (branch permissao-funcoes-piloto-2026-12-18)

- O papel da publicação (`github-publica-captacao`) passa a chamar as duas funções do banco do piloto de compras
  (`carga-mapa-compras-migracao` e `carga-mapa-compras-banco`, regra `ChamaAsFuncoesDoBancoDoPiloto` da política `escrita`,
  em `infra/github/main.tf`). Com isso o workflow pode rodar a migração do banco `compras-piloto` e a prova de uma gravação e
  uma leitura.
- O mesmo papel passa a criar e mudar o endereço próprio da Lambda (function URL) só da função `carga-mapa-compras-tela`
  (regra `EnderecoDaTelaDoPiloto`), para o site repassar o caminho `/prefeituras/compras/` à tela. Apagar o endereço fica de
  fora.
- Nenhum teto muda: as ações cabem no teto da publicação de hoje nesses nomes. A política `escrita` passa de 3.466 para 3.931
  caracteres sem espaço (limite da AWS: 6.144), e o teto da publicação continua em 5.826. O plano esperado de `infra/github`
  na publicação é de 0 a criar, 1 a mudar (a política `escrita`) e 0 a destruir.
- `tests/test_teto_de_permissoes.py` ganha um caso que confere as duas regras, os nomes exatos e que o teto ainda veda a
  chamada, a permissão e a mudança do endereço fora do projeto. `infra/github/README.md` ganha a seção "As funções do piloto
  de compras".
