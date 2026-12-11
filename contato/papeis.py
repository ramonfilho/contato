"""As três listas de cargos que dizem com quem cada instância não fala.

Elas moravam em contato/envio.py, que saiu em 11/12/2026 junto com as tabelas vazias do envio de mensagens (migração
0012). As listas ficaram porque guardam decisão e lei, e porque o leitor do diário da Associação Mineira
(contato/fontes/dom_amm.py) usa a primeira para não carregar secretário no banco do partido. O sistema de envio que
for desenhado depois lê as listas daqui.

O papel vem na grafia do banco (minúscula, sem acento, com sublinhado), porque a migração 0002 recusa qualquer outra
grafia em pessoa.papel_publico.
"""

# A linha da Lei 9.504, art. 57-E: o partido nunca contata o agente público destes cargos.
PAPEIS_NUNCA_NO_PARTIDO = (
    "prefeito", "vice", "secretario", "chefe_gabinete", "diretor", "controlador", "procurador", "servidor",
)
# A venda não contata quem não tem cargo público.
PAPEIS_NUNCA_NA_VENDA = ("nao_eleito", "suplente", "lideranca")
# A trava da venda de 16/11/2026: a venda guarda estes eleitos de 2022 (tse.PAPEIS_DA_VENDA) e não fala com eles. O
# motivo é a decisão daquele dia, e não a Lei 9.504, por isso a lista fica separada da de cima. A decisão é por
# produto: a lista dos produtos com trava mora no catálogo ([trava_da_venda] produtos em instancias/produtos.toml,
# lida por config.produtos_com_trava). O vice_governador entrou em 16/11/2026, e com ele a lista tem os oito papéis da
# eleição geral que a venda guarda.
PAPEIS_FORA_DA_VENDA = (
    "governador", "vice_governador", "senador", "deputado_federal", "deputado_estadual", "deputado_distrital",
    "presidente", "vice_presidente",
)
