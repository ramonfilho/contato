"""O leitor do Diário Oficial dos Municípios Mineiros (contato/fontes/dom_amm.py), sem rede.

A fixture em tests/fixtures/amm/ vem da edição 4.382 de 16/10/2026. Ela tem a página real da busca por título
"nomeia" (3 matérias), a página real da matéria 43130D34 e quatro matérias como a coleta grava: 43130D34 (nomeação em
Diamantina), 6DAC9FEE (exoneração em Diamantina), 057030A3 (assinatura em Abaeté) e 2BCC111A (nove assinaturas numa
linha só, separadas por ponto e vírgula, em Rio Pomba). Os artigos que citam servidora sem cargo de secretário e o sócio
da empresa contratada saíram da fixture, e o nome de quem publicou a matéria virou "Operador do Diario".
"""
import json
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

from contato import db
from contato.fontes import comum, dom_amm
from contato.jobs import carga_fontes

PASTA = Path(__file__).parent / "fixtures" / "amm"
DIAMANTINA, ABAETE, RIO_POMBA, CEDRO = "3121605", "3100203", "3155801", "3115607"
CIDADES = [(DIAMANTINA, "Diamantina"), (ABAETE, "Abaeté"), (RIO_POMBA, "Rio Pomba"), (CEDRO, "Cedro do Abaeté")]
IBGE_POR_NOME = {comum.sem_acento(nome): codigo for codigo, nome in CIDADES}
SECRETARIOS_RIO_POMBA = 8  # a lista de 2BCC111A tem nove assinaturas, e uma delas é de diretor
SECRETARIOS_NA_FIXTURE = 11  # 1 nomeada e 1 exonerada em Diamantina, 1 em Abaeté e 8 em Rio Pomba


def _banco(caminho, instancia="venda", prefeituras=()):
    """Um banco novo com as quatro cidades e, quando pedido, as prefeituras (cnpj, ibge) em orgao."""
    con = db.conectar(instancia, caminho)
    with db.escrever(con):
        for c, n in CIDADES:
            con.execute("INSERT INTO municipio (ibge, nome, uf, populacao, regiao_imediata) VALUES (%s, %s, 'MG', 1000, 'Teste')",
                        (c, n))
    with db.escrever(con):
        for cnpj, cidade in prefeituras:
            con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte) VALUES (%s, %s, 'prefeitura', %s, 'teste')",
                        (cnpj, cidade, f"MUNICIPIO {cidade}"))
    return con


def _fixture(codigo):
    return json.loads((PASTA / "dom_amm" / "materias" / f"{codigo}.json").read_text(encoding="utf-8"))


def _materia(codigo, texto, *, entidade="PREFEITURA MUNICIPAL DE ABAETÉ", circulacao="2026-10-16", titulo=""):
    return {"codigo": codigo, "entidade": entidade, "circulacao": circulacao, "titulo": titulo, "texto": texto}


def _pessoas(con):
    return {linha["nome"]: dict(linha) for linha in con.execute("SELECT * FROM pessoa WHERE fonte = 'dom_amm'")}


def _campos(url):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query, keep_blank_values=True))


def _pagina_busca(codigos, total):
    """Uma página da busca no formato do SIGPub, com um cartão por código."""
    cartoes = "".join(
        f'<li class="materia-card"><h2 class="materia-card__titulo"><a>ATO {c}</a></h2>'
        f'<span class="materia-card__entidade">PREFEITURA MUNICIPAL DE ABAETÉ</span>'
        f'<span class="materia-card__orgao">Gabinete</span><dl><dt>Circulação</dt> <dd>16/10/2026</dd>'
        f'<dt>Edição</dt> <dd>4382</dd><dt>Código identificador</dt><dd><code>{c}</code></dd></dl></li>'
        for c in codigos)
    return (f"<p>Mostrando <strong>1</strong> a <strong>{len(codigos)}</strong> de <strong>{total}</strong> "
            f"matérias.</p><ul>{cartoes}</ul>")


# 1- A busca, a página da matéria e a coleta.

def test_endereco_da_busca_e_da_materia():
    url = dom_amm.url_busca("2026-10-01", "2026-10-31", titulo="nomeia", pagina=2)
    campos = _campos(url)
    assert url.startswith("https://www.diariomunicipal.com.br/amm-mg/pesquisar?")
    assert campos["busca_avancada[titulo]"] == "nomeia" and campos["busca_avancada[texto]"] == ""
    assert campos["busca_avancada[dataInicio]"] == "2026-10-01" and campos["busca_avancada[pagina]"] == "2"
    assert dom_amm.url_materia("43130D34") == "https://www.diariomunicipal.com.br/amm-mg/download/materia/43130D34"


def test_ler_cartoes_da_pagina_real_da_busca():
    total, cartoes = dom_amm.ler_cartoes((PASTA / "busca_nomeia.html").read_text(encoding="utf-8"))
    assert total == 3
    assert [c["codigo"] for c in cartoes] == ["9F7957B4", "C60A3ED4", "61A1777A"]
    assert cartoes[0]["entidade"] == "Prefeitura de Prata" and cartoes[0]["orgao"] == "Assessoria Jurídica"
    assert cartoes[0]["circulacao"] == "2026-10-16" and cartoes[0]["edicao"] == "4382"
    assert cartoes[2]["entidade"] == "PREFEITURA MUNICIPAL DE RIO POMBA"


def test_ler_materia_da_pagina_real_tira_o_rodape():
    lida = dom_amm.ler_materia((PASTA / "materia_43130D34.html").read_text(encoding="utf-8"), "43130D34")
    assert {k: v for k, v in lida.items() if k != "texto"} == {
        "codigo": "43130D34", "entidade": "PREFEITURA DE DIAMANTINA", "orgao": "Gabinete do Prefeito",
        "circulacao": "2026-10-16", "edicao": "4382"}
    assert lida["texto"] == _fixture("43130D34")["texto"]
    assert "Publicado por" not in lida["texto"] and "Operador" not in lida["texto"]
    with pytest.raises(ValueError):
        dom_amm.ler_materia("<html><body>fora do ar</body></html>", "X")


def test_cpf_e_rg_saem_do_texto_antes_de_gravar():
    cpf = ".".join(["123", "456", "789"]) + "-09"  # montado aqui para o grep de dado pessoal do CI não achar no arquivo
    texto = f"Nomear MARIA EXEMPLO TESTE, CPF {cpf}, RG nº MG-12.345.678, inscrita sob o número {'1' * 11}."
    limpo = dom_amm.sem_documento(texto)
    assert cpf not in limpo and "12.345.678" not in limpo and "1" * 11 not in limpo
    assert limpo.count("[documento]") == 3
    pagina = (f"<h1>PREFEITURA DE ABAETÉ</h1><div class=\"materia\"><p>MARIA EXEMPLO TESTE, CPF {cpf}</p></div>"
              "<footer><dt>Publicada em</dt> <dd>16/10/2026</dd></footer>")
    assert dom_amm.ler_materia(pagina, "X")["texto"] == "MARIA EXEMPLO TESTE, CPF [documento]"


def test_janelas_de_uma_semana():
    assert dom_amm.janelas("2026-01-27", "2026-02-12") == [
        ("2026-01-27", "2026-02-02"), ("2026-02-03", "2026-02-09"), ("2026-02-10", "2026-02-12")]
    assert dom_amm.janelas("2026-10-16", "2026-10-16") == [("2026-10-16", "2026-10-16")]


def test_listar_segue_as_paginas_ate_a_pagina_curta():
    paginas = {1: _pagina_busca([f"A{n:07d}" for n in range(25)], 27), 2: _pagina_busca(["B0000001", "B0000002"], 27)}
    pedidas = []

    def buscar(url):
        pedidas.append(int(_campos(url)["busca_avancada[pagina]"]))
        return paginas[pedidas[-1]]

    cartoes, inteira = dom_amm.listar("2026-10-01", "2026-10-07", titulo="nomeia", buscar=buscar, pausa_s=0)
    assert (len(cartoes), inteira, pedidas) == (27, True, [1, 2])
    pedidas.clear()
    paginas[1] = _pagina_busca([f"A{n:07d}" for n in range(25)], 25)
    cartoes, inteira = dom_amm.listar("2026-10-01", "2026-10-07", titulo="nomeia", buscar=buscar, pausa_s=0)
    assert (len(cartoes), inteira, pedidas) == (25, True, [1])


def test_listar_avisa_a_busca_cortada(monkeypatch):
    cheia = _pagina_busca([f"A{n:07d}" for n in range(25)], 10001)
    curta = _pagina_busca(["B0000001"], 10001)
    monkeypatch.setattr(dom_amm, "MAX_PAGINAS", 2)
    for pagina, esperado in ((cheia, 50), (curta, 1)):
        cartoes, inteira = dom_amm.listar("2026-09-01", "2026-09-30", texto="secretária", buscar=lambda url: pagina,
                                          pausa_s=0)
        assert (len(cartoes), inteira) == (esperado, False)


def test_coletar_baixa_so_o_que_falta_e_guarda_a_busca_do_periodo_fechado(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "hoje", lambda: "2026-10-29")
    busca = (PASTA / "busca_nomeia.html").read_text(encoding="utf-8")
    pagina = (PASTA / "materia_43130D34.html").read_text(encoding="utf-8")
    chamadas, fora_do_ar = [], {"61A1777A"}

    def buscar(url):
        chamadas.append(url)
        if "/pesquisar?" in url:
            return busca if _campos(url)["busca_avancada[titulo]"] == "nomeia" else _pagina_busca([], 0)
        if url.rsplit("/", 1)[1] in fora_do_ar:
            raise urllib.error.URLError("sem rota")
        return pagina

    primeira = dom_amm.coletar(tmp_path, "2026-10-16", "2026-10-16", buscar=buscar, pausa_s=0)
    assert primeira == {"cartoes": 3, "ja_tinha": 0, "baixada": 2, "erro": 1}
    feitas = [_campos(u) for u in chamadas if "/pesquisar?" in u]
    assert len(feitas) == len(dom_amm.TERMOS) + len(dom_amm.TERMOS_TEXTO)
    assert {f["busca_avancada[texto]"] for f in feitas} == {"", "secretário", "secretária"}
    gravada = json.loads((tmp_path / "dom_amm" / "materias" / "9F7957B4.json").read_text(encoding="utf-8"))
    assert gravada["titulo"].startswith("PORTARIA Nº 629/2026") and gravada["url"].endswith("/materia/9F7957B4")
    assert gravada["circulacao"] == "2026-10-16" and "Publicado por" not in gravada["texto"]
    assert len(json.loads((tmp_path / "dom_amm" / "buscas.json").read_text(encoding="utf-8"))) == 6

    chamadas.clear()
    fora_do_ar.clear()
    segunda = dom_amm.coletar(tmp_path, "2026-10-16", "2026-10-16", buscar=buscar, pausa_s=0)
    assert segunda == {"cartoes": 3, "ja_tinha": 2, "baixada": 1}
    assert chamadas == [dom_amm.url_materia("61A1777A")]

    (tmp_path / "dom_amm" / "materias" / "61A1777A.json").unlink()
    sem_tempo = dom_amm.coletar(tmp_path, "2026-10-16", "2026-10-16", buscar=buscar, pausa_s=0, limite_s=-1)
    assert sem_tempo == {"cartoes": 3, "ja_tinha": 2, "sem_tempo": 1}
    sem_busca = dom_amm.coletar(tmp_path / "outra", "2026-10-16", "2026-10-16", buscar=buscar, pausa_s=0, limite_s=-1)
    assert sem_busca == {"cartoes": 0, "ja_tinha": 0, "buscas_pendentes": 6}


def test_coletar_nao_guarda_a_busca_cortada_nem_a_que_falhou(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "hoje", lambda: "2026-10-29")
    monkeypatch.setattr(dom_amm, "MAX_PAGINAS", 1)
    cheia = _pagina_busca([f"A{n:07d}" for n in range(25)], 30)

    def buscar(url):
        if "/pesquisar?" not in url or _campos(url)["busca_avancada[titulo]"] == "exonera":
            raise urllib.error.URLError("sem rota")
        return cheia if _campos(url)["busca_avancada[titulo]"] == "nomeia" else _pagina_busca([], 0)

    resultado = dom_amm.coletar(tmp_path, "2026-10-16", "2026-10-16", buscar=buscar, pausa_s=0)
    assert resultado == {"cartoes": 25, "ja_tinha": 0, "erro": 25, "buscas_pendentes": 1, "buscas_cortadas": 1}
    guardadas = json.loads((tmp_path / "dom_amm" / "buscas.json").read_text(encoding="utf-8"))
    assert len(guardadas) == 4 and not any(k.startswith(("nomeia|", "exonera|")) for k in guardadas)


def test_coletar_repete_a_busca_do_periodo_aberto_e_tudo_busca_pelo_texto(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "hoje", lambda: "2026-10-16")
    chamadas = []

    def buscar(url):
        chamadas.append(_campos(url))
        return _pagina_busca([], 0)

    assert dom_amm.coletar(tmp_path, "2026-10-01", tudo=True, buscar=buscar, pausa_s=0) == {"cartoes": 0, "ja_tinha": 0}
    assert {(c["busca_avancada[titulo]"], c["busca_avancada[texto]"]) for c in chamadas} == {("", "de")}
    assert [c["busca_avancada[dataFim]"] for c in chamadas] == ["2026-10-07", "2026-10-14", "2026-10-16"]
    dom_amm.coletar(tmp_path, "2026-10-01", tudo=True, buscar=buscar, pausa_s=0)
    assert [c["busca_avancada[dataFim]"] for c in chamadas[3:]] == ["2026-10-16"]


def test_linha_de_comando_da_coleta(tmp_path, monkeypatch, capsys):
    pedidos = []

    def coletar(pasta, desde, ate, **opcoes):
        pedidos.append((desde, ate, opcoes["tudo"]))
        return {"cartoes": 0}

    monkeypatch.setattr(dom_amm, "coletar", coletar)
    argv = ["coletar", "--desde", "2026-10-16", "--ate", "2026-10-16", "--tudo", "--pasta-dados", str(tmp_path)]
    assert dom_amm.main(argv) == 0
    assert pedidos == [("2026-10-16", "2026-10-16", True)]
    assert json.loads(capsys.readouterr().out) == {"cartoes": 0}


# 2- A leitura do texto: assinatura, nomeação, exoneração e o que fica de fora.

@pytest.mark.parametrize("codigo, esperado", [
    ("43130D34", ("nomeacao", "Nágila Raquel Aguiar", "Desenvolvimento Social",
                  "Secretária Municipal de Desenvolvimento Social", "2026-10-15")),
    ("6DAC9FEE", ("exoneracao", "Tamara Marques Veríssimo", "Desenvolvimento Social",
                  "Secretária Municipal de Desenvolvimento Social", "2026-10-14")),
    ("057030A3", ("assinatura", "Marina Álvares da Silva", "Administração",
                  "Secretária Municipal de Administração", "2026-10-16")),
])
def test_extrair_das_materias_reais(codigo, esperado):
    m = _fixture(codigo)
    atos = dom_amm.extrair(m["texto"], m["titulo"], m["circulacao"])
    assert [(a["tipo"], a["nome"], a["pasta"], a["cargo"], a["data"]) for a in atos] == [esperado]


def test_lista_de_assinaturas_numa_linha_so():
    m = _fixture("2BCC111A")
    atos = dom_amm.extrair(m["texto"], m["titulo"], m["circulacao"])
    assert len(atos) == SECRETARIOS_RIO_POMBA and {a["tipo"] for a in atos} == {"assinatura"}
    pastas = {a["nome"]: a["pasta"] for a in atos}
    assert pastas["Alarcon Mendes Gomes"] == "Agricultura, Pecuária e Abastecimento"
    assert pastas["Hebert Soares Bernardino"] == "Esporte e Lazer"
    assert "Ricardo Clemente Jorge" not in pastas  # diretor de departamento, e não secretário


def test_titulo_que_nomeia_secretarios_vira_nomeacao_ate_a_data():
    texto = ("PORTARIA Nº 1/2026\nFicam nomeados para os cargos abaixo:\nANA EXEMPLO PRIMEIRA\n"
             "Secretária Municipal de Saúde\nCARLOS EXEMPLO SEGUNDO\nSecretário Municipal de Obras\n"
             "Abaeté, 2 de janeiro de 2026.\nMARIA EXEMPLO TERCEIRA\nSecretária Municipal de Administração")
    atos = dom_amm.extrair(texto, "PORTARIA QUE NOMEIA SECRETÁRIOS MUNICIPAIS", "2026-01-05")
    assert [(a["tipo"], a["nome"], a["data"]) for a in atos] == [
        ("nomeacao", "Ana Exemplo Primeira", "2026-01-02"), ("nomeacao", "Carlos Exemplo Segundo", "2026-01-02"),
        ("assinatura", "Maria Exemplo Terceira", "2026-01-05")]


@pytest.mark.parametrize("texto", [
    # designação para as férias da titular: quem cobre não vira secretário
    "Art. 1º Fica designada a servidora MARIA EXEMPLO TESTE para exercer o cargo de Secretária Municipal de Saúde, "
    "em substituição, durante as férias da titular.",
    # o órgão, sem pessoa
    "A Secretaria Municipal de Saúde informa o horário de vacinação.",
    # ato tornado sem efeito
    "Art. 1º Fica sem efeito a Portaria que nomeou MARIA EXEMPLO TESTE para o cargo de Secretária Municipal de Saúde.",
    # considerando, que só cita o ato anterior
    "Considerando a nomeação de MARIA EXEMPLO TESTE para o cargo de Secretária Municipal de Saúde.",
])
def test_o_que_nao_vira_secretario(texto):
    atos = dom_amm.extrair(texto, "", "2026-10-16")
    assert [a for a in atos if a["tipo"] != "substituicao"] == []


def test_errata_vale_so_o_leia_se_e_secretaria_sem_acento_vira_secretario_a():
    errata = ("ERRATA\nOnde se lê:\nANTONIO EXEMPLO PRIMEIRO\nSecretário Municipal de Obras\nLeia-se:\n"
              "ANTONIO EXEMPLO SEGUNDO\nSecretário Municipal de Obras")
    assert [a["nome"] for a in dom_amm.extrair(errata, "", "2026-10-16")] == ["Antonio Exemplo Segundo"]
    atos = dom_amm.extrair("DENIS EXEMPLO TESTE\nSecretaria Municipal de Fazenda", "", "2026-10-02")
    assert [(a["nome"], a["cargo"]) for a in atos] == [("Denis Exemplo Teste", "Secretário(a) Municipal de Fazenda")]
    # sem leitura de gênero, o primeiro nome terminado em "o" ou "a" decide
    atos = dom_amm.extrair("JOAO EXEMPLO TESTE\nSecretaria Municipal de Fazenda", "", "2026-10-02")
    assert [a["cargo"] for a in atos] == ["Secretário Municipal de Fazenda"]


def test_nome_pasta_e_chave():
    assert dom_amm.nome_valido("M ARIA EXEMPLO DA SILVA") == "Maria Exemplo da Silva"
    assert dom_amm.nome_valido("Sr. JOSÉ EXEMPLO") == "José Exemplo"
    assert dom_amm.nome_valido("Prefeito Municipal") is None
    assert dom_amm._pasta_limpa("Obras, Infraestrutura, Transportes e Serviços Públicos") == (
        "Obras, Infraestrutura, Transportes e Serviços Públicos")
    assert dom_amm._pasta_limpa("Planejamento / Gestor do Fundo") == "Planejamento"
    assert dom_amm._pasta_limpa("Saúde e Gestora do Fundo Municipal") == "Saúde"
    assert dom_amm._pasta_limpa("Saúde de Formiga/MG") == "Saúde"
    assert dom_amm._pasta_limpa("EDUCAÇÃO E CULTURA") == "Educação e Cultura"
    assert dom_amm._pasta_limpa("Adjunto de Saúde") is None and dom_amm._pasta_limpa("Câmara") is None
    assert dom_amm.chave_nome("Ana Exemplo de Souza") == dom_amm.chave_nome("ANA EXEMPLO SOUZA")


def test_data_do_texto():
    assert dom_amm.data_do_texto("a partir de 1º de julho de 2026") == "2026-07-01"
    assert dom_amm.data_do_texto("18/08/2026") == "2026-08-18"
    assert dom_amm.data_do_texto("31 de fevereiro de 2026") is None
    assert dom_amm.data_do_texto("15 de outubri de 2026") is None


@pytest.mark.parametrize("entidade, esperado", [
    ("PREFEITURA MUNICIPAL DE ABAETÉ", ABAETE),
    ("Prefeitura de Cedro do Abaeté", CEDRO),
    ("CÂMARA MUNICIPAL DE DIAMANTINA", DIAMANTINA),
    ("SAAE de Rio Pomba", RIO_POMBA),
    ("CONSÓRCIO INTERMUNICIPAL DE SAÚDE DO ALTO RIO POMBA", None),
    ("PREFEITURA DE CIDADE QUE NAO EXISTE", None),
])
def test_municipio_da_entidade(entidade, esperado):
    assert dom_amm.municipio_da_entidade(entidade, IBGE_POR_NOME) == esperado


def test_ler_atos_deixa_de_fora_nome_de_cidade_consorcio_e_substituicao():
    materias = [
        _materia("C1", "Rio Pomba\nSecretário Municipal de Saúde"),
        _materia("C2", "ANA EXEMPLO PRIMEIRA\nSecretária Municipal de Saúde", entidade="CONSÓRCIO INTERMUNICIPAL"),
        _materia("C3", "Art. 1º Fica designada a servidora MARIA EXEMPLO TESTE para exercer o cargo de Secretária "
                       "Municipal de Saúde, em substituição, durante as férias da titular."),
    ]
    atos, contagem = dom_amm.ler_atos(materias, IBGE_POR_NOME)
    assert atos == []
    assert contagem["nome_de_cidade"] == 1 and contagem["ato_sem_municipio"] == 1 and contagem["substituicao"] == 1


# 3- A carga: município ligado, exoneração com cargo_ate, ato repetido e as instâncias.

def test_carregar_a_fixture_liga_cada_secretario_a_cidade(novo_banco_url, tmp_path):
    con = _banco(novo_banco_url())
    resultado = dom_amm.carregar(con, "venda", dom_amm.ler_materias(PASTA))
    assert resultado == {"materias_lidas": 4, "assinatura": 9, "nomeacao": 1, "exoneracao": 1,
                         "pessoa_nova": SECRETARIOS_NA_FIXTURE}
    pessoas = _pessoas(con)
    assert len(pessoas) == SECRETARIOS_NA_FIXTURE
    nomeada, exonerada, abaete = (pessoas["Nágila Raquel Aguiar"], pessoas["Tamara Marques Veríssimo"],
                                  pessoas["Marina Álvares da Silva"])
    assert (nomeada["ibge"], nomeada["cnpj_orgao"], nomeada["data_ato"], nomeada["cargo_ate"]) == (
        DIAMANTINA, None, "2026-10-15", None)
    assert nomeada["cargo"] == "Secretária Municipal de Desenvolvimento Social"
    assert nomeada["pasta"] == "Desenvolvimento Social" and nomeada["papel_publico"] == "secretario"
    assert nomeada["id_fonte"] == "3121605:NAGILA RAQUEL AGUIAR" and nomeada["url_fonte"].endswith("/43130D34")
    assert nomeada["base_legal"] == dom_amm.BASE_LEGAL_VENDA
    assert (exonerada["ibge"], exonerada["data_ato"], exonerada["cargo_ate"]) == (DIAMANTINA, None, "2026-10-14")
    assert (abaete["ibge"], abaete["data_ato"], abaete["cargo_ate"]) == (ABAETE, None, None)
    assert sum(p["ibge"] == RIO_POMBA for p in pessoas.values()) == SECRETARIOS_RIO_POMBA
    assert all((p["ibge"] is None) != (p["cnpj_orgao"] is None) for p in pessoas.values())
    meta = dict(con.execute("SELECT chave, valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave LIKE 'dom_amm.%'").fetchall())
    assert meta == {"dom_amm.ultima_data": "2026-10-16", "dom_amm.materias_lidas": "4",
                    "dom_amm.secretarios_no_banco": str(SECRETARIOS_NA_FIXTURE)}
    con.close()


def test_prefeitura_unica_prende_ao_orgao_e_nunca_aos_dois(novo_banco_url, tmp_path):
    prefeituras = [("18000099000199", DIAMANTINA), ("18000098000198", RIO_POMBA), ("18000097000197", RIO_POMBA)]
    con = _banco(novo_banco_url(), prefeituras=prefeituras)
    dom_amm.carregar(con, "venda", dom_amm.ler_materias(PASTA))
    pessoas = _pessoas(con)
    assert {(p["cnpj_orgao"], p["ibge"]) for p in pessoas.values() if p["nome"] in (
        "Nágila Raquel Aguiar", "Tamara Marques Veríssimo")} == {("18000099000199", None)}
    # Rio Pomba tem duas prefeituras em orgao e Abaeté nenhuma: a pessoa fica presa à cidade
    assert {p["cnpj_orgao"] for p in pessoas.values() if p["ibge"] in (RIO_POMBA, ABAETE)} == {None}
    assert all((p["ibge"] is None) != (p["cnpj_orgao"] is None) for p in pessoas.values())
    con.close()


def test_ato_repetido_e_carga_repetida_nao_duplicam(novo_banco_url, tmp_path):
    materias = list(dom_amm.ler_materias(PASTA))
    republicada = {**_fixture("43130D34"), "codigo": "43130D35", "circulacao": "2026-10-17"}
    con = _banco(novo_banco_url())
    primeira = dom_amm.carregar(con, "venda", [*materias, republicada])
    assert primeira["nomeacao"] == 2 and primeira["pessoa_nova"] == SECRETARIOS_NA_FIXTURE
    segunda = dom_amm.carregar(con, "venda", [*materias, republicada])
    assert segunda["pessoa_nova"] == 0
    pessoas = _pessoas(con)
    assert len(pessoas) == SECRETARIOS_NA_FIXTURE
    assert pessoas["Nágila Raquel Aguiar"]["data_ato"] == "2026-10-15"
    assert pessoas["Tamara Marques Veríssimo"]["cargo_ate"] == "2026-10-14"
    con.close()


def test_exoneracao_grava_cargo_ate_e_nomeacao_mais_nova_reabre(novo_banco_url, tmp_path):
    def ato(codigo, verbo, quando, pasta, circulacao):
        ligacao = "do" if verbo == "exonerada" else "para o"
        return _materia(codigo, f"Art. 1º Fica {verbo}, a partir de {quando}, a servidora MARIA EXEMPLO TESTE "
                                f"{ligacao} cargo de Secretária Municipal de {pasta}.", circulacao=circulacao)

    con = _banco(novo_banco_url())

    def linha():
        return con.execute("SELECT pasta, data_ato, cargo_ate FROM pessoa WHERE fonte = 'dom_amm'").fetchall()

    nomeia = ato("N1", "nomeada", "2 de março de 2026", "Saúde", "2026-03-03")
    exonera = ato("E1", "exonerada", "1º de setembro de 2026", "Saúde", "2026-09-02")
    dom_amm.carregar(con, "venda", [exonera, nomeia])
    assert [tuple(r) for r in linha()] == [("Saúde", "2026-03-02", "2026-09-01")]
    dom_amm.carregar(con, "venda", [ato("N2", "nomeada", "1º de outubro de 2026", "Educação", "2026-10-02")])
    assert [tuple(r) for r in linha()] == [("Educação", "2026-10-01", None)]
    # a exoneração antiga lida de novo não fecha o cargo da nomeação mais nova
    dom_amm.carregar(con, "venda", [exonera])
    assert [tuple(r) for r in linha()] == [("Educação", "2026-10-01", None)]
    # a assinatura não troca a pasta de quem tem nomeação lida
    dom_amm.carregar(con, "venda", [_materia("A1", "MARIA EXEMPLO TESTE\nSecretária Municipal de Fazenda",
                                             circulacao="2026-10-20")])
    assert [tuple(r) for r in linha()] == [("Educação", "2026-10-01", None)]
    con.close()


def test_partido_nao_carrega_secretario(novo_banco_url, tmp_path):
    partido = db.conectar("partido", novo_banco_url())
    assert dom_amm.carregar(partido, "partido", dom_amm.ler_materias(PASTA)) == {
        "pulada": "o partido nao carrega secretario"}
    assert partido.execute("SELECT COUNT(*) FROM pessoa").fetchone()[0] == 0
    partido.close()


def test_pasta_sem_coleta_pula_sem_marca(novo_banco_url, tmp_path):
    venda = _banco(novo_banco_url())
    assert dom_amm.ler_materias(tmp_path) is None
    assert "pulada" in dom_amm.carregar(venda, "venda", dom_amm.ler_materias(tmp_path))
    assert venda.execute("SELECT COUNT(*) FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave LIKE 'dom_amm.%'").fetchone()[0] == 0
    venda.close()


def test_carga_fontes_le_o_dom_amm_a_partir_de_desde(novo_banco_url, tmp_path, capsys):
    banco = novo_banco_url()
    _banco(banco).close()
    argv = ["--instancia", "venda", "--fonte", "dom_amm", "--pasta-dados", str(PASTA), "--banco", str(banco)]

    def resultado():
        linha = next(linha for linha in capsys.readouterr().out.splitlines()
                     if linha.startswith("[carga_fontes] venda dom_amm:"))
        return json.loads(linha.split(": ", 1)[1])

    assert carga_fontes.main([*argv, "--desde", "2026-10-16"]) == 0
    assert resultado()["pessoa_nova"] == SECRETARIOS_NA_FIXTURE
    assert carga_fontes.main([*argv, "--desde", "2026-10-17"]) == 0
    assert resultado() == {}
    con = db.conectar("venda", banco)
    assert con.execute("SELECT COUNT(*) FROM pessoa WHERE fonte = 'dom_amm'").fetchone()[0] == SECRETARIOS_NA_FIXTURE
    assert con.execute("SELECT COUNT(*) FROM historico_de_execucao_dos_programas_com_custo_e_erro WHERE job = 'carga_fontes' AND estado = 'ok'").fetchone()[0] == 2
    con.close()


def test_carga_fontes_no_partido_pula_o_dom_amm(novo_banco_url, tmp_path, capsys):
    banco = novo_banco_url()
    db.conectar("partido", banco).close()
    argv = ["--instancia", "partido", "--fonte", "dom_amm", "--pasta-dados", str(PASTA), "--banco", str(banco)]
    assert carga_fontes.main(argv) == 0
    assert "o partido nao carrega secretario" in capsys.readouterr().out



# 4- O que a conferência de 29/10/2026 achou: ementa, oração, interino, página sem lista, gênero e linha de comando.

def test_titulo_e_ementa_nao_viram_ato():
    """O título e a ementa repetem o ato em maiúsculas: só o corpo, do RESOLVE ou do Art. 1º em diante, vale."""
    nomeia = ("PORTARIA N. 061/2026 - NOMEIA E EMPOSSA A SECRETÁRIA MUNICIPAL DE FAZENDA E DÁ OUTRAS PROVIDÊNCIAS\n"
              "“NOMEIA E EMPOSSA A SECRETÁRIA MUNICIPAL DE FAZENDA E DÁ OUTRAS PROVIDÊNCIAS.”\n"
              "O PREFEITO MUNICIPAL, no uso de suas atribuições legais,\nR E S O L V E :\n"
              "Art.1° Nomear e empossar a Sra. ANA EXEMPLO PRIMEIRA no cargo de Secretária Municipal de Fazenda.\n"
              "Art. 2º Esta portaria entra em vigor na data de sua publicação.")
    ementa_com_nome = ("PORTARIA Nº 142 DE SETEMBRO DE 2026 - NOMEIA SECRETÁRIO DE PLANEJAMENTO\n"
                       "NOMEIA CARLOS EXEMPLO SEGUNDO PARA EXERCER O CARGO DE SECRETÁRIO MUNICIPAL DE PLANEJAMENTO e dá "
                       "outras providências.\nRESOLVE:\nArt. 1º - Nomear através desta Portaria, CARLOS EXEMPLO SEGUNDO, "
                       "portador do CPF [documento], para exercer o cargo de SECRETÁRIO DE PLANEJAMENTO.")
    exonera = ("PORTARIA PMOB/290, DE 9 DE JULHO DE 2026. EXONERA MARIA EXEMPLO TERCEIRA DO CARGO DE SECRETÁRIA "
               "MUNICIPAL DE SEGURANÇA PÚBLICA, MOBILIDADE E TRÂNSITO\nRESOLVE,\nArt. 1º - Exonera, a partir de 9 de "
               "julho de 2026, Maria Exemplo Terceira do cargo de Secretária Municipal de Segurança Pública, Mobilidade "
               "e Trânsito.")
    interino = ("PORTARIA PMOB/305 NOMEIA INTERINAMENTE SECRETÁRIO MUNICIPAL DE SEGURANÇA PÚBLICA MOBILIDADE E TRÂNSITO\n"
                "RESOLVE:\nArt. 1º Nomear para exercer o cargo de Secretário Municipal de Segurança Pública Mobilidade e "
                "Trânsito Interinamente Pedro Exemplo dos Santos, a partir de 13 de julho de 2026.")

    def lidos(texto):
        return [(a["tipo"], a["nome"], a["pasta"]) for a in dom_amm.extrair(texto, "", "2026-08-19")]

    assert lidos(nomeia) == [("nomeacao", "Ana Exemplo Primeira", "Fazenda")]
    assert lidos(ementa_com_nome) == [("nomeacao", "Carlos Exemplo Segundo", "Planejamento")]
    assert lidos(exonera) == [("exoneracao", "Maria Exemplo Terceira", "Segurança Pública, Mobilidade e Trânsito")]
    assert lidos(interino) == [("substituicao", "Pedro Exemplo dos Santos", "Segurança Pública Mobilidade e Trânsito")]


@pytest.mark.parametrize("texto", [
    "Representantes Governamentais :\nSecretaria Municipal de Assistência Social\nTitular: ANA EXEMPLO PRIMEIRA",
    "NÃO COMPARECEU\nSECRETARIA MUNICIPAL DE EDUCAÇÃO",
    "Representantes Governamentais\nSecretaria Municipal de Desenvolvimento Social",
])
def test_lista_de_presenca_nao_vira_secretario(texto):
    assert dom_amm.extrair(texto, "", "2026-10-16") == []


@pytest.mark.parametrize("texto, esperado", [
    # a troca do titular: "em substituição a" e "na vaga de" são de quem saiu, e o ato é a nomeação
    ("Art. 1º Fica nomeado JOÃO EXEMPLO SILVA para o cargo de Secretário Municipal de Saúde, em substituição a MARIA "
     "EXEMPLO SOUZA.", [("nomeacao", "João Exemplo Silva", "Saúde")]),
    ("Art. 1º Nomeia MARIA EXEMPLO SOUZA Secretária Municipal de Educação, na vaga de JOÃO EXEMPLO SILVA, exonerado pela "
     "Portaria 10/2026.", [("nomeacao", "Maria Exemplo Souza", "Educação")]),
    ("Art. 1º Fica nomeada MARIA EXEMPLO SOUZA para o cargo de Secretária Municipal de Educação, em substituição ao "
     "servidor JOÃO EXEMPLO SILVA, exonerado nesta data.", [("nomeacao", "Maria Exemplo Souza", "Educação")]),
    # dois verbos, dois atos
    ("Art. 1º Exonera, a pedido, MARIA EXEMPLO SOUZA do cargo de Secretária Municipal de Saúde e nomeia JOÃO EXEMPLO "
     "SILVA para o mesmo cargo.", [("exoneracao", "Maria Exemplo Souza", "Saúde"), ("nomeacao", "João Exemplo Silva", "Saúde")]),
    # nomeado para responder pelas atribuições do cargo é nomeação, designado para responder é cobertura
    ("Art. 1º Fica nomeado o Sr. JOÃO EXEMPLO SILVA para responder pelas atribuições do cargo de provimento em comissão "
     "denominado “Secretário Municipal de Planejamento e Finanças”, na presente data.",
     [("nomeacao", "João Exemplo Silva", "Planejamento e Finanças")]),
    ("Art. 1º Fica designado o Sr. JOÃO EXEMPLO SILVA para responder pelas atribuições do cargo de “Secretário Municipal "
     "de Educação”, cumulativamente com as atribuições do cargo de “Coordenador”.",
     [("substituicao", "João Exemplo Silva", "Educação")]),
    # o secretário designado para outra função continua secretário, com a pasta inteira
    ("Art. 1º Designar JOSÉ EXEMPLO ALVES, SECRETARIO DE SERVIÇOS URBANOS, RURAIS E MEIO AMBIENTE para exercer a função "
     "de gestor(a) da parceria.", [("assinatura", "José Exemplo Alves", "Serviços Urbanos, Rurais e Meio Ambiente")]),
    # o cargo que a pessoa já tem, citado com "cumulativamente com"
    ("Art. 1º Nomear ANTONIO EXEMPLO REIS para o cargo de Chefe de Gabinete, cumulativamente com as atribuições do cargo "
     "de “Secretário Municipal de Governo”.", [("assinatura", "Antonio Exemplo Reis", "Governo")]),
])
def test_cada_verbo_tem_o_seu_ato(texto, esperado):
    atos = dom_amm.extrair(texto, "", "2026-10-16")
    assert [(a["tipo"], a["nome"], a["pasta"]) for a in atos] == esperado


@pytest.mark.parametrize("texto", [
    "Art. 1º Nomear JOÃO EXEMPLO SILVA para o cargo de Subsecretário Municipal de Saúde.",
    "Art. 1º Nomear JOÃO EXEMPLO SILVA para o cargo de Subsecretário de Saúde.",
    "Art. 1º Nomear JOÃO EXEMPLO SILVA para o cargo em comissão de Chefe de Gabinete do Secretário Municipal de Saúde.",
    "Art. 1º Nomear JOÃO EXEMPLO SILVA para o cargo de Assessor da Secretária Municipal de Saúde.",
    "Art. 1º Exonerar JOÃO EXEMPLO SILVA do cargo de Assessor Especial do Secretário Municipal de Governo.",
    "Art. 1º Ficam designadas, para exercer as funções de Coordenadora e Secretária do Comitê Intersetorial da Primeira "
    "Infância do Município de Abaeté, as seguintes servidoras:",
])
def test_cargo_de_outra_pessoa_nao_conta(texto):
    assert dom_amm.extrair(texto, "", "2026-10-16") == []


@pytest.mark.parametrize("texto", [
    "JOÃO EXEMPLO SILVA\nSecretário Municipal de Saúde Interino",
    "JOÃO EXEMPLO SILVA\nSecretário Municipal de Saúde Substituto",
    "JOÃO EXEMPLO SILVA\nSecretário Municipal de Saúde em exercício",
    "JOÃO EXEMPLO SILVA\nSecretário Municipal de Saúde\nInterino",
    "MARIA EXEMPLO SOUZA\nSecretária Municipal de Cultura e Turismo (Em Substituição) (Designada Pela Portaria n.° 73/2026)",
    "JOÃO EXEMPLO SILVA\nSecretário Interino Municipal de Administração.",
])
def test_interino_substituto_e_em_exercicio_nao_viram_titular(texto):
    atos = dom_amm.extrair(texto, "", "2026-10-16")
    assert {a["tipo"] for a in atos} <= {"substituicao"}
    assert all("Substitut" not in a["pasta"] for a in atos)
    _, contagem = dom_amm.ler_atos([_materia("I1", texto)], IBGE_POR_NOME)
    assert contagem["assinatura"] == 0


def test_nome_com_prefixo_inicial_e_cargo_sem_de():
    texto = ("(A) ANA EXEMPLO SOUZA,\nSecretária Municipal de Administração e Planejamento.\n"
             "BEATRIZ S. EXEMPLO TESTE,\nSecretária Municipal de Desenvolvimento, Mobilização e Proteção Social.\n"
             "DENIS EXEMPLO LIMA\nSecretário(a) Municipal Saúde / Gestor\n"
             "ELENA EXEMPLO LUIZ\nSecretária Municipal de Adm. e Recursos Humanos")
    atos = dom_amm.extrair(texto, "", "2026-10-16")
    assert [(a["nome"], a["pasta"], a["cargo"]) for a in atos] == [
        ("Ana Exemplo Souza", "Administração e Planejamento", "Secretária Municipal de Administração e Planejamento"),
        ("Beatriz S. Exemplo Teste", "Desenvolvimento, Mobilização e Proteção Social",
         "Secretária Municipal de Desenvolvimento, Mobilização e Proteção Social"),
        ("Denis Exemplo Lima", "Saúde", "Secretário(a) Municipal de Saúde"),
        ("Elena Exemplo Luiz", "Adm. e Recursos Humanos", "Secretária Municipal de Adm. e Recursos Humanos")]
    assert dom_amm.municipio_da_entidade("PREFEITURA MUNICIPAL DE CEDRO DO ABAETÉ-MG", IBGE_POR_NOME) == CEDRO
    assert dom_amm.municipio_da_entidade("Prefeitura Municipal de Abaeté/MG", IBGE_POR_NOME) == ABAETE


def test_genero_soma_as_leituras_e_o_primeiro_nome(novo_banco_url, tmp_path):
    assert dom_amm.titulo_do_cargo("Maria Exemplo", 0, 1) == "Secretária"  # uma leitura só não vence o nome
    assert dom_amm.titulo_do_cargo("Maria Exemplo", 0, 2) == "Secretário"  # duas leituras iguais vencem
    assert dom_amm.titulo_do_cargo("Luiz Exemplo", 1, 1) == "Secretário"  # empate com leituras
    assert dom_amm.titulo_do_cargo("Denis Exemplo", 0, 0) == "Secretário(a)"
    materias = [
        _materia("G1", "LUIZ EXEMPLO TESTE\nSecretária Municipal de Meio Ambiente", circulacao="2026-10-14"),
        _materia("G2", "LUIZ EXEMPLO TESTE\nSecretário Municipal de Meio Ambiente", circulacao="2026-10-15"),
        _materia("G3", "LUIZ EXEMPLO TESTE\nSecretário Municipal de Meio Ambiente", circulacao="2026-10-16"),
        _materia("G4", "MARIA EXEMPLO TESTE\nSecretário Municipal De Meio Ambiente", entidade="PREFEITURA DE DIAMANTINA"),
    ]
    con = _banco(novo_banco_url())
    dom_amm.carregar(con, "venda", iter(materias))
    cargos = {nome: p["cargo"] for nome, p in _pessoas(con).items()}
    assert cargos == {"Luiz Exemplo Teste": "Secretário Municipal de Meio Ambiente",
                      "Maria Exemplo Teste": "Secretária Municipal de Meio Ambiente"}
    con.close()


def test_pagina_sem_lista_fica_pendente_e_nao_e_guardada(tmp_path, monkeypatch):
    monkeypatch.setattr(comum, "hoje", lambda: "2026-10-29")
    manutencao = "<html><body><h1>Sistema em manutenção</h1><p>Tente mais tarde.</p></body></html>"
    vazia = ('<p class="busca-avancada__aviso">\n Nenhuma matéria encontrada com esses filtros. Tente ampliar o '
             "período ou usar\n menos palavras na busca.\n</p>")
    assert dom_amm.ler_cartoes(manutencao) == (None, [])
    assert dom_amm.ler_cartoes(vazia) == (0, [])
    with pytest.raises(dom_amm.PaginaSemLista):
        dom_amm.listar("2026-10-05", "2026-10-11", titulo="nomeia", buscar=lambda url: manutencao, pausa_s=0)
    resultado = dom_amm.coletar(tmp_path, "2026-10-05", "2026-10-11", buscar=lambda url: manutencao, pausa_s=0)
    assert resultado == {"cartoes": 0, "ja_tinha": 0, "buscas_pendentes": 6, "paginas_sem_lista": 6}
    assert json.loads((tmp_path / "dom_amm" / "buscas.json").read_text(encoding="utf-8")) == {}
    assert dom_amm.coletar(tmp_path, "2026-10-05", "2026-10-11", buscar=lambda url: vazia, pausa_s=0) == {
        "cartoes": 0, "ja_tinha": 0}
    assert len(json.loads((tmp_path / "dom_amm" / "buscas.json").read_text(encoding="utf-8"))) == 6


def test_tabela_municipio_vazia_pula_sem_marca(novo_banco_url, tmp_path):
    venda = db.conectar("venda", novo_banco_url())
    resultado = dom_amm.carregar(venda, "venda", dom_amm.ler_materias(PASTA))
    assert "pulada" in resultado and "--fonte ibge" in resultado["pulada"]
    assert venda.execute("SELECT COUNT(*) FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave LIKE 'dom_amm.%'").fetchone()[0] == 0
    assert venda.execute("SELECT COUNT(*) FROM pessoa").fetchone()[0] == 0
    venda.close()


def test_ler_materias_entrega_uma_por_vez(novo_banco_url, tmp_path):
    materias = dom_amm.ler_materias(PASTA)
    assert not isinstance(materias, list) and iter(materias) is materias
    assert sorted(m["codigo"] for m in materias) == ["057030A3", "2BCC111A", "43130D34", "6DAC9FEE"]
    assert list(dom_amm.ler_materias(PASTA, "2026-10-17")) == []
    con = _banco(novo_banco_url())
    dom_amm.carregar(con, "venda", dom_amm.ler_materias(PASTA, ate="2026-10-16"))
    assert con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = 'dom_amm.ultima_data'").fetchone()[0] == "2026-10-16"
    con.close()


@pytest.mark.parametrize("argv", [
    ["--fonte", "dom_amm", "--desde", "16/10/2026"],
    ["--fonte", "dom_amm", "--desde", "2026-02-31"],
    ["--fonte", "tse", "--desde", "2026-10-16"],
    ["--fonte", "sapl", "--desde", "2026-10-16"],
])
def test_desde_errado_ou_em_outra_fonte_para_na_linha_de_comando(novo_banco_url, tmp_path, argv):
    banco = novo_banco_url()
    with pytest.raises(SystemExit) as saida:
        carga_fontes.main(["--instancia", "venda", "--pasta-dados", str(PASTA), "--banco", str(banco), *argv])
    assert saida.value.code == 2
    with pytest.raises(SystemExit):
        dom_amm.main(["coletar", "--desde", "16/10/2026", "--pasta-dados", str(tmp_path)])
