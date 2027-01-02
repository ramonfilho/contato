"""As duas versões do programa que escreve dentro do sistema: o texto sai sozinho, a IA que cai é chamada de novo, e nada do que foi pago se perde (01/01/2027).

A compra, as respostas da IA e as tabelas daqui são inventadas. A conta contra as compras da medida, com a resposta salva da IA, roda no Mac, porque os casos não vão para o repositório."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from pathlib import Path

import pytest

from contato import (
    acesso_do_piloto,
    compra_em_andamento,
    modelo,
    nascimento_do_documento,
    redator,
    tabelas_da_escrita,
    tela_das_respostas,
    tela_do_documento,
)
from contato import escrita_da_compra as escrita
from contato import escrita_pelas_versoes as versoes
from contato.escrita_da_compra import ESTUDO, TERMO
from contato.lambdas import compras_banco
from contato.lambdas import redator as na_nuvem
from scripts import copia_a_escrita
from tests.test_compra_em_andamento import abrir, andar, banco, certo, chamar, escolher, piloto, quem  # noqa: F401
from tests.test_entrada_da_escrita import completa
from tests.test_forma_da_compra import _banco_do_teste, mudar, onde  # noqa: F401
from tests.test_nascimento_do_documento import conferir_precos, corrigir, documento, enviar_e_aprovar
from tests.test_resposta_no_documento import responde

TABELAS = {"sem_ia": {"horario": [["Saúde", "da Saúde", "entrega", "", "em dia útil", "das 7h às 15h", "Pregão de teste", [2025, 1, 2], "", "das 7h às 15h"]], "vizinho": [], "endereco_de_obras": "", "fontes": {}},
           "agente_redator": {"ultimas_compras": []}}
CPF_INVENTADO = ".".join(("111", "444", "777")) + "-35"          # o repositório não guarda nenhum escrito inteiro, nem de mentira
DO_ESTUDO = """<documento>
ESTUDO TÉCNICO PRELIMINAR

1. DESCRIÇÃO DA NECESSIDADE

1.1. A secretaria precisa de cadeiras de rodas. A unidade usa [ABERTO 1: cadeiras por mês] por mês.

2. REQUISITOS DA CONTRATAÇÃO

2.1. A troca do produto com defeito sai em até 5 (cinco) dias úteis (sugestão: prazo mais comum em compras de Contagem).
</documento>
<conferir>
1. [quantidade] Quantas cadeiras a unidade usa por mês? (a) 40 (b) outra quantidade
</conferir>"""
DO_TERMO = """<documento>
TERMO DE REFERÊNCIA

1. OBJETO

1.1. Compra de cadeiras de rodas. A unidade usa [ABERTO 1: cadeiras por mês] por mês.

2. REQUISITOS DA CONTRATAÇÃO

2.1. Item 1, motivo do fabricante: [ABERTO 2: motivo do fabricante].

3. MODELO DE GESTÃO DO CONTRATO

3.1. Gestor do contrato: [ABERTO: nome, cargo e matrícula do gestor, campo fixo].
</documento>
<conferir>
2. [objeto] Por que a cadeira precisa ser deste fabricante?
</conferir>"""


class IA:
    """Responde o que o teste mandar, na ordem, como o cliente da chave paga. A resposta que é erro é levantada."""

    def __init__(self, *respostas):
        self.respostas, self.pedidos, self.recusadas, self.restam, self.caido = list(respostas), [], [], 6, ""

    def escrever(self, sistema, entrada, *, tarefa):
        self.pedidos.append((sistema, entrada, tarefa))
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return redator.Resposta(r, modelo.Uso(entrada=1000, saida=2000, cache_lidos=500), 80.0)

    def nao_serviu(self, tarefa, motivo):
        self.recusadas.append(motivo)


class Rodada:
    """A função da nuvem, com o banco de verdade do teste e a IA de mentira."""

    def __init__(self, monkeypatch, ia=None):
        self.ia, self.seguintes, self.pausas, self.ops, self.cai_em = ia, [], [], [], None
        monkeypatch.setattr(na_nuvem, "EscritorDaChavePaga", lambda *_a, **_k: ia)

    def invocar(self, _funcao, pedido):
        self.ops.append(pedido["op"])
        if self.cai_em and self.ops.count(pedido["op"]) == self.cai_em[1] and pedido["op"] == self.cai_em[0]:
            raise KeyboardInterrupt          # a nuvem cortou a função aqui
        return json.loads(json.dumps(compras_banco.handler(pedido), default=float))

    def escrever(self, usuario, compra, novo, resta=lambda: 900.0):
        return na_nuvem.escrever({"op": "redator.escrever", "usuario_id": usuario, "processo_id": compra, "documento_id": novo["documento_id"], "tipo": novo["tipo"]},
                                 banco=na_nuvem.Banco("banco", invocar=self.invocar, dormir=lambda _s: None), cliente=lambda: pytest.fail("abriu a chave"), resta=resta,
                                 chamar_a_seguinte=self.seguintes.append, dormir=self.pausas.append)


@pytest.fixture
def na_versao(monkeypatch, quem):  # noqa: F811
    def liga(versao, *respostas):
        monkeypatch.setenv(escrita.VARIAVEL_DA_VERSAO, versao)
        return Rodada(monkeypatch, IA(*respostas))
    return liga


def nasce(quem, banco, forma="licitacao"):  # noqa: F811
    """A compra completa, com modelo e preços, e o estudo que nasceu."""
    compra = abrir(quem["saude"], forma=forma)
    completa(banco, quem["saude"], compra)
    conferir_precos(quem["saude"], compra)
    return compra, escolher(quem["saude"], compra)["escrever"]


def textos(lido):
    return "\n".join(t for p in lido["partes"] for t in escrita.escritos(p))


def test_a_versao_sem_ia_escreve_os_dois_documentos_sem_chamar_modelo_nenhum(quem, banco, na_versao):  # noqa: F811
    r = na_versao("sem_ia")
    assert certo("escrita.ler_tabelas") == {} and certo("escrita.guardar_tabelas", tabelas=TABELAS)["sem_ia.horario"] == 1
    compra, estudo = nasce(quem, banco)
    assert r.escrever(quem["saude"], compra, estudo)["situacao"] == "pronto" and r.ia.pedidos == []
    lido = documento(quem["saude"], compra, ESTUDO)
    assert lido["documento"]["estado"] == "pronto" and len(lido["partes"]) >= 13 and "cadeira de rodas" in textos(lido) and not re.search(r"\[(?:PREENCHER|ESCOLHER)|\(sugest", textos(lido))
    enviar_e_aprovar(quem, compra, "estudo-tecnico")
    termo = enviar_e_aprovar(quem, compra, "pesquisa-de-precos")["escrever"]
    assert r.escrever(quem["central"], compra, termo)["situacao"] == "pronto"
    do_termo = documento(quem["saude"], compra, TERMO)
    feitas = [p for d in (lido, do_termo) for p in d["documento"]["escrita"]["perguntas"]]
    assert len({p["id"] for p in feitas}) <= 5 and not any("gestor" in p["texto"].lower() for p in feitas)
    medida = certo("escrita.medidas", usuario_id=quem["central"])
    assert [(m["tipo"], m["versao"], m["escritas"], m["tokens_entrada"], m["custo_usd"]) for m in medida["escritas"]] == [(ESTUDO, "sem_ia_4", 1, 0, 0), (TERMO, "sem_ia_4", 1, 0, 0)]
    assert certo("escrita.medidas", usuario_id=quem["obras"])["escritas"] == [] and certo("escrita.medidas", usuario_id=quem["central"], ate="2020-01-01")["escritas"] == []


def test_a_ia_cai_e_responde_torto_e_o_documento_sai_sozinho(quem, banco, na_versao):  # noqa: F811
    r = na_versao("agente_redator", redator.ServicoForaDoAr("o serviço do modelo respondeu 529", 7), "Desculpe, não consigo.", DO_ESTUDO)
    compra, estudo = nasce(quem, banco)
    assert r.escrever(quem["saude"], compra, estudo) == {"situacao": "pronto", "etapa": 1}
    assert r.pausas == [7] and len(r.ia.pedidos) == 3 and len(r.ia.recusadas) == 1 and not r.seguintes
    sistema, mensagem, tarefa = r.ia.pedidos[0]
    assert tarefa == redator.DA_ESCRITA and redator.modelo_da(tarefa) == ("claude-sonnet-5-6", "medium") and "VOCÊ" in sistema and "cadeira de rodas" in mensagem
    lido = documento(quem["saude"], compra, ESTUDO)
    assert [p["texto"] for p in lido["documento"]["escrita"]["perguntas"]] == ["Quantas cadeiras a unidade usa por mês?"]
    [m] = certo("escrita.medidas", usuario_id=quem["central"])["escritas"]
    assert (m["versao"], m["tokens_entrada"], m["tokens_saida"]) == ("agente_redator_5", 3000, 4000)          # a resposta que não serviu também foi paga
    assert m["custo_usd"] == pytest.approx(2 * (1000 * 2 + 500 * 0.1 + 2000 * 10) / 1e6 * 1.1, abs=2e-5)


def test_a_rodada_que_morre_depois_de_pagar_continua_do_mesmo_texto(quem, banco, na_versao):  # noqa: F811
    r = na_versao("agente_redator", DO_ESTUDO)
    compra, estudo = nasce(quem, banco)
    r.cai_em = ("documento.gravar_parte", 3)
    with pytest.raises(KeyboardInterrupt):
        r.escrever(quem["saude"], compra, estudo)
    assert documento(quem["saude"], compra, ESTUDO)["documento"]["estado"] == "escrevendo"
    r.cai_em = None
    assert r.escrever(quem["saude"], compra, estudo)["situacao"] == "pronto" and len(r.ia.pedidos) == 1


def test_sem_tempo_ou_sem_resposta_que_sirva_a_etapa_seguinte_continua_e_a_pessoa_nao_ve_erro(quem, banco, na_versao):  # noqa: F811
    r = na_versao("agente_redator", "nada", "nada", na_nuvem.SemTempo("restam 50 segundos"), DO_ESTUDO)
    compra, estudo = nasce(quem, banco)
    assert r.escrever(quem["saude"], compra, estudo) == r.escrever(quem["saude"], compra, estudo) == {"situacao": "continua", "etapa": 2} and [e["etapa"] for e in r.seguintes] == [2, 2]
    lido = documento(quem["saude"], compra, ESTUDO)
    andamento = tela_do_documento._andamento(lido["documento"], lido["partes"], "", {}, lido["compra"], ESTUDO, "compra", False)
    assert "O sistema está escrevendo." in andamento and tela_do_documento.SO_NO_FIM in andamento and "mesmo se você fechar esta página" in andamento and "tente" not in andamento.lower()
    assert r.escrever(quem["saude"], compra, estudo)["situacao"] == "pronto"


def termo_com_ia(quem, banco, r):  # noqa: F811
    compra, estudo = nasce(quem, banco)
    r.escrever(quem["saude"], compra, estudo)
    lido = documento(quem["saude"], compra, ESTUDO)
    responde(quem, compra, lido["documento"]["escrita"]["perguntas"][0]["id"], opcao=0)
    return compra


def test_o_termo_le_o_estudo_como_as_pessoas_o_deixaram_e_a_resposta_vale_nos_dois(quem, banco, na_versao):  # noqa: F811
    r = na_versao("agente_redator", DO_ESTUDO, DO_TERMO)
    compra = termo_com_ia(quem, banco, r)
    corrigir(quem["saude"], compra, ESTUDO, 2)
    dela = documento(quem["saude"], compra, ESTUDO)["partes"][1]["texto"]
    enviar_e_aprovar(quem, compra, "estudo-tecnico")
    termo = enviar_e_aprovar(quem, compra, "pesquisa-de-precos")["escrever"]
    assert r.escrever(quem["central"], compra, termo)["situacao"] == "pronto"
    lida = r.ia.pedidos[1][1]
    assert dela in lida and "[ABERTO 1: cadeiras por mês]" in lida and "prazo mais comum em compras de Contagem)" not in lida.partition("O ESTUDO TÉCNICO DESTA COMPRA")[2]
    lido = documento(quem["saude"], compra, TERMO)
    assert "A unidade usa 40 por mês." in lido["partes"][0]["texto"]


def test_sem_o_motivo_do_fabricante_o_termo_nao_e_enviado_e_com_ele_segue(quem, banco, na_versao):  # noqa: F811
    r = na_versao("agente_redator", DO_ESTUDO, DO_TERMO)
    compra = termo_com_ia(quem, banco, r)
    enviar_e_aprovar(quem, compra, "estudo-tecnico")
    r.escrever(quem["central"], compra, enviar_e_aprovar(quem, compra, "pesquisa-de-precos")["escrever"])
    lido = documento(quem["saude"], compra, TERMO)
    assert lido["documento"]["escrita"]["trava"] == [2]
    recusa = chamar("compra.andar", usuario_id=quem["saude"], processo_id=compra, etapa="termo-de-referencia", acao="enviou", por="secretaria")["resultado"]
    assert "falta escrever na parte 2 o motivo de escolher o fabricante" in recusa["recusado"] and onde(quem["saude"], compra) == ("termo-de-referencia", "conferir")
    motivo = next(p for p in lido["documento"]["escrita"]["perguntas"] if "fabricante" in p["texto"])
    responde(quem, compra, motivo["id"], {motivo["campos"][0]["id"]: "É a única que encaixa nas bases que a unidade já tem."}, tipo=TERMO)
    lido = documento(quem["saude"], compra, TERMO)
    # o gestor em branco não é pergunta, não conta como falta e não segura o envio
    assert lido["documento"]["escrita"]["trava"] == [] and lido["documento"]["escrita"]["faltam"] == 0 == lido["compra"]["documentos"][TERMO]["faltas"] and len(lido["documento"]["escrita"]["gestor"]) == 1
    assert andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")["feito"] is True


def test_o_gestor_ja_vem_com_o_ultimo_da_secretaria(quem, banco, na_versao):  # noqa: F811
    r = na_versao("agente_redator", DO_ESTUDO, DO_TERMO, DO_ESTUDO, DO_TERMO)
    for vez in (1, 2):
        compra = termo_com_ia(quem, banco, r)
        enviar_e_aprovar(quem, compra, "estudo-tecnico")
        r.escrever(quem["central"], compra, enviar_e_aprovar(quem, compra, "pesquisa-de-precos")["escrever"])
        [(nome, campo)] = documento(quem["saude"], compra, TERMO)["documento"]["escrita"]["gestor"].items()
        assert campo["valor"] == ("" if vez == 1 else "Pessoa de Teste, gerente")
        if vez == 1:
            responde(quem, compra, campo["id"], {"texto": "Pessoa de Teste, gerente"}, tipo=TERMO)
    assert "Gestor do contrato: Pessoa de Teste, gerente." in documento(quem["saude"], compra, TERMO)["partes"][2]["texto"]


def test_a_versao_sem_ia_roda_com_o_redator_desligado_e_a_outra_nao(monkeypatch):
    monkeypatch.setenv(na_nuvem.FUNCAO_BANCO, "banco")
    monkeypatch.setenv(na_nuvem.LIGADO, "0")
    monkeypatch.setattr(na_nuvem, "_rodada", lambda *_: {"situacao": "pronto"})
    for versao, tipo, situacao in (("sem_ia", TERMO, "pronto"), ("sem_ia", "edital", "desligado"), ("agente_redator", TERMO, "desligado"), ("desligada", TERMO, "desligado")):
        monkeypatch.setenv(escrita.VARIAVEL_DA_VERSAO, versao)
        assert na_nuvem.handler({"op": "redator.escrever", "tipo": tipo})["situacao"] == situacao


def test_a_tela_chama_quem_escreve_so_para_o_que_esta_ligado(monkeypatch):
    monkeypatch.delenv(tela_do_documento.VARIAVEL_DO_REDATOR, raising=False)
    monkeypatch.setenv(tela_do_documento.VARIAVEL_DA_ESCRITA, "funcao")
    monkeypatch.setenv(escrita.VARIAVEL_DA_VERSAO, "sem_ia")
    assert tela_do_documento.redator_ligado(TERMO) and not tela_do_documento.redator_ligado("edital")
    monkeypatch.setenv(escrita.VARIAVEL_DA_VERSAO, "desligada")
    assert not tela_do_documento.redator_ligado(TERMO)


def test_o_programa_da_versao_nao_ve_nenhuma_chave_do_sistema(monkeypatch):
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "chave-de-mentira")
    assert set(versoes._ambiente()) <= {"PATH", "LD_LIBRARY_PATH", "TMPDIR", "LANG", "PYTHONUTF8", "PYTHONHASHSEED", "PYTHONDONTWRITEBYTECODE", "PYTHONPATH"}
    with pytest.raises(versoes.ProgramaParou, match="sem_ia_4 parou: KeyError") as erro:
        versoes.rodar({"versao": "sem_ia", "nome": "sem_ia_4", "tipo": "termo", "tabelas": {}, "pacote": {"texto": "não pode aparecer"}}, lambda *_: pytest.fail("perguntou"))
    assert "aparecer" not in str(erro.value)


def test_a_data_em_que_a_autoridade_aprovou_seguir_sem_estudo_sai_do_sistema():
    pacote = {"entrada": {"alem_das_seis": {"estudo_da_mesma_compra": "dispensado, com justificativa: x. A autoridade aprovou a justificativa em 03/01/2027"}}}
    arquivos = {"termo.txt": "2.1. O estudo não foi feito. Aprovação: [PREENCHER, pergunta 2: cargo e data].\n", "o_que_conferir.txt": "1. Uma?\n2. A autoridade aprovou? ( ) Sim ( ) Não\n"}
    saem = versoes.com_a_aprovacao(arquivos, pacote)
    assert saem == {"termo.txt": "2.1. O estudo não foi feito. Aprovação: da autoridade, em 03/01/2027.\n", "o_que_conferir.txt": "1. Uma?\n"}
    assert versoes.com_a_aprovacao(arquivos, {"entrada": {}}) == arquivos


def test_a_sugestao_que_a_pessoa_mudou_no_estudo_chega_mudada_ao_termo():
    raw = versoes.re.search(r"<documento>\n(.*)</documento>", DO_ESTUDO, re.S)[1]
    e = escrita.converter({ESTUDO: raw}, "")[ESTUDO]
    s = e["sugestoes"][0]
    ficha = escrita.na_ficha({}, ESTUDO, e)
    ficha["escrita"][ESTUDO]["feito"] = {"versao": "agente_redator", "arquivos": {"estudo.txt": raw}}
    assert versoes.estudo_de_agora(ficha, e["partes"], "agente_redator")["estudo.txt"] == raw and versoes.estudo_de_agora(ficha, e["partes"], "sem_ia") == {}
    ficha["respostas"] = {escrita.id_da_sugestao(s): {"opcao": None, "valores": {}, "sugestao": {"trecho": s["trecho"], "valor": s["valor"], "agora": "10 dias úteis"}}}
    assert "A troca do produto com defeito sai em até 10 dias úteis.\n" in versoes.estudo_de_agora(ficha, e["partes"], "agente_redator")["estudo.txt"]


@pytest.mark.parametrize("nome,gestor,fabricante", [
    ("nome, cargo e matrícula (Gestor)", True, False), ("nome, cargo e matrícula do gestor, campo fixo", True, False), ("gestor do contrato", True, False), ("nome do fiscal", False, False),
    ("nome do gestor e do fiscal", False, False), ("prazo que o gestor tem para responder", False, False), ("motivo do fabricante", False, True), ("motivo do fabricante, item 2", False, True), ("motivo", False, False)])
def test_o_lugar_do_gestor_e_o_do_fabricante(nome, gestor, fabricante):
    assert (escrita.e_do_gestor(nome), escrita.e_do_fabricante(nome)) == (gestor, fabricante)


# ---- o fabricante

def com_o_item(quem, banco, item, mais=()):  # noqa: F811
    """A compra de uma coisa só, ou com mais itens, com os preços e o modelo."""
    itens = [{"tipo": None, "codigo": None, "quantidade": "40", "texto": t, "unidade": "unidade"} for t in (item, *mais)]
    compra = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=itens)["id"]
    mudar(quem["saude"], compra, "licitacao")
    completa(banco, quem["saude"], compra)
    conferir_precos(quem["saude"], compra)
    return compra, escolher(quem["saude"], compra)["escrever"]


NAO_INDICA = "não indica fabricante nem modelo"


@pytest.mark.parametrize("item", ["cartucho de toner HP CF258A original", "impressora térmica Zebra ZD220", "pneu 175/70 R13 marca Pirelli"])
def test_a_versao_sem_ia_reconhece_o_fabricante_e_o_envio_espera_o_motivo(quem, banco, na_versao, item):  # noqa: F811
    r = na_versao("sem_ia")
    compra, estudo = com_o_item(quem, banco, item)
    r.escrever(quem["saude"], compra, estudo)
    lido = documento(quem["saude"], compra, ESTUDO)
    e = lido["documento"]["escrita"]
    assert NAO_INDICA not in textos(lido) and len(e["trava"]) == 1 and len(e["perguntas"]) + len(e["avisos"]) <= 5
    assert "recusado" in chamar("compra.andar", usuario_id=quem["saude"], processo_id=compra, etapa="estudo-tecnico", acao="enviou", por="secretaria")["resultado"]
    motivo = next(p for p in e["perguntas"] if "fabricante" in p["texto"])
    responde(quem, compra, motivo["id"], {motivo["campos"][0]["id"]: "As máquinas que a unidade já tem só aceitam este."})
    enviar_e_aprovar(quem, compra, "estudo-tecnico")
    r.escrever(quem["central"], compra, enviar_e_aprovar(quem, compra, "pesquisa-de-precos")["escrever"])
    lido = documento(quem["saude"], compra, TERMO)
    assert "As máquinas que a unidade já tem só aceitam este." in textos(lido) and NAO_INDICA not in textos(lido) and lido["documento"]["escrita"]["trava"] == []


def test_a_versao_sem_ia_so_pede_o_motivo_do_item_que_indica_e_nao_trava_o_que_so_cita(quem, banco, na_versao):  # noqa: F811
    r = na_versao("sem_ia")
    compra, estudo = com_o_item(quem, banco, "cartucho de toner HP CF258A original", ["mouse sem fio"])
    r.escrever(quem["saude"], compra, estudo)
    lido = documento(quem["saude"], compra, ESTUDO)
    assert "O motivo de indicar o fabricante no item 1 é este:" in textos(lido) and len(lido["documento"]["escrita"]["trava"]) == 1
    for item, frase in (("cartucho de toner compatível com HP CF258A", "A especificação cita HP CF258A como exemplo, ou para dizer com o que o produto precisa funcionar."), ("papel sulfite a4 branco", NAO_INDICA)):
        compra, estudo = com_o_item(quem, banco, item)
        r.escrever(quem["saude"], compra, estudo)
        lido = documento(quem["saude"], compra, ESTUDO)
        assert frase in textos(lido) and lido["documento"]["escrita"]["trava"] == []


@pytest.mark.parametrize("frase,lugar,pergunta", [
    ("Item 1, motivo do fabricante: ", "por que precisa ser HP", "Por que o item 1 precisa ser HP original? (a) compatibilidade com as máquinas (b) outro"),
    ("A escolha da HP se justifica assim: ", "justificativa da HP", "Por que o item 1 precisa ser HP original?"),
    ("O item 1 é da HP. ", "uso com as máquinas", "Qual é o motivo de escolher este fabricante?"),
    ("O item 1 é da Foobar: ", "razão", "Por que o item 1 precisa ser Foobar?"),
    ("Indica-se o fabricante HP por este motivo: ", "dado", "O preço está certo? (a) sim (b) não")])
def test_o_lugar_do_motivo_do_fabricante_e_reconhecido_com_qualquer_nome(frase, lugar, pergunta):
    texto = f"1. OBJETO\n\n1.1. Compra de toner.\n\n2. REQUISITOS\n\n2.1. {frase}[ABERTO 1: {lugar}].\n"
    e = escrita.converter({TERMO: texto}, f"1. [objeto] {pergunta}\n")[TERMO]
    assert escrita.sem_o_motivo_do_fabricante(e["partes"]) == [2] and e["perguntas"][0]["lugares"] == list(escrita.lugares(e["partes"]))


@pytest.mark.parametrize("frase,lugar,pergunta", [
    ("Validade: ", "prazo dado pelo fabricante", "Qual é a validade mínima? (a) 12 meses (b) outro prazo"), ("Motivo da compra: ", "motivo", "Por que a secretaria precisa disto?"),
    ("Modelo de gestão: ", "nome do fiscal", "Quem é o fiscal?"), ("Entrega: ", "prazo", "Por que a entrega do item 1 precisa ser em 5 dias?")])
def test_o_que_nao_e_motivo_do_fabricante_nao_trava(frase, lugar, pergunta):
    texto = f"1. OBJETO\n\n1.1. Compra de toner.\n\n2. REQUISITOS\n\n2.1. {frase}[ABERTO 1: {lugar}].\n"
    assert escrita.sem_o_motivo_do_fabricante(escrita.converter({TERMO: texto}, f"1. [objeto] {pergunta}\n")[TERMO]["partes"]) == []


# ---- o documento escrito de novo, depois de respondido

DE_NOVO = """<documento>
ESTUDO TÉCNICO PRELIMINAR

1. DESCRIÇÃO DA NECESSIDADE

1.1. A secretaria quer cadeiras de rodas. Cada unidade gasta [ABERTO 1: cadeiras por mês] no mês. Há [ABERTO 2: salas] salas, [ABERTO 3: rampas] rampas, [ABERTO 4: leitos] leitos e [ABERTO 5: macas] macas.

2. REQUISITOS DA CONTRATAÇÃO

2.1. A empresa troca o produto com defeito em até 5 (cinco) dias úteis (sugestão: prazo mais comum em compras de Contagem).
</documento>
<conferir>
1. [quantidade] De onde sai o número de cadeiras que a unidade gasta? (a) 50 (b) outro número
2. [quantidade] Quantas salas?
3. [quantidade] Quantas rampas?
4. [quantidade] Quantos leitos?
5. [quantidade] Quantas macas?
</conferir>"""


def de_novo(quem, banco, na_versao, segunda, antes=None):  # noqa: F811
    """O estudo respondido, a forma que muda e o estudo escrito outra vez pela IA."""
    r = na_versao("agente_redator", DO_ESTUDO, segunda)
    compra, estudo = nasce(quem, banco)
    r.escrever(quem["saude"], compra, estudo)
    e = documento(quem["saude"], compra, ESTUDO)["documento"]["escrita"]
    responde(quem, compra, e["perguntas"][0]["id"], {e["perguntas"][0]["campos"][0]["id"]: "77"}, opcao=1)
    responde(quem, compra, e["sugestoes"][0]["id"], {"texto": "10 dias úteis"})
    novo = mudar(quem["saude"], compra, "compra_por_ata", "Ata 1/2026")["escrever"]
    assert r.escrever(quem["saude"], compra, novo)["situacao"] == "pronto"
    return r, documento(quem["saude"], compra, ESTUDO)


def test_a_ia_que_pergunta_de_novo_com_outras_palavras_recebe_a_resposta_de_antes(quem, banco, na_versao):  # noqa: F811
    r, lido = de_novo(quem, banco, na_versao, DE_NOVO)
    e = lido["documento"]["escrita"]
    assert "gasta 77 no mês" in lido["partes"][0]["texto"] and "em até 10 dias úteis" in lido["partes"][1]["texto"]
    assert [(p["texto"], p["respondida"]) for p in e["perguntas"]][0] == ("Quantas cadeiras a unidade usa por mês?", True) and len(e["perguntas"]) == 5 and "ficaram_fora" not in lido["documento"]
    lida = r.ia.pedidos[1][1]
    assert lida.endswith("a primeira nova leva o número 2.") and "1. Quantas cadeiras a unidade usa por mês? (a) 40 (b) outra quantidade Lugares: [ABERTO 1: cadeiras por mês]" in lida and "Restam 4 das 5" in lida
    assert "JÁ RESPONDEU" not in r.ia.pedidos[0][1]


def test_a_respondida_conta_nas_cinco_e_a_resposta_que_perdeu_o_lugar_aparece_na_pagina(quem, banco, na_versao):  # noqa: F811
    outra = DE_NOVO.replace("[ABERTO 1: cadeiras por mês]", "[ABERTO 1: gasto médio]").replace("A empresa troca o produto com defeito em até 5 (cinco) dias úteis", "O conserto sai em 3 (três) dias")
    _, lido = de_novo(quem, banco, na_versao, outra)
    e, fora = lido["documento"]["escrita"], lido["documento"]["ficaram_fora"]
    assert len(e["perguntas"]) == 4 and not any(p["respondida"] for p in e["perguntas"])          # a que já foi respondida é a quinta
    assert [(x["nome"], x["dito"]) for x in fora] == [("Quantas cadeiras a unidade usa por mês?", "outra quantidade: 77"), ("a mudança de “5 (cinco) dias úteis”", "10 dias úteis")]
    pagina = tela_das_respostas.ficaram_fora(lido["documento"])
    assert "2 respostas não entraram no texto novo" in pagina and "A resposta que estava nele era “10 dias úteis”." in pagina and "Você" not in pagina


def test_a_ia_que_obedece_deixa_o_lugar_e_so_devolve_as_perguntas_novas(quem, banco, na_versao):  # noqa: F811
    obedece = re.sub(r"(?m)^1\. \[quantidade\].*\n", "", DE_NOVO)
    _, lido = de_novo(quem, banco, na_versao, obedece)
    assert "gasta 77 no mês" in lido["partes"][0]["texto"] and [p["respondida"] for p in lido["documento"]["escrita"]["perguntas"]] == [True, False, False, False, False]


def test_o_termo_escrito_de_novo_mantem_o_que_foi_respondido_nele_e_no_estudo(quem, banco, na_versao):  # noqa: F811
    outro = DO_TERMO.replace("motivo do fabricante: [ABERTO 2: motivo do fabricante]", "escolha da marca: [ABERTO 2: razão da marca]").replace("Por que a cadeira precisa ser deste fabricante?", "Qual é o motivo de indicar esta marca?")
    r = na_versao("agente_redator", DO_ESTUDO, DO_TERMO, outro)
    compra = termo_com_ia(quem, banco, r)
    enviar_e_aprovar(quem, compra, "estudo-tecnico")
    termo = enviar_e_aprovar(quem, compra, "pesquisa-de-precos")["escrever"]
    r.escrever(quem["central"], compra, termo)
    motivo = next(p for p in documento(quem["saude"], compra, TERMO)["documento"]["escrita"]["perguntas"] if "fabricante" in p["texto"])
    responde(quem, compra, motivo["id"], {motivo["campos"][0]["id"]: "É a única que encaixa nas bases."}, tipo=TERMO)
    completa(banco, quem["saude"], compra, motivo={"motivo": "As cadeiras de duas unidades quebraram.", "data": "2099-11-30", "prioridade": "alta", "vinculo": ""})
    cadastro = compra_em_andamento.do_cadastro(banco, quem["saude"], compra)
    with acesso_do_piloto.acao_do_usuario(banco, quem["saude"]) as a:
        novo = nascimento_do_documento.nascer(a, quem["saude"], compra, cadastro)
    assert novo["tipo"] == TERMO and r.escrever(quem["central"], compra, novo)["situacao"] == "pronto"
    lido = documento(quem["saude"], compra, TERMO)
    e = lido["documento"]["escrita"]
    assert "A unidade usa 40 por mês." in lido["partes"][0]["texto"] and "É a única que encaixa nas bases." in lido["partes"][1]["texto"]
    assert e["trava"] == [] and [p["respondida"] for p in e["perguntas"]] == [True, True] and "ficaram_fora" not in lido["documento"]
    lida = r.ia.pedidos[2][1]
    assert "O estudo já usou 2 das 5 perguntas" in lida and "2. Por que a cadeira precisa ser deste fabricante? Lugares: [ABERTO 2: motivo do fabricante]" in lida


def test_a_opcao_escolhida_entra_tambem_quando_a_frase_nova_e_outra(quem, banco, na_versao):  # noqa: F811
    """A opção em palavras só entra sozinha quando o lugar é a resposta inteira. Já respondida, ela entra na frase nova, e a pessoa não responde outra vez."""
    def texto(frase):
        return re.sub(r"A unidade usa.*por mês\.", frase, DO_ESTUDO).replace("Quantas cadeiras a unidade usa por mês? (a) 40 (b) outra quantidade", "De onde vem o número? (a) troca das quebradas (b) outra base")
    r = na_versao("agente_redator", texto("Base: [ABERTO 1: base do número]."), texto("O número de cadeiras sai de [ABERTO 1: base do número] e da fila."))
    compra, estudo = nasce(quem, banco)
    r.escrever(quem["saude"], compra, estudo)
    responde(quem, compra, documento(quem["saude"], compra, ESTUDO)["documento"]["escrita"]["perguntas"][0]["id"], opcao=0)
    r.escrever(quem["saude"], compra, mudar(quem["saude"], compra, "compra_por_ata", "Ata 1/2026")["escrever"])
    lido = documento(quem["saude"], compra, ESTUDO)
    assert "O número de cadeiras sai de troca das quebradas e da fila." in lido["partes"][0]["texto"] and [p["respondida"] for p in lido["documento"]["escrita"]["perguntas"]] == [True]


def test_a_pergunta_nova_com_o_numero_de_uma_respondida_nao_recebe_a_resposta_dela():
    roda = importlib.util.spec_from_file_location("roda", versoes.PASTA / "roda.py")
    modulo = importlib.util.module_from_spec(roda)
    roda.loader.exec_module(modulo)
    resposta = "<documento>\n1.1. [ABERTO 1: salas] salas e [ABERTO 1: cadeiras por mês] cadeiras, com [ABERTO 2: rampas].\n</documento>\n<conferir>\n1. [quantidade] Quantas salas?\n2. [quantidade] Quantas rampas?\n</conferir>"
    feitas = "1. [quantidade] Quantas cadeiras por mês? (a) 40 (b) outra\n"
    assert modulo.sem_numero_repetido(resposta, feitas, {1: ["cadeiras por mês"]}) == (
        "<documento>\n1.1. [ABERTO 3: salas] salas e [ABERTO 1: cadeiras por mês] cadeiras, com [ABERTO 2: rampas].\n</documento>\n<conferir>\n3. [quantidade] Quantas salas?\n2. [quantidade] Quantas rampas?\n</conferir>")
    for repetida in ("Quantas cadeiras por mês? (a) 40 (b) outra", "De onde saem?"):          # o mesmo texto, ou o mesmo lugar
        assert modulo.sem_numero_repetido(f"<documento>[ABERTO 1: cadeiras por mês]</documento><conferir>\n1. {repetida}\n</conferir>", feitas, {1: ["cadeiras por mês"]}).endswith("<conferir>\n</conferir>")


def test_a_pergunta_parecida_so_vale_como_a_mesma_quando_nao_ha_duvida():
    def igual(a, b, lugares=((), ())):
        return escrita.mesma_pergunta({"texto": a, "lugares": lugares[0]}, {"texto": b, "lugares": lugares[1]})
    assert igual("Quanto já se gastou em 2027 no mesmo ramo, para o limite da dispensa?", "Quanto a Prefeitura já gastou em 2027 no mesmo ramo, para o limite da dispensa?")
    assert igual("Qual é a base?", "De onde vem?", (["conta que resulta em 40"], ["Conta que resulta em 40"])) and igual("De onde vêm as 40? Informe também a data.", "De onde vêm as 40?")
    assert not igual("Qual é o prazo de troca do produto?", "Qual é o prazo de entrega do produto?") and not igual("Qual é o prazo de entrega do item 1, em dias úteis?", "Qual é o prazo de entrega do item 2, em dias úteis?")
    assert not igual("Um?", "Dois?", (["prazo"], ["prazo"]))


def test_a_versao_sem_ia_escrita_de_novo_nao_passa_das_cinco(quem, banco, na_versao):  # noqa: F811
    r = na_versao("sem_ia")
    compra, estudo = nasce(quem, banco)
    r.escrever(quem["saude"], compra, estudo)
    e = documento(quem["saude"], compra, ESTUDO)["documento"]["escrita"]
    for p in e["perguntas"]:
        responde(quem, compra, p["id"], {c["id"]: "conforme o processo" for c in p["campos"]}, opcao=len(p["opcoes"]) - 1 if p["opcoes"] else None)
    completa(banco, quem["saude"], compra, motivo={"motivo": "As cadeiras de duas unidades quebraram.", "data": "2099-11-30", "prioridade": "alta", "vinculo": ""})
    r.escrever(quem["saude"], compra, mudar(quem["saude"], compra, "compra_por_ata", "Ata 1/2026")["escrever"])
    depois = documento(quem["saude"], compra, ESTUDO)["documento"]["escrita"]
    novas = {p["texto"] for p in depois["perguntas"] if not p["respondida"]} | set(depois["avisos"])
    assert len(novas | {p["texto"] for p in e["perguntas"]}) <= 5


# ---- a verba, que mora num campo só

def test_a_verba_fica_no_campo_e_a_resposta_da_mesma_parte_continua_mudando(quem, banco, na_versao):  # noqa: F811
    """O banco guarda a marca no lugar do código. Sem a mesma marca na ficha, o sistema acharia que alguém corrigiu a parte, e a resposta não mudaria mais."""
    com_a_verba = DO_ESTUDO.replace("por mês] por mês.", "por mês] por mês. A despesa corre pela dotação 1131.10.301.0002.2074, natureza 33903000, fonte 01500000.")
    r = na_versao("agente_redator", com_a_verba, DO_TERMO)
    compra, estudo = nasce(quem, banco)
    r.escrever(quem["saude"], compra, estudo)
    pergunta = documento(quem["saude"], compra, ESTUDO)["documento"]["escrita"]["perguntas"][0]
    for vez, numero in enumerate(("40", "77")):
        responde(quem, compra, pergunta["id"], {pergunta["campos"][0]["id"]: numero}, opcao=1)
        lido = documento(quem["saude"], compra, ESTUDO)
        assert f"A unidade usa {numero} por mês. A despesa corre pela dotação 1131.10.301.0002.2074.33903000.01500000." in lido["partes"][0]["texto"], vez
        assert "VERBA DA COMPRA" not in json.dumps([lido["partes"], lido["documento"]["escrita"]], ensure_ascii=False) and lido["documento"]["escrita"]["faltam"] == 0
    assert "não se escreve no texto" in responde(quem, compra, pergunta["id"], {pergunta["campos"][0]["id"]: "1131.10.302.0002.2075.33903000"}, opcao=1)["recusado"]
    enviar_e_aprovar(quem, compra, "estudo-tecnico")
    r.escrever(quem["central"], compra, enviar_e_aprovar(quem, compra, "pesquisa-de-precos")["escrever"])
    lida = r.ia.pedidos[1][1].partition("O ESTUDO TÉCNICO DESTA COMPRA")[2]
    assert "A unidade usa [ABERTO 1: cadeiras por mês] por mês. A despesa corre pela dotação 1131.10.301.0002.2074, natureza 33903000, fonte 01500000." in lida          # ninguém corrigiu a parte
    completa(banco, quem["saude"], compra, dotacao={"codigo": "1131.10.302.0002.2075.33903000", "fonte": "01500000", "nome_da_acao": "", "natureza": "material de consumo"})
    assert "dotação 1131.10.302.0002.2075.33903000.01500000." in documento(quem["saude"], compra, ESTUDO)["partes"][0]["texto"]


# ---- a cópia

def test_cada_arquivo_e_o_que_a_copia_deixou_e_nenhum_traz_dado_de_compra():
    for versao, v in versoes.versoes().items():
        pasta = versoes.PASTA / versao
        assert {str(a.relative_to(pasta)) for a in pasta.rglob("*") if a.is_file() and "__pycache__" not in a.parts} == set(v["arquivos"])
        dados = {n: (pasta / n).read_bytes() for n in v["arquivos"]}
        assert {n: hashlib.sha256(d).hexdigest() for n, d in dados.items()} == v["arquivos"], "a mudança é na pasta da versão, e a cópia vem de novo (scripts/copia_a_escrita.py)"
        assert copia_a_escrita.o_que_nao_pode(dados) == []


def test_a_copia_para_quando_ha_dado_de_compra_e_tira_as_tabelas_do_codigo():
    assert copia_a_escrita.o_que_nao_pode({"a.py": f"# Pregão 12/2025 de teste\nx = '{CPF_INVENTADO}'\n".encode()}) == ["a.py: CPF, linha 2", "a.py: número de compra, linha 1"]
    codigo = "TABELA = [1, 'é', 2]\nVIZINHO = [3]\nENDERECO_DE_OBRAS = 'rua'\nz = 'ção'\n"
    assert copia_a_escrita.sem_o_horario(codigo) == "TABELA = []\nVIZINHO = []\nENDERECO_DE_OBRAS = ''\nz = 'ção'\n"
    fontes = "FONTES = {'lei, x': ('Lei', (2021, 1, 1), ''), 'outra': ('Termo', (2025, 1, 1), 'y')}\nA = S('a', 'b', 'outra', 'trecho copiado')\nB = P('a', 'b', 'c', 'outra', 'trecho', 'se')\n"
    assert copia_a_escrita.sem_as_fontes(fontes) == "FONTES = {'lei, x': ('Lei', (2021, 1, 1), '')}\nA = S('a', 'b', 'outra', '')\nB = P('a', 'b', 'c', 'outra', '', 'se')\n"


def test_as_tabelas_fora_do_formato_ou_com_cpf_sao_recusadas(quem):  # noqa: F811
    for ruim in ({}, {**TABELAS, "sem_ia": {}}, {**TABELAS, "agente_redator": {"ultimas_compras": [{"trecho": f"CPF {CPF_INVENTADO}"}]}}):
        assert chamar("escrita.guardar_tabelas", tabelas=ruim)["ok"] is False
    assert tabelas_da_escrita.CHAVE and certo("escrita.ler_tabelas") == {}


def test_o_nome_da_funcao_chega_a_tela_pelo_terraform():
    tela = (Path(__file__).parents[1] / "carga_mapa/terraform/compras_tela.tf").read_text(encoding="utf-8")
    assert f'{tela_do_documento.VARIAVEL_DA_ESCRITA} = var.escrita_da_compra == "sem_ia"' in tela
