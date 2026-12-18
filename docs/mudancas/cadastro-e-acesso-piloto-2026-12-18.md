## Sem tag, 18/12/2026 (branch cadastro-e-acesso-piloto-2026-12-18)

**O piloto de compras ganha o cadastro em cascata (prefeitura, setor de compras, sistema, secretaria) e o acesso por
secretaria.** É o passo 4 de `passos_base_e_sistema1_2026-12-18.md`. Decisão do Ramon, 18/12/2026 às 10:09:57: "Sistema nas
secretarias, ok, vamos assim. Controle por acesso." e "Vai com esse da prefeitura, dentro dele o setor de compras e dentro
dele cada dos sistemas."

- `contato/acesso_do_piloto.py` (novo): as tabelas `prefeitura`, `setor`, `sistema`, `secretaria`, `usuario` e `processo`
  (`ESQUEMA_SQL`). O processo é a linha que pertence a uma secretaria dentro de um sistema, e as tabelas dos passos
  seguintes (plano anual, compras, contratos) seguem o mesmo ancoramento na secretaria.
- Duas barreiras de acesso. A primeira é o Python (`cascata` e `processos` só devolvem o que o usuário alcança). A segunda é
  a regra de acesso por linha do Postgres: a leitura roda no papel `compras_acesso` (SET LOCAL ROLE), que só tem SELECT, não
  alcança a tabela `usuario` e só vê as linhas que as políticas permitem. Sem usuário na sessão, nenhuma linha sai.
- Login (`autenticar`): senha guardada com scrypt e sal próprio, só a biblioteca padrão. E-mail que não existe e senha
  errada dão a mesma recusa e gastam o mesmo tempo. Cinco erros seguidos bloqueiam a conta por 15 minutos.
- A cidade é dado: `contato/dados/cadastro_do_piloto_de_compras.json` (prefeitura, setor, os quatro sistemas e seis
  secretarias) e `semear_cadastro`, que não duplica ao rodar de novo. `instancias/compras_piloto_usuarios_exemplo.json` traz
  dois usuários fictícios de teste, um central e um da Saúde.
- `contato/lambdas/banco.py`: três operações novas, `acesso.entrar`, `acesso.cascata` e `acesso.processos`.

**O que não muda:** permissão, papel e agenda da AWS (nenhum arquivo do Terraform), a captação e o banco `venda`. Nenhuma
migração entra em `contato/migrations/`.

**O que espera o banco do piloto (passos 1 e 2):** a pasta de migrações própria do piloto recebe `ESQUEMA_SQL` junto com a
`chamada_de_ia`. O usuário da função do banco do piloto precisa ser membro do papel `compras_acesso` para o SET ROLE valer
(grant do passo 2). A carga do cadastro completo das 30 secretarias e a criação dos usuários reais também esperam o banco.

Testes: `tests/test_acesso_do_piloto.py` (14 casos, incluindo a secretaria que não lê linha de outra nem por consulta
direta no banco).
