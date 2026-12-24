"""A peça única da comparação entre fontes (contato/comparacao_entre_fontes.py, 15/12/2026).

As duas fontes dos testes têm nome inventado (fonte_a e fonte_b), porque a peça não conhece fonte nenhuma pelo nome: o
par entra pela lista PARES, que cada teste troca. O contrato suspeito de produto nosso é a linha de contrato_potencial.
"""
from __future__ import annotations

import datetime as dt
import inspect

import pytest

from contato import comparacao_entre_fontes as peca
from contato import contrato_entre_fontes, db, tce_mg
from contato.lambdas import EventoInvalido, banco

A, B = "fonte_a", "fonte_b"
ORGAO = "18188243000111"
OUTRO_ORGAO = "99999999000199"
FORNECEDOR = "11222333000181"
A_FILIAL = "11222333000262"  # a mesma raiz do FORNECEDOR
OUTRO_FORNECEDOR = "55666777000107"
OP = "contratos.comparar_entre_fontes"


@pytest.fixture()
def con(banco_url, monkeypatch):
    monkeypatch.setattr(peca, "PARES", ((A, B),))
    conexao = db.conectar("venda", banco_url)
    try:
        yield conexao
    finally:
        conexao.close()


def contrato(con, fonte, chave, cnpj=ORGAO, assinada_em="2026-07-17", valor=1000.0, objeto="OBRA", suspeito=False,
             orgao="ORGAO", unidade=None, ibge=None, municipio=None, fornecedor_cnpj=FORNECEDOR):
    agora = db.agora_iso()
    with db.escrever(con):
        con.execute(
            "INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, unidade, ibge, municipio, "
            "fornecedor_cnpj, objeto, valor_final, assinada_em, cancelada, lido_em, atualizado_em) "
            "VALUES (%s, %s, 'contrato', %s, %s, %s, %s, %s, %s, %s, %s, %s, 0, %s, %s)",
            (fonte, chave, cnpj, orgao, unidade, ibge, municipio, fornecedor_cnpj, objeto, valor, assinada_em, agora,
             agora))
        if suspeito:
            for produto in ("ouvidoria", "assistente"):  # dois produtos no mesmo contrato: ele entra na fila uma vez
                con.execute("INSERT INTO contrato_potencial (fonte, chave_origem, produto, termo, evidencia, marcada_em) "
                            "VALUES (%s, %s, %s, 'termo', 'especifico', %s)", (fonte, chave, produto, agora))


def resultados(con) -> dict:
    return {linha["chave_origem"]: tuple(linha)[1:] for linha in con.execute(
        "SELECT chave_origem, fonte, outra_fonte, resultado, chave_origem_na_outra_fonte, regra_que_casou "
        f"FROM {contrato_entre_fontes.TABELA} ORDER BY 1").fetchall()}


def test_as_reguas_de_casamento_leem_os_campos_da_tabela_comum():
    assert peca.valores_parecidos(100.0, 100.9)
    assert not peca.valores_parecidos(100.0, 102.0)
    assert not peca.valores_parecidos(None, 1.0)
    assert peca.objetos_parecidos("aquisição de kits escolares conforme edital",
                                  "AQUISICAO DE KITS ESCOLARES CONFORME EDITAL PARA ALUNOS")
    assert not peca.objetos_parecidos("aquisição de kits", "AQUISICAO DE KITS")  # só 2 palavras em comum
    assert not peca.objetos_parecidos("obra de pavimentação com drenagem e meio fio na rua das Flores",
                                      "obra de pavimentação com drenagem e meio fio na travessa do Campo")  # 6 de 8
    assert peca.palavras("Prestação de serviço, URA 2026") == {"prestacao", "servico", "ura", "2026"}
    do_contrato = {"assinada_em": "2026-07-17", "valor_final": 1000.0, "objeto": "x", "fornecedor_cnpj": FORNECEDOR}
    perto = {**do_contrato, "chave_origem": "perto", "assinada_em": "2026-07-18", "objeto": "y"}
    longe = {**perto, "chave_origem": "longe", "assinada_em": "2026-08-18"}  # 32 dias
    no_limite = {**perto, "chave_origem": "no-limite", "assinada_em": "2026-08-17"}
    assert peca.casar(do_contrato, [longe, perto]) == ("perto", "mesmo_valor")
    assert peca.casar(do_contrato, [longe]) is None
    assert peca.casar(do_contrato, [no_limite]) == ("no-limite", "mesmo_valor")  # 31 dias ainda casa
    assert peca.casar({**do_contrato, "assinada_em": None}, [perto]) is None
    assert (peca.DIAS_DE_TOLERANCIA, peca.TOLERANCIA_DE_VALOR, peca.PALAVRAS_EM_COMUM, peca.PARTE_DO_OBJETO) == (
        31, 0.01, 5, 0.8)


def test_o_contrato_de_outro_fornecedor_nao_e_o_mesmo_contrato():
    """Palavras do Ramon, 15/12/2026 às 11:53:49: "contrato único é contado uma vez só, independente da fonte." O órgão
    assina, no mesmo mês, contratos de valor ou texto parecido com fornecedores diferentes, e eles são contratos
    diferentes. Os valores e os textos são os dos casos lidos naquele dia."""
    casar, texto = peca.casar, "Licença de uso de sistema de gestão com suporte técnico mensal"
    base = {"assinada_em": "2026-07-17", "valor_final": 1000.0, "objeto": texto, "fornecedor_cnpj": FORNECEDOR}

    def candidato(chave="copia", **troca):
        return {**base, "chave_origem": chave, **troca}

    # Outro fornecedor é recusado com o mesmo dia, o mesmo valor e o mesmo texto, e não esconde a cópia certa.
    assert casar(base, [candidato(fornecedor_cnpj=OUTRO_FORNECEDOR)]) is None
    certa = candidato("certa", assinada_em="2026-07-30", objeto="outro texto")
    assert casar(base, [candidato("errada", fornecedor_cnpj=OUTRO_FORNECEDOR), certa]) == ("certa", "mesmo_valor")
    # A matriz e a filial são o mesmo fornecedor. O CPF não tem raiz: dois documentos parecidos são duas pessoas.
    assert casar(base, [candidato(fornecedor_cnpj=A_FILIAL)]) == ("copia", "mesmo_valor")
    pessoa = {**base, "fornecedor_cnpj": "12345678901"}
    assert casar(pessoa, [candidato(fornecedor_cnpj="12345678901")]) == ("copia", "mesmo_valor")
    assert casar(pessoa, [candidato(fornecedor_cnpj="12345678999")]) is None
    # Sem o fornecedor em um dos lados, o valor e o objeto têm de bater juntos (o caso de Janaúba: R$ 804,90 de uma ata
    # de saúde ligados aos R$ 800,00 de uma cessão de espaço no Carnaval, cuja linha veio sem fornecedor).
    for sem in (None, ""):
        assert casar(base, [candidato(fornecedor_cnpj=sem)]) == ("copia", "mesmo_valor")
        assert casar({**base, "fornecedor_cnpj": sem}, [candidato()]) == ("copia", "mesmo_valor")
        assert casar(base, [candidato(fornecedor_cnpj=sem, valor_final=1005.0, objeto="cessão de espaço")]) is None
        assert casar(base, [candidato(fornecedor_cnpj=sem, valor_final=2000.0)]) is None
    # O objeto sozinho liga o mesmo fornecedor, e não escolhe entre dois contratos do mesmo dia com o texto-padrão.
    assert casar(base, [candidato(valor_final=2000.0)]) == ("copia", "mesmo_objeto")
    do_mesmo_dia = [candidato("rua-1", valor_final=2000.0), candidato("rua-2", valor_final=3000.0)]
    assert casar(base, do_mesmo_dia) is None
    do_dia_seguinte = candidato("rua-2", valor_final=3000.0, assinada_em="2026-07-18")
    assert casar(base, [do_dia_seguinte, do_mesmo_dia[0]]) == ("rua-1", "mesmo_objeto")
    # O empate de dia pelo valor: o valor mais próximo, depois o texto mais parecido, depois a menor chave, sem depender
    # da ordem em que o banco devolve as linhas.
    a, b = candidato("a", valor_final=1004.0), candidato("b", objeto="outro texto")
    assert casar(base, [a, b]) == casar(base, [b, a]) == ("b", "mesmo_valor")
    b, c, d = candidato("b", objeto="outro curso"), candidato("c"), candidato("d")
    assert casar(base, [b, d, c]) == casar(base, [c, d, b]) == ("c", "mesmo_valor")


def test_a_peca_mora_fora_do_leitor_do_tribunal_e_nenhum_comando_dela_traz_nome_de_fonte():
    """Ponto 1: uma peça só, para qualquer par, com a lista de pares num lugar só."""
    assert peca.PARES == ((tce_mg.FONTE, tce_mg.FONTE_DO_PORTAL),)  # hoje um par
    peca.conferir_os_pares(peca.PARES)
    nomes = {nome for par in peca.PARES for nome in par}
    comandos = (peca._SUSPEITOS, peca._SUSPEITOS_POR_COMPARAR, peca._JANELA, peca._CANDIDATOS,
                peca._CANDIDATOS_SEM_CNPJ, peca._COM_O_RESULTADO, peca._NAO_TEM_DE_ANTES)
    for comando in comandos:
        assert not any(f"'{nome}'" in comando or f" {nome} " in comando for nome in nomes), comando
    # A lista é o único trecho do módulo que escreve o nome de uma fonte como valor.
    codigo = inspect.getsource(peca).split('"""', 2)[2]
    antes, depois = codigo.split("PARES: tuple", 1)
    resto = antes + depois.split(")\n", 2)[2]
    assert not any(f'"{nome}"' in resto or f"'{nome}'" in resto for nome in nomes)
    # O leitor do tribunal não tem mais comparador: nem réguas, nem fila, nem a outra fonte escrita num comando.
    leitor = inspect.getsource(tce_mg)
    for sumiu in ("def casar", "def comparar_com_o_portal", "def _comparar_fatia", "fonte = 'pncp'", "_FILA_DO_RELOGIO",
                  "def objetos_parecidos", "def valores_parecidos"):
        assert sumiu not in leitor, sumiu
    assert "contratos_do_tribunal.comparar_com_o_portal" not in banco.OPERACOES and OP in banco.OPERACOES
    for errada in ([("a", "a")], [("Fonte", "b")], [("a", "b"), ("a", "b")], [("a", "b'; --")]):
        with pytest.raises(peca.PedidoInvalido):
            peca.conferir_os_pares(errada)
    for consulta in (peca.consulta_dos_candidatos, peca.consulta_dos_candidatos_sem_cnpj):
        with pytest.raises(peca.PedidoInvalido):
            consulta("b' OR '1'='1")


def test_compara_um_par_qualquer_pelas_duas_reguas_e_grava_so_na_tabela_da_comparacao(con):
    contrato(con, A, "1-valor", valor=71405.72, objeto="CONSTRUCAO DE COBERTURA", suspeito=True)
    contrato(con, A, "2-objeto", assinada_em="2026-04-28", valor=5.0, suspeito=True,
             objeto="AQUISICAO DE KITS ESCOLARES, CONFORME EDITAL")
    contrato(con, A, "3-longe", assinada_em="2026-02-01", valor=100000.0, objeto="SHOW", suspeito=True)
    contrato(con, A, "4-outro-orgao", valor=246312.5, objeto="MAO DE OBRA MECANICA", suspeito=True)
    # Régua A: mesmo CNPJ, 3 dias de diferença, valor igual até 1%.
    contrato(con, B, "A-valor", assinada_em="2026-07-20", valor=71405.72 * 1.005, objeto="OBRA")
    # Régua B: mesmo CNPJ, 2 dias, valor diferente, 5 palavras em comum e metade do texto mais curto.
    contrato(con, B, "B-objeto", assinada_em="2026-04-30", valor=999.0,
             objeto="Aquisição de kits escolares conforme edital para os alunos da rede municipal")
    # Fora da janela de 31 dias, mesmo com o valor igual: não casa.
    contrato(con, B, "longe", assinada_em="2026-04-10", valor=100000.0, objeto="SHOW")
    # Outro CNPJ, mesmo valor e data: não casa.
    contrato(con, B, "outro-orgao", cnpj=OUTRO_ORGAO, valor=246312.5, objeto="MAO DE OBRA MECANICA")
    resultado = banco.executar(con, OP, {"fonte": A, "outra_fonte": B, "limite": 10})
    assert {campo: resultado[campo] for campo in ("comparadas", "tem", "nao_tem", "orgao_sem_cnpj", "mesmo_valor",
                                                  "mesmo_objeto", "ficaram_para_a_proxima", "suspeitos_por_comparar",
                                                  "proxima")} == {
        "comparadas": 4, "tem": 2, "nao_tem": 2, "orgao_sem_cnpj": 0, "mesmo_valor": 1, "mesmo_objeto": 1,
        "ficaram_para_a_proxima": 0, "suspeitos_por_comparar": 0, "proxima": None}
    assert [(par["fonte"], par["outra_fonte"], par["comparadas"]) for par in resultado["por_par"]] == [(A, B, 4)]
    assert resultados(con) == {
        "1-valor": (A, B, "tem", "A-valor", "mesmo_valor"), "2-objeto": (A, B, "tem", "B-objeto", "mesmo_objeto"),
        "3-longe": (A, B, "nao_tem", None, None), "4-outro-orgao": (A, B, "nao_tem", None, None)}
    # O par que não está na lista é recusado, nos dois sentidos, e o pedido fora da regra também.
    for errado in ({"fonte": B, "outra_fonte": A}, {"fonte": A, "outra_fonte": "pncp"}, {"fonte": A},
                   {"fonte": A, "outra_fonte": B, "limite": 0}, {"fonte": A, "outra_fonte": B, "limite": 501},
                   {"fonte": A, "outra_fonte": B, "depois_de": 5}, {"fonte": A, "outra_fonte": B, "refazer": "sim"},
                   {"depois_de": "1"}, {"so_suspeitos": False}, {"refazer": True}, {"refazer_resultado": "tem"},
                   {"fonte": A, "outra_fonte": B, "refazer_resultado": True},
                   {"fonte": A, "outra_fonte": B, "refazer_resultado": "outro"},
                   {"fonte": A, "outra_fonte": B, "refazer_resultado": "tem", "refazer": True},
                   {"fonte": A, "outra_fonte": B, "refazer_resultado": "tem", "so_suspeitos": False}):
        with pytest.raises(peca.PedidoInvalido):
            banco.executar(con, OP, errado)
    with pytest.raises(EventoInvalido):
        banco.executar(con, OP, {"sql": "x"})


def test_os_suspeitos_vem_na_frente_e_o_resto_da_fonte_so_entra_quando_pedido(con):
    """Ponto 2: a fila. Os dois suspeitos têm as chaves mais altas, e na ordem da chave sairiam por último."""
    for chave in ("1", "2", "3"):
        contrato(con, A, chave)
    contrato(con, A, "8", suspeito=True)
    contrato(con, A, "9", suspeito=True)
    primeira = peca.comparar(con, A, B, limite=1)
    assert (primeira["comparadas"], primeira["suspeitos_por_comparar"], primeira["proxima"]) == (1, 1, None)
    assert set(resultados(con)) == {"8"}
    segunda = peca.comparar(con, A, B, limite=10)  # só os suspeitos: o resto da fonte não entra sem pedido
    assert (segunda["comparadas"], segunda["suspeitos_por_comparar"], segunda["proxima"]) == (1, 0, None)
    assert set(resultados(con)) == {"8", "9"}
    assert peca.comparar(con, A, B)["comparadas"] == 0  # a fila dos suspeitos acabou, e a chamada volta com zero
    # Com o resto pedido, a fatia anda pela chave em janelas de tamanho fixo, e proxima encadeia as chamadas.
    andadas, posicao = [], None
    while True:
        fatia = peca.comparar(con, A, B, limite=2, so_suspeitos=False, depois_de=posicao)
        andadas.append((fatia["comparadas"], fatia["proxima"]))
        posicao = fatia["proxima"]
        if posicao is None:
            break
    assert andadas == [(2, "2"), (1, "8"), (0, None)]  # a janela de 8 e 9 lê os dois e não compara de novo
    assert set(resultados(con)) == {"1", "2", "3", "8", "9"}
    # O suspeito que chega depois passa na frente do resto, na mesma chamada.
    contrato(con, A, "0-resto")
    contrato(con, A, "7-novo", suspeito=True)
    mista = peca.comparar(con, A, B, limite=1, so_suspeitos=False)
    assert mista["comparadas"] == 1 and "7-novo" in resultados(con) and "0-resto" not in resultados(con)
    assert mista["proxima"] == ""  # os suspeitos encheram a fatia, e o resto continua do começo
    assert peca.comparar(con, A, B, limite=1, so_suspeitos=False, depois_de="")["proxima"] == "0-resto"
    assert "0-resto" in resultados(con)
    # refazer anda por posição e compara de novo o que já tem resultado.
    de_novo = peca.comparar(con, A, B, limite=2, refazer=True)
    assert (de_novo["comparadas"], de_novo["proxima"]) == (2, "8")
    assert peca.comparar(con, A, B, limite=2, refazer=True, depois_de="8")["comparadas"] == 1


def test_o_suspeito_sem_cnpj_e_sem_os_campos_da_outra_busca_recebe_o_resultado_sem_busca(con, monkeypatch):
    """Ponto 4: sem a linha orgao_sem_cnpj o contrato ficaria para sempre esperando a comparação. O contrato sem CNPJ
    que também veio sem a cidade, sem o fornecedor ou sem a data não tem por onde ser procurado."""
    contrato(con, A, "sem-cnpj", cnpj=None, suspeito=True)
    contrato(con, A, "sem-cnpj-sem-fornecedor", cnpj=None, suspeito=True, **{**DA_AUTARQUIA, "fornecedor_cnpj": None})
    contrato(con, A, "sem-cnpj-sem-data", cnpj=None, assinada_em=None, suspeito=True, **DA_AUTARQUIA)
    contrato(con, A, "sem-data", assinada_em=None, suspeito=True)
    contrato(con, B, "copia")

    def busca_proibida(outra_fonte):
        raise AssertionError("o contrato sem CNPJ e o sem data de assinatura não são procurados")

    monkeypatch.setattr(peca, "consulta_dos_candidatos", busca_proibida)
    monkeypatch.setattr(peca, "consulta_dos_candidatos_sem_cnpj", busca_proibida)
    resultado = peca.comparar(con, A, B)
    assert (resultado["comparadas"], resultado["orgao_sem_cnpj"], resultado["nao_tem"]) == (4, 3, 1)
    sem_cnpj = (A, B, "orgao_sem_cnpj", None, None)
    assert resultados(con) == {"sem-cnpj": sem_cnpj, "sem-cnpj-sem-data": sem_cnpj,
                               "sem-cnpj-sem-fornecedor": sem_cnpj, "sem-data": (A, B, "nao_tem", None, None)}
    assert resultado["suspeitos_por_comparar"] == 0


# O contrato de órgão sem CNPJ (15/12/2026): a autarquia da cidade, como ela chega numa fonte e como está na outra.
DA_AUTARQUIA = {"orgao": "SERVICO AUTONOMO DE AGUA E ESGOTO", "ibge": "3123601", "municipio": "Elói Mendes",
                "fornecedor_cnpj": FORNECEDOR}
NA_OUTRA_FONTE = {**DA_AUTARQUIA, "orgao": "SERVIÇO AUTÔNOMO DE ÁGUA E ESGOTO DE ELÓI MENDES", "municipio": "ELOI MENDES"}
DA_PREFEITURA = {**DA_AUTARQUIA, "orgao": "MUNICIPIO DE ELOI MENDES", "municipio": "ELOI MENDES"}
SOFTWARE = "LICENCA DE USO DE SOFTWARE DE GESTAO COM SUPORTE TECNICO MENSAL"


def test_a_regua_do_contrato_sem_cnpj_nao_liga_dois_contratos_diferentes_da_mesma_cidade():
    """Os candidatos já chegam da mesma cidade e do mesmo fornecedor. Na dúvida o contrato não é ligado, porque a
    ligação errada tira um contrato da conta."""
    base = {**DA_AUTARQUIA, "assinada_em": "2026-07-17", "valor_final": 1000.0, "objeto": SOFTWARE}

    def candidato(chave="copia", cnpj_orgao=ORGAO, **troca):
        return {**base, **NA_OUTRA_FONTE, "chave_origem": chave, "cnpj_orgao": cnpj_orgao, **troca}

    casar = peca.casar_sem_cnpj
    # O valor: igual até 1%, a até 31 dias, no órgão de mesmo nome, e a assinatura mais próxima vale primeiro.
    assert casar(base, [candidato(valor_final=1009.0, objeto="outro texto")]) == ("copia", "mesmo_valor")
    assert casar(base, [candidato("longe", assinada_em="2026-07-27"), candidato("perto", assinada_em="2026-07-18")]) == (
        "perto", "mesmo_valor")
    assert casar(base, [candidato(assinada_em="2026-08-18")]) is None  # 32 dias
    assert casar(base, [candidato(assinada_em=None)]) is None
    assert casar({**base, "assinada_em": None}, [candidato()]) is None
    # O mesmo fornecedor, com o mesmo valor, em outro órgão da cidade: é outro contrato.
    assert casar(base, [candidato(**DA_PREFEITURA)]) is None
    assert casar(base, [candidato(orgao="CAMARA MUNICIPAL DE ELOI MENDES")]) is None
    # A autarquia que publica como unidade da prefeitura é o mesmo órgão.
    assert casar(base, [candidato(**DA_PREFEITURA, unidade="SERVICO AUTONOMO DE AGUA E ESGOTO")]) == (
        "copia", "mesmo_valor")
    # O mesmo valor em dois órgãos de mesmo nome: não dá para saber qual é, e nenhum é ligado.
    assert casar(base, [candidato("um"), candidato("outro", OUTRO_ORGAO)]) is None
    # Sem o nome da cidade em nenhum lado, o nome do órgão não prova nada.
    assert casar({**base, "municipio": None}, [candidato(municipio=None)]) is None
    # O objeto: só quando o valor não decide, com um contrato só do fornecedor naquele órgão, a até 3 dias.
    sem_valor = candidato(valor_final=0.0, assinada_em="2026-07-20")
    assert casar(base, [sem_valor]) == ("copia", "mesmo_objeto")
    assert casar(base, [candidato(valor_final=5000.0, assinada_em="2026-07-21")]) is None  # 4 dias
    assert casar(base, [sem_valor, candidato("segundo", valor_final=5000.0, assinada_em="2026-08-01")]) is None
    assert casar(base, [candidato(valor_final=5000.0, objeto="LICENCA DE USO DE SOFTWARE PARA OUTRA FINALIDADE")]) is None
    assert casar({**base, "valor_final": 0.0}, [candidato(valor_final=0.0, objeto="obra de calçamento")]) is None
    # O nome que só diz a cidade é o da prefeitura, e não serve para qualquer órgão dela.
    da_prefeitura = {**base, "orgao": "PREFEITURA MUNICIPAL DE ELOI MENDES"}
    assert casar(da_prefeitura, [candidato(**DA_PREFEITURA)]) == ("copia", "mesmo_valor")
    assert casar(da_prefeitura, [candidato()]) is None


def test_o_contrato_sem_cnpj_de_uma_terceira_fonte_conta_uma_vez_e_as_duas_linhas_apontam_uma_para_a_outra(
        con, monkeypatch):
    """A regra é da peça comum: a terceira fonte, de nome inventado, ganha a busca só por estar na lista de pares."""
    c = "fonte_c"
    monkeypatch.setattr(peca, "PARES", ((A, B), (c, B)))
    contrato(con, c, "1-valor", cnpj=None, suspeito=True, **DA_AUTARQUIA)
    contrato(con, c, "2-mesma-cidade", cnpj=None, suspeito=True, valor=750.0, objeto="LIMPEZA DE RESERVATORIO",
             **DA_AUTARQUIA)
    contrato(con, c, "3-outra-cidade", cnpj=None, suspeito=True,
             **{**DA_AUTARQUIA, "ibge": "3144409", "municipio": "Natércia"})
    contrato(con, c, "4-com-cnpj", valor=33.0, suspeito=True)
    contrato(con, B, "copia-1", assinada_em="2026-07-20", valor=1004.0, objeto="TEXTO DIFERENTE", **NA_OUTRA_FONTE)
    contrato(con, B, "da-prefeitura", cnpj=OUTRO_ORGAO, valor=750.0, objeto="OUTRA COISA", **DA_PREFEITURA)
    contrato(con, B, "copia-4", valor=33.0)
    resultado = banco.executar(con, OP, {})  # a chamada do relógio: todos os pares
    assert {campo: resultado[campo] for campo in ("comparadas", "tem", "nao_tem", "orgao_sem_cnpj",
                                                  "suspeitos_por_comparar")} == {
        "comparadas": 4, "tem": 2, "nao_tem": 2, "orgao_sem_cnpj": 0, "suspeitos_por_comparar": 0}
    esperado = {"1-valor": (c, B, "tem", "copia-1", "mesmo_valor"), "2-mesma-cidade": (c, B, "nao_tem", None, None),
                "3-outra-cidade": (c, B, "nao_tem", None, None), "4-com-cnpj": (c, B, "tem", "copia-4", "mesmo_valor")}
    assert resultados(con) == esperado

    # A ligação está gravada uma vez só e é lida dos dois lados.
    def ligadas(fonte, chave):
        return [tuple(linha) for linha in con.execute(
            f"SELECT l.fonte, l.chave_origem FROM publicacao p, LATERAL ({contrato_entre_fontes.ligadas_a('p')}) l "
            "WHERE p.fonte = %s AND p.chave_origem = %s", (fonte, chave)).fetchall()]

    assert ligadas(c, "1-valor") == [(B, "copia-1")] and ligadas(B, "copia-1") == [(c, "1-valor")]
    assert ligadas(c, "2-mesma-cidade") == [] and ligadas(B, "da-prefeitura") == []
    # Repetir não duplica: a chamada seguinte não compara ninguém, e a tabela fica igual.
    assert banco.executar(con, OP, {})["comparadas"] == 0
    assert resultados(con) == esperado
    assert con.execute(f"SELECT COUNT(*) FROM {contrato_entre_fontes.TABELA}").fetchone()[0] == 4
    # A segunda busca também respeita o tempo da chamada: sem tempo, o contrato fica para a chamada seguinte.
    contrato(con, A, "sem-tempo", cnpj=None, suspeito=True, **DA_AUTARQUIA)
    passos = iter([0.0])
    cortada = peca.comparar(con, A, B, relogio=lambda: next(passos, peca.SEM_BUSCA_NOVA_DEPOIS_DE_S))
    assert (cortada["comparadas"], cortada["ficaram_para_a_proxima"], cortada["suspeitos_por_comparar"]) == (0, 1, 1)


def test_refazer_os_de_orgao_sem_cnpj_so_passa_por_quem_saiu_assim_e_repetir_nao_duplica(con, monkeypatch, capsys):
    """Os contratos comparados antes da busca por cidade e fornecedor ficaram como orgao_sem_cnpj. A chamada à mão passa
    só por eles, por posição, e nenhum outro resultado é tocado."""
    for chave in ("1", "2", "3"):
        contrato(con, A, chave, cnpj=None, suspeito=True, **DA_AUTARQUIA)
    contrato(con, A, "4-sem-cidade", cnpj=None, suspeito=True)
    contrato(con, A, "5-com-cnpj", valor=33.0, suspeito=True)
    contrato(con, A, "6-resto", cnpj=None, **DA_AUTARQUIA)  # não é suspeito
    with monkeypatch.context() as antes:  # a regra de antes: o contrato sem CNPJ saía sem busca
        antes.setattr(peca, "tem_os_campos_sem_cnpj", lambda contrato: False)
        velho = peca.comparar(con, A, B, so_suspeitos=False)
    assert (velho["comparadas"], velho["orgao_sem_cnpj"], velho["nao_tem"]) == (6, 5, 1)
    with db.escrever(con):
        con.execute(f"UPDATE {contrato_entre_fontes.TABELA} SET comparado_em = '2026-12-15T17:00:00-03:00'")
    contrato(con, B, "copia", **NA_OUTRA_FONTE)
    contrato(con, B, "copia-5", valor=33.0)  # chegou depois: a chamada não pode tocar no resultado do 5-com-cnpj
    capsys.readouterr()
    pedido = {"fonte": A, "outra_fonte": B, "limite": 2, "refazer_resultado": "orgao_sem_cnpj"}
    primeira = banco.executar(con, OP, pedido)
    assert (primeira["comparadas"], primeira["tem"], primeira["proxima"]) == (2, 2, "2")
    # A linha do log, que é a prova da rodada que o relógio chama, porque ele não guarda a resposta.
    assert capsys.readouterr().out.startswith(f'[contato-banco] {OP}: {{"comparadas": 2, "tem": 2, ')
    segunda = banco.executar(con, OP, {**pedido, "depois_de": primeira["proxima"]})
    assert (segunda["comparadas"], segunda["tem"], segunda["orgao_sem_cnpj"], segunda["proxima"]) == (
        2, 1, 1, "4-sem-cidade")
    assert banco.executar(con, OP, {**pedido, "depois_de": segunda["proxima"]})["proxima"] is None
    tem, sem_cnpj = (A, B, "tem", "copia", "mesmo_valor"), (A, B, "orgao_sem_cnpj", None, None)
    esperado = {"1": tem, "2": tem, "3": tem, "4-sem-cidade": sem_cnpj, "5-com-cnpj": (A, B, "nao_tem", None, None),
                "6-resto": sem_cnpj}
    assert resultados(con) == esperado
    intactos = [linha[0] for linha in con.execute(
        f"SELECT chave_origem FROM {contrato_entre_fontes.TABELA} WHERE comparado_em = '2026-12-15T17:00:00-03:00' "
        "ORDER BY 1")]
    assert intactos == ["5-com-cnpj", "6-resto"]
    # Repetir a rodada só passa de novo por quem continua sem CNPJ e sem os campos, e nenhuma linha nasce.
    assert (banco.executar(con, OP, pedido)["comparadas"], resultados(con)) == (1, esperado)


def test_refazer_os_que_tem_copia_tira_a_ligacao_errada_troca_a_que_mudou_e_nao_toca_no_resto(con):
    """As ligações gravadas antes de 15/12/2026 não olhavam o fornecedor. A chamada à mão passa só por quem saiu como
    tem, e a ligação errada sai da tabela ou dá lugar à certa."""
    contrato(con, A, "1-certa", valor=10.0, suspeito=True)
    contrato(con, A, "2-errada", valor=20.0, suspeito=True)
    contrato(con, A, "3-trocada", valor=30.0, suspeito=True)
    contrato(con, A, "4-nao-tem", valor=40.0, suspeito=True)
    contrato(con, A, "5-sem-cnpj", cnpj=None, suspeito=True)
    contrato(con, A, "6-a-copia-e-suspeita", valor=60.0)  # o contrato não é suspeito, e a cópia dele é
    contrato(con, A, "7-resto", valor=70.0)  # nem ele nem a cópia são suspeitos
    contrato(con, B, "copia-1", valor=10.0)
    contrato(con, B, "de-outro-2", valor=20.0, fornecedor_cnpj=OUTRO_FORNECEDOR)
    contrato(con, B, "de-outro-3", valor=30.0, fornecedor_cnpj=OUTRO_FORNECEDOR)
    contrato(con, B, "copia-3", valor=30.0, assinada_em="2026-07-27")
    contrato(con, B, "copia-4", valor=40.0)
    contrato(con, B, "de-outro-6", valor=60.0, fornecedor_cnpj=OUTRO_FORNECEDOR, suspeito=True)
    contrato(con, B, "de-outro-7", valor=70.0, fornecedor_cnpj=OUTRO_FORNECEDOR)
    antigas = {"1-certa": "copia-1", "2-errada": "de-outro-2", "3-trocada": "de-outro-3", "4-nao-tem": None,
               "5-sem-cnpj": None, "6-a-copia-e-suspeita": "de-outro-6", "7-resto": "de-outro-7"}
    with db.escrever(con), con.cursor() as cursor:
        contrato_entre_fontes.gravar(cursor, [
            {"fonte": A, "chave_origem": chave, "outra_fonte": B, "chave_origem_na_outra_fonte": copia,
             "resultado": "tem" if copia else "orgao_sem_cnpj" if chave == "5-sem-cnpj" else "nao_tem",
             "regra_que_casou": "mesmo_valor" if copia else None, "comparado_em": "2026-12-13T10:00:00-03:00"}
            for chave, copia in antigas.items()])

    def ligadas(fonte, chave):
        return [tuple(linha) for linha in con.execute(
            f"SELECT l.fonte, l.chave_origem FROM publicacao p, LATERAL ({contrato_entre_fontes.ligadas_a('p')}) l "
            "WHERE p.fonte = %s AND p.chave_origem = %s", (fonte, chave)).fetchall()]

    assert ligadas(B, "de-outro-2") == [(A, "2-errada")]
    pedido = {"fonte": A, "outra_fonte": B, "limite": 3, "refazer_resultado": "tem"}
    primeira = banco.executar(con, OP, pedido)
    assert (primeira["comparadas"], primeira["tem"], primeira["nao_tem"], primeira["proxima"]) == (3, 2, 1, "3-trocada")
    segunda = banco.executar(con, OP, {**pedido, "depois_de": primeira["proxima"]})
    assert (segunda["comparadas"], segunda["tem"], segunda["nao_tem"], segunda["proxima"]) == (1, 0, 1, None)
    nao_tem = (A, B, "nao_tem", None, None)
    esperado = {"1-certa": (A, B, "tem", "copia-1", "mesmo_valor"), "2-errada": nao_tem,
                "3-trocada": (A, B, "tem", "copia-3", "mesmo_valor"), "4-nao-tem": nao_tem,
                "5-sem-cnpj": (A, B, "orgao_sem_cnpj", None, None), "6-a-copia-e-suspeita": nao_tem,
                "7-resto": (A, B, "tem", "de-outro-7", "mesmo_valor")}
    assert resultados(con) == esperado
    # A ligação errada sumiu dos dois lados, e a trocada aponta para a cópia certa dos dois lados.
    assert ligadas(A, "2-errada") == []
    assert [ligadas(B, chave) for chave in ("de-outro-2", "de-outro-3", "de-outro-6")] == [[], [], []]
    assert ligadas(A, "3-trocada") == [(B, "copia-3")] and ligadas(B, "copia-3") == [(A, "3-trocada")]
    intactos = [linha[0] for linha in con.execute(
        f"SELECT chave_origem FROM {contrato_entre_fontes.TABELA} WHERE comparado_em = '2026-12-13T10:00:00-03:00' "
        "ORDER BY 1")]
    assert intactos == ["4-nao-tem", "5-sem-cnpj", "7-resto"]
    # Repetir só passa pelos que continuam com cópia, e nada muda nem nasce.
    repetida = banco.executar(con, OP, pedido)
    assert (repetida["comparadas"], repetida["tem"], resultados(con)) == (2, 2, esperado)


def test_a_busca_dos_candidatos_e_por_contrato_e_nao_le_o_periodo_entre_dois_contratos_distantes(con):
    """Ponto 5, primeiro risco: dois suspeitos do mesmo órgão, de 2022 e de 2026, não puxam os quatro anos do meio."""
    de_2022 = {"cnpj_orgao": ORGAO, "assinada_em": "2022-03-10"}
    de_2026 = {"cnpj_orgao": ORGAO, "assinada_em": "2026-07-17"}
    vizinho = {"cnpj_orgao": ORGAO, "assinada_em": "2026-08-20"}  # a janela encosta na de 17/07 e as duas viram uma
    assert peca.janelas([de_2026, de_2022, vizinho, {"cnpj_orgao": None, "assinada_em": "2026-01-01"},
                         {"cnpj_orgao": OUTRO_ORGAO, "assinada_em": None},
                         {"cnpj_orgao": OUTRO_ORGAO, "assinada_em": "2024-01-31"}]) == [
        (ORGAO, "2022-02-07", "2022-04-10"), (ORGAO, "2026-06-16", "2026-09-20"),
        (OUTRO_ORGAO, "2023-12-31", "2024-03-02")]
    contrato(con, A, "de-2022", assinada_em="2022-03-10", suspeito=True)
    contrato(con, A, "de-2026", assinada_em="2026-07-17", valor=7.0, suspeito=True)
    contrato(con, B, "copia-2022", assinada_em="2022-03-12")
    contrato(con, B, "do-meio", assinada_em="2024-05-05")
    lidos = []
    ler = peca._Tempo.ler

    def ler_que_anota(self, consulta, valores):
        linhas = ler(self, consulta, valores)
        if "unnest" in consulta:
            lidos.extend(linha["chave_origem"] for linha in linhas)
        return linhas

    with pytest.MonkeyPatch.context() as troca:
        troca.setattr(peca._Tempo, "ler", ler_que_anota)
        troca.setattr(peca, "CONTRATOS_POR_BUSCA", 1)  # um comando de busca por contrato
        assert peca.comparar(con, A, B)["comparadas"] == 2
    assert lidos == ["copia-2022"]  # o contrato do meio não foi lido por nenhuma das duas buscas
    assert resultados(con)["de-2022"] == (A, B, "tem", "copia-2022", "mesmo_valor")
    assert f"c.fonte = '{B}'" in peca.consulta_dos_candidatos(B)  # a outra fonte entra como valor conferido


class Relogio:
    def __init__(self):
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def _tetos(con) -> tuple:
    return tuple(con.execute(f"SHOW {nome}").fetchone()[0]
                 for nome in ("statement_timeout", "idle_in_transaction_session_timeout"))


def test_cada_comando_tem_teto_a_chamada_tem_prazo_e_o_que_nao_coube_fica_para_a_seguinte(con, monkeypatch):
    """Ponto 5: o incidente de 12/12/2026. Cada comando tem o teto de 10 s, a transação que grava tem o de 3 s parada,
    a busca não começa depois do tempo da chamada, e os dois tetos voltam ao padrão, também quando a fatia quebra."""
    for chave in ("1", "2", "3"):
        contrato(con, A, chave, suspeito=True)
    contrato(con, A, "4-sem-cnpj", cnpj=None, suspeito=True)  # sem cidade e sem fornecedor: não é procurado
    padrao = _tetos(con)
    relogio, vistos = Relogio(), []
    casar, gravar = peca.casar, contrato_entre_fontes.gravar

    def casar_que_olha(do_contrato, candidatos):
        vistos.append(("busca", _tetos(con)[0]))
        return casar(do_contrato, candidatos)

    def gravar_que_olha(cursor, linhas):
        vistos.append(("gravacao", *_tetos(con)))
        return gravar(cursor, linhas)

    monkeypatch.setattr(peca, "casar", casar_que_olha)
    monkeypatch.setattr(contrato_entre_fontes, "gravar", gravar_que_olha)
    monkeypatch.setattr(peca, "CONTRATOS_POR_BUSCA", 2)
    # A chamada que já gastou o tempo das buscas não começa busca nova: nada do bloco é julgado, e tudo fica na fila.
    passos = iter([0.0])

    def relogio_que_salta() -> float:  # zero no começo da chamada, e depois o tempo em que busca nova não começa
        return next(passos, peca.SEM_BUSCA_NOVA_DEPOIS_DE_S)

    cortada = peca.comparar(con, A, B, relogio=relogio_que_salta)
    assert (cortada["comparadas"], cortada["ficaram_para_a_proxima"], cortada["suspeitos_por_comparar"]) == (0, 4, 4)
    assert resultados(con) == {} and _tetos(con) == padrao
    # A chamada dentro do tempo compara os quatro, em dois blocos de busca, e grava numa transação só.
    inteira = peca.comparar(con, A, B, relogio=relogio)
    assert (inteira["comparadas"], inteira["ficaram_para_a_proxima"], inteira["suspeitos_por_comparar"]) == (4, 0, 0)
    assert vistos == [("busca", "10s")] * 3 + [("gravacao", "10s", "3s")]  # o de órgão sem CNPJ não passa pela régua
    assert _tetos(con) == padrao
    # Perto do prazo da chamada o teto de cada comando encolhe, e nunca chega a zero (zero desligaria o teto).
    tempo = peca._Tempo(con, Relogio())
    tempo.relogio = lambda: peca.PRAZO_DA_CHAMADA_S - 2
    tempo.por_o_teto()
    assert con.execute("SHOW statement_timeout").fetchone()[0] == "2s"
    tempo.relogio = lambda: peca.PRAZO_DA_CHAMADA_S + 50
    tempo.por_o_teto()
    assert con.execute("SHOW statement_timeout").fetchone()[0] == f"{peca.MENOR_TETO_MS}ms"
    con.execute("RESET statement_timeout")

    # A fatia que quebra no meio não grava nada e devolve o teto da sessão.
    def casar_que_quebra(do_contrato, candidatos):
        raise RuntimeError("quebrou no meio da fatia")

    monkeypatch.setattr(peca, "casar", casar_que_quebra)
    antes = con.execute(f"SELECT max(comparado_em), COUNT(*) FROM {contrato_entre_fontes.TABELA}").fetchone()
    with pytest.raises(RuntimeError):
        peca.comparar(con, A, B, refazer=True)
    assert tuple(con.execute(f"SELECT max(comparado_em), COUNT(*) FROM {contrato_entre_fontes.TABELA}").fetchone()) == tuple(antes)
    assert _tetos(con) == padrao
    assert (peca.TETO_DO_COMANDO_MS, peca.PRAZO_DA_CHAMADA_S) == (10_000, 13.0)  # 12 s por comando e 15 s por chamada


def test_a_chamada_do_relogio_passa_por_todos_os_pares_sem_posicao_e_so_com_os_suspeitos(con, monkeypatch):
    monkeypatch.setattr(peca, "PARES", ((A, B), ("fonte_c", B)))
    contrato(con, A, "a1", suspeito=True)
    contrato(con, A, "a2", suspeito=True)
    contrato(con, A, "a3-resto")
    contrato(con, "fonte_c", "c1", suspeito=True)
    contrato(con, B, "copia", suspeito=True)  # a fonte procurada não é comparada do lado dela
    fatias = [banco.executar(con, OP, {"limite": 2}) for _ in range(3)]
    assert [f["comparadas"] for f in fatias] == [2, 1, 0]
    assert [f["suspeitos_por_comparar"] for f in fatias] == [1, 0, 0]
    assert {f["proxima"] for f in fatias} == {None}
    assert [(par["fonte"], par["comparadas"]) for par in fatias[0]["por_par"]] == [(A, 2), ("fonte_c", 0)]
    assert set(resultados(con)) == {"a1", "a2", "c1"}  # o resto da fonte não entrou
    assert resultados(con)["c1"] == ("fonte_c", B, "tem", "copia", "mesmo_valor")


def test_o_relogio_procura_de_novo_a_copia_que_chega_a_outra_fonte_dias_depois(con, monkeypatch):
    """Para qualquer par, com e sem CNPJ do órgão, sem passar na frente de suspeito novo e sem repetir no mesmo dia."""
    monkeypatch.setattr(peca, "PARES", ((A, B), ("fonte_c", B)))
    contrato(con, A, "a1", valor=33.0, suspeito=True)
    contrato(con, A, "a2-sem-cnpj", cnpj=None, suspeito=True, **DA_AUTARQUIA)
    contrato(con, "fonte_c", "c1-sem-copia", valor=5.0, suspeito=True)
    assert banco.executar(con, OP, {})["nao_tem"] == 3
    contrato(con, B, "copia", valor=33.0)  # as duas cópias chegam depois da comparação
    contrato(con, B, "copia-da-autarquia", **NA_OUTRA_FONTE)
    assert banco.executar(con, OP, {})["comparadas"] == 0  # o resultado tem menos de um dia
    with db.escrever(con):
        con.execute(f"UPDATE {contrato_entre_fontes.TABELA} SET comparado_em = '2020-01-01T10:00:00-03:00'")
    contrato(con, "fonte_c", "c2-novo", valor=7.0, suspeito=True)
    assert banco.executar(con, OP, {"fonte": A, "outra_fonte": B})["comparadas"] == 0  # só a chamada do relógio
    assert banco.executar(con, OP, {"limite": 1})["comparadas"] == 1 and "c2-novo" in resultados(con)
    assert resultados(con)["a1"][2] == "nao_tem"  # o suspeito novo do último par entrou na frente
    passos = iter([0.0])  # a chamada que já gastou o tempo das buscas não começa a procurar de novo
    lenta = peca.comparar(con, relogio=lambda: next(passos, peca.SEM_BUSCA_NOVA_DEPOIS_DE_S))
    assert (lenta["comparadas"], lenta["ficaram_para_a_proxima"]) == (0, 0)
    rodada = banco.executar(con, OP, {"limite": 200})
    assert (rodada["comparadas"], rodada["tem"], rodada["nao_tem"], rodada["suspeitos_por_comparar"]) == (3, 2, 1, 0)
    assert [par["comparadas"] for par in rodada["por_par"]] == [2, 1]
    assert resultados(con) == {"a1": (A, B, "tem", "copia", "mesmo_valor"),
                               "a2-sem-cnpj": (A, B, "tem", "copia-da-autarquia", "mesmo_valor"),
                               "c1-sem-copia": ("fonte_c", B, "nao_tem", None, None),
                               "c2-novo": ("fonte_c", B, "nao_tem", None, None)}
    assert banco.executar(con, OP, {})["comparadas"] == 0  # a hora nova tira o contrato da fila por mais um dia


def test_a_procura_de_novo_comeca_pelo_resultado_mais_antigo_e_a_fila_inteira_passa(con):
    """Uma chamada por noite com a fila maior que a fatia: na ordem da chave, os últimos contratos nunca voltariam."""
    tabela = contrato_entre_fontes.TABELA
    for n in range(1, 6):
        contrato(con, A, f"a{n}", valor=1000.0 * n, suspeito=True)
    contrato(con, A, "a0-resto", valor=9.0)  # sem produto nosso: nunca entra
    assert banco.executar(con, OP, {})["nao_tem"] == 5

    def horas() -> dict:
        return {linha["chave_origem"]: linha["comparado_em"]
                for linha in con.execute(f"SELECT chave_origem, comparado_em FROM {tabela}").fetchall()}

    noites = []
    for _ in range(3):
        for chave, hora in horas().items():  # passam dois dias
            antiga = (dt.datetime.fromisoformat(hora) - dt.timedelta(days=2)).isoformat(timespec="seconds")
            with db.escrever(con):
                con.execute(f"UPDATE {tabela} SET comparado_em = %s WHERE chave_origem = %s", (antiga, chave))
        antes = horas()
        assert banco.executar(con, OP, {"limite": 2})["comparadas"] == 2
        noites.append(sorted(chave for chave, hora in horas().items() if hora != antes[chave]))
    assert noites == [["a1", "a2"], ["a3", "a4"], ["a1", "a5"]]


def test_a_gravacao_da_carga_nao_troca_o_resultado_novo_pelo_antigo_da_tabela_do_arquivo(banco_url):
    """Ponto 5, segundo risco: até 15/12/2026 cada gravação copiava para a tabela da comparação o resultado que estava
    na linha do arquivo. Com o resultado novo gravado só na tabela da comparação, essa cópia trocaria o novo pelo
    antigo a cada carga mensal."""
    from tests.test_tce_mg import CNPJ_PREFEITURA, FIXTURE, _mapa, _publicacao

    con = db.conectar("venda", banco_url)
    try:
        _mapa(con, com_camara=False)
        tce_mg.carregar(str(FIXTURE), tce_mg.DestinoBanco(con), diz=lambda *_: None)
        with db.escrever(con):
            _publicacao(con, "A-valor", CNPJ_PREFEITURA, "2026-07-20", 71405.72 * 1.005, "OBRA DE COBERTURA")
            # O resultado antigo, de quando o Portal ainda não tinha a cópia, na linha do arquivo de dois contratos.
            con.execute(f"UPDATE {tce_mg.TABELA} SET resultado_da_comparacao_com_o_portal = 'portal_nao_tem', "
                        "comparado_em = %s WHERE numero_sequencial_no_tribunal IN ('4026477', '3979694')",
                        (db.agora_iso(),))
        novo = peca.comparar(con, tce_mg.FONTE, tce_mg.FONTE_DO_PORTAL, limite=1, so_suspeitos=False,
                             depois_de="4026476")
        assert novo["tem"] == 1 and resultados(con) == {"4026477": ("tce_mg", "pncp", "tem", "A-valor", "mesmo_valor")}
        # A peça não escreve na tabela do arquivo.
        assert con.execute(f"SELECT COUNT(*) FROM {tce_mg.TABELA} WHERE resultado_da_comparacao_com_o_portal = "
                           "'portal_tem'").fetchone()[0] == 0
        # A carga mensal grava os mesmos contratos de novo, e o resultado novo fica.
        tce_mg.carregar(str(FIXTURE), tce_mg.DestinoBanco(con), diz=lambda *_: None)
        assert resultados(con) == {"4026477": ("tce_mg", "pncp", "tem", "A-valor", "mesmo_valor")}
        # Só a operação de levar traz o resultado antigo, e só para o contrato que ainda não tem linha.
        levado = tce_mg.levar_para_a_tabela_comum(con)
        assert (levado["levados"], levado["comparacoes"]) == (5, 1)
        assert resultados(con) == {"4026477": ("tce_mg", "pncp", "tem", "A-valor", "mesmo_valor"),
                                   "3979694": ("tce_mg", "pncp", "nao_tem", None, None)}
    finally:
        con.close()
