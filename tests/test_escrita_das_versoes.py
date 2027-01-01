"""As duas versões do programa que escreve dentro do sistema: o texto sai sozinho, a IA que cai é chamada de novo, e nada do que foi pago se perde (01/01/2027).

A compra, as respostas da IA e as tabelas daqui são inventadas. A conta contra as compras da medida, com a resposta salva da IA, roda no Mac, porque os casos não vão para o repositório."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from contato import escrita_da_compra as escrita
from contato import escrita_pelas_versoes as versoes
from contato import modelo, redator, tabelas_da_escrita, tela_do_documento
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
    return "\n".join(t for p in lido["partes"] for t in escrita._escritos(p))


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
