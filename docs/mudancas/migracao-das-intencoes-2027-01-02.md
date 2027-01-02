## Sem tag, 02/01/2027 (branch migracao-das-intencoes-2027-01-02)

- Migração 0081, só o banco: a tabela `intencao_de_registro_de_precos` guarda a cópia das intenções de registro de preços que estão no prazo, lidas dos dados abertos do Compras.gov.br. O Decreto 846/2023, artigo 12, manda consultá-las antes de cada compra.
- A tabela `consulta_as_intencoes` guarda o que cada compra viu na cópia e se a secretaria entra com o outro órgão ou não (Decisão 424). Ela segue a regra de acesso por linha: uma secretaria não vê a consulta de outra.
- A migração só acrescenta. O código que está no ar não conhece as tabelas e segue igual.
- A cópia é dado público, e o papel que lê em nome da pessoa não a alcança.
- Para desfazer: `scripts/desfaz_o_banco_ate_a_0080.sql`. Ele vem antes de qualquer roteiro de migração mais antiga.
