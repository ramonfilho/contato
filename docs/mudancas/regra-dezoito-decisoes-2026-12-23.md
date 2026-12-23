## Sem tag, 23/12/2026 (branch regra-dezoito-decisoes-2026-12-23)

- `contato/regra_no_texto_completado.py` (item 0.1.8): a regra escrita roda sobre a ementa inteira de 18 decisões do Tribunal de Contas de
  Minas que tinham sido rotuladas com o texto cortado, e só delas. As Denúncias 1160157 e 1164069 saem de "improcedente" e ficam
  aguardando classificação. Nas Denúncias 1189145 e 1148596 muda só a frase que resume a decisão. As outras 14 ficam iguais.
- A operação recusa qualquer conjunto diferente das 18 decisões escritas no código e só troca a linha que ainda tem o rótulo antigo
  inteiro. Ela roda na função da migração, depois dos rótulos do modelo forte.
- Nenhum banco e nenhuma tabela nova: o rótulo já mora em `decisao_do_tribunal`.
