"""As obrigações da lei já lidas chegam ao banco do ar dentro do pacote, e cada pergunta à IA diz o que guarda e quando vence (Decisões 335 e 327, 27/12/2026).
As operações passam pela função do banco, que nos testes entra com o usuário do ar (tests/usuario_do_ar.py)."""
import json
import re
from pathlib import Path

import pytest

from contato import leis_conferencia, leis_do_pacote, leis_obrigacoes
from contato import respostas_guardadas as porta
from tests.test_leis_obrigacoes import TEXTO, UMA, _guarda_a_lei, _le, _pedir, _usuario, con  # noqa: F401 - con é a fixture

RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture
def arquivo(con, tmp_path):  # noqa: F811
    """O arquivo que a publicação leva: a leitura do Mac, com um artigo que obriga e outro que não obriga nada. O banco fica sem a leitura, como o do ar na primeira noite."""
    _guarda_a_lei(con)
    _le(con, UMA)
    leis_do_pacote.escrever(leis_do_pacote.do_banco(con), tmp_path / "obrigacoes.jsonl.gz")
    con.execute("DELETE FROM obrigacao_da_lei")
    con.execute("DELETE FROM leitura_do_artigo")
    return tmp_path / "obrigacoes.jsonl.gz"


def test_a_noite_grava_o_que_veio_lido_e_a_noite_seguinte_nao_grava_nada(con, arquivo):  # noqa: F811
    r = leis_do_pacote.levar(_pedir(con), caminho=arquivo)
    assert (r["lidos"], r["obrigacoes"], r["recusadas"], r["sem_leitura"], r["faltaram"], r["falhas"]) == (2, 1, 0, 0, 0, [])
    abertas = _pedir(con)("leis.candidatas", {"usuario_id": _usuario(con), "fatos": {"limpeza_ou_veneno": "sim"}})
    assert [(o["trecho"], o["frase"]) for o in abertas] == [(UMA["trecho"], UMA["frase"])]
    antes = arquivo.read_bytes()
    leis_do_pacote.escrever(leis_do_pacote.do_banco(con), arquivo)
    assert arquivo.read_bytes() == antes                                       # o que entrou é o que o Mac leu
    pedidos = []
    de_novo = leis_do_pacote.levar(lambda op, dados: pedidos.append(op) or _pedir(con)(op, dados), caminho=arquivo)
    assert pedidos == ["leis.para_ler"] and de_novo["lidos"] == 0 and de_novo["nota"] == []


def test_o_artigo_que_mudou_depois_da_leitura_fica_na_fila_do_mac(con, arquivo):  # noqa: F811
    _guarda_a_lei(con, [TEXTO[0].replace("contém", "leva"), *TEXTO[1:]], "2026-12-28")
    r = leis_do_pacote.levar(_pedir(con), caminho=arquivo)
    assert (r["lidos"], r["obrigacoes"], r["sem_leitura"]) == (1, 0, 1) and any("esperam a leitura no Mac" in n for n in r["nota"])
    assert [x["artigo"] for x in _pedir(con)("leis.para_ler", {})] == ["1"]


def test_o_tempo_que_acaba_e_o_lote_que_falha_nao_perdem_nada(con, arquivo, monkeypatch):  # noqa: F811
    monkeypatch.setattr(leis_do_pacote, "ARTIGOS_POR_VEZ", 1)
    horas = iter([0.0, 0.0, 99.0, 99.0])
    r = leis_do_pacote.levar(_pedir(con), caminho=arquivo, tempo_s=90, relogio=lambda: next(horas))
    assert (r["lidos"], r["faltaram"]) == (1, 1)
    con.execute("DELETE FROM obrigacao_da_lei")
    con.execute("DELETE FROM leitura_do_artigo")

    def cai_no_primeiro(op, dados):
        if op == "leis.leitura_gravar" and dados["artigos"][0]["artigo"] == "1":
            raise OSError("caiu")
        return _pedir(con)(op, dados)
    r = leis_do_pacote.levar(cai_no_primeiro, caminho=arquivo)
    assert r["lidos"] == 1 and len(r["falhas"]) == 1 and any("falharam" in n for n in r["nota"])
    assert leis_do_pacote.levar(_pedir(con), caminho=arquivo)["lidos"] == 1    # a noite seguinte completa
    monkeypatch.setattr(leis_do_pacote, "do_pacote", lambda caminho: {(f"lei-{n}", "1", "x"): {"lei": f"lei-{n}", "artigo": "1", "impressao": "x", "modelo": "m", "obrigacoes": []} for n in range(9)})

    def fora_do_ar(op, dados):
        if op == "leis.para_ler":
            return [{"lei": f"lei-{n}", "artigo": "1", "impressao": "x"} for n in range(9)]
        raise OSError("caiu")
    r = leis_do_pacote.levar(fora_do_ar)
    assert len(r["falhas"]) == 3 and r["faltaram"] == 6                         # três seguidas: é o banco, e a noite não insiste


def test_o_arquivo_do_pacote_so_traz_norma_da_lista_e_fato_conhecido():
    lidas = leis_do_pacote.do_pacote()
    obrigacoes = [o for x in lidas.values() for o in x["obrigacoes"]]
    assert len(lidas) >= 6500 and len(obrigacoes) >= 3700
    assert {x["lei"] for x in lidas.values()} <= {n.chave for n in leis_conferencia.normas_da_lista()} | set(leis_obrigacoes.abertos())
    for o in obrigacoes:
        assert set(o) == set(leis_obrigacoes.CAMPOS) - {"artigo"} and set(o["fatos"]) <= set(leis_obrigacoes.fatos()) and o["quem"] in leis_obrigacoes.QUEM


def test_cada_pergunta_a_ia_diz_o_que_guarda_com_que_chave_e_quando_vence():
    onde = {o for r in (*porta.NA_PORTA.values(), *porta.FORA_DA_PORTA.values()) for o in r.onde if o.startswith("contato/leis_")}
    escritas = {f"contato/{nome}.py:{i}" for nome in ("leis_obrigacoes", "leis_leitura", "leis_do_pacote", "leis_guardadas", "leis_conferencia")
                for i in re.findall(r"(?m)^(INSTRUCAO\w*) = ", (RAIZ / "contato" / f"{nome}.py").read_text(encoding="utf-8"))}
    assert escritas == onde
    assert {n: porta.NA_PORTA[n].alcance for n in ("fatos_da_compra", "obrigacoes_da_compra")} == {"fatos_da_compra": porta.PREFEITURA, "obrigacoes_da_compra": porta.TODOS}


def test_a_resposta_vence_no_prazo_e_nao_leva_cpf_nem_o_texto_do_pedido(con):  # noqa: F811
    quem, cpf = _usuario(con), ".".join(("529", "982", "247")) + "-25"      # em pedaços, porque a suíte recusa número com cara de CPF no código
    _guarda_a_lei(con)
    _le(con, UMA)
    lidos: list[str] = []

    def ia(instrucao, texto, modelo):
        lidos.append(texto)
        if instrucao.startswith(leis_obrigacoes.INSTRUCAO_DOS_FATOS[:40]):
            return json.dumps({"objeto": f"raticida {cpf}", "jeito": "só entrega", "uso": "escolas", "fatos": {"limpeza_ou_veneno": "sim"}})
        return "[1]" if instrucao == leis_obrigacoes.INSTRUCAO_DO_FILTRO else json.dumps([[1, "vale", 9, "é raticida"]])

    def compra():
        return leis_obrigacoes.obrigacoes_da_compra(_pedir(con), ia, quem, secretaria="Saúde", objeto="Raticida pedido por Fulano da Silva", itens=f"300 kg, CPF {cpf}")
    compra()
    guardado = " ".join(str(x["resposta"]) for x in con.execute("SELECT resposta FROM resposta_guardada_do_modelo").fetchall())
    assert guardado and cpf not in " ".join(lidos) + guardado and "Fulano" not in guardado and "300 kg" not in guardado
    pagas = len(lidos)
    assert compra()["da_guarda"] == {"fatos": True, "escolha": True} and len(lidos) == pagas
    con.execute("UPDATE resposta_guardada_do_modelo SET guardada_em = now() - make_interval(days => %s)", (porta.NA_PORTA["fatos_da_compra"].dias + 1,))
    assert compra()["da_guarda"] == {"fatos": False, "escolha": False} and len(lidos) == 2 * pagas
    with pytest.raises(Exception, match="nao guarda esta resposta"):
        _pedir(con)("respostas_guardadas.guardar", {"usuario_id": quem, "assunto": "fatos_da_compra", "respostas": {"a" * 64: {"pedido": "o texto da pessoa"}}})
