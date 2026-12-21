"""Decisão 54 do Ramon (20/12/2026, "Decisão 54, sim."): os contratos do Fundo Municipal de Saúde são da Secretaria de Saúde e os do
Fundo Municipal de Educação são da Secretaria de Educação. O cadastro liga o nome que o contrato traz a uma secretaria pelo nome ou
pelo apelido (secretaria.apelidos), e a migração 0036 e o arquivo do cadastro acrescentam os apelidos dos dois fundos.
Banco de teste com dados inventados e três papéis de secretaria, mais o setor central."""
import json

from contato import acesso_do_piloto as acesso
from contato import busca_do_piloto, db
from contato.lambdas import compras_banco

ORGAO = "00000000000191"
AGORA = "2026-12-20T10:00:00-03:00"
MIGRACAO = db.PASTA_MIGRACOES.parent / "migracoes_compras" / "0036_secretarias_e_fundos_de_contagem.sql"

# Os nomes que os contratos trazem, do jeito que estão nos dados (espaços triplos e acento solto incluídos).
FMS = "FMS   FUNDO MUNICIPAL DE SAÚDE"
FMS_SEM_ACENTO = "FMS FUNDO MUNICIPAL DE SAUDE"
FUNDO_DE_SAUDE_SEM_SIGLA = "FUNDO MUNICIPAL DE SAúDE"
FME = "FME   FUNDO MUNICIPAL DE EDUCAÇÃO"
FME_SEM_ACENTO = "FME FUNDO MUNICIPAL DE EDUCACAO"
OUTROS_FUNDOS = ["FMAS   FUNDO MUNICIPAL DE ASSISTÊNCIA SOCIAL", "FMTRS   FUNDO MUNICIPAL DE TRABALHO E RENDA SOLIDÁ", "Unidade Única",
                 "FUNDO MUNICIPAL DO IDOSO"]
SECRETARIA_DE_SAUDE, SECRETARIA_DE_EDUCACAO = "Secretaria Municipal de Saúde", "SECRETARIA MUNICIPAL DE EDUCAÇÃO"


def _contrato(con, chave, secretaria):
    con.execute(
        "INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, secretaria, objeto, valor, fornecedor_cnpj, fornecedor, assinada_em, "
        "situacao, copiado_em, atualizado_em) VALUES ('tce_mg', %s, %s, %s, %s, 1000, '11222333000181', 'Fornecedora Teste Ltda', "
        "'2026-03-02', 'Vigente', %s, %s)", (chave, ORGAO, secretaria, f"Fornecimento de material de teste {chave}", AGORA, AGORA))


CONTRATOS = ([(f"FMS-{i}", FMS) for i in range(4)] + [("FMS-SA", FMS_SEM_ACENTO), ("FMS-SG", FUNDO_DE_SAUDE_SEM_SIGLA),
                                                     ("SEC-SAUDE-1", SECRETARIA_DE_SAUDE)]
             + [(f"FME-{i}", FME) for i in range(3)] + [("FME-SA", FME_SEM_ACENTO), ("SEC-EDU-1", SECRETARIA_DE_EDUCACAO)]
             + [(f"OUTRO-{i}", nome) for i, nome in enumerate(OUTROS_FUNDOS)] + [("SEM-NOME", None)])


def _banco(novo_banco_url, cadastro):
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(con, cadastro)
    for papel, email, secretaria in (("central", "central", None), ("secretaria", "saude", "saude"),
                                     ("secretaria", "educacao", "educacao"), ("secretaria", "defesa", "defesa-social")):
        acesso.criar_usuario(con, prefeitura="contagem", email=f"{email}@teste.invalid", nome=email, papel=papel,
                             senha_clara=f"senha-{email}-0001", secretaria=secretaria)
    with db.escrever(con):
        for chave, secretaria in CONTRATOS:
            _contrato(con, chave, secretaria)
    return con


def _id(con, email):
    return con.execute("SELECT id FROM usuario WHERE email = %s", (f"{email}@teste.invalid",)).fetchone()["id"]


def _contratos_que_ve(con, email):
    """Os contratos que a busca geral devolve para o usuário (a palavra 'material' está no objeto de todos)."""
    r = busca_do_piloto.buscar(con, _id(con, email), "material de teste", limite=200)
    grupo = next(g for g in r["grupos"] if g["tipo"] == "contrato")
    assert grupo["total"] == len(grupo["itens"])  # nada cortado pelo limite
    return {i["numero"] for i in grupo["itens"]}


def _confere_a_separacao(con):
    saude = _contratos_que_ve(con, "saude")
    educacao = _contratos_que_ve(con, "educacao")
    assert saude == {f"FMS-{i}" for i in range(4)} | {"FMS-SA", "FMS-SG", "SEC-SAUDE-1"}      # os 3 nomes do fundo e a própria secretaria
    assert educacao == {f"FME-{i}" for i in range(3)} | {"FME-SA", "SEC-EDU-1"}
    assert saude.isdisjoint(educacao)                                                          # uma não vê os da outra
    assert _contratos_que_ve(con, "defesa") == set()                                           # a terceira secretaria não vê nenhum
    central = _contratos_que_ve(con, "central")
    assert central == {chave for chave, _ in CONTRATOS}                                        # a central vê o total de sempre
    assert {"OUTRO-0", "OUTRO-1", "OUTRO-2", "OUTRO-3", "SEM-NOME"} <= central - saude - educacao  # nenhum outro órgão foi ligado


def test_com_o_cadastro_do_arquivo_a_saude_e_a_educacao_veem_os_seus_fundos(novo_banco_url):
    con = _banco(novo_banco_url, acesso.carregar_cadastro())
    try:
        _confere_a_separacao(con)
    finally:
        con.close()


def test_a_migracao_0036_liga_os_dois_fundos_num_banco_que_ja_tinha_o_cadastro_antigo(novo_banco_url):
    antigo = acesso.carregar_cadastro()
    for s in antigo["secretarias"]:
        if s["slug"] in ("saude", "educacao"):
            s.pop("apelidos", None)
    con = _banco(novo_banco_url, antigo)
    try:
        assert _contratos_que_ve(con, "saude") == {"SEC-SAUDE-1"}      # antes: só o contrato com o nome da própria secretaria
        assert _contratos_que_ve(con, "educacao") == {"SEC-EDU-1"}
        assert len(_contratos_que_ve(con, "central")) == len(CONTRATOS)
        for _ in range(2):                                              # a segunda rodada não muda nada
            with db.escrever(con):
                con.execute(MIGRACAO.read_text(encoding="utf-8"))
            _confere_a_separacao(con)
        apelidos = {l["slug"]: json.loads(l["apelidos"]) for l in con.execute("SELECT slug, apelidos FROM secretaria").fetchall()}
        assert apelidos["saude"] == ["FMS FUNDO MUNICIPAL DE SAÚDE", "FUNDO MUNICIPAL DE SAÚDE"]
        assert apelidos["educacao"] == ["FME FUNDO MUNICIPAL DE EDUCAÇÃO"]
    finally:
        con.close()


def test_a_migracao_mantem_o_apelido_que_a_secretaria_ja_tinha_e_so_mexe_nas_duas(novo_banco_url):
    cadastro = acesso.carregar_cadastro()
    for s in cadastro["secretarias"]:
        if s["slug"] == "saude":
            s["apelidos"] = ["Secretaria de Saúde de antes"]
        if s["slug"] == "educacao":
            s.pop("apelidos", None)
    con = _banco(novo_banco_url, cadastro)
    try:
        antes = {l["slug"]: l["apelidos"] for l in con.execute("SELECT slug, apelidos FROM secretaria").fetchall()}
        with db.escrever(con):
            con.execute(MIGRACAO.read_text(encoding="utf-8"))
        depois = {l["slug"]: l["apelidos"] for l in con.execute("SELECT slug, apelidos FROM secretaria").fetchall()}
        assert json.loads(depois["saude"]) == ["Secretaria de Saúde de antes", "FMS FUNDO MUNICIPAL DE SAÚDE", "FUNDO MUNICIPAL DE SAÚDE"]
        assert {s for s in antes if antes[s] != depois[s]} == {"saude", "educacao"}   # as outras 27 secretarias ficam como estavam
    finally:
        con.close()


def test_o_arquivo_do_cadastro_leva_os_mesmos_apelidos_da_migracao():
    """semear_cadastro regrava os apelidos a partir do arquivo, então o arquivo tem de ter os mesmos que a migração põe."""
    cadastro = {s["slug"]: s.get("apelidos", []) for s in acesso.carregar_cadastro()["secretarias"]}
    assert cadastro["saude"] == ["FMS FUNDO MUNICIPAL DE SAÚDE", "FUNDO MUNICIPAL DE SAÚDE"]
    assert cadastro["educacao"] == ["FME FUNDO MUNICIPAL DE EDUCAÇÃO"]
    # os outros fundos só entram onde há fonte pública clara, e isso é conferido em tests/test_secretarias_de_contagem.py
    assert not any("FUNDO" in n.upper() for slug, a in cadastro.items() if slug in ("saude", "educacao") for n in a if n.split()[0] not in ("FMS", "FME", "FUNDO"))
