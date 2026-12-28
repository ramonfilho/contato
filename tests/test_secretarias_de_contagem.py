"""Ordem do Ramon (21/12/2026): "As secretarias já vão cadastradas aqui. Na implantação a gente só muda coisas pontuais que forem necessárias,
como as do checklist." Cada nome de secretaria, de órgão ou de fundo que os contratos de Contagem trazem e que tem fonte pública clara fica
ligado à secretaria certa (cadastro_do_piloto_de_compras.json e migração 0036), e o que não tem fonte clara fica só para o setor central.
Banco de teste com dados inventados: um contrato por nome lido (os nomes são os da cópia local de 18/12/2026) e usuários de secretaria."""
import json

import pytest

from contato import acesso_do_piloto as acesso
from contato import busca_do_piloto, db, plano_pdf
from contato.lambdas import compras_banco

ORGAO = "00000000000191"
AGORA = "2026-12-21T10:00:00-03:00"
MIGRACAO = db.PASTA_MIGRACOES.parent / "migracoes_compras" / "0036_secretarias_e_fundos_de_contagem.sql"

# nome que o contrato traz -> secretaria dona. Só entra o que tem fonte (portal.contagem.mg.gov.br/portal/secretarias e LC 380/2025).
LIGADOS = {
    "FMS   FUNDO MUNICIPAL DE SAÚDE": "saude", "FUNDO MUNICIPAL DE SAúDE": "saude", "Secretaria Municipal de Saúde": "saude",
    "FME   FUNDO MUNICIPAL DE EDUCAÇÃO": "educacao", "SECRETARIA MUNICIPAL DE EDUCAÇÃO": "educacao",
    "SECRETARIA MUNICIPAL DE OBRAS E SERVIÇOS URBANOS": "obras", "SEC MUN DE OBRAS E SERVICOS URBANOS": "obras",
    "SECRETARIA MUNICIPAL DE OBRAS": "obras", "FUNDO MUNICIPAL DE SANEAMENTO": "obras",
    "TRANSCON   AUTARQUIA MUNICIPAL DE TRÂNSITO E TRANS": "transcon", "TRANSCON AUTARQUIA MUNICIPAL DE TRANSITO E TRANSPO": "transcon",
    "TRANSCON AUTARQUIA MUNICIPAL DE TRÂNSITO E TRANSP": "transcon", "Autarquia Municipal de Trânsito e Transporte de Contagem": "transcon",
    "AUTARQUIA MUNICIPAL DE TRÂNSITO E TRANSPORTE DE CONTAGEM": "transcon",
    "FUNEC   FUNDAÇÃO DE ENSINO DE CONTAGEM": "fundacao-de-ensino-de-contagem", "FUNEC FUNDACAO DE ENSINO DE CONTAGEM": "fundacao-de-ensino-de-contagem",
    "SECRETARIA MUNICIPAL DE DIREITOS HUMANOS E CIDADAN": "direitos-humanos-e-cidadania",
    "SECRETARIA MUN. DE MEIO AMBIENTE E DESENV. SUSTENT": "meio-ambiente-e-desenvolvimento-sustentavel",
    "SECRETARIA MUN. DE DESENV. SOCIAL, TRABALHO E SAN": "desenvolvimento-social-e-seguranca-alimentar",
    "SECRETARIA MUN.DE DESENV.SOCIAL,TRABALHO E SAN": "desenvolvimento-social-e-seguranca-alimentar",
    "SECRETARIA MUNICIPAL DE PLANEJAMENTO, ORÇAMENTO E": "planejamento-orcamento-e-gestao",
    "SECRETARIA MUNICIPAL DE GOVERNO": "governo-e-participacao-popular",
    "SECRETARIA MUNICIPAL DE LICITAÇÕES E CONTRATOS": "licitacao-e-contratos",
    "SECRETARIA MUNICIPAL DE ESPORTE,LAZER E JUVENT": "esportes-e-lazer", "SECRETARIA MUNICIPAL DE ESPORTE, LAZER E JUVENTUDE": "esportes-e-lazer",
    "SECRETARIA MUNICIPAL DE ESPORTE E LAZER": "esportes-e-lazer",
    "PARC AUTARQUIA MUNICIPAL DE PARQUES E PRACAS DE C": "parques-e-pracas-de-contagem",
    "PARC   AUTARQUIA MUNICIPAL DE PARQUES E PRAÇAS DE": "parques-e-pracas-de-contagem",
    "AUTARQUIA MUNICIPAL DE PARQUES E PRAÇAS CONTAGEM - PARC": "parques-e-pracas-de-contagem",
    "SECRETARIA MUNICIPAL DE ADMINISTRCAO": "administracao", "SECRETARIA MUNICIPAL DE ADMINISTRAÇÃO": "administracao",
    "SECRETARIA MUNICIPAL DE DESENV.ECONÔMICO": "desenvolvimento-economico",
    "FMIC   FUNDO MUNICIPAL DE INCENTIVO À CULTURA": "cultura", "FUMPAC   FUNDO MUNICIPAL DE PROTEÇÃO AO PATRIMÔNIO": "cultura",
    "SECRETARIA MUNICIPAL DE CULTURA": "cultura",
    "FUMHIS   FUNDO MUNICIPAL DE HABITAÇÃO E INTERESSE": "habitacao",
    "FMCI   FUNDO MUNICIPAL DE CONTROLE INTERNO": "controladoria-geral-do-municipio",
    "INSTITUTO DE PREVIDENCIA SERV PUBLICOS IPREVICON": "iprevicon", "Instituto de Previdência dos Servidores Públicos": "iprevicon",
    "Gabinete do Prefeito": "gabinete-da-prefeita", "Secretaria-Geral do Município": "geral",
}
# nomes sem fonte clara: ficam só para o setor central e viram dúvida no checklist de implantação
DUVIDAS = [
    "Unidade Única", "Prefeitura Municipal de Contagem", "PREFEITURA MUNICIPAL DE CONTAGEM - MG", "CONTERRA   EM LIQUIDAÇÃO",
    "FMAS FUNDO MUNICIPAL DE ASSISTENCIA SOCIAL", "FMAS   FUNDO MUNICIPAL DE ASSISTÊNCIA SOCIAL",
    "FMSAN   FUNDO MUNIC. DE SEGURANÇA ALIMENTAR E NUTR", "PREVICON   FUNDO DE PREV.DOS SERV.MUN. CONTAGEM",
    "SECRETARIA MUNICIPAL DE DESENVOLVIMENTO URBANO E H", "FUNDO MUNICIPAL DE DESENVOLVIMENTO ECONÔMICO",
    "FUNDO MUNICIPAL DE PROTEÇÃO E DEFESA DO CONSUMIDOR", "FUNDO MUNICIPAL DO IDOSO", "FUNTURC   FUNDO DE TURISMO DE CONTAGEM",
    "FMTRS   FUNDO MUNICIPAL DE TRABALHO E RENDA SOLIDÁ", None,
]
# os apelidos que o cadastro já tinha antes desta extensão (e antes da Decisão 54)
APELIDOS_ANTES = {"licitacao-e-contratos": ["Secretaria Municipal de Licitação e Contratos"],
                  "transcon": ["Autarquia Municipal de Trânsito e Transportes"]}
NOVAS = {"chefia-de-gabinete", "iprevicon"}
# o apelido que entrou no arquivo depois da migração 0036, e que chega ao banco pela publicação, que grava o cadastro do arquivo. É o nome que o plano anual de 2027 usa, em 48 linhas (27/12/2026)
DEPOIS_DA_MIGRACAO = {"iprevicon": ["Instituto de Previdência dos Servidores Públicos"]}
USUARIOS = ("saude", "obras", "cultura", "habitacao", "transcon", "esportes-e-lazer")
CONTRATOS = [(f"L-{i}", n) for i, n in enumerate(LIGADOS)] + [(f"D-{i}", n) for i, n in enumerate(DUVIDAS)]


def _contrato(con, chave, secretaria):
    con.execute(
        "INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, secretaria, objeto, valor, fornecedor_cnpj, fornecedor, assinada_em, "
        "situacao, copiado_em, atualizado_em) VALUES ('tce_mg', %s, %s, %s, %s, 1000, '11222333000181', 'Fornecedora Teste Ltda', "
        "'2026-03-02', 'Vigente', %s, %s)", (chave, ORGAO, secretaria, f"Fornecimento de material de teste {chave}", AGORA, AGORA))


def _banco(novo_banco_url, cadastro):
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(con, cadastro)
    acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="central", papel="central",
                         senha_clara="senha-central-0001", secretaria=None)
    for slug in USUARIOS:
        acesso.criar_usuario(con, prefeitura="contagem", email=f"{slug}@teste.invalid", nome=slug, papel="secretaria",
                             senha_clara=f"senha-{slug}-0001", secretaria=slug)
    with db.escrever(con):
        for chave, secretaria in CONTRATOS:
            _contrato(con, chave, secretaria)
    return con


def _contratos_que_ve(con, email):
    uid = con.execute("SELECT id FROM usuario WHERE email = %s", (f"{email}@teste.invalid",)).fetchone()["id"]
    r = busca_do_piloto.buscar(con, uid, "material de teste", limite=200)
    grupo = next(g for g in r["grupos"] if g["tipo"] == "contrato")
    assert grupo["total"] == len(grupo["itens"])
    return {i["numero"] for i in grupo["itens"]}


def _confere(con):
    esperado = {s: {f"L-{i}" for i, (n, d) in enumerate(LIGADOS.items()) if d == s} for s in USUARIOS}
    vistos = {s: _contratos_que_ve(con, s) for s in USUARIOS}
    for s in USUARIOS:
        assert esperado[s] and vistos[s] == esperado[s], s                    # cada secretaria vê os seus, e só os seus
    for a in USUARIOS:
        for b in USUARIOS:
            assert a == b or vistos[a].isdisjoint(vistos[b]), (a, b)          # nenhuma vê os de outra
    central = _contratos_que_ve(con, "central")
    assert central == {chave for chave, _ in CONTRATOS}                       # a central vê o total de sempre
    duvidas = {f"D-{i}" for i in range(len(DUVIDAS))}
    assert duvidas <= central and all(duvidas.isdisjoint(v) for v in vistos.values())   # dúvida só para a central


def test_com_o_cadastro_do_arquivo_cada_secretaria_ve_os_seus(novo_banco_url):
    con = _banco(novo_banco_url, acesso.carregar_cadastro())
    try:
        _confere(con)
    finally:
        con.close()


def test_a_migracao_liga_os_mesmos_nomes_num_banco_com_o_cadastro_antigo(novo_banco_url):
    antigo = acesso.carregar_cadastro()
    antigo["secretarias"] = [s for s in antigo["secretarias"] if s["slug"] not in NOVAS]
    for s in antigo["secretarias"]:
        s.pop("apelidos", None)
        if s["slug"] in APELIDOS_ANTES:
            s["apelidos"] = list(APELIDOS_ANTES[s["slug"]])
    con = _banco(novo_banco_url, antigo)
    try:
        assert _contratos_que_ve(con, "obras") == {f"L-{i}" for i, (n, d) in enumerate(LIGADOS.items()) if n == "SECRETARIA MUNICIPAL DE OBRAS"}
        for _ in range(2):                                                      # a segunda rodada não muda nada
            with db.escrever(con):
                con.execute(MIGRACAO.read_text(encoding="utf-8"))
            _confere(con)
        no_banco = {l["slug"]: json.loads(l["apelidos"]) for l in con.execute("SELECT slug, apelidos FROM secretaria").fetchall()}
        do_arquivo = {s["slug"]: [a for a in s.get("apelidos", []) if a not in DEPOIS_DA_MIGRACAO.get(s["slug"], ())] for s in acesso.carregar_cadastro()["secretarias"]}
        assert no_banco == do_arquivo                                           # migração e arquivo dizem a mesma coisa, inclusive a ordem
        assert NOVAS <= set(no_banco)
        assert {l["slug"]: l["administracao"] for l in con.execute("SELECT slug, administracao FROM secretaria").fetchall()}["iprevicon"] == "indireta"
    finally:
        con.close()


def test_nenhum_nome_pertence_a_duas_secretarias_e_as_duvidas_nao_pertencem_a_nenhuma():
    cadastro = acesso.carregar_cadastro()["secretarias"]
    dono: dict[str, str] = {}
    for s in cadastro:
        for nome in [s["nome"], *s.get("apelidos", [])]:
            assert dono.setdefault(plano_pdf.normalizar(nome), s["slug"]) == s["slug"], nome
    for nome in DUVIDAS:
        assert plano_pdf.no_cadastro(nome, cadastro) is None, nome
    for nome, slug in LIGADOS.items():
        achada = plano_pdf.no_cadastro(nome, cadastro)
        assert achada is not None and achada["slug"] == slug, nome
    assert NOVAS <= {s["slug"] for s in cadastro}


@pytest.mark.parametrize("slug", sorted(NOVAS))
def test_as_duas_unidades_novas_nao_criam_usuario(novo_banco_url, slug):
    con = _banco(novo_banco_url, acesso.carregar_cadastro())
    try:
        assert con.execute("SELECT count(*) AS n FROM usuario WHERE secretaria_id = (SELECT id FROM secretaria WHERE slug = %s)",
                           (slug,)).fetchone()["n"] == 0
    finally:
        con.close()
