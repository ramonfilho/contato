"""O classificador das decisões novas dos tribunais (item 0.1.11, Decisão 101 de 22/12/2026), sem rede: a resposta do modelo é de mentira."""
from __future__ import annotations

import io
import json
import urllib.error

import pytest

from contato import classificador_das_decisoes as cl

EMENTA = ("DENÚNCIA. PREGÃO ELETRÔNICO. EXIGÊNCIA DE ATESTADO DE CAPACIDADE TÉCNICA COM QUANTITATIVO EXCESSIVO. PROCEDÊNCIA. "
          "A exigência de atestado com quantidade acima de 50% do objeto restringe a competição.")


def linha(**mudar) -> dict:
    base = {"tribunal": "TCE-MG", "numero": "Denúncia 1300000", "chave": "29000", "data": "2026-12-21", "link": "https://doc.tce.mg.gov.br/x",
            "orgao": "Prefeitura Municipal de Betim", "municipio": "Betim", "de_contagem": False, "natureza": "Denúncia", "grupo": "a_ler",
            "resultado": "procedente", "decisao": "Denúncia procedente.", "causa": "", "causa_id": "", "causas": [], "documento": "",
            "artigo": "", "trecho": "", "como_causa": "", "ementa": EMENTA}
    base.update(mudar)
    return base


class _Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def abre_com(*respostas):
    """Um abridor de URL que devolve as respostas na ordem: dict vira corpo JSON do modelo, int vira erro HTTP."""
    pedidos = []
    fila = list(respostas)

    def abre(requisicao, timeout=None):
        pedidos.append(json.loads(requisicao.data))
        r = fila.pop(0)
        if isinstance(r, int):
            raise urllib.error.HTTPError(cl.URL, r, "erro", {}, io.BytesIO(b'{"error": {"type": "x", "message": "y"}}'))
        corpo = {"content": [{"type": "text", "text": json.dumps(r, ensure_ascii=False)}],
                 "usage": {"input_tokens": 3000, "output_tokens": 40}}
        return _Resposta(json.dumps(corpo).encode())

    abre.pedidos = pedidos
    return abre


def test_resposta_que_passa_na_conferencia_vira_rotulo_do_modelo():
    trecho = "EXIGÊNCIA DE ATESTADO DE CAPACIDADE TÉCNICA COM QUANTITATIVO EXCESSIVO"
    abre = abre_com({"grupo": "com_causa", "causa_id": "qualificacao_tecnica", "trecho": trecho})
    r = cl.classifica([linha()], "chave-de-teste", teto=5, abre=abre, dorme=lambda s: None)
    nova = r["linhas"][0]
    assert (nova["grupo"], nova["causa_id"], nova["como_causa"], nova["trecho"]) == ("com_causa", "qualificacao_tecnica", "modelo", trecho)
    assert nova["causa"] == cl.CAUSAS["qualificacao_tecnica"][0] and nova["causas"] == ["qualificacao_tecnica"]
    assert (r["chamadas"], r["classificadas"], r["aguardando"]) == (1, 1, 0)
    assert r["custo_usd"] == round(3000 / 1e6 * 0.10 + 40 / 1e6 * 0.50, 4)
    assert "<decisao>" in abre.pedidos[0]["messages"][0]["content"] and abre.pedidos[0]["model"] == "claude-haiku-5-5"


def test_trecho_que_nao_e_copia_literal_fica_aguardando():
    abre = abre_com({"grupo": "com_causa", "causa_id": "qualificacao_tecnica", "trecho": "um trecho inventado"})
    r = cl.classifica([linha()], "chave-de-teste", teto=5, abre=abre, dorme=lambda s: None)
    nova = r["linhas"][0]
    assert nova["grupo"] == "a_ler" and nova["resultado"] == "aguardando classificação (procedente)" and nova["causa"] == ""
    assert r["motivos"] == {"o trecho não é cópia literal do texto": 1}


def test_linha_que_a_regra_classificou_passa_sem_chamada():
    regra = linha(grupo="improcedente", resultado="improcedente")
    abre = abre_com()
    r = cl.classifica([regra], "chave-de-teste", teto=5, abre=abre)
    assert r["linhas"][0]["grupo"] == "improcedente" and r["pela_regra"] == 1 and abre.pedidos == []


def test_modo_regra_nao_chama_o_modelo_e_deixa_aguardando():
    abre = abre_com()
    r = cl.classifica([linha(), linha(grupo="improcedente", chave="2")], "", teto=5, abre=abre, modo="regra")
    assert [x["grupo"] for x in r["linhas"]] == ["a_ler", "improcedente"] and abre.pedidos == []
    assert r["motivos"] == {"parte do modelo desligada": 1} and r["linhas"][0]["resultado"].startswith(cl.AGUARDANDO)


def test_modo_desligada_deixa_tudo_aguardando():
    r = cl.classifica([linha(grupo="improcedente")], "", teto=5, abre=abre_com(), modo="desligada")
    assert r["linhas"][0]["grupo"] == "a_ler" and r["aguardando"] == 1
    with pytest.raises(ValueError):
        cl.classifica([], "", teto=5, modo="outro")


def test_teto_e_erro_definitivo_param_as_chamadas():
    abre = abre_com(401)
    r = cl.classifica([linha(chave=str(i)) for i in range(3)], "chave-de-teste", teto=2, abre=abre, dorme=lambda s: None)
    assert r["chamadas"] == 1 and r["aguardando"] == 3 and len(abre.pedidos) == 1
    assert any(m.startswith("parado depois de erro definitivo") for m in r["motivos"])
    r = cl.classifica([linha(chave=str(i)) for i in range(3)], "chave-de-teste", teto=1, dorme=lambda s: None,
                      abre=abre_com({"grupo": "sem_causa_escrita", "causa_id": "", "trecho": ""}))
    assert r["chamadas"] == 1 and r["classificadas"] == 1 and r["motivos"] == {"passou do teto de chamadas": 2}


def test_erro_que_passa_tenta_de_novo_e_a_chave_nao_aparece():
    abre = abre_com(529, {"grupo": "improcedente", "causa_id": "", "trecho": ""})
    r = cl.classifica([linha()], "segredo-que-nao-pode-sair", teto=5, abre=abre, dorme=lambda s: None)
    assert r["linhas"][0]["grupo"] == "improcedente" and len(abre.pedidos) == 2
    with pytest.raises(cl.ErroDoModelo) as erro:
        cl.chama("segredo-que-nao-pode-sair", {}, abre_com(403))
    assert "segredo" not in str(erro.value) and erro.value.definitivo


def test_texto_vazio_fica_aguardando_sem_chamada():
    abre = abre_com()
    r = cl.classifica([linha(ementa="", natureza="")], "chave-de-teste", teto=5, abre=abre)
    assert r["motivos"] == {"sem texto para ler": 1}
    assert abre.pedidos == []


def test_tese_do_tcu_usa_o_enunciado():
    tese = linha(tribunal="TCU", decisao="Tese publicada no Informativo 500: É irregular exigir X.", ementa="")
    assert cl.texto_da_decisao(tese) == "Tese publicada no Informativo 500: É irregular exigir X."
    assert cl.precisa_do_modelo(tese) and not cl.precisa_do_modelo(linha(tribunal="TCU", grupo="com_causa"))


def test_medir_compara_com_o_rotulo_guardado(tmp_path):
    guardada = linha(tribunal="TCU", grupo="improcedente", causa_id="", decisao="Tese: a prática é regular.", como_causa="")
    arquivo = tmp_path / "g.jsonl"
    arquivo.write_text(json.dumps(guardada, ensure_ascii=False) + "\n", encoding="utf-8")
    resumo = cl.medir([str(arquivo)], str(tmp_path / "s.jsonl"), "chave-de-teste", fios=1, dorme=lambda s: None,
                      abre=abre_com({"grupo": "improcedente", "causa_id": "", "trecho": ""}))
    assert (resumo["n"], resumo["rotulo_igual"], resumo["grupo_igual"]) == (1, 1, 1)
