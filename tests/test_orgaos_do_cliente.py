"""A lista de órgãos do cliente no banco e a rotina que acha o órgão que faltava (18/12/2026).

O portal é o simulado de tests/test_compras_leitor.py (respostas gravadas de verdade, nenhuma chamada à rede) e a função do banco do
piloto é a de verdade sobre o Postgres de teste. Os órgãos de fora da lista são fictícios (CNPJ inventado), cada um com a esfera e o
poder que o portal declararia."""
from __future__ import annotations

import json
import shutil

import pytest

from contato import compras_leitor, config, db, orgaos_do_cliente
from contato.lambdas import EventoInvalido, compras_banco
from test_compras_leitor import CLIENTE, CNPJ, HOJE, IBGE, SEM_LIMITE, Portal, cliente

MUNICIPAL = "22222222000101"   # um fundo municipal do Executivo que a lista não tem
ESTADUAL = "33333333000102"    # um órgão do Estado
CONSORCIO = "44444444000103"  # municipal, mas o nome é de consórcio de municípios
CAMARA = "18561209000190"      # a Câmara: entrou pela semente (critério de 18/12/2026) e sai em 19/12/2026 (migração 0026)
IPREVICON = "66108837000167"
TRANSCON = "08435854000102"    # sai da lista em 19/12/2026 (migração 0026): processo com setor de licitações próprio
FUNEC = "16694465000120"       # idem, a Fundação de Ensino de Contagem
PMMG = "16695025000197"        # a Polícia Militar, um dos 7 do Estado e da União que saem em 20/12/2026 (migração 0031)
CEASA = "17504325000104"       # outro dos 7, com o motivo da 0012 que pede conferência
# Os 7 cadastros do Estado e da União que a migração 0012 incluiu e a 0031 tira da lista (Decisão 29 do Ramon, 20/12/2026).
DO_ESTADO_E_DA_UNIAO = (PMMG, "16907746000113", CEASA, "05487631000109", "00394494010441", "00394494011928", "00394494011090")
EM_DUVIDA = ("03389126000198", "17322264000164", "65179400000151")  # CBMMG, IMEQ e IMA, em dúvida desde a migração 0012


class PortalComOrgaos(Portal):
    """O portal de mentira com compras de vários órgãos de fora: {cnpj: (nome, esfera, poder)}."""

    def __init__(self, orgaos: dict, **kw) -> None:
        super().__init__(**kw)
        self.orgaos = orgaos

    def do_municipio(self, q: dict) -> tuple[int, bytes]:
        codigo, corpo = super().do_municipio(q)
        if codigo != 200:
            return codigo, corpo
        dados = json.loads(corpo)
        tudo = [i for pagina in self.paginas for i in pagina]
        proprios = len(tudo)
        n = int(q["pagina"])
        fatia = []
        for posicao, item in enumerate(dados["data"], start=(n - 1) * 50):
            if posicao >= proprios:
                cnpj = list(self.orgaos)[(posicao - proprios) % len(self.orgaos)]
                nome, esfera, poder = self.orgaos[cnpj]
                item["orgaoEntidade"] = {"cnpj": cnpj, "razaoSocial": nome, "esferaId": esfera, "poderId": poder}
                item["numeroControlePNCP"] = f"{cnpj}-1-{posicao:06d}/2026"
            fatia.append(item)
        dados["data"] = fatia
        return codigo, json.dumps(dados).encode()


ORGAOS = {MUNICIPAL: ("FUNDO MUNICIPAL DE TESTE", "M", "N"), ESTADUAL: ("INSTITUTO ESTADUAL DE TESTE", "E", "E"),
          CONSORCIO: ("CONSORCIO INTERMUNICIPAL DE TESTE", "M", "E")}


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


@pytest.fixture
def pedir(con):
    def _pedir(op: str, argumentos: dict):
        argumentos = json.loads(json.dumps(argumentos))
        return json.loads(json.dumps(compras_banco.executar(con, op, argumentos)))
    return _pedir


def situacao(con, cnpj: str):
    linha = con.execute("SELECT situacao FROM orgao_do_cliente WHERE cnpj = %s", (cnpj,)).fetchone()
    return linha[0] if linha else None


def ler(pedir, portal=None, cliente_do_banco=None):
    portal = portal or PortalComOrgaos(ORGAOS)
    portal.outros = 8
    base = cliente_do_banco or compras_leitor.com_orgaos_do_banco({**CLIENTE, "cnpjs": [], "cnpj_do_pdf": CNPJ}, pedir)
    return compras_leitor.ler_compras(pedir, cliente(portal), base, HOJE, SEM_LIMITE, modalidades=[6]), base


def test_a_semente_traz_os_25_orgaos_incluidos_e_as_excecoes_com_motivo(con, pedir):
    r = pedir("orgaos_do_cliente.listar", {})
    assert len(r["cnpjs"]) == 28 and CNPJ in r["cnpjs"] and CAMARA not in r["cnpjs"] and IPREVICON in r["cnpjs"]
    # TransCon, FUNEC e Câmara (migração 0026) e os 7 do Estado e da União (migração 0031). CBMMG, IMEQ e IMA, sem prova (migracao 0012)
    assert r["excecoes"] == 10 and r["em_duvida"] == 3
    linhas = con.execute("SELECT cnpj, motivo, origem, decidido_em FROM orgao_do_cliente").fetchall()
    assert len(linhas) == 41 and all(l["motivo"] and l["decidido_em"] for l in linhas)
    assert {l["cnpj"] for l in linhas if l["origem"] != "semente"} == {TRANSCON, FUNEC, CAMARA, *DO_ESTADO_E_DA_UNIAO}
    assert situacao(con, CAMARA) == "excecao" and situacao(con, IPREVICON) == "incluido"
    prova = con.execute("SELECT prova FROM orgao_do_cliente WHERE cnpj = %s", (IPREVICON,)).fetchone()["prova"]
    assert "tce_mg" in prova


def test_a_configuracao_nao_traz_mais_a_lista_de_cnpjs():
    assert "cnpjs" not in config.carregar("compras").dados["cliente"]


def test_a_leitura_poe_todo_orgao_novo_em_duvida_inclusive_o_municipal(con, pedir):
    # Ramon, 19/12/2026, à pergunta "órgão municipal novo entra sozinho ou espera uma pessoa?": "órgão novo fica em dúvida e o vetor fica pra depois".
    r, _ = ler(pedir)
    assert sorted((d["cnpj"], d["compras"]) for d in r["orgaos"]["novas_duvidas"]) == [(MUNICIPAL, 3), (ESTADUAL, 3), (CONSORCIO, 2)]
    assert situacao(con, MUNICIPAL) == "duvida" and situacao(con, ESTADUAL) == "duvida" and situacao(con, CONSORCIO) == "duvida"
    assert r["orgaos"]["em_duvida"] == 6 and r["orgaos"]["orgaos_vistos"] == 3 and "incluidos" not in r["orgaos"]
    linha = con.execute("SELECT motivo, prova, origem FROM orgao_do_cliente WHERE cnpj = %s", (MUNICIPAL,)).fetchone()
    assert "órgão novo fica em dúvida e o vetor fica pra depois" in linha["motivo"] and "municipal" in linha["motivo"]
    assert linha["origem"] == "rotina" and linha["prova"] is None
    assert MUNICIPAL not in pedir("orgaos_do_cliente.listar", {})["cnpjs"]


def test_a_previdencia_fica_na_lista_e_a_camara_continua_fora_depois_da_rodada(con, pedir):
    ler(pedir)
    lista = pedir("orgaos_do_cliente.listar", {})["cnpjs"]
    assert CAMARA not in lista and IPREVICON in lista and situacao(con, CAMARA) == "excecao"


def test_estado_com_contrato_que_paga_o_orgao_fica_em_duvida_com_a_pista_escrita(con, pedir):
    con.execute("INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, orgao, objeto, fornecedor_cnpj, fornecedor, copiado_em, atualizado_em) "
                "VALUES ('pncp', 'C1', %s, 'MUNICIPIO DE CONTAGEM', 'convênio de apoio', %s, 'INSTITUTO ESTADUAL DE TESTE', '2026-12-18T03:00:00-03:00', '2026-12-18T03:00:00-03:00')", (CNPJ, ESTADUAL))
    r, _ = ler(pedir)
    estadual = next(d for d in r["orgaos"]["novas_duvidas"] if d["cnpj"] == ESTADUAL)
    assert "pncp:C1" in estadual["pista"]
    linha = con.execute("SELECT situacao, prova, origem, motivo FROM orgao_do_cliente WHERE cnpj = %s", (ESTADUAL,)).fetchone()
    assert linha["situacao"] == "duvida" and "pncp:C1" in linha["prova"] and linha["origem"] == "rotina" and "coluna prova" in linha["motivo"]
    ler(pedir)
    assert situacao(con, ESTADUAL) == "duvida" and ESTADUAL not in pedir("orgaos_do_cliente.listar", {})["cnpjs"]


def test_duas_rodadas_nao_promovem_a_duvida_nem_com_compra_que_cita_a_prefeitura(con, pedir):
    ler(pedir)
    lista = pedir("orgaos_do_cliente.listar", {})
    con.execute("UPDATE compra_de_orgao_fora_da_lista SET objeto = 'Obra para a Prefeitura de Contagem' WHERE cnpj_orgao = %s", (ESTADUAL,))
    for ciclo in ("2026-12-19", "2026-12-20"):
        r = pedir("orgaos_do_cliente.classificar", {"ciclo": ciclo, "cidade": "Contagem"})
        assert r["novas_duvidas"] == [] and r["em_duvida"] == 6
    assert {situacao(con, c) for c in (MUNICIPAL, ESTADUAL, CONSORCIO)} == {"duvida"}
    assert pedir("orgaos_do_cliente.listar", {}) == lista


def test_a_rodada_lista_os_orgaos_que_so_existem_no_arquivo_do_tribunal(con, pedir):
    con.execute("INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, orgao, objeto, copiado_em, atualizado_em) "
                "VALUES ('tce_mg', 'T1', NULL, 'FUNDO DE PREVIDÊNCIA DE TESTE', 'x', '2026-12-18T03:00:00-03:00', '2026-12-18T03:00:00-03:00')")
    r, _ = ler(pedir)
    assert r["orgaos"]["so_do_tribunal"] == [{"orgao": "FUNDO DE PREVIDÊNCIA DE TESTE", "fonte": "tce_mg", "contratos": 1}]


def test_o_orgao_que_a_pessoa_inclui_ja_e_lido_na_rodada_seguinte(con, pedir):
    ler(pedir)
    assert contar_do(con, MUNICIPAL) == 0 and situacao(con, MUNICIPAL) == "duvida"
    r = pedir("orgaos_do_cliente.decidir", {"cnpj": MUNICIPAL, "situacao": "incluido", "dia": "2026-12-19",
                                           "motivo": "a compra do fundo passa pela secretaria de compras"})
    assert r["antes"] == "duvida" and r["depois"] == "incluido"
    portal = PortalComOrgaos(ORGAOS)
    portal.outros = 8
    base = compras_leitor.com_orgaos_do_banco({**CLIENTE, "cnpjs": [], "cnpj_do_pdf": CNPJ}, pedir)
    assert MUNICIPAL in base["cnpjs"] and len(base["cnpjs"]) == 29
    r = compras_leitor.ler_compras(pedir, cliente(portal), base, HOJE, SEM_LIMITE, modalidades=[6], refazer=True)
    assert contar_do(con, MUNICIPAL) == 3 and r["compras_de_outros_orgaos"] == 5


def contar_do(con, cnpj: str) -> int:
    return con.execute("SELECT count(*) FROM compra_publicada_do_orgao WHERE cnpj_orgao = %s", (cnpj,)).fetchone()[0]


def test_a_rodada_repetida_nao_inclui_nem_duplica_e_cada_rodada_deixa_uma_linha(con, pedir):
    ler(pedir)
    antes = con.execute("SELECT count(*) FROM compra_de_orgao_fora_da_lista").fetchone()[0]
    r2, _ = ler(pedir)
    assert r2["orgaos"]["novas_duvidas"] == [] and r2["orgaos"]["em_duvida"] == 6
    assert con.execute("SELECT count(*) FROM compra_de_orgao_fora_da_lista").fetchone()[0] == antes
    rodadas = con.execute("SELECT orgaos_vistos, incluidos, em_duvida, detalhe FROM rodada_de_orgaos ORDER BY id").fetchall()
    assert [(r["incluidos"], r["em_duvida"]) for r in rodadas] == [(0, 6), (0, 6)]
    assert sorted(d["cnpj"] for d in json.loads(rodadas[0]["detalhe"])["novas_duvidas"]) == sorted([MUNICIPAL, ESTADUAL, CONSORCIO])


def test_as_duvidas_trazem_nome_quantidade_e_texto_da_compra_e_a_pessoa_decide(con, pedir):
    ler(pedir)
    lista = pedir("orgaos_do_cliente.duvidas", {})["duvidas"]
    estadual = next(d for d in lista if d["cnpj"] == ESTADUAL)
    assert estadual["nome"] == "INSTITUTO ESTADUAL DE TESTE" and estadual["compras"] == 3 and 0 < len(estadual["textos"]) <= 3
    assert estadual["textos"][0]["objeto"] and estadual["textos"][0]["link_do_portal"].startswith("http")
    assert "estadual" in estadual["motivo"] and "Poder Executivo" in estadual["motivo"] and estadual["prova"] is None
    assert "o vetor fica pra depois" in estadual["motivo"]
    r = pedir("orgaos_do_cliente.decidir", {"cnpj": ESTADUAL, "situacao": "incluido", "dia": "2026-12-19",
                                           "motivo": "comprou pela prefeitura, conforme o texto da compra"})
    assert r["antes"] == "duvida" and r["depois"] == "incluido" and ESTADUAL in pedir("orgaos_do_cliente.listar", {})["cnpjs"]
    ler(pedir)
    assert situacao(con, ESTADUAL) == "incluido"  # a rotina não desfaz decisão de pessoa


def test_decidir_recusa_cnpj_ruim_situacao_ruim_e_motivo_curto(pedir):
    base = {"cnpj": ESTADUAL, "situacao": "excecao", "dia": "2026-12-19", "motivo": "fica fora pelo critério do Ramon"}
    for ruim in ({"cnpj": "123"}, {"situacao": "duvida"}, {"motivo": "sim"}, {"dia": "ontem"}):
        with pytest.raises(EventoInvalido):
            pedir("orgaos_do_cliente.decidir", {**base, **ruim})
    with pytest.raises(EventoInvalido):
        pedir("orgaos_do_cliente.decidir", {**base, "extra": 1})


def test_a_funcao_do_banco_recusa_de_fora_mal_formado(con):
    base = {"cnpj": f"ibge:{IBGE}", "inicio": "2026-01-01", "fim": "2026-12-31", "ciclo": "2026-12-18", "modalidade": 6, "pagina": 1,
            "total_paginas": 1, "total_na_fonte": 0, "recebidos_ate_aqui": 0, "linhas": [], "cnpjs": [CNPJ]}
    for ruim in ("texto", [{"chave_origem": "x"}], [{c: "x" for c in orgaos_do_cliente.CAMPOS_DA_COMPRA_DE_FORA}]):
        with pytest.raises(EventoInvalido):
            compras_banco.executar(con, "compras_do_orgao.gravar_pagina", {**base, "de_fora": ruim})


def test_a_lista_vazia_para_a_leitura_com_erro_claro(con, pedir):
    con.execute("UPDATE orgao_do_cliente SET situacao = 'duvida'")
    with pytest.raises(compras_leitor.LeitorFalhou):
        compras_leitor.com_orgaos_do_banco({**CLIENTE, "cnpjs": [], "cnpj_do_pdf": CNPJ}, pedir)


def test_nenhum_orgao_municipal_novo_entra_sozinho_nem_camara_nem_previdencia_nem_consorcio(con):
    from contato import orgaos_do_cliente as o
    esperado = {"CONSORCIO INTERMUNICIPAL DE TESTE": "duvida", "CÂMARA MUNICIPAL DE OUTRA CIDADE": "duvida",
                "REGIME PRÓPRIO DE PREVIDÊNCIA": "duvida"}
    for nome, depois in esperado.items():
        con.execute("DELETE FROM compra_de_orgao_fora_da_lista")
        con.execute("DELETE FROM orgao_do_cliente WHERE cnpj = %s", ("55555555000104",))
        compra = o.compra_de_fora({"numeroControlePNCP": "55555555000104-1-000001/2026", "objetoCompra": "teste",
                                   "orgaoEntidade": {"cnpj": "55555555000104", "razaoSocial": nome, "esferaId": "M", "poderId": "L"}})
        o.registrar_compras_de_fora(con, [compra], "2026-12-18")
        o.classificar(con, "2026-12-18")
        assert situacao(con, "55555555000104") == depois, nome


@pytest.mark.parametrize("cnpj, trecho", [
    (TRANSCON, "2.6- oK, então separa."),
    (FUNEC, "2.6- oK, então separa."),
    (CAMARA, "a compra é conduzida por agentes nomeados por portaria da própria Câmara"),
])
def test_transcon_funec_e_camara_saem_da_lista_como_decisao_de_pessoa_com_a_frase_do_ramon(con, pedir, cnpj, trecho):
    lista = pedir("orgaos_do_cliente.listar", {})["cnpjs"]
    assert cnpj not in lista and CNPJ in lista
    linha = con.execute("SELECT situacao, origem, decidido_em, motivo, prova FROM orgao_do_cliente WHERE cnpj = %s", (cnpj,)).fetchone()
    assert (linha["situacao"], linha["origem"], linha["decidido_em"]) == ("excecao", "pessoa", "2026-12-19")
    assert trecho in linha["motivo"] and "tem que ficar dentro. Se não, fica fora." in linha["motivo"]
    if cnpj == CAMARA:  # a regra inteira, literal, e a prova do repasse (migração 0012) continua na linha
        assert "(tipo esse: termo de referência, estudo técnico, pedido, etc.)" in linha["motivo"] and "lei_5539" in linha["prova"]


@pytest.mark.parametrize("cnpj, nome, poder", [
    (TRANSCON, "AUTARQUIA MUNICIPAL DE TRANSITO E TRANSPORTE DE CONTAGEM - TRANSCON", "E"),
    (CAMARA, "CONTAGEM CAMARA MUNICIPAL", "L"),
])
def test_a_compra_nova_de_quem_saiu_vai_para_fora_da_lista_e_a_rotina_nao_a_poe_de_volta(con, pedir, cnpj, nome, poder):
    portal = PortalComOrgaos({**ORGAOS, cnpj: (nome, "M", poder)})
    r, base = ler(pedir, portal)
    assert cnpj not in base["cnpjs"] and contar_do(con, cnpj) == 0
    assert con.execute("SELECT count(*) FROM compra_de_orgao_fora_da_lista WHERE cnpj_orgao = %s", (cnpj,)).fetchone()[0] > 0
    assert cnpj not in [d["cnpj"] for d in r["orgaos"]["novas_duvidas"]]  # municipal, mas a rotina não muda decisão de pessoa
    assert situacao(con, cnpj) == "excecao" and situacao(con, MUNICIPAL) == "duvida"
    ler(pedir, portal)
    assert situacao(con, cnpj) == "excecao"


def test_o_que_ja_estava_guardado_da_funec_fica_e_a_busca_continua_achando_o_texto(con, pedir):
    from contato import acesso_do_piloto
    agora, chave = "2026-12-19T10:00:00-03:00", "16694465000120-1-000001/2026"
    con.execute(
        "INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, orgao, unidade, ano_da_compra, numero_da_compra, objeto, situacao, "
        "publicada_em, link_do_portal, lido_em, atualizado_em) VALUES (%s, %s, 'FUNDACAO DE ENSINO DE CONTAGEM', 'FUNEC', 2026, '1', "
        "'Aquisição de material didático', 'Divulgada', '2026-12-01', 'https://portal.invalid/funec', %s, %s)", (chave, FUNEC, agora, agora))
    pedir("documentos_da_compra.gravar", {"chave_compra": chave, "atualizada_no_portal_em": None, "arquivos_na_lista": 1, "completa": True,
                                         "arquivos": [{"sequencial_documento": 1, "tipo_id": 2, "tipo_nome": "Edital", "titulo": "Edital",
                                                       "situacao": "nao_citou", "referencias": []}]})
    pedir("documentos_da_compra.gravar_texto", {"chave_compra": chave, "sequencial_documento": 1,
                                               "texto": "Edital de pregão para material pedagógico da fundação"})
    acesso_do_piloto.semear_cadastro(con, acesso_do_piloto.carregar_cadastro())
    central = acesso_do_piloto.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central",
                                             papel="central", senha_clara="c" * 20)
    achados = pedir("busca.buscar", {"usuario_id": central, "q": "pedagógico"})
    documentos = next(g for g in achados["grupos"] if g["tipo"] == "documento")
    assert len(documentos["itens"]) == 1 and situacao(con, FUNEC) == "excecao"
    assert con.execute("SELECT cnpj_orgao FROM compra_publicada_do_orgao WHERE chave_origem = %s", (chave,)).fetchone()[0] == FUNEC
    assert con.execute("SELECT count(*) FROM texto_do_documento_da_compra WHERE chave_compra = %s", (chave,)).fetchone()[0] == 1


def test_o_orgao_ja_incluido_continua_incluido_depois_de_duas_rodadas(con, pedir):
    from contato import orgaos_do_cliente as o
    antes = pedir("orgaos_do_cliente.listar", {})
    compra = o.compra_de_fora({"numeroControlePNCP": f"{IPREVICON}-1-000001/2026", "objetoCompra": "teste",
                               "orgaoEntidade": {"cnpj": IPREVICON, "razaoSocial": "IPREVICON", "esferaId": "M", "poderId": "E"}})
    o.registrar_compras_de_fora(con, [compra], "2026-12-19")
    ler(pedir)
    ler(pedir)
    depois = pedir("orgaos_do_cliente.listar", {})
    assert depois["cnpjs"] == antes["cnpjs"] and len(depois["cnpjs"]) == 28 and IPREVICON in depois["cnpjs"]
    assert depois["excecoes"] == antes["excecoes"] == 10 and depois["em_duvida"] == 6


# ---------- os 7 do Estado e da União e a lista pendente de confirmação (20/12/2026, migração 0031) ----------
# Decisão 29 do Ramon, 20/12/2026: "2.6.4- Decisão 29: Mantém eles fora, categorizados assim, mas com a confirmação pendente no dia da
# implantação, assim como os que ficamos em dúvida." e "Decisão 29: mesma coisa: sai, e fica em lista pendente." Decisão 24, sobre a
# TransCon e a FUNEC: "Decisão 24: não para as duas, com a ressalva da classificação".

def _linha(con, cnpj: str):
    return con.execute("SELECT situacao, origem, decidido_em, motivo, prova, esfera, poder, confirmacao_pendente FROM orgao_do_cliente "
                       "WHERE cnpj = %s", (cnpj,)).fetchone()


@pytest.mark.parametrize("cnpj", DO_ESTADO_E_DA_UNIAO)
def test_os_7_do_estado_e_da_uniao_saem_da_lista_como_decisao_de_pessoa_com_a_confirmacao_pendente(con, pedir, cnpj):
    assert cnpj not in pedir("orgaos_do_cliente.listar", {})["cnpjs"]
    linha = _linha(con, cnpj)
    assert (linha["situacao"], linha["origem"], linha["decidido_em"]) == ("excecao", "pessoa", "2026-12-20")
    assert "Mantém eles fora, categorizados assim, mas com a confirmação pendente no dia da implantação" in linha["motivo"]
    assert "Decisão 29: mesma coisa: sai, e fica em lista pendente." in linha["motivo"] and "Motivo anterior: " in linha["motivo"]
    assert linha["prova"] and linha["esfera"] in ("E", "F")  # a prova da 0012 e a esfera ficam na linha
    assert linha["confirmacao_pendente"].startswith("Decisão 29 do Ramon, 20/12/2026")
    assert "sai, e fica em lista pendente." in linha["confirmacao_pendente"]


def test_o_motivo_antigo_fica_escrito_depois_do_novo(con):
    assert "É empresa estatal e não órgão" in _linha(con, CEASA)["motivo"].split("Motivo anterior: ", 1)[1]


def test_transcon_e_funec_ficam_fora_com_a_confirmacao_pendente_e_a_camara_e_os_incluidos_sem_marca(con):
    for cnpj in (TRANSCON, FUNEC):
        linha = _linha(con, cnpj)
        assert (linha["situacao"], linha["origem"], linha["decidido_em"]) == ("excecao", "pessoa", "2026-12-19")
        assert "2.6- oK, então separa." in linha["motivo"]  # o motivo da migração 0026 fica
        assert linha["confirmacao_pendente"].startswith("Decisão 24 do Ramon, 20/12/2026")
        assert "não para as duas, com a ressalva da classificação" in linha["confirmacao_pendente"]
    assert _linha(con, CAMARA)["confirmacao_pendente"] is None
    marcados = con.execute("SELECT count(*) FROM orgao_do_cliente WHERE situacao = 'incluido' AND confirmacao_pendente IS NOT NULL")
    assert marcados.fetchone()[0] == 0


def test_toda_duvida_fica_com_a_confirmacao_pendente_e_a_nova_ja_nasce_marcada(con, pedir):
    for cnpj in EM_DUVIDA:
        assert _linha(con, cnpj)["confirmacao_pendente"] == orgaos_do_cliente.CONFIRMACAO_DA_DUVIDA  # o texto da migração é o do código
    ler(pedir)
    for cnpj in ORGAOS:  # as três dúvidas que a rotina da noite abriu
        linha = _linha(con, cnpj)
        assert linha["situacao"] == "duvida" and linha["confirmacao_pendente"] == orgaos_do_cliente.CONFIRMACAO_DA_DUVIDA
    ler(pedir)  # a segunda rodada não muda a marca
    textos = con.execute("SELECT DISTINCT confirmacao_pendente FROM orgao_do_cliente WHERE situacao = 'duvida'").fetchall()
    assert [t[0] for t in textos] == [orgaos_do_cliente.CONFIRMACAO_DA_DUVIDA]


def test_decidir_nao_tira_a_marca_porque_quem_confirma_e_o_setor(con, pedir):
    pedir("orgaos_do_cliente.decidir", {"cnpj": EM_DUVIDA[1], "situacao": "incluido", "dia": "2026-12-20",
                                       "motivo": "a compra passa pela secretaria de compras"})
    linha = _linha(con, EM_DUVIDA[1])
    assert linha["situacao"] == "incluido" and linha["confirmacao_pendente"] == orgaos_do_cliente.CONFIRMACAO_DA_DUVIDA
    pendentes = {o["cnpj"]: o for o in pedir("orgaos_do_cliente.pendentes_de_confirmacao", {})["orgaos"]}
    assert pendentes[EM_DUVIDA[1]]["situacao"] == "incluido"


def _compra_da_lista(con, cnpj: str, numero: int) -> str:
    chave = f"{cnpj}-1-{numero:06d}/2026"
    con.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, ano_da_compra, numero_da_compra, objeto, lido_em, "
                "atualizado_em) VALUES (%s, %s, 2026, %s, 'AQUISICAO DE CAFE', %s, %s)",
                (chave, cnpj, f"{numero}/2026", "2026-12-19T10:00:00-03:00", "2026-12-19T10:00:00-03:00"))
    return chave


def test_a_lista_pendente_traz_os_tres_grupos_com_nome_situacao_motivo_e_compras(con, pedir):
    repetida = _compra_da_lista(con, PMMG, 1)
    _compra_da_lista(con, PMMG, 2)
    de_fora = [orgaos_do_cliente.compra_de_fora({"numeroControlePNCP": chave, "objetoCompra": "teste",
                                                 "orgaoEntidade": {"cnpj": PMMG, "razaoSocial": "POLICIA MILITAR", "esferaId": "E",
                                                                   "poderId": "E"}})
               for chave in (repetida, f"{PMMG}-1-000003/2026")]
    orgaos_do_cliente.registrar_compras_de_fora(con, de_fora, "2026-12-20")
    r = pedir("orgaos_do_cliente.pendentes_de_confirmacao", {})
    assert r["total"] == 12 and r["por_situacao"] == {"duvida": 3, "excecao": 9}
    por_cnpj = {o["cnpj"]: o for o in r["orgaos"]}
    assert set(por_cnpj) == {*DO_ESTADO_E_DA_UNIAO, TRANSCON, FUNEC, *EM_DUVIDA} and CAMARA not in por_cnpj
    pm = por_cnpj[PMMG]
    assert (pm["compras_da_lista"], pm["compras_de_fora"], pm["compras"]) == (2, 2, 3)  # a compra vista nas duas tabelas conta uma vez
    assert pm["nome"] and pm["situacao"] == "excecao" and "Decisão 29" in pm["motivo"] and pm["prova"]
    assert set(pm) == {"cnpj", "nome", "situacao", "esfera", "poder", "motivo", "prova", "confirmacao_pendente", "decidido_em", "compras",
                       "compras_da_lista", "compras_de_fora"}
    assert all(o["nome"] and o["motivo"] and o["confirmacao_pendente"] for o in r["orgaos"])
    situacoes = [o["situacao"] for o in r["orgaos"]]
    assert situacoes == sorted(situacoes)
    with pytest.raises(EventoInvalido):
        pedir("orgaos_do_cliente.pendentes_de_confirmacao", {"limite": 5})


def test_a_migracao_0031_nao_apaga_o_que_ja_foi_lido_e_a_fila_pula_a_compra_que_esperava_leitura(novo_banco_url, tmp_path):
    pasta = tmp_path / "migracoes"
    pasta.mkdir()
    for sql in sorted(compras_banco.PASTA.glob("*.sql")):
        if sql.name < "0031":
            shutil.copy2(sql, pasta / sql.name)
    url = novo_banco_url()
    velha = db.conectar("compras", url, pasta_migracoes=pasta)
    lida, esperando = _compra_da_lista(velha, PMMG, 1), _compra_da_lista(velha, PMMG, 2)
    velha.execute("INSERT INTO leitura_de_documentos_da_compra (chave_compra, arquivos_na_lista, lista_lida_em, situacao) "
                  "VALUES (%s, 1, '2026-12-19T10:00:00-03:00', 'nao_citou')", (lida,))
    velha.execute("INSERT INTO documento_da_compra (chave_compra, sequencial_documento, tipo_id, tipo_nome, titulo, situacao, lido_em) "
                  "VALUES (%s, 1, 2, 'Edital', 'Edital', 'nao_citou', '2026-12-19T10:00:00-03:00')", (lida,))
    velha.execute("INSERT INTO texto_do_documento_da_compra (chave_compra, sequencial_documento, texto, caracteres, gravado_em) "
                  "VALUES (%s, 1, 'texto do edital', 15, '2026-12-19T10:00:00-03:00')", (lida,))
    fila_antes = compras_banco.executar(velha, "documentos_da_compra.pendentes", {"limite": 50})
    assert esperando in [c["chave_compra"] for c in fila_antes["compras"]]
    velha.close()
    nova = db.conectar("compras", url, pasta_migracoes=compras_banco.PASTA)
    try:
        fila = compras_banco.executar(nova, "documentos_da_compra.pendentes", {"limite": 50})
        assert esperando not in [c["chave_compra"] for c in fila["compras"]] and fila["puladas_fora_da_lista"]["excecao"] == 1
        for tabela in ("compra_publicada_do_orgao", "leitura_de_documentos_da_compra", "documento_da_compra", "texto_do_documento_da_compra"):
            coluna = "chave_origem" if tabela == "compra_publicada_do_orgao" else "chave_compra"
            assert nova.execute(f"SELECT count(*) FROM {tabela} WHERE {coluna} = %s", (lida,)).fetchone()[0] == 1, tabela
        assert nova.execute("SELECT count(*) FROM compra_publicada_do_orgao WHERE chave_origem = %s", (esperando,)).fetchone()[0] == 1
    finally:
        nova.close()
