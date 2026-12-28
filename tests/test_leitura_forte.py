"""A leitura forte do documento pronto (contato/redator_leitura_forte.py), com um modelo de mentira e o banco com o usuário do ar.

Os sete pontos: a chave desligada não muda nada, o estudo sozinho e o termo com o estudo ao lado, a troca por programa, o campo em aberto com a pergunta, a segunda leitura só do que mudou,
o passo próprio com a página dizendo "conferindo" e a volta para a conferência de hoje quando a leitura falha, e a parte fixa primeiro com o custo gravado. E os dois casos da pessoa."""
import json
import re
from types import SimpleNamespace

import pytest

from contato import redator_conferencia, redator_leitura_forte as forte
from contato.lambdas import redator as na_nuvem
from tests.test_redator_na_nuvem import PARTE, banco, caso, certo, piloto, quem, resposta  # noqa: F401

DE_HOJE, FORTE = "Você é a última leitura de um documento de contratação", "Você é a última leitura de um documento de uma compra pública"
LETRA = "A cláusula {} explica o cuidado do item na sala de espera."


def _escreve(achados):
    """O modelo de mentira que escreve um parágrafo só de cada parte e, na leitura forte, devolve o que `achados(volta, pedido)` mandar."""
    def responde(pedido, sistema):
        if sistema.startswith(FORTE):
            volta = 2 if "segunda e última volta" in pedido else 1
            dito = achados(volta, pedido)
            return dito if isinstance(dito, str) else json.dumps({"p": dito}, ensure_ascii=False)
        if "Escreva só as partes abaixo" in pedido:
            return "\n".join(PARTE.format(n) + "\n\n" + LETRA.format(chr(64 + int(n))) for n in re.findall(r"PARTE (\d+): ", pedido)) or "{}"
        return resposta(pedido)
    return responde


def _fortes(caso):  # noqa: F811
    return [p for p in caso.mentira.pedidos if "<pedido_e_respostas_do_servidor>" in p]


def _com_a_letra(caso):  # noqa: F811
    return {p["ordem"]: p for p in certo("documento.ler", **caso.compra)["partes"] if "A cláusula " in (p["texto"] or "")}


@pytest.fixture
def ligada(monkeypatch):
    monkeypatch.setenv(na_nuvem.LEITURA_FORTE, "1")


def _troca(trecho, novo, **mais):
    return {"n": 3, "c": "contradiz", "q": "a sala de espera não existe neste órgão", "l": [[trecho, novo]], **mais}


def test_desligada_nada_muda_e_a_leitura_de_hoje_roda(caso):  # noqa: F811
    assert na_nuvem.os.environ.get(na_nuvem.LEITURA_FORTE) is None
    assert caso.rodar()["situacao"] == "pronto" and caso.seguintes == [] and _fortes(caso) == []


def test_o_passo_proprio_troca_o_trecho_grava_o_custo_e_a_pagina_diz_que_confere(caso, banco, ligada):  # noqa: F811
    vistas, alvo = [], {}

    def achados(volta, pedido):
        vistas.append((volta, certo("documento.ler", **caso.compra).get("conferindo")))
        if volta == 1:
            alvo.update(ordem=min(_com_a_letra(caso)))
            letra = LETRA.format(chr(64 + alvo["ordem"]))
            return [_troca(letra, letra.replace("sala de espera", "sala de atendimento"))]
        return []
    caso.mentira.responde = _escreve(achados)
    assert caso.rodar() == {"situacao": "continua", "etapa": 2} and caso.seguintes[0]["leitura"] == "forte" and _fortes(caso) == []
    assert not certo("documento.ler", **caso.compra).get("conferindo")
    assert caso.rodar(evento=caso.seguintes[0])["situacao"] == "pronto"
    parte = certo("documento.ler", **caso.compra)["partes"][alvo["ordem"] - 1]
    assert "sala de atendimento" in parte["texto"] and any(a["porque"].startswith("O sistema reescreveu este trecho") for a in parte["avisos"])
    assert vistas == [(1, True), (2, True)] and not any(p.startswith(DE_HOJE) for p in caso.mentira.pedidos)
    primeira, segunda = _fortes(caso)
    assert "<estudo>" in primeira and "trocas_feitas" in segunda and "<estudo>" not in segunda
    linhas = banco.execute("SELECT tarefa, count(*) AS n FROM chamada_de_ia WHERE tarefa = %s GROUP BY 1", (forte.TAREFA,)).fetchall()
    assert [(l["tarefa"], l["n"]) for l in linhas] == [(forte.TAREFA, 2)]


def test_a_leitura_que_falha_deixa_o_documento_sair_como_hoje_e_a_que_caiu_nao_paga_de_novo(caso, ligada, monkeypatch):  # noqa: F811
    sistemas = []
    de_antes = _escreve(lambda volta, pedido: "isto não é o combinado")
    caso.mentira.responde = lambda pedido, sistema: sistemas.append(sistema[:90]) or de_antes(pedido, sistema)
    caso.rodar()
    r = caso.rodar(evento=caso.seguintes[0])
    assert r["situacao"] == "pronto" and sum(s.startswith(FORTE) for s in sistemas) == 1 and any(s.startswith(DE_HOJE) for s in sistemas)


def test_a_leitura_que_morreu_no_meio_so_usa_a_resposta_que_ja_foi_paga(caso, ligada, monkeypatch):  # noqa: F811
    caso.mentira.responde = _escreve(lambda volta, pedido: [])
    caso.rodar()
    inteiro = na_nuvem.redator.Redacao.escrever
    with monkeypatch.context() as m, pytest.raises(na_nuvem.DocumentoParou):
        m.setattr(na_nuvem.redator.Redacao, "escrever", lambda self, p: (inteiro(self, p), (_ for _ in ()).throw(na_nuvem.DocumentoParou("a função morreu")))[0])
        caso.rodar(evento=caso.seguintes[0])
    antes = len(_fortes(caso))
    certo("documento.retomar", usuario_id=caso.compra["usuario_id"], processo_id=caso.compra["processo_id"], tipo=caso.compra["tipo"])
    assert caso.rodar()["situacao"] in ("continua", "pronto")
    if caso.seguintes[1:]:
        caso.rodar(evento=caso.seguintes[-1])
    assert len(_fortes(caso)) == antes == 1


def test_a_pessoa_corrige_enquanto_a_leitura_corre_o_texto_dela_fica_e_o_apontamento_vira_aviso(caso, ligada):  # noqa: F811
    feito = {}

    def achados(volta, pedido):
        if volta == 2:
            return []
        dela, outra = sorted(_com_a_letra(caso))[:2]
        p = certo("documento.ler", **caso.compra)["partes"][dela - 1]
        certo("documento.corrigir_parte", **caso.compra, ordem=dela, texto=p["texto"] + "\n\nTexto da pessoa.", sobre=p["id"])
        feito.update(dela=dela, outra=outra)
        return [_troca(LETRA.format(chr(64 + n)), LETRA.format(chr(64 + n)).replace("sala de espera", "sala de atendimento")) for n in (dela, outra)]
    caso.mentira.responde = _escreve(achados)
    caso.rodar()
    assert caso.rodar(evento=caso.seguintes[0])["situacao"] == "pronto"
    partes = {p["ordem"]: p for p in certo("documento.ler", **caso.compra)["partes"]}
    dela, outra = partes[feito["dela"]], partes[feito["outra"]]
    assert dela["por"] == "pessoa" and dela["texto"].endswith("Texto da pessoa.") and "sala de espera" in dela["texto"]
    assert any(a["porque"].startswith("Confira: a sala de espera não existe") for a in dela["avisos"])
    assert "sala de atendimento" in outra["texto"] and outra["por"] == "sistema"


def test_o_termo_so_comeca_com_o_estudo_aprovado(caso):  # noqa: F811
    r = certo("documento.comecar", usuario_id=caso.compra["usuario_id"], processo_id=caso.compra["processo_id"], tipo="termo_de_referencia")
    assert "nao pode ser escrito agora" in r["recusado"]


# ---- a troca e a pergunta, sem banco

def _parte(texto, ordem=1, quadros=()):
    return SimpleNamespace(ordem=ordem, chave="objeto", titulo="Objeto", texto=texto, quadros=list(quadros), avisos=[], exigencias=[], frases=[], estado="pronta")


def _r(partes, tipo="estudo_tecnico", estudo=None):
    fatos = redator_conferencia.Fatos(["A compra tem 10 cadeiras e a entrega leva 30 dias.", "Prazo de 30 dias."], 2026)
    return SimpleNamespace(tipo=tipo, partes=partes, compra={"itens": [{"texto": "cadeira de rodas", "quantidade": 10}]}, ficha={"regras": {}, "decide": {}}, estudo=estudo, fatos=fatos, ano=2026,
                           so_dela=redator_conferencia.Antigo(""), da_pessoa=[], campos_da_leitura=set(), trocar_no_banco=None, gravar=lambda p, e: None)


def _fontes(r):
    return forte.Fontes(forte.numeros("10 cadeiras 30 dias"), forte.numeros("5 dias, art. 41"), r.fatos, r.so_dela, set())


@pytest.mark.parametrize("texto, trecho, novo, mais, porque", [
    ("Entrega em 30 dias. Entrega em 30 dias.", "Entrega em 30 dias.", "Entrega em 30 dias úteis.", {}, "aparece 2 vezes"),
    ("A garantia segue o art. 40 da Lei 14.133/2021.", "segue o art. 40 da Lei 14.133/2021", "é de 30 dias", {}, "some do documento a citação art. 40"),
    ("A garantia segue o art. 40 da Lei 14.133/2021.", "segue o art. 40", "segue o art. 41", {"z": 1}, ""),
    ("A entrega é na sede.", "na sede", "na sede em 77 dias", {}, "número sem origem"),
    ("A entrega é na sede.", "na sede", "na sede em 30 dias", {}, ""),
    ("São 10 cadeiras.", "10 cadeiras", "10 cadeiras, em 2 entregas de 5", {"k": [["2*5", "11"]]}, "a conta não fecha"),
    ("A entrega é na sede.", "na sede", "[FALTA: o endereço]", {}, "sem a pergunta"),
    ("A entrega é na sede.", "na sede", "[FALTA: o endereço]", {"g": "Onde é a entrega?"}, ""),
    ("O prazo é o do edital.", "O prazo é o do edital.", "", {"a": "art. 6º"}, "a lei exige"),
])
def test_a_troca_so_entra_quando_o_programa_deixa(texto, trecho, novo, mais, porque):
    r = _r([_parte(texto)])
    x = forte.ler_resposta(json.dumps({"p": [_troca(trecho, novo, **mais)]}))[0]
    recusado = forte.recusa(x, r.partes, _fontes(r))
    assert (porque in recusado) if porque else recusado == ""


def test_o_que_so_a_prefeitura_sabe_vira_campo_com_a_pergunta_e_a_sugestao_so_com_fonte():
    r = _r([_parte("A entrega é na sede. O fiscal confere na hora.")])
    achados = forte.ler_resposta(json.dumps({"p": [
        _troca("na sede", "[FALTA: o endereço da entrega]", g="Onde é a entrega?", r="Na sede da rua Principal"),
        _troca("na hora", "em [FALTA: o prazo da conferência]", g="Em quantos dias o fiscal confere?", r="5 dias", f="art. 140 da Lei 14.133/2021")]}))
    assert len(forte._por(r, r.partes, achados, _fontes(r))) == 2
    com, sem = sorted((a["porque"] for a in r.partes[0].avisos), key=len, reverse=True)
    assert "Sugestão do sistema: 5 dias. Fonte: art. 140" in com and sem == "Pergunta à secretaria: Onde é a entrega?"
    assert r.campos_da_leitura == {"[FALTA: o endereço da entrega]", "[FALTA: o prazo da conferência]"}


def test_o_termo_vai_com_o_estudo_aprovado_ao_lado_e_a_parte_fixa_e_sempre_a_mesma():
    termo, estudo = _r([_parte("O termo.")], "termo_de_referencia", "O estudo aprovado."), _r([_parte("O estudo.")])
    assert "<estudo_aprovado>\nO estudo aprovado." in forte.entrada(termo, termo.partes, "") and "estudo_aprovado" not in forte.entrada(estudo, estudo.partes, "")
    assert forte.sistema().startswith(FORTE) and forte.lei_de_toda_compra() in forte.sistema() and "cadeira" not in forte.sistema()
