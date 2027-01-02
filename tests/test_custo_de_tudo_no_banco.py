"""O custo de tudo o que chama o modelo vai ao banco por um ponto só, carga_mapa/rodada.py (27/12/2026). Cada entrada do sistema roda aqui com o serviço do modelo trocado na rede,
e o pedido que ela manda ao banco passa pela gravação de verdade. A chamada nova sem registro reprova em tests/test_toda_chamada_paga_e_anotada.py."""
from __future__ import annotations

import io
import json
import time
from pathlib import Path

import pytest

from carga_mapa import rodada
from contato import atualizacao_da_noite, aviso_de_lentidao as aviso, chamadas_de_ia, escolha_do_item, juiz_da_base_de_leitura as juiz, juiz_dos_precos, nuvem
from contato import classificador_das_decisoes as classificador
from contato import entrega_do_edital_de_fora as de_fora
from contato import tela_do_piloto as tela
from contato.registro import PedidoInvalido
from tests.test_busca_e_custo_do_piloto import con, fonte  # noqa: F401 - o banco de compras do teste

USO = {"input_tokens": 1000, "output_tokens": 20, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}


def _servico(texto="nenhuma"):
    corpo = json.dumps({"stop_reason": "end_turn", "usage": USO, "content": [{"type": "text", "text": texto}]}).encode()
    return lambda requisicao, timeout: io.BytesIO(corpo)


@pytest.fixture
def ao_banco(con, monkeypatch):  # noqa: F811
    from contato.lambdas import compras_banco
    idas = []

    def disparar(funcao, evento, **_):
        assert funcao == "banco-de-compras"
        idas.append(evento)
        evento = json.loads(json.dumps(evento))       # como a nuvem entrega
        compras_banco.executar(con, evento.pop("op"), evento)
    monkeypatch.setattr(nuvem, "disparar", disparar)
    monkeypatch.setenv(tela.VARIAVEL_FUNCAO, "banco-de-compras")
    monkeypatch.setenv(de_fora.VARIAVEL_FUNCAO_DO_CUSTO, "banco-de-compras")
    con.execute("DELETE FROM chamada_de_ia")
    return idas


def _linhas(con):  # noqa: F811
    return [tuple(l.values()) for l in map(dict, con.execute("SELECT passo, documento, tipo, tarefa, estado, tokens_entrada, custo_usd > 0 AS pagou FROM chamada_de_ia ORDER BY id").fetchall())]


@pytest.mark.parametrize(("endereco", "consulta", "passo", "documento"), [
    ("/pedido", "", "novo_pedido", None), ("/compras-parecidas", "processo=12&tipo=edital", "compras_parecidas", "Compra 12"), ("/precos", "processo=7", "pesquisa_de_precos", "Compra 7")])
def test_a_tela_grava_o_que_perguntou_com_a_parte_do_sistema_e_a_compra(con, ao_banco, monkeypatch, endereco, consulta, passo, documento):  # noqa: F811
    monkeypatch.setattr(tela, "_atender", lambda evento: [juiz.chamar("k", {"model": juiz.MODELO, "system": s, "messages": []}, _servico()) for s in (juiz.SISTEMA, juiz_dos_precos.SISTEMA_DO_ITEM)])
    evento = {"rawPath": tela.BASE_PADRAO + endereco, "rawQueryString": consulta}
    tela.handler(evento)
    assert _linhas(con) == [(passo, documento, "leitura", tarefa, "ok", 1000, True) for tarefa in ("escolha_da_compra", "tipo_do_item")] and len(ao_banco) == 1
    monkeypatch.setattr(tela, "_atender", lambda evento: {})
    tela.handler(evento)
    assert len(ao_banco) == 1       # quem não perguntou nada não vai ao banco


def test_a_pergunta_que_falhou_a_pagina_que_caiu_e_a_funcao_dos_outros_orgaos_tambem_gravam(con, ao_banco, monkeypatch):  # noqa: F811
    def caiu(requisicao, timeout):
        raise TimeoutError

    def atender(evento):
        juiz.chamar("k", {"system": juiz.SISTEMA_DE_FORA}, _servico())
        juiz.chamar("k", {"system": juiz.SISTEMA_DE_FORA}, caiu)
    monkeypatch.setattr(de_fora, "_atender", atender)
    with pytest.raises(juiz.ErroDoJuiz):
        de_fora.handler({"op": de_fora.OP_SUGERIR})
    assert _linhas(con) == [("compras_de_outros_orgaos", None, "leitura", "escolha_em_outros_orgaos", *resto) for resto in (("ok", 1000, True), ("falhou", 0, False))]


def test_a_leitura_da_noite_grava_mesmo_quando_para_no_meio(con, ao_banco, monkeypatch):  # noqa: F811
    def classifica(*_, **__):
        classificador.chama("k", classificador.pedido("decisão", classificador.PAR[0]), _servico())
        raise RuntimeError("parou")
    monkeypatch.setattr(classificador, "classifica", classifica)
    with pytest.raises(RuntimeError):
        atualizacao_da_noite.classifica_e_grava(lambda op, dados: nuvem.disparar("banco-de-compras", {"op": op, **dados}), [], "k", "regra_e_par")
    assert _linhas(con) == [("leitura_da_noite", None, "leitura", "classificacao_da_decisao", "ok", 1000, True)]


def test_o_banco_fora_do_ar_nao_derruba_o_pedido_e_a_linha_vai_uma_vez_so_no_seguinte(con, ao_banco):  # noqa: F811
    juiz.chamar("k", {"system": juiz.SISTEMA}, _servico())

    def fora(evento):
        raise nuvem.NuvemErro("fora do ar")
    assert rodada.gravar_chamadas(fora, "compras_parecidas") == 0
    enviar = lambda evento: nuvem.disparar("banco-de-compras", evento)  # noqa: E731
    assert rodada.gravar_chamadas(enviar, "compras_parecidas") == 1
    enviar(ao_banco[0])                            # a nuvem entregou o mesmo pedido duas vezes
    assert len(_linhas(con)) == 1


def test_a_linha_fora_da_regra_nao_segura_as_outras(con):  # noqa: F811
    boa = {"passo": "novo_pedido", "documento": None, "tipo": "leitura", "tarefa": "escolha_da_compra", "modelo": "m", "uso": juiz.tokens(USO), "custo": 0.01, "lote": False, "itens": 1,
           "inicio": "2026-12-27T10:00:00-03:00", "novo_run_id": "a" * 32}
    assert chamadas_de_ia.gravar_varias(con, [{**boa, "tipo": "outro"}, boa]) == {"gravadas": 1, "recusadas": 1}
    for errado in ([], [boa] * 201, {"linhas": boa}):
        with pytest.raises(PedidoInvalido):
            chamadas_de_ia.gravar_varias(con, errado)


def test_toda_pergunta_do_juiz_tem_nome_e_toda_parte_do_sistema_tem_rotulo():
    from contato import tela_visual
    perguntas = {getattr(m, n) for m in (juiz, juiz_dos_precos) for n in dir(m) if n.startswith("SISTEMA")} | {str(escolha_do_item.corpo_na_hora("x", [])["system"])}
    assert perguntas <= set(juiz.TAREFAS) and "pergunta_sem_nome" not in juiz.TAREFAS.values()
    escritos = "".join((Path(__file__).parent.parent / "contato" / a).read_text(encoding="utf-8") for a in (
        "tela_do_piloto.py", "entrega_do_edital_de_fora.py", "atualizacao_da_noite.py", "prova_do_par.py", "lambdas/redator.py", "respostas_guardadas.py"))
    assert all(f'"{passo}"' in escritos for passo in tela_visual.PASSO_ROTULO) and tela_visual.rotulo_do_passo("pesquisa_de_precos") == "Pesquisa de preços"


def _avisos(capsys):
    return [json.loads(l.removeprefix(aviso.DA_IA)) for l in capsys.readouterr().out.splitlines() if l.startswith(aviso.DA_IA)]


def test_a_chamada_que_falha_deixa_uma_linha_curta_no_registro_e_a_boa_nao(con, ao_banco, monkeypatch, capsys):  # noqa: F811
    """A falha vai da pergunta ao e-mail, com o serviço do modelo trocado na rede: nada é pago."""
    def caiu(requisicao, timeout):
        raise TimeoutError

    def atender(evento):
        juiz.chamar("k", {"system": juiz.SISTEMA, "messages": [{"role": "user", "content": "cadeira para Maria da Silva"}]}, _servico())
        for _ in range(3):
            with pytest.raises(juiz.ErroDoJuiz):
                juiz.chamar("k", {"system": juiz.SISTEMA, "messages": [{"role": "user", "content": "cadeira para Maria da Silva"}]}, caiu)
    monkeypatch.setattr(tela, "_atender", atender)
    tela.handler({"rawPath": tela.BASE_PADRAO + "/compras-parecidas", "rawQueryString": "processo=12"})
    saida = capsys.readouterr().out
    linhas = [l for l in saida.splitlines() if l.startswith(aviso.DA_IA)]
    assert len(linhas) == 3 and len(_linhas(con)) == 4 and "Maria" not in saida and "Compra 12" not in "".join(linhas)
    assert all(set(json.loads(l.removeprefix(aviso.DA_IA))) == {"passo", "tarefa", "hora", "estado"} for l in linhas)
    agora, emails = time.time(), []
    monkeypatch.setenv(aviso.VARIAVEL_DO_TOPICO, "arn:de:mentira")
    aviso.conferir(agora=lambda: agora + 60, mandar=lambda *email: emails.append(email),
                   ler=lambda grupos, frases, inicio, fim: [(agora, l) for l in linhas] if aviso.DA_IA in frases and inicio <= agora < fim else [])
    [(assunto, corpo)] = emails
    assert assunto == aviso.ASSUNTO_IA and "Compras parecidas: 3 falhas" in corpo
    chamadas_de_ia.gravar_varias(con, json.loads(json.dumps(ao_banco[0]["linhas"])))      # a nuvem entregou o mesmo pedido duas vezes
    assert _avisos(capsys) == []


def test_a_consulta_acima_de_1_centavo_deixa_uma_linha_e_a_de_preco_nao(con, capsys):  # noqa: F811
    def linha(n, passo, custo, documento=None, **mais):
        return {"passo": passo, "documento": documento, "tipo": "leitura", "tarefa": "escolha_em_outros_orgaos", "modelo": "m", "uso": juiz.tokens(USO), "custo": custo, "lote": False,
                "itens": 1, "inicio": "2026-12-27T10:00:00-03:00", "novo_run_id": f"{n:032x}", **mais}
    chamadas_de_ia.gravar_varias(con, [linha(1, "compras_de_outros_orgaos", 0.006), linha(2, "compras_de_outros_orgaos", 0.005), linha(3, "novo_pedido", 0.009),
                                       linha(4, "pesquisa_de_precos", 0.05), linha(5, "simulacao_de_prova", 0.05, estado="falhou", erro="x")])
    assert _avisos(capsys) == [{"passo": "compras_de_outros_orgaos", "tarefa": "escolha_em_outros_orgaos", "hora": "2026-12-27T10:00:00-03:00", "estado": aviso.PASSOU_DO_CUSTO, "usd": 0.011}]


def test_a_linha_que_nao_sai_nao_atrapalha_a_gravacao(con, monkeypatch):  # noqa: F811
    def quebra(*_, **__):
        raise OSError("registro cheio")
    monkeypatch.setattr(chamadas_de_ia, "print", quebra, raising=False)
    linha = {"passo": "novo_pedido", "documento": None, "tipo": "leitura", "tarefa": "escolha_da_compra", "modelo": "m", "uso": juiz.tokens(USO), "custo": 0.0, "lote": False, "itens": 0,
             "inicio": "2026-12-27T10:00:00-03:00", "estado": "falhou", "erro": "TimeoutError"}
    assert chamadas_de_ia.gravar_varias(con, [{**linha, "novo_run_id": "b" * 32}]) == {"gravadas": 1, "recusadas": 0}
    assert chamadas_de_ia.ler(con, chamadas_de_ia.gravar(con, {**linha, "novo_run_id": "c" * 32}))["estado"] == "falhou"


def test_a_falha_que_chega_depois_da_pagina_leva_o_nome_da_parte_dela(con, ao_banco, monkeypatch, capsys):  # noqa: F811
    """O defeito da conferência do 545, em 02/01/2027: a falha do Novo pedido, gravada com o pedido seguinte, saía no e-mail como a verba. O nome agora vem da pergunta, e não da página."""
    def caiu(requisicao, timeout):
        raise TimeoutError
    chamar = juiz.chamar
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/a/chave")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "k")
    monkeypatch.setattr(juiz, "chamar", lambda chave, pedido, tempo=1.0: chamar(chave, pedido, caiu, tempo))
    with pytest.raises(juiz.ErroDoJuiz):
        juiz.chamar("k", escolha_do_item.corpo_na_hora("cadeira", [{"tipo": "material", "codigo": 1, "descricao": "Cadeira", "orgaos": 3}]))
    tela.perguntar_ao_modelo({"dotacao": {"sistema": "a instrução da verba", "texto": "cadeira", "modelo": "m"}}, {})
    for sistema in (juiz.SISTEMA_COM_PARECIDA, juiz.SISTEMA_DE_FORA, juiz.SISTEMA_DOS_NOMES, juiz_dos_precos.SISTEMA_DO_ITEM, juiz_dos_precos.SISTEMA_DAS_COMPRAS):
        with pytest.raises(juiz.ErroDoJuiz):
            juiz.chamar("k", {"system": sistema, "messages": []})
    for pagina in ("/completar", "/precos", "/pedido"):      # a página de quem passou depois não muda o nome
        linhas = [dict(l) for l in rodada._chamadas]
        rodada.gravar_chamadas(lambda evento: nuvem.disparar("banco-de-compras", evento), tela.de_quem_e_o_custo({"rawPath": tela.BASE_PADRAO + pagina})[0])
        saida = [l for l in capsys.readouterr().out.splitlines() if l.startswith(aviso.DA_IA)]
        assert [aviso._da_ia(l)[1] for l in saida] == [aviso.ITEM, aviso.VERBA, aviso.PARECIDAS, aviso.DE_FORA, aviso.NOMES, aviso.PRECOS, aviso.PRECOS]
        rodada._chamadas.extend({**l, "novo_run_id": l["novo_run_id"][::-1] if pagina == "/completar" else f"{n:032x}"} for n, l in enumerate(linhas))
    rodada._chamadas.clear()
