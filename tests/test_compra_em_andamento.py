"""A compra em andamento e os documentos escritos por partes (migração 0057), pela função do banco, com o usuário restrito, como na nuvem."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from contato import acesso_do_piloto as acesso
from contato import compra_em_andamento, db, documentos_do_processo, etapas_da_compra
from contato.lambdas import compras_banco, compras_migracao
from tests.test_compras_piloto import _ao_app, _url_do_app, piloto  # noqa: F401
from tests.test_pedido_pelo_catalogo import semear_catalogo

SENHA = "senha-de-teste-123"
PARTES = [{"ordem": 1, "chave": "necessidade", "titulo": "Por que comprar"}, {"ordem": 2, "chave": "solucao", "titulo": "O que será comprado"}]


def chamar(op, **campos):
    return compras_banco.handler({"op": op, **campos})


def certo(op, **campos):
    r = chamar(op, **campos)
    assert r["ok"] is True, r
    return r["resultado"]


@pytest.fixture
def banco(piloto, monkeypatch):  # noqa: F811
    dono, papel = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    con = db.conectar("compras", dono, pasta_migracoes=compras_banco.PASTA)
    for email, nome, papel_, secretaria in (("central@x.example", "Carla Central", "central", None), ("saude@x.example", "Sara Saúde", "secretaria", "saude"),
                                            ("obras@x.example", "Otto Obras", "secretaria", "obras")):
        acesso.criar_usuario(con, prefeitura="contagem", email=email, nome=nome, papel=papel_, senha_clara=SENHA, **({"secretaria": secretaria} if secretaria else {}))
    semear_catalogo(con)
    _ao_app(monkeypatch, dono, papel)
    yield con
    con.close()


@pytest.fixture
def quem(banco):
    return {nome: certo("acesso.entrar", email=f"{nome}@x.example", chave=SENHA)["usuario"]["id"] for nome in ("central", "saude", "obras")}


def abrir(usuario, secretaria="saude", forma="licitacao"):
    """A compra de teste é de valor pequeno, e sem a forma escolhida ela seguiria como dispensa. Com forma=None vale a sugestão do sistema (tests/test_forma_da_compra.py)."""
    r = certo("pedido.abrir", usuario_id=usuario, secretaria=secretaria, itens=[
        {"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}])
    assert r["aberto"] is True, r
    if forma:
        assert certo("compra.mudar_a_forma", usuario_id=usuario, processo_id=r["id"], forma=forma)["mudou"] is True
    return r["id"]


def com_precos(usuario, compra):
    """A pesquisa de preços só segue com o preço de cada item (contato/pesquisa_de_precos.py), e aqui três empresas respondem."""
    for item in certo("precos.ler", usuario_id=usuario, processo_id=compra)["itens"]:
        for empresa, valor in (("Empresa A", "100"), ("Empresa B", "110"), ("Empresa C", "120")):
            certo("precos.anotar", usuario_id=usuario, processo_id=compra, item_id=item["item_id"], acao="cotou", empresa=empresa, valor=valor, dia=db.agora_iso()[:10])


def escolher(usuario, compra):
    return certo("compras_para_escolher.escolher", usuario_id=usuario, processo_id=compra, tipo="estudo_tecnico", origem="sem_modelo", mostradas=[], texto_buscado="cadeira de rodas")


def escrever(usuario, compra, tipo, texto="Texto da parte."):
    """O que o redator faz, na ordem do contrato."""
    d = certo("documento.comecar", usuario_id=usuario, processo_id=compra, tipo=tipo)
    if tipo == "requisicao" and not d["chamar"]:                # ela já nasceu montada por regra, quando o termo foi aprovado
        return d["documento_id"]
    assert d["chamar"] is True, d
    certo("documento.partes", usuario_id=usuario, documento_id=d["documento_id"], redator="Redator de teste", partes=PARTES)
    for p in PARTES:
        for estado in ("escrevendo", "conferindo", "pronta"):
            assert certo("documento.gravar_parte", usuario_id=usuario, documento_id=d["documento_id"], ordem=p["ordem"], estado=estado, texto=texto) == {"gravada": True, "parar": False}
    assert certo("documento.terminar", usuario_id=usuario, documento_id=d["documento_id"]) == {"terminou": True, "parar": False}
    return d["documento_id"]


def ponto(usuario, compra):
    return etapas_da_compra.situar(certo("compra.ler", usuario_id=usuario, processo_id=compra))


def andar(usuario, compra, etapa, acao, por, **motivo):
    return certo("compra.andar", usuario_id=usuario, processo_id=compra, etapa=etapa, acao=acao, por=por, **motivo)


def papel(resposta):
    """O que vem no papel de quem está fora do setor de compras. Sem ele, nenhuma liberação entra."""
    return {"resposta": resposta, "dia": db.agora_iso()[:10], "numero": "1/2026", "texto": "O texto da resposta."}


def ate(usuario_da_secretaria, central, compra, parada, termo="Texto da parte."):
    """Leva a compra até a etapa `parada`, pelo caminho inteiro. `termo` é o texto do termo de referência, de onde a requisição tira o prazo do contrato."""
    escolher(usuario_da_secretaria, compra)
    for etapa, tipos in (("estudo-tecnico", ["estudo_tecnico"]), ("pesquisa-de-precos", []), ("termo-de-referencia", ["termo_de_referencia"]), ("requisicao", ["requisicao"])):
        if etapa == parada:
            return
        for tipo in tipos:
            escrever(usuario_da_secretaria, compra, tipo, termo if tipo == "termo_de_referencia" else "Texto da parte.")
        if etapa == "pesquisa-de-precos":
            com_precos(usuario_da_secretaria, compra)
        assert andar(usuario_da_secretaria, compra, etapa, "enviou", "secretaria")["feito"] is True
        assert andar(central, compra, etapa, "aprovou", "compras")["feito"] is True
    assert ponto(central, compra)["momento"] == "orcamento"
    assert andar(central, compra, "requisicao", "aprovou", "orcamento", liberacao=papel("ha_dinheiro"))["feito"] is True
    if parada == "edital":
        return
    for tipo in ("edital", "minuta_do_contrato"):
        escrever(central, compra, tipo)
    assert andar(central, compra, "edital", "enviou", "compras")["feito"] is True
    if parada == "aprovacoes":
        return
    for por, resposta in (("juridico", "favoravel"), ("autoridade", "autorizada")):
        assert andar(central, compra, "aprovacoes", "aprovou", por, liberacao=papel(resposta))["feito"] is True


def test_a_compra_vai_do_pedido_ate_o_edital_pronto_nos_dois_perfis(quem):
    compra = abrir(quem["saude"])
    assert [ponto(quem["saude"], compra)[k] for k in ("etapa", "numero", "vez", "momento")] == ["pedido", 1, "secretaria", "pedido"]      # a etapa 1 só acaba quando a pessoa avança ou escolhe o modelo
    ate(quem["saude"], quem["central"], compra, "fim")
    agora = ponto(quem["central"], compra)
    assert (agora["etapa"], agora["numero"], agora["momento"]) == ("pronto", 9, "numeros")                # só agora os números são obrigatórios
    assert certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos={
        "numero_do_edital": "1/2027", "numero_do_processo": "2/2027", "numero_do_pregao": "3/2027", "processo_no_sei": "4"})["situacao"]["momento"] == "pronto"
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert [m["para_etapa"] for m in lida["movimentos"]] == ["pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital", "aprovacoes", "publicacao-e-disputa"]
    assert [(a["acao"], a["por"], lida["pessoas"][str(a["usuario_id"])]["nome"]) for a in lida["andamentos"]][:3] == [
        ("enviou", "secretaria", "Sara Saúde"), ("aprovou", "compras", "Carla Central"), ("enviou", "secretaria", "Sara Saúde")]
    assert {t: etapas_da_compra.estado_do_documento(lida, t) for t in etapas_da_compra.ETAPA_DO_DOCUMENTO} == dict.fromkeys(etapas_da_compra.ETAPA_DO_DOCUMENTO, "aprovado")


def test_cada_perfil_so_faz_a_parte_dele(quem):
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    # o setor de compras não escreve o documento da secretaria que abriu a própria compra, e a secretaria não aprova
    assert "recusado" in certo("documento.comecar", usuario_id=quem["central"], processo_id=compra, tipo="estudo_tecnico")
    escrever(quem["saude"], compra, "estudo_tecnico")
    assert "recusado" in andar(quem["central"], compra, "estudo-tecnico", "enviou", "secretaria")
    assert andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")["feito"] is True
    assert "recusado" in andar(quem["saude"], compra, "estudo-tecnico", "aprovou", "compras")
    # depois de enviado, ninguém corrige nem escreve de novo até ele voltar
    parte = certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")["partes"][0]
    assert "recusado" in certo("documento.corrigir_parte", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico", ordem=1, texto="Outro.", sobre=parte["id"])
    assert "recusado" in certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico", de_novo=True)
    # e a outra secretaria não vê nada
    assert certo("compra.ler", usuario_id=quem["obras"], processo_id=compra) is None
    assert "recusado" in andar(quem["obras"], compra, "estudo-tecnico", "enviou", "secretaria")
    assert "recusado" in certo("compra.anotar", usuario_id=quem["obras"], processo_id=compra, etapa="edital", campos={"responsavel": "X"})
    assert certo("compra.listar", usuario_id=quem["obras"])["compras"] == []


def test_o_setor_de_compras_faz_as_duas_partes_na_compra_que_ele_abriu(quem):
    compra = abrir(quem["central"])
    ate(quem["central"], quem["central"], compra, "fim")
    lida = certo("compra.ler", usuario_id=quem["central"], processo_id=compra)
    assert etapas_da_compra.situar(lida)["etapa"] == "pronto" and lida["processo"]["aberta_pelo_central"] is True
    primeiro = lida["andamentos"][0]
    assert primeiro["por"] == "secretaria" and lida["pessoas"][str(primeiro["usuario_id"])] == {"nome": "Carla Central", "papel": "central", "cargo": None, "matricula": None, "portaria": None}


def test_devolver_traz_a_vez_de_volta_com_o_motivo_e_o_reenvio_segue(quem):
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico")
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    assert "recusado" in chamar_sem_motivo(quem, compra)
    assert andar(quem["central"], compra, "estudo-tecnico", "devolveu", "compras", motivo="Falta dizer onde entregar.")["feito"] is True
    volta = ponto(quem["saude"], compra)
    assert (volta["momento"], volta["vez"], volta["motivo"]) == ("corrigir", "secretaria", "Falta dizer onde entregar.")
    parte = certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")["partes"][0]
    assert certo("documento.corrigir_parte", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico", ordem=1, texto="Entregar no almoxarifado.", sobre=parte["id"])["gravada"]
    assert andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")["feito"] is True
    assert andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")["feito"] is True
    assert ponto(quem["central"], compra)["etapa"] == "pesquisa-de-precos"


def chamar_sem_motivo(quem, compra):
    return certo("compra.andar", usuario_id=quem["central"], processo_id=compra, etapa="estudo-tecnico", acao="devolveu", por="compras")


def test_o_segundo_clique_nao_anda_duas_vezes(quem):
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico")
    assert [andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")["feito"] for _ in range(2)] == [True, False]
    assert [andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")["feito"] for _ in range(2)] == [True, False]
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert len(lida["andamentos"]) == 2 and len(lida["movimentos"]) == 1


def test_o_juridico_devolve_o_edital_e_as_duas_aprovacoes_sao_dadas_de_novo(quem):
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "aprovacoes")
    assert andar(quem["central"], compra, "aprovacoes", "aprovou", "autoridade", liberacao=papel("autorizada"))["feito"] is False      # o jurídico vem antes
    assert andar(quem["central"], compra, "aprovacoes", "aprovou", "juridico", liberacao=papel("favoravel"))["feito"] is True
    assert andar(quem["central"], compra, "aprovacoes", "devolveu", "autoridade", motivo="A data da sessão caiu num feriado.", liberacao=papel("nao_autorizada"))["feito"] is True
    volta = ponto(quem["central"], compra)
    assert (volta["etapa"], volta["momento"], volta["motivo"]) == ("edital", "corrigir", "A data da sessão caiu num feriado.")
    assert andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is True
    assert ponto(quem["central"], compra)["momento"] == "juridico"                                       # o sim de antes não vale mais


def test_o_orcamento_devolve_e_a_requisicao_volta_para_a_secretaria(quem):
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "requisicao")
    escrever(quem["saude"], compra, "requisicao")
    andar(quem["saude"], compra, "requisicao", "enviou", "secretaria")
    andar(quem["central"], compra, "requisicao", "aprovou", "compras")
    assert andar(quem["central"], compra, "requisicao", "devolveu", "orcamento", motivo="Não há dotação.", liberacao=papel("nao_ha_dinheiro"))["feito"] is True
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert etapas_da_compra.situar(lida)["momento"] == "corrigir" and etapas_da_compra.estado_do_documento(lida, "requisicao") == "devolvido"


def test_o_edital_com_dado_que_falta_nao_vai_para_as_aprovacoes(quem):
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "edital")
    escrever(quem["central"], compra, "edital", "A sessão será em [FALTA: a data da sessão], na sala [FALTA: o número da sala].")
    escrever(quem["central"], compra, "minuta_do_contrato")
    r = andar(quem["central"], compra, "edital", "enviou", "compras")
    assert "4 dados para preencher" in r["recusado"]                      # dois em cada uma das duas partes
    assert certo("compra.ler", usuario_id=quem["central"], processo_id=compra)["documentos"]["edital"]["faltas"] == 4


def test_a_escrita_aparece_por_partes_e_a_correcao_da_pessoa_fica(quem):
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    d = certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")
    assert certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico") == {**d, "chamar": False}       # o segundo clique
    numero = {"usuario_id": quem["saude"], "documento_id": d["documento_id"]}
    certo("documento.partes", **numero, redator="Redator de teste", partes=PARTES)
    assert certo("documento.partes", **numero, redator="Redator de teste", partes=PARTES)["gravada"] is False                                  # o redator que voltou
    assert "recusado" in certo("documento.terminar", **numero)
    certo("documento.gravar_parte", **numero, ordem=1, estado="pronta", texto="Primeira.", quadros=[{"titulo": "Itens", "cabeca": ["Item"], "linhas": [["Cadeira"]]}],
          avisos=[{"trecho": "prazo", "porque": "a lei pede"}], exigencias=[{"id": "ETP-01", "texto": "Dizer a necessidade", "fonte": "Lei 14.133/2021, art. 18"}])
    lido = certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")
    assert [(p["ordem"], p["estado"]) for p in lido["partes"]] == [(1, "pronta"), (2, "fila")] and lido["documento"]["estado"] == "escrevendo" and lido["documento"]["parado"] is False
    marca = max(p["id"] for p in lido["partes"])
    assert certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico", depois_de=marca)["partes"] == []
    corrige = {"usuario_id": quem["saude"], "processo_id": compra, "tipo": "estudo_tecnico", "ordem": 1}
    sobre = next(p["id"] for p in lido["partes"] if p["ordem"] == 1)
    nova = certo("documento.corrigir_parte", **corrige, texto="Primeira, corrigida.", sobre=sobre)
    assert nova["gravada"] is True and nova["id"] > marca
    # quem corrigia por cima do texto de antes não apaga a correção, e recebe o texto de agora
    assert certo("documento.corrigir_parte", **corrige, texto="Outra pessoa.", sobre=sobre) == {"gravada": False, "id": nova["id"], "texto": "Primeira, corrigida.", "escrevendo": False}
    assert certo("documento.gravar_parte", **numero, ordem=1, estado="pronta", texto="Do redator.") == {"gravada": False, "parar": False}
    certo("documento.gravar_parte", **numero, ordem=2, estado="pronta", texto="Segunda.")
    certo("documento.terminar", **numero)
    parte = certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")["partes"][0]
    assert (parte["texto"], parte["por"], parte["quem"], parte["quadros"][0]["linhas"], parte["avisos"]) == (
        "Primeira, corrigida.", "pessoa", "Sara Saúde", [["Cadeira"]], [{"trecho": "prazo", "porque": "a lei pede"}])
    # escrever de novo só aquela parte: o documento volta a escrever, e a versão continua a mesma
    # a página velha de outra pessoa ainda mostra o texto de antes da correção: nada é escrito de novo, e a correção fica
    velha = certo("documento.escrever_parte_de_novo", **{**corrige, "usuario_id": quem["saude"]}, sobre=sobre)
    assert (velha["chamar"], velha["mudou"]) == (False, True)
    assert certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico", de_novo=True, sobre=sobre)["mudou"] is True
    agora = certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")
    assert agora["partes"][0]["texto"] == "Primeira, corrigida." and agora["documento"]["versao"] == 1
    assert certo("documento.escrever_parte_de_novo", **corrige, sobre=agora["partes"][0]["id"])["chamar"] is True
    assert "recusado" not in andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria") and ponto(quem["saude"], compra)["momento"] == "escrevendo"
    assert certo("documento.gravar_parte", **numero, ordem=1, estado="pronta", texto="Do redator, de novo.")["gravada"] is True
    assert ponto(quem["saude"], compra)["momento"] == "conferir"


def test_escrever_tudo_de_novo_abre_outra_versao_e_manda_o_redator_de_antes_parar(quem):
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    antes = escrever(quem["saude"], compra, "estudo_tecnico")
    novo = certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico", de_novo=True)
    assert (novo["versao"], novo["chamar"]) == (2, True) and novo["documento_id"] != antes
    assert certo("documento.gravar_parte", usuario_id=quem["saude"], documento_id=antes, ordem=1, estado="pronta", texto="Atrasado.") == {"gravada": False, "parar": True}
    assert certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")["partes"] == []


def test_a_escrita_que_parou_e_chamada_de_novo_uma_vez_so(quem, monkeypatch):
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")
    pedido = {"usuario_id": quem["saude"], "processo_id": compra, "tipo": "estudo_tecnico"}
    assert certo("documento.retomar", **pedido)["chamar"] is False
    monkeypatch.setattr(documentos_do_processo, "PARADO_DEPOIS_DE_S", 0)
    assert certo("documento.ler", **pedido)["documento"]["parado"] is True
    assert certo("documento.retomar", **pedido)["chamar"] is True
    monkeypatch.setattr(documentos_do_processo, "PARADO_DEPOIS_DE_S", 5)
    assert certo("documento.retomar", **pedido)["chamar"] is False


def test_o_responsavel_o_prazo_e_o_numero_do_sei_ficam_guardados(quem):
    compra = abrir(quem["saude"])
    anotar = lambda etapa, **campos: certo("compra.anotar", usuario_id=quem["saude"], processo_id=compra, etapa=etapa, campos=campos)  # noqa: E731
    assert anotar("estudo-tecnico", responsavel="Sara Saúde", prazo="2026-12-30") == {"mudaram": ["responsavel", "prazo"]}
    assert anotar("estudo-tecnico", responsavel="Sara Saúde", prazo="2026-12-31") == {"mudaram": ["prazo"]}
    assert anotar("pedido", processo_no_sei="2026.00012345-6") == {"mudaram": ["processo_no_sei"]}
    assert certo("compra.ler", usuario_id=quem["central"], processo_id=compra)["campos"] == {
        "estudo-tecnico": {"responsavel": "Sara Saúde", "prazo": "2026-12-31"}, "pedido": {"processo_no_sei": "2026.00012345-6"}}
    assert anotar("estudo-tecnico", responsavel="")["mudaram"] == ["responsavel"]
    assert "responsavel" not in certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["campos"]["estudo-tecnico"]
    for ruim in ({"prazo": "31/02/2026"}, {"outro": "x"}, {"responsavel": "x" * 121}):
        assert "recusado" in anotar("estudo-tecnico", **ruim)


def test_documento_aprovado_e_etapa_que_acabou_nao_trocam_o_responsavel_nem_por_envio_direto(quem):
    compra = abrir(quem["saude"])
    anotar = lambda pessoa, etapa, **campos: certo("compra.anotar", usuario_id=quem[pessoa], processo_id=compra, etapa=etapa, campos=campos)  # noqa: E731
    ate(quem["saude"], quem["central"], compra, "requisicao")
    escrever(quem["saude"], compra, "requisicao")
    andar(quem["saude"], compra, "requisicao", "enviou", "secretaria")
    assert anotar("saude", "requisicao", responsavel="Ana")["mudaram"] == ["responsavel"]                 # enviada, e ainda não aprovada
    andar(quem["central"], compra, "requisicao", "aprovou", "compras")
    for pessoa in ("saude", "central"):
        for nome in ("Outro", ""):
            assert anotar(pessoa, "requisicao", responsavel=nome) == {"recusado": "a requisição já foi aprovada, e o nome de quem assina não muda mais"}
    assert "recusado" in anotar("central", "requisicao", responsavel="Outro", prazo="2027-01-20")          # um campo recusado, e nenhum dos dois grava
    assert anotar("saude", "requisicao", responsavel="Ana", prazo="2027-01-20") == {"mudaram": ["prazo"]}   # o mesmo nome não é mudança
    # sem dinheiro, a requisição volta para corrigir, deixa de estar aprovada e aceita outro nome
    andar(quem["central"], compra, "requisicao", "devolveu", "orcamento", motivo="Não há dinheiro neste ano.", liberacao=papel("nao_ha_dinheiro"))
    assert anotar("saude", "requisicao", responsavel="Bia")["mudaram"] == ["responsavel"]
    andar(quem["saude"], compra, "requisicao", "enviou", "secretaria")
    andar(quem["central"], compra, "requisicao", "aprovou", "compras")
    andar(quem["central"], compra, "requisicao", "aprovou", "orcamento", liberacao=papel("ha_dinheiro"))
    for etapa in ("pedido", "modelo", "estudo-tecnico", "pesquisa-de-precos", "termo-de-referencia", "requisicao"):
        for campos in ({"responsavel": "Outro"}, {"prazo": "2027-02-01"}):
            assert "já acabou" in anotar("central", etapa, **campos)["recusado"], (etapa, campos)
    assert anotar("saude", "pedido", processo_no_sei="2026.1")["mudaram"] == ["processo_no_sei"]           # o número do SEI chega depois, e não é da etapa
    assert anotar("central", "edital", responsavel="Carla")["mudaram"] == ["responsavel"]
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["campos"]["requisicao"] == {"responsavel": "Bia", "prazo": "2027-01-20"}


def test_a_lista_diz_de_quem_e_a_vez(quem):
    da_saude, das_obras = abrir(quem["saude"]), abrir(quem["central"], "obras")
    minhas = lambda quem_: {c["id"]: c["grupo"] == "minhas" for c in certo("compra.listar", usuario_id=quem_)["compras"]}  # noqa: E731
    assert minhas(quem["saude"]) == {da_saude: True}
    assert minhas(quem["obras"]) == {das_obras: True}
    assert minhas(quem["central"]) == {da_saude: False, das_obras: True}        # a que ele abriu em nome da secretaria também é dele
    assert certo("compra.listar", usuario_id=quem["central"], pagina=9) | {"compras": None, "espera": None} == {
        "compras": None, "avisos": [], "espera": None, "pagina": 1, "por": 25, "total": 2, "todas": 2, "quantas": {"minhas": 0, "outras": 1, "prontas": 0},      # a última que ele abriu está no alto, fora da conta do grupo
        "opcoes": {"situacao": {"minhas": 1, "outras": 1}, "etapa": {"pedido": 2}, "secretaria": {"saude": 1, "obras": 1}, "tipo": {}}}
    escolher(quem["saude"], da_saude)
    escrever(quem["saude"], da_saude, "estudo_tecnico")
    andar(quem["saude"], da_saude, "estudo-tecnico", "enviou", "secretaria")
    assert minhas(quem["central"])[da_saude] is True and minhas(quem["saude"])[da_saude] is False


def test_a_lista_filtra_conta_ordena_e_divide_em_paginas(quem):
    for n in range(4):
        abrir(quem["central"], "saude" if n else "obras")
    escolher(quem["saude"], abrir(quem["saude"]))
    lista = lambda **pedido: certo("compra.listar", usuario_id=quem["central"], **pedido)  # noqa: E731
    tudo = lista()
    assert (tudo["total"], tudo["todas"], tudo["opcoes"]["secretaria"]) == (5, 5, {"saude": 4, "obras": 1})
    for campo, opcoes in tudo["opcoes"].items():                                 # o número ao lado da opção é o que a pessoa vê quando a escolhe
        for valor, quantos in opcoes.items():
            assert lista(filtro={campo: valor})["total"] == quantos, (campo, valor)
    r = lista(filtro={"secretaria": "obras", "etapa": "pedido"})
    assert r["total"] == 1 and r["todas"] == 5 and r["opcoes"]["secretaria"]["saude"] == 3      # a conta de um filtro respeita os outros
    assert r["compras"][0]["secretaria_slug"] == "obras"
    referencia = r["compras"][0]["referencia"]
    assert [c["referencia"] for c in lista(filtro={"busca": referencia.lower()})["compras"]] == [referencia]
    assert lista(filtro={"busca": "SAÚDE cadeira"})["total"] == lista(filtro={"busca": "saude CADEIRA"})["total"] == 4
    nada = lista(filtro={"busca": "nada disso"})
    assert nada | {"opcoes": 0} == {"compras": [], "pagina": 1, "por": 25, "total": 0, "todas": 5, "quantas": {"minhas": 0, "outras": 0, "prontas": 0}, "opcoes": 0,
                                    "avisos": tudo["avisos"], "espera": tudo["espera"]} and tudo["espera"]["quantas"] == tudo["quantas"]["minhas"] + 1 > 1      # o filtro não esconde o que espera pela pessoa
    paginas = [lista(por=2, pagina=n) for n in (1, 2, 3)]
    assert [len(p["compras"]) for p in paginas] == [2, 2, 1] and len({c["id"] for p in paginas for c in p["compras"]}) == 5
    assert [c["id"] for p in paginas for c in p["compras"]] == [c["id"] for c in tudo["compras"]]
    grupo = lambda r, g: [c["id"] for c in r["compras"] if c["grupo"] == g]  # noqa: E731
    assert grupo(lista(filtro={"ordem": "antigas"}), "minhas") == grupo(tudo, "minhas")[::-1]
    assert not chamar("compra.listar", usuario_id=quem["central"], filtro={"outro": "x"})["ok"] and not chamar("compra.listar", usuario_id=quem["central"], filtro={"busca": 1})["ok"]


def test_a_limpeza_de_teste_leva_junto_o_que_pende_da_compra(banco, quem, monkeypatch):
    acesso.criar_usuario(banco, prefeitura="contagem", email="prova@teste.invalid", nome="Prova", papel="central", senha_clara=SENHA)
    prova = certo("acesso.entrar", email="prova@teste.invalid", chave=SENHA)["usuario"]["id"]
    compra, de_verdade = abrir(prova), abrir(quem["saude"])
    ate(prova, prova, compra, "aprovacoes")
    certo("compra.anotar", usuario_id=prova, processo_id=compra, etapa="aprovacoes", campos={"responsavel": "Prova"})
    r = certo("dado_de_teste.apagar")
    # os campos são a forma da compra, o que ela anotou e o nome de quem assina, que cada uma das quatro aprovações escreveu
    assert r["processo"] == 1 and r["documento_do_processo"] == 5 and r["andamento_da_compra"] > 5 and r["campo_da_compra"] == 6
    assert banco.execute("SELECT count(*) AS n FROM parte_do_documento").fetchone()["n"] == 0
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=de_verdade)["processo"]["id"] == de_verdade


def test_a_regra_de_acesso_do_banco_recusa_sozinha(banco, quem):
    """Mesmo que o programa erre, o papel restrito não registra resposta do setor de compras em nome de uma secretaria, nem grava em nome de outro."""
    import psycopg
    compra = abrir(quem["saude"])
    agora = db.agora_iso()
    for por, dono in (("compras", quem["saude"]), ("secretaria", quem["central"])):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), acesso.acao_do_usuario(banco, quem["saude"]) as a:
            a.execute("INSERT INTO andamento_da_compra (processo_id, etapa, acao, por, depois_do_movimento, usuario_id, feito_em) VALUES (%s, 'estudo-tecnico', 'aprovou', %s, 0, %s, %s)",
                      (compra, por, dono, agora))
    with acesso.visao_do_usuario(banco, quem["obras"]) as v:
        for tabela in ("documento_do_processo", "parte_do_documento", "andamento_da_compra", "campo_da_compra"):
            assert v.execute(f"SELECT count(*) AS n FROM {tabela}").fetchone()["n"] == 0
    assert compra_em_andamento.ler(banco, quem["obras"], compra) is None


def nomear(quem_nomeia, alvo, *tipos, **onde):
    return certo("acesso.nomear_aprovador", usuario_id=quem_nomeia, alvo_id=alvo, tipos=list(tipos), **onde)


def test_quem_foi_nomeado_aprova_e_o_setor_de_compras_so_aprova_quando_nao_ha_ninguem(banco, quem):
    """Decretos municipais 832/2023, art. 5º, e 973/2023, art. 12, III: aprova a autoridade competente, ou quem recebeu a delegação, que pode ser da própria secretaria."""
    acesso.criar_usuario(banco, prefeitura="contagem", email="ana@x.example", nome="Ana Lima", papel="secretaria", secretaria="saude", senha_clara=SENHA)
    ana = certo("acesso.entrar", email="ana@x.example", chave=SENHA)["usuario"]["id"]
    assert nomear(quem["central"], ana, "estudo_tecnico") == {"nomeou": True}
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico")
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert etapas_da_compra.situar(lida)["vez"] == "aprovador" and lida["aprovadores"] == {"estudo_tecnico": [{"id": ana, "nome": "Ana Lima"}]}
    grupo = lambda quem_: certo("compra.listar", usuario_id=quem_)["compras"][0]["grupo"]  # noqa: E731
    assert (grupo(ana), grupo(quem["central"]), grupo(quem["saude"])) == ("minhas", "outras", "outras")
    # nem o setor de compras, nem o colega que não foi nomeado, nem ela fazendo de setor de compras
    for pessoa, por in ((quem["central"], "compras"), (quem["central"], "aprovador"), (quem["saude"], "aprovador"), (ana, "compras")):
        assert "recusado" in andar(pessoa, compra, "estudo-tecnico", "aprovou", por)
    assert andar(ana, compra, "estudo-tecnico", "devolveu", "aprovador", motivo="Falta o prazo.")["feito"] is True
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    assert andar(ana, compra, "estudo-tecnico", "aprovou", "aprovador")["feito"] is True and ponto(ana, compra)["etapa"] == "pesquisa-de-precos"
    # os preços e o termo continuam com o setor de compras, porque ela só foi nomeada para o estudo
    com_precos(quem["saude"], compra)
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    assert andar(quem["central"], compra, "pesquisa-de-precos", "aprovou", "compras")["feito"] is True
    escrever(quem["saude"], compra, "termo_de_referencia")
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    assert ponto(quem["central"], compra)["vez"] == "compras"
    # nomeada com a compra já enviada, a vez passa para ela na hora. Bloqueada, volta para o setor de compras
    nomear(quem["central"], ana, "estudo_tecnico", "termo_de_referencia")
    assert ponto(quem["central"], compra)["vez"] == "aprovador"
    certo("acesso.mudar_usuario", usuario_id=quem["central"], alvo_id=ana, bloqueado=True)
    assert ponto(quem["central"], compra)["vez"] == "compras" and andar(quem["central"], compra, "termo-de-referencia", "aprovou", "compras")["feito"] is True


def test_a_aprovacao_escreve_o_responsavel_que_ficou_em_branco_com_o_nome_de_quem_enviou(banco, quem):
    """Ana foi nomeada para aprovar e não lê o cadastro de ninguém: o nome escrito é o de quem enviou, e não o dela."""
    acesso.criar_usuario(banco, prefeitura="contagem", email="ana@x.example", nome="Ana Lima", papel="secretaria", secretaria="saude", senha_clara=SENHA)
    ana = certo("acesso.entrar", email="ana@x.example", chave=SENHA)["usuario"]["id"]
    nomear(quem["central"], ana, "estudo_tecnico")
    compra = abrir(quem["saude"])
    lida = lambda: certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)  # noqa: E731
    anotar = lambda etapa, **campos: certo("compra.anotar", usuario_id=quem["saude"], processo_id=compra, etapa=etapa, campos=campos)  # noqa: E731
    linhas = lambda: banco.execute("SELECT count(*) AS n FROM campo_da_compra WHERE processo_id = %s AND campo = 'responsavel'", (compra,)).fetchone()["n"]  # noqa: E731
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico")
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    andar(ana, compra, "estudo-tecnico", "devolveu", "aprovador", motivo="Falta o prazo.")
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    assert lida()["campos"] == {} and linhas() == 0
    assert [andar(ana, compra, "estudo-tecnico", "aprovou", "aprovador")["feito"] for _ in range(2)] == [True, False]
    assert lida()["campos"] == {"estudo-tecnico": {"responsavel": "Sara Saúde"}} and [c for c in lida()["campos_gravados"] if c["campo"] == "responsavel"] == [] and linhas() == 1
    # o nome que uma pessoa escreveu é o que sai no documento, e nem a aprovação nem a devolução mexem nele
    com_precos(quem["saude"], compra)
    anotar("pesquisa-de-precos", responsavel="Bia")
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "devolveu", "compras", motivo="Falta um preço.")
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "aprovou", "compras")
    assert lida()["campos"]["pesquisa-de-precos"] == {"responsavel": "Bia"} and [c["valor"] for c in lida()["campos_gravados"] if c["campo"] == "responsavel"] == ["Bia"] and linhas() == 2
    # a conta apagada leva junto o nome que a aprovação escreveu (migração 0060)
    banco.execute("SELECT apagar_conta(%s, %s)", (quem["saude"], db.agora_iso()))
    assert certo("compra.ler", usuario_id=quem["central"], processo_id=compra)["campos"]["estudo-tecnico"]["responsavel"].startswith("Servidor, ")


def test_quem_nomeia_e_quem_cuida_dos_usuarios(banco, quem):
    acesso.criar_usuario(banco, prefeitura="contagem", email="chefe@x.example", nome="Chefe da Saúde", papel="secretaria", secretaria="saude", senha_clara=SENHA)
    chefe = certo("acesso.entrar", email="chefe@x.example", chave=SENHA)["usuario"]["id"]
    certo("acesso.mudar_usuario", usuario_id=quem["central"], alvo_id=chefe, cria_acessos=True)
    assert nomear(quem["saude"], quem["saude"], "estudo_tecnico") == {"nomeou": False, "motivo": "negado"}          # o usuário comum não nomeia nem a si mesmo
    assert nomear(chefe, quem["obras"], "estudo_tecnico")["motivo"] == "negado" and nomear(chefe, quem["saude"], "estudo_tecnico", "termo_de_referencia")["nomeou"]
    aprova = lambda: {u["nome"]: (u["aprova"], u["aprova_em"]) for u in certo("acesso.usuarios", usuario_id=quem["central"])["usuarios"]}  # noqa: E731
    assert aprova()["Sara Saúde"] == (["estudo_tecnico", "termo_de_referencia"], "Secretaria Municipal de Saúde")
    # o do setor de compras precisa dizer de qual secretaria, e a lista vazia tira tudo
    assert nomear(quem["central"], quem["central"], "estudo_tecnico")["motivo"] == "invalido"
    assert nomear(quem["central"], quem["central"], "estudo_tecnico", secretaria="obras")["nomeou"] and aprova()["Carla Central"][0] == ["estudo_tecnico"]
    assert nomear(quem["central"], quem["saude"])["nomeou"] and aprova()["Sara Saúde"] == ([], None)
    assert banco.execute("SELECT count(*) AS n FROM aprovador_do_documento WHERE retirado_em IS NOT NULL").fetchone()["n"] == 2     # a nomeação de antes fica guardada


def test_antes_do_edital_pronto_nenhum_movimento_solto_pula_etapa(quem):
    """processo.avancar pulava a pesquisa de preços, e processo.devolver desfazia uma aprovação: quem vê a compra podia as duas coisas."""
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    antes = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["movimentos"]
    for pessoa in (quem["saude"], quem["central"]):
        for op, campos in (("processo.avancar", {"para_etapa": "termo-de-referencia"}), ("processo.avancar", {"para_etapa": "contrato"}), ("processo.devolver", {"para_etapa": "pedido", "motivo": "x"})):
            r = chamar(op, usuario_id=pessoa, processo_id=compra, **campos)
            assert r["ok"] is False and "so anda pela pagina dela" in r["erro"], r
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["movimentos"] == antes and ponto(quem["saude"], compra)["etapa"] == "pesquisa-de-precos"
    # depois do edital pronto, o movimento vale daí em diante, e não traz a compra de volta para dentro das etapas da página
    pronta = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], pronta, "fim")
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=pronta, campos={"numero_do_edital": "1/2027", "numero_do_processo": "2/2027", "numero_do_pregao": "3/2027", "processo_no_sei": "4"})
    assert certo("processo.avancar", usuario_id=quem["central"], processo_id=pronta, para_etapa="vencedor")["etapa"] == "vencedor"
    assert "so anda pela pagina dela" in chamar("processo.devolver", usuario_id=quem["central"], processo_id=pronta, para_etapa="edital", motivo="x")["erro"]


def test_o_modelo_de_um_documento_aprovado_nao_muda(quem):
    compra = abrir(quem["saude"])
    troca = lambda pessoa, tipo: certo("compras_para_escolher.escolher", usuario_id=pessoa, processo_id=compra, tipo=tipo, origem="sem_modelo", mostradas=[], texto_buscado="cadeira")  # noqa: E731
    assert "recusado" in troca(quem["central"], "estudo_tecnico")                   # a primeira escolha é de quem faz a parte da secretaria
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico")
    assert "recusado" not in troca(quem["saude"], "estudo_tecnico")                 # com o texto ainda na mão dela, o modelo pode mudar
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    assert "recusado" in troca(quem["saude"], "estudo_tecnico") and "recusado" in troca(quem["central"], "estudo_tecnico")
    andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")
    modelo = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["modelo"]
    assert "recusado" in troca(quem["saude"], "estudo_tecnico") and "recusado" not in troca(quem["saude"], "termo_de_referencia")     # o do termo ainda pode ser escolhido
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "aprovou", "compras")
    # na vez do termo, a escolha nova vale só para ele, e o modelo do estudo aprovado continua o mesmo
    assert "recusado" not in troca(quem["saude"], "termo_de_referencia") and "recusado" in troca(quem["saude"], "estudo_tecnico")
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["modelo"] == modelo


def test_o_setor_de_compras_so_escolhe_o_modelo_do_que_ele_mesmo_escreve(quem):
    compra = abrir(quem["saude"])
    troca = lambda pessoa, tipo: certo("compras_para_escolher.escolher", usuario_id=pessoa, processo_id=compra, tipo=tipo, origem="sem_modelo", mostradas=[], texto_buscado="cadeira")  # noqa: E731
    escolher(quem["saude"], compra)
    modelo = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["modelo"]
    # na vez da secretaria, a escolha para um documento dela valeria para a compra inteira
    assert "recusado" in troca(quem["central"], "termo_de_referencia") and "recusado" in troca(quem["central"], "estudo_tecnico")
    # o edital é dele, e a escolha adiantada não troca o modelo da compra
    assert "recusado" not in troca(quem["central"], "edital")
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["modelo"] == modelo
    # quem abriu a compra em nome da secretaria faz a parte dela
    sua = abrir(quem["central"])
    escolher(quem["central"], sua)
    assert "recusado" not in certo("compras_para_escolher.escolher", usuario_id=quem["central"], processo_id=sua, tipo="termo_de_referencia", origem="sem_modelo", mostradas=[], texto_buscado="cadeira")


def test_a_falha_que_se_repete_espera_cada_vez_mais_e_a_parte_pronta_zera_a_conta(quem, banco):
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    pedido = {"usuario_id": quem["saude"], "processo_id": compra, "tipo": "estudo_tecnico"}
    dele = {"usuario_id": quem["saude"], "documento_id": certo("documento.comecar", **pedido)["documento_id"]}
    certo("documento.partes", **dele, redator="O redator", partes=[{"ordem": 1, "chave": "a", "titulo": "A"}, {"ordem": 2, "chave": "b", "titulo": "B"}])

    def ha(segundos):              # o último sinal de vida foi há tantos segundos
        hora = (datetime.fromisoformat(db.agora_iso()) - timedelta(seconds=segundos)).isoformat()
        banco.execute("UPDATE documento_do_processo SET chamado_em = %s", (hora,))
        banco.execute("UPDATE parte_do_documento SET gravada_em = %s", (hora,))
        lido = certo("documento.ler", **pedido)["documento"]
        r = certo("documento.retomar", **pedido)
        assert lido["parado"] is r["chamar"]
        return r.get("voltas") if r["chamar"] else None
    for volta, espera in enumerate((120, 240, 480, 960, 960, 960), start=1):
        assert (ha(espera - 10), ha(espera + 10)) == (None, volta)
    certo("documento.gravar_parte", **dele, ordem=1, estado="escrevendo")
    assert certo("documento.ler", **pedido)["documento"]["voltas_sem_parte"] == 6          # começar uma parte não é avanço
    certo("documento.gravar_parte", **dele, ordem=1, estado="pronta", texto="Pronta.")
    assert certo("documento.ler", **pedido)["documento"]["voltas_sem_parte"] == 0 and ha(130) == 1


@pytest.mark.parametrize("com_a_0077", [True, False])
def test_outra_secretaria_nao_cancela_a_compra_nem_ve_o_botao(quem, banco, com_a_0077):
    """Só quem abriu cancela, com a migração 0077 no banco ou sem ela. A recusa não grava nada, e cancelar uma compra não mexe nas outras."""
    if not com_a_0077:
        banco.execute("DROP TABLE troca_do_item CASCADE")
        banco.commit()
    dela, fica, de_obras = abrir(quem["saude"]), abrir(quem["saude"]), abrir(quem["obras"], "obras")

    def lista(nome):
        return {c["id"]: (c["grupo"] == "canceladas", c["cancela"]) for c in certo("compra.listar", usuario_id=quem[nome])["compras"]}
    for nome in ("obras", "central"):
        r = chamar("compra.cancelar", usuario_id=quem[nome], processo_id=dela)
        assert not r["ok"] or "recusado" in r["resultado"], r
    assert lista("saude") == {dela: (False, True), fica: (False, True)} and lista("obras") == {de_obras: (False, True)}
    assert lista("central") == {dela: (False, False), fica: (False, False), de_obras: (False, False)}
    assert certo("compra.cancelar", usuario_id=quem["saude"], processo_id=dela) == {"feito": True}
    assert lista("saude") == {dela: (True, False), fica: (False, True)} and lista("obras") == {de_obras: (False, True)}


def test_a_ultima_compra_e_a_ultima_em_que_a_pessoa_mexeu(quem, monkeypatch):
    agora, conta = datetime.fromisoformat(db.agora_iso()), iter(range(1, 999))          # cada gravação um segundo depois da outra: a hora gravada não tem fração
    monkeypatch.setattr(db, "agora_iso", lambda: (agora + timedelta(seconds=next(conta))).isoformat(timespec="seconds"))

    def no_alto(nome):
        return [c["id"] for c in certo("compra.listar", usuario_id=quem[nome])["compras"] if c.get("no_alto")]
    primeira, segunda = abrir(quem["saude"]), abrir(quem["saude"])
    assert no_alto("saude") == [segunda] and no_alto("central") == []
    escolher(quem["saude"], primeira)
    assert no_alto("saude") == [primeira]
    assert certo("compra.mudar_a_forma", usuario_id=quem["central"], processo_id=segunda, forma="dispensa_por_valor")["mudou"] and no_alto("central") == [segunda]
    assert no_alto("saude") == [primeira], "o que outra pessoa fez não muda a última compra dela"


def test_o_mapa_de_precos_so_fica_pronto_depois_da_etapa_dos_precos(quem):
    """A procura dos preços começa adiantada, e até a pesquisa ser enviada o mapa não aparece como pronto. Sem nenhum pronto, não há o que baixar."""
    from contato import baixar_documentos, documento_em_pdf
    compra = abrir(quem["saude"])
    com_precos(quem["saude"], compra)          # os preços existem antes da etapa deles
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert lida["precos"] and baixar_documentos.prontos(lida) == []
    pe = baixar_documentos.bloco_de_baixar("", lida)
    assert "Mapa de preços" not in pe and "Baixar todos" not in pe and "Vai em PDF" not in pe
    ate(quem["saude"], quem["central"], compra, "termo-de-referencia")
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert documento_em_pdf.MAPA in baixar_documentos.prontos(lida) and "Mapa de preços" in baixar_documentos.bloco_de_baixar("", lida)


def test_outra_secretaria_nao_troca_nem_le_as_trocas_do_pedido(banco, quem):
    from contato import endereco_e_motivo
    compra, campos = abrir(quem["saude"]), {"endereco": "Rua de Outra, 1", "motivo": {"motivo": "Outra secretaria escreveu.", "aconteceu": "", "outro": ""}}
    r = chamar("complemento.trocar_endereco", usuario_id=quem["obras"], processo_id=compra, **campos)
    assert not r["ok"] or "recusado" in r["resultado"], r
    with acesso.visao_do_usuario(banco, quem["obras"]) as v:
        assert endereco_e_motivo.trocas(v, compra) == []
    assert certo("compra.ler", usuario_id=quem["obras"], processo_id=compra) is None and certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["trocas_do_pedido"] == []
