"""O campo que a pessoa esvaziou continua vazio: a sugestão do sistema só entra onde ela nunca mexeu (02/01/2027)."""
from __future__ import annotations

import html
import re

from contato import complemento_do_pedido as complemento
from contato import endereco_e_motivo
from contato import acesso_do_piloto as acesso
from contato import verba_da_compra
from tests.test_complemento_pela_tela import _campos, pedido, saude  # noqa: F401 - as peças de teste de lá
from tests.test_dotacao_da_compra import FONTE, VELHA, aberta, lei  # noqa: F401
from tests.test_pedido_pelo_catalogo import con, fonte, tok, tratar  # noqa: F401
from tests.test_requisicao_e_liberacoes import banco, certo, com_precos, piloto, quem  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401


def _marcada(corpo):
    return re.findall(r'name="dotacao" type="radio" value="([^"]*)" checked', html.unescape(corpo))


def _envia(quem, n, dotacao, endereco="Rua A, 10", **mais):  # noqa: F811
    return certo("complemento.confirmar", usuario_id=quem["saude"], processo_id=n, motivo={"motivo": "A unidade nova precisa.", "aconteceu": "", "outro": "", "data": "2027-03-15"},
                 entrega={"endereco": endereco, "partes": "1", "prazo_dias": "15", "prazo_uteis": False}, variacoes=[], plano={"no_plano": True}, dotacao=dotacao, seguir=True, **mais)


def _trocas(banco, quem, n):  # noqa: F811
    with acesso.visao_do_usuario(banco, quem["saude"]) as v:
        return [(t["o_que"], t["antes"], t["depois"], t["usuario_id"]) for t in endereco_e_motivo.trocas(v, n)]


def test_a_verba_esvaziada_continua_vazia_em_toda_volta_a_pagina_e_o_historico_diz_quem_tirou(com_precos, lei, banco, quem, site):  # noqa: F811
    n = aberta(banco, quem, {"codigo": VELHA + FONTE})
    assert _marcada(site.pagina("saude", "/completar", f"processo={n}")) == [VELHA + FONTE]
    _envia(quem, n, {"codigos": []})
    for _ in range(3):          # cada abertura da página era uma chance de a sugestão voltar
        corpo = site.pagina("saude", "/completar", f"processo={n}")
        assert _marcada(corpo) == ["outra"], "Nenhuma destas é a escolha dela"
        assert f'value="{VELHA}{FONTE}"' in corpo, "a verba que saiu continua entre as opções"
    lido = certo("compra.ler", usuario_id=quem["saude"], processo_id=n)
    assert "verba" in lido["falta_no_pedido"] and not lido["pedido"]["dotacao"].get("verbas")
    (o_que, antes, depois, por), = _trocas(banco, quem, n)
    assert o_que == "a verba" and VELHA in antes and depois == "" and por == quem["saude"]
    historico = html.unescape(site.pagina("central", "/compra", f"processo={n}&painel=historico"))
    assert "Mudou a verba" in historico and "Ficou sem preencher." in historico
    _envia(quem, n, {"codigos": [VELHA + FONTE]})
    assert _marcada(site.pagina("saude", "/completar", f"processo={n}")) == [VELHA + FONTE], "ela pode escolher de novo"


def test_a_sugestao_que_ela_tirou_na_primeira_vez_nao_volta_nem_com_a_resposta_da_ia(com_precos, lei, banco, quem, site):  # noqa: F811
    from tests.test_compra_em_andamento import abrir
    n = abrir(quem["saude"])
    c = complemento.ler(banco, quem["saude"], n)
    sugerida = c["pedido"]["dotacao"]["verbas"][0]["codigo"]
    _envia(quem, n, {"codigos": []})
    complemento.o_modelo_disse(banco, quem["saude"], n, respostas={"dotacao": "DOTACOES: 1, 2"})
    c = complemento.ler(banco, quem["saude"], n)
    assert not c["pedido"]["dotacao"]["verbas"] and "dotacao" not in c["perguntas"]
    assert sugerida in [verba_da_compra.escrito(o) for o in c["opcoes"]["dotacao"]]
    assert _marcada(site.pagina("saude", "/completar", f"processo={n}")) == ["outra"]
    assert [(o, d, p) for o, _, d, p in _trocas(banco, quem, n)] == [("a verba", "", quem["saude"])]


def test_o_endereco_esvaziado_nao_recebe_a_sugestao_de_novo(com_precos, lei, banco, quem, site):  # noqa: F811
    n = aberta(banco, quem, {"codigo": VELHA + FONTE})
    _envia(quem, n, {"codigos": [VELHA + FONTE]}, endereco="")
    for _ in range(2):
        assert complemento.ler(banco, quem["saude"], n)["pedido"]["entrega"]["endereco"] == ""
    assert ("o endereço da entrega", "", quem["saude"]) in [(o, d, p) for o, _, d, p in _trocas(banco, quem, n)]


def test_a_linha_antiga_com_a_sugestao_dentro_tambem_se_le_vazia(con, fonte, saude, pedido):  # noqa: F811
    """Até 02/01/2027 quem esvaziava a verba gravava a sugestão junto do aviso de que seguiu sem ela."""
    tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)
    con.execute("INSERT INTO complemento_do_pedido (processo_id, assunto, valor, opcoes, origem, pelo_modelo, confirmado, usuario_id, gravado_em) "
                "SELECT processo_id, assunto, valor || '{\"seguiu\": true}', opcoes, origem, pelo_modelo, false, usuario_id, gravado_em FROM complemento_do_pedido WHERE processo_id = %s AND assunto = 'dotacao' ORDER BY id DESC LIMIT 1", (int(pedido),))
    assert _marcada(tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]) == ["outra"]


def test_dos_precos_em_diante_a_verba_esvaziada_segue_vazia(com_precos, lei, banco, quem, site):  # noqa: F811
    from tests.test_requisicao_e_liberacoes import ate_a_requisicao
    n = aberta(banco, quem, {"codigo": VELHA + FONTE})
    _envia(quem, n, {"codigos": []})
    ate_a_requisicao(quem, termo="A vigência é de 12 meses.", compra=n)
    for _ in range(2):
        assert _marcada(site.pagina("saude", "/completar", f"processo={n}")) == ["outra"]


def test_a_pagina_abre_e_grava_quando_a_verba_foi_gravada_antes_da_entrega(com_precos, lei, banco, quem, site):  # noqa: F811
    from tests.test_compra_em_andamento import abrir
    n = abrir(quem["saude"])
    assert certo("complemento.trocar_verba", usuario_id=quem["saude"], processo_id=n, dotacao={"codigos": [VELHA + FONTE]})["feito"] is True
    corpo = site.pagina("saude", "/completar", f"processo={n}")
    assert 'name="endereco"' in corpo and _marcada(corpo) == [VELHA + FONTE]
    r = site.abre("saude", "/completar", campos={"processo": str(n), "acao": "confirmar", "seguir": "0", "endereco": "Rua Dois, 225", "motivo": "", "data": "", "dotacao": VELHA + FONTE})
    assert r["statusCode"] == 400 and "Rua Dois, 225" in html.unescape(r["body"]), "o que ela escreveu volta ao campo"
