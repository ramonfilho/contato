"""O envio que chega duas vezes ao banco grava uma vez só (contato/envio_unico.py, migração 0071). As operações rodam com o usuário do ar (compras_app)."""
from __future__ import annotations

import html
import re
import threading
import time
from urllib.parse import urlencode

import pytest

from contato import acesso_do_piloto, complemento_do_pedido, db, envio_unico, intencoes_de_registro, usuarios_na_tela
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco
from tests.test_compra_em_andamento import SENHA, abrir, andar, ate, banco, certo, escolher, escrever, papel, piloto, quem  # noqa: F401
from tests.test_tela_do_piloto import BASE, SEGREDO, pedido
from tests.test_troca_do_dado import FICHA, escreve, parte

NUMERO, OUTRO = "3f1c9a52-7b0e-4f6d-9c1a-aa0000000001", "3f1c9a52-7b0e-4f6d-9c1a-aa0000000002"


def linhas(con, tabela):
    return con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0]


def cotacao(quem):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]["item_id"]
    return "acao_na_pesquisa_de_precos", "precos.anotar", dict(usuario_id=quem["saude"], processo_id=compra, item_id=item, acao="cotou", empresa="Empresa A", valor="100",
                                                               dia=db.agora_iso()[:10], devolve=False)


def envio_da_secretaria(quem):  # noqa: F811
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico")
    return "andamento_da_compra", "compra.andar", dict(usuario_id=quem["saude"], processo_id=compra, etapa="estudo-tecnico", acao="enviou", por="secretaria")


def cadastro(quem):  # noqa: F811
    return "usuario", "acesso.criar_usuario", dict(usuario_id=quem["central"], email="ana@x.example", nome="Ana", papel="central", secretaria="", **{"senha": SENHA})


def sem_modelo(quem):  # noqa: F811
    return "escolha_da_compra_parecida", "compras_para_escolher.escolher", dict(usuario_id=quem["saude"], processo_id=abrir(quem["saude"]), tipo="estudo_tecnico", origem="sem_modelo",
                                                                               mostradas=[], texto_buscado="cadeira de rodas")


@pytest.mark.parametrize("gravacao", [cotacao, envio_da_secretaria, cadastro, sem_modelo], ids=lambda f: f.__name__)
def test_o_mesmo_envio_grava_uma_vez_e_a_segunda_recebe_a_resposta_da_primeira(banco, quem, gravacao):  # noqa: F811
    tabela, op, dados = gravacao(quem)
    antes = linhas(banco, tabela)
    primeira = certo(op, **dados, envio=NUMERO)
    assert certo(op, **dados, envio=NUMERO) == primeira and linhas(banco, tabela) == antes + 1
    assert "recusado" not in primeira and primeira.get("feito", True) is True and primeira.get("criado", True) is True


def test_o_documento_repetido_nao_abre_outra_versao_nem_chama_o_redator_outra_vez(banco, quem):  # noqa: F811
    """O edital e a minuta são duas gravações do mesmo envio. Se a segunda cai, a primeira volta com chamar=False, e o texto não é escrito nem pago duas vezes."""
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico")
    dados = dict(usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico", de_novo=True)
    antes = linhas(banco, "documento_do_processo")
    primeira = certo("documento.comecar", **dados, envio=NUMERO)
    banco.execute("UPDATE documento_do_processo SET comecou_em = '2026-12-01T08:00:00-03:00'")      # o envio repetido chega muito depois do segundo clique
    assert primeira["chamar"] is True and certo("documento.comecar", **dados, envio=NUMERO) == {**primeira, "chamar": False}
    assert linhas(banco, "documento_do_processo") == antes + 1


ENDERECO = "Rua das Compras, 100, Centro"
MOTIVO = "O motivo que só a página da pessoa precisa mostrar."


def do_complemento(banco, quem):  # noqa: F811
    """Complete o pedido, a verba trocada depois dele e as respostas que mexem no preço."""
    saude, compra = quem["saude"], abrir(quem["saude"])
    da_pessoa = dict(usuario_id=saude, processo_id=compra)
    with acesso_do_piloto.acao_do_usuario(banco, saude) as a:
        complemento_do_pedido._gravar(a, saude, compra, "objeto", None, {"medidas": []}, [], "da pesquisa do objeto", pelo_modelo=True)
    return [("complemento.confirmar", dict(**da_pessoa, motivo={"motivo": MOTIVO, "data": "2099-12-31", "prioridade": "alta", "vinculo": ""},
                                           entrega={"endereco": ENDERECO, "partes": "1", "prazo_dias": "15"}, variacoes=[], plano={"no_plano": True}, dotacao={"registro_de_precos": True})),
            ("complemento.trocar_verba", dict(**da_pessoa, dotacao={"codigos": ["1131.10.301.0016.2110.33903000"]})),
            ("complemento.trocar_endereco", dict(**da_pessoa, endereco="Rua Nova, 200, Centro", motivo={"motivo": MOTIVO, "aconteceu": "", "outro": ""})),
            ("complemento.responder_medidas", dict(**da_pessoa, precos={}))]


def do_termo(quem):  # noqa: F811
    """O dado que mudou numa parte do termo e nas outras não: a troca, o desfazer dela, e o termo aprovado que volta porque o edital já diz o dado novo."""
    saude, central, termo, paga = quem["saude"], quem["central"], "termo_de_referencia", "O pagamento sai em até 30 dias corridos, contados da nota fiscal."

    def corrige(usuario, compra, tipo, de, para):
        p = certo("documento.ler", usuario_id=usuario, processo_id=compra, tipo=tipo)["partes"][0]
        certo("documento.corrigir_parte", usuario_id=usuario, processo_id=compra, tipo=tipo, ordem=1, texto=p["texto"].replace(de, para), sobre=p["id"])

    def com_o_termo(muda):
        compra = abrir(saude)
        ate(saude, central, compra, "termo-de-referencia")
        escreve(saude, compra, termo, [parte(1, "Entrega", "A entrega será feita em até 15 dias."), parte(2, "Obrigações", "A entrega sai em até 15 dias."), parte(3, "Pagamento", paga)], FICHA)
        if muda:
            corrige(saude, compra, termo, "15", "20")
        return dict(usuario_id=saude, processo_id=compra)

    def documento(compra):
        return certo("documento.ler", **compra, tipo=termo)["documento"]
    trocar, desfazer, devolver = com_o_termo(True), com_o_termo(True), com_o_termo(False)
    certo("documento.trocar_dado", **desfazer, tipo=termo, visto=documento(desfazer)["a_trocar"]["visto"], escolhidas=[0])
    for etapa in ("termo-de-referencia", "requisicao"):
        if etapa == "requisicao":
            escrever(saude, devolver["processo_id"], "requisicao")
        for usuario, acao, por in ((saude, "enviou", "secretaria"), (central, "aprovou", "compras")):
            assert andar(usuario, devolver["processo_id"], etapa, acao, por)["feito"] is True
    assert andar(central, devolver["processo_id"], "requisicao", "aprovou", "orcamento", liberacao=papel("ha_dinheiro"))["feito"] is True
    for tipo in ("edital", "minuta_do_contrato"):
        escreve(central, devolver["processo_id"], tipo, [parte(1, "Pagamento", paga)])
    corrige(central, devolver["processo_id"], "edital", "30 dias corridos", "20 dias úteis")
    return [("documento.trocar_dado", dict(**trocar, tipo=termo, visto=documento(trocar)["a_trocar"]["visto"], escolhidas=[0])),
            ("documento.desfazer_troca", dict(**desfazer, tipo=termo, troca=documento(desfazer)["trocou"][-1]["troca"])),
            ("documento.devolver_o_termo", dict(usuario_id=central, processo_id=devolver["processo_id"]))]


def test_toda_gravacao_da_lista_marca_o_envio(banco, quem):  # noqa: F811
    """A marca nasce em acao_do_usuario. A gravação que entrasse na lista sem passar por lá gravaria duas vezes sem ninguém notar."""
    saude, central = quem["saude"], quem["central"]
    escrita = abrir(saude)
    escolher(saude, escrita)
    escreve(saude, escrita, "estudo_tecnico", [parte(1, "Necessidade", "A rede precisa de cadeiras."), parte(2, "Quantidade", "São duas cadeiras.")])
    primeira, segunda = certo("documento.ler", usuario_id=saude, processo_id=escrita, tipo="estudo_tecnico")["partes"]
    ana = certo("acesso.criar_usuario", usuario_id=central, email="bia@x.example", nome="Bia", papel="secretaria", secretaria="saude", **{"senha": SENHA})["id"]
    _, _, precos = cotacao(quem)
    no_item = {k: precos[k] for k in ("usuario_id", "processo_id", "item_id")}
    pronta, a_justificar = abrir(saude), abrir(saude, forma="dispensa_por_valor")
    ate(saude, central, pronta, "fim")
    escolher(saude, a_justificar)
    da_obra, a_trocar, da_consulta = abrir(saude), abrir(saude), abrir(saude)
    escolher(saude, da_consulta)
    banco.execute("INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, '2027-01-02T05:03:00-03:00')", (intencoes_de_registro.CHAVE_DA_COPIA,))
    do_pedido = certo("compra.ler", usuario_id=saude, processo_id=a_trocar)["itens"][0]["id"]
    feitas = dict([sem_modelo(quem)[1:], envio_da_secretaria(quem)[1:], cadastro(quem)[1:], ("precos.anotar", precos),
                   ("consultadas.anotar", {**no_item, "acao": "consultou", "empresa": "Empresa Z", "cnpj": "", "dia": precos["dia"]}),
                   ("precos.justificar_todas", dict(usuario_id=saude, processo_id=precos["processo_id"])),
                   ("compra.anotar", dict(usuario_id=saude, processo_id=escrita, etapa="pedido", campos={"processo_no_sei": "2026.1"})),
                   ("documento.corrigir_parte", dict(usuario_id=saude, processo_id=escrita, tipo="estudo_tecnico", ordem=1, texto="Outro texto.", sobre=primeira["id"])),
                   ("documento.escrever_parte_de_novo", dict(usuario_id=saude, processo_id=escrita, tipo="estudo_tecnico", ordem=2, sobre=segunda["id"])),
                   ("documento.comecar", dict(usuario_id=saude, processo_id=escrita, tipo="estudo_tecnico", de_novo=True)),
                   ("acesso.nomear_aprovador", dict(usuario_id=central, alvo_id=ana, tipos=[usuarios_na_tela.APROVA[0][1]], secretaria="saude")),
                   ("acesso.mudar_usuario", dict(usuario_id=central, alvo_id=ana, **usuarios_na_tela.MUDANCAS["bloquear"])),
                   ("acesso.identificar_usuario", dict(usuario_id=central, alvo_id=saude, cargo="Pregoeira", matricula="12345")),
                   ("acesso.apagar_conta", dict(usuario_id=central, alvo_id=ana)),
                   ("precos.pedir_de_novo", dict(usuario_id=saude, processo_id=precos["processo_id"])),
                   ("compra.mudar_a_forma", dict(usuario_id=saude, processo_id=abrir(saude, forma=None), forma="dispensa_por_valor")),
                   ("compra.justificar", dict(usuario_id=saude, processo_id=a_justificar, porque="É a mesma cadeira que a unidade já usa.")),
                   ("compra.deixar_pronta", dict(usuario_id=central, processo_id=pronta, campos={"numero_do_edital": "1/2027", "numero_do_processo": "2/2027", "numero_do_pregao": "3/2027", "processo_no_sei": "4"})),
                   ("compra.mudar_o_tipo", dict(usuario_id=saude, processo_id=da_obra, tipo="obra")), ("compra.anotar_a_obra", dict(usuario_id=saude, processo_id=da_obra, campos={"prazo_da_obra": "180 dias"})),
                   ("compra.trocar_item", dict(usuario_id=saude, processo_id=a_trocar, visto=0,
                                               itens=[{"item_id": do_pedido, "tipo": None, "codigo": None, "quantidade": "3", "texto": "maca hospitalar", "unidade": "unidade"}])),
                   ("compra.texto_certo", dict(usuario_id=saude, processo_id=a_trocar, qual="motivo", troca=1)),
                   ("compra.cancelar", dict(usuario_id=saude, processo_id=a_trocar)), ("intencoes.responder", dict(usuario_id=saude, processo_id=da_consulta)),
                   *do_complemento(banco, quem), *do_termo(quem)])
    assert set(feitas) == envio_unico.GRAVACOES
    for n, (op, dados) in enumerate(feitas.items(), 1):
        feita = certo(op, **dados, envio=NUMERO)
        assert "recusado" not in feita and feita.get("feito", True) is True and linhas(banco, "envio_da_tela") == n, op
    guardado = str(banco.execute("SELECT array_agg(resposta::text) FROM envio_da_tela").fetchone()[0])
    assert MOTIVO not in guardado and ENDERECO not in guardado


def test_outro_numero_ou_outro_conteudo_e_outro_envio(banco, quem):  # noqa: F811
    tabela, op, dados = cotacao(quem)
    for mudanca, envio in (({}, NUMERO), ({}, OUTRO), ({"empresa": "Empresa B"}, NUMERO)):
        certo(op, **{**dados, **mudanca}, envio=envio)
    assert linhas(banco, tabela) == linhas(banco, "envio_da_tela") == 3


def test_o_envio_recusado_nao_fica_marcado_e_a_marca_nao_leva_o_que_foi_escrito(banco, quem):  # noqa: F811
    _, op, dados = cadastro(quem)
    assert certo(op, **{**dados, "secretaria": "nao-existe", "papel": "secretaria"}, envio=NUMERO)["criado"] is False and linhas(banco, "envio_da_tela") == 0
    assert certo(op, **dados, envio=NUMERO)["criado"] is True
    guardado = str(dict(banco.execute("SELECT chave, resposta FROM envio_da_tela").fetchone()))
    assert SENHA not in guardado and "ana@x.example" not in guardado and NUMERO not in guardado


def test_sem_a_resposta_guardada_o_repetido_diz_que_ja_foi_e_nao_grava(banco, quem):  # noqa: F811
    """A função morreu entre gravar e guardar a resposta."""
    tabela, op, dados = cotacao(quem)
    certo(op, **dados, envio=NUMERO)
    banco.execute("UPDATE envio_da_tela SET resposta = NULL")
    assert certo(op, **dados, envio=NUMERO) == {"repetido": True} and linhas(banco, tabela) == 1


def test_antes_da_migracao_a_gravacao_segue_sem_a_marca(banco, quem):  # noqa: F811
    """Nos minutos da publicação o código novo encontra o banco sem a tabela."""
    tabela, op, dados = cotacao(quem)
    banco.execute("DROP TABLE envio_da_tela")
    assert certo(op, **dados, envio=NUMERO) == {"feito": True} and linhas(banco, tabela) == 1


def test_os_dois_chegando_juntos_gravam_um(banco, piloto, quem, monkeypatch):  # noqa: F811
    """A primeira vez ainda está rodando quando a página manda de novo. A segunda espera, e recebe a mesma resposta."""
    tabela, op, dados = cotacao(quem)
    de_verdade, respostas, juntos = acesso_do_piloto.dizer_ao_banco_quem_e, [], threading.Barrier(2)
    monkeypatch.setattr(acesso_do_piloto, "dizer_ao_banco_quem_e", lambda con, usuario: (time.sleep(0.4), de_verdade(con, usuario))[1])

    conexoes = [db.conectar("compras", piloto[0], pasta_migracoes=compras_banco.PASTA) for _ in range(2)]
    for con in conexoes:
        compras_banco.executar(con, "ping", {})      # o usuário do ar do teste nasce aqui (tests/usuario_do_ar.py), antes de as duas linhas correrem

    def mandar(con):
        juntos.wait(20)
        respostas.append(compras_banco.executar(con, op, {**dados, "envio": NUMERO}))
        con.close()

    fios = [threading.Thread(target=mandar, args=(con,)) for con in conexoes]
    for fio in fios:
        fio.start()
    for fio in fios:
        fio.join(30)
    assert respostas == [{"feito": True}] * 2 and linhas(banco, tabela) == 1


@pytest.mark.parametrize("numero", ["", "curto", "x" * 65, "com espaço no meio dele", 7])
def test_numero_fora_da_forma_e_recusado(banco, quem, numero):  # noqa: F811
    _, op, dados = cadastro(quem)
    r = compras_banco.handler({"op": op, **dados, "envio": numero})
    assert r["ok"] is False and "envio tem de ser" in r["erro"] and linhas(banco, "envio_da_tela") == 0


def campos_guardados(corpo):
    para = re.search(r'<form id="reenvio" method="post" action="([^"]*)"', corpo)[1]
    return html.unescape(para), [(html.unescape(k), html.unescape(v)) for k, v in re.findall(r'<input type="hidden" name="([^"]*)" value="([^"]*)">', corpo)]


@pytest.fixture
def site(banco, monkeypatch):  # noqa: F811
    """A tela no ar com a função do banco de verdade. As operações de `caem` perdem a resposta uma vez, antes ou depois de gravar."""
    caem = []

    def chamar(op, argumentos, leitura_s=None):
        queda = next((c for c in caem if c[0] == op), None)
        if queda:
            caem.remove(queda)
        if queda and queda[1] == "antes de gravar":
            raise tela.FonteIndisponivel("a conexão caiu no meio")
        r = compras_banco.handler({"op": op, **argumentos})
        if queda:
            raise tela.FonteIndisponivel("a conexão caiu no meio")
        assert r["ok"], r
        return r["resultado"]

    for nome, valor in ((tela.VARIAVEL_FUNCAO, "f"), (tela.VARIAVEL_SEGREDO, SEGREDO), (tela.VARIAVEL_BASE, BASE)):
        monkeypatch.setenv(nome, valor)
    monkeypatch.setattr(tela, "repasse_confere", lambda evento, esperado: True)
    monkeypatch.setattr(tela, "_fonte_do_container", lambda funcao: tela.Fonte(chamar))
    return caem


@pytest.mark.parametrize("quando", ["antes de gravar", "depois de gravar"])
def test_a_devolucao_que_cai_no_meio_volta_na_pagina_e_grava_uma_vez(banco, quem, site, quando):  # noqa: F811
    _, op, dados = envio_da_secretaria(quem)
    certo(op, **dados)
    sessao, antes = tela.abrir_sessao(SEGREDO, quem["central"], None), linhas(banco, "andamento_da_compra")
    campos = {"processo": str(dados["processo_id"]), "acao": "devolveu", "por": "compras", "etapa": dados["etapa"], "motivo": 'Falta o tamanho.\r\nE a cor "azul" <escura>.',
              "token": tela.token_do_formulario(SEGREDO, sessao), "ui_envio": NUMERO}
    site.append((op, quando))
    r = tela.handler(pedido("/compra", "POST", campos, sessao))
    para, guardados = campos_guardados(r["body"])
    assert r["statusCode"] == 503 and para == f"{BASE}/compra" and dict(guardados) == {**tela._campos(urlencode(campos)), "reenvio": "1"}
    assert linhas(banco, "andamento_da_compra") == antes + (quando == "depois de gravar")
    r = tela.handler({**pedido("/compra", "POST", {}, sessao), "body": urlencode(guardados)})
    assert r["statusCode"] == 303 and "feito=devolveu" in r["headers"]["location"] and linhas(banco, "andamento_da_compra") == antes + 1


def test_o_cadastro_que_cai_entre_o_acesso_e_o_que_a_pessoa_aprova_termina_os_dois(banco, quem, site):  # noqa: F811
    """São duas gravações num formulário só. A segunda caiu, e o envio repetido não acha o e-mail repetido: ele segue de onde parou."""
    sessao = tela.abrir_sessao(SEGREDO, quem["central"], None)
    campos = {"nome": "Ana", "email": "ana@x.example", "papel": "secretaria", "secretaria": "saude", "senha": SENHA, "senha2": SENHA, "ui_envio": NUMERO,
              "token": tela.token_do_formulario(SEGREDO, sessao), **{campo: "1" for campo, _, _ in usuarios_na_tela.APROVA}}
    evento = {**pedido("/usuarios", "POST", campos, sessao), "headers": {"x-requested-with": "interface"}}
    site.append(("acesso.nomear_aprovador", "antes de gravar"))
    r = tela.handler(evento)
    assert r["statusCode"] == 503 and SENHA not in r["body"] and linhas(banco, "aprovador_do_documento") == 0
    r = tela.handler(evento)
    assert r["statusCode"] == 200 and "feito=criado" in r["body"]
    assert linhas(banco, "aprovador_do_documento") == len(usuarios_na_tela.APROVA) and len(banco.execute("SELECT 1 FROM usuario WHERE email = 'ana@x.example'").fetchall()) == 1


def test_a_pagina_do_envio_recusado_diz_ao_navegador_para_guardar_o_que_a_pessoa_escreveu():
    """A sessão acabou com o sistema fora do ar, e o envio que a página manda sozinha leva 403. A marca faz o texto voltar quando a pessoa entra de novo (tela.js)."""
    recusado = tela._envio_recusado(pedido("POST", "/compra", corpo={"processo": "5"}), BASE, None)
    assert recusado["statusCode"] == 403 and " data-envio-recusado" in recusado["body"]
    assert " data-envio-recusado" not in tela.visual.pagina_de_erro("Página não encontrada", "O endereço não leva a nenhuma página.", BASE, None)


def test_antes_da_migracao_do_rascunho_a_pagina_do_pedido_abre_e_confirma(banco, quem):  # noqa: F811
    """Nos minutos da publicação o código novo encontra o banco sem a 0072."""
    op, dados = do_complemento(banco, quem)[0]
    banco.execute("DROP TABLE rascunho_do_complemento CASCADE")
    assert "recusado" not in certo("complemento.ler", usuario_id=dados["usuario_id"], processo_id=dados["processo_id"]) and certo(op, **dados)["feito"] is True
