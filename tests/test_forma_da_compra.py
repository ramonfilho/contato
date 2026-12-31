"""A forma da compra (contato/forma_da_compra.py): o sistema sugere pelo valor, o servidor muda em qualquer etapa, e a compra segue pelas etapas que a forma pede (migração 0076)."""
from decimal import Decimal

import pytest

from contato import (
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
from tests.test_requisicao_e_liberacoes import documento, liberar
from tests.test_tela_da_compra import site  # noqa: F401

LIMITE = forma_da_compra.limite({})[0]
MOTIVO = "Só o fabricante vende a peça original, com carta de exclusividade."
DIRETAS = {"dispensa_por_valor": None, "fornecedor_unico": MOTIVO, "emergencia": "A chuva derrubou o telhado da unidade."}
ATA = "Ata 12/2026, da Secretaria de Administração"


def mudar(usuario, compra, forma, motivo=None, **mais):
    return certo("compra.mudar_a_forma", usuario_id=usuario, processo_id=compra, forma=forma, **({"motivo": motivo} if motivo else {}), **mais)


def ler(usuario, compra):
    return certo("compra.ler", usuario_id=usuario, processo_id=compra)


def onde(usuario, compra):
    s = ponto(usuario, compra)
    return s["etapa"], s["momento"]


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
    assert forma_da_compra.do_inciso_i(do_i) and not forma_da_compra.do_inciso_i([*do_i, do_ii[0]]) and not forma_da_compra.do_inciso_i([])


def test_a_reforma_acima_do_inciso_ii_e_abaixo_do_i_segue_como_dispensa_com_o_inciso_certo_no_papel(quem, valor):  # noqa: F811
    valor(LIMITE + 1)
    r = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "1", "texto": "Reforma da unidade de saúde", "unidade": "serviço"}])["id"]
    comum = abrir(quem["saude"], forma=None)
    certo("compra.anotar_a_obra", usuario_id=quem["saude"], processo_id=r, campos={"valor_da_planilha": str(LIMITE + 1)})          # na obra, o valor é o da planilha da engenharia
    da_reforma, da_comum = (forma_da_compra.da_compra(ler(quem["saude"], c)) for c in (r, comum))
    assert (da_reforma["forma"], da_comum["forma"]) == ("dispensa_por_valor", "licitacao") and "obra, serviço de engenharia e manutenção de veículo" in da_reforma["porque"]
    assert "artigo 75, I)" in forma_da_compra.razao(ler(quem["saude"], r)) and "R$ 137.634,36" in forma_da_compra.razao(ler(quem["saude"], r), 2027)
    mudar(quem["saude"], comum, "dispensa_por_valor")
    assert "artigo 75, II)" in forma_da_compra.razao(ler(quem["saude"], comum))


def test_sem_o_preco_firme_de_todos_os_itens_nao_ha_sugestao():
    dois = {"total": Decimal("100.00"), "itens": [*precos(100)["itens"], *precos(None, falta="sem_preco")["itens"]]}
    for incerto in (None, {"total": Decimal("0.00"), "itens": []}, dois, precos(100, provisorio=True), precos(100, falta="medida")):
        assert forma_da_compra.sugestao({"precos": incerto}) is None
    assert forma_da_compra.sugestao({"precos": precos(100, falta="justificativa")})[0] == "dispensa_por_valor"      # tem preço, e só falta dizer por que são poucos


# ---- a compra que ninguém mexe

def test_a_compra_pequena_passa_do_estudo_sozinha_quando_o_preco_sai(quem, valor):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    escolher(quem["saude"], compra)
    seguir = lambda pessoa="saude": certo("compra.seguir_a_sugestao", usuario_id=quem[pessoa], processo_id=compra)["andou"]  # noqa: E731
    for total, como in ((LIMITE, {}), (None, {"falta": "sem_preco"}), (100, {"provisorio": True})):
        valor(total, **como)
        assert not seguir() and onde(quem["saude"], compra) == ("estudo-tecnico", "escrever")
    valor(LIMITE - 1)
    assert not seguir("central") and seguir() and not seguir()          # quem faz a parte da secretaria é ela, e a segunda vez não anda de novo
    lida = ler(quem["saude"], compra)
    assert onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir") and lida["forma"] == {"do_sistema": "dispensa_por_valor"}
    assert etapas_da_compra.estado_do_documento(lida, "estudo_tecnico") == "sem_estudo" and forma_da_compra.da_compra(lida)["escolha"] is None


def test_com_o_preco_ja_pronto_a_escolha_do_modelo_leva_direto_aos_precos(quem, valor):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    valor(100)
    escolher(quem["saude"], compra)
    assert onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir")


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


def test_a_dispensa_vai_ate_o_fim_com_a_justificativa_aprovada_e_nunca_com_edital_de_pregao(quem):  # noqa: F811
    compra = abrir(quem["saude"], forma="dispensa_por_valor")
    escolher(quem["saude"], compra)
    assert onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir")
    dispensa_ate(quem, compra, "edital")
    lida = ler(quem["central"], compra)
    aprovada = next(a["justificativa"] for a in lida["andamentos"] if a["etapa"] == "termo-de-referencia" and a["acao"] == "aprovou")
    assert "2 unidade de cadeira de rodas" in aprovada and "R$ 220,00" in aprovada and "artigo 4º, § 1º, I" in aprovada and "certifica que a compra não foi dividida" in aprovada
    assert estudo_dispensado.justificativa(lida) == aprovada and aprovada in documento(quem["saude"], compra)[1]["motivo"]["texto"]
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
        compra = abrir(quem["saude"], forma=None)
        escolher(quem["saude"], compra)
        mudar(quem["saude"], compra, forma, motivo)
        texto = estudo_dispensado.justificativa(ler(quem["saude"], compra))
        assert "832/2023" in texto and (motivo or "").rstrip(".") in texto
        textos.add(texto)
    assert len(textos) == 3


@pytest.mark.parametrize("pessoa", ["saude", "central"])
def test_a_compra_por_ata_continua_com_o_estudo(quem, valor, pessoa):  # noqa: F811
    """Nenhuma norma diz que a ata dispensa o estudo, e a ata pode nascer sem licitação (Decreto 846/2023, artigo 17)."""
    valor(100)
    antes_do_modelo, sem_estudo = abrir(quem["saude"], forma=None), abrir(quem["saude"], forma="dispensa_por_valor")
    mudar(quem[pessoa], antes_do_modelo, "compra_por_ata", ATA)
    for compra in (antes_do_modelo, sem_estudo):
        escolher(quem["saude"], compra)
    mudar(quem[pessoa], sem_estudo, "compra_por_ata", ATA)
    for compra in (antes_do_modelo, sem_estudo):
        assert certo("compra.seguir_a_sugestao", usuario_id=quem["saude"], processo_id=compra) == {"andou": False}
        assert onde(quem["saude"], compra) == ("estudo-tecnico", "escrever")
        texto = estudo_dispensado.justificativa(ler(quem["saude"], compra))
        assert ATA in texto and "licitação" not in texto and "832/2023" not in texto


def test_a_ata_com_o_estudo_aprovado_fecha_sem_edital_de_pregao(quem):  # noqa: F811
    compra = abrir(quem["saude"], forma="compra_por_ata")
    ate(quem["saude"], quem["central"], compra, "edital")
    lida = ler(quem["central"], compra)
    assert onde(quem["central"], compra) == ("edital", "conferir") and lida["documentos"]["edital"]["redator"].endswith("compra por ata") and etapas_da_compra.estado_do_documento(lida, "estudo_tecnico") == "aprovado"


def test_o_valor_que_passa_do_limite_no_fechamento_traz_o_estudo_e_depois_vai_direto_ao_termo(quem, valor):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    valor(100)
    escolher(quem["saude"], compra)
    com_precos(quem["saude"], compra)
    valor(LIMITE)
    vale = forma_da_compra.da_compra(ler(quem["saude"], compra))
    assert vale["forma"] == vale["sugestao"] == "licitacao" and "passou do limite" in vale["aviso"]
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "aprovou", "compras")
    lida = ler(quem["saude"], compra)
    assert onde(quem["saude"], compra) == ("estudo-tecnico", "escrever") and "passa pelo estudo técnico" in lida["movimentos"][-1]["motivo"] and lida["forma"]["do_sistema"] == "licitacao"
    assert certo("compra.seguir_a_sugestao", usuario_id=quem["saude"], processo_id=compra) == {"andou": False}
    escrever(quem["saude"], compra, "estudo_tecnico")
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")
    assert onde(quem["saude"], compra) == ("termo-de-referencia", "escrever")       # o valor já estava fechado, e ninguém envia os preços de novo


def test_o_preco_que_mudou_depois_de_fechado_e_conferido_de_novo(quem, valor):  # noqa: F811
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    mudar(quem["saude"], compra, "dispensa_por_valor")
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
@pytest.mark.parametrize("parada", ["modelo", "estudo-tecnico", "pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital", "aprovacoes", "fim"])
def test_a_licitacao_vira_dispensa_em_cada_etapa_e_o_estudo_escrito_nao_se_perde(quem, parada, pessoa):  # noqa: F811
    compra = abrir(quem["saude"])
    if parada != "modelo":
        ate(quem["saude"], quem["central"], compra, parada)
    antes = ler(quem["saude"], compra)
    assert mudar(quem[pessoa], compra, "dispensa_por_valor")["mudou"] is True
    lida = ler(quem["saude"], compra)
    assert (lida["forma"]["escolha"]["valor"], lida["forma"]["escolha"]["usuario_id"]) == ("dispensa_por_valor", quem[pessoa]) and lida["forma"]["escolha"]["gravado_em"]
    # com o estudo aprovado, só a justificativa nova é aprovada, junto com o termo
    vai = {"modelo": "modelo", "estudo-tecnico": "pesquisa-de-precos", "pesquisa-de-precos": "pesquisa-de-precos"}.get(parada, "termo-de-referencia")
    assert onde(quem["saude"], compra)[0] == vai
    assert {t: d["id"] for t, d in antes["documentos"].items()}.items() <= {t: d["id"] for t, d in lida["documentos"].items()}.items()
    assert etapas_da_compra.estado_do_documento(lida, "estudo_tecnico") == {"modelo": "nao", "estudo-tecnico": "sem_estudo"}.get(parada, "aprovado")


@pytest.mark.parametrize("pessoa", ["saude", "central"])
@pytest.mark.parametrize("parada", ["pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital"])
def test_a_dispensa_vira_licitacao_em_cada_etapa_e_guarda_o_que_ja_foi_feito(quem, parada, pessoa):  # noqa: F811
    compra = abrir(quem["saude"], forma="dispensa_por_valor")
    escolher(quem["saude"], compra)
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


def test_a_licitacao_que_era_dispensa_escreve_o_edital_de_verdade_e_a_volta_encontra_o_que_foi_colado(quem):  # noqa: F811
    compra = abrir(quem["saude"], forma="dispensa_por_valor")
    escolher(quem["saude"], compra)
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


def test_a_escolha_da_pessoa_fica_quando_o_valor_passa_do_limite_com_o_aviso(quem, valor):  # noqa: F811
    compra = abrir(quem["saude"], forma="dispensa_por_valor")
    escolher(quem["saude"], compra)
    com_precos(quem["saude"], compra)
    valor(LIMITE)
    vale = forma_da_compra.da_compra(ler(quem["saude"], compra))
    assert (vale["forma"], vale["sugestao"]) == ("dispensa_por_valor", "licitacao") and "passou do limite" in vale["aviso"]
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "aprovou", "compras")
    assert onde(quem["saude"], compra) == ("termo-de-referencia", "escrever")
    assert "O valor não fica abaixo dele" in estudo_dispensado.justificativa(ler(quem["saude"], compra))


def test_o_termo_nao_e_aprovado_com_uma_justificativa_que_quem_aprova_nao_leu(quem):  # noqa: F811
    compra = abrir(quem["saude"], forma="dispensa_por_valor")
    escolher(quem["saude"], compra)
    dispensa_ate(quem, compra, "termo-de-referencia")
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
    assert (vale["forma"], vale["sugestao"], vale["aviso"]) == ("licitacao", "dispensa_por_valor", "") and estudo_dispensado.justificativa(lida) == ""
    escrever(quem["saude"], compra, "termo_de_referencia")
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    assert andar(quem["central"], compra, "termo-de-referencia", "aprovou", "compras")["feito"] is True and etapas_da_compra.estado_do_documento(ler(quem["saude"], compra), "estudo_tecnico") == "aprovado"


# ---- as telas

def test_a_pagina_mostra_a_sugestao_com_o_motivo_e_muda_sem_sair_dela(quem, site, valor):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    assert "O valor ainda não está pronto" in site.pagina("saude", "/compra", f"processo={compra}")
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


def test_o_preparo_dos_precos_avisa_a_pagina_de_que_a_compra_andou(quem, site, valor):  # noqa: F811
    compra = abrir(quem["saude"], forma=None)
    escolher(quem["saude"], compra)
    valor(100)
    assert '"andou": true' in site.abre("saude", "/precos", f"processo={compra}&prepara=1")["body"].replace('"andou":true', '"andou": true')
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Conferir os preços" in pagina and "A compra segue sem ele" in pagina and "Escrever o estudo técnico" not in pagina and "Completar o pedido" in pagina


def test_as_paginas_do_estudo_e_do_termo_mostram_a_justificativa(quem, site):  # noqa: F811
    compra = abrir(quem["saude"], forma="dispensa_por_valor")
    escolher(quem["saude"], compra)
    assert estudo_dispensado.SEM_NENHUM in site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")
    dispensa_ate(quem, compra, "termo-de-referencia")
    escrever(quem["saude"], compra, "termo_de_referencia")
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    do_termo = site.pagina("central", "/documento", f"processo={compra}&tipo=termo_de_referencia")
    assert estudo_dispensado.APROVA_JUNTO in do_termo and "artigo 75, II" in do_termo and 'name="visto"' in do_termo
    r = site.abre("central", "/documento", campos={"processo": str(compra), "tipo": "termo_de_referencia", "acao": "aprovou", "por": "compras", "etapa": "termo-de-referencia", "visto": "licitacao:0"})
    assert "feito=andou" in r["headers"]["location"] and onde(quem["central"], compra) == ("termo-de-referencia", "aprovar")


def test_a_migracao_guarda_o_texto_so_na_aprovacao_do_termo(quem, banco):  # noqa: F811
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    with pytest.raises(Exception, match="a_resposta_e_de_quem_libera"):
        banco.execute("INSERT INTO andamento_da_compra (processo_id, etapa, acao, por, texto, usuario_id, feito_em) VALUES (%s, 'estudo-tecnico', 'aprovou', 'compras', 'x', %s, %s)", (compra, quem["central"], db.agora_iso()))


def test_a_justificativa_sai_em_pdf_no_lugar_do_estudo_e_so_e_final_depois_do_termo_aprovado(quem):  # noqa: F811
    from contato import baixar_documentos, documento_em_pdf
    compra = abrir(quem["saude"], forma="dispensa_por_valor")
    escolher(quem["saude"], compra)
    dispensa_ate(quem, compra, "termo-de-referencia")
    lida = ler(quem["saude"], compra)
    assert documento_em_pdf.nome_no_papel(lida, "estudo_tecnico") == documento_em_pdf.JUSTIFICATIVA and documento_em_pdf.e_rascunho(lida, "estudo_tecnico") and "estudo_tecnico" not in baixar_documentos.prontos(lida)
    escrever(quem["saude"], compra, "termo_de_referencia")
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    andar(quem["central"], compra, "termo-de-referencia", "aprovou", "compras")
    lida = ler(quem["saude"], compra)
    assert "estudo_tecnico" in baixar_documentos.prontos(lida) and documento_em_pdf.justificativa(lida).startswith(b"%PDF") and "Justificativa da compra sem estudo novo" in baixar_documentos.bloco_de_baixar("", lida)
    assert documento_em_pdf.APROVO_SEM_DISPUTA in str(documento_em_pdf.assinam(lida, "termo_de_referencia"))
