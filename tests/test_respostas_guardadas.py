"""A porta única da resposta guardada, com o usuário do ar no banco (Decisão 327, 27/12/2026)."""
from __future__ import annotations

import pytest

from contato import chamadas_de_ia, juiz_da_base_de_leitura as juiz, respostas_guardadas as porta
from contato.lambdas import compras_banco
from tests.conftest import url_admin_teste, url_com_esquema
from tests.test_mesmas_palavras import con  # noqa: F401
from tests.usuario_do_ar import UsuarioDoAr

VERSAO = porta.versao_da_pergunta("Diga a relação", "claude-haiku-5-5", 3)


@pytest.fixture
def no_ar(con, monkeypatch):  # noqa: F811
    """A função do banco com as permissões do ar, e uma pessoa em cada uma de duas prefeituras."""
    usuario = UsuarioDoAr(lambda esquema: url_com_esquema(url_admin_teste(), esquema))
    monkeypatch.setattr(compras_banco, "_executar", usuario.nas_operacoes(compras_banco._executar))
    pessoas = [type("Pessoa", (), {"prefeitura_id": n})() for n in (1, 2)]
    monkeypatch.setattr(compras_banco.acesso_do_piloto, "usuario_por_id", lambda _con, quem: pessoas[quem - 1])
    yield lambda quem: porta.PelaFuncaoDoBanco(lambda op, a: compras_banco.executar(con, op, a), quem)
    usuario.sumir()


def _pergunta(guarda, texto, dita="igual", versao=VERSAO, inteira=True, pagas=None):
    nome = porta.chave_da_pergunta("relacao", texto, "a compra", versao=versao)

    def modelo(faltam):
        pagas.append(texto)
        return {nome: porta.Resposta({"relacao": dita, "frase": "para a Joana, CPF 123.456.789-09"}, inteira)}
    return porta.perguntar_uma_vez("relacao", [nome], modelo, guarda)[nome]


def test_a_mesma_pergunta_se_paga_uma_vez_e_a_parecida_e_outra(no_ar, con):  # noqa: F811
    pagas, eu = [], no_ar(1)
    assert _pergunta(eu, "Tubo de 9 m para a Joana", pagas=pagas)[1] == porta.MODELO
    assert _pergunta(eu, "TUBO  de 9 M para a joana", "nenhuma", pagas=pagas) == ({"relacao": "igual"}, porta.GUARDADA)
    for outra in ("Tubo de 11 m para a Joana", "Tubo de 9,5 m para a Joana"):
        assert _pergunta(eu, outra, pagas=pagas)[1] == porta.MODELO
    assert _pergunta(eu, "Tubo de 9 m para a Joana", versao=porta.versao_da_pergunta("Diga a relaçao", "claude-haiku-5-5", 3), pagas=pagas)[1] == porta.MODELO
    assert len(pagas) == 4
    linhas = str(con.execute("SELECT * FROM resposta_guardada_do_modelo").fetchall()).lower()
    assert "joana" not in linhas and "123.456" not in linhas and "tubo" not in linhas
    total = chamadas_de_ia.relatorio(con)["total"]
    assert (total["sem_pagar"], total["chamadas"], total["custo_usd"]) == (1, 0, 0)


def test_a_vencida_e_a_esquecida_sao_refeitas(no_ar, con):  # noqa: F811
    pagas, eu = [], no_ar(1)
    _pergunta(eu, "oxigênio", pagas=pagas)
    con.execute("UPDATE resposta_guardada_do_modelo SET guardada_em = now() - interval '30 days'")
    assert _pergunta(eu, "oxigênio", "nenhuma", pagas=pagas) == ({"relacao": "nenhuma", "frase": "para a Joana, CPF 123.456.789-09"}, porta.MODELO)
    assert _pergunta(eu, "oxigênio", pagas=pagas) == ({"relacao": "nenhuma"}, porta.GUARDADA)
    assert compras_banco.executar(con, "respostas_guardadas.esquecer", {"assunto": "relacao"}) == {"esquecidas": 1}
    assert _pergunta(eu, "oxigênio", pagas=pagas)[1] == porta.MODELO and len(pagas) == 3


def test_a_resposta_de_uma_prefeitura_nao_aparece_na_outra(no_ar):
    pagas = []
    _pergunta(no_ar(1), "oxigênio", pagas=pagas)
    assert _pergunta(no_ar(2), "oxigênio", "nenhuma", pagas=pagas)[1] == porta.MODELO
    assert _pergunta(no_ar(1), "oxigênio", pagas=pagas)[0]["relacao"] == "igual" and _pergunta(no_ar(2), "oxigênio", pagas=pagas)[0]["relacao"] == "nenhuma" and len(pagas) == 2
    with pytest.raises(compras_banco.EventoInvalido):      # sem saber de quem é, a função do banco não lê
        no_ar(1)._chamar("respostas_guardadas.ler", {"assunto": "relacao", "chaves": ["a" * 64]})


def test_a_cortada_e_a_fora_do_formato_nunca_se_guardam(no_ar):
    pagas, eu = [], no_ar(1)
    _pergunta(eu, "oxigênio", inteira=False, pagas=pagas)
    _pergunta(eu, "oxigênio", "um texto que a pessoa escreveu", pagas=pagas)
    assert _pergunta(eu, "oxigênio", pagas=pagas)[1] == porta.MODELO and len(pagas) == 3
    assert not juiz.inteira({"votos": ["igual A"]}) and not juiz.inteira({"votos": ["igual A", "nenhuma"]}) and juiz.inteira({"votos": ["igual A", "igual A"]})
