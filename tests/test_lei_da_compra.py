"""A lei dentro do redator (28/12/2026, Decisão 335): cada ponto do desenho, com um modelo de mentira.

1- a consulta roda uma vez por compra, fica guardada, e roda de novo quando um fato da compra muda;
2- cada parte do documento recebe só as obrigações dela, com o artigo e o trecho;
3- depois da escrita, toda obrigação certa tem lugar com o artigo citado, ou um motivo escrito, e a que ficou sem lugar entra por uma frase fixa;
4- as do tipo "confira se vale" não entram no texto e aparecem numa lista curta;
5- a lei que falha ou demora não segura o documento, e a falha fica no registro."""
from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from contato import db, etapas_da_compra, lei_da_compra, redator, tela_do_documento
from contato import redator_leitura_forte as forte
from contato.lambdas import redator as na_nuvem
from tests.test_redator_na_nuvem import banco, caso, certo, piloto, quem  # noqa: F401

COMPRA = {"id": 7, "titulo": "Botina de segurança para a equipe de obras", "secretaria": "Secretaria Municipal de Obras", "secretaria_nome": "Secretaria Municipal de Obras",
          "itens": [{"texto": "Botina de segurança com biqueira de composite, número 42", "quantidade": 300, "unidade": "par"}], "complemento": {}}


def obrigacao(numero: int, **muda) -> dict:
    return {"id": numero, "lei": "portaria-mte-3214-1978-nr-6", "nome": "NR-6 (Equipamento de Proteção Individual)", "artigo": "6.4.1", "dispositivos": [], "quem": "produto",
            "trecho": "O EPI só poderá ser posto à venda ou utilizado com a indicação do Certificado de Aprovação - CA.", "obriga": "A botina precisa ter Certificado de Aprovação válido.",
            "endereco": "https://www.gov.br/trabalho-e-emprego/nr-06", "frase": "A botina deve ter Certificado de Aprovação (CA) válido, com o número gravado no produto.",
            "certeza": "vale", "motivo": "É equipamento de proteção.", "nota": 9, **muda}


def test_a_chave_e_a_mesma_para_o_mesmo_pedido_e_muda_com_um_fato():
    antes = lei_da_compra.chave(COMPRA)
    assert lei_da_compra.chave(copy.deepcopy(COMPRA)) == antes
    outra = copy.deepcopy(COMPRA)
    outra["itens"][0]["texto"] = "Botina de borracha para eletricista"
    assert lei_da_compra.chave(outra) != antes
    assert lei_da_compra.chave({**COMPRA, "id": 8}) != antes, "a consulta de uma compra não responde por outra"


@pytest.mark.parametrize("de_quem,obriga,tipo,espera", [
    ("produto", "A botina precisa ter Certificado de Aprovação válido.", "termo_de_referencia", "especificacao"),
    ("empresa", "A empresa precisa de autorização de funcionamento da Anvisa para vender.", "termo_de_referencia", "habilitacao"),
    ("empresa", "A empresa que revende ou distribui combustível deve ter autorização da ANP para exercer essa atividade.", "termo_de_referencia", "habilitacao"),
    ("municipio", "O município deve exigir no edital, na habilitação jurídica, o registro válido da empresa no Comando do Exército.", "termo_de_referencia", "habilitacao"),
    ("trabalhador", "O instalador precisa de treinamento para trabalho em altura.", "termo_de_referencia", "execucao"),
    ("municipio", "O recebimento definitivo é feito por servidor ou comissão designada.", "termo_de_referencia", "recebimento"),
    ("municipio", "O pagamento segue a ordem cronológica das exigibilidades.", "termo_de_referencia", "pagamento")])
def test_cada_obrigacao_tem_um_lugar_no_termo(de_quem, obriga, tipo, espera):
    assert lei_da_compra.assunto(obrigacao(1, quem=de_quem, obriga=obriga, frase=obriga)) == espera


# --- 2 e 3. o lugar de cada uma, com partes de mentira ---------------------------------------------------------------------------------------------------

def _redacao(tipo="termo_de_referencia", certas=(), confira=(), textos=None, estudo=None, da_pessoa=()):
    chaves = {"termo_de_referencia": ("objeto", "requisitos", "execucao", "gestao_e_fiscalizacao", "medicao_e_pagamento", "selecao_do_fornecedor", "obrigacoes"),
              "estudo_tecnico": ("objeto", "requisitos", "providencias", "gestao_e_fiscalizacao")}[tipo]
    partes = [redator.Parte(n, c, c.replace("_", " ").capitalize(), texto=(textos or {}).get(c, "Texto desta parte."), estado="pronta") for n, c in enumerate(chaves, 1)]
    gravadas = []
    return SimpleNamespace(tipo=tipo, partes=partes, lei={"certas": list(certas), "confira": list(confira), "aviso": ""}, estudo=estudo, da_pessoa=da_pessoa, fora_da_lei={},
                           gravar=lambda p, e: gravadas.append(p.ordem), gravadas=gravadas, parte=lambda c: next(p for p in partes if p.chave == c))


REGISTRO = obrigacao(2, lei="lei-6839-1980", nome="Lei 6.839/1980", artigo="1", quem="empresa", trecho="O registro de empresas será obrigatório nas entidades competentes para a fiscalização.",
                     obriga="A empresa precisa ter registro no conselho da profissão.", frase="A empresa deve apresentar o registro no conselho da profissão.")
TREINO = obrigacao(3, artigo="6.6.1", quem="trabalhador", obriga="O trabalhador precisa ser treinado no uso do equipamento.", frase="A empresa treina quem usa o equipamento.", trecho="orientar e treinar o trabalhador")


def test_cada_parte_recebe_so_as_dela_com_o_artigo_e_o_trecho():
    r = _redacao(certas=[obrigacao(1), REGISTRO, TREINO])
    da_habilitacao = "\n".join(lei_da_compra.do_bloco(r, [r.parte("selecao_do_fornecedor")]))
    assert "L2:" in da_habilitacao and "Lei 6.839/1980, art. 1º" in da_habilitacao and REGISTRO["trecho"] in da_habilitacao
    assert "L1:" not in da_habilitacao and "L3: A empresa treina" not in da_habilitacao
    do_produto = "\n".join(lei_da_compra.do_bloco(r, [r.parte("requisitos")]))
    assert "item 6.4.1" in do_produto and obrigacao(1)["trecho"] in do_produto and "6.839" not in do_produto
    assert lei_da_compra.do_bloco(r, [r.parte("objeto")]) == []


def test_a_que_ninguem_escreveu_entra_no_termo_por_uma_frase_fixa_com_o_trecho_literal():
    r = _redacao(certas=[obrigacao(1), REGISTRO], textos={"requisitos": "A botina terá o Certificado de Aprovação exigido pelo item 6.4.1 da NR-6."})
    d = {x["id"]: x for x in lei_da_compra.no_documento(r)["destinos"]}
    assert (d[1]["destino"], d[2]["destino"]) == ("texto", "frase fixa")
    parte = r.parte("selecao_do_fornecedor")
    assert parte.texto.startswith("Texto desta parte.") and f"“{REGISTRO['trecho']}”" in parte.texto and "Lei 6.839/1980, art. 1º" in parte.texto
    assert [e["id"] for e in parte.exigencias] == ["lei-2"] and r.parte("requisitos").exigencias[0]["fonte"].endswith("(parágrafo 1)")
    assert parte.frases == [lei_da_compra.frase_fixa(REGISTRO)], "a frase fixa não é texto que a leitura do fim possa cortar"
    texto = parte.texto
    lei_da_compra.no_documento(r)
    assert parte.texto == texto and len(parte.exigencias) == 1, "rodar de novo não repete"


@pytest.mark.parametrize("paragrafo,cita", [
    ("O registro segue o art. 1º da Lei 6.839/1980.", True), ("O registro (Lei nº 6.839/80, art. 1º) é pedido.", True), ("Conforme os arts. 1º e 2º da Lei 6.839, de 30 de outubro de 1980, há registro.", True),
    ("O registro segue a Lei 6.839/1980.", False), ("O registro segue o art. 10 da Lei 6.839/1980.", False), ("Vale o art. 2º, § 1º, da Lei 6.839/1980.", False),
    ("Vale o art. 1º da Lei 14.133/2021 e o art. 2º da Lei 6.839/1980.", False), ("Lei 14.133/2021, art. 1º, e Lei 6.839/1980, art. 2º.", False)])
def test_so_conta_o_artigo_desta_norma(paragrafo, cita):
    assert bool(lei_da_compra.onde_esta(paragrafo, REGISTRO)) is cita


def test_o_motivo_escrito_vale_como_destino_e_a_marca_sai_do_texto():
    r = _redacao(certas=[obrigacao(1), REGISTRO])
    parte = r.parte("selecao_do_fornecedor")
    parte.texto = "A empresa comprova capacidade.\n\n[FORA L2: a compra é só de produto]\n\n[FORA L9: não existe]"
    lei_da_compra.tirar_os_motivos(r, parte)
    assert parte.texto == "A empresa comprova capacidade." and r.fora_da_lei == {2: "a compra é só de produto"}
    destino = lei_da_compra.no_documento(r)["destinos"][1]
    assert destino["destino"] == "fora" and "6.839" not in parte.texto
    assert parte.avisos[0]["porque"].startswith(lei_da_compra.FICOU_DE_FORA) and "a compra é só de produto" in parte.avisos[0]["porque"]


def test_o_estudo_deixa_para_o_termo_e_o_que_o_estudo_traz_nao_se_repete():
    r = _redacao("estudo_tecnico", certas=[REGISTRO])
    assert lei_da_compra.no_documento(r)["destinos"][0]["destino"] == "termo" and r.gravadas == []
    r = _redacao(certas=[REGISTRO], estudo="Requisitos\nA empresa terá registro, como pede o art. 1º da Lei 6.839/1980.")
    assert lei_da_compra.no_documento(r)["destinos"][0]["destino"] == "estudo" and r.gravadas == []


def test_a_parte_que_a_pessoa_corrigiu_nao_muda_e_ela_recebe_o_apontamento():
    r = _redacao(certas=[REGISTRO], da_pessoa=[6])
    assert lei_da_compra.no_documento(r)["destinos"][0]["destino"] == "aviso à pessoa"
    assert r.parte("selecao_do_fornecedor").texto == "Texto desta parte." and r.parte("selecao_do_fornecedor").avisos[0]["trecho"] == "Lei 6.839/1980, art. 1º"


# --- 4. a lista da pessoa --------------------------------------------------------------------------------------------------------------------------------

def test_a_que_se_confere_nao_entra_no_texto_e_aparece_na_lista_com_o_artigo():
    r = _redacao(confira=[obrigacao(5, motivo="Se a botina for usada em área com eletricidade")])
    lei_da_compra.no_documento(r)
    parte = r.parte("requisitos")
    assert parte.texto == "Texto desta parte." and len(parte.avisos) == 1
    pagina = tela_do_documento._relatorio([{**vars(p)} for p in r.partes])
    assert "Regras da lei para você conferir (1)" in pagina and "item 6.4.1" in pagina and "área com eletricidade" in pagina and "Confira antes de enviar" not in pagina


def test_a_que_depende_de_um_fato_vai_para_a_pessoa_e_a_lista_tem_teto():
    r = {"obrigacoes": [obrigacao(1), obrigacao(2, certeza="depende")], "confira": [obrigacao(n, certeza="confira") for n in range(3, 20)], "aviso": "",
         "fora_da_base": [{"nome": "Lei 10.711/2003", "orgaos": ["Betim", "Ibirité"], "trecho": "x", "motivo": "Inscrição no Renasem"}]}
    lista = lei_da_compra._enxuta(r)
    assert [o["id"] for o in lista["certas"]] == [1] and lista["confira"][0]["id"] == 2 and len(lista["confira"]) == lei_da_compra.NA_LISTA_DA_PESSOA
    assert lista["confira"][-1]["nome"] == "Lei 10.711/2003" and "Betim" in lista["confira"][-1]["motivo"]


# --- 1, 5 e 6. a consulta e a escrita na função do redator, com o banco e o usuário do ar --------------------------------------------------------------------

RESPOSTA = {"obrigacoes": [obrigacao(1), REGISTRO], "confira": [obrigacao(5, certeza="confira", artigo="6.5.2")], "fora_da_base": [], "aviso": ""}


@pytest.fixture
def ligada(monkeypatch):
    monkeypatch.setenv(lei_da_compra.LIGA, "1")
    chamadas = []

    def peca(pedir, perguntar, usuario_id, **campos):
        chamadas.append(campos)
        if isinstance(ligada_por["resposta"], Exception):
            raise ligada_por["resposta"]
        return ligada_por["resposta"]
    ligada_por = {"resposta": RESPOSTA, "chamadas": chamadas}
    monkeypatch.setattr(lei_da_compra.leis_obrigacoes, "obrigacoes_da_compra", peca)
    monkeypatch.setattr(na_nuvem, "_editais_parecidos", lambda *a: [])
    return ligada_por


def _consultar(caso):  # noqa: F811
    dele = {c: caso.compra[c] for c in ("usuario_id", "processo_id")}
    return na_nuvem.preparar({"op": "redator.preparar", **dele, "lei": True}, banco=na_nuvem.Banco("banco", invocar=caso.invocar, dormir=lambda s: None), cliente=caso.mentira.cliente, resta=lambda: 900.0)


def _documento(caso):  # noqa: F811
    return certo("documento.ler", **caso.compra)["partes"]


def test_desligada_nada_muda(caso, monkeypatch):  # noqa: F811
    monkeypatch.delenv(lei_da_compra.LIGA, raising=False)
    monkeypatch.setattr(lei_da_compra, "guardada", lambda *a: pytest.fail("a chave está desligada"))
    assert caso.rodar()["situacao"] == "pronto" and caso.seguintes == [] and not any("A LEI DESTA COMPRA" in p for p in caso.mentira.pedidos)


def test_a_confirmacao_chama_a_consulta_numa_rodada_dela_e_a_segunda_acha_a_lista_pronta(caso, ligada, monkeypatch):  # noqa: F811
    chamadas, dele = [], {c: caso.compra[c] for c in ("usuario_id", "processo_id")}
    monkeypatch.setattr(na_nuvem, "_preparar", lambda *a, **k: {"situacao": "preparado"})
    monkeypatch.setattr(na_nuvem, "seguir_sem_a_pagina", lambda *a, **k: "escolhendo")
    for confirmado in (False, True):
        na_nuvem.preparar({"op": "redator.preparar", **dele, "confirmado": confirmado}, banco=na_nuvem.Banco("banco", invocar=caso.invocar, dormir=lambda s: None), cliente=caso.mentira.cliente,
                          resta=lambda: 900.0, chamar_a_seguinte=chamadas.append)
    assert chamadas == [{"op": "redator.preparar", **dele, "lei": True}]
    assert _consultar(caso)["situacao"] == "consultada" and _consultar(caso)["situacao"] == "ja_consultada" and len(ligada["chamadas"]) == 1
    monkeypatch.setattr(lei_da_compra, "o_que_a_lei_le", lambda compra: {"secretaria": "x", "objeto": "outro fato", "itens": "y"})
    assert _consultar(caso)["situacao"] == "consultada" and len(ligada["chamadas"]) == 2


def test_a_lista_pronta_chega_a_quem_escreve_e_nenhuma_certa_se_perde(caso, ligada):  # noqa: F811
    _consultar(caso)
    assert caso.rodar()["situacao"] == "pronto" and caso.seguintes == []
    pedidos = [p for p in caso.mentira.pedidos if "A LEI DESTA COMPRA" in p]
    assert pedidos and all("6.5.2" not in p for p in pedidos), "a que se confere não vai para quem escreve"
    partes = _documento(caso)
    assert any(a["porque"].startswith(lei_da_compra.CONFIRA) and "item 6.5.2" in a["trecho"] for p in partes for a in p["avisos"])
    inteiro = "\n\n".join(p["texto"] or "" for p in partes)
    assert "6.5.2" not in inteiro and "[FORA" not in inteiro
    if caso.compra["tipo"] == "termo_de_referencia":
        assert all(lei_da_compra.onde_esta(inteiro, o) for o in (obrigacao(1), REGISTRO))


def test_no_termo_a_que_ninguem_escreveu_entra_no_banco_pela_frase_fixa(caso, ligada, quem, banco):  # noqa: F811
    _consultar(caso)
    dele = {c: caso.compra[c] for c in ("usuario_id", "processo_id")}
    assert caso.rodar()["situacao"] == "pronto"
    for pessoa, acao, por in ((quem["saude"], "enviou", "secretaria"), (quem["central"], "aprovou", "compras")):
        assert "recusado" not in certo("compra.andar", usuario_id=pessoa, processo_id=dele["processo_id"], etapa=etapas_da_compra.ETAPA_DO_DOCUMENTO["estudo_tecnico"], acao=acao, por=por)
    banco.execute("INSERT INTO movimento_do_processo (processo_id, tipo, de_etapa, para_etapa, usuario_id, feito_em) VALUES (%s, 'avanco', 'pesquisa-de-precos', 'termo-de-referencia', %s, %s)",
                  (dele["processo_id"], quem["central"], db.agora_iso()))          # os preços não são assunto deste teste
    doc = certo("documento.comecar", **dele, tipo="termo_de_referencia")
    assert "documento_id" in doc, doc
    assert caso.rodar(evento={"op": "redator.escrever", **dele, "documento_id": doc["documento_id"], "tipo": "termo_de_referencia"})["situacao"] == "pronto"
    partes = certo("documento.ler", **dele, tipo="termo_de_referencia")["partes"]
    inteiro = "\n\n".join(p["texto"] or "" for p in partes)
    assert all(f"“{o['trecho']}”" in inteiro and lei_da_compra.onde_esta(inteiro, o) for o in (obrigacao(1), REGISTRO)) and "6.5.2" not in inteiro
    assert {"lei-1", "lei-2"} <= {e["id"] for p in partes for e in p["exigencias"]} and len(ligada["chamadas"]) == 1, "a lista do estudo serve ao termo, sem outra consulta"


@pytest.mark.parametrize("erro", [RuntimeError("a peça quebrou"), None])
def test_a_lei_que_falha_ou_nao_chega_deixa_o_documento_sair_e_fica_no_registro(caso, ligada, erro, capsys):  # noqa: F811
    if erro:
        ligada["resposta"] = erro
        assert _consultar(caso) == {"situacao": "falhou", "motivo": "RuntimeError: a peça quebrou"} and "a peça quebrou" in "".join(capsys.readouterr())
    assert caso.rodar()["situacao"] == "pronto" and [e.get("lei") for e in caso.seguintes] == [True], "pede a consulta de novo, uma vez, e não espera"
    assert "sem_a_lista" in "".join(capsys.readouterr()) and not any("A LEI DESTA COMPRA" in p for p in caso.mentira.pedidos)


def test_o_leitor_forte_recebe_a_lista_no_lugar_do_texto_grande():
    assert forte.lei_de_toda_compra() in forte.sistema() and forte.lei_de_toda_compra() not in forte.sistema(True) and len(forte.sistema(True)) < 10_000
    r = SimpleNamespace(lei={"certas": [REGISTRO], "confira": [obrigacao(5)]}, abrir_lei=None)
    lista = forte.lei_da_compra(r, "")
    assert "VALE NESTA COMPRA. Lei 6.839/1980, art. 1º" in lista and REGISTRO["trecho"] in lista and "A PESSOA AINDA CONFERE" in lista
    assert forte.lei_da_compra(SimpleNamespace(lei=None, abrir_lei=None), "") == ""
