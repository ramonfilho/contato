"""Os outros nomes das palavras que Contagem já comprou, que vão no pacote (contato/dados/nomes_da_coisa.jsonl) e entram na tabela das respostas guardadas na cópia da noite (27/12/2026)."""
from __future__ import annotations

import json

import pytest

from contato import juiz_da_base_de_leitura as juiz, nomes_da_coisa, respostas_guardadas, tela_do_piloto as tela
from contato.lambdas import EventoInvalido, compras_banco
from tests.test_compras_para_escolher import con  # noqa: F401
from tests.test_respostas_guardadas import CIDADES, NaTabela

OP = "respostas_guardadas.guardar_os_nomes_prontos"


@pytest.fixture
def tres_palavras(monkeypatch, tmp_path):
    """O arquivo do pacote, com três palavras. Na terceira o modelo não disse nome nenhum."""
    arquivo = tmp_path / "nomes.jsonl"
    linhas = [{"pergunta": nomes_da_coisa.marca_da_pergunta()}, {"palavra": "poste", "nomes": ["poste de concreto"], "comum": "iluminação pública"},
              {"palavra": "seringa", "nomes": ["seringa descartável"], "comum": None}, {"palavra": "lote", "nomes": [], "comum": None}]
    arquivo.write_text("\n".join(map(json.dumps, linhas)))
    de_verdade = nomes_da_coisa.respostas_prontas
    monkeypatch.setattr(nomes_da_coisa, "respostas_prontas", lambda: de_verdade(arquivo))
    return de_verdade(arquivo)


def _idade(con, chave, dias):  # noqa: F811
    con.execute("UPDATE resposta_guardada_do_modelo SET guardada_em = now() - make_interval(days => %s) WHERE chave = %s", (dias, chave))


def test_o_arquivo_do_pacote_responde_a_pergunta_de_hoje(monkeypatch):
    """Quem troca o modelo ou a pergunta dos nomes tem de rodar scripts/nomes_prontos.py de novo. Sem isso a primeira busca de cada palavra volta a esperar o modelo."""
    linhas = nomes_da_coisa.linhas_prontas()
    assert len(linhas) > 1900 and len({x["palavra"] for x in linhas}) == len(linhas)
    for x in linhas:
        assert set(x) >= {"palavra", "nomes", "comum"} and len(x["nomes"]) <= juiz.QUANTOS_NOMES, x
        assert all(0 < len(n) <= nomes_da_coisa.TAMANHO_DO_NOME for n in [*x["nomes"], *([x["comum"]] if x["comum"] else [])]), x
    prontas = nomes_da_coisa.respostas_prontas()
    assert prontas[juiz.chave_dos_nomes("poste")] == prontas[juiz.chave_dos_nomes("Postes")] and prontas[juiz.chave_dos_nomes("poste")]["nomes"]
    monkeypatch.setattr(juiz, "SISTEMA_DOS_NOMES", "outra pergunta")
    assert nomes_da_coisa.linhas_prontas() == [] and nomes_da_coisa.respostas_prontas() == {}


def test_a_carga_grava_uma_vez_e_renova_a_que_vai_vencer(con, tres_palavras):  # noqa: F811
    """A rotina roda com o usuário do ar, e cada prefeitura tem a resposta dela."""
    assunto, lugar, prazo = "nomes_da_coisa", NaTabela(con), respostas_guardadas.regra("nomes_da_coisa").dias
    poste, seringa, prefeituras = juiz.chave_dos_nomes("poste"), juiz.chave_dos_nomes("seringa"), con.execute("SELECT id FROM prefeitura ORDER BY slug").fetchall()
    de_quem_digitou, guarda = {"nomes": ["poste metálico"], "comum": None}, lugar.de("contagem")
    guarda.guardar(assunto, {poste: de_quem_digitou})
    carregar = lambda: compras_banco.executar(con, OP, {})  # noqa: E731
    ler = lambda chave, cidade="contagem": lugar.de(cidade).ler(assunto, [chave])[0]  # noqa: E731
    limpa = lambda r: {c: r[c] for c in ("nomes", "comum")}  # noqa: E731
    assert len(prefeituras) > 1 and carregar() == {"no_pacote": len(tres_palavras), "guardadas": len(prefeituras) * len(tres_palavras) - 1} and len(tres_palavras) > 3      # no singular e no plural
    assert ler(poste) == {poste: de_quem_digitou} and ler(seringa) == {seringa: limpa(tres_palavras[seringa])}      # a que alguém já tem na tela não muda
    assert all(ler(poste, c) == {poste: limpa(tres_palavras[poste])} for c in CIDADES if c != "contagem") and carregar()["guardadas"] == 0
    na_tabela = respostas_guardadas._na_tabela(assunto, seringa, con.execute("SELECT id FROM prefeitura WHERE slug = 'contagem'").fetchone()["id"], None)
    _idade(con, na_tabela, prazo - respostas_guardadas.TROCA_ANTES - 1)
    assert carregar()["guardadas"] == 0
    _idade(con, na_tabela, prazo - 1)                                              # vence amanhã, e a noite de hoje já a renova
    assert carregar()["guardadas"] == 1
    assert con.execute("SELECT guardada_em > now() - interval '1 hour' AS nova FROM resposta_guardada_do_modelo WHERE chave = %s", (na_tabela,)).fetchone()["nova"]
    with pytest.raises(EventoInvalido, match="nao recebe nada"):
        compras_banco.executar(con, OP, {"chaves": [poste]})


def test_a_primeira_busca_da_palavra_do_pacote_nao_pergunta_ao_modelo(con, tres_palavras, monkeypatch):  # noqa: F811
    lugar = NaTabela(con)
    compras_banco.executar(con, OP, {})
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "chave")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "segredo")
    perguntadas, guarda = [], lugar.de("contagem")
    monkeypatch.setattr(juiz, "nomes_da_coisa", lambda objeto, *_: perguntadas.append(objeto) or {"nomes": ["do modelo"], "comum": None, "custo_usd": 0.0})
    assert tela.adiantar_os_nomes("Postes", guarda)(espera=True)["nomes"] == ["poste de concreto"] and perguntadas == []
    assert tela.adiantar_os_nomes("lote", guarda)(espera=True)["nomes"] == [] and perguntadas == []          # a que o modelo não soube dizer também não é perguntada de novo
    assert tela.adiantar_os_nomes("guindaste", guarda)(espera=True)["nomes"] == ["do modelo"] and perguntadas
