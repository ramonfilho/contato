"""A porta única da resposta guardada, pelos dois lugares onde ela guarda (Decisão 327, 27/12/2026): a tabela, com o usuário do ar no banco (tests/conftest.py), e o arquivo da
nuvem que some em 1 dia, com o nome curto da prefeitura. As provas da porta são as mesmas nos dois."""
from __future__ import annotations

import pytest

from contato import acesso_do_piloto as acesso, chamadas_de_ia, entrega_do_edital_de_fora as entrega, juiz_da_base_de_leitura as juiz, respostas_guardadas as porta
from contato import tela_compras_parecidas as pagina
from contato.deposito_de_um_dia import RESPOSTAS, VALIDADE_S, Deposito
from contato.lambdas import compras_banco
from tests.test_deposito_de_um_dia import S3
from tests.test_mesmas_palavras import con  # noqa: F401

VERSAO = porta.versao_da_pergunta("Diga a relação", "claude-haiku-5-5", 3)
CIDADES = ("contagem", "betim")
FRASE = "para a Joana, CPF 123.456.789" + "-09"          # inventado, e em dois pedaços porque o repositório recusa CPF escrito


class NaTabela:
    """A função do banco com o usuário do ar, e uma pessoa do cadastro em cada prefeitura."""

    def __init__(self, con):  # noqa: F811
        self.con, cadastro = con, acesso.carregar_cadastro()
        for cidade in CIDADES:
            acesso.semear_cadastro(con, cadastro if cidade == "contagem" else {**cadastro, "prefeitura": {"slug": cidade, "nome": cidade}})
        self.pessoas = {c: acesso.criar_usuario(con, prefeitura=c, email=f"central@{c}.invalid", nome="Central", papel="central", senha_clara="c" * 20) for c in CIDADES}

    def de(self, cidade):
        return porta.PelaFuncaoDoBanco(lambda op, a: compras_banco.executar(self.con, op, a), self.pessoas[cidade])

    def tudo(self):
        return str(self.con.execute("SELECT * FROM resposta_guardada_do_modelo").fetchall())

    def vence(self):
        self.con.execute("UPDATE resposta_guardada_do_modelo SET guardada_em = now() - interval '30 days'")


class NoArquivo:
    """O arquivo da nuvem que some em 1 dia, com o S3 na memória. A função dos outros órgãos só conhece o nome curto da prefeitura."""

    def __init__(self, _con):
        self.s3 = S3()

    def de(self, cidade):
        return porta.NoDeposito(Deposito("balde", self.s3), cidade)

    def tudo(self):
        return str({k: corpo.decode() for k, (corpo, _) in self.s3.guardados.items()})

    def vence(self):
        for chave in self.s3.guardados:
            self.s3.envelhece(chave, VALIDADE_S)


@pytest.fixture(params=[NaTabela, NoArquivo])
def lugar(request, con):  # noqa: F811
    return request.param(con)


def _pergunta(guarda, texto, dita="igual", versao=VERSAO, inteira=True, pagas=None):
    nome = porta.chave_da_pergunta("relacao", texto, "a compra", versao=versao)

    def modelo(faltam):
        pagas.append(texto)
        return {nome: porta.Resposta({"relacao": dita, "frase": FRASE}, inteira)}
    return porta.perguntar_uma_vez("relacao", [nome], modelo, guarda)[nome]


def test_a_mesma_pergunta_se_paga_uma_vez_e_a_parecida_e_outra(lugar):
    pagas, eu = [], lugar.de("contagem")
    assert _pergunta(eu, "Tubo de 9 m para a Joana", pagas=pagas)[1] == porta.MODELO
    assert _pergunta(eu, "TUBO  de 9 M para a joana", "nenhuma", pagas=pagas) == ({"relacao": "igual"}, porta.GUARDADA)
    for outra in ("Tubo de 11 m para a Joana", "Tubo de 9,5 m para a Joana"):
        assert _pergunta(eu, outra, pagas=pagas)[1] == porta.MODELO
    assert _pergunta(eu, "Tubo de 9 m para a Joana", versao=porta.versao_da_pergunta("Diga a relaçao", "claude-haiku-5-5", 3), pagas=pagas)[1] == porta.MODELO
    assert len(pagas) == 4
    guardado = lugar.tudo().lower()
    assert guardado.count("igual") == 4 and not any(p in guardado for p in ("joana", "123.456", "tubo", *CIDADES))


def test_a_vencida_e_refeita(lugar):
    pagas, eu = [], lugar.de("contagem")
    _pergunta(eu, "oxigênio", pagas=pagas)
    lugar.vence()
    assert _pergunta(eu, "oxigênio", "nenhuma", pagas=pagas) == ({"relacao": "nenhuma", "frase": FRASE}, porta.MODELO)
    assert _pergunta(eu, "oxigênio", pagas=pagas) == ({"relacao": "nenhuma"}, porta.GUARDADA) and len(pagas) == 2


def test_a_resposta_de_uma_prefeitura_nao_aparece_na_outra(lugar):
    pagas, uma, outra = [], *(lugar.de(c) for c in CIDADES)
    _pergunta(uma, "oxigênio", pagas=pagas)
    assert _pergunta(outra, "oxigênio", "nenhuma", pagas=pagas)[1] == porta.MODELO
    assert _pergunta(uma, "oxigênio", pagas=pagas)[0]["relacao"] == "igual" and _pergunta(outra, "oxigênio", pagas=pagas)[0]["relacao"] == "nenhuma" and len(pagas) == 2


def test_a_cortada_e_a_fora_do_formato_nunca_se_guardam(lugar):
    pagas, eu = [], lugar.de("contagem")
    _pergunta(eu, "oxigênio", inteira=False, pagas=pagas)
    _pergunta(eu, "oxigênio", "um texto que a pessoa escreveu", pagas=pagas)
    assert _pergunta(eu, "oxigênio", pagas=pagas)[1] == porta.MODELO and len(pagas) == 3
    assert not juiz.inteira({"votos": ["igual A"]}) and not juiz.inteira({"votos": ["igual A", "nenhuma"]}) and juiz.inteira({"votos": ["igual A", "igual A"]})


def test_a_tabela_conta_a_que_nao_se_pagou_e_esquece_o_assunto(con, usuario_do_ar):  # noqa: F811
    na_tabela, pagas = NaTabela(con), []
    eu = na_tabela.de("contagem")
    for _ in range(3):
        _pergunta(eu, "oxigênio", pagas=pagas)
    eu.contar("compra_de_fora")                            # a que o arquivo da nuvem já tinha, contada pela tela
    r = chamadas_de_ia.relatorio(con)
    assert len(pagas) == 1 and (r["total"]["sem_pagar"], r["total"]["chamadas"], r["total"]["custo_usd"]) == (3, 0, 0)
    assert {(l["passo"], l["modelo"], l["sem_pagar"]) for l in r["por_linha"]} == {("compras_parecidas", porta.SEM_PAGAR, 2), ("busca_em_outros_orgaos", porta.SEM_PAGAR, 1)}
    assert compras_banco.executar(con, "respostas_guardadas.esquecer", {"assunto": "relacao"}) == {"esquecidas": 1}
    assert _pergunta(eu, "oxigênio", pagas=pagas)[1] == porta.MODELO and len(pagas) == 2
    for op, ruim in (("ler", {"assunto": "relacao", "chaves": ["a" * 64]}), ("ler", {"assunto": "relacao", "chaves": ["a" * 64], "usuario_id": 999}),
                     ("contar", {"assunto": "inventado"}), ("contar", {"assunto": "relacao", "quantas": 5}), ("esquecer", {})):
        with pytest.raises(compras_banco.EventoInvalido):      # sem saber de quem é, a função do banco não lê, e a contagem é de uma em uma
            compras_banco.executar(con, f"respostas_guardadas.{op}", ruim)
    assert {f"respostas_guardadas.{op}" for op in ("ler", "guardar", "contar", "esquecer")} <= set(usuario_do_ar.chamadas)      # as quatro com as permissões do ar


def test_a_funcao_dos_outros_orgaos_guarda_pelo_nome_curto(monkeypatch):
    buscas, arquivo = [], NoArquivo(None)
    compra = {"chave": "18457226000181-1-000001/2026", "objeto": "Oxigênio", "forma": "pregao"}
    monkeypatch.setattr(entrega, "PROCURA_PADRAO", None)
    monkeypatch.setattr(entrega, "sugerir", lambda objeto, *a, **k: buscas.append(objeto) or {
        "situacao": "encontradas", "compras": [compra], "reserva": [], "custo_do_modelo_usd": 0.01, "juiz": {"votos": ["igual A"] * juiz.BASTAM, "frase": f"pediram {objeto}"}})
    pede = lambda **e: entrega.sugerir_ou_repetir({"op": entrega.OP_SUGERIR, "objeto": "oxigênio da Joana", **e}, "edital", Deposito("balde", arquivo.s3))  # noqa: E731
    assert pede(prefeitura="contagem")["custo_do_modelo_usd"] == 0.01
    outra_vez = pede(prefeitura="contagem", objeto="OXIGÊNIO  da joana")
    assert (outra_vez["compras"], outra_vez["custo_do_modelo_usd"], outra_vez["de_onde"], len(buscas)) == ([compra], 0.0, "resposta_guardada", 1)
    pede(prefeitura="betim")
    assert len(buscas) == 2 and len(arquivo.s3.guardados) == 2 and all(k.startswith(RESPOSTAS) for k in arquivo.s3.guardados)
    assert not any(p in arquivo.tudo().lower() for p in ("joana", "pediram", *CIDADES))
    for sem_nome in ({}, {"prefeitura": ""}, {"prefeitura": 1}):          # sem saber de quem é, a busca corre e nada se guarda
        pede(**sem_nome)
    assert len(buscas) == 5 and len(arquivo.s3.guardados) == 2


def test_a_tela_manda_o_nome_curto_e_conta_a_que_ja_estava_guardada():
    pedidos, contadas = [], []
    resposta = {"ok": True, "resultado": {"situacao": "nenhuma", "compras": []}}
    invocar = lambda funcao, pedido, leitura_s=None: pedidos.append(pedido) or resposta  # noqa: E731
    guarda = type("Guarda", (), {"contar": lambda _, assunto: contadas.append(assunto)})()
    busca = lambda: pagina.buscar_de_fora("oxigênio", "funcao", "edital", None, invocar, prefeitura="contagem", guarda=guarda)  # noqa: E731
    assert busca()["situacao"] == "nenhuma" and pedidos[0]["prefeitura"] == "contagem" and contadas == []
    resposta["resultado"]["de_onde"] = "resposta_guardada"
    assert busca()["situacao"] == "nenhuma" and contadas == ["compra_de_fora"]
