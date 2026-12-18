## Sem tag, 18/12/2026 (branch tela-do-piloto-2026-12-18)

**A tela do piloto de compras ganha login e senha, a navegação em cascata e uma página inicial para cada um dos quatro
sistemas, só como estrutura.** É o passo 5 de `passos_base_e_sistema1_2026-12-18.md`. Item do checklist, 18/12/2026: "Abrir a
tela na internet com login e senha, na ordem prefeitura, setor de compras e sistema, onde cada secretaria vê só o que é dela e
o setor central vê tudo." Esta PR parte da branch `cadastro-e-acesso-piloto-2026-12-18` (passo 4), e a base dela é essa branch.

- `contato/tela_do_piloto.py` (novo): rotas `/entrar` (GET e POST), `/sair` (POST), `/` e `/<sistema>`, a partir do caminho
  base `/prefeituras/compras`. A tela não abre o banco: usa `acesso.entrar`, `acesso.cascata` e `acesso.processos` da função
  do banco do piloto, e por isso cada pessoa vê o que a regra de acesso por secretaria devolve.
- Sessão: cookie assinado com HMAC-SHA256 (usuário e validade de 8 horas), `HttpOnly`, `Secure` e `SameSite=Lax`. Sair apaga o
  cookie. O segredo vem de `CONTATO_TELA_SEGREDO` (mínimo de 32 caracteres) e não tem valor padrão: sem ele a tela responde 503.
- Cinco senhas erradas seguidas bloqueiam a conta por 15 minutos (regra do passo 4), e a tela mostra a mesma mensagem para
  e-mail desconhecido e senha errada.
- Cabeçalhos: `no-store`, `X-Frame-Options: DENY`, `nosniff` e uma política de conteúdo que só aceita recursos do próprio site.
- As páginas são HTML sem CSS, sem script e sem fonte. A identidade visual, a biblioteca de componentes e o leiaute não foram
  escolhidos aqui e esperam a especificação da interface.

**O que não muda:** permissão, papel e agenda da AWS (nenhum arquivo do Terraform), o site no ar, o DNS e o Cloudflare.

**O que espera o banco e a nuvem:** a função da nuvem da tela (com endereço próprio), o segredo da sessão, a variável
`CONTATO_TELA_FUNCAO_BANCO` com o nome da função do banco do piloto, o repasse do caminho `/prefeituras/compras/` pelo site e a
prova com os dois usuários de teste.

Testes: `tests/test_tela_do_piloto.py` (13 casos, sobre um banco de teste).
