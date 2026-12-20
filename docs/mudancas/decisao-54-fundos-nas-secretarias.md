## Sem tag, 20/12/2026 (branch decisao-54-fundos-nas-secretarias)

**Os contratos do Fundo Municipal de Saúde passam a ser da Secretaria de Saúde, e os do Fundo Municipal de Educação, da Secretaria de Educação.**
Decisão 54 do Ramon, 20/12/2026: "Decisão 54, sim." A pergunta era se os contratos dos dois fundos ligam às duas secretarias. Antes, o cadastro do
piloto não reconhecia "FMS   FUNDO MUNICIPAL DE SAÚDE" (485 contratos) nem "FME   FUNDO MUNICIPAL DE EDUCAÇÃO" (187), e só o perfil central via esses
contratos, na busca geral e na aba de fornecedores.

- A ligação usa o que já existia: a coluna `secretaria.apelidos`, comparada sem acento, sem maiúscula e com os espaços juntados. A migração
  `contato/migracoes_compras/0038_fundos_de_saude_e_educacao_nas_secretarias.sql` acrescenta os apelidos "FMS FUNDO MUNICIPAL DE SAÚDE" e "FUNDO MUNICIPAL
  DE SAÚDE" à Saúde e "FME FUNDO MUNICIPAL DE EDUCAÇÃO" à Educação. Não tira apelido que já existia, não repete e pode rodar de novo.
- O número 0038 é provisório. A 0035, a 0036 e a 0037 estão reservadas por PRs abertos, então a checagem de numeração acusa o salto, e quem entrar
  depois renumera na junta. `tests/migracoes_reservadas.py` completa esses três números nos testes.
- `contato/dados/cadastro_do_piloto_de_compras.json` leva os mesmos apelidos, porque `semear_cadastro` regrava a coluna a partir dele e desfaria a migração.
- Nenhum outro órgão foi ligado. Nenhum contrato foi alterado: a ligação é feita na leitura, pelo nome que cada contrato traz.
- Cópia local dos 2.223 contratos (contratos com CNPJ de empresa, sem os absorvidos como cópia de outro): a Saúde passa de 75 para 535 contratos
  (67 para 407 empresas), a Educação de 3 para 192 (3 para 133), e a central fica em 2.105 contratos e 1.145 empresas.
- Teste novo: `tests/test_fundos_nas_secretarias.py`. A Saúde vê os do fundo de Saúde, a Educação vê os do fundo de Educação, uma não vê os da outra,
  uma terceira secretaria não vê nenhum dos dois, e a central vê o mesmo total.
