"""O estudo e o termo nascem sozinhos e acompanham a forma, o pedido e os preços (contato/nascimento_do_documento.py), pela função do banco, com o usuário restrito, como na nuvem."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from contato import documentos_do_processo, envio_unico, escrita_da_compra, nascimento_do_documento, tela_do_documento
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco
from tests.test_compra_em_andamento import abrir, andar, banco, certo, com_precos, escolher, papel, piloto, quem  # noqa: F401
from tests.test_forma_da_compra import _banco_do_teste, ler, mudar, onde, sem_estudo  # noqa: F401
from tests.test_redator_na_nuvem import CopiasDaFuncaoDoBanco, _juntos

ESTUDO, TERMO = escrita_da_compra.NA_ORDEM
PARTES = [{"ordem": 1, "chave": "objeto", "titulo": "Objeto"}, {"ordem": 2, "chave": "prazo", "titulo": "Prazo"}, {"ordem": 3, "chave": "sancoes", "titulo": "Sanções"}]
DELA = "O prazo é de 12 dias, como a unidade pediu."


@pytest.fixture(params=escrita_da_compra.VERSOES)
def ligada(request, monkeypatch):
    monkeypatch.setenv(escrita_da_compra.VARIAVEL_DA_VERSAO, request.param)


@pytest.fixture
def uma_ligada(monkeypatch):
    monkeypatch.setenv(escrita_da_compra.VARIAVEL_DA_VERSAO, "sem_ia")


@pytest.fixture
def cada_um_com_a_sua_conexao(monkeypatch):
    copias = CopiasDaFuncaoDoBanco()
    monkeypatch.setattr(compras_banco, "_abrir", copias.abrir)
    monkeypatch.setattr(compras_banco, "_soltar", copias.soltar)
    yield
    copias.fechar()


def conferir_precos(usuario, compra):
    """O preparo dos preços terminou. Aqui nenhum item tem preço comparável, e quem resolve isso é a pessoa, na etapa dos preços (com_precos)."""
    for item in certo("precos.ler", usuario_id=usuario, processo_id=compra)["itens"]:
        assert certo("precos.guardar", usuario_id=usuario, processo_id=compra, item_id=item["item_id"], sem_comparacao="Este serviço é feito para um contrato só.")["pronto"] is True


def gravar(usuario, novo, texto="Texto do sistema.", partes=PARTES):
    """O que quem escreve faz, seja qual for a versão."""
    dele = {"usuario_id": usuario, "documento_id": novo["documento_id"]}
    lista = certo("documento.partes", **dele, redator="Versão de teste", partes=partes)["partes"]
    for p in partes:
        certo("documento.gravar_parte", **dele, ordem=p["ordem"], estado="escrevendo")
        certo("documento.gravar_parte", **dele, ordem=p["ordem"], estado="pronta", texto=texto)
    assert certo("documento.terminar", **dele)["terminou"] is True
    return lista


def documento(usuario, compra, tipo):
    return certo("documento.ler", usuario_id=usuario, processo_id=compra, tipo=tipo)


def corrigir(usuario, compra, tipo, ordem=2, texto=DELA):
    p = documento(usuario, compra, tipo)["partes"][ordem - 1]
    assert certo("documento.corrigir_parte", usuario_id=usuario, processo_id=compra, tipo=tipo, ordem=ordem, texto=texto, sobre=p["id"])["gravada"] is True


def abrir_a_pagina(usuario, compra, tipo):
    return certo("documento.retomar", usuario_id=usuario, processo_id=compra, tipo=tipo)


def quantos(banco):  # noqa: F811
    return banco.execute("SELECT count(*) AS n FROM documento_do_processo").fetchone()["n"]


def no_estudo(quem, forma="licitacao"):  # noqa: F811
    """A compra com modelo e preços prontos, e o estudo que nasceu."""
    compra = abrir(quem["saude"], forma=forma)
    conferir_precos(quem["saude"], compra)
    return compra, escolher(quem["saude"], compra)["escrever"]


def enviar_e_aprovar(quem, compra, etapa):  # noqa: F811
    if etapa == "pesquisa-de-precos":
        com_precos(quem["saude"], compra)
    assert andar(quem["saude"], compra, etapa, "enviou", "secretaria")["feito"] is True
    r = andar(quem["central"], compra, etapa, "aprovou", "compras")
    assert r["feito"] is True
    return r


def no_termo(quem):  # noqa: F811
    compra, estudo = no_estudo(quem)
    gravar(quem["saude"], estudo)
    enviar_e_aprovar(quem, compra, "estudo-tecnico")
    return compra, enviar_e_aprovar(quem, compra, "pesquisa-de-precos")["escrever"]


# ---- desligada

def test_desligada_nada_nasce_e_as_respostas_sao_as_de_hoje(quem, banco, monkeypatch):  # noqa: F811
    monkeypatch.delenv(escrita_da_compra.VARIAVEL_DA_VERSAO, raising=False)
    monkeypatch.setattr(nascimento_do_documento, "nascer_ja", lambda *_a, **_k: None if not escrita_da_compra.versao() else pytest.fail("a conta rodou"))
    compra = abrir(quem["saude"])
    conferir_precos(quem["saude"], compra)
    assert set(escolher(quem["saude"], compra)) == {"id", "origem", "chave_compra"}
    assert certo("compra.seguir_a_sugestao", usuario_id=quem["saude"], processo_id=compra) == {"andou": False}
    assert set(mudar(quem["saude"], compra, "compra_por_ata")) == {"mudou", "situacao"} and onde(quem["saude"], compra) == ("estudo-tecnico", "escrever")
    assert "recusado" in abrir_a_pagina(quem["saude"], compra, ESTUDO)
    novo = certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo=ESTUDO)
    gravar(quem["saude"], novo)
    assert "reescrito" not in documento(quem["saude"], compra, ESTUDO)["documento"]
    assert set(enviar_e_aprovar(quem, compra, "estudo-tecnico")) == {"feito", "situacao"} and set(enviar_e_aprovar(quem, compra, "pesquisa-de-precos")) == {"feito", "situacao"}
    assert onde(quem["saude"], compra) == ("termo-de-referencia", "escrever") and quantos(banco) == 1
    assert banco.execute("SELECT count(*) AS n FROM ficha_da_compra").fetchone()["n"] == 0
    gravar(quem["saude"], certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo=TERMO))
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    mudar(quem["saude"], compra, "licitacao")
    assert onde(quem["saude"], compra) == ("termo-de-referencia", "aprovar") and quantos(banco) == 2          # o termo velho continua com quem aprova, como hoje


# ---- quando nasce

def test_o_estudo_nasce_com_o_que_vier_por_ultimo_e_o_termo_quando_o_valor_fecha(quem, ligada, banco):  # noqa: F811
    compra, estudo = no_estudo(quem)          # os preços já estavam prontos, e o modelo veio depois
    assert (estudo["tipo"], estudo["porque"]) == (ESTUDO, "") and onde(quem["saude"], compra) == ("estudo-tecnico", "escrevendo")
    outra = abrir(quem["saude"])
    assert "escrever" not in escolher(quem["saude"], outra)          # sem preço nenhum
    conferir_precos(quem["saude"], outra)
    assert certo("compra.seguir_a_sugestao", usuario_id=quem["saude"], processo_id=outra)["escrever"]["tipo"] == ESTUDO
    gravar(quem["saude"], estudo)
    assert "escrever" not in enviar_e_aprovar(quem, compra, "estudo-tecnico")
    termo = enviar_e_aprovar(quem, compra, "pesquisa-de-precos")["escrever"]          # quem fechou o valor foi o setor de compras, e o documento nasce no nome dele
    assert termo["tipo"] == TERMO and ler(quem["saude"], compra)["documentos"][TERMO]["usuario_id"] == quem["central"]
    gravar(quem["central"], termo)
    assert onde(quem["saude"], compra) == ("termo-de-referencia", "conferir")


def test_a_compra_sem_estudo_vai_ao_termo_e_a_licitacao_que_volta_ao_estudo_reescreve_o_termo(quem, uma_ligada):  # noqa: F811
    compra = sem_estudo(quem)
    gravar(quem["central"], enviar_e_aprovar(quem, compra, "pesquisa-de-precos")["escrever"])
    r = mudar(quem["saude"], compra, "licitacao")
    assert r["escrever"]["tipo"] == ESTUDO and r["situacao"]["etapa"] == "estudo-tecnico"
    gravar(quem["saude"], r["escrever"])
    termo = enviar_e_aprovar(quem, compra, "estudo-tecnico")["escrever"]          # o valor já estava fechado, e a compra vai direto ao termo
    assert termo["tipo"] == TERMO and "a forma da compra mudou" in termo["porque"] and "o estudo técnico mudou" in termo["porque"]
    assert ler(quem["saude"], compra)["documentos"][TERMO]["versao"] == 2


def test_em_obra_nada_nasce_e_a_que_deixa_de_ser_obra_ganha_o_estudo(quem, uma_ligada, banco):  # noqa: F811
    compra = abrir(quem["saude"])
    conferir_precos(quem["saude"], compra)
    assert "escrever" not in certo("compra.mudar_o_tipo", usuario_id=quem["saude"], processo_id=compra, tipo="obra")
    assert not escolher(quem["saude"], compra).get("escrever") and abrir_a_pagina(quem["saude"], compra, ESTUDO)["chamar"] is False and quantos(banco) == 0
    comum = certo("compra.mudar_o_tipo", usuario_id=quem["saude"], processo_id=compra, tipo="compra_comum")
    if ler(quem["saude"], compra)["modelo"] is None:          # a obra não escolhe modelo
        comum = escolher(quem["saude"], compra)
    assert comum["escrever"]["tipo"] == ESTUDO


def test_o_termo_que_ja_existe_nao_e_reescrito_quando_a_compra_vira_obra(quem, uma_ligada, banco):  # noqa: F811
    compra, termo = no_termo(quem)
    gravar(quem["central"], termo)
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    certo("compra.mudar_o_tipo", usuario_id=quem["saude"], processo_id=compra, tipo="obra", ciente=True)
    antes = quantos(banco)
    assert "escrever" not in mudar(quem["saude"], compra, "compra_por_ata") and quantos(banco) == antes


# ---- uma vez só

def test_dois_cliques_e_duas_pessoas_ao_mesmo_tempo_abrem_um_documento_so(quem, uma_ligada, banco, cada_um_com_a_sua_conexao):  # noqa: F811
    compra = abrir(quem["saude"])
    conferir_precos(quem["saude"], compra)
    feitos = _juntos(*[lambda: escolher(quem["saude"], compra)] * 2, lambda: certo("compra.seguir_a_sugestao", usuario_id=quem["central"], processo_id=compra),
                     lambda: abrir_a_pagina(quem["saude"], compra, ESTUDO))
    assert quantos(banco) == 1 and sum(bool(f.get("escrever")) or f.get("chamar") is True for f in feitos) == 1
    novo = ler(quem["saude"], compra)["documentos"][ESTUDO]
    gravar(quem["saude"], {"documento_id": novo["id"]})
    mudancas = _juntos(lambda: mudar(quem["saude"], compra, "compra_por_ata"), lambda: mudar(quem["central"], compra, "compra_por_ata"))
    assert sorted(m["mudou"] for m in mudancas) == [False, True] and quantos(banco) == 2


def test_o_mesmo_envio_repetido_nao_manda_escrever_outra_vez(quem, uma_ligada, banco):  # noqa: F811
    compra = abrir(quem["saude"])
    conferir_precos(quem["saude"], compra)
    dados = dict(usuario_id=quem["saude"], processo_id=compra, tipo=ESTUDO, origem="sem_modelo", mostradas=[], texto_buscado="cadeira de rodas", envio="3f1c9a52-7b0e-4f6d-9c1a-aa0000000009")
    primeira = certo("compras_para_escolher.escolher", **dados)
    assert primeira.pop("escrever") and certo("compras_para_escolher.escolher", **dados) == primeira and quantos(banco) == 1
    assert "compras_para_escolher.escolher" in envio_unico.GRAVACOES


# ---- as voltas, e o texto da pessoa

def test_a_forma_muda_antes_do_envio_e_o_texto_da_pessoa_vai_junto(quem, ligada):  # noqa: F811
    compra, estudo = no_estudo(quem)
    gravar(quem["saude"], estudo)
    corrigir(quem["saude"], compra, ESTUDO)
    corrigir(quem["saude"], compra, ESTUDO, 3, "As sanções que a secretaria escreveu.")
    era = documento(quem["saude"], compra, ESTUDO)["partes"][1]
    novo = mudar(quem["central"], compra, "compra_por_ata")["escrever"]
    assert novo["porque"] == "a forma da compra mudou" and onde(quem["saude"], compra) == ("estudo-tecnico", "escrevendo")
    assert certo("documento.gravar_parte", usuario_id=quem["saude"], documento_id=estudo["documento_id"], ordem=1, estado="pronta", texto="Atrasado.")["parar"] is True
    # a versão nova tem outra ordem, e não tem mais as sanções
    outras = [{"ordem": 1, "chave": "prazo", "titulo": "Prazos"}, {"ordem": 2, "chave": "objeto", "titulo": "Objeto"}]
    assert [p["estado"] for p in gravar(quem["central"], novo, "Texto novo.", outras)] == ["pronta", "fila"]
    lido = documento(quem["saude"], compra, ESTUDO)
    assert [(p["texto"], p["por"]) for p in lido["partes"]] == [(DELA, "pessoa"), ("Texto novo.", "sistema")]
    assert (lido["partes"][0]["quem"], lido["partes"][0]["gravada_em"]) == ("Sara Saúde", era["gravada_em"])          # quem mudou a forma não vira autora da correção
    assert lido["documento"]["reescrito"] == {"porque": "a forma da compra mudou", "fora": [{"titulo": "Sanções", "texto": "As sanções que a secretaria escreveu."}]}


def test_duas_mudancas_seguidas_nao_perdem_o_que_a_pessoa_corrigiu(quem, uma_ligada):  # noqa: F811
    compra, estudo = no_estudo(quem)
    gravar(quem["saude"], estudo)
    corrigir(quem["saude"], compra, ESTUDO)
    mudar(quem["central"], compra, "compra_por_ata")          # muda outra vez antes de a versão nova ter partes
    novo = mudar(quem["central"], compra, "licitacao")["escrever"]
    gravar(quem["central"], novo)
    terceira = mudar(quem["central"], compra, "compra_por_ata")["escrever"]
    gravar(quem["central"], terceira)
    lido = documento(quem["saude"], compra, ESTUDO)
    assert (lido["partes"][1]["texto"], lido["partes"][1]["quem"], lido["documento"]["versao"]) == (DELA, "Sara Saúde", 4)
    # a ordem da pessoa de escrever tudo de novo começa do zero, e a versão de antes fica guardada
    do_zero = certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo=ESTUDO, de_novo=True)
    assert do_zero["chamar"] is True and {p["estado"] for p in gravar(quem["saude"], do_zero)} == {"fila"}
    assert DELA not in str(documento(quem["saude"], compra, ESTUDO)["partes"])


@pytest.mark.parametrize("parada", ["termo-de-referencia", "requisicao", "edital", "aprovacoes"])
def test_o_termo_enviado_ou_aprovado_volta_reescrito_e_com_o_motivo(quem, uma_ligada, parada):  # noqa: F811
    compra, termo = no_termo(quem)
    gravar(quem["central"], termo)
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    if parada != "termo-de-referencia":
        andar(quem["central"], compra, "termo-de-referencia", "aprovou", "compras")
    if parada in ("edital", "aprovacoes"):
        enviar_e_aprovar(quem, compra, "requisicao")
        andar(quem["central"], compra, "requisicao", "aprovou", "orcamento", liberacao=papel("ha_dinheiro"))
    if parada == "aprovacoes":
        for tipo in ("edital", "minuta_do_contrato"):
            gravar(quem["central"], certo("documento.comecar", usuario_id=quem["central"], processo_id=compra, tipo=tipo))
        andar(quem["central"], compra, "edital", "enviou", "compras")
    assert onde(quem["saude"], compra)[0] == parada
    r = mudar(quem["saude"], compra, "compra_por_ata")
    assert r["escrever"]["tipo"] == TERMO and (r["situacao"]["etapa"], r["situacao"]["momento"], r["situacao"]["vez"]) == ("termo-de-referencia", "escrevendo", "secretaria")
    assert andar(quem["central"], compra, "termo-de-referencia", "aprovou", "compras")["feito"] is False          # a página que quem aprova tinha aberta
    gravar(quem["saude"], r["escrever"])
    ponto = ler(quem["saude"], compra)
    s = nascimento_do_documento.etapas_da_compra.situar(ponto)
    assert s["momento"] == "corrigir" and s["motivo"].startswith("A forma da compra mudou para compra por ata")
    enviar_e_aprovar(quem, compra, "termo-de-referencia")
    assert onde(quem["saude"], compra) == ("requisicao", "conferir")          # a requisição também diz a forma
    assert "846/2023" in str(documento(quem["saude"], compra, "requisicao")["partes"])


def test_o_estudo_que_esta_com_quem_aprova_tambem_volta(quem, uma_ligada):  # noqa: F811
    compra, estudo = no_estudo(quem)
    gravar(quem["saude"], estudo)
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    r = mudar(quem["saude"], compra, "compra_por_ata")
    assert r["escrever"]["tipo"] == ESTUDO and r["situacao"]["momento"] == "escrevendo"


def test_o_termo_devolvido_por_quem_aprova_nao_e_reescrito(quem, uma_ligada, banco):  # noqa: F811
    compra, termo = no_termo(quem)
    gravar(quem["central"], termo)
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    antes = quantos(banco)
    assert "escrever" not in andar(quem["central"], compra, "termo-de-referencia", "devolveu", "compras", motivo="Falta o horário.")
    corrigir(quem["saude"], compra, TERMO)
    assert "escrever" not in andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria") and quantos(banco) == antes


# ---- o pedido

def confirmar(usuario, compra, motivo):
    return certo("complemento.confirmar", usuario_id=usuario, processo_id=compra, motivo={"motivo": motivo, "data": (date.today() + timedelta(days=60)).isoformat(), "prioridade": "alta", "vinculo": ""},
                 entrega={"endereco": "Rua das Compras, 100, Centro", "partes": "1", "prazo_dias": "10"}, variacoes=[], plano={"fora_do_plano": True}, dotacao={"registro_de_precos": True})


def test_o_pedido_que_muda_reescreve_o_estudo_e_nao_muda_com_quem_aprova(quem, uma_ligada, banco):  # noqa: F811
    compra, estudo = no_estudo(quem)
    gravar(quem["saude"], estudo)
    r = confirmar(quem["saude"], compra, "A unidade recebeu mais pacientes neste ano.")
    assert r["feito"] is True and r["escrever"]["porque"] == "o pedido mudou"
    gravar(quem["saude"], r["escrever"])
    assert "escrever" not in confirmar(quem["saude"], compra, "A unidade recebeu mais pacientes neste ano.") and quantos(banco) == 2          # confirmar o mesmo não escreve de novo
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    assert "com quem aprova" in confirmar(quem["saude"], compra, "Outro motivo, que ninguém leu.")["recusado"]
    andar(quem["central"], compra, "estudo-tecnico", "devolveu", "compras", motivo="Explique o motivo.")
    assert confirmar(quem["saude"], compra, "Outro motivo, que agora vai ser lido.")["escrever"]["tipo"] == ESTUDO


# ---- quando a escrita falha

def test_a_falha_no_nascimento_nao_perde_a_compra_e_o_documento_nasce_na_pagina(quem, uma_ligada, monkeypatch, capsys):  # noqa: F811
    compra = abrir(quem["saude"])
    conferir_precos(quem["saude"], compra)
    de_verdade = documentos_do_processo.abrir_versao

    def cai(a, *_resto):
        a.execute("SELECT 1 FROM tabela_que_nao_existe")
    monkeypatch.setattr(documentos_do_processo, "abrir_versao", cai)
    assert "escrever" not in escolher(quem["saude"], compra)
    assert onde(quem["saude"], compra) == ("estudo-tecnico", "escrever") and "UndefinedTable" in capsys.readouterr().err
    monkeypatch.setattr(documentos_do_processo, "abrir_versao", de_verdade)
    assert abrir_a_pagina(quem["central"], compra, ESTUDO) == {"documento_id": None, "tipo": ESTUDO, "chamar": False}          # quem só aprova não começa a escrita
    novo = abrir_a_pagina(quem["saude"], compra, ESTUDO)
    assert novo["chamar"] is True and abrir_a_pagina(quem["saude"], compra, ESTUDO)["chamar"] is False
    gravar(quem["saude"], novo)
    # a forma mudou e o texto novo não nasceu: o velho não é enviado
    monkeypatch.setattr(documentos_do_processo, "abrir_versao", cai)
    assert mudar(quem["saude"], compra, "compra_por_ata")["mudou"] is True and onde(quem["saude"], compra)[1] == "conferir"
    monkeypatch.setattr(documentos_do_processo, "abrir_versao", de_verdade)
    r = andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    assert r["feito"] is False and r["situacao"]["momento"] == "escrevendo" and r["escrever"]["tipo"] == ESTUDO


def test_a_pagina_nao_espera_para_sempre_pelos_precos(quem, uma_ligada, banco):  # noqa: F811
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    assert abrir_a_pagina(quem["saude"], compra, ESTUDO)["chamar"] is False
    banco.execute("ALTER TABLE escolha_da_compra_parecida DISABLE TRIGGER USER")
    banco.execute("UPDATE escolha_da_compra_parecida SET escolhida_em = '2026-12-01T08:00:00-03:00'")
    assert abrir_a_pagina(quem["saude"], compra, ESTUDO)["chamar"] is True


def test_abrir_a_pagina_pela_tela_faz_nascer_e_manda_escrever_uma_vez(quem, uma_ligada, banco, monkeypatch):  # noqa: F811
    compra = abrir(quem["saude"])
    conferir_precos(quem["saude"], compra)
    with monkeypatch.context() as m:
        m.setattr(documentos_do_processo, "abrir_versao", lambda *_: 1 / 0)
        escolher(quem["saude"], compra)
    chamados = []
    monkeypatch.delenv(tela_do_documento.VARIAVEL_DO_EXEMPLO, raising=False)
    monkeypatch.setenv(tela_do_documento.VARIAVEL_DO_REDATOR, "quem-escreve")
    monkeypatch.setattr(tela_do_documento.nuvem, "disparar", lambda _funcao, evento: chamados.append(evento["documento_id"]))
    fonte = tela.Fonte(lambda op, argumentos: certo(op, **argumentos))
    assert fonte.documento(quem["central"], compra, ESTUDO)["documento"] is None and fonte.documento(quem["saude"], compra, TERMO)["documento"] is None and chamados == []
    aberto = [fonte.documento(quem["saude"], compra, ESTUDO)["documento"] for _ in range(2)]
    assert aberto[0]["estado"] == "escrevendo" and chamados == [aberto[0]["id"]] == [aberto[1]["id"]] and quantos(banco) == 1
    monkeypatch.delenv(escrita_da_compra.VARIAVEL_DA_VERSAO)
    outra = abrir(quem["saude"])
    escolher(quem["saude"], outra)
    assert fonte.documento(quem["saude"], outra, ESTUDO)["documento"] is None and len(chamados) == 1


def test_a_ficha_gravada_por_quem_escreve_nao_apaga_o_nascimento(quem, uma_ligada, banco):  # noqa: F811
    compra, estudo = no_estudo(quem)
    dele = {"usuario_id": quem["saude"], "documento_id": estudo["documento_id"]}
    certo("documento.guardar_ficha", **dele, ficha={"regras": {}, "decide": {}, "escrita": {ESTUDO: {"perguntas": [], "sugestoes": []}}})
    gravar(quem["saude"], estudo)
    antes = quantos(banco)
    assert mudar(quem["saude"], compra, "compra_por_ata")["escrever"]["porque"] == "a forma da compra mudou" and quantos(banco) == antes + 1


def test_a_tela_manda_escrever_o_que_nasceu_e_a_queda_nao_chega_a_pessoa(monkeypatch):
    novo, chamados = {"documento_id": 7, "tipo": TERMO, "porque": ""}, []
    fonte = tela.Fonte(lambda op, _argumentos: {"feito": True, "situacao": {}, **({"escrever": novo} if op == "compra.andar" else {})})
    monkeypatch.delenv(tela_do_documento.VARIAVEL_DO_EXEMPLO, raising=False)
    monkeypatch.delenv(tela_do_documento.VARIAVEL_DO_REDATOR, raising=False)
    monkeypatch.setattr(tela_do_documento.nuvem, "disparar", lambda funcao, evento: chamados.append((funcao, evento)))
    fonte.andar(1, 2, "pesquisa-de-precos", "aprovou", "compras")
    assert chamados == []          # sem quem escreva, nada é chamado
    monkeypatch.setenv(tela_do_documento.VARIAVEL_DO_REDATOR, "quem-escreve")
    fonte.na_sessao(1, 0).andar(1, 2, "pesquisa-de-precos", "aprovou", "compras")
    fonte.anotar(1, 2, "pedido", {}, 0)
    assert chamados == [("quem-escreve", {"op": "redator.escrever", "usuario_id": 1, "processo_id": 2, "documento_id": 7, "tipo": TERMO})]

    def cai(*_):
        raise RuntimeError("caiu")
    monkeypatch.setattr(tela_do_documento.nuvem, "disparar", cai)
    assert fonte.andar(1, 2, "pesquisa-de-precos", "aprovou", "compras")["feito"] is True
