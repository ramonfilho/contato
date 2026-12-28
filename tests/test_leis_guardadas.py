"""O lugar da lei no banco e a conferência da semana (migração 0070, contato/leis_guardadas.py e contato/leis_conferencia.py, 27/12/2026).
As operações passam pela função do banco, que nos testes entra com o usuário do ar (tests/usuario_do_ar.py): ele não apaga linha."""
import datetime as dt
import urllib.error

import pytest

from contato import db, exigencias_da_compra, leis_citadas, leis_corte, leis_do_pacote, recusas_no_banco
from contato import leis_conferencia as conferencia
from contato import leis_fontes as fontes
from contato.lambdas import EventoInvalido, compras_banco
from contato.leis_fontes import LeiLida, Norma
from tests import test_atualizacao_da_noite as noite
from tests.test_catalogo_das_normas import _usuario
from tests.test_recusas_no_banco import dias_antes

HOJE = dt.date(2026, 12, 28)
LEI_14133 = Norma("lei", 14133, 2021)
LEI_10098 = Norma("lei", 10098, 2000)
DECRETO = Norma("decreto", 847, 2023, "municipal", "Contagem", "pasta")
TEXTO = {
    LEI_10098: ["CAPÍTULO II", "DO ESPAÇO PÚBLICO", "Art. 6º Os banheiros de uso público são acessíveis.", "§ 1º O evento em que haja banheiro químico tem unidade acessível.",
                "§ 2º O número mínimo de banheiros químicos acessíveis corresponderá a 10% (dez por cento) do total.", "Art. 7º A vaga é marcada."],
    LEI_14133: ["Art. 40. O planejamento de compras considera a expectativa de consumo.", "§ 1º O termo de referência traz:", "I - a especificação do produto;", "II - a garantia exigida."],
    DECRETO: ["Art. 1º O gestor do contrato recebe o banheiro químico."]}


def _lida(norma, linhas=None):
    linhas = [x.replace("Art. 6º", "Art. 1º").replace("Art. 7º", "Art. 2º").replace("Art. 40.", "Art. 1º") for x in linhas or TEXTO[norma]]
    troca = {LEI_10098: {"1": "6", "2": "7"}, LEI_14133: {"1": "40"}}.get(norma, {})
    return LeiLida(norma, "Trata do teste.", "normas.leg.br", f"https://normas.leg.br/{norma.numero}", True,
                   [leis_corte.replace(d, artigo=troca.get(d.artigo, d.artigo)) for d in leis_corte.cortar_lei(linhas)])


@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


def _pedir(con):
    return lambda op, dados: compras_banco.executar(con, op, dados)


def _grava(con, norma, linhas=None, dia="2026-12-27"):
    return _pedir(con)("leis.gravar", conferencia.para_o_banco(_lida(norma, linhas), dia))


def test_gravar_de_novo_so_muda_o_dia_da_conferencia_e_o_texto_trocado_continua_guardado(con):
    assert _grava(con, LEI_10098)["linhas_novas"] == 4
    r = _grava(con, LEI_10098, dia="2027-01-03")
    assert (r["linhas_novas"], r["linhas_arrumadas"], r["mudou"], r["primeira_vez"]) == (0, 0, [], False)
    [lei] = _pedir(con)("leis.estado", {})
    assert (lei["lida_em"], lei["conferida_em"], lei["artigos"], lei["dispositivos"], lei["nome"]) == ("2026-12-27", "2027-01-03", 2, 4, "Lei 10.098/2000")
    novo = [x.replace("10% (dez por cento)", "20% (vinte por cento)") for x in TEXTO[LEI_10098]]
    r = _grava(con, LEI_10098, novo, "2027-01-10")
    assert [(m["artigo"], m["dispositivo"]) for m in r["mudou"]] == [("6", "§ 2º")] and "10%" in r["mudou"][0]["antes"] and "20%" in r["mudou"][0]["depois"]
    linhas = con.execute("SELECT em_vigor, situacao, saiu_em, lida_em, endereco, impressao FROM dispositivo_da_lei WHERE dispositivo = '§ 2º' ORDER BY id").fetchall()
    assert [tuple(x)[:4] for x in linhas] == [(False, "alterado", "2027-01-10", "2026-12-27"), (True, "em_vigor", None, "2027-01-10")]
    assert linhas[1]["impressao"] == leis_corte.impressao("O número mínimo de banheiros químicos acessíveis corresponderá a 20% (vinte por cento) do total.")
    assert _grava(con, LEI_10098, dia="2027-01-17")["mudou"][0]["depois"].endswith("10% (dez por cento) do total.")      # o texto que volta reabre a linha dele
    assert con.execute("SELECT count(*) FROM dispositivo_da_lei").fetchone()[0] == 5


def test_a_pagina_pela_metade_e_recusada_inteira(con):
    linhas = ["Art. 1º A lista:", *[f"{r} - item {r};" for r in "I II III IV V VI VII VIII IX X XI XII XIII XIV XV".split()]]
    norma = Norma("lei", 5, 2001)
    assert _grava(con, norma, linhas)["linhas_novas"] == 16
    with pytest.raises(EventoInvalido, match="não traz 12 dos 16"):
        _grava(con, norma, linhas[:4])
    assert con.execute("SELECT count(*) FROM dispositivo_da_lei WHERE em_vigor").fetchone()[0] == 16


def test_o_assunto_abre_o_artigo_inteiro_e_o_decreto_de_um_municipio_nao_vai_para_outro(con):
    usuario = _usuario(con)
    for norma in TEXTO:
        _grava(con, norma)
    def abre(assunto, **resto):
        return _pedir(con)("leis.assunto", {"usuario_id": usuario, "assunto": assunto, **resto})
    [artigo] = abre("Banheiros Químicos")                    # está na lista de assuntos
    assert (artigo["nome"], artigo["artigo"], artigo["parte"], len(artigo["dispositivos"])) == ("Lei 10.098/2000", "6", "CAPÍTULO II - DO ESPAÇO PÚBLICO", 3)
    assert artigo["texto"].startswith("Art. 1º Os banheiros de uso público") and all(d["impressao"] and d["endereco"] and d["lida_em"] for d in artigo["dispositivos"])
    assert [(x["nome"], x["artigo"]) for x in abre("especificação e garantia")] == [("Lei 14.133/2021", "40")]      # não está: as palavras estão em dois incisos
    assert abre("gestor do contrato") == [] and [x["nome"] for x in abre("gestor do contrato", onde=["Contagem"])] == ["Decreto Municipal 847/2023"]
    assert abre("vaga", leis=["Lei 14.133/2021"]) == [] and abre("foguete espacial") == []
    with pytest.raises(EventoInvalido, match="diga o assunto"):
        abre(" ")


def test_o_trecho_confere_palavra_por_palavra_e_so_o_espaco_muda(con):
    usuario = _usuario(con)
    _grava(con, LEI_10098)
    def confere(trecho, **resto):
        return _pedir(con)("leis.trecho", {"usuario_id": usuario, "lei": "Lei nº 10.098, de 19 de dezembro de 2000", "trecho": trecho, **resto})
    r = confere("O número  mínimo de\nbanheiros químicos\u00a0acessíveis corresponderá a 10% (dez por cento) do total")
    assert (r["existe"], r["artigo"], r["dispositivos"], r["lida_em"]) == (True, "6", ["art. 6, § 2º"], "2026-12-27")
    assert confere("tem unidade acessível. § 2º O número mínimo")["dispositivos"] == ["art. 6, § 1º", "art. 6, § 2º"]
    for falso in ("O número mínimo de banheiros químicos acessíveis corresponderá a 5%", "número mínimo dos banheiros", "o número mínimo", "banheiros quími"):
        assert not confere(falso)["existe"], falso
    assert not confere("A vaga é marcada", artigo="6")["existe"] and confere("A vaga é marcada", artigo="7")["existe"]
    _grava(con, LEI_10098, [x.replace("10% (dez por cento)", "20%") for x in TEXTO[LEI_10098]], "2027-01-10")
    velho = confere("corresponderá a 10% (dez por cento) do total")
    assert (velho["existe"], velho["dispositivos"], velho["saiu_em"]) == (False, ["art. 6, § 2º"], "2027-01-10")
    with pytest.raises(EventoInvalido, match="não está guardada"):
        _pedir(con)("leis.trecho", {"usuario_id": usuario, "lei": "Lei 1/1990", "trecho": "x"})


@pytest.mark.parametrize("frase, esperado", [
    ("(art. 48, inciso III, da Lei Complementar nº 123/2006)", [("lei_complementar", 123, "48", "III")]),
    ("(Lei nº 14.133/2021, art. 140, § 2º)", [("lei", 14133, "140", "§ 2º")]),
    ("arts. 42 a 45 da LC 123", [("lei_complementar", 123, n, "") for n in ("42", "43", "44", "45")]),
    ("arts. 111 e 115, § 5º, da Lei 14.133/2021", [("lei", 14133, "111", ""), ("lei", 14133, "115", "§ 5º")]),
    ("O prazo é de um mês (art. 92, § 6º).", [("lei", 14133, "92", "§ 6º")]),
    ("lei-14133-2021-art-44-a-caput-edital", [("lei", 14133, "44-A", "")]),
    ("A parte tem 3 itens e o artesão assina.", [])])
def test_a_citacao_da_frase_diz_a_norma_o_artigo_e_o_dispositivo(frase, esperado):
    assert [(c.norma[0], c.norma[1], c.artigo, c.dispositivo) for c in leis_citadas.citacoes(frase)] == esperado


def test_a_semana_le_so_o_que_venceu_e_o_portal_que_falha_nao_segura_os_outros(con, monkeypatch):
    lidas = []
    def ler(norma, leitor):
        lidas.append(norma.numero)
        if norma.numero == 5:
            raise fontes.SemTextoDeHoje("a página respondeu 404")
        return _lida(norma)
    monkeypatch.setattr(fontes, "ler", ler)
    normas = [Norma("lei", 5, 2001), LEI_10098, LEI_14133]
    def roda(dia):
        lidas.clear()
        return conferencia.conferir(_pedir(con), dia, leitor=None, normas=normas)
    r = roda(HOJE)
    assert (r["entraram"], r["falhas"], r["aviso"]) == (["Lei 10.098/2000", "Lei 14.133/2021"], ["Lei 5/2001"], []) and "404" in r["nota"][0]
    assert roda(HOJE + dt.timedelta(days=6))["conferidas"] == 0 and lidas == [5]
    r = roda(HOJE + dt.timedelta(days=7))
    assert (r["conferidas"], r["linhas_novas"], lidas) == (2, 0, [5, 10098, 14133])
    assert conferencia.conferir(_pedir(con), HOJE + dt.timedelta(days=20), leitor=None, normas=normas, tempo_s=-1)["faltaram"] == 3


def test_a_norma_recusada_vai_para_o_fim_e_as_outras_do_portal_sao_lidas_na_noite_seguinte(con, monkeypatch):
    def ler(norma, leitor):
        leitor.le(f"https://x.br/{norma.numero}")
        return _lida(norma)
    monkeypatch.setattr(fontes, "ler", ler)
    pedidos, marcas = [], {}
    def abre(endereco):
        pedidos.append(endereco.rsplit("/", 1)[1])
        return (403 if endereco.endswith("/5") else 404 if endereco.endswith("robots.txt") else 200), endereco, b"texto"
    def noite_de(dia):
        pedidos.clear()
        return conferencia.conferir(_pedir(con), dia, leitor=fontes.Leitor(abre=abre, dorme=lambda s: None), normas=[Norma("lei", 5, 2001), LEI_10098, LEI_14133],
                                    recusas=recusas_no_banco.Fila(marcas, f"{dia}T03:30:00-03:00"))
    r = noite_de(HOJE)
    assert pedidos == ["robots.txt", "5"] and (r["conferidas"], r["faltaram"], r["falhas"], r["aviso"]) == (0, 2, ["Lei 5/2001"], [])
    r = noite_de(HOJE + dt.timedelta(days=1))
    assert pedidos == ["robots.txt", "10098", "14133", "5"] and r["entraram"] == ["Lei 10.098/2000", "Lei 14.133/2021"]
    assert "lista dos recusados" in r["aviso"][0] and "lei-5-2001" in r["aviso"][0]


def test_o_artigo_que_mudou_avisa_com_as_frases_do_redator_que_dependem_dele(con, monkeypatch, tmp_path):
    exigencias_da_compra.gravar(con, exigencias_da_compra.carregar())
    _grava(con, LEI_14133)
    (tmp_path / "regras_do_termo.py").write_text('x = "A garantia vem no termo (art. 40, § 1º, II, da Lei 14.133/2021)."\ny = "O art. 41 trata da marca."\n', encoding="utf-8")
    frases = leis_citadas.frases_do_redator(tmp_path)
    monkeypatch.setattr(leis_citadas, "frases_do_redator", lambda: frases)
    monkeypatch.setattr(fontes, "ler", lambda norma, leitor: _lida(norma, [*TEXTO[norma][:3], "II - a garantia e a assistência técnica."]))
    r = conferencia.conferir(_pedir(con), HOJE + dt.timedelta(days=9), leitor=None, normas=[LEI_14133])
    [aviso] = r["aviso"]
    assert "Lei 14.133/2021 mudou em 1 ponto" in aviso and 'Antes: "a garantia exigida." Agora: "a garantia e a assistência técnica."' in aviso
    assert "contato/regras_do_termo.py, linha 1" in aviso and "linha 2" not in aviso and "exigência de termo de referencia" in aviso


def test_os_decretos_da_pasta_entram_com_o_endereco_e_o_dia_da_pagina_e_so_voltam_quando_mudam(con):
    raiz = noite.an.SEMENTE_DOS_DECRETOS
    lidas = conferencia.da_pasta(raiz)
    assert len(lidas) > 50 and all(x.endereco.startswith("http") and dia for x, dia in lidas)
    assert not any(leis_corte.impressao_da_lei(x.dispositivos) == leis_corte.impressao_da_lei([]) and x.em_vigor for x, _ in lidas)
    r = conferencia.conferir(_pedir(con), HOJE, leitor=None, normas=[], pasta=raiz)
    assert len(r["entraram"]) == len(lidas) and r["falhas"] == []
    assert conferencia.conferir(_pedir(con), HOJE, leitor=None, normas=[], pasta=raiz)["conferidas"] == 0


def test_a_noite_roda_a_conferencia_e_a_falha_dela_nao_derruba_as_decisoes(monkeypatch):
    def noite_com(leitor):
        return noite.an.rodar(noite.Banco(), noite.AMBIENTE, hoje=noite.HOJE, s3=noite.S3Falso(), cliente_dos_decretos=noite.cliente(noite.paginas_do_portal()),
                              cliente_do_diario=noite.diario(), abre_csv=noite.CsvFalso(), leitor_das_leis=leitor)
    chamadas = []
    monkeypatch.setattr(conferencia, "conferir", lambda pedir, hoje, **resto: chamadas.append((hoje, resto["tempo_s"], resto["pasta"].name)) or {"conferidas": 2, "aviso": ["a lei mudou"], "nota": ["uma ficou"]})
    monkeypatch.setattr(leis_do_pacote, "levar", lambda pedir, **resto: chamadas.append(resto["tempo_s"]) or {"lidos": 3, "nota": ["entraram 3"]})
    assert "leis" not in noite_com(None) and chamadas == []
    r = noite_com(object())
    assert r["leis"] == {"conferidas": 2} and "a lei mudou" in r["aviso"] and "uma ficou" in r["nota"] and "erro" not in r["decisoes"]
    assert chamadas[0][0] == noite.HOJE and 0 < chamadas[0][1] <= conferencia.TEMPO_S
    assert r["obrigacoes_da_lei"] == {"lidos": 3} and "entraram 3" in r["nota"] and 0 < chamadas[1] <= leis_do_pacote.TEMPO_S     # depois da conferência, na mesma noite
    def cai(*_, **__):
        raise RuntimeError("caiu")
    monkeypatch.setattr(conferencia, "conferir", cai)
    r = noite_com(object())
    assert any("conferência semanal das leis falhou" in x for x in r["aviso"]) and "erro" not in r["decisoes"]


def test_a_lista_das_normas_e_a_dos_assuntos_combinam():
    from contato import leis_guardadas
    chaves = [n.chave for n in conferencia.normas_da_lista()]
    assert len(chaves) == len(set(chaves)) >= 40 and all(n.portal in fontes.PORTAIS for n in conferencia.normas_da_lista())
    assert {a["lei"] for artigos in leis_guardadas.assuntos().values() for a in artigos} <= set(chaves)


def _noites_das_leis(con, monkeypatch, normas, portal_da_norma, abre_do_portal, agora):
    """A conferência de uma noite por chamada, com o relógio de mentira e as marcas no banco pelo usuário do ar, envelhecidas um dia entre as noites."""
    monkeypatch.setattr(fontes, "ler", lambda norma, leitor: leitor.le(f"https://{portal_da_norma(norma)}/{norma.numero}") and _lida(norma))

    def abre(endereco):
        agora[0] += 1.0
        return (404, endereco, b"") if endereco.endswith("robots.txt") and "fora.br" not in endereco else abre_do_portal(endereco)

    def noite_das_leis(n):
        for l in con.execute("SELECT item, marca FROM item_recusado_pelo_portal WHERE fila = %s AND marca IS NOT NULL", (recusas_no_banco.LEIS,)).fetchall() if n else ():
            con.execute("UPDATE item_recusado_pelo_portal SET marca = %s WHERE fila = %s AND item = %s", (dias_antes(l["marca"], 1), recusas_no_banco.LEIS, l["item"]))
        leitor = fontes.Leitor(abre=abre, dorme=lambda s: agora.__setitem__(0, agora[0] + s), relogio=lambda: agora[0])
        return conferencia.conferir(_pedir(con), HOJE + dt.timedelta(days=n), leitor=leitor, normas=normas, relogio=lambda: agora[0])
    return noite_das_leis


@pytest.mark.parametrize("como", ["sem resposta", "verificação de robô"])
def test_o_portal_fora_do_ar_nao_segura_os_outros_e_avisa_na_segunda_noite(con, monkeypatch, como):
    """Até 28/12/2026 cada norma do portal parado gastava 60 segundos, a noite acabava antes das outras, e o portal que nunca respondeu não saía em aviso nenhum."""
    agora, fora = [0.0], [Norma("lei", n, 2001) for n in range(1, 10)]

    def abre(endereco):
        if "fora.br" in endereco and como == "sem resposta":
            agora[0] += 59.0
            raise urllib.error.URLError("timed out")
        return (404 if endereco.endswith("robots.txt") else 200), endereco, b"<div class='g-recaptcha'></div>" if "fora.br" in endereco else b"ok"
    noite_das_leis = _noites_das_leis(con, monkeypatch, [*fora, LEI_10098, LEI_14133], lambda norma: "fora.br" if norma in fora else "bom.br", abre, agora)
    r = noite_das_leis(0)
    assert r["entraram"] == ["Lei 10.098/2000", "Lei 14.133/2021"] and len(r["falhas"]) == 1 and r["aviso"] == []
    r = noite_das_leis(1)
    assert len(r["aviso"]) == 1 and "portal fora.br" in r["aviso"][0]
    assert [len(noite_das_leis(n)["aviso"]) for n in range(2, 8)] == [0] * 6            # e não repete toda noite


def test_uma_pagina_que_nunca_responde_nao_segura_as_outras_do_mesmo_portal(con, monkeypatch):
    agora, parada = [0.0], Norma("lei", 1, 2001)

    def abre(endereco):
        if endereco.endswith("/1"):
            agora[0] += 59.0
            raise TimeoutError("timed out")
        return (404 if endereco.endswith("robots.txt") else 200), endereco, b"ok"
    noite_das_leis = _noites_das_leis(con, monkeypatch, [parada, LEI_10098, LEI_14133], lambda norma: "fora.br", abre, agora)
    primeira, segunda = noite_das_leis(0), noite_das_leis(1)
    assert sorted(primeira["entraram"] + segunda["entraram"]) == ["Lei 10.098/2000", "Lei 14.133/2021"]
    assert primeira["aviso"] == [] and not any("portal fora.br" in a for a in segunda["aviso"])      # o portal que entregou alguma página não é o que caiu
