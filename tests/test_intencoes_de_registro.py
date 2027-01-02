"""Quem está abrindo registro de preços do mesmo item, e a resposta da secretaria (contato/intencoes_de_registro.py e contato/copia_das_intencoes.py, Decisão 424).

tests/fixtures/intencoes_de_registro_2027_01_02.json guarda quatro intenções de verdade, lidas dos dados abertos do Compras.gov.br em 02/01/2027. Só os campos usados ficaram."""
import datetime as dt
import json
import re
import urllib.parse
from pathlib import Path

import pytest

from contato import compras_leitor, copia_das_intencoes, db, estudo_dispensado, forma_da_compra, intencoes_de_registro
from contato import frases_das_intencoes as frases
from contato.lambdas import compras_banco
from contato.lambdas import compras_leitor as funcao
from tests.test_compra_em_andamento import (  # noqa: F401
    abrir,
    andar,
    banco,
    certo,
    chamar,
    escolher,
    escrever,
    piloto,
    quem,
)
from tests.test_forma_da_compra import valor  # noqa: F401
from tests.test_tela_da_compra import com_o_exemplo, site  # noqa: F401

GRAVADO = json.loads((Path(__file__).parent / "fixtures" / "intencoes_de_registro_2027_01_02.json").read_text(encoding="utf-8"))
SABADO = dt.datetime(2027, 1, 2, 12, 0, tzinfo=db.FUSO)
IMPRESSORA, CANETA, CANETA_MEDICA, NINGUEM = 637020, 407218, 435589, 1001


class Governo:
    """A API de dados abertos, com as respostas gravadas. `quebra` diz o que cada rota responde no lugar, e `trocas`, as linhas que vêm no lugar das gravadas."""
    def __init__(self, lista=None, quebra=None, trocas=None):
        self.lista, self.quebra, self.trocas, self.pedidos = GRAVADO["lista"] if lista is None else lista, quebra or {}, trocas or {}, []

    def __call__(self, endereco):
        u = urllib.parse.urlsplit(endereco)
        rota, q = u.path.rsplit("/", 1)[-1], dict(urllib.parse.parse_qsl(u.query))
        qual = "-".join(q.get(k, "") for k in ("uasgGerenciadora", "anoIrp", "sequencialIrp"))
        self.pedidos.append((rota, qual))
        if (r := self.quebra.get((rota, qual)) or self.quebra.get(rota)) is not None:
            if isinstance(r, Exception):
                raise r
            return r
        linhas = self.lista if rota == copia_das_intencoes.LISTA else self.trocas.get((rota, qual)) or GRAVADO["itens" if rota == copia_das_intencoes.ITENS else "lugares"][qual]
        return 200, json.dumps({"resultado": linhas, "totalRegistros": len(linhas), "totalPaginas": 1}).encode()


def copiar(con, governo=None, prazo=None, hoje=dt.date(2027, 1, 2)):
    def pedir(op, argumentos):
        return json.loads(json.dumps(compras_banco.executar(con, op, json.loads(json.dumps(argumentos)))))
    return copia_das_intencoes.ler_e_gravar(copia_das_intencoes.Portal(governo or Governo(), lambda s: None), pedir, hoje, prazo or compras_leitor.Prazo(10 ** 9))


@pytest.fixture
def no_dia(banco, monkeypatch):  # noqa: F811
    """A cópia e a página no sábado em que os dados foram gravados. O relógio do banco é o de verdade, e por isso a hora da cópia é escrita."""
    monkeypatch.setattr(intencoes_de_registro, "_agora", lambda: SABADO)
    from contato import tela_da_compra
    monkeypatch.setattr(tela_da_compra, "agora", lambda: SABADO)
    return banco


def copiada_em(con, quando):
    con.execute("UPDATE identidade_do_banco_e_ponto_de_parada_de_cada_fonte SET valor = %s WHERE chave = %s", (quando.isoformat(), intencoes_de_registro.CHAVE_DA_COPIA))


@pytest.fixture
def no_dia_seguinte(copiada, monkeypatch):
    """(dia, hora) leva o relógio da página a janeiro de 2027. copia=Governo(...) faz antes a cópia das 5 horas desse dia, e volta o que ela disse."""
    def vai(dia, hora=9, copia=None):
        from contato import tela_da_compra
        agora = dt.datetime(2027, 1, dia, hora, 0, tzinfo=db.FUSO)
        for onde, nome in ((intencoes_de_registro, "_agora"), (tela_da_compra, "agora")):
            monkeypatch.setattr(onde, nome, lambda: agora)
        if copia is None:
            return None
        r = copiar(copiada, copia, hoje=agora.date())
        if r["completo"]:
            copiada_em(copiada, agora.replace(hour=5))
        return r
    return vai


@pytest.fixture
def copiada(no_dia):
    r = copiar(no_dia)
    assert (r["completo"], r["lidas"], r["na_lista"]) == (True, 4, 4)
    copiada_em(no_dia, SABADO)
    return no_dia


def compra_de(usuario, codigo, texto="impressora laser"):
    return certo("pedido.abrir", usuario_id=usuario, secretaria="saude", itens=[{"tipo": "material", "codigo": codigo, "quantidade": "2", "texto": texto, "unidade": "unidade", "escolha": {"por": "pessoa", "para": texto}}])["id"]


@pytest.fixture(autouse=True)
def catalogo(request):
    if "banco" in request.fixturenames:
        for codigo in (IMPRESSORA, CANETA, CANETA_MEDICA):
            request.getfixturevalue("banco").execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) VALUES ('material', %s, 'ITEM', 75, 'EXPEDIENTE', 'ativo', '2026-12-20') ON CONFLICT DO NOTHING", (codigo,))


def das_intencoes(usuario, compra):
    return certo("compra.ler", usuario_id=usuario, processo_id=compra)["intencoes"]


def responder(usuario, compra, resposta=None, qual=None):
    n = (certo("compra.ler", usuario_id=usuario, processo_id=compra) or {}).get("intencoes")
    return certo("intencoes.responder", usuario_id=usuario, processo_id=compra, **({"resposta": resposta, "lista_vista": frases.vista(n) if n else ""} if resposta else {}), **({"qual": qual} if qual else {}))


def clica(site, compra, resposta, pagina=None, usuario="saude"):  # noqa: F811
    """O botão da página do estudo, com a marca da lista que a página traz."""
    pagina = site.pagina(usuario, "/documento", f"processo={compra}&tipo=estudo_tecnico") if pagina is None else pagina
    marca = re.search(r'name="lista_vista" value="([^"]*)"', pagina)
    return site.abre(usuario, "/documento", campos={"processo": str(compra), "tipo": "estudo_tecnico", "acao": "responder_as_intencoes", "intencoes": resposta, "lista_vista": marca[1] if marca else ""})


def com_estudo(usuario, codigo, texto="impressora laser"):
    compra = compra_de(usuario, codigo, texto)
    escolher(usuario, compra)
    escrever(usuario, compra, "estudo_tecnico")
    return compra


def na_lista(unidade="070014", **mudou):
    return [{**x, **mudou} if x["uasgGerenciadora"] == unidade else x for x in GRAVADO["lista"]]


TRE, CANETA_DO_HOSPITAL = "070014-2027-22", "155903-2027-12"
SEM_NINGUEM = "Nenhum outro órgão está abrindo registro de preços"


def com_quantidade(qual, quantidade):
    """Os itens gravados, com outra quantidade no primeiro."""
    primeiro, *outros = GRAVADO["itens"][qual]
    return {(copia_das_intencoes.ITENS, qual): [{**primeiro, "quantidadeTotal": quantidade}, *outros]}


# ---------- a cópia ----------

def test_a_copia_le_todas_uma_vez_por_dia(copiada):
    governo = Governo()
    assert copiar(copiada, governo)["lidas"] == 0 and [q for _, q in governo.pedidos] == ["--"]          # no mesmo dia só a lista
    governo = Governo()
    r = copiar(copiada, governo, hoje=dt.date(2027, 1, 4))
    assert r["completo"] and r["lidas"] == 4 and len(governo.pedidos) == 9
    # a que saiu da lista do governo deixa de valer, e guarda os itens até o prazo, porque pode voltar
    sem_o_tre = [x for x in GRAVADO["lista"] if x["uasgGerenciadora"] != "070014"]
    assert copiar(copiada, Governo(sem_o_tre), hoje=dt.date(2027, 1, 5))["sairam"] == 1
    do_tre = lambda: tuple(copiada.execute("SELECT vale, itens IS NOT NULL AS tem FROM intencao_de_registro_de_precos WHERE unidade = '070014'").fetchone()[k] for k in ("vale", "tem"))
    assert do_tre() == (False, True)
    copiar(copiada, Governo(sem_o_tre), hoje=dt.date(2027, 1, 11))
    assert do_tre() == (False, False)


@pytest.mark.parametrize("resposta", [(503, b""), (404, b""), (200, b'{"resultado": [], "totalRegistros": 0, "totalPaginas": 0}'), TimeoutError()])
def test_com_o_governo_fora_do_ar_a_data_nao_anda_e_a_chamada_seguinte_le_todas(no_dia, resposta):
    for _ in range(2):
        r = copiar(no_dia, Governo(quebra={copia_das_intencoes.ITENS: resposta}))
        assert not r["completo"] and len(r["pendentes"]) == 4 and intencoes_de_registro.estado(no_dia)["copiada_em"] is None
    assert copiar(no_dia)["lidas"] == 4 and intencoes_de_registro.estado(no_dia)["copiada_em"]


def test_o_que_nao_coube_no_tempo_fica_para_a_chamada_seguinte(no_dia):
    class SoDuas:
        vezes = 0

        def cabe(self, _margem):
            self.vezes += 1
            return self.vezes <= 2
    r = copiar(no_dia, prazo=SoDuas())
    assert (r["lidas"], len(r["pendentes"])) == (2, 2) and intencoes_de_registro.estado(no_dia)["copiada_em"] is None
    r = copiar(no_dia)
    assert (r["lidas"], r["completo"]) == (2, True)


def test_quando_a_api_muda_de_formato_a_data_nao_anda(no_dia, monkeypatch):
    monkeypatch.setitem(GRAVADO, "itens", {k: [{"outro": 1}] for k in GRAVADO["itens"]})
    r = copiar(no_dia)
    assert not r["completo"] and r["lidas"] == 0 and intencoes_de_registro.estado(no_dia)["copiada_em"] is None


def test_a_linha_fora_do_formato_e_a_repetida_nao_derrubam_a_copia(copiada, no_dia_seguinte, quem):  # noqa: F811
    estragada = [*na_lista(dataConclusaoEstimada="a definir"), GRAVADO["lista"][0], {"uasgGerenciadora": None}, None]
    r = no_dia_seguinte(4, copia=Governo(estragada))
    assert r["completo"] and r["lidas"] == 4 and "3 da lista fora do formato" in r["sem_leitura"][0]
    n = das_intencoes(quem["saude"], compra_de(quem["saude"], IMPRESSORA))
    assert [a["qual"] for a in n["achadas"]] == [TRE] and n["sem_leitura"] == 2          # a do TRE já estava na cópia, e fica. Das outras duas linhas ninguém sabe de quem são


def test_a_pagina_de_itens_repetida_conta_como_nao_lida(no_dia_seguinte):
    um = GRAVADO["itens"][TRE][0]
    r = no_dia_seguinte(4, copia=Governo(trocas={(copia_das_intencoes.ITENS, TRE): [um, um]}))
    assert r["completo"] and r["lidas"] == 3 and r["sem_leitura"][0].startswith(TRE)


@pytest.mark.parametrize("quebra, erro", [((429, b""), copia_das_intencoes.GovernoRecusou), ((200, b"{cortado"), copia_das_intencoes.GovernoFora), (TimeoutError(), copia_das_intencoes.GovernoFora),
                                          ((200, b'{"resultado": [], "totalRegistros": 192, "totalPaginas": 1}'), copia_das_intencoes.GovernoFora)])
def test_a_lista_que_nao_veio_inteira_nao_apaga_a_copia_de_antes(copiada, quebra, erro):
    with pytest.raises(erro):
        copiar(copiada, Governo(quebra={copia_das_intencoes.LISTA: quebra}))
    assert copiada.execute("SELECT count(*) AS n FROM intencao_de_registro_de_precos WHERE vale").fetchone()["n"] == 4


def test_a_lista_vazia_e_recusada(copiada):
    with pytest.raises(Exception, match="vazia"):
        copiar(copiada, Governo([]))
    assert copiada.execute("SELECT count(*) AS n FROM intencao_de_registro_de_precos WHERE vale").fetchone()["n"] == 4


def test_a_recusa_do_governo_para_na_primeira():
    governo = Governo(quebra={copia_das_intencoes.LISTA: (403, b"")})
    with pytest.raises(copia_das_intencoes.GovernoRecusou):
        copia_das_intencoes.Portal(governo, lambda s: None).tudo(copia_das_intencoes.LISTA, {})
    assert len(governo.pedidos) == 1 and "contagem" not in copia_das_intencoes.QUEM_PEDE and "bring" not in copia_das_intencoes.QUEM_PEDE


@pytest.mark.parametrize("dia, antes, le", [("2027-01-04", "2027-01-02T12:00:00-03:00", True), ("2027-01-04", "2027-01-04T05:02:00-03:00", False), ("2027-01-03", "2027-01-02T12:00:00-03:00", False)])
def test_uma_copia_por_dia_util(dia, antes, le):
    feitos = []

    def pedir(op, argumentos):
        feitos.append(op)
        return {"copiada_em": antes, "faltam": [], "na_lista": 4, "sairam": 0}
    r = copia_das_intencoes.do_dia(copia_das_intencoes.Portal(Governo(), lambda s: None), pedir, dt.date.fromisoformat(dia), compras_leitor.Prazo(900))
    assert (r is not None) is le and ("intencoes.conferir" in feitos) is le


@pytest.mark.parametrize("hora, toca", [(5, False), (11, True)])
def test_a_copia_que_falha_nao_segura_os_pagamentos_e_o_alarme_toca_as_11(monkeypatch, hora, toca):
    monkeypatch.setattr(funcao, "_agora", lambda: dt.datetime(2027, 1, 4, hora, 0, tzinfo=db.FUSO))
    monkeypatch.setattr(funcao.copia_das_intencoes, "Portal", lambda: copia_das_intencoes.Portal(Governo(quebra={copia_das_intencoes.LISTA: (503, b"")}), lambda s: None))
    monkeypatch.setattr(funcao, "_pagamentos_ja_lidos_hoje", lambda: "2027-01-04T05:10:00-03:00")
    monkeypatch.setattr(funcao.compras_leitor, "pedir_ao_piloto", lambda nome: lambda op, argumentos: {"copiada_em": None, "faltam": []})
    if toca:
        with pytest.raises(RuntimeError, match="os pagamentos foram lidos, e a copia das intencoes"):
            funcao.handler({"op": "pagamentos.ler", "tenta_ate": 11})
    else:
        assert funcao.handler({"op": "pagamentos.ler", "tenta_ate": 11})["ok"] is True


@pytest.mark.parametrize("lidos, tem_s", [(None, 300), ("2027-01-04T05:10:00-03:00", 660)])
def test_com_os_pagamentos_ja_lidos_a_copia_tem_tempo_de_acabar(monkeypatch, lidos, tem_s):
    """São uns 12 minutos, e a função tem 15. Às 5 horas os pagamentos ainda precisam do tempo deles."""
    dados = []
    monkeypatch.setattr(funcao.compras_leitor, "Prazo", lambda segundos: dados.append(segundos))
    monkeypatch.setattr(funcao.copia_das_intencoes, "do_dia", lambda *a: None)
    assert funcao._intencoes_do_dia(None, 900.0, bool(lidos)) is None and dados == [tem_s]


# ---------- a procura e a frase ----------

def test_no_mesmo_estado_a_pagina_diz_tudo_e_nao_sugere(copiada, quem):  # noqa: F811
    n = das_intencoes(quem["saude"], compra_de(quem["saude"], IMPRESSORA))
    a = n["achadas"][0]
    assert (len(n["achadas"]), n["sugestao"], a["no_estado"], a["qual"]) == (1, None, True, "070014-2027-22")
    assert frases.o_que_compra(a) == ("Impressora Laser, 356 unidades, a R$ 3.945,52 cada, na estimativa deles. Impressora Laser, 302 unidades, a R$ 5.558,88 cada, na estimativa deles")
    assert frases.onde_entrega(a) == "Entrega em Belo Horizonte (MG)" and frases.quando_consultou(n) == "Consulta feita em 02/01/2027."


def test_em_outro_estado_vem_nao_entrar_sugerido_e_o_sigilo_e_dito(copiada, quem):  # noqa: F811
    n = das_intencoes(quem["saude"], compra_de(quem["saude"], CANETA, "caneta"))
    assert n["sugestao"] == "nao" and "8.000 unidades, a R$ 1,62 cada" in frases.o_que_compra(n["achadas"][0]) and frases.onde_entrega(n["achadas"][0]) == "Entrega em Porto Velho (RO)"
    assert "com o preço em sigilo" in frases.o_que_compra(das_intencoes(quem["saude"], compra_de(quem["saude"], CANETA_MEDICA, "caneta"))["achadas"][0])


def test_sem_ninguem_a_frase_leva_a_data_e_o_item_sem_codigo_e_dito(copiada, quem):  # noqa: F811
    n = das_intencoes(quem["saude"], compra_de(quem["saude"], NINGUEM, "papel"))
    assert frases.ninguem(n) == "Nenhum outro órgão está abrindo registro de preços deste item no Compras.gov.br. Consulta feita em 02/01/2027."
    assert "cadeira não tem código no Catálogo Federal" in frases.ninguem({**n, "codigos": [], "sem_codigo": ["cadeira"]})


def test_a_copia_que_falhou_diz_de_quando_e_a_que_vale(copiada, quem):  # noqa: F811
    copiada.execute("UPDATE identidade_do_banco_e_ponto_de_parada_de_cada_fonte SET valor = '2026-12-30T05:03:00-03:00' WHERE chave = %s", (intencoes_de_registro.CHAVE_DA_COPIA,))
    n = das_intencoes(quem["saude"], compra_de(quem["saude"], NINGUEM, "papel"))
    assert "A consulta mais nova não funcionou. Esta é a de 30/12/2026, a última que deu certo." in frases.ninguem(n)


def test_sem_nenhuma_copia_a_pagina_nao_diz_que_ninguem_compra(no_dia, quem):  # noqa: F811
    compra = compra_de(quem["saude"], IMPRESSORA)
    n = das_intencoes(quem["saude"], compra)
    assert frases.ninguem(n) == frases.SEM_A_CONSULTA and responder(quem["saude"], compra) == {"feito": False}


def test_a_intencao_vencida_nao_aparece_e_nao_se_entra_nela(copiada, quem):  # noqa: F811
    compra = compra_de(quem["saude"], IMPRESSORA)
    escolher(quem["saude"], compra)
    copiada.execute("UPDATE intencao_de_registro_de_precos SET fim_em = '2027-01-01' WHERE unidade = '070014'")
    assert das_intencoes(quem["saude"], compra)["achadas"] == []
    assert responder(quem["saude"], compra, "entrar", "070014-2027-22")["recusado"] == "O prazo para entrar terminou em 01/01/2027."
    # a que o governo tirou da lista antes do prazo não diz que o prazo terminou
    copiada.execute("UPDATE intencao_de_registro_de_precos SET fim_em = '2027-01-08', vale = false, itens = NULL, codigos = '{}' WHERE unidade = '070014'")
    assert responder(quem["saude"], compra, "entrar", "070014-2027-22")["recusado"] == intencoes_de_registro.FORA_DO_PRAZO


@pytest.mark.parametrize("copia, agora, em_dia", [("2027-01-02T12:00", "2027-01-04T07:00", True), ("2027-01-02T12:00", "2027-01-04T09:00", False), ("2027-01-04T05:04", "2027-01-04T09:00", True),
                                                  ("2027-01-08T05:04", "2027-01-10T15:00", True)])
def test_a_copia_esta_em_dia_ate_a_do_dia_util_seguinte_rodar(copia, agora, em_dia):
    assert intencoes_de_registro.em_dia(f"{copia}:00-03:00", dt.datetime.fromisoformat(f"{agora}:00-03:00")) is em_dia


# ---------- a resposta, o estudo e a justificativa ----------

def estudo(usuario, compra):
    return [q for p in certo("documento.ler", usuario_id=usuario, processo_id=compra, tipo="estudo_tecnico")["partes"] for q in p["quadros"] if frases.TITULO_DO_QUADRO in q["titulo"]]


def test_a_resposta_fica_no_estudo_muda_com_um_clique_e_trava_no_envio(copiada, quem, site):  # noqa: F811
    saude, compra = quem["saude"], compra_de(quem["saude"], IMPRESSORA)
    escolher(saude, compra)
    escrever(saude, compra, "estudo_tecnico")
    assert estudo(saude, compra)[0]["linhas"][-1] == ["Decisão da secretaria", "A secretaria ainda não respondeu se entra."]
    pagina = site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")
    assert "Outro órgão está comprando o mesmo item" in pagina and "TRE-TRIBUNAL REGIONAL ELEITORAL/MG" in pagina and "Dá para pedir para entrar até 08/01/2027" in pagina and 'value="entrar:070014-2027-22"' in pagina
    assert 'data-ui-pergunta="Campo Compra de outro órgão não preenchido, deseja seguir sem preencher?"' in pagina          # o botão de enviar
    assert clica(site, compra, "nao")["statusCode"] == 303 and estudo(saude, compra)[0]["linhas"][-1] == ["Decisão da secretaria", "Não entrar."]
    assert clica(site, compra, "entrar:070014-2027-22")["statusCode"] == 303
    (q,) = estudo(saude, compra)
    assert q["linhas"][0][1].startswith("02/01/2027") and q["linhas"][1] == ["Data da resposta", "02/01/2027."] and q["linhas"][2][0] == "TRE-TRIBUNAL REGIONAL ELEITORAL/MG, intenção 22/2027"
    assert q["linhas"][-1][1] == "Entrar na intenção 22/2027, de TRE-TRIBUNAL REGIONAL ELEITORAL/MG. O pedido para entrar ainda é feito pela secretaria, no Compras.gov.br."
    pagina = site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")
    assert "Campo Compra de outro órgão" not in pagina
    historico = pagina[pagina.index('class="historico-no-fim"'):]          # as duas respostas, com quem respondeu
    assert "Compra de outro órgão: Não entrar" in historico and "Compra de outro órgão: Entrar na intenção 22/2027, de TRE-TRIBUNAL REGIONAL ELEITORAL/MG" in historico
    assert "Peça para entrar até 08/01/2027" in site.pagina("saude", "/compra", f"processo={compra}")
    assert andar(saude, compra, "estudo-tecnico", "enviou", "secretaria")["feito"] is True
    assert "recusado" in responder(saude, compra, "nao") and clica(site, compra, "nao")["statusCode"] == 400 and estudo(saude, compra) == [q]
    # o que a compra viu fica, mesmo depois de a intenção sair da cópia
    copiada.execute("UPDATE intencao_de_registro_de_precos SET vale = false, itens = NULL, codigos = '{}'")
    assert estudo(quem["central"], compra) == [q]


def test_sem_ninguem_o_envio_guarda_a_consulta_e_a_pagina_nao_pergunta(copiada, quem, site):  # noqa: F811
    saude, compra = quem["saude"], compra_de(quem["saude"], NINGUEM, "papel")
    escolher(saude, compra)
    escrever(saude, compra, "estudo_tecnico")
    pagina = site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")
    assert "Nenhum outro órgão está abrindo registro de preços deste item" in pagina and "responder_as_intencoes" not in pagina
    for _ in range(2):          # o envio repetido pela página grava uma vez, e a consulta vai na mesma transação dele
        assert andar(saude, compra, "estudo-tecnico", "enviou", "secretaria", envio="0123456789abcdef0123")["feito"] is True
    assert [copiada.execute(f"SELECT count(*) AS n FROM {t} WHERE processo_id = %s", (compra,)).fetchone()["n"] for t in ("andamento_da_compra", "consulta_as_intencoes")] == [1, 1]
    assert estudo(saude, compra)[0]["linhas"][1:] == [["Data da consulta", "02/01/2027."], ["Resultado", "Nenhum outro órgão estava abrindo registro de preços deste item no Compras.gov.br."]]


def confirma(site, quem, compra, forma, **mais):  # noqa: F811
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    vista = forma_da_compra.vista(lida)
    if mais.pop("perguntou", None):
        mais = {"lista_vista": frases.vista(lida["intencoes"]), **mais}
    return site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "confirmar_e_escrever", "forma_da_compra": forma, "tipo_da_compra": "compra_comum", "visto": vista, **mais})


@pytest.fixture
def por_confirmar(copiada, quem, monkeypatch):  # noqa: F811
    from contato import onde_parou
    monkeypatch.setattr(onde_parou, "falta_completar", lambda compra, s=None: [])
    compra = compra_de(quem["saude"], CANETA, "caneta")
    escolher(quem["saude"], compra)
    return compra


def test_antes_do_estudo_a_pergunta_vem_com_nao_entrar_marcado(por_confirmar, quem, site):  # noqa: F811
    pagina = site.pagina("saude", "/compra", f"processo={por_confirmar}")
    assert 'value="nao" checked' in pagina and "a entrega é só em outro estado" in pagina and "comprasnet.gov.br" not in pagina and "Abrir a consulta" not in pagina
    r = confirma(site, quem, por_confirmar, "licitacao", perguntou="1")
    assert r["statusCode"] == 400 and "Escolha se a secretaria entra" in r["body"] and das_intencoes(quem["saude"], por_confirmar)["gravada"] is False


@pytest.mark.parametrize("forma, mais", [("dispensa_por_valor", {}), ("fornecedor_unico", {"motivo_da_forma": "Só o fabricante vende a peça original."}), ("emergencia", {"motivo_da_forma": "A chuva derrubou o telhado da unidade."})])
def test_a_compra_sem_estudo_leva_a_resposta_na_justificativa(por_confirmar, quem, site, valor, forma, mais):  # noqa: F811
    valor(1000)          # a dispensa por valor só se escolhe com o total pesquisado
    r = confirma(site, quem, por_confirmar, forma, intencoes="nao", perguntou="1", **mais)
    assert r["statusCode"] == 303
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=por_confirmar)
    texto = frases.na_justificativa(lida["intencoes"])
    assert "em 02/01/2027" in texto and "ERO-MINISTÉRIO PÚBLICO DO ESTADO DE RONDONIA, intenção 32/2026" in texto and texto.endswith("Decisão da secretaria, em 02/01/2027: Não entrar.")
    assert texto in estudo_dispensado.justificativa(lida)


# ---------- uma secretaria não vê o que é da outra ----------

def test_outra_secretaria_nao_ve_nem_responde(copiada, quem, site):  # noqa: F811
    saude, obras, compra = quem["saude"], quem["obras"], compra_de(quem["saude"], IMPRESSORA)
    escolher(saude, compra)
    assert responder(saude, compra, "nao") == {"feito": True}
    que_nao_existe = responder(obras, 99999, "nao")["recusado"]
    assert responder(obras, compra, "entrar", "070014-2027-22")["recusado"] == que_nao_existe and certo("compra.ler", usuario_id=obras, processo_id=compra) is None
    r = site.abre("obras", "/documento", campos={"processo": str(compra), "tipo": "estudo_tecnico", "acao": "responder_as_intencoes", "intencoes": "entrar:070014-2027-22"})
    assert r["statusCode"] in (400, 404) and "TRIBUNAL" not in r["body"]
    import psycopg

    from contato import acesso_do_piloto
    with acesso_do_piloto.visao_do_usuario(copiada, obras) as v:          # o banco recusa sozinho
        assert v.execute("SELECT count(*) AS n FROM consulta_as_intencoes").fetchone()["n"] == 0
    with acesso_do_piloto.visao_do_usuario(copiada, saude) as v:
        assert v.execute("SELECT count(*) AS n FROM consulta_as_intencoes").fetchone()["n"] == 1
    for quem_diz in (obras, saude):          # nem em nome de outro
        with pytest.raises(psycopg.errors.InsufficientPrivilege), acesso_do_piloto.acao_do_usuario(copiada, obras) as a:
            a.execute("INSERT INTO consulta_as_intencoes (processo_id, codigos, copiada_em, achadas, usuario_id, gravada_em) VALUES (%s, '{}', now(), '[]', %s, 'x')", (compra, quem_diz))
    assert das_intencoes(saude, compra)["resposta"] == "nao"


def test_antes_da_migracao_a_compra_abre_sem_a_consulta(banco, quem, site):  # noqa: F811
    compra = compra_de(quem["saude"], NINGUEM, "papel")
    escolher(quem["saude"], compra)
    banco.execute("DROP TABLE consulta_as_intencoes, intencao_de_registro_de_precos")
    assert das_intencoes(quem["saude"], compra) is None and responder(quem["saude"], compra, "nao") == {"feito": False}
    escrever(quem["saude"], compra, "estudo_tecnico")
    for onde, consulta in (("/compra", f"processo={compra}"), ("/documento", f"processo={compra}&tipo=estudo_tecnico")):
        pagina = site.pagina("saude", onde, consulta)
        assert frases.SEM_A_CONSULTA in pagina and 'name="intencoes"' not in pagina
    assert andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")["feito"] is True
    assert andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")["feito"] is True
    assert frases.SEM_A_CONSULTA not in site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")          # depois do estudo ela não volta


def test_antes_da_migracao_o_relogio_nao_pede_nada_ao_governo(banco):  # noqa: F811
    banco.execute("DROP TABLE consulta_as_intencoes, intencao_de_registro_de_precos")
    governo = Governo()
    assert copia_das_intencoes.do_dia(copia_das_intencoes.Portal(governo, lambda s: None), lambda op, argumentos: compras_banco.executar(banco, op, argumentos), dt.date(2027, 1, 4), compras_leitor.Prazo(900)) is None
    assert governo.pedidos == []


def test_antes_da_migracao_a_confirmacao_segue_para_o_estudo(por_confirmar, quem, site, banco):  # noqa: F811
    banco.execute("DROP TABLE consulta_as_intencoes, intencao_de_registro_de_precos")
    assert frases.SEM_A_CONSULTA in site.pagina("saude", "/compra", f"processo={por_confirmar}")
    assert confirma(site, quem, por_confirmar, "licitacao")["statusCode"] == 303


# ---------- o prazo que terminou depois ----------

ACABOU = "O prazo para entrar terminou em 08/01/2027."


def no_dia_11(monkeypatch):
    from contato import tela_da_compra
    depois = dt.datetime(2027, 1, 11, 9, 0, tzinfo=db.FUSO)
    monkeypatch.setattr(intencoes_de_registro, "_agora", lambda: depois)
    monkeypatch.setattr(tela_da_compra, "agora", lambda: depois)


@pytest.mark.parametrize("enviado_antes", [False, True])
def test_quem_respondeu_entrar_le_que_o_prazo_terminou_e_o_estudo_enviado_nao_muda(copiada, quem, site, monkeypatch, enviado_antes):  # noqa: F811
    saude, compra = quem["saude"], compra_de(quem["saude"], IMPRESSORA)
    escolher(saude, compra)
    escrever(saude, compra, "estudo_tecnico")
    assert responder(saude, compra, "entrar", "070014-2027-22") == {"feito": True}
    (antes,) = estudo(saude, compra)
    assert "Aceita pedido para entrar até 08/01/2027." in antes["linhas"][2][1]
    if enviado_antes:
        assert andar(saude, compra, "estudo-tecnico", "enviou", "secretaria")["feito"] is True
        copiada.execute("UPDATE andamento_da_compra SET feito_em = '2027-01-05T10:00:00-03:00' WHERE processo_id = %s", (compra,))
    no_dia_11(monkeypatch)
    if enviado_antes:          # o que alguém lê para aprovar não muda com o dia
        assert estudo(quem["central"], compra) == [antes]
        return
    (q,) = estudo(saude, compra)
    assert ACABOU in q["linhas"][2][1] and "Aceita pedido" not in q["linhas"][2][1] and q["linhas"][-1] == antes["linhas"][-1]
    for onde, consulta in (("/documento", f"processo={compra}&tipo=estudo_tecnico"), ("/compra", f"processo={compra}")):
        pagina = site.pagina("saude", onde, consulta)
        assert ACABOU in pagina and "até 08/01/2027" not in pagina and "entrar na compra de" in pagina


def test_entrar_na_que_venceu_com_a_pagina_aberta_diz_o_prazo_e_nao_grava(por_confirmar, quem, site, monkeypatch):  # noqa: F811
    saude, compra = quem["saude"], compra_de(quem["saude"], IMPRESSORA)
    escolher(saude, compra)
    no_dia_11(monkeypatch)
    r = confirma(site, quem, compra, "licitacao", intencoes="entrar:070014-2027-22", perguntou="1")
    lida = certo("compra.ler", usuario_id=saude, processo_id=compra)
    assert r["statusCode"] == 400 and ACABOU in r["body"] and lida["intencoes"]["gravada"] is False and "estudo_tecnico" not in lida["documentos"]
    assert confirma(site, quem, compra, "licitacao")["statusCode"] == 303          # sem a pergunta, a compra segue
    # o mesmo clique na página do estudo, com a resposta anterior guardada
    outra = com_estudo(saude, IMPRESSORA)
    r = clica(site, outra, "entrar:070014-2027-22")
    assert r["statusCode"] == 400 and ACABOU in r["body"] and das_intencoes(saude, outra)["gravada"] is False


# ---------- os seis defeitos da conferência de 02/01/2027, cada um com o exemplo dela ----------

def do_estudo(site, compra):  # noqa: F811
    return site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")


@pytest.mark.parametrize("falha", [(503, b""), (404, b""), (200, b'{"resultado": [], "totalRegistros": 0, "totalPaginas": 0}')])
def test_defeito_1_a_que_mudou_e_nao_pode_ser_lida_continua_na_pagina_com_a_data_dela(no_dia_seguinte, quem, site, falha):  # noqa: F811
    """A impressora do TRE mudou de valor, e a leitura dos itens falhou: a página passou a dizer que ninguém comprava."""
    r = no_dia_seguinte(4, copia=Governo(na_lista(valorEstimado=1.0), quebra={(copia_das_intencoes.ITENS, TRE): falha}))
    assert r["completo"] and r["lidas"] == 3 and r["sem_leitura"][0].startswith(TRE)
    compra = com_estudo(quem["saude"], IMPRESSORA)
    pagina = do_estudo(site, compra)
    assert "TRE-TRIBUNAL REGIONAL ELEITORAL/MG" in pagina and "Os itens são de 02/01/2027." in pagina and SEM_NINGUEM not in pagina
    assert andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")["feito"] is True
    (q,) = estudo(quem["saude"], compra)
    assert any("Os itens são de 02/01/2027." in linha for _, linha in q["linhas"]) and "Nenhum outro órgão" not in str(q)
    # no dia seguinte ela é tentada de novo
    assert no_dia_seguinte(5, copia=Governo())["lidas"] == 4


@pytest.mark.parametrize("falha", [(404, b""), (200, b'{"resultado": [], "totalRegistros": 0, "totalPaginas": 0}')])
def test_defeito_2_a_que_nunca_foi_lida_e_contada_na_pagina_e_lida_no_dia_seguinte(no_dia, quem, site, monkeypatch, falha):  # noqa: F811
    r = copiar(no_dia, Governo(quebra={(copia_das_intencoes.ITENS, TRE): falha}))
    copiada_em(no_dia, SABADO)
    assert r["completo"] and r["lidas"] == 3
    compra = com_estudo(quem["saude"], IMPRESSORA)
    pagina = do_estudo(site, compra)
    dito = "O sistema não achou compra de outro órgão deste item entre as que conseguiu ler. Uma compra de outro órgão ficou sem leitura, e pode ter este item."
    assert dito in pagina and SEM_NINGUEM not in pagina
    (q,) = estudo(quem["saude"], compra)
    assert ["Resultado", dito] in q["linhas"]
    r = copiar(no_dia, Governo(), hoje=dt.date(2027, 1, 4))
    assert r["lidas"] == 4 and [a["qual"] for a in das_intencoes(quem["saude"], compra)["achadas"]] == [TRE]


def test_defeito_3_a_quantidade_que_mudou_sem_mudar_titulo_nem_valor_chega_a_pagina(no_dia_seguinte, quem, site):  # noqa: F811
    """A caneta de uso médico da unidade 155903, que está sem valor na lista, passou de 150 para 5."""
    compra = com_estudo(quem["saude"], CANETA_MEDICA, "caneta")
    assert "Caneta Uso Médico, 150 unidades" in do_estudo(site, compra)
    no_dia_seguinte(4, copia=Governo(trocas=com_quantidade(CANETA_DO_HOSPITAL, 5.0)))
    pagina = do_estudo(site, compra)
    assert "Caneta Uso Médico, 5 unidades" in pagina and "150 unidades" not in pagina


def test_defeito_4a_a_compra_que_surgiu_depois_aparece_e_pede_a_resposta(no_dia, no_dia_seguinte, quem, site):  # noqa: F811
    """Confirmada no dia 2 sem ninguém. No dia 6 a cópia trouxe o TRE."""
    no_dia_seguinte(2, 12)
    no_dia.execute("DELETE FROM intencao_de_registro_de_precos WHERE unidade = '070014'")
    compra = com_estudo(quem["saude"], IMPRESSORA)
    assert responder(quem["saude"], compra) == {"feito": True} and SEM_NINGUEM in do_estudo(site, compra)
    no_dia_seguinte(6, copia=Governo())
    pagina = do_estudo(site, compra)
    assert "Mudou depois da última consulta:" in pagina and "TRE-TRIBUNAL REGIONAL ELEITORAL/MG, intenção 22/2027: também compra este item." in pagina and SEM_NINGUEM not in pagina
    assert clica(site, compra, f"entrar:{TRE}")["statusCode"] == 303
    pagina = do_estudo(site, compra)
    assert "Mudou depois" not in pagina and "entrar na compra de TRE-TRIBUNAL" in pagina


def test_defeito_4b_a_que_saiu_da_lista_nao_aceita_entrar(no_dia_seguinte, quem, site):  # noqa: F811
    compra = com_estudo(quem["saude"], IMPRESSORA)
    assert responder(quem["saude"], compra, "nao") == {"feito": True}
    velha = do_estudo(site, compra)
    no_dia_seguinte(4, copia=Governo([x for x in GRAVADO["lista"] if x["uasgGerenciadora"] != "070014"]))
    r = clica(site, compra, f"entrar:{TRE}", velha)
    assert r["statusCode"] == 400 and intencoes_de_registro.FORA_DO_PRAZO in r["body"]
    pagina = do_estudo(site, compra)
    assert "saiu da lista do Compras.gov.br." in pagina and "A resposta era: Não entrar." in pagina and "até 08/01/2027" not in pagina and f'value="entrar:{TRE}"' not in pagina


@pytest.mark.parametrize("fim, dia, aceita", [("2027-01-05", 6, False), ("2027-01-20", 11, True)])
def test_defeito_4c_e_4d_o_prazo_que_mudou_vale_o_de_agora(no_dia_seguinte, quem, site, fim, dia, aceita):  # noqa: F811
    compra = com_estudo(quem["saude"], IMPRESSORA)
    assert responder(quem["saude"], compra, "nao") == {"feito": True}
    no_dia_seguinte(4, copia=Governo(na_lista(dataConclusaoEstimada=fim)))
    novo = f"{fim[8:]}/01/2027"
    pagina = do_estudo(site, compra)
    assert f"o prazo para entrar passou de 08/01/2027 para {novo}." in pagina and "Responda de novo." in pagina
    no_dia_seguinte(dia)
    r = clica(site, compra, f"entrar:{TRE}", pagina)
    if aceita:
        assert r["statusCode"] == 303 and f"Peça para entrar até {novo}" in do_estudo(site, compra)
    else:
        assert r["statusCode"] == 400 and f"O prazo para entrar terminou em {novo}." in r["body"]


def test_defeito_4_a_quantidade_que_mudou_pede_a_resposta_de_novo_e_o_estudo_enviado_nao_muda(no_dia_seguinte, quem, site):  # noqa: F811
    saude, compra, enviada = quem["saude"], com_estudo(quem["saude"], IMPRESSORA), com_estudo(quem["saude"], IMPRESSORA)
    for c in (compra, enviada):
        assert responder(saude, c, "entrar", TRE) == {"feito": True}
    assert andar(saude, enviada, "estudo-tecnico", "enviou", "secretaria")["feito"] is True
    antes = estudo(saude, enviada)
    no_dia_seguinte(4, copia=Governo(trocas=com_quantidade(TRE, 5.0)))
    assert "a quantidade de Impressora Laser passou de 658 para 307." in do_estudo(site, compra) and estudo(saude, enviada) == antes and "Mudou depois" not in do_estudo(site, enviada)
    # quem envia sem responder de novo: o documento diz que falta a resposta, e qual era a de antes
    assert andar(saude, compra, "estudo-tecnico", "enviou", "secretaria")["feito"] is True
    (q,) = estudo(saude, compra)
    assert q["linhas"][-1][1] == "A secretaria ainda não respondeu se entra. A lista mudou depois da resposta de 02/01/2027, que era: Entrar na intenção 22/2027, de TRE-TRIBUNAL REGIONAL ELEITORAL/MG."


def test_quem_ja_entrou_numa_que_venceu_pode_manter_a_resposta_quando_surge_outra(copiada, no_dia_seguinte, quem, site):  # noqa: F811
    saude, compra = quem["saude"], com_estudo(quem["saude"], IMPRESSORA)
    assert responder(saude, compra, "entrar", TRE) == {"feito": True}
    outra = {(copia_das_intencoes.ITENS, "158137-2027-351"): [{**GRAVADO["itens"][TRE][0], "quantidadeTotal": 7.0}]}
    no_dia_seguinte(11, copia=Governo([x for x in GRAVADO["lista"] if x["uasgGerenciadora"] != "070014"], trocas=outra))
    pagina = do_estudo(site, compra)
    assert "INST.FED.DE EDUC.,CIENC.E TEC.DO SUL DE MG, intenção 351/2027: também compra este item." in pagina and "Manter a entrada nesta" in pagina
    assert clica(site, compra, f"entrar:{TRE}")["statusCode"] == 303 and das_intencoes(saude, compra)["qual"] == TRE and "Mudou depois" not in do_estudo(site, compra)


def test_defeito_5_o_documento_traz_a_data_da_resposta_e_a_da_copia(no_dia_seguinte, quem, site, valor):  # noqa: F811
    """Cópia de sexta, 08/01. Compra aberta e respondida no sábado, 09/01."""
    lista = na_lista("925040", dataConclusaoEstimada="2027-01-20")
    no_dia_seguinte(8, copia=Governo(lista))
    no_dia_seguinte(9)
    estudada = com_estudo(quem["saude"], CANETA, "caneta")
    assert responder(quem["saude"], estudada, "nao") == {"feito": True}
    (q,) = estudo(quem["saude"], estudada)
    assert q["linhas"][0][0] == "Data da cópia dos dados" and q["linhas"][0][1].startswith("08/01/2027. ") and q["linhas"][1] == ["Data da resposta", "09/01/2027."]
    texto = frases.na_justificativa(das_intencoes(quem["saude"], estudada))
    assert "A secretaria consultou as intenções de registro de preços em 09/01/2027" in texto and "na cópia de 08/01/2027." in texto and "falhado" not in texto
    # com a cópia parada, o aviso de que a mais nova falhou continua depois da resposta
    no_dia_seguinte(13)
    parada = com_estudo(quem["saude"], CANETA, "caneta")
    assert responder(quem["saude"], parada, "nao") == {"feito": True}
    dito = "08/01/2027, a última que deu certo. A mais nova tinha falhado."
    assert estudo(quem["saude"], parada)[0]["linhas"][0][1].startswith(dito) and f"na cópia de {dito}" in frases.na_justificativa(das_intencoes(quem["saude"], parada))


@pytest.mark.parametrize("codigo, tem", [(NINGUEM, False), (IMPRESSORA, True)])
def test_defeito_6_o_item_sem_codigo_e_dito_na_tela_e_nos_documentos(copiada, quem, site, codigo, tem):  # noqa: F811
    """Papel, com código, e cadeira de rodas infantil, sem código."""
    itens = [{"tipo": "material", "codigo": codigo, "quantidade": "2", "texto": "papel", "unidade": "unidade", "escolha": {"por": "pessoa", "para": "papel"}},
             {"tipo": None, "codigo": None, "quantidade": "1", "texto": "cadeira de rodas infantil", "unidade": "unidade"}]
    compra = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=itens)["id"]
    escolher(quem["saude"], compra)
    dito = "O item cadeira de rodas infantil não tem código no Catálogo Federal, e por isso ficou sem procura."
    assert dito in site.pagina("saude", "/compra", f"processo={compra}")          # antes do estudo
    escrever(quem["saude"], compra, "estudo_tecnico")
    assert dito in do_estudo(site, compra) and ["Sem código para procurar", dito] in estudo(quem["saude"], compra)[0]["linhas"]
    assert responder(quem["saude"], compra, "nao" if tem else None) == {"feito": True}
    n = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["intencoes"]
    texto = frases.na_justificativa(n if tem else {**n, "gravada": True, "gravada_em": SABADO.isoformat()})
    assert dito in texto and (tem or "dos itens com código no Compras.gov.br." in texto)


def test_nao_entrar_numa_pagina_velha_nao_grava_o_orgao_que_a_pessoa_nao_viu(no_dia_seguinte, quem, site):  # noqa: F811
    compra = com_estudo(quem["saude"], IMPRESSORA)
    velha = do_estudo(site, compra)
    outra = {(copia_das_intencoes.ITENS, "158137-2027-351"): GRAVADO["itens"][TRE][:1]}
    no_dia_seguinte(4, copia=Governo(trocas=outra))
    r = clica(site, compra, "nao", velha)
    assert r["statusCode"] == 400 and intencoes_de_registro.A_LISTA_MUDOU in r["body"] and das_intencoes(quem["saude"], compra)["respostas"] == []
    assert clica(site, compra, "nao")["statusCode"] == 303
