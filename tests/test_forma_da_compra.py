"""A forma da compra (contato/forma_da_compra.py): o sistema sugere pelo valor, o servidor muda em qualquer etapa, e a compra segue pelas etapas que a forma pede (migração 0075)."""
import html
from decimal import Decimal
from unittest import mock

import pytest

from contato import (
    acesso_do_piloto,
    complemento_do_pedido,
    compra_em_andamento,
    db,
    estudo_dispensado,
    etapas_da_compra,
    forma_da_compra,
    pesquisa_de_precos,
    regras_do_edital,
)
from tests.test_compra_em_andamento import (  # noqa: F401
    abrir,
    andar,
    ate,
    banco,
    certo,
    chamar,
    com_precos,
    escolher,
    escrever,
    nomear,
    papel,
    piloto,
    ponto,
    quem,
)
from tests.test_papel_so_sai_completo import responde as completa_o_pedido
from tests.test_requisicao_e_liberacoes import documento, liberar
from tests.test_tela_da_compra import site  # noqa: F401

LIMITE = forma_da_compra.limite({})[0]
DO_PEDIDO = "A secretaria precisa de cadeiras para levar o paciente da cama ao banho."
PORQUE = "É a mesma cadeira que a unidade já usa, e só a quantidade muda."
MOTIVO = "Só o fabricante vende a peça original, com carta de exclusividade."
DIRETAS = {"dispensa_por_valor": None, "fornecedor_unico": MOTIVO, "emergencia": "A chuva derrubou o telhado da unidade."}
ATA = "Ata 12/2026, da Secretaria de Administração"


def mudar(usuario, compra, forma, motivo=None, **mais):
    return certo("compra.mudar_a_forma", usuario_id=usuario, processo_id=compra, forma=forma, **({"motivo": motivo} if motivo else {}), **mais)


def ler(usuario, compra):
    return certo("compra.ler", usuario_id=usuario, processo_id=compra)


CON = {}


@pytest.fixture(autouse=True)
def _banco_do_teste(request):
    if "banco" in request.fixturenames:
        CON["banco"] = request.getfixturevalue("banco")


def confirma_o_motivo(usuario, compra):
    """O que a pessoa faz na página Complete o pedido."""
    with acesso_do_piloto.acao_do_usuario(CON["banco"], usuario) as a:
        complemento_do_pedido._gravar(a, usuario, compra, "motivo", None, {"motivo": DO_PEDIDO, "data": "2099-12-31", "prioridade": "alta", "vinculo": ""}, [], "da pessoa", confirmado=True)


def responde(quem, compra, acao="aprovou", pessoa="central", por="compras", **mais):  # noqa: F811
    """Quem aprova o estudo responde à justificativa que está na tela dele."""
    if acao == "aprovou":
        mais.setdefault("visto", estudo_dispensado.vista(ler(quem[pessoa], compra)))
    return andar(quem[pessoa], compra, "estudo-tecnico", acao, por, **mais)


def sem_estudo(quem, forma="dispensa_por_valor", motivo=None, porque=True):  # noqa: F811
    """Uma compra direta sem estudo, na etapa dos preços."""
    compra = abrir(quem["saude"], forma=None)
    mudar(quem["saude"], compra, forma, motivo)
    confirma_o_motivo(quem["saude"], compra)
    escolher(quem["saude"], compra)
    if onde(quem["saude"], compra)[1] == "justificar":
        assert certo("compra.justificar", usuario_id=quem["saude"], processo_id=compra, porque=PORQUE)["feito"] is True
    if forma != "emergencia":          # na emergência não há o que aprovar, e ela já está nos preços
        with mock.patch.object(pesquisa_de_precos, "resumo", lambda *_: precos(220)):          # sem o valor ninguém aprova a dispensa
            assert responde(quem, compra)["feito"] is True
    assert onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir")
    return compra


def onde(usuario, compra):
    s = ponto(usuario, compra)
    return s["etapa"], s["momento"]


def de_antes(compra):
    """A compra em que o sistema aplicou a forma sozinho, como fazia até 02/01/2027: ela está gravada como sugestão, e ninguém a escolheu."""
    CON["banco"].execute("UPDATE campo_da_compra SET campo = %s WHERE processo_id = %s AND campo = 'forma_da_compra'", (forma_da_compra.DO_SISTEMA, compra))


def precos(total, *, provisorio=False, falta=None, em="2026-01-01T00:00:00-03:00"):
    total = None if total is None else Decimal(str(total))
    return {"total": total or Decimal("0.00"), "itens": [{"item_id": 1, "unitario": total, "total": total, "precos": 3, "falta": falta, "provisorio": provisorio, "em": em, "justificativa": ""}]}


@pytest.fixture
def valor(monkeypatch):
    """O valor que a pesquisa deu, sem esperar por ela."""
    def vale(total, **como):
        monkeypatch.setattr(pesquisa_de_precos, "resumo", lambda *_: precos(total, **como))
    return vale


# ---- a sugestão, pela conta

def test_a_sugestao_sai_do_valor_e_o_valor_igual_ao_limite_ja_e_licitacao():
    um_centavo = Decimal("0.01")
    for inciso_i, teto in ((False, Decimal("68817.19")), (True, Decimal("137634.36"))):
        diz = lambda valor: forma_da_compra.sugestao({"precos": precos(valor), "inciso_i": inciso_i}, 2027)[0]  # noqa: B023, E731
        assert diz(teto - um_centavo) == "dispensa_por_valor" and diz(teto) == diz(teto + um_centavo) == "licitacao"
        valor, ato, inciso = forma_da_compra.limite({"inciso_i": inciso_i}, 2027)
        assert (valor, inciso) == (teto, "I" if inciso_i else "II") and "10.379" in ato
    assert forma_da_compra.limite({}, 2027)[0] == Decimal(str(regras_do_edital.valor_do_art_75_ii(2027)[0]))


def test_obra_engenharia_e_conserto_de_veiculo_usam_o_inciso_i_e_o_resto_o_ii():
    servico = lambda codigo, descricao, grupo: {"tipo": "servico", "codigo": codigo, "texto": "", "descricao": descricao, "grupo": grupo}  # noqa: E731
    solto = lambda texto, tipo=None: {"tipo": tipo, "codigo": None, "texto": texto, "descricao": None, "grupo": None}  # noqa: E731
    conserta, obras = "SERVIÇOS DE MANUTENÇÃO E REPARO DE PRODUTOS FABRICADOS DE METAL,MAQUINARIA E EQUIPAMENTOS", "TIPOS ESPECIAIS DE SERVIÇOS DE CONSTRUÇÃO"
    do_i = [servico(1627, "MANUTENCAO / REFORMA PREDIAL", obras), servico(22225, "SERVICO ENGENHARIA", "SERVIÇOS DE ENGENHARIA"), servico(3565, "MANUTENCAO DE VEICULOS LEVES / PESADOS", conserta),
            servico(13560, "TROCA DE OLEO DE VEICULO AUTOMOTIVO", "SERVIÇOS DE REPARO DE OUTROS BENS"), servico(12599, "MANUTENCAO E REPARO EM SISTEMA MECANICO DE MOTOCICLETA", conserta),
            solto("Reforma da escola municipal"), solto("manutenção das ambulâncias", "servico"), solto("Serviço de engenharia para laudo")]
    do_ii = [servico(10170, "RECAUCHUTAGEM / RECAPAGEM / MONTAGEM PNEUS", obras), servico(14265, "COLETA DE LIXO", "SERVIÇOS GERAIS DE CONSTRUÇÃO DOS EDIFÍCIOS"),
             servico(20303, "MANUTENCAO MAQUINA LAVAR - VEICULO AUTOMOTIVO", conserta), servico(4022, "LOCACAO DE VEICULOS - PESADOS", "SERVIÇOS DE LEASING"), servico(24000, "MANUTENCAO DE IMPRESSORA", conserta),
             solto("limpeza com mão de obra dedicada", "servico"), solto("cadeira de rodas"), solto("tinta para a reforma da escola"), solto("peça para manutenção de veículo", "material")]
    assert [i for i in do_i if not forma_da_compra.do_inciso_i([i])] == [] and [i for i in do_ii if forma_da_compra.do_inciso_i([i])] == []
    do_i += [solto(t) for t in ("Manutenção preventiva e corretiva da frota de veículos", "Contratação de empresa especializada em manutenção de veículos, com peças", "Troca de óleo dos caminhões", "Funilaria e pintura de viaturas",
                                "Contratação de empresa de engenharia para reforma da escola municipal")]
    do_ii += [solto(t) for t in ("Peças para manutenção dos veículos da frota", "Óleo lubrificante para a manutenção dos veículos", "Filtro para troca de óleo de caminhão", "Tinta automotiva para pintura de viaturas",
                                 "Ferramentas para conserto de carros", "Kit de reparo para ônibus", "Curso de manutenção de motocicletas", "Contratação de empresa de engenharia para fornecer cadeiras", "Construção de casas de passarinho")]
    assert [i["texto"] for i in do_i if not forma_da_compra.do_inciso_i([i])] == [] and [i["texto"] for i in do_ii if forma_da_compra.do_inciso_i([i])] == []
    assert forma_da_compra.do_inciso_i(do_i) and not forma_da_compra.do_inciso_i([*do_i, do_ii[0]]) and not forma_da_compra.do_inciso_i([])


def test_a_reforma_acima_do_inciso_ii_e_abaixo_do_i_segue_como_dispensa_com_o_inciso_certo_no_papel(quem, valor):  # noqa: F811
    valor(LIMITE + 1)
    r = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "1", "texto": "Reforma da unidade de saúde", "unidade": "serviço"}])["id"]
    comum = abrir(quem["saude"], forma=None)
    certo("compra.anotar_a_obra", usuario_id=quem["saude"], processo_id=r, campos={"valor_da_planilha": str(LIMITE + 1)})          # na obra, o valor é o da planilha da engenharia
    da_reforma, da_comum = (forma_da_compra.da_compra(ler(quem["saude"], c)) for c in (r, comum))
    assert (da_reforma["forma"], da_comum["forma"]) == ("dispensa_por_valor", "licitacao") and "obra, serviço de engenharia e manutenção de veículo" in da_reforma["porque"]
    assert "artigo 75, I)" in forma_da_compra.razao(ler(quem["saude"], r)) and "R$ 137.634,36" in forma_da_compra.razao(ler(quem["saude"], r), 2027)
    assert "recusado" in mudar(quem["saude"], comum, "dispensa_por_valor")
    valor(LIMITE - 1)
    mudar(quem["saude"], comum, "dispensa_por_valor")
    assert "artigo 75, II)" in forma_da_compra.razao(ler(quem["saude"], comum))


def test_sem_o_preco_firme_de_todos_os_itens_nao_ha_sugestao():
    dois = {"total": Decimal("100.00"), "itens": [*precos(100)["itens"], *precos(None, falta="sem_preco")["itens"]]}
    for incerto in (None, {"total": Decimal("0.00"), "itens": []}, dois, precos(100, provisorio=True), precos(100, falta="medida")):
        assert forma_da_compra.sugestao({"precos": incerto}) is None
    assert forma_da_compra.sugestao({"precos": precos(100, falta="justificativa")})[0] == "dispensa_por_valor"      # tem preço, e só falta dizer por que são poucos


# ---- a justificativa é aprovada antes, na etapa do estudo

def test_a_justificativa_da_compra_pequena_so_vai_a_quem_aprova_com_a_forma_confirmada_e_so_o_sim_dele_leva_aos_precos(quem, valor):  # noqa: F811
    """O sistema só sugere. Nada vai sozinho para quem aprova: a pessoa confirma a forma antes (Ramon, 02/01/2027)."""
    compra = abrir(quem["saude"], forma=None)
    confirma_o_motivo(quem["saude"], compra)
    escolher(quem["saude"], compra)
    seguir = lambda pessoa="saude": certo("compra.seguir_a_sugestao", usuario_id=quem[pessoa], processo_id=compra)["andou"]  # noqa: E731
    for total, como, sugere in ((LIMITE, {}, "licitacao"), (None, {"falta": "sem_preco"}, None), (100, {"provisorio": True}, None), (LIMITE - 1, {}, "dispensa_por_valor")):
        valor(total, **como)
        assert not seguir() and not seguir("central") and onde(quem["saude"], compra) == ("estudo-tecnico", "escrever")
        lida = ler(quem["saude"], compra)
        assert (forma_da_compra.sugestao(lida) or (None,))[0] == sugere and lida["forma"] == {} and lida["movimentos"] == []
    assert mudar(quem["saude"], compra, "dispensa_por_valor")["mudou"] is True and not seguir()          # a pessoa confirma o que o sistema sugeriu
    lida = ler(quem["saude"], compra)
    assert lida["forma"]["escolha"]["valor"] == "dispensa_por_valor" and lida["movimentos"] == []
    # o item não está no catálogo e não há compra parecida: o sistema não tem o que dizer, e a secretaria escreve
    assert (ponto(quem["saude"], compra)["momento"], ponto(quem["saude"], compra)["vez"]) == ("justificar", "secretaria") and "[FALTA: por que" in estudo_dispensado.justificativa(ler(quem["saude"], compra))
    assert "Escreva" in certo("compra.justificar", usuario_id=quem["saude"], processo_id=compra, porque="porque sim")["recusado"]
    assert "outro setor" in certo("compra.justificar", usuario_id=quem["central"], processo_id=compra, porque=PORQUE)["recusado"]
    assert [certo("compra.justificar", usuario_id=quem["saude"], processo_id=compra, porque=PORQUE)["feito"] for _ in range(2)] == [True, False]
    s = ponto(quem["central"], compra)
    assert (s["etapa"], s["momento"], s["vez"]) == ("estudo-tecnico", "justificativa", "compras")
    assert "recusado" in responde(quem, compra, pessoa="saude") and responde(quem, compra, pessoa="saude", por="secretaria")["feito"] is False
    assert [responde(quem, compra)["feito"], responde(quem, compra, visto="x")["feito"]] == [True, False]
    assert onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir")
    assert etapas_da_compra.estado_do_documento(ler(quem["saude"], compra), "estudo_tecnico") == "sem_estudo"


def test_o_texto_diz_por_que_com_os_dados_da_compra_e_nao_certifica_a_soma_do_ano(quem, valor):  # noqa: F811
    valor(220)
    compra = sem_estudo(quem)
    lida = ler(quem["saude"], compra)
    aprovada = lida["andamentos"][-1]["justificativa"]
    assert estudo_dispensado.justificativa(lida) == aprovada
    for dado in ("2 unidades de cadeira de rodas", DO_PEDIDO.rstrip("."), PORQUE, "artigo 75, II)", "artigo 4º, § 1º, I", "O sistema não tem a soma do que a unidade já gastou no ano"):
        assert dado in aprovada
    assert "cabe no limite" not in aprovada and "Quem aprova certifica" not in aprovada and "R$" not in aprovada          # o valor ainda pode mudar, e é aprovado com o termo
    # o texto aprovado não muda mais, nem quando o preço muda
    valor(300)
    assert estudo_dispensado.justificativa(ler(quem["saude"], compra)) == aprovada


def test_com_o_item_no_catalogo_ou_com_uma_compra_parecida_o_sistema_ja_tem_o_porque():
    item = {"tipo": "material", "quantidade": "10", "unidade": "resma", "texto": "papel A4", "descricao": "PAPEL"}
    modelo = {"origem": "outro_orgao", "chave_compra": "1", "objeto": "Compra de papel", "orgao": "Betim"}
    caso = lambda codigo, m: {"forma": {"escolha": {"valor": "dispensa_por_valor"}}, "itens": [{**item, "codigo": codigo}], "modelo": m, "precos": None, "andamentos": [], "processo": {"etapa": "pedido"}}  # noqa: E731
    sem_nada = {"origem": "sem_modelo", "chave_compra": None, "objeto": None, "orgao": None}
    assert estudo_dispensado.que_caminho(caso(None, sem_nada)) == "justificar" and estudo_dispensado.que_caminho(caso(461829, sem_nada)) == estudo_dispensado.que_caminho(caso(None, modelo)) == "aprovar"
    assert "código 461829" in estudo_dispensado._por_que(caso(461829, sem_nada)) and "Compra de papel”, de Betim" in estudo_dispensado._por_que(caso(None, modelo))


def test_sem_o_motivo_do_pedido_confirmado_ninguem_aprova(quem):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    mudar(quem["saude"], compra, "fornecedor_unico", MOTIVO)
    escolher(quem["saude"], compra)
    assert "ainda não confirmou o motivo" in responde(quem, compra)["recusado"]
    confirma_o_motivo(quem["saude"], compra)
    assert responde(quem, compra)["feito"] is True


def test_quem_foi_nomeado_para_o_estudo_e_quem_aprova_a_justificativa(quem):  # noqa: F811
    nomear(quem["central"], quem["saude"], "estudo_tecnico")
    compra = abrir(quem["saude"], forma=None)
    confirma_o_motivo(quem["saude"], compra)
    mudar(quem["saude"], compra, "fornecedor_unico", MOTIVO)
    escolher(quem["saude"], compra)
    assert ponto(quem["saude"], compra)["vez"] == "aprovador" and "nomeado" in responde(quem, compra)["recusado"]
    assert responde(quem, compra, pessoa="saude", por="aprovador")["feito"] is True


def test_a_justificativa_que_mudou_depois_de_a_pagina_abrir_nao_e_aprovada(quem):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    confirma_o_motivo(quem["saude"], compra)
    mudar(quem["saude"], compra, "fornecedor_unico", MOTIVO)
    escolher(quem["saude"], compra)
    velha = estudo_dispensado.vista(ler(quem["central"], compra))
    mudar(quem["saude"], compra, "fornecedor_unico", "Só o fabricante tem a peça.")
    for visto in (velha, None):
        assert responde(quem, compra, visto=visto)["feito"] is False if visto else andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")["feito"] is False
    assert onde(quem["central"], compra) == ("estudo-tecnico", "justificativa") and responde(quem, compra)["feito"] is True


def test_quem_aprova_devolve_e_a_secretaria_escreve_o_estudo_ou_justifica_de_novo(quem):  # noqa: F811
    compras = []
    for _ in range(2):
        compra = abrir(quem["saude"], forma=None)
        confirma_o_motivo(quem["saude"], compra)
        mudar(quem["saude"], compra, "fornecedor_unico", MOTIVO)
        escolher(quem["saude"], compra)
        assert responde(quem, compra, "devolveu", motivo="Há outro fabricante.")["feito"] is True
        s = ponto(quem["saude"], compra)
        assert (s["momento"], s["vez"], s["motivo"]) == ("justificar", "secretaria", "Há outro fabricante.")
        compras.append(compra)
    justifica, escreve = compras
    assert certo("compra.justificar", usuario_id=quem["saude"], processo_id=justifica, porque=PORQUE)["feito"] is True
    assert PORQUE in estudo_dispensado.justificativa(ler(quem["saude"], justifica)) and responde(quem, justifica)["feito"] is True
    assert "recusado" in certo("documento.comecar", usuario_id=quem["central"], processo_id=escreve, tipo="estudo_tecnico")
    escrever(quem["saude"], escreve, "estudo_tecnico")
    assert onde(quem["saude"], escreve) == ("estudo-tecnico", "corrigir")
    andar(quem["saude"], escreve, "estudo-tecnico", "enviou", "secretaria")
    assert andar(quem["central"], escreve, "estudo-tecnico", "aprovou", "compras")["feito"] is True
    assert etapas_da_compra.estado_do_documento(ler(quem["saude"], escreve), "estudo_tecnico") == "aprovado"


def test_o_estudo_que_alguem_ja_comecou_continua(quem, valor):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico")
    valor(100)
    assert certo("compra.seguir_a_sugestao", usuario_id=quem["saude"], processo_id=compra) == {"andou": False} and onde(quem["saude"], compra) == ("estudo-tecnico", "conferir")


def dispensa_ate(quem, compra, parada):  # noqa: F811
    """A compra sem estudo, dos preços em diante."""
    com_precos(quem["saude"], compra)
    for etapa in ("pesquisa-de-precos", "termo-de-referencia", "requisicao"):
        if etapa == parada:
            return
        if etapa == "termo-de-referencia":
            escrever(quem["saude"], compra, "termo_de_referencia")
        assert andar(quem["saude"], compra, etapa, "enviou", "secretaria")["feito"] is True
        assert andar(quem["central"], compra, etapa, "aprovou", "compras")["feito"] is True
    assert liberar(quem, compra, "orcamento", "ha_dinheiro", numero="77/2026")["feito"] is True


def test_a_dispensa_vai_ate_o_fim_com_a_justificativa_aprovada_antes_do_termo_e_nunca_com_edital_de_pregao(quem):  # noqa: F811
    compra = sem_estudo(quem)
    dispensa_ate(quem, compra, "edital")
    lida = ler(quem["central"], compra)
    do_estudo, do_termo = (next(a for a in lida["andamentos"] if a["etapa"] == e and a["acao"] == "aprovou") for e in ("estudo-tecnico", "termo-de-referencia"))
    assert do_estudo["id"] < do_termo["id"] and "artigo 4º, § 1º, I" in do_estudo["justificativa"] and "832/2023" not in do_termo["justificativa"] and "artigo 75, II)" in do_termo["justificativa"] and "R$ 220,00" in do_termo["justificativa"]
    motivo = documento(quem["saude"], compra)[1]["motivo"]["texto"]
    assert estudo_dispensado.na_requisicao(lida) in motivo and "aprovada antes do termo" in motivo and DO_PEDIDO in motivo and do_termo["justificativa"] in motivo and motivo.count("A compra é por dispensa") == 1
    assert onde(quem["central"], compra) == ("edital", "conferir")          # os dois já nasceram, sem ninguém mandar escrever
    for tipo, falta in (("edital", "o aviso da dispensa"), ("minuta_do_contrato", "o contrato da dispensa")):
        lido = certo("documento.ler", usuario_id=quem["central"], processo_id=compra, tipo=tipo)
        assert [p["chave"] for p in lido["partes"]] == ["fora_do_pregao"] and f"[FALTA: {falta}" in lido["partes"][0]["texto"] and "pregão" not in lido["partes"][0]["texto"]
    assert "2 dados para preencher" in andar(quem["central"], compra, "edital", "enviou", "compras")["recusado"]
    cola(quem, compra)
    assert andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is True and onde(quem["central"], compra) == ("aprovacoes", "juridico")


def cola(quem, compra):  # noqa: F811
    for tipo in ("edital", "minuta_do_contrato"):
        p = certo("documento.ler", usuario_id=quem["central"], processo_id=compra, tipo=tipo)["partes"][0]
        certo("documento.corrigir_parte", usuario_id=quem["central"], processo_id=compra, tipo=tipo, ordem=1, sobre=p["id"], texto="O texto do modelo da prefeitura.")


def test_duas_compras_diferentes_tem_justificativas_diferentes(quem):  # noqa: F811
    textos = set()
    for forma, motivo in DIRETAS.items():
        texto = estudo_dispensado.justificativa(ler(quem["saude"], sem_estudo(quem, forma, motivo)))
        assert "832/2023" in texto and (motivo or "").rstrip(".") in texto
        textos.add(texto)
    assert len(textos) == 3


@pytest.mark.parametrize("pessoa", ["saude", "central"])
def test_a_compra_por_ata_continua_com_o_estudo(quem, valor, pessoa):  # noqa: F811
    """Nenhuma norma diz que a ata dispensa o estudo, e a ata pode nascer sem licitação (Decreto 846/2023, artigo 17)."""
    valor(100)
    antes_do_modelo, era_dispensa = abrir(quem["saude"], forma=None), abrir(quem["saude"], forma="dispensa_por_valor")
    mudar(quem[pessoa], antes_do_modelo, "compra_por_ata", ATA)
    for compra in (antes_do_modelo, era_dispensa):
        escolher(quem["saude"], compra)
    mudar(quem[pessoa], era_dispensa, "compra_por_ata", ATA)
    for compra in (antes_do_modelo, era_dispensa):
        assert certo("compra.seguir_a_sugestao", usuario_id=quem["saude"], processo_id=compra) == {"andou": False}
        assert onde(quem["saude"], compra) == ("estudo-tecnico", "escrever")
        lida = ler(quem["saude"], compra)
        texto = estudo_dispensado.sem_licitacao(lida)
        assert estudo_dispensado.justificativa(lida) == "" and ATA in texto and "licitação" not in texto and "832/2023" not in texto


def test_a_ata_com_o_estudo_aprovado_fecha_sem_edital_de_pregao(quem):  # noqa: F811
    compra = abrir(quem["saude"], forma="compra_por_ata")
    ate(quem["saude"], quem["central"], compra, "edital")
    lida = ler(quem["central"], compra)
    assert onde(quem["central"], compra) == ("edital", "conferir") and lida["documentos"]["edital"]["redator"].endswith("compra por ata") and etapas_da_compra.estado_do_documento(lida, "estudo_tecnico") == "aprovado"


@pytest.mark.parametrize("gravada", [True, False], ids=["como dispensa", "sem forma nenhuma"])
def test_o_valor_que_passa_do_limite_no_fechamento_traz_o_estudo_e_depois_vai_direto_ao_termo(quem, valor, banco, gravada):  # noqa: F811
    """Ninguém escolheu a forma desta compra, que é de antes de 02/01/2027. A que o sistema gravou como dispensa espera a pessoa escolher outra (Decisão 418), e a que não tem forma vai para o estudo."""
    valor(100)
    compra = sem_estudo(quem)
    de_antes(compra)
    if not gravada:
        banco.execute("DELETE FROM campo_da_compra WHERE processo_id = %s AND campo = %s", (compra, forma_da_compra.DO_SISTEMA))
    com_precos(quem["saude"], compra)
    valor(LIMITE)
    vale = forma_da_compra.da_compra(ler(quem["saude"], compra))
    assert vale["forma"] == vale["sugestao"] == "licitacao"
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "aprovou", "compras")
    lida = ler(quem["saude"], compra)
    if gravada:
        assert onde(quem["saude"], compra) == PARADA and NAO_CABE in lida["movimentos"][-1]["motivo"]
        assert certo("compra.seguir_a_sugestao", usuario_id=quem["saude"], processo_id=compra) == {"andou": False} and mudar(quem["saude"], compra, "licitacao")["mudou"] is True
    else:
        assert "passa pelo estudo técnico" in lida["movimentos"][-1]["motivo"] and lida["forma"]["do_sistema"] == "licitacao"
    assert certo("compra.seguir_a_sugestao", usuario_id=quem["saude"], processo_id=compra) == {"andou": False} and onde(quem["saude"], compra) == ("estudo-tecnico", "escrever")
    escrever(quem["saude"], compra, "estudo_tecnico")
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")
    assert onde(quem["saude"], compra) == ("termo-de-referencia", "escrever")       # o valor já estava fechado, e ninguém envia os preços de novo


def test_o_preco_que_mudou_depois_de_fechado_e_conferido_de_novo(quem, valor):  # noqa: F811
    compra = sem_estudo(quem)
    com_precos(quem["saude"], compra)
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "aprovou", "compras")
    mudar(quem["saude"], compra, "licitacao")
    valor(LIMITE, em="2999-01-01T00:00:00-03:00")
    escrever(quem["saude"], compra, "estudo_tecnico")
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")
    assert onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir")


# ---- a pessoa muda

@pytest.mark.parametrize("pessoa", ["saude", "central"])
@pytest.mark.parametrize("parada", ["pedido", "modelo", "estudo-tecnico", "pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital", "aprovacoes", "fim"])
def test_a_licitacao_vira_dispensa_em_cada_etapa_e_o_estudo_escrito_nao_se_perde(quem, parada, pessoa):  # noqa: F811
    compra = abrir(quem["saude"])
    if parada == "modelo":          # a compra só chega ao modelo depois que a pessoa avança da página do pedido
        completa_o_pedido(CON["banco"], quem["saude"], compra)
    elif parada != "pedido":
        ate(quem["saude"], quem["central"], compra, parada)
    antes = ler(quem["saude"], compra)
    assert mudar(quem[pessoa], compra, "dispensa_por_valor")["mudou"] is True
    lida = ler(quem["saude"], compra)
    assert (lida["forma"]["escolha"]["valor"], lida["forma"]["escolha"]["usuario_id"]) == ("dispensa_por_valor", quem[pessoa]) and lida["forma"]["escolha"]["gravado_em"]
    # com o estudo aprovado, só o motivo de não haver licitação é aprovado, junto com o termo
    vai = {"pedido": "pedido", "modelo": "modelo", "estudo-tecnico": "estudo-tecnico", "pesquisa-de-precos": "pesquisa-de-precos"}.get(parada, "termo-de-referencia")
    assert onde(quem["saude"], compra)[0] == vai
    assert {t: d["id"] for t, d in antes["documentos"].items()}.items() <= {t: d["id"] for t, d in lida["documentos"].items()}.items()
    assert etapas_da_compra.estado_do_documento(lida, "estudo_tecnico") == {"pedido": "nao", "modelo": "nao", "estudo-tecnico": "nao"}.get(parada, "aprovado")


@pytest.mark.parametrize("pessoa", ["saude", "central"])
@pytest.mark.parametrize("parada", ["pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital"])
def test_a_dispensa_vira_licitacao_em_cada_etapa_e_guarda_o_que_ja_foi_feito(quem, parada, pessoa):  # noqa: F811
    compra = sem_estudo(quem)
    dispensa_ate(quem, compra, parada)
    antes = ler(quem["saude"], compra)
    assert mudar(quem[pessoa], compra, "licitacao")["mudou"] is True
    lida = ler(quem["saude"], compra)
    assert onde(quem["saude"], compra) == ("estudo-tecnico", "escrever") and "Os preços e os documentos já feitos ficam guardados" in lida["movimentos"][-1]["motivo"]
    assert lida["precos"] == antes["precos"] and {t: d["id"] for t, d in lida["documentos"].items()} == {t: d["id"] for t, d in antes["documentos"].items()}
    escrever(quem["saude"], compra, "estudo_tecnico")
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")
    assert onde(quem["saude"], compra) == {"pesquisa-de-precos": ("pesquisa-de-precos", "conferir"), "termo-de-referencia": ("termo-de-referencia", "escrever")}.get(parada, ("termo-de-referencia", "conferir"))
    # voltar para a dispensa com o estudo pronto não o apaga
    mudar(quem["saude"], compra, "dispensa_por_valor")
    assert etapas_da_compra.estado_do_documento(ler(quem["saude"], compra), "estudo_tecnico") == "aprovado"


@pytest.mark.parametrize("pessoa", ["saude", "central"])
@pytest.mark.parametrize("parada", ["pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital"])
def test_a_dispensa_vira_outra_compra_direta_e_a_justificativa_nova_e_aprovada_antes_do_termo(quem, parada, pessoa):  # noqa: F811
    compra = sem_estudo(quem)
    dispensa_ate(quem, compra, parada)
    antes = ler(quem["saude"], compra)
    mudar(quem[pessoa], compra, "fornecedor_unico", MOTIVO)
    lida = ler(quem["saude"], compra)
    assert onde(quem["saude"], compra) == ("estudo-tecnico", "justificativa") and MOTIVO.rstrip(".") in estudo_dispensado.justificativa(lida)
    assert lida["precos"] == antes["precos"] and {t: d["id"] for t, d in lida["documentos"].items()} == {t: d["id"] for t, d in antes["documentos"].items()}
    assert responde(quem, compra)["feito"] is True
    assert onde(quem["saude"], compra)[0] == ("pesquisa-de-precos" if parada == "pesquisa-de-precos" else "termo-de-referencia")


def test_a_licitacao_que_era_dispensa_escreve_o_edital_de_verdade_e_a_volta_encontra_o_que_foi_colado(quem):  # noqa: F811
    compra = sem_estudo(quem)
    dispensa_ate(quem, compra, "edital")
    cola(quem, compra)
    mudar(quem["central"], compra, "licitacao")
    for tipo, etapa in (("estudo_tecnico", "estudo-tecnico"), (None, "termo-de-referencia"), (None, "requisicao")):
        if tipo:
            escrever(quem["saude"], compra, tipo)
        assert andar(quem["saude"], compra, etapa, "enviou", "secretaria")["feito"] is True
        assert andar(quem["central"], compra, etapa, "aprovou", "compras")["feito"] is True
    assert liberar(quem, compra, "orcamento", "ha_dinheiro", numero="78/2026")["feito"] is True
    assert onde(quem["central"], compra) == ("edital", "escrever") and certo("documento.ler", usuario_id=quem["central"], processo_id=compra, tipo="edital")["documento"] is None
    for tipo in ("edital", "minuta_do_contrato"):
        escrever(quem["central"], compra, tipo)
    assert ler(quem["central"], compra)["documentos"]["edital"]["versao"] == 2 and andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is True


def test_o_parecer_com_correcoes_de_uma_forma_nao_vale_para_a_outra(quem):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "aprovacoes")
    andar(quem["central"], compra, "aprovacoes", "devolveu", "juridico", motivo="Falta o índice.", liberacao=papel("com_correcoes"))
    assert etapas_da_compra.ressalva_do_juridico(ler(quem["central"], compra))
    mudar(quem["central"], compra, "emergencia", "O telhado caiu.")
    assert etapas_da_compra.ressalva_do_juridico(ler(quem["central"], compra)) is None


def test_fornecedor_unico_e_emergencia_pedem_o_motivo_e_as_outras_nao(quem):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    for forma in forma_da_compra.PEDEM_MOTIVO:
        assert forma_da_compra.PEDEM_MOTIVO[forma].rstrip(".") in mudar(quem["saude"], compra, forma, "  ")["recusado"]
    assert "600" in mudar(quem["saude"], compra, "emergencia", "x" * 601)["recusado"] and mudar(quem["saude"], compra, "emergencia", "x" * 600)["mudou"]
    assert mudar(quem["saude"], compra, "compra_por_ata")["mudou"] and ler(quem["saude"], compra)["forma"].get("motivo") is None
    assert "tem de ser uma destas" in mudar(quem["saude"], compra, "outra")["recusado"]


def test_o_segundo_clique_e_a_tela_velha_nao_gravam(quem, banco):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    velha = forma_da_compra.vista(ler(quem["saude"], compra))
    assert [mudar(quem["saude"], compra, "licitacao", visto=velha)["mudou"] for _ in range(2)] == [True, False]
    assert mudar(quem["central"], compra, "dispensa_por_valor", visto=velha)["mudou"] is False
    assert banco.execute("SELECT count(*) AS n FROM campo_da_compra WHERE campo = 'forma_da_compra'").fetchone()["n"] == 1


def test_quem_nao_e_da_secretaria_nao_muda_a_forma_e_nem_sabe_que_a_compra_existe(quem, banco):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    de_fora, que_nao_existe = (mudar(quem["obras"], n, "dispensa_por_valor")["recusado"] for n in (compra, 99999))
    assert de_fora == que_nao_existe and ler(quem["saude"], compra)["forma"] == {}
    assert "recusado" in certo("compra.seguir_a_sugestao", usuario_id=quem["obras"], processo_id=compra)
    assert not etapas_da_compra.pode_mudar_a_forma({"id": 1, "papel": "juridico"}, ler(quem["saude"], compra))


def test_quem_foi_nomeado_para_aprovar_tambem_muda(quem):  # noqa: F811
    nomear(quem["central"], quem["saude"], "termo_de_referencia")
    compra = abrir(quem["central"], forma=None)
    assert mudar(quem["saude"], compra, "licitacao")["mudou"] is True


def test_depois_dos_numeros_gravados_a_forma_nao_muda(quem):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "fim")
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos={"numero_do_edital": "1/2027", "numero_do_processo": "2/2027", "numero_do_pregao": "3/2027", "processo_no_sei": "4"})
    assert "não muda mais" in mudar(quem["central"], compra, "dispensa_por_valor")["recusado"]


# ---- a dispensa por valor com o total acima do limite não sai (Decisão 418)

def fecha_os_precos(quem, compra):  # noqa: F811
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "aprovou", "compras")


def que_passou(quem, valor, total=LIMITE):  # noqa: F811
    """A dispensa escolhida com o valor ainda por saber, e a pesquisa fechada depois com este total."""
    compra = sem_estudo(quem)
    com_precos(quem["saude"], compra)
    valor(total)
    fecha_os_precos(quem, compra)
    return compra


PARADA = ("estudo-tecnico", "trocar_a_forma")
NAO_CABE = "a dispensa por valor só vai até menos de"


def no_banco(banco, compra):  # noqa: F811
    """A etapa gravada, e não a que a leitura mostra."""
    return banco.execute("SELECT COALESCE((SELECT para_etapa FROM movimento_do_processo WHERE processo_id = %s ORDER BY id DESC LIMIT 1), 'pedido') AS e", (compra,)).fetchone()["e"]


def quanto_ha(banco, compra):  # noqa: F811
    return {t: banco.execute(f"SELECT count(*) AS n FROM {t} WHERE processo_id = %s", (compra,)).fetchone()["n"] for t in ("documento_do_processo", "parte_do_documento", "andamento_da_compra")}


def test_a_dispensa_abaixo_do_limite_segue_para_o_termo(quem, valor):  # noqa: F811
    assert onde(quem["saude"], que_passou(quem, valor, LIMITE - 1)) == ("termo-de-referencia", "escrever")


@pytest.mark.parametrize("pessoa", ["saude", "central"])
def test_com_o_total_acima_do_limite_a_dispensa_nao_pode_ser_escolhida_nem_confirmada(quem, valor, pessoa):  # noqa: F811
    nova = abrir(quem["saude"], forma=None)
    valor(LIMITE)
    assert NAO_CABE in mudar(quem[pessoa], nova, "dispensa_por_valor")["recusado"] and ler(quem["saude"], nova)["forma"] == {}
    valor(LIMITE - 1)
    assert mudar(quem[pessoa], nova, "dispensa_por_valor")["mudou"] is True
    compra = que_passou(quem, valor)
    s = ponto(quem["saude"], compra)
    assert (s["etapa"], s["momento"]) == PARADA and s["vez"] == "secretaria" and regras_do_edital.reais(float(LIMITE)) in s["motivo"]
    for visto in (None, forma_da_compra.vista(ler(quem["saude"], compra)), "de outra hora"):
        assert NAO_CABE in mudar(quem[pessoa], compra, "dispensa_por_valor", visto=visto)["recusado"] and onde(quem["saude"], compra) == PARADA


def test_quem_escolheu_a_dispensa_antes_de_o_total_passar_tambem_volta(quem, valor, banco):  # noqa: F811
    compra = que_passou(quem, valor)
    assert no_banco(banco, compra) == "estudo-tecnico" and ler(quem["saude"], compra)["sem_estudo"]["caminho_do_estudo"] == "confirmar"


@pytest.mark.parametrize("parada", ["termo-de-referencia", "requisicao", "edital", "aprovacoes", "numeros"])
def test_em_cada_etapa_ate_a_publicacao_nada_e_montado_enviado_nem_aprovado(quem, site, valor, banco, parada):  # noqa: F811
    compra = sem_estudo(quem)
    if parada == "termo-de-referencia":
        com_precos(quem["saude"], compra)
        fecha_os_precos(quem, compra)
        escrever(quem["saude"], compra, "termo_de_referencia")
    else:
        dispensa_ate(quem, compra, parada)
    if parada in ("aprovacoes", "numeros"):
        cola(quem, compra)
        andar(quem["central"], compra, "edital", "enviou", "compras")
    if parada == "numeros":
        liberar(quem, compra, "juridico", "favoravel", texto="Pela legalidade.")
        liberar(quem, compra, "autoridade", "autorizada", numero="31/2026")
    antes, ponto_antes, havia = ler(quem["saude"], compra), onde(quem["saude"], compra), quanto_ha(banco, compra)
    assert ponto_antes[0] != "estudo-tecnico"
    valor(LIMITE)                                       # a compra antiga, ou o total que mudou depois
    lida = ler(quem["saude"], compra)
    assert onde(quem["saude"], compra) == PARADA == onde(quem["central"], compra)
    # o que já foi escrito continua lá, e nada novo entra
    assert {t: d["id"] for t, d in lida["documentos"].items()} == {t: d["id"] for t, d in antes["documentos"].items()}
    for tipo in ("termo_de_referencia", "requisicao", "edital", "minuta_do_contrato"):
        for pessoa in ("saude", "central"):
            for de_novo in (False, True):
                r = certo("documento.comecar", usuario_id=quem[pessoa], processo_id=compra, tipo=tipo, de_novo=de_novo)
                assert "recusado" in r or r["chamar"] is False
            assert site.abre(pessoa, "/documento", f"processo={compra}&tipo={tipo}")["headers"]["location"].endswith(f"/compra?processo={compra}")
            r = site.abre(pessoa, "/documento/baixar", f"processo={compra}&tipo={tipo}")
            assert r["statusCode"] == 303 and "pdf" not in str(r["headers"])
        if tipo in lida["documentos"]:
            parte = certo("documento.ler", usuario_id=quem["central"], processo_id=compra, tipo=tipo)["partes"][0]
            assert "recusado" in certo("documento.corrigir_parte", usuario_id=quem["central"], processo_id=compra, tipo=tipo, ordem=parte["ordem"], texto="Outro texto.", sobre=parte["id"])
            assert certo("documento.retomar", usuario_id=quem["central"], processo_id=compra, tipo=tipo)["chamar"] is False
    assert "recusado" in certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos={"numero_do_processo": "2/2027", "processo_no_sei": "4"})
    assert quanto_ha(banco, compra) == havia
    # o envio e a aprovação pela aba que já estava aberta
    for etapa in ("termo-de-referencia", "requisicao", "edital"):
        for pessoa, acao, por in (("saude", "enviou", "secretaria"), ("central", "aprovou", "compras"), ("central", "enviou", "compras")):
            assert andar(quem[pessoa], compra, etapa, acao, por)["feito"] is False
    assert liberar(quem, compra, "juridico", "favoravel", texto="Pela legalidade.")["feito"] is False
    assert quanto_ha(banco, compra) == havia and no_banco(banco, compra) == "estudo-tecnico" and onde(quem["saude"], compra) == PARADA
    # com outra forma ela anda de novo, com o que já estava escrito
    assert mudar(quem["saude"], compra, "licitacao")["mudou"] is True and onde(quem["saude"], compra) == ("estudo-tecnico", "escrever")
    depois = ler(quem["saude"], compra)
    assert depois["documentos"]["termo_de_referencia"]["id"] == antes["documentos"]["termo_de_referencia"]["id"] and depois["precos"]["total"] == LIMITE


def test_o_redator_no_meio_da_escrita_para_quando_a_compra_volta(quem, valor):  # noqa: F811
    compra = sem_estudo(quem)
    com_precos(quem["saude"], compra)
    fecha_os_precos(quem, compra)
    n = certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="termo_de_referencia")["documento_id"]
    valor(LIMITE)
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    assert certo("documento.partes", usuario_id=quem["saude"], documento_id=n, redator="um", partes=[{"ordem": 1, "chave": "objeto", "titulo": "Objeto"}]) == {"gravada": False, "parar": True, "partes": []}


def test_depois_dos_numeros_gravados_a_dispensa_nao_volta(quem, valor):  # noqa: F811
    compra = sem_estudo(quem)
    dispensa_ate(quem, compra, "edital")
    cola(quem, compra)
    andar(quem["central"], compra, "edital", "enviou", "compras")
    liberar(quem, compra, "juridico", "favoravel", texto="Pela legalidade.")
    r = liberar(quem, compra, "autoridade", "autorizada", numero="31/2026")
    assert r.get("feito") is True, r
    assert "recusado" not in certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos={"numero_do_processo": "2/2027", "processo_no_sei": "4"})
    valor(LIMITE)
    assert onde(quem["saude"], compra) == ("pronto", "pronto")


def test_o_preco_de_um_item_sem_base_so_barra_depois_de_fechado(quem, valor):  # noqa: F811
    itens = [{"id": 1, "texto": "starship", "codigo": None}]
    compra = {"processo": {"etapa": "pedido"}, "itens": itens, "andamentos": [], "precos": {"total": LIMITE, "itens": [{"item_id": 1, "total": LIMITE, "precos": 1, "falta": "justificativa", "provisorio": False}]}}
    assert forma_da_compra.acima_do_limite(compra) is None
    assert forma_da_compra.acima_do_limite({**compra, "processo": {"etapa": "termo-de-referencia"}}) == (LIMITE, LIMITE)
    # o item que falta só aumenta o total: o que já é firme basta
    dois = {**compra, "itens": [{"id": 1, "texto": "x", "codigo": 1}, {"id": 2, "texto": "y", "codigo": 2}], "precos": {"total": LIMITE, "itens": [*compra["precos"]["itens"], {"item_id": 2, "total": None, "precos": 0, "falta": "preco", "provisorio": False}]}}
    assert forma_da_compra.acima_do_limite(dois) == (LIMITE, LIMITE)


@pytest.mark.parametrize("forma,motivo,vai", [("licitacao", None, ("estudo-tecnico", "escrever")), ("compra_por_ata", ATA, ("estudo-tecnico", "escrever")),
                                              ("fornecedor_unico", MOTIVO, ("estudo-tecnico", "justificativa")), ("emergencia", "A chuva derrubou o telhado.", ("termo-de-referencia", "escrever"))])
def test_a_dispensa_que_passou_do_limite_troca_de_forma(quem, valor, forma, motivo, vai):  # noqa: F811
    compra = que_passou(quem, valor)
    assert mudar(quem["saude"], compra, forma, motivo)["mudou"] is True and onde(quem["saude"], compra) == vai
    assert ponto(quem["saude"], compra)["motivo"] is None and ler(quem["saude"], compra)["precos"]["total"] == LIMITE
    if forma == "licitacao":
        escrever(quem["saude"], compra, "estudo_tecnico")
        andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
        andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")
        assert onde(quem["saude"], compra) == ("termo-de-referencia", "escrever")          # os preços já fechados valem


def test_a_emergencia_sem_o_motivo_do_pedido_espera_por_ele_depois_da_troca(quem, valor):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    mudar(quem["saude"], compra, "dispensa_por_valor")
    escolher(quem["saude"], compra)
    valor(LIMITE)
    assert onde(quem["saude"], compra) == PARADA
    assert mudar(quem["saude"], compra, "emergencia", "A chuva derrubou o telhado.")["mudou"] is True and onde(quem["saude"], compra) == ("estudo-tecnico", "completar")


def test_a_justificativa_da_dispensa_nao_e_aprovada_com_o_total_acima_do_limite(quem, valor):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    confirma_o_motivo(quem["saude"], compra)
    mudar(quem["saude"], compra, "dispensa_por_valor")
    escolher(quem["saude"], compra)
    certo("compra.justificar", usuario_id=quem["saude"], processo_id=compra, porque=PORQUE)
    lida = ler(quem["central"], compra)
    assert onde(quem["central"], compra) == ("estudo-tecnico", "justificativa")
    valor(LIMITE)
    assert responde(quem, compra, visto=estudo_dispensado.vista(lida))["feito"] is False and onde(quem["central"], compra) == PARADA


def test_sem_o_valor_a_justificativa_da_dispensa_nao_e_aprovada_e_o_botao_fica_apagado(quem, valor, site):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    confirma_o_motivo(quem["saude"], compra)
    mudar(quem["saude"], compra, "dispensa_por_valor")
    escolher(quem["saude"], compra)
    certo("compra.justificar", usuario_id=quem["saude"], processo_id=compra, porque=PORQUE)
    for como in ({"falta": "sem_pesquisa"}, {"provisorio": True}):
        valor(None if "falta" in como else 100, **como)
        for rota, consulta in (("/compra", f"processo={compra}"), ("/documento", f"processo={compra}&tipo=estudo_tecnico")):
            pagina = site.pagina("central", rota, consulta)
            assert forma_da_compra.ESPERA_PARA_APROVAR in pagina and 'value="aprovou"' not in pagina and "Devolver com o motivo" in pagina
        assert responde(quem, compra)["recusado"] == forma_da_compra.ESPERA_PARA_APROVAR and onde(quem["central"], compra) == ("estudo-tecnico", "justificativa")
    valor(100)
    pagina = site.pagina("central", "/compra", f"processo={compra}")
    assert forma_da_compra.ESPERA_PARA_APROVAR not in pagina and 'value="aprovou"' in pagina and responde(quem, compra)["feito"] is True


def test_a_que_ja_tinha_o_estudo_aprovado_troca_de_forma_sem_perder_o_estudo(quem, valor):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    mudar(quem["saude"], compra, "dispensa_por_valor")
    com_precos(quem["saude"], compra)
    valor(LIMITE)
    fecha_os_precos(quem, compra)
    lida = ler(quem["saude"], compra)
    assert onde(quem["saude"], compra) == PARADA and not estudo_dispensado.no_lugar_do_estudo(lida)
    assert mudar(quem["saude"], compra, "licitacao")["mudou"] is True and onde(quem["saude"], compra) == ("termo-de-referencia", "escrever")
    depois = ler(quem["saude"], compra)
    assert depois["documentos"]["estudo_tecnico"]["id"] == lida["documentos"]["estudo_tecnico"]["id"] and etapas_da_compra.estado_do_documento(depois, "estudo_tecnico") == "aprovado"


def test_o_tipo_que_muda_o_limite_resolve_a_volta_e_tambem_a_traz(quem, valor, banco):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    mudar(quem["saude"], compra, "dispensa_por_valor")
    com_precos(quem["saude"], compra)
    valor(LIMITE)
    fecha_os_precos(quem, compra)
    tipo = lambda t: certo("compra.mudar_o_tipo", usuario_id=quem["saude"], processo_id=compra, tipo=t, ciente=True)  # noqa: E731
    assert onde(quem["saude"], compra) == PARADA
    tipo("servico_de_engenharia")
    assert onde(quem["saude"], compra)[0] == no_banco(banco, compra) == "termo-de-referencia"
    tipo("compra_comum")
    assert onde(quem["saude"], compra) == PARADA and no_banco(banco, compra) == "estudo-tecnico"


@pytest.mark.parametrize("forma", ["emergencia", "fornecedor_unico"])
def test_a_compra_direta_sem_limite_de_valor_nao_volta(quem, valor, forma):  # noqa: F811
    compra = sem_estudo(quem, forma, DIRETAS[forma])
    com_precos(quem["saude"], compra)
    valor(LIMITE * 10)
    fecha_os_precos(quem, compra)
    assert onde(quem["saude"], compra) == ("termo-de-referencia", "escrever")
    escrever(quem["saude"], compra, "termo_de_referencia")
    anda_ate(quem, compra, "edital")
    assert onde(quem["central"], compra) == ("edital", "conferir")


def test_outra_secretaria_nao_ve_nem_responde_a_compra_que_voltou(quem, site, valor, banco):  # noqa: F811
    compra = sem_estudo(quem)
    com_precos(quem["saude"], compra)
    fecha_os_precos(quem, compra)
    valor(LIMITE)                                       # parada só na leitura: nem a tentativa de fora grava a volta
    antes = ler(quem["saude"], compra)
    de_fora, que_nao_existe = (mudar(quem["obras"], n, "licitacao")["recusado"] for n in (compra, 99999))
    assert de_fora == que_nao_existe and certo("compra.ler", usuario_id=quem["obras"], processo_id=compra) is None
    assert mudar(quem["obras"], compra, "dispensa_por_valor")["recusado"] == que_nao_existe          # e a recusa não diz o valor da compra
    assert certo("compra.andar", usuario_id=quem["obras"], processo_id=compra, etapa="termo-de-referencia", acao="enviou", por="secretaria")["recusado"] == que_nao_existe
    envia = {"processo": str(compra), "acao": "confirmar_e_escrever", "forma_da_compra": "licitacao", "visto": forma_da_compra.vista(antes)}
    for r in (site.abre("obras", "/compra", f"processo={compra}"), site.abre("obras", "/compra", campos=envia), site.abre("obras", "/documento", f"processo={compra}&tipo=termo_de_referencia"),
              site.abre("obras", "/documento/baixar", f"processo={compra}&tipo=termo_de_referencia")):
        assert r["statusCode"] in (303, 404) and regras_do_edital.reais(float(LIMITE)) not in r["body"]
    depois = ler(quem["saude"], compra)
    assert depois["forma"] == antes["forma"] and depois["movimentos"] == antes["movimentos"] and no_banco(banco, compra) == "termo-de-referencia"


def test_a_pagina_mostra_o_total_o_limite_e_a_dispensa_apagada(quem, site, valor):  # noqa: F811
    compra = que_passou(quem, valor, LIMITE + 1000)
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    total, teto = (regras_do_edital.reais(float(x)) for x in (LIMITE + 1000, LIMITE))
    assert "Escolha outra forma para a compra" in pagina and f"<strong>{total}</strong>" in pagina and f"<strong>{teto}</strong>" in pagina and '<option value="dispensa_por_valor" disabled>' in pagina
    assert '<option value="licitacao" selected>' in pagina and "confirme</h2>" not in pagina and '<select id="tipo_da_compra"' not in pagina
    dela = site.pagina("central", "/compra", f"processo={compra}")
    assert "Falta escolher outra forma" in dela and 'value="dispensa_por_valor" disabled' in dela
    assert site.abre("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")["statusCode"] == 303          # a etapa 3 da barra leva ao quadro
    envia = lambda **c: site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "confirmar_e_escrever", "visto": forma_da_compra.vista(ler(quem["saude"], compra)), **c})  # noqa: E731
    r = envia(forma_da_compra="dispensa_por_valor")
    assert r["statusCode"] == 400 and "Escolha outra forma." in r["body"] and '<option value="dispensa_por_valor" disabled>' in r["body"]
    r = envia(forma_da_compra="emergencia", motivo_da_forma="")
    assert r["statusCode"] == 400 and '<option value="emergencia" selected>' in r["body"]
    r = site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "mudar_a_forma", "forma": "dispensa_por_valor"})
    assert r["statusCode"] == 400 and onde(quem["saude"], compra) == PARADA
    assert envia(forma_da_compra="licitacao")["statusCode"] == 303 and onde(quem["saude"], compra)[0] == "estudo-tecnico" and onde(quem["saude"], compra) != PARADA


def test_o_termo_nao_e_aprovado_com_um_motivo_que_quem_aprova_nao_leu(quem):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "termo-de-referencia")
    escrever(quem["saude"], compra, "termo_de_referencia")
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    lida_por_ele = forma_da_compra.vista(ler(quem["central"], compra))
    mudar(quem["saude"], compra, "emergencia", "O telhado caiu.")
    assert andar(quem["central"], compra, "termo-de-referencia", "aprovou", "compras", visto=lida_por_ele)["feito"] is False
    assert andar(quem["central"], compra, "termo-de-referencia", "aprovou", "compras", visto=forma_da_compra.vista(ler(quem["central"], compra)))["feito"] is True


# ---- a compra de antes da mudança

def test_a_compra_de_antes_que_ja_passou_dos_precos_continua_como_licitacao(quem, banco):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "termo-de-referencia")
    banco.execute("DELETE FROM campo_da_compra WHERE processo_id = %s", (compra,))
    lida = ler(quem["saude"], compra)
    vale = forma_da_compra.da_compra(lida)
    assert (vale["forma"], vale["sugestao"]) == ("licitacao", "dispensa_por_valor") and estudo_dispensado.justificativa(lida) == estudo_dispensado.sem_licitacao(lida) == ""
    escrever(quem["saude"], compra, "termo_de_referencia")
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    assert andar(quem["central"], compra, "termo-de-referencia", "aprovou", "compras")["feito"] is True and etapas_da_compra.estado_do_documento(ler(quem["saude"], compra), "estudo_tecnico") == "aprovado"


# ---- as telas

def test_a_pagina_mostra_a_sugestao_com_o_motivo_e_muda_sem_sair_dela(quem, site, valor):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    assert forma_da_compra.ESPERA_O_VALOR in site.pagina("saude", "/compra", f"processo={compra}")
    valor(100)
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "<strong>Dispensa por valor</strong>" in pagina and "Sugestão do sistema. O valor estimado é R$ 100,00, abaixo do limite" in pagina and pagina.count('name="forma"') == 5
    r = site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "mudar_a_forma", "forma": "fornecedor_unico", "motivo_da_forma": ""})
    assert r["statusCode"] == 400 and "Escreva por que só uma empresa pode vender" in r["body"] and 'value="fornecedor_unico" checked' in r["body"]
    r = site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "mudar_a_forma", "forma": "fornecedor_unico", "motivo_da_forma": MOTIVO})
    assert r["statusCode"] == 303 and "feito=forma" in r["headers"]["location"]
    pagina = site.pagina("central", "/compra", f"processo={compra}&feito=forma")
    assert "Forma da compra gravada." in pagina and "Escolhida por Sara Saúde" in pagina and MOTIVO in pagina and "Forma da compra: fornecedor único" in pagina
    assert site.abre("obras", "/compra", campos={"processo": str(compra), "acao": "mudar_a_forma", "forma": "licitacao"})["statusCode"] == 404


def test_o_preparo_dos_precos_nao_anda_com_a_compra_e_a_pessoa_confirma_a_forma_antes_de_justificar(quem, site, valor):  # noqa: F811
    """O preço que chega só muda a sugestão. Quem anda com a compra é a pessoa, no quadro que vem antes do estudo (Ramon, 02/01/2027)."""
    compra = abrir(quem["saude"], forma=None)
    assert f'/completar?processo={compra}">Continuar</a>' in site.pagina("saude", "/compra", f"processo={compra}"), "sem o Complete o pedido confirmado, é nele que a pessoa continua"
    completa_o_pedido(CON["banco"], quem["saude"], compra)
    escolher(quem["saude"], compra)
    valor(100)
    preparou = site.abre("saude", "/precos", f"processo={compra}&prepara=1")
    assert preparou["statusCode"] == 200 and "andou" not in preparou["body"] and onde(quem["saude"], compra) == ("estudo-tecnico", "escrever")
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Antes de escrever o estudo técnico, confirme" in pagina and '<option value="dispensa_por_valor" selected>' in pagina and "Mandar para aprovação" not in pagina
    r = site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "confirmar_e_escrever", "forma_da_compra": "dispensa_por_valor", "tipo_da_compra": "compra_comum", "motivo_da_forma": "",
                                              "visto": forma_da_compra.vista(ler(quem["saude"], compra))})
    assert r["statusCode"] == 303 and "feito=confirmou" in r["headers"]["location"] and onde(quem["saude"], compra) == ("estudo-tecnico", "justificar")
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Por que esta compra não precisa de um estudo técnico?" in pagina and "Mandar para aprovação" in pagina and "Escrever o estudo técnico" in pagina and f'/completar?processo={compra}">Mudar estes dados</a>' in pagina
    r = site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "justificar", "porque": "não"})
    assert r["statusCode"] == 400 and "Escreva, em uma frase ou duas" in r["body"]
    r = site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "justificar", "porque": PORQUE})
    assert r["statusCode"] == 303 and "feito=justificou" in r["headers"]["location"]
    assert "A compra está com o setor de compras." in site.pagina("saude", "/compra", f"processo={compra}")


def test_quem_aprova_le_o_texto_inteiro_e_aprova_num_clique_na_pagina_da_compra(quem, site):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    mudar(quem["saude"], compra, "fornecedor_unico", MOTIVO)
    escolher(quem["saude"], compra)
    pagina = site.pagina("central", "/compra", f"processo={compra}")
    assert estudo_dispensado.FALTA_O_MOTIVO in pagina and 'value="aprovou"' not in pagina
    confirma_o_motivo(quem["saude"], compra)
    pagina, texto = site.pagina("central", "/compra", f"processo={compra}"), estudo_dispensado.justificativa(ler(quem["central"], compra))
    visto = estudo_dispensado.vista(ler(quem["central"], compra))
    assert "A compra pode seguir sem estudo técnico?" in pagina and all(html.escape(p, quote=False) in pagina for p in texto.split("\n\n")) and f'name="visto" value="{visto}"' in pagina
    do_estudo = site.pagina("central", "/documento", f"processo={compra}&tipo=estudo_tecnico")
    assert "A sua resposta" in do_estudo and visto in do_estudo and "Baixar em PDF" not in do_estudo
    r = site.abre("central", "/compra", campos={"processo": str(compra), "acao": "aprovou", "por": "compras", "etapa": "estudo-tecnico", "visto": visto})
    assert "feito=aprovou" in r["headers"]["location"] and onde(quem["central"], compra) == ("pesquisa-de-precos", "conferir")
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Aprovou a justificativa de seguir sem um estudo novo" in pagina and "Justificativa aprovada" in site.pagina("saude", "/compras", f"processo={compra}&painel=documentos")
    assert estudo_dispensado.SEM_NENHUM in site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")


def test_a_pagina_do_termo_mostra_por_que_a_compra_vai_sem_licitacao(quem, site):  # noqa: F811
    compra = sem_estudo(quem)
    dispensa_ate(quem, compra, "termo-de-referencia")
    escrever(quem["saude"], compra, "termo_de_referencia")
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    do_termo = site.pagina("central", "/documento", f"processo={compra}&tipo=termo_de_referencia")
    assert "Por que esta compra segue sem licitação" in do_termo and "artigo 75, II)" in do_termo and "832/2023" not in do_termo and 'name="visto"' in do_termo
    r = site.abre("central", "/documento", campos={"processo": str(compra), "tipo": "termo_de_referencia", "acao": "aprovou", "por": "compras", "etapa": "termo-de-referencia", "visto": "licitacao:0"})
    assert "feito=andou" in r["headers"]["location"] and onde(quem["central"], compra) == ("termo-de-referencia", "aprovar")


def test_a_migracao_guarda_o_texto_so_nas_respostas_que_o_tem(quem, banco):  # noqa: F811
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    for etapa, acao in (("pesquisa-de-precos", "aprovou"), ("estudo-tecnico", "enviou"), ("termo-de-referencia", "enviou")):
        with pytest.raises(Exception, match="a_resposta_e_de_quem_libera"):
            banco.execute("INSERT INTO andamento_da_compra (processo_id, etapa, acao, por, texto, usuario_id, feito_em) VALUES (%s, %s, %s, 'compras', 'x', %s, %s)", (compra, etapa, acao, quem["central"], db.agora_iso()))


def test_a_justificativa_sai_em_pdf_no_lugar_do_estudo_depois_de_aprovada(quem):  # noqa: F811
    from contato import baixar_documentos, documento_em_pdf
    pendente = abrir(quem["saude"], forma=None)
    escolher(quem["saude"], pendente)
    escrever(quem["saude"], pendente, "estudo_tecnico")
    mudar(quem["saude"], pendente, "fornecedor_unico", MOTIVO)
    assert "estudo_tecnico" not in baixar_documentos.prontos(ler(quem["saude"], pendente))          # nem a justificativa sem resposta, nem o estudo que ficou guardado
    lida = ler(quem["saude"], sem_estudo(quem))
    assert documento_em_pdf.nome_no_papel(lida, "estudo_tecnico") == documento_em_pdf.JUSTIFICATIVA and not documento_em_pdf.e_rascunho(lida, "estudo_tecnico") and "estudo_tecnico" in baixar_documentos.prontos(lida)
    assert documento_em_pdf.justificativa(lida).startswith(b"%PDF") and "Justificativa da compra sem estudo novo" in baixar_documentos.bloco_de_baixar("", lida)
    assert documento_em_pdf.APROVO_A_JUSTIFICATIVA in str(documento_em_pdf.assinam(lida, "estudo_tecnico")) and "Sara Saúde" in str(documento_em_pdf.assinam(lida, "estudo_tecnico"))
    assert documento_em_pdf.APROVO_SEM_DISPUTA in str(documento_em_pdf.assinam(lida, "termo_de_referencia"))


# ---- a forma que muda depois de a compra já ter andado

def anda_ate(quem, compra, parada):  # noqa: F811
    """Do termo de referência até o momento `parada`, com o que já está escrito. A CCOAF e o jurídico respondem quando é a vez deles."""
    for _ in range(12):
        etapa, momento = onde(quem["central"], compra)
        if momento == parada or etapa == parada:
            return
        if momento in ("conferir", "corrigir"):
            por = "compras" if etapa == "edital" else "secretaria"
            r = andar(quem["central" if etapa == "edital" else "saude"], compra, etapa, "enviou", por)
        elif momento == "aprovar":
            r = andar(quem["central"], compra, etapa, "aprovou", "compras")
        else:
            r = liberar(quem, compra, momento, {"orcamento": "ha_dinheiro", "juridico": "favoravel", "autoridade": "autorizada"}[momento], numero="78/2026", texto="Pela legalidade.")
        assert r.get("feito") is True, (etapa, momento, r)
    raise AssertionError(f"a compra parou em {onde(quem['central'], compra)}")


TROCAS = [("licitacao", None, "emergencia", "O telhado caiu."), ("licitacao", None, "dispensa_por_valor", None), ("licitacao", None, "compra_por_ata", ATA), ("compra_por_ata", ATA, "licitacao", None)]


@pytest.mark.parametrize("parada", ["edital", "aprovacoes", "fim"])
@pytest.mark.parametrize(("de", "motivo_de", "para", "motivo"), TROCAS)
def test_a_forma_que_muda_depois_das_liberacoes_pede_cada_uma_de_novo_na_pagina(quem, site, parada, de, motivo_de, para, motivo):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    mudar(quem["saude"], compra, de, motivo_de)
    if de == "licitacao" or parada == "edital":
        ate(quem["saude"], quem["central"], compra, parada)
    else:
        ate(quem["saude"], quem["central"], compra, "edital")
        cola(quem, compra)
        anda_ate(quem, compra, {"aprovacoes": "aprovacoes", "fim": "pronto"}[parada])
    mudar(quem["saude"], compra, para, motivo)
    assert onde(quem["central"], compra)[0] == "termo-de-referencia" and etapas_da_compra.liberacoes(ler(quem["central"], compra)) == {}
    anda_ate(quem, compra, "orcamento")
    for qual in ("orcamento", "juridico", "autoridade"):
        pagina = site.pagina("central", "/liberacoes", f"processo={compra}")
        assert pagina.count('id="liberar"') == 1 and f'name="por" value="{qual}"' in pagina, qual
        if qual == "orcamento":
            liberar(quem, compra, "orcamento", "ha_dinheiro", numero="78/2026")
            if para == "licitacao":
                for tipo in ("edital", "minuta_do_contrato"):
                    escrever(quem["central"], compra, tipo)
            else:
                cola(quem, compra)
            anda_ate(quem, compra, "juridico")
        elif qual == "juridico":
            liberar(quem, compra, "juridico", "favoravel", texto="Pela legalidade.")
    assert set(etapas_da_compra.liberacoes(ler(quem["central"], compra))) == {"orcamento", "juridico"}


def test_a_dispensa_que_vira_licitacao_depois_da_ccoaf_pede_a_resposta_dela_de_novo(quem, site):  # noqa: F811
    compra = sem_estudo(quem)
    dispensa_ate(quem, compra, "edital")
    mudar(quem["central"], compra, "licitacao")
    escrever(quem["saude"], compra, "estudo_tecnico")
    anda_ate(quem, compra, "orcamento")
    assert 'name="resposta"' in site.pagina("central", "/liberacoes", f"processo={compra}")


def test_o_termo_que_volta_do_edital_com_a_mesma_forma_nao_pede_a_ccoaf_outra_vez(quem):  # noqa: F811
    """Quem troca a forma e desfaz antes de o termo ser aprovado não perde a resposta que já tinha."""
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "edital")
    mudar(quem["saude"], compra, "emergencia", "O telhado caiu.")
    mudar(quem["saude"], compra, "licitacao")
    assert set(etapas_da_compra.liberacoes(ler(quem["central"], compra))) == {"orcamento"}
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    andar(quem["central"], compra, "termo-de-referencia", "aprovou", "compras")
    assert onde(quem["central"], compra) == ("edital", "escrever")


@pytest.mark.parametrize("parada", ["requisicao", "edital", "fim"])
@pytest.mark.parametrize(("de", "motivo_de", "para", "motivo"), TROCAS)
def test_a_requisicao_e_o_termo_dizem_a_forma_que_a_tela_diz(quem, site, parada, de, motivo_de, para, motivo):  # noqa: F811
    ditos = {"licitacao": None, "emergencia": "em razão de emergência", "dispensa_por_valor": "em razão do valor", "compra_por_ata": "ata de registro de preços"}
    compra = abrir(quem["saude"], forma=None)
    mudar(quem["saude"], compra, de, motivo_de)
    ate(quem["saude"], quem["central"], compra, "edital" if parada == "fim" and de != "licitacao" else parada)
    mudar(quem["central"], compra, para, motivo)
    assert "refaz quando o termo de referência for aprovado" in site.pagina("saude", "/documento", f"processo={compra}&tipo=requisicao")
    do_termo = site.pagina("saude", "/documento", f"processo={compra}&tipo=termo_de_referencia")
    assert ("Por que esta compra segue sem licitação" in do_termo) is (para != "licitacao")
    anda_ate(quem, compra, "requisicao")
    texto = documento(quem["saude"], compra)[1]["motivo"]["texto"]
    assert [f for f, dito in ditos.items() if dito and dito in texto] == ([para] if ditos[para] else [])


def test_a_requisicao_corrigida_a_mao_troca_so_o_que_diz_da_forma(quem):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    mudar(quem["saude"], compra, "compra_por_ata", ATA)
    ate(quem["saude"], quem["central"], compra, "requisicao")
    motivo = documento(quem["saude"], compra)[1]["motivo"]
    certo("documento.corrigir_parte", usuario_id=quem["saude"], processo_id=compra, tipo="requisicao", ordem=2, sobre=motivo["id"], texto=f'Escrito à mão.\n\n{motivo["texto"]}')
    mudar(quem["saude"], compra, "licitacao")
    anda_ate(quem, compra, "requisicao")
    agora = documento(quem["saude"], compra)[1]["motivo"]
    assert agora["texto"].startswith("Escrito à mão.\n\n") and "Este texto é da parte 1 do estudo técnico." in agora["texto"] and "ata de registro" not in agora["texto"] and agora["por"] == "pessoa" and agora["avisos"]
    mudar(quem["saude"], compra, "emergencia", "O telhado caiu.")
    anda_ate(quem, compra, "requisicao")
    agora = documento(quem["saude"], compra)[1]["motivo"]["texto"]
    assert agora.startswith("Escrito à mão.") and agora.count("O telhado caiu") == 1


def test_a_forma_confirmada_pela_pessoa_nao_faz_a_compra_voltar(quem, valor):  # noqa: F811
    valor(100)
    compra = abrir(quem["saude"], forma=None)
    confirma_o_motivo(quem["saude"], compra)
    escolher(quem["saude"], compra)
    mudar(quem["saude"], compra, "dispensa_por_valor")
    certo("compra.justificar", usuario_id=quem["saude"], processo_id=compra, porque=PORQUE)
    responde(quem, compra)
    de_antes(compra)
    antes = onde(quem["saude"], compra)
    assert antes[0] == "pesquisa-de-precos" and mudar(quem["saude"], compra, "dispensa_por_valor")["mudou"] is True and onde(quem["saude"], compra) == antes


def test_a_requisicao_tem_um_valor_so_e_diz_quando_ele_passou_do_limite(quem, monkeypatch, banco):  # noqa: F811
    """O preço muda na etapa dos preços, depois de a justificativa ter sido aprovada."""
    from contato import redator_de_exemplo
    monkeypatch.setattr(pesquisa_de_precos, "pesquisar", redator_de_exemplo.precos_de_exemplo)
    for preco, total, passou in (("900", "R$ 1.800,00", False), ("90000", "R$ 180.000,00", True)):          # a que passou não chega à requisição
        compra = abrir(quem["saude"], forma=None)
        confirma_o_motivo(quem["saude"], compra)
        mudar(quem["saude"], compra, "dispensa_por_valor")
        escolher(quem["saude"], compra)
        itens = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"]
        banco.execute("UPDATE precos_achados_do_item SET conferido = true")
        banco.commit()
        assert ler(quem["saude"], compra)["precos"]["total"] == 21
        certo("compra.justificar", usuario_id=quem["saude"], processo_id=compra, porque=PORQUE)
        assert responde(quem, compra)["feito"] is True
        for empresa in ("Empresa D", "Empresa E", "Empresa F", "Empresa G"):
            certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=itens[0]["item_id"], acao="cotou", empresa=empresa, valor=preco, dia=db.agora_iso()[:10])
        andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
        andar(quem["central"], compra, "pesquisa-de-precos", "aprovou", "compras")
        if passou:
            assert onde(quem["saude"], compra) == PARADA and "recusado" in mudar(quem["saude"], compra, "dispensa_por_valor")
            continue
        escrever(quem["saude"], compra, "termo_de_referencia")
        anda_ate(quem, compra, "requisicao")
        partes = documento(quem["saude"], compra)[1]
        assert f"O valor estimado é {total}" in partes["motivo"]["texto"] and total in partes["itens"]["texto"] and "R$ 21,00" not in str(partes)


@pytest.mark.parametrize("texto", ["Reforma de cadeiras e longarinas", "Reforma de cadeiras da escola municipal", "Obras de arte para o museu", "Ampliação de licenças de software", "Construção de site institucional",
                                   "Engenharia de software", "Engenharia clínica", "Drenagem linfática", "Obra literária para as bibliotecas", "Ampliação da biblioteca virtual", "Ampliação da frota de veículos", "Reforma da unidade móvel",
                                   "Construção de banco de dados", "Recapeamento de pneus", "Assistência técnica de rastreador de veículos", "Manutenção de moto-bomba", "Manutenção de carro maca"])
def test_o_item_sem_codigo_que_so_parece_obra_usa_o_limite_menor(texto):
    assert not any(forma_da_compra.do_inciso_i([{"tipo": tipo, "codigo": None, "texto": texto}]) for tipo in (None, "servico"))


@pytest.mark.parametrize("texto", ["Reforma e ampliação da UBS", "Construção da nova creche", "Contratação de empresa para execução de obras de reforma da quadra", "Obra de pavimentação da rua Um", "Reforma elétrica da escola",
                                   "Construção de muro de arrimo", "Obras de drenagem pluvial", "Recapeamento asfáltico", "Demolição de prédio", "Reforma predial", "Empresa de engenharia para projeto", "Revisão da frota de caminhões"])
def test_a_obra_escrita_sem_codigo_usa_o_limite_do_inciso_i(texto):
    assert all(forma_da_compra.do_inciso_i([{"tipo": tipo, "codigo": None, "texto": texto}]) for tipo in (None, "servico"))


def test_cada_forma_encontra_o_que_foi_escrito_para_ela(quem):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "edital")
    for tipo in ("edital", "minuta_do_contrato"):
        escrever(quem["central"], compra, tipo)
    diz = lambda tipo="edital": [p["texto"] for p in certo("documento.ler", usuario_id=quem["central"], processo_id=compra, tipo=tipo)["partes"]]  # noqa: E731
    p = certo("documento.ler", usuario_id=quem["central"], processo_id=compra, tipo="edital")["partes"][0]
    certo("documento.corrigir_parte", usuario_id=quem["central"], processo_id=compra, tipo="edital", ordem=1, sobre=p["id"], texto="Corrigido à mão.")
    da_licitacao = diz()
    assert da_licitacao[0] == "Corrigido à mão."
    for forma, motivo in (("compra_por_ata", ATA), ("emergencia", "O telhado caiu.")):
        mudar(quem["saude"], compra, forma, motivo)
        assert diz() == []          # o edital não é o papel desta forma
        anda_ate(quem, compra, "edital")
        assert "[FALTA:" in diz()[0]
        p = certo("documento.ler", usuario_id=quem["central"], processo_id=compra, tipo="edital")["partes"][0]
        certo("documento.corrigir_parte", usuario_id=quem["central"], processo_id=compra, tipo="edital", ordem=1, sobre=p["id"], texto=f"Colado: {forma}.")
        mudar(quem["saude"], compra, "licitacao")
        anda_ate(quem, compra, "edital")
        assert diz() == da_licitacao and onde(quem["central"], compra) == ("edital", "conferir")
        p = certo("documento.ler", usuario_id=quem["central"], processo_id=compra, tipo="edital")["partes"][0]
        assert (p["por"], p["quem"]) == ("pessoa", "Carla Central")
    mudar(quem["saude"], compra, "compra_por_ata", ATA)
    anda_ate(quem, compra, "edital")
    assert diz() == ["Colado: compra_por_ata."]
    # escrever de novo abre uma versão com número livre, mesmo quando a que vale não é a de número maior
    mudar(quem["saude"], compra, "licitacao")
    anda_ate(quem, compra, "edital")
    novo = certo("documento.comecar", usuario_id=quem["central"], processo_id=compra, tipo="edital", de_novo=True)
    assert novo["chamar"] is True and novo["versao"] == 4
    assert certo("documento.partes", usuario_id=quem["central"], documento_id=novo["documento_id"], redator="Redator de teste", partes=[{"ordem": 1, "chave": "x", "titulo": "X"}])["parar"] is False


NOMES_DO_FIM = {"dispensa_por_valor": ("Aviso da Dispensa", "Contrato da Dispensa"), "fornecedor_unico": ("Justificativa da Inexigibilidade", "Contrato da Inexigibilidade"),
                "emergencia": ("Justificativa da Dispensa por Emergência", "Contrato da Compra por Emergência"), "compra_por_ata": ("Pedido de Compra pela Ata", "Contrato da Compra por Ata")}


@pytest.mark.parametrize("forma", NOMES_DO_FIM)
def test_o_papel_do_fim_tem_o_nome_do_que_ele_e_e_nunca_edital(quem, site, forma):  # noqa: F811
    from urllib.parse import unquote
    if forma == "compra_por_ata":
        compra = abrir(quem["saude"], forma=None)
        mudar(quem["saude"], compra, forma, ATA)
        ate(quem["saude"], quem["central"], compra, "edital")
    else:
        compra = sem_estudo(quem, forma, DIRETAS[forma])
        dispensa_ate(quem, compra, "edital")
    cola(quem, compra)
    assert "edital" not in ponto(quem["central"], compra)["falta"].lower()
    for tipo, nome in zip(("edital", "minuta_do_contrato"), NOMES_DO_FIM[forma], strict=True):
        assert nome in unquote(site.abre("central", "/documento/baixar", f"processo={compra}&tipo={tipo}")["headers"]["content-disposition"])
        parte = certo("documento.ler", usuario_id=quem["central"], processo_id=compra, tipo=tipo)["partes"][0]
        assert parte["titulo"].lower() == nome.lower()
        assert f"<h1>{parte['titulo']}</h1>" in site.pagina("central", "/documento", f"processo={compra}&tipo={tipo}") and parte["titulo"] in site.pagina("central", "/compra", f"processo={compra}")
    mudar(quem["saude"], compra, "licitacao")
    from contato import documento_em_pdf
    assert documento_em_pdf.nome_no_papel(ler(quem["saude"], compra), "edital") == "Edital"


@pytest.mark.parametrize(("forma", "motivo", "vem"), [("compra_por_ata", ATA, "juridico"), ("licitacao", None, "ressalvas")])
def test_o_parecer_com_correcoes_nao_vale_quando_a_forma_muda_com_a_compra_ja_no_termo(quem, banco, forma, motivo, vem):  # noqa: F811
    """A forma só confirmada não pede outro parecer."""
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "aprovacoes")
    andar(quem["central"], compra, "aprovacoes", "devolveu", "juridico", motivo="Falta o índice.", liberacao=papel("com_correcoes"))
    banco.execute("UPDATE andamento_da_compra SET feito_em = '2026-01-01T00:00:00-03:00' WHERE processo_id = %s AND por = 'juridico'", (compra,))          # a troca vem depois, e não no mesmo segundo
    if forma == "licitacao":          # a compra de antes, que já valia como licitação sem ninguém ter dito
        banco.execute("DELETE FROM campo_da_compra WHERE processo_id = %s AND campo = 'forma_da_compra'", (compra,))
    banco.commit()
    certo("documento.devolver_o_termo", usuario_id=quem["central"], processo_id=compra)
    if onde(quem["central"], compra)[0] == "edital":          # sem dado diferente, quem devolve é a pessoa, pela troca
        with acesso_do_piloto.acao_do_usuario(banco, quem["central"]) as a:
            compra_em_andamento._mover_em(a, quem["central"], compra, "devolucao", "termo-de-referencia", "O termo precisa de um acerto.")
    mudar(quem["saude"], compra, forma, motivo)
    assert onde(quem["central"], compra)[0] == "termo-de-referencia"
    anda_ate(quem, compra, "edital")
    if forma != "licitacao":
        cola(quem, compra)
    andar(quem["central"], compra, "edital", "enviou", "compras")
    assert onde(quem["central"], compra) == ("aprovacoes", vem)


# ---- a emergência: o estudo é dispensável, e o decreto não pede aprovação (832/2023, artigo 4º, § 1º, I, e § 2º, IV)

def test_a_emergencia_vai_direto_aos_precos_sem_ninguem_aprovar_e_o_motivo_vai_na_requisicao(quem, site):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    confirma_o_motivo(quem["saude"], compra)
    mudar(quem["saude"], compra, "emergencia", "A chuva derrubou o telhado.")
    escolher(quem["saude"], compra)
    lida = ler(quem["saude"], compra)
    assert onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir") and lida["andamentos"] == [] and etapas_da_compra.estado_do_documento(lida, "estudo_tecnico") == "dispensavel"
    etapas, documentos = (site.pagina("saude", "/compras", f"processo={compra}&painel={painel}") for painel in ("etapas", "documentos"))
    assert "Dispensado na emergência" in etapas and "ninguém precisa aprovar isso" in documentos and "Justificativa aprovada" not in documentos + site.pagina("saude", "/compra", f"processo={compra}")
    assert "A chuva derrubou o telhado" in site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")
    dispensa_ate(quem, compra, "requisicao")
    motivo = documento(quem["saude"], compra)[1]["motivo"]["texto"]
    assert "artigo 4º, § 2º, IV" in motivo and "A chuva derrubou o telhado" in motivo and "justificativa foi aprovada" not in motivo and "FALTA" not in motivo
    from contato import baixar_documentos, documento_em_pdf
    lida = ler(quem["saude"], compra)
    assert "estudo_tecnico" in baixar_documentos.prontos(lida) and documento_em_pdf.justificativa(lida).startswith(b"%PDF") and "prova" not in str(documento_em_pdf.assinam(lida, "estudo_tecnico"))


@pytest.mark.parametrize("parada", ["estudo-tecnico", "pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital"])
def test_a_dispensa_vira_emergencia_e_volta_e_so_a_dispensa_pede_aprovacao(quem, parada):  # noqa: F811
    if parada == "estudo-tecnico":
        compra = abrir(quem["saude"], forma=None)
        mudar(quem["saude"], compra, "dispensa_por_valor")
        confirma_o_motivo(quem["saude"], compra)
        escolher(quem["saude"], compra)
    else:
        compra = sem_estudo(quem)
        dispensa_ate(quem, compra, parada)
    mudar(quem["saude"], compra, "emergencia", "O telhado caiu.")
    na_emergencia = onde(quem["saude"], compra)[0]
    assert na_emergencia == ("pesquisa-de-precos" if parada in ("estudo-tecnico", "pesquisa-de-precos") else "termo-de-referencia")
    assert "O telhado caiu" in estudo_dispensado.justificativa(ler(quem["saude"], compra))
    mudar(quem["saude"], compra, "fornecedor_unico", MOTIVO)
    assert onde(quem["saude"], compra)[0] == "estudo-tecnico"
    if onde(quem["saude"], compra)[1] == "justificar":
        certo("compra.justificar", usuario_id=quem["saude"], processo_id=compra, porque=PORQUE)
    assert "O telhado caiu" not in estudo_dispensado.justificativa(ler(quem["saude"], compra)) and responde(quem, compra)["feito"] is True


def test_a_emergencia_sem_o_motivo_do_pedido_espera_por_ele_e_depois_segue_sozinha(quem, site):  # noqa: F811
    """Dos preços em diante os dados do pedido fecham, e a requisição ficaria para sempre com a falta do motivo."""
    compra = abrir(quem["saude"], forma=None)
    escolher(quem["saude"], compra)
    mudar(quem["saude"], compra, "emergencia", "O telhado caiu.")
    assert onde(quem["saude"], compra) == ("estudo-tecnico", "completar") and ponto(quem["saude"], compra)["vez"] == "secretaria"
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Falta confirmar o motivo do pedido." in pagina and f"/completar?processo={compra}" in pagina and "Baixar" not in site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico").split("<main")[-1]
    confirma_o_motivo(quem["saude"], compra)
    assert certo("compra.seguir_a_sugestao", usuario_id=quem["saude"], processo_id=compra)["andou"] is True and onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir")


def test_a_emergencia_que_vira_licitacao_passa_pelo_estudo(quem):  # noqa: F811
    compra = sem_estudo(quem, "emergencia", "O telhado caiu.")
    mudar(quem["saude"], compra, "licitacao")
    assert onde(quem["saude"], compra) == ("estudo-tecnico", "escrever")


def test_a_requisicao_corrigida_a_mao_nao_fica_com_o_texto_da_emergencia_quando_a_forma_muda(quem):  # noqa: F811
    compra = sem_estudo(quem, "emergencia", "O telhado caiu.")
    dispensa_ate(quem, compra, "requisicao")
    p = documento(quem["saude"], compra)[1]["motivo"]
    certo("documento.corrigir_parte", usuario_id=quem["saude"], processo_id=compra, tipo="requisicao", ordem=p["ordem"], sobre=p["id"], texto=p["texto"] + "\n\nA frase da pessoa.")
    mudar(quem["saude"], compra, "fornecedor_unico", MOTIVO)
    responde(quem, compra)
    anda_ate(quem, compra, "requisicao")
    texto = documento(quem["saude"], compra)[1]["motivo"]["texto"]
    assert "A frase da pessoa." in texto and "O telhado caiu" not in texto and "§ 2º, IV" not in texto and MOTIVO.rstrip(".") in texto


# ---- o papel do fim da compra sem licitação é colado pela pessoa, e o agente redator não mexe nele

@pytest.mark.parametrize(("forma", "motivo"), [("dispensa_por_valor", None), ("fornecedor_unico", MOTIVO), ("emergencia", "O telhado caiu."), ("compra_por_ata", ATA)])
def test_o_texto_colado_nao_vira_edital_de_pregao(quem, site, forma, motivo):  # noqa: F811
    if forma == "compra_por_ata":
        compra = abrir(quem["saude"], forma=None)
        mudar(quem["saude"], compra, forma, motivo)
        ate(quem["saude"], quem["central"], compra, "edital")
    else:
        compra = sem_estudo(quem, forma, motivo)
        dispensa_ate(quem, compra, "edital")
    cola(quem, compra)
    for tipo in ("edital", "minuta_do_contrato"):
        antes = certo("documento.ler", usuario_id=quem["central"], processo_id=compra, tipo=tipo)
        p = antes["partes"][0]
        pagina = site.pagina("central", "/documento", f"processo={compra}&tipo={tipo}")
        assert "Corrigir" in pagina and "Escrever de novo" not in pagina and "Escrever tudo de novo" not in pagina and "mandar escrever a parte de novo" not in pagina
        comum = {"usuario_id": quem["central"], "processo_id": compra, "tipo": tipo, "sobre": p["id"]}
        assert "o sistema ainda nao escreve" in chamar("documento.escrever_parte_de_novo", ordem=p["ordem"], **comum)["resultado"]["recusado"]
        assert "o sistema ainda nao escreve" in chamar("documento.comecar", de_novo=True, **comum)["resultado"]["recusado"]
        depois = certo("documento.ler", usuario_id=quem["central"], processo_id=compra, tipo=tipo)
        assert depois["partes"] == antes["partes"] and depois["documento"]["id"] == antes["documento"]["id"] and depois["documento"]["estado"] == "pronto"


def test_a_licitacao_continua_com_os_dois_botoes(quem, site):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "edital")
    escrever(quem["central"], compra, "edital")
    pagina = site.pagina("central", "/documento", f"processo={compra}&tipo=edital")
    assert "Escrever de novo" in pagina and "Escrever tudo de novo" in pagina


def test_a_dotacao_da_compra_sem_licitacao_nao_fala_em_edital(quem):  # noqa: F811
    compra = sem_estudo(quem)
    dispensa_ate(quem, compra, "requisicao")
    textos = " ".join(p["texto"] or "" for p in documento(quem["saude"], compra)[1].values())
    assert "confirma a dotação antes de a compra seguir" in textos and "edital" not in textos


def test_na_dispensa_o_motivo_sai_uma_vez_e_a_etapa_7_nao_fala_em_edital(quem, site):  # noqa: F811
    compra = sem_estudo(quem)
    dispensa_ate(quem, compra, "edital")
    texto = documento(quem["saude"], compra)[1]["motivo"]["texto"]
    assert texto.count(DO_PEDIDO.rstrip(".")) == 1 and "Esta compra pede" in texto and "O motivo do pedido" not in texto
    pagina = site.pagina("central", "/documento", f"processo={compra}&tipo=edital")
    assert "O aviso da dispensa só segue para o parecer com estes dados preenchidos." in pagina and "O edital só segue" not in pagina


def test_a_quantidade_que_sobe_depois_barra_a_dispensa_ja_escolhida(quem, monkeypatch, banco):  # noqa: F811
    """Com os preços de verdade do banco, e não com o total posto à mão."""
    from contato import redator_de_exemplo
    monkeypatch.setattr(pesquisa_de_precos, "pesquisar", redator_de_exemplo.precos_de_exemplo)
    compra = abrir(quem["saude"], forma=None)
    confirma_o_motivo(quem["saude"], compra)
    mudar(quem["saude"], compra, "dispensa_por_valor")
    escolher(quem["saude"], compra)
    certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)
    banco.execute("UPDATE precos_achados_do_item SET conferido = true")
    banco.commit()
    lida = ler(quem["saude"], compra)
    assert lida["precos"]["total"] < LIMITE and onde(quem["saude"], compra) != PARADA
    itens = [{"item_id": i["id"], **{k: i[k] for k in ("tipo", "codigo", "texto", "unidade")}, "quantidade": "90000"} for i in lida["itens"]]
    assert certo("compra.trocar_item", usuario_id=quem["saude"], processo_id=compra, itens=itens)["trocou"]
    escolher(quem["saude"], compra)
    certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)
    banco.execute("UPDATE precos_achados_do_item SET conferido = true")
    banco.commit()
    assert ler(quem["saude"], compra)["precos"]["total"] > LIMITE and onde(quem["saude"], compra) == PARADA
    assert "recusado" in mudar(quem["saude"], compra, "dispensa_por_valor")
