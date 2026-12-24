"""A busca por sentido da base de leitura do redator (contato/vetor_de_sentido.py, migração 0038, Decisões 91 e 118 de 22/12/2026).

O que se prova aqui, sem chamar a nuvem (o modelo é sempre um falso que devolve vetores fixos):
- a chamada leve ao Bedrock assina igual ao botocore (a referência foi tirada do botocore do AWS CLI com chave falsa) e cai no boto3
  quando a assinatura ou a permissão é recusada (a peça de nuvem.py continua, mesmo sem o Titan na busca);
- o vetor vai e volta em base64 com 768 números, norma 1, e o vetor fora do formato é recusado;
- a chamada à função do modelo aberto manda o tipo e os textos limpos, e a resposta fora do contrato é recusada;
- a cópia noturna calcula só o que falta, página por página, em lotes, pula a compra que falha, para no tempo máximo e no limite;
- a função do banco lista as compras sem vetor, grava, e deixa de fora o vetor de objeto que mudou;
- a base de leitura, com o vetor do pedido, dá a semelhança de sentido a cada compra. Sem limiar calibrado o sinal e a ordem continuam
  pelas palavras, e com limiar a compra entra pelo sentido e a ordem passa a ser a do sentido;
- a tela calcula o vetor do pedido na operação direta, que o endereço público nunca alcança, e cai na busca por palavras se o modelo
  falhar;
- o Terraform dá às duas funções só a chamada à função do modelo, e nenhuma ação do Bedrock.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import math
import re
from pathlib import Path

import pytest

from contato import base_de_leitura, db, nuvem, tela_do_piloto, vetor_de_sentido as vs
from contato.lambdas import EventoInvalido, compras_banco
from tests.test_base_de_leitura import MUNICIPIO, TR, _compra_com_partes, _parte, _texto, base, con, usuario  # noqa: F401
from tests.test_tela_velocidade import _Resposta, _com_resposta, na_lambda  # noqa: F401

TF = Path(__file__).resolve().parent.parent / "carga_mapa" / "terraform"
TITAN = "amazon.titan-embed-text-v2:0"  # só para a peça do Bedrock em nuvem.py, que a busca deixou de usar (Decisão 118)


def _unitario(*posicoes: tuple[int, float]) -> list[float]:
    """Um vetor de 768 números com valor só nas posições dadas, levado a norma 1."""
    v = [0.0] * vs.DIMENSOES
    for i, x in posicoes:
        v[i] = x
    norma = math.sqrt(sum(x * x for x in v))
    return [x / norma for x in v]


class _Modelo:
    """A função do modelo falsa: cada texto tem um vetor fixo por palavra-chave, e cada chamada diz que levou 50 ms."""
    def __init__(self, mapa: dict[str, list[float]], falha_em: str | None = None, limite_na: int | None = None):
        self.mapa, self.falha_em, self.limite_na, self.pedidos = mapa, falha_em, limite_na, []

    def __call__(self, funcao, evento):
        self.pedidos.append((funcao, evento))
        if self.limite_na is not None and len(self.pedidos) >= self.limite_na:
            raise nuvem.LimiteDoModelo("HTTP 429")
        if self.falha_em and any(self.falha_em in t for t in evento["textos"]):
            raise nuvem.NuvemErro("modelo recusou")
        saida = []
        for texto in evento["textos"]:
            vetor = next((v for chave, v in self.mapa.items() if chave in texto), _unitario((vs.DIMENSOES - 1, 1.0)))
            saida.append(vs.para_base64(vetor))
        return {"ok": True, "modelo": vs.MODELO, "dimensoes": vs.DIMENSOES, "vetores": saida, "ms": 50.0}


# ------------------------------------------------------------------------------------------------------- a chamada ao Bedrock

def test_a_assinatura_do_bedrock_e_a_mesma_do_botocore():
    # referência: botocore do AWS CLI 2.39.4, SigV4Auth("bedrock", "us-east-1"), chave falsa, POST do InvokeModel do Titan V2
    caminho, assinado = nuvem.caminho_do_modelo(TITAN)
    assert caminho == "/model/amazon.titan-embed-text-v2%3A0/invoke" and assinado == "/model/amazon.titan-embed-text-v2%253A0/invoke"
    cab = nuvem._assinar("AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY", "tok", "us-east-1",
                         "bedrock-runtime.us-east-1.amazonaws.com", assinado, b'{"inputText": "x"}',
                         dt.datetime(2026, 12, 22, 17, 33, 50, tzinfo=dt.timezone.utc),
                         {"content-type": "application/json", "accept": "application/json"}, servico="bedrock")
    assert cab["authorization"] == ("AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/20261222/us-east-1/bedrock/aws4_request, "
                                    "SignedHeaders=accept;content-type;host;x-amz-date;x-amz-security-token, "
                                    "Signature=26b163e62243eea642ef2f533ddd0a8095556518c1e768aec924c62a4c0e194c")


def test_dentro_da_lambda_o_modelo_e_chamado_sem_o_boto3(na_lambda, monkeypatch):
    monkeypatch.setattr(nuvem, "_modelo_leve_desligado", False)
    con_falsa = _com_resposta(monkeypatch, _Resposta(200, json.dumps({"embedding": [0.1], "inputTextTokenCount": 3}).encode()))
    monkeypatch.setattr(nuvem, "cliente", lambda *a, **k: pytest.fail("o boto3 não pode ser iniciado"))
    assert nuvem.invocar_modelo(TITAN, {"inputText": "x"}) == {"embedding": [0.1], "inputTextTokenCount": 3}
    metodo, caminho, corpo, cab = con_falsa.pedidos[0]
    assert (metodo, caminho) == ("POST", "/model/amazon.titan-embed-text-v2%3A0/invoke")
    assert json.loads(corpo) == {"inputText": "x"} and cab["content-type"] == "application/json"
    assert "/bedrock/aws4_request" in cab["authorization"] and "segredo-de-teste" not in json.dumps(cab)


def test_recusa_da_assinatura_cai_no_boto3_e_recusa_do_pedido_vira_erro(na_lambda, monkeypatch):
    monkeypatch.setattr(nuvem, "_modelo_leve_desligado", False)
    chamadas = []

    class Runtime:
        def invoke_model(self, **k):
            chamadas.append(k)

            class Corpo:
                def read(self):
                    return b'{"embedding": [1.0], "inputTextTokenCount": 1}'
            return {"body": Corpo()}

    _com_resposta(monkeypatch, _Resposta(403, b'{"message": "assinatura"}'))
    monkeypatch.setattr(nuvem, "cliente", lambda *a, **k: Runtime())
    assert nuvem.invocar_modelo(TITAN, {"inputText": "x"})["inputTextTokenCount"] == 1
    assert chamadas[0]["modelId"] == TITAN and nuvem._modelo_leve_desligado is True
    assert nuvem._leve_desligado is False  # a chamada leve da Lambda continua ligada
    monkeypatch.setattr(nuvem, "_modelo_leve_desligado", False)
    _com_resposta(monkeypatch, _Resposta(400, b'{"message": "texto grande demais"}'))
    with pytest.raises(nuvem.NuvemErro, match="HTTP 400"):
        nuvem.invocar_modelo(TITAN, {"inputText": "x"})
    assert len(chamadas) == 1  # o pedido recusado por conteúdo não é repetido pelo boto3


# ------------------------------------------------------------------------------------------------------------- o vetor em si

def test_o_vetor_vai_e_volta_em_base64_com_norma_1():
    cru = [0.0] * vs.DIMENSOES
    cru[0], cru[1] = 3.0, 4.0
    volta = vs.de_base64(vs.para_base64(cru))
    assert len(volta) == vs.DIMENSOES and volta[0] == pytest.approx(0.6) and volta[1] == pytest.approx(0.8)
    assert len(base64.b64decode(vs.para_base64(cru))) == 3072
    assert vs.cosseno(volta, volta) == pytest.approx(1.0, abs=1e-6)
    assert vs.cosseno(vs.de_base64(vs.para_base64(_unitario((0, 1.0)))), vs.de_base64(vs.para_base64(_unitario((1, 1.0))))) == 0


@pytest.mark.parametrize("ruim", [None, 3, "nao e base64!", base64.b64encode(b"\0" * 400).decode(),
                                  base64.b64encode(b"\0" * 3072).decode(), base64.b64encode(b"\0" * 4096).decode(), "A" * 9000])
def test_vetor_fora_do_formato_e_recusado(ruim):
    with pytest.raises(vs.VetorInvalido):
        vs.de_base64(ruim)


def test_numero_que_nao_e_finito_e_recusado():
    v = _unitario((0, 1.0))
    v[5] = float("nan")
    with pytest.raises(vs.VetorInvalido, match="finito"):
        vs.empacotar(v)


def test_calcular_manda_o_tipo_e_o_texto_limpo_a_funcao_do_modelo_e_estima_o_custo(monkeypatch):
    monkeypatch.delenv(vs.VARIAVEL_DA_FUNCAO, raising=False)
    modelo = _Modelo({"frigobar": _unitario((0, 1.0))})
    r = vs.calcular(["  frigobar   para   a sede  ", "outra coisa"], invocar=modelo)
    assert modelo.pedidos == [("carga-mapa-compras-sentido", {"op": "vetores", "tipo": "query",
                                                             "textos": ["frigobar para a sede", "outra coisa"]})]
    assert r["custo_usd"] == pytest.approx(0.05 * 2.0 * 0.0000133334 + 0.0000002, abs=1e-9) and r["ms_do_modelo"] == 50.0
    assert len(r["vetores"]) == 2 and vs.de_base64(r["vetores"][0])[0] == pytest.approx(1.0) and r["tipo"] == "query"
    vs.calcular(["cafe"], invocar=modelo, tipo=vs.TIPO_COMPRA)
    assert modelo.pedidos[-1][1]["tipo"] == "passage"
    monkeypatch.setenv(vs.VARIAVEL_DA_FUNCAO, "outra-funcao")
    vs.calcular(["cafe"], invocar=modelo)
    assert modelo.pedidos[-1][0] == "outra-funcao"
    longo = vs.texto_do_vetor("a " * 9000)
    assert len(longo) == vs.TAMANHO_MAXIMO_DO_TEXTO
    for ruim in ([], ["   "], ["x"] * (vs.TEXTOS_POR_CHAMADA + 1), "texto"):
        with pytest.raises(vs.VetorInvalido):
            vs.calcular(ruim, invocar=modelo)
    with pytest.raises(vs.VetorInvalido, match="tipo"):
        vs.calcular(["cafe"], invocar=modelo, tipo="documento")


@pytest.mark.parametrize("resposta", [
    {"ok": False, "erro": "textos e uma lista"},
    {"ok": True, "modelo": "amazon.titan-embed-text-v2:0", "dimensoes": 768, "vetores": ["x"], "ms": 1},
    {"ok": True, "modelo": "intfloat/multilingual-e5-base", "dimensoes": 1024, "vetores": ["x"], "ms": 1},
    {"ok": True, "modelo": "intfloat/multilingual-e5-base", "dimensoes": 768, "vetores": [], "ms": 1},
    {"ok": True, "modelo": "intfloat/multilingual-e5-base", "dimensoes": 768, "vetores": ["nao e base64!"], "ms": 1},
    None,
])
def test_a_resposta_fora_do_contrato_da_funcao_do_modelo_e_recusada(resposta):
    with pytest.raises(vs.VetorInvalido):
        vs.calcular_um("cafe", invocar=lambda funcao, evento: resposta)


def _pendente(i, so_o_segundo=False):
    return {"chave_compra": f"c{i}", "texto": f"objeto {i}", "texto_sem_padrao": f"limpo {i}", "hash_do_texto": f"h{i}", "so_o_segundo": so_o_segundo}


def test_preencher_vai_de_pagina_em_pagina_em_lotes_pula_a_compra_que_falha_e_para_no_tempo(monkeypatch):
    monkeypatch.setattr(vs, "COMPRAS_POR_PAGINA", 2)
    monkeypatch.setattr(vs, "COMPRAS_POR_LOTE_DO_PREENCHIMENTO", 2)
    compras = [_pendente(i) for i in range(5)]
    gravados, paginas = [], []

    def pedir(op, argumentos):
        if op == vs.OP_PENDENTES:
            paginas.append(argumentos)
            depois = argumentos.get("depois_de", "")
            resto = [c for c in compras if c["chave_compra"] > depois and c["chave_compra"] not in gravados]
            return {"compras": resto[:argumentos["limite"]], "faltam": len([c for c in compras if c["chave_compra"] not in gravados])}
        assert op == vs.OP_GRAVAR and argumentos["modelo"] == vs.MODELO and argumentos["dimensoes"] == 768
        gravados.extend(v["chave_compra"] for v in argumentos["vetores"])
        return {"gravados": len(argumentos["vetores"])}

    modelo = _Modelo({}, falha_em="objeto 2")
    r = vs.preencher(pedir, invocar=modelo)
    assert gravados == ["c0", "c1", "c3", "c4"] and r["gravados"] == 4 and r["falhas"] == 1 and "c2" in r["falhas_exemplos"][0]
    assert r["faltavam"] == 5 and r["faltam"] == 1 and r["parou_pelo_tempo"] is False and r["modelo"] == vs.MODELO
    assert all(e["tipo"] == "passage" for _, e in modelo.pedidos)  # o objeto da compra vai sempre como passage
    # cada compra leva os dois textos; o lote c0 e c1 numa chamada; o c2 e c3 falha junto e cada um vai sozinho; o c4 numa chamada
    dois = lambda *n: [t for i in n for t in (f"objeto {i}", f"limpo {i}")]  # noqa: E731
    assert [e["textos"] for _, e in modelo.pedidos] == [dois(0, 1), dois(2, 3), dois(2), dois(3), dois(4)]
    assert r["custo_usd"] == pytest.approx(3 * vs.custo_em_dolar(50), abs=1e-9)
    assert [p.get("depois_de") for p in paginas] == [None, "c1", "c3"]  # a página seguinte começa depois da última lida, mesmo a que falhou
    relogio = iter([0.0, 0.0, 999.0, 999.0, 999.0, 999.0])  # início, o primeiro lote dentro do tempo, o segundo já fora
    gravados.clear()
    r = vs.preencher(pedir, invocar=_Modelo({}), relogio=lambda: next(relogio), tempo_maximo_s=10)
    assert r["parou_pelo_tempo"] is True and gravados == ["c0", "c1"]


def test_preencher_para_no_primeiro_limite_e_grava_o_que_ja_calculou(monkeypatch):
    monkeypatch.setattr(vs, "COMPRAS_POR_LOTE_DO_PREENCHIMENTO", 2)
    compras = [_pendente(i) for i in range(5)]
    gravados = []

    def pedir(op, argumentos):
        if op == vs.OP_PENDENTES:
            return {"compras": [c for c in compras if c["chave_compra"] > argumentos.get("depois_de", "")], "faltam": 5}
        gravados.extend(v["chave_compra"] for v in argumentos["vetores"])
        return {"gravados": len(argumentos["vetores"])}

    r = vs.preencher(pedir, invocar=_Modelo({}, limite_na=2))
    assert gravados == ["c0", "c1"] and r["parou_pelo_limite"] is True and "c2" in r["limite_recusou"] and r["faltam"] == 3


# --------------------------------------------------------------------------------------------------------- a função do banco

def _vetor_b64(*posicoes):
    return vs.para_base64(_unitario(*posicoes))


def test_a_funcao_do_banco_lista_o_que_falta_grava_e_esquece_o_vetor_de_objeto_que_mudou(con, base):
    assert {"vetor_de_sentido.pendentes", "vetor_de_sentido.gravar"} <= set(compras_banco.OPERACOES)
    r = compras_banco.executar(con, "vetor_de_sentido.pendentes", {})
    assert sorted(c["chave_compra"] for c in r["compras"]) == sorted(base.values()) and r["faltam"] == 3
    cafe = next(c for c in r["compras"] if c["chave_compra"] == base["cafe"])
    assert cafe["texto"].startswith("Aquisição de café") and len(cafe["hash_do_texto"]) == 32
    g = compras_banco.executar(con, "vetor_de_sentido.gravar", {"modelo": vs.MODELO, "dimensoes": vs.DIMENSOES, "vetores": [
        {"chave_compra": base["cafe"], "hash_do_texto": cafe["hash_do_texto"], "vetor": _vetor_b64((0, 1.0))},
        {"chave_compra": "nao-existe", "hash_do_texto": "x", "vetor": _vetor_b64((0, 1.0))}]})
    assert g == {"gravados": 1, "sem_compra": 1}
    # falta ainda o segundo vetor do café, e só ele
    pendentes = {c["chave_compra"]: c["so_o_segundo"] for c in compras_banco.executar(con, "vetor_de_sentido.pendentes", {})["compras"]}
    assert pendentes == {base["cafe"]: True, base["acucar"]: False, base["ambulancia"]: False}
    segundo = {"chave_compra": base["cafe"], "hash_do_texto": cafe["hash_do_texto"], "vetor_sem_padrao": _vetor_b64((1, 1.0)), "regra_sem_padrao": vs.REGRA_SEM_PADRAO}
    grava = lambda item: compras_banco.executar(con, "vetor_de_sentido.gravar", {"modelo": vs.MODELO, "dimensoes": vs.DIMENSOES, "vetores": [item]})  # noqa: E731
    assert grava({**segundo, "hash_do_texto": "do objeto antigo"})["gravados"] == 0 and grava(segundo)["gravados"] == 1
    r = compras_banco.executar(con, "vetor_de_sentido.pendentes", {"limite": 1})
    assert len(r["compras"]) == 1 and r["faltam"] == 2 and r["compras"][0]["chave_compra"] != base["cafe"]
    todas = list(base.values())
    guardado = vs.ler_vetores(con, todas)
    assert set(guardado) == {base["cafe"]} and guardado[base["cafe"]].primeiro.numeros[0] == 1.0 and guardado[base["cafe"]].segundo.numeros[1] == 1.0
    con.execute("UPDATE vetor_de_sentido_da_compra SET regra_sem_padrao = 'antiga'")
    assert vs.ler_vetores(con, todas)[base["cafe"]].segundo is None                                       # a regra mudou: só o primeiro vale
    assert compras_banco.executar(con, "vetor_de_sentido.pendentes", {})["faltam"] == 3
    with db.escrever(con):
        con.execute("UPDATE compra_publicada_do_orgao SET objeto = 'Aquisição de café em grão' WHERE chave_origem = %s", (base["cafe"],))
    assert vs.ler_vetores(con, todas) == {}  # o vetor guardado é do objeto antigo
    r = compras_banco.executar(con, "vetor_de_sentido.pendentes", {})
    assert r["faltam"] == 3 and not any(c["so_o_segundo"] for c in r["compras"])


@pytest.mark.parametrize("argumentos", [
    {"modelo": "outro", "dimensoes": 1024, "vetores": []},
    {"modelo": vs.MODELO, "dimensoes": 512, "vetores": [{"chave_compra": "a", "hash_do_texto": "h", "vetor": "x"}]},
    {"modelo": vs.MODELO, "dimensoes": 1024, "vetores": [{"chave_compra": "a", "hash_do_texto": "h", "vetor": "x"}]},
    {"modelo": vs.MODELO, "dimensoes": 1024, "vetores": [{"chave_compra": "a", "vetor": "x"}]},
    {"modelo": vs.MODELO, "vetores": []},
    {"modelo": vs.MODELO, "dimensoes": 768, "vetores": [{"chave_compra": "a", "hash_do_texto": "h"}]},
    {"modelo": vs.MODELO, "dimensoes": 768, "vetores": [{"chave_compra": "a", "hash_do_texto": "h", "vetor_sem_padrao": vs.para_base64([1.0] * 768)}]},
    {"modelo": vs.MODELO, "dimensoes": 768, "vetores": [{"chave_compra": "a", "hash_do_texto": "h", "vetor_sem_padrao": vs.para_base64([1.0] * 768),
                                                         "regra_sem_padrao": "outra"}]},
])
def test_a_gravacao_fora_do_formato_e_recusada(con, argumentos):
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "vetor_de_sentido.gravar", argumentos)


def test_a_tabela_aceita_so_vetor_do_tamanho_declarado(con, base):
    with pytest.raises(Exception, match="check"), db.escrever(con):
        con.execute("INSERT INTO vetor_de_sentido_da_compra (chave_compra, modelo, dimensoes, vetor, hash_do_texto) "
                    "VALUES (%s, 'm', 1024, %s, 'h')", (base["cafe"], b"\0" * 10))


# ------------------------------------------------------------------------------------------------------------ a base de leitura

def _grava_vetores(con, vetores: dict[str, list[float]]):
    for chave, vetor in vetores.items():
        resumo = con.execute("SELECT md5(objeto) AS h FROM compra_publicada_do_orgao WHERE chave_origem = %s", (chave,)).fetchone()["h"]
        vs.gravar(con, vs.MODELO, vs.DIMENSOES, [{"chave_compra": chave, "hash_do_texto": resumo, "vetor": vs.para_base64(vetor)}])


def test_sem_limiar_calibrado_o_sentido_sai_na_resposta_e_o_sinal_continua_pelas_palavras(con, usuario, base, monkeypatch):
    monkeypatch.setattr(base_de_leitura, "LIMIAR_DE_SENTIDO", None)
    _grava_vetores(con, {base["cafe"]: _unitario((0, 1.0)), base["acucar"]: _unitario((0, 1.0), (1, 1.0))})
    pedido = vs.para_base64(_unitario((0, 1.0)))
    sem = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="limpeza de piscina")
    com = compras_banco.executar(con, "base_de_leitura.buscar", {"usuario_id": usuario, "tipo": TR, "objeto": "limpeza de piscina",
                                                                 "vetor_do_pedido": pedido})
    assert sem["sinal"]["sentido"] is None and sem["sinal"]["contagem_tem_compra_parecida"] is False
    s = com["sinal"]["sentido"]
    assert com["sinal"]["contagem_tem_compra_parecida"] is False and s["vale_no_sinal"] is False and s["limiar"] is None
    assert s["maior_em_contagem"] == pytest.approx(1.0) and s["compras_de_contagem_sem_vetor"] == 1
    assert com["sinal"]["compra_mais_parecida"] == sem["sinal"]["compra_mais_parecida"]  # a ordem continua a das palavras
    assert com["tempos_ms"]["leitura_dos_vetores"] >= 0


def test_com_limiar_a_compra_entra_pelo_sentido_e_a_ordem_e_a_do_sentido(con, usuario, base, monkeypatch):
    monkeypatch.setattr(base_de_leitura, "LIMIAR_DE_SENTIDO", 0.9)
    # o pedido em paráfrase não tem palavra de nenhum objeto, e o sentido dele é o do açúcar
    _grava_vetores(con, {base["cafe"]: _unitario((0, 1.0)), base["acucar"]: _unitario((1, 1.0)), base["ambulancia"]: _unitario((2, 1.0))})
    pedido = vs.para_base64(_unitario((1, 1.0), (0, 0.1)))
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="adoçante refinado em pacotes", vetor_do_pedido=pedido)
    assert r["sinal"]["contagem_tem_compra_parecida"] is True and r["sinal"]["sentido"]["vale_no_sinal"] is True
    assert r["sinal"]["compra_mais_parecida"]["chave_compra"] == base["acucar"] and r["sinal"]["semelhanca_da_mais_parecida"] == 0
    assert [c["chave_compra"] for c in r["compras_parecidas"]] == [base["acucar"]]
    assert r["compras_parecidas"][0]["sentido"] == pytest.approx(0.995, abs=1e-3) and r["trechos"][0]["sentido_da_compra"] > 0.9
    # pelas palavras o café continua entrando, mas depois do açúcar, que está mais perto no sentido
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído", vetor_do_pedido=pedido)
    assert [c["chave_compra"] for c in r["compras_parecidas"]] == [base["acucar"], base["cafe"]]
    assert r["trechos"][0]["chave_compra"] == base["acucar"]


def test_a_compra_sem_vetor_vai_para_o_fim_mas_ainda_entra_pelas_palavras(con, usuario, base, monkeypatch):
    monkeypatch.setattr(base_de_leitura, "LIMIAR_DE_SENTIDO", 0.9)
    _grava_vetores(con, {base["acucar"]: _unitario((1, 1.0))})
    r = base_de_leitura.buscar(con, usuario, tipo=TR, objeto="café torrado e moído", vetor_do_pedido=vs.para_base64(_unitario((5, 1.0))))
    assert [c["chave_compra"] for c in r["compras_parecidas"]] == [base["cafe"]] and r["compras_parecidas"][0]["sentido"] is None
    assert r["sinal"]["sentido"]["compras_de_contagem_sem_vetor"] == 2


def test_vetor_do_pedido_fora_do_formato_e_recusado_pela_funcao_do_banco(con, usuario, base):
    with pytest.raises(EventoInvalido, match="vetor_do_pedido"):
        compras_banco.executar(con, "base_de_leitura.buscar", {"usuario_id": usuario, "tipo": TR, "objeto": "café", "vetor_do_pedido": "x"})


# ------------------------------------------------------------------------------------------------------------------- a tela

@pytest.mark.parametrize("evento", [
    {"op": "base_de_leitura.buscar", "rawPath": "/x"},
    {"op": "base_de_leitura.buscar", "requestContext": {}},
    {"op": "base_de_leitura.buscar", "headers": {}},
    {"op": "outra"},
    {"body": '{"op": "base_de_leitura.buscar"}'},
    "base_de_leitura.buscar",
    None,
])
def test_evento_do_endereco_ou_forjado_nao_e_operacao_direta(evento):
    assert tela_do_piloto.operacao_direta(evento) is None


def test_a_tela_calcula_o_vetor_do_pedido_e_chama_o_banco_com_ele(monkeypatch):
    modelo = _Modelo({"frigobar": _unitario((0, 1.0))})
    chamadas = []

    def banco(funcao, evento):
        chamadas.append((funcao, evento))
        return {"ok": True, "op": evento["op"], "resultado": {"sinal": {}}}

    r = tela_do_piloto.buscar_com_sentido({"op": "base_de_leitura.buscar", "usuario_id": 1, "tipo": TR, "objeto": "frigobar"}, "f",
                                          invocar_banco=banco, invocar_modelo=modelo)
    funcao, evento = chamadas[0]
    assert funcao == "f" and evento["op"] == "base_de_leitura.buscar" and evento["objeto"] == "frigobar"
    assert vs.de_base64(evento["vetor_do_pedido"])[0] == pytest.approx(1.0)
    medida = r["resultado"]["sentido_do_pedido"]
    assert medida["ms_do_modelo"] == 50.0 and medida["custo_usd"] == pytest.approx(vs.custo_em_dolar(50), abs=1e-9) and medida["modelo"] == vs.MODELO
    assert medida["ms_total"] >= medida["ms_do_vetor"] >= 0 and modelo.pedidos[0][1]["tipo"] == "query"


def test_se_o_modelo_falha_a_tela_busca_so_pelas_palavras_e_diz_o_erro(monkeypatch):
    chamadas = []
    r = tela_do_piloto.buscar_com_sentido(
        {"op": "base_de_leitura.buscar", "usuario_id": 1, "tipo": TR, "objeto": "frigobar"}, "f",
        invocar_banco=lambda f, e: chamadas.append(e) or {"ok": True, "op": e["op"], "resultado": {}},
        invocar_modelo=_Modelo({}, falha_em="frigobar"))
    assert "vetor_do_pedido" not in chamadas[0] and "NuvemErro" in r["resultado"]["sentido_do_pedido"]["erro"]


def test_o_handler_da_tela_atende_a_operacao_direta_sem_repasse_e_sem_cookie(monkeypatch):
    monkeypatch.setenv(tela_do_piloto.VARIAVEL_FUNCAO, "carga-mapa-compras-banco")
    monkeypatch.setattr(tela_do_piloto, "buscar_com_sentido", lambda evento, funcao: {"ok": True, "funcao": funcao})
    assert tela_do_piloto.handler({"op": "base_de_leitura.buscar", "usuario_id": 1, "tipo": TR, "objeto": "x"}) == {
        "ok": True, "funcao": "carga-mapa-compras-banco"}
    monkeypatch.delenv(tela_do_piloto.VARIAVEL_FUNCAO)
    assert tela_do_piloto.handler({"op": "base_de_leitura.buscar"})["ok"] is False


# -------------------------------------------------------------------------------------------------------- a cópia noturna

def test_a_copia_calcula_vetores_a_mao_e_preenche_a_mao(monkeypatch):
    from contato.lambdas import compras_copia
    monkeypatch.setattr(vs, "calcular", lambda textos, tipo: {"vetores": textos, "tipo": tipo})
    assert compras_copia.handler({"op": "vetor_de_sentido.calcular", "textos": ["a"]}) == {
        "ok": True, "op": "vetor_de_sentido.calcular", "resultado": {"vetores": ["a"], "tipo": "query"}}
    assert compras_copia.handler({"op": "vetor_de_sentido.calcular", "textos": ["a"], "tipo": "passage"})["resultado"]["tipo"] == "passage"
    assert compras_copia.handler({"op": "vetor_de_sentido.calcular", "textos": ["a"], "x": 1})["ok"] is False
    monkeypatch.setattr(compras_copia, "_ao_piloto", lambda: "pedir")
    monkeypatch.setattr(vs, "preencher", lambda pedir: {"gravados": 1, "pedir": pedir})
    monkeypatch.setattr(compras_copia.compras_contratos, "rotina", lambda instancia: pytest.fail("a operação à mão não copia"))
    assert compras_copia.handler({"op": "vetor_de_sentido.preencher"})["resultado"] == {"gravados": 1, "pedir": "pedir"}


# ------------------------------------------------------------------------------------------------------------------ a nuvem

def test_as_duas_funcoes_chamam_so_a_funcao_do_modelo_e_nada_do_bedrock():
    tela, copia, sentido, toque = ((TF / f"compras_{n}.tf").read_text(encoding="utf-8") for n in ("tela", "copia", "sentido", "toque"))
    assert '"${var.prefixo}-compras-sentido"' in sentido and vs.FUNCAO_DO_MODELO == "carga-mapa-compras-sentido"
    for texto, sid in ((tela, "VetorDeSentidoDoPedido"), (copia, "VetorDeSentidoDasCompras")):
        bloco = re.search(rf'sid\s*=\s*"{sid}"(.*?)\n\s*\}}', texto, re.DOTALL).group(1)
        assert re.search(r'actions\s*=\s*\["lambda:InvokeFunction"\]', bloco) and "[local.arn_compras_sentido]" in bloco
        assert '"bedrock:' not in texto and re.search(rf"{vs.VARIAVEL_DA_FUNCAO}\s*= local.nome_compras_sentido", texto)
    assert re.search(rf"memory_size\s*= {int(vs.MEMORIA_DA_FUNCAO_GB * 1024)}\b", sentido)  # o custo estimado usa a memória da função
    assert 'evento = { op = "copias_do_sentido.acordar" }' in toque


def test_o_pedido_espera_pouco_para_a_tela_nao_morrer_com_o_modelo_frio(monkeypatch):
    esperas = []

    def invocar(funcao, evento, *, leitura_s):
        esperas.append(leitura_s)
        return _Modelo({})(funcao, evento)

    monkeypatch.setattr(nuvem, "invocar", invocar)
    vs.calcular(["cafe"])
    vs.calcular(["cafe"], tipo=vs.TIPO_COMPRA)
    vs.calcular(["cafe", "acucar"])      # o lote da prova à mão não tem servidor esperando
    limite_da_tela = int(re.search(r"timeout\s*= (\d+)", (TF / "compras_tela.tf").read_text(encoding="utf-8")).group(1))
    assert esperas[0] == 17.5 and limite_da_tela < esperas[1] == esperas[2]
