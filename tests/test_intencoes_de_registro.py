"""Quem está abrindo registro de preços do mesmo item, e a resposta da secretaria (contato/intencoes_de_registro.py e contato/copia_das_intencoes.py, Decisão 424).

tests/fixtures/intencoes_de_registro_2027_01_02.json guarda quatro intenções de verdade, lidas dos dados abertos do Compras.gov.br em 02/01/2027. Só os campos usados ficaram."""
import datetime as dt
import json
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
    """A API de dados abertos, com as respostas gravadas. `quebra` diz o que cada rota responde no lugar."""
    def __init__(self, lista=None, quebra=None):
        self.lista, self.quebra, self.pedidos = GRAVADO["lista"] if lista is None else lista, quebra or {}, []

    def __call__(self, endereco):
        u = urllib.parse.urlsplit(endereco)
        rota, q = u.path.rsplit("/", 1)[-1], dict(urllib.parse.parse_qsl(u.query))
        qual = "-".join(q.get(k, "") for k in ("uasgGerenciadora", "anoIrp", "sequencialIrp"))
        self.pedidos.append((rota, qual))
        if (r := self.quebra.get((rota, qual)) or self.quebra.get(rota)) is not None:
            if isinstance(r, Exception):
                raise r
            return r
        linhas = self.lista if rota == copia_das_intencoes.LISTA else GRAVADO["itens" if rota == copia_das_intencoes.ITENS else "lugares"][qual]
        return 200, json.dumps({"resultado": linhas, "totalRegistros": len(linhas), "totalPaginas": 1}).encode()


def copiar(con, governo=None, prazo=None):
    def pedir(op, argumentos):
        return json.loads(json.dumps(compras_banco.executar(con, op, json.loads(json.dumps(argumentos)))))
    return copia_das_intencoes.ler_e_gravar(copia_das_intencoes.Portal(governo or Governo(), lambda s: None), pedir, dt.date(2027, 1, 2), prazo or compras_leitor.Prazo(10 ** 9))


@pytest.fixture
def no_dia(banco, monkeypatch):  # noqa: F811
    """A cópia e a página no sábado em que os dados foram gravados. O relógio do banco é o de verdade, e por isso a hora da cópia é escrita."""
    monkeypatch.setattr(intencoes_de_registro, "_agora", lambda: SABADO)
    from contato import tela_da_compra
    monkeypatch.setattr(tela_da_compra, "agora", lambda: SABADO)
    return banco


@pytest.fixture
def copiada(no_dia):
    r = copiar(no_dia)
    assert (r["completo"], r["lidas"], r["na_lista"]) == (True, 4, 4)
    no_dia.execute("UPDATE identidade_do_banco_e_ponto_de_parada_de_cada_fonte SET valor = %s WHERE chave = %s", (SABADO.isoformat(), intencoes_de_registro.CHAVE_DA_COPIA))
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
    return certo("intencoes.responder", usuario_id=usuario, processo_id=compra, **({"resposta": resposta} if resposta else {}), **({"qual": qual} if qual else {}))


# ---------- a cópia ----------

def test_a_segunda_copia_so_le_os_itens_da_intencao_que_mudou(copiada):
    outra = [{**x, "valorEstimado": 1.0} if x["uasgGerenciadora"] == "070014" else x for x in GRAVADO["lista"]]
    governo = Governo(outra)
    assert copiar(copiada, governo)["lidas"] == 1 and [q for _, q in governo.pedidos] == ["--", "070014-2027-22", "070014-2027-22"]
    # a que saiu da lista do governo deixa de valer
    assert copiar(copiada, Governo([x for x in outra if x["uasgGerenciadora"] != "070014"]))["sairam"] == 1
    assert copiada.execute("SELECT count(*) AS n FROM intencao_de_registro_de_precos WHERE vale").fetchone()["n"] == 3


def test_a_copia_que_falhou_no_meio_continua_depois_e_a_data_nao_anda(no_dia):
    quebrado = Governo(quebra={(copia_das_intencoes.ITENS, "925040-2026-32"): (500, b"")})
    r = copiar(no_dia, quebrado)
    assert not r["completo"] and r["pendentes"][0].startswith("925040-2026-32") and intencoes_de_registro.estado(no_dia)["copiada_em"] is None
    governo = Governo()
    assert copiar(no_dia, governo)["completo"] and intencoes_de_registro.estado(no_dia)["copiada_em"]
    assert {q for _, q in governo.pedidos} == {"--", "925040-2026-32"}          # só a que faltava


def test_a_intencao_que_o_governo_nao_devolve_nao_segura_a_data_das_outras(no_dia):
    r = copiar(no_dia, Governo(quebra={(copia_das_intencoes.ITENS, "925040-2026-32"): (404, b"")}))
    assert r["completo"] and r["ilegiveis"][0].startswith("925040-2026-32") and intencoes_de_registro.estado(no_dia)["copiada_em"]


def test_quando_a_api_muda_de_formato_a_data_nao_anda(no_dia, monkeypatch):
    monkeypatch.setitem(GRAVADO, "itens", {k: [{"outro": 1}] for k in GRAVADO["itens"]})
    r = copiar(no_dia)
    assert not r["completo"] and len(r["ilegiveis"]) == 3 and intencoes_de_registro.estado(no_dia)["copiada_em"] is None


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
    assert estudo(saude, compra) == []
    pagina = site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")
    assert "Outro órgão está comprando o mesmo item" in pagina and "TRE-TRIBUNAL REGIONAL ELEITORAL/MG" in pagina and "Dá para pedir para entrar até 08/01/2027" in pagina and 'value="entrar:070014-2027-22"' in pagina
    clica = lambda resposta: site.abre("saude", "/documento", campos={"processo": str(compra), "tipo": "estudo_tecnico", "acao": "responder_as_intencoes", "intencoes": resposta})
    assert clica("nao")["statusCode"] == 303 and estudo(saude, compra)[0]["linhas"][-1] == ["Decisão da secretaria", "Não entrar, em 02/01/2027."]
    assert clica("entrar:070014-2027-22")["statusCode"] == 303
    (q,) = estudo(saude, compra)
    assert q["linhas"][0][1].startswith("02/01/2027") and q["linhas"][1][0] == "TRE-TRIBUNAL REGIONAL ELEITORAL/MG, intenção 22/2027"
    assert q["linhas"][-1][1] == "Entrar na intenção 22/2027, de TRE-TRIBUNAL REGIONAL ELEITORAL/MG, em 02/01/2027."
    assert "Peça para entrar até 08/01/2027" in site.pagina("saude", "/compra", f"processo={compra}")
    assert andar(saude, compra, "estudo-tecnico", "enviou", "secretaria")["feito"] is True
    assert "recusado" in responder(saude, compra, "nao") and clica("nao")["statusCode"] == 400 and estudo(saude, compra) == [q]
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
    assert estudo(saude, compra)[0]["linhas"][-1] == ["Resultado", "Nenhum outro órgão estava abrindo registro de preços dos itens desta compra."]


def confirma(site, quem, compra, forma, **mais):  # noqa: F811
    vista = forma_da_compra.vista(certo("compra.ler", usuario_id=quem["saude"], processo_id=compra))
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
    assert "em 02/01/2027" in texto and "ERO-MINISTÉRIO PÚBLICO DO ESTADO DE RONDONIA, intenção 32/2026" in texto and texto.endswith("Decisão da secretaria: não entrar, em 02/01/2027.")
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
    assert "Aceita pedido para entrar até 08/01/2027." in antes["linhas"][1][1]
    if enviado_antes:
        assert andar(saude, compra, "estudo-tecnico", "enviou", "secretaria")["feito"] is True
        copiada.execute("UPDATE andamento_da_compra SET feito_em = '2027-01-05T10:00:00-03:00' WHERE processo_id = %s", (compra,))
    no_dia_11(monkeypatch)
    if enviado_antes:          # o que alguém lê para aprovar não muda com o dia
        assert estudo(quem["central"], compra) == [antes]
        return
    (q,) = estudo(saude, compra)
    assert ACABOU in q["linhas"][1][1] and "Aceita pedido" not in q["linhas"][1][1] and q["linhas"][-1] == antes["linhas"][-1]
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
    outra = compra_de(saude, IMPRESSORA)
    escolher(saude, outra)
    escrever(saude, outra, "estudo_tecnico")
    clica = lambda: site.abre("saude", "/documento", campos={"processo": str(outra), "tipo": "estudo_tecnico", "acao": "responder_as_intencoes", "intencoes": "entrar:070014-2027-22"})
    r = clica()
    assert r["statusCode"] == 400 and ACABOU in r["body"] and das_intencoes(saude, outra)["gravada"] is False
