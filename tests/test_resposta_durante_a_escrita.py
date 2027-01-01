"""A resposta que chega enquanto o sistema escreve o estudo ou o termo, a que não tem mais lugar no texto, e o termo que fica diferente do estudo aprovado (01/01/2027).

Para que serve: o que a pessoa digita nunca some calado. Ou entra no texto, ou a página diz que não entrou e mostra o que ela tinha escrito.
A compra é inventada, e anda pelas operações de verdade da função do banco, com o usuário restrito. Quem escreve faz só o que contato/escrita_da_compra.py pede a QUEM GRAVA."""
import pytest

from contato import escrita_da_compra as escrita
from contato import acesso_do_piloto, resposta_no_documento, tela_das_respostas, tela_do_documento
from contato.escrita_da_compra import ESTUDO, TERMO, id_do_lugar, marca_da_opcao
from tests.test_compra_em_andamento import SENHA, banco, certo, piloto, quem  # noqa: F401
from tests.test_forma_da_compra import mudar
from tests.test_nascimento_do_documento import corrigir, documento, enviar_e_aprovar, no_estudo, uma_ligada  # noqa: F401
from tests.test_resposta_no_documento import CONTA, LISTA_DA_CONTA

CAMPO, SUPLENTE = id_do_lugar("quantidade do item 1"), id_do_lugar("nome (Gestão do contrato), Suplente")
PRECOS = {id_do_lugar(f"preço unitário, item {n}"): "2" for n in (1, 2)}


def escrever(usuario, compra, novo, texto=CONTA, lista=LISTA_DA_CONTA, no_meio=None, antes_do_fim=None):
    """`no_meio` roda antes de quem escreve gravar o texto e a ficha, e `antes_do_fim` depois."""
    tipo, dele = novo["tipo"], {"usuario_id": usuario, "documento_id": novo["documento_id"]}
    pacote = certo("documento.entrada", usuario_id=usuario, processo_id=compra, tipo=tipo)
    ficha = certo("documento.ler_ficha", usuario_id=usuario, processo_id=compra)["ficha"]
    e = escrita.com_respostas(escrita.converter({tipo: texto}, lista, ja_feitas=pacote["perguntas_do_estudo"] if tipo == TERMO else [])[tipo], pacote["respostas"])
    certo("documento.partes", **dele, redator="Versão de teste", partes=escrita.lista_das_partes(e))
    if no_meio:
        no_meio()
    for p in escrita.partes_prontas(e):
        certo("documento.gravar_parte", **dele, ordem=p["ordem"], estado="escrevendo")
        certo("documento.gravar_parte", **dele, **p)
    certo("documento.guardar_ficha", **dele, ficha=escrita.na_ficha(ficha, tipo, e))          # a ficha que ele leu antes de a resposta chegar
    if antes_do_fim:
        antes_do_fim()
    assert certo("documento.terminar", **dele)["terminou"] is True


def manda(usuario, compra, qual, valores=None, opcao=None, tipo=ESTUDO, visto="", lida=None, **mais):
    x = {"qual": qual, "opcao": opcao, "valores": valores or {}, "visto": visto, **({"lida": lida} if lida else {})}
    return certo("documento.responder", usuario_id=usuario, processo_id=compra, tipo=tipo, respostas=[x], **mais)


def muda(usuario, compra, qual, valores=None, opcao=None, tipo=ESTUDO):
    e = documento(usuario, compra, tipo)["documento"]["escrita"]
    visto = next(x["visto"] for x in (*e["perguntas"], *e["sugestoes"], *e["lugares"].values()) if x["id"] == qual)
    assert manda(usuario, compra, qual, valores, opcao, tipo, visto) == {"gravada": True}


def coluna(usuario, compra, n=1, tipo=ESTUDO):
    return [l[n] for l in documento(usuario, compra, tipo)["partes"][1]["quadros"][0]["linhas"]]


@pytest.fixture
def escrito(quem, uma_ligada):  # noqa: F811
    """(quem escreve, a compra, as duas perguntas), com o estudo pronto."""
    compra, estudo = no_estudo(quem)
    escrever(quem["saude"], compra, estudo)
    return quem["saude"], compra, documento(quem["saude"], compra, ESTUDO)["documento"]["escrita"]["perguntas"]


@pytest.fixture
def colega(banco, quem):  # noqa: F811
    """Outra pessoa da mesma secretaria."""
    acesso_do_piloto.criar_usuario(banco, prefeitura="contagem", email="bia@x.example", nome="Bia Colega", papel="secretaria", senha_clara=SENHA, secretaria="saude")
    banco.commit()
    return certo("acesso.entrar", email="bia@x.example", chave=SENHA)["usuario"]["id"]


def reescreve(usuario, compra, **como):
    """A forma muda, e o sistema abre a versão seguinte."""
    novo = mudar(usuario, compra, "compra_por_ata", "Ata 12/2026")["escrever"]
    escrever(usuario, compra, novo, **como)
    return documento(usuario, compra, ESTUDO)


@pytest.mark.parametrize("quando", ["no_meio", "antes_do_fim"])
def test_a_resposta_dada_durante_a_escrita_entra_no_fim(escrito, quando):
    usuario, compra, (quantidade, _) = escrito
    vistas = []

    def responde():
        for dita in ("400", "4000"):          # ela muda de ideia, e vale a última
            assert manda(usuario, compra, quantidade["id"], {CAMPO: dita}, 2) == {"gravada": False, "espera": True}
        assert manda(usuario, compra, SUPLENTE, {"texto": "Pessoa de Teste"}) == {"gravada": False, "espera": True}
        vistas.append(documento(usuario, compra, ESTUDO)["documento"])
    lido = reescreve(usuario, compra, **{quando: responde})
    assert vistas[0]["estado"] == "escrevendo"
    assert vistas[0]["esperam"] == [{"nome": "Quantos vasos pequenos?", "dito": "outra quantidade: 4000", "quem": ""}, {"nome": "nome (Gestão do contrato), Suplente", "dito": "Pessoa de Teste", "quem": ""}]
    html = tela_das_respostas.guardadas(vistas[0])
    assert "As respostas estão guardadas." in html and "outra quantidade: 4000" in html and "<button" not in html
    assert coluna(usuario, compra)[0] == "4000" and lido["partes"][2]["quadros"][0]["linhas"][0][1] == "Pessoa de Teste"
    assert lido["documento"]["escrita"]["perguntas"][0]["respondida"] and "esperam" not in lido["documento"] and "ficaram_fora" not in lido["documento"]
    muda(usuario, compra, quantidade["id"], {CAMPO: "40"}, 2)
    assert coluna(usuario, compra)[0] == "40"


def test_a_pergunta_que_deixou_de_existir_aparece_com_o_que_a_pessoa_tinha_escrito(escrito):
    usuario, compra, (quantidade, _) = escrito
    sem_ela = {"texto": CONTA.replace("[ABERTO 1: quantidade do item 1]", "12"), "lista": LISTA_DA_CONTA.replace("1. Quantos vasos pequenos?", "1. Quantos vasos ao todo?")}
    lido = reescreve(usuario, compra, **sem_ela, antes_do_fim=lambda: manda(usuario, compra, quantidade["id"], {CAMPO: "4000"}, 2))
    assert lido["documento"]["ficaram_fora"] == [{"nome": "Quantos vasos pequenos?", "dito": "outra quantidade: 4000", "houve": "saiu", "quem": ""}] and coluna(usuario, compra)[0] == "12"
    html = tela_das_respostas.ficaram_fora(lido["documento"])
    assert "Uma resposta não entrou no texto novo." in html and "“Quantos vasos pequenos?”. Você tinha respondido “outra quantidade: 4000”." in html
    # quem está com a página velha e responde depois da escrita também vê, e a operação não diz que gravou
    assert manda(usuario, compra, quantidade["id"], {}, 0) == {"gravada": False, "mudou": True, "sairam": [{"nome": "Quantos vasos pequenos?", "dito": "40"}]}
    assert manda(usuario, compra, "p-0000000000", {}, 0) == {"gravada": False, "mudou": True}
    for _ in range(2):          # o mesmo envio duas vezes aparece uma vez só
        assert manda(usuario, compra, quantidade["id"], {}, 0, sobre=0) == {"gravada": False, "mudou": True, "tambem_mudou": "o texto todo"}
    assert [x["dito"] for x in documento(usuario, compra, ESTUDO)["documento"]["ficaram_fora"]] == ["outra quantidade: 4000", "40"]
    assert "Você tinha respondido “40”." in tela_das_respostas.sairam([{"nome": "x", "dito": "40"}])
    # a escrita seguinte não repete o aviso da de antes
    escrever(usuario, compra, mudar(usuario, compra, "licitacao")["escrever"])
    assert "ficaram_fora" not in documento(usuario, compra, ESTUDO)["documento"]


def test_duas_pessoas_respondem_durante_a_escrita_e_nenhuma_resposta_some(escrito, colega):
    usuario, compra, (quantidade, _) = escrito

    def as_duas():
        manda(usuario, compra, quantidade["id"], {CAMPO: "4000"}, 2)
        assert manda(colega, compra, quantidade["id"], {}, 0)["espera"] is True
    lido = reescreve(usuario, compra, no_meio=as_duas)
    assert coluna(usuario, compra)[0] == "4000"
    (x,) = lido["documento"]["ficaram_fora"]
    assert (x["dito"], x["houve"]) == ("40", "outra") and x["quem"] and "já tinha outra resposta, e vale ela." in tela_das_respostas.ficaram_fora(lido["documento"])
    assert documento(colega, compra, ESTUDO)["documento"]["ficaram_fora"][0]["quem"] == ""


@pytest.mark.parametrize("peca", ["_com_esta", "_com_as_de_fora"])
def test_a_falha_ao_por_a_resposta_nao_segura_o_documento_nem_some_com_ela(escrito, monkeypatch, peca):
    usuario, compra, (quantidade, _) = escrito

    def quebra():
        manda(usuario, compra, quantidade["id"], {CAMPO: "4000"}, 2)
        monkeypatch.setattr(resposta_no_documento, peca, lambda *_: 1 / 0)
    lido = reescreve(usuario, compra, antes_do_fim=quebra)
    assert lido["documento"]["estado"] == "pronto" and [x["dito"] for x in lido["documento"]["ficaram_fora"]] == ["outra quantidade: 4000"]


def test_as_opcoes_que_trocam_de_ordem_na_escrita_nova_nao_trocam_o_numero(escrito):
    usuario, compra, (quantidade, _) = escrito
    muda(usuario, compra, quantidade["id"], {}, 0)
    lido = reescreve(usuario, compra, lista=LISTA_DA_CONTA.replace("(a) 40 (b) 1.200 {quantidade do item 1 = 1.200}", "(a) 1.200 {quantidade do item 1 = 1.200} (b) 40"))
    assert coluna(usuario, compra)[0] == "40" and lido["documento"]["escrita"]["perguntas"][0]["opcao"] == 1
    # e o clique de quem ainda está com a página velha vale pelo que ela leu
    visto = lido["documento"]["escrita"]["perguntas"][0]["visto"]
    assert manda(usuario, compra, quantidade["id"], {}, 1, visto=visto, lida=marca_da_opcao("1.200")) == {"gravada": True}
    assert coluna(usuario, compra)[0] == "1.200"
    visto = documento(usuario, compra, ESTUDO)["documento"]["escrita"]["perguntas"][0]["visto"]
    assert manda(usuario, compra, quantidade["id"], {}, 0, visto=visto, lida=marca_da_opcao("77"))["gravada"] is False          # essa opção não existe mais
    assert tela_das_respostas.do_formulario({quantidade["id"]: f"1-{marca_da_opcao('40')}"}) == [{"qual": quantidade["id"], "opcao": 1, "lida": marca_da_opcao("40"), "valores": {}, "visto": ""}]


def test_a_tabela_da_parte_corrigida_a_mao_acompanha_a_escrita_nova(escrito):
    usuario, compra, (quantidade, preco) = escrito
    muda(usuario, compra, quantidade["id"], {CAMPO: "4000"}, 2)
    muda(usuario, compra, preco["id"], PRECOS)
    corrigir(usuario, compra, ESTUDO, 2, "2.1. A conta foi feita pela secretaria.")
    # o texto novo traz outra quantidade na linha 2 e uma linha a mais: o texto da pessoa fica, e a tabela é a de agora
    lido = reescreve(usuario, compra, texto=CONTA.replace("2 | 10 |", "2 | 30 |").replace("Total | | |", "3 | 5 | R$ 1,00 | R$ 5,00\nTotal | | |"))
    parte = lido["partes"][1]
    assert (parte["texto"], parte["por"]) == ("2.1. A conta foi feita pela secretaria.", "pessoa") and coluna(usuario, compra) == ["4000", "30", "5", ""]
    muda(usuario, compra, quantidade["id"], {CAMPO: "40"}, 2)
    assert coluna(usuario, compra, 3) == ["R$ 80,00", "R$ 60,00", "R$ 5,00", "R$ 145,00"]


def test_o_termo_avisa_em_uma_frase_que_ficou_diferente_do_estudo_aprovado(escrito, quem):  # noqa: F811
    usuario, compra, (quantidade, _) = escrito
    muda(usuario, compra, quantidade["id"], {CAMPO: "4000"}, 2)
    enviar_e_aprovar(quem, compra, "estudo-tecnico")
    escrever(quem["central"], compra, enviar_e_aprovar(quem, compra, "pesquisa-de-precos")["escrever"])
    assert coluna(usuario, compra, tipo=TERMO)[0] == "4000" and "diferente_do_estudo" not in documento(usuario, compra, TERMO)["documento"]
    muda(usuario, compra, SUPLENTE, {"texto": "Pessoa de Teste"}, tipo=TERMO)          # o que o estudo deixou aberto não é diferença
    assert "diferente_do_estudo" not in documento(usuario, compra, TERMO)["documento"]
    muda(usuario, compra, quantidade["id"], {CAMPO: "50"}, 2, TERMO)
    d = documento(usuario, compra, TERMO)["documento"]
    assert d["diferente_do_estudo"] == [{"nome": "Quantidade do item 1", "no_estudo": "4000", "agora": "50"}] and coluna(usuario, compra)[0] == "4000"
    html = tela_das_respostas.diferente_do_estudo(d)
    assert "O termo ficou diferente do estudo técnico aprovado: Quantidade do item 1 é “4000” no estudo e “50” no termo." in html and "<button" not in html
    assert documento(quem["central"], compra, TERMO)["documento"]["diferente_do_estudo"]          # quem aprova também vê
    muda(usuario, compra, quantidade["id"], {CAMPO: "4000"}, 2, TERMO)
    assert "diferente_do_estudo" not in documento(usuario, compra, TERMO)["documento"]


def test_a_caixa_de_corrigir_nao_acusa_outra_pessoa_nem_para_por_causa_da_tabela(escrito, colega):
    usuario, compra, (quantidade, preco) = escrito

    def corrige(sobre, quem_e=usuario, texto="2.1. Escrito por ela."):
        return certo("documento.corrigir_parte", usuario_id=quem_e, processo_id=compra, tipo=ESTUDO, ordem=2, sobre=sobre, texto=texto)
    na_tela = documento(usuario, compra, ESTUDO)["partes"][1]["id"]
    muda(usuario, compra, preco["id"], PRECOS)
    muda(usuario, compra, quantidade["id"], {}, 0)          # o total entrou também no texto
    r = corrige(na_tela)
    assert r["gravada"] is False and r["dela"] is True and "dela" not in corrige(na_tela, colega)
    assert corrige(r["id"])["gravada"] is True
    parte = documento(usuario, compra, ESTUDO)["partes"][1]
    muda(colega, compra, quantidade["id"], {}, 1)          # agora só a tabela muda, e quem corrigiu o texto continua sendo ela
    depois = documento(colega, compra, ESTUDO)["partes"][1]
    assert depois["id"] > parte["id"] and (depois["quem"], depois["gravada_em"]) == (parte["quem"], parte["gravada_em"])
    assert corrige(parte["id"], texto="2.1. Outra frase.")["gravada"] is True and coluna(usuario, compra)[0] == "1.200"


def test_o_envio_durante_a_escrita_diz_o_que_esta_acontecendo():
    diz = tela_do_documento._mudou_desde_que_ela_abriu
    assert "está escrevendo o texto de novo" in diz({"documento": {"estado": "escrevendo"}, "partes": []})
    assert diz({"documento": {"estado": "pronto"}, "partes": []}) == "" and "Outra pessoa" in diz({"documento": {"estado": "pronto"}, "partes": [1]})
