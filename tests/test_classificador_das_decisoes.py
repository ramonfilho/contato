"""O classificador das decisões novas dos tribunais (item 0.1.11, Decisões 101 e 120), sem rede: a resposta dos modelos é de mentira."""
from __future__ import annotations

import io
import json
import urllib.error

import pytest

from contato import classificador_das_decisoes as cl
from contato import decisoes_tribunais as dtr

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


TRECHO = "EXIGÊNCIA DE ATESTADO DE CAPACIDADE TÉCNICA COM QUANTITATIVO EXCESSIVO"
TECNICA = {"grupo": "com_causa", "causa_id": "qualificacao_tecnica", "trecho": TRECHO}
IMPROCEDENTE = {"grupo": "improcedente", "causa_id": "", "trecho": ""}


def classifica(linhas, *respostas, teto=5):
    abre = abre_com(*respostas)
    return cl.classifica(linhas, "chave-de-teste", teto=teto, abre=abre, dorme=lambda s: None), abre


def test_os_dois_modelos_concordam_e_o_rotulo_vale():
    r, abre = classifica([linha()], TECNICA, TECNICA)
    nova = r["linhas"][0]
    assert (nova["grupo"], nova["causa_id"], nova["como_causa"], nova["trecho"]) == ("com_causa", "qualificacao_tecnica", "modelo", TRECHO)
    assert nova["causa"] == cl.CAUSAS["qualificacao_tecnica"][0] and nova["causas"] == ["qualificacao_tecnica"]
    assert (r["lidas_pelo_par"], r["chamadas"], r["classificadas"], r["sem_classe"], r["aguardando"]) == (1, 2, 1, 0, 0)
    assert r["custo_usd"] == round((3000 * 0.10 + 40 * 0.50 + 3000 * 2 + 40 * 10) / 1e6, 4)
    assert [p["model"] for p in abre.pedidos] == ["claude-haiku-5-5", "claude-sonnet-5-5"]
    assert abre.pedidos[0]["messages"] == abre.pedidos[1]["messages"] and "<decisao>" in abre.pedidos[0]["messages"][0]["content"]


@pytest.mark.parametrize("outra", [IMPROCEDENTE, {**TECNICA, "causa_id": "qualificacao_economica"}])
def test_os_dois_modelos_discordam_e_a_decisao_fica_sem_classe(outra):
    r, _ = classifica([linha()], TECNICA, outra)
    nova = r["linhas"][0]
    assert nova["grupo"] == "a_ler" and nova["resultado"] == "sem classe: os dois modelos discordam (procedente)"
    assert (nova["causa"], nova["causa_id"], nova["causas"], nova["trecho"], nova["como_causa"]) == ("", "", [], "", "")
    assert (r["sem_classe"], r["aguardando"], r["classificadas"], r["motivos"]) == (1, 0, 0, {cl.SEM_CLASSE: 1})


def test_a_decisao_sem_classe_nao_entra_no_ranking_das_causas():
    r, _ = classifica([linha(), linha(chave="2")], TECNICA, IMPROCEDENTE, TECNICA, TECNICA)
    ranking = dtr.ranking_das_linhas(r["linhas"])
    assert [(x["causa_id"], x["decisoes_com_esta_causa_principal"]) for x in ranking] == [("qualificacao_tecnica", 1)]


def test_a_causa_escrita_num_grupo_sem_causa_nao_conta_como_discordancia():
    r, _ = classifica([linha()], {**IMPROCEDENTE, "causa_id": "qualificacao_tecnica"}, IMPROCEDENTE)
    assert r["linhas"][0]["grupo"] == "improcedente" and r["linhas"][0]["causa_id"] == "" and r["sem_classe"] == 0


def test_o_trecho_vem_do_medio_e_se_nao_for_literal_do_barato():
    inventado = {**TECNICA, "trecho": "um trecho inventado"}
    r, _ = classifica([linha()], TECNICA, inventado)
    assert r["linhas"][0]["trecho"] == TRECHO and r["classificadas"] == 1
    r, _ = classifica([linha()], inventado, inventado)
    nova = r["linhas"][0]
    assert nova["grupo"] == "a_ler" and nova["resultado"] == "aguardando classificação (procedente)" and nova["causa"] == ""
    assert r["motivos"] == {"o trecho não é cópia literal do texto": 1} and r["aguardando"] == 1


def test_o_texto_vai_inteiro_aos_dois_modelos():
    longa = EMENTA + " palavra" * 3000 + " FIM DA EMENTA."
    r, abre = classifica([linha(ementa=longa)], IMPROCEDENTE, IMPROCEDENTE)
    assert r["classificadas"] == 1 and all("FIM DA EMENTA." in p["messages"][0]["content"] for p in abre.pedidos)


def test_se_um_dos_dois_falha_a_decisao_fica_aguardando():
    r, abre = classifica([linha()], IMPROCEDENTE, 529, 529, 529)
    assert r["linhas"][0]["resultado"].startswith(cl.AGUARDANDO) and len(abre.pedidos) == 4 and r["custo_usd"] > 0


def test_o_custo_separa_a_escrita_e_a_leitura_do_cache():
    dado = {"content": [{"type": "text", "text": json.dumps(IMPROCEDENTE)}],
            "usage": {"input_tokens": 100, "cache_creation_input_tokens": 200, "cache_read_input_tokens": 3000, "output_tokens": 50}}
    r = cl.le_resposta(dado, cl.MODELO_MEDIO)
    assert r.tokens_de_entrada == 3300 and r.custo_usd == pytest.approx((100 * 2 + 200 * 2.5 + 3000 * 0.10 + 50 * 10) / 1e6)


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
    r, abre = classifica([linha(chave=str(i)) for i in range(3)], 401, teto=2)
    assert r["chamadas"] == 1 and r["aguardando"] == 3 and len(abre.pedidos) == 1
    assert any(m.startswith("parado depois de erro definitivo") for m in r["motivos"])
    r, _ = classifica([linha(chave=str(i)) for i in range(3)], IMPROCEDENTE, IMPROCEDENTE, teto=1)
    assert r["chamadas"] == 2 and r["classificadas"] == 1 and r["motivos"] == {"passou do teto de decisões": 2}


def test_erro_que_passa_tenta_de_novo_e_a_chave_nao_aparece():
    r, abre = classifica([linha()], 529, IMPROCEDENTE, IMPROCEDENTE)
    assert r["linhas"][0]["grupo"] == "improcedente" and len(abre.pedidos) == 3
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


def test_medir_separa_igual_mudou_e_sem_classe_e_retoma(tmp_path):
    guardadas = [linha(tribunal="TCU", grupo="improcedente", decisao="Tese: a prática é regular.", chave=str(i)) for i in range(3)]
    arquivo = tmp_path / "g.jsonl"
    arquivo.write_text("".join(json.dumps(g, ensure_ascii=False) + "\n" for g in guardadas), encoding="utf-8")
    sem_causa = {"grupo": "sem_causa_escrita", "causa_id": "", "trecho": ""}
    abre = abre_com(IMPROCEDENTE, IMPROCEDENTE, sem_causa, sem_causa, IMPROCEDENTE, sem_causa)
    resumo = cl.medir([str(arquivo)], str(tmp_path / "s.jsonl"), "chave-de-teste", fios=1, dorme=lambda s: None, abre=abre)
    assert resumo["n"] == 3 and resumo["situacoes"] == {"igual": 1, "muda de grupo": 1, "sem classe": 1}
    assert resumo["custo_por_decisao_usd"] > 0
    de_novo = cl.medir([str(arquivo)], str(tmp_path / "s.jsonl"), "chave-de-teste", fios=1, abre=abre_com())
    assert de_novo == resumo   # nada é chamado outra vez


SEM_CAUSA = {"grupo": "sem_causa_escrita", "causa_id": "", "trecho": ""}


@pytest.mark.parametrize("resposta,resultado,decisao,fica,decisao_fica", [
    (IMPROCEDENTE, "a ler", "a ler, arquivamento", "improcedente", "improcedente, arquivamento"),
    (IMPROCEDENTE, "a ler", "a ler", "improcedente", "improcedente"),
    (IMPROCEDENTE, "procedente", "procedente, multa", "improcedente", "improcedente, multa"),
    (IMPROCEDENTE, "a ler (ata sem ementa)", "O texto da ata.", "improcedente", "O texto da ata."),
    (SEM_CAUSA, "a ler", "a ler, multa", "ementa sem a causa do defeito", "ementa sem a causa do defeito, multa"),
    (SEM_CAUSA, "cautelar (suspensão ou medida)", "cautelar (suspensão ou medida)", "cautelar (suspensão ou medida)", "cautelar (suspensão ou medida)"),
])
def test_o_resultado_segue_o_grupo_sem_causa_em_que_o_par_concorda(resposta, resultado, decisao, fica, decisao_fica):
    r, _ = classifica([linha(resultado=resultado, decisao=decisao)], resposta, resposta)
    nova = r["linhas"][0]
    assert (nova["grupo"], nova["resultado"], nova["decisao"]) == (resposta["grupo"], fica, decisao_fica)


@pytest.mark.parametrize("resposta", [IMPROCEDENTE, SEM_CAUSA])
def test_a_tese_do_tcu_guarda_o_informativo_no_resultado(resposta):
    tese = linha(tribunal="TCU", resultado="tese do Informativo de Licitações e Contratos 500/2025", decisao="Tese: é regular.")
    r, _ = classifica([tese], resposta, resposta)
    assert (r["linhas"][0]["resultado"], r["linhas"][0]["decisao"]) == (tese["resultado"], tese["decisao"])


SANADA = {**TECNICA, "grupo": "sanada_pela_administracao"}
TEXTO_SANADA = "extinto sem mérito (irregularidade sanada pela administração)"


@pytest.mark.parametrize("resposta,resultado,decisao,fica,decisao_fica", [
    (TECNICA, "a ler", "a ler, multa", "defeito confirmado, segundo a ementa", "defeito confirmado, segundo a ementa, multa"),
    (SANADA, "a ler", "a ler", TEXTO_SANADA, TEXTO_SANADA),
    (TECNICA, "parcialmente procedente", "parcialmente procedente, multa", "parcialmente procedente", "parcialmente procedente, multa"),
])
def test_o_resultado_a_ler_segue_o_grupo_com_causa_em_que_o_par_concorda(resposta, resultado, decisao, fica, decisao_fica):
    r, _ = classifica([linha(resultado=resultado, decisao=decisao)], resposta, resposta)
    nova = r["linhas"][0]
    assert (nova["grupo"], nova["causa_id"], nova["resultado"], nova["decisao"]) == (resposta["grupo"], "qualificacao_tecnica", fica, decisao_fica)
