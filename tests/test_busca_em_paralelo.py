"""A busca das compras parecidas de 24/12/2026: a nota que ordena a lista (contato/vetor_de_sentido.py, Comparador) e o que corre ao mesmo tempo
(contato/tela_compras_parecidas.py, listar, e contato/tela_do_piloto.py, adiantar_a_busca), contra o Postgres de teste. O modelo é sempre um falso.

- a nota desconta o que é igual em todo texto, e o cosseno cru continua saindo ao lado dela;
- o vetor é calculado enquanto o banco prepara a busca, e os cartões saem enquanto o modelo escolhe, sem duas chamadas ao banco ao mesmo tempo;
- a lista é a mesma de quando tudo vai numa chamada só, que é também o caminho de quando o preparo falha;
- a conexão guardada que caiu do outro lado repete a pergunta ao modelo uma vez."""
from __future__ import annotations

import base64
import contextlib
import http.client
import json
import math
import threading
import urllib.error
import urllib.request

import pytest

from contato import base_de_leitura, nuvem, vetor_de_sentido as vs
from contato import compras_para_escolher as escolher
from contato import juiz_da_base_de_leitura as juiz
from contato import tela_compras_parecidas as pagina
from contato import tela_do_piloto as tela
from contato.compras_na_memoria import ComprasNaMemoria
from contato.lambdas import EventoInvalido, compras_banco
from tests.test_base_de_leitura import MUNICIPIO, TR, _compra_com_partes, _parte, _texto, base, con, usuario  # noqa: F401
from tests.test_vetor_de_sentido import _grava_vetores, _unitario

ESPERA_S = 20             # duas partes que corressem em fila ficariam presas até aqui, e o teste reprovaria
PREPARAR, CANDIDATAS, CARTOES = (f"compras_para_escolher.{op}" for op in ("preparar", "candidatas", "cartoes"))


# ---------- a nota ----------

def _centros_no_eixo_0(monkeypatch):
    """O que é igual em todo texto fica no eixo 0, e o assunto de cada texto fica nos outros."""
    media = [0.9] + [0.0] * (vs.DIMENSOES - 1)
    monkeypatch.setattr(vs, "_centros", lambda: dict.fromkeys(("pedido", "compra"), media))


OS_TRES_NOMES = ["café torrado", "açúcar", "ambulância"]          # só entra na lista a compra que tem um nome da coisa (contato/nomes_da_coisa.py)
GENERICA, DO_ASSUNTO, PEDIDO = _unitario((0, 1.0)), _unitario((0, 0.8), (1, 0.36), (2, 0.48)), _unitario((0, 0.9), (1, 0.436))


def test_a_nota_poe_a_compra_do_assunto_na_frente_da_generica_e_o_cosseno_cru_continua_saindo(monkeypatch):
    _centros_no_eixo_0(monkeypatch)
    comparador = vs.Comparador(vs.de_base64(vs.para_base64(PEDIDO)))
    generica, do_assunto = (vs.aprontar(vs.de_base64(vs.para_base64(v))) for v in (GENERICA, DO_ASSUNTO))
    (cru_g, nota_g), (cru_a, nota_a) = comparador.notas(generica), comparador.notas(do_assunto)
    assert cru_g > cru_a and nota_a > 0.5 and nota_g == pytest.approx(0, abs=1e-2)
    for cru, vetor in ((cru_g, GENERICA), (cru_a, DO_ASSUNTO)):
        assert cru == pytest.approx(sum(x * y for x, y in zip(PEDIDO, vetor, strict=True)), abs=1e-6)


def test_a_lista_que_o_modelo_le_segue_a_nota(con, base, monkeypatch):  # noqa: F811
    _centros_no_eixo_0(monkeypatch)
    monkeypatch.setattr(base_de_leitura, "PELAS_PALAVRAS_DO_JUIZ", 0)
    _grava_vetores(con, {base["cafe"]: GENERICA, base["acucar"]: DO_ASSUNTO})
    lista = base_de_leitura.candidatas_de_contagem(con, "adoçante refinado em pacotes", vs.para_base64(PEDIDO), nomes=OS_TRES_NOMES)
    assert [c["chave_compra"] for c in lista] == [base["acucar"], base["cafe"], base["ambulancia"]]          # a sem vetor fica no fim
    assert lista[0]["sentido"] < lista[1]["sentido"] and lista[0]["nota"] > lista[1]["nota"] and lista[2]["nota"] is None


def test_as_medias_guardadas_sao_do_modelo_de_hoje_e_so_tem_numeros():
    dados = json.loads(vs.CENTROS.read_text(encoding="utf-8"))
    assert dados["modelo"] == vs.MODELO and dados["dimensoes"] == vs.DIMENSOES and dados["pedidos"] >= 50 and dados["compras"] >= 500
    for nome, media in vs._centros().items():
        assert len(media) == vs.DIMENSOES and all(math.isfinite(x) for x in media), nome
        assert 0.7 < math.sqrt(sum(x * x for x in media)) < 1.0, nome       # a média de vetores de tamanho 1 que apontam quase para o mesmo lado
        assert base64.b64decode(dados[nome], validate=True) == vs.array("f", media).tobytes(), nome


# ---------- o que corre junto ----------

class _Banco:
    """A função do banco sobre o Postgres de teste, do jeito que a tela a chama. Reprova duas chamadas ao mesmo tempo, e avisa quando cada uma acaba."""

    def __init__(self, con, falha: str | None = None):
        self.con, self.falha, self.ops, self.acabou, self.livre = con, falha, [], {op: threading.Event() for op in (PREPARAR, CANDIDATAS, CARTOES)}, threading.Lock()

    def __call__(self, op, argumentos, leitura_s=None):
        assert self.livre.acquire(blocking=False), "duas chamadas ao banco ao mesmo tempo"
        try:
            self.ops.append(op)
            if self.falha and op == PREPARAR:
                raise tela.FonteIndisponivel(self.falha)
            return json.loads(json.dumps(compras_banco.executar(self.con, op, json.loads(json.dumps(argumentos)))))      # como na nuvem, tudo vai em JSON
        finally:
            self.livre.release()
            self.acabou[op].set()


def _listar(banco, usuario, *, junto=True, escolhe=0, **mais):  # noqa: F811
    lidas = []

    def vetor(objeto):
        assert not junto or banco.acabou[PREPARAR].wait(ESPERA_S), "o preparo esperou o vetor"
        return vs.para_base64(_unitario((1, 1.0))), {"ms_do_vetor": 1.0, "custo_usd": 0.0}

    def julgar(objeto, candidatas):
        assert not junto or banco.acabou[CARTOES].wait(ESPERA_S), "os cartoes esperaram o modelo"
        lidas.extend(candidatas)
        return {"escolha": candidatas[escolhe]["chave_compra"], "custo_usd": 0.0}
    r = pagina.listar(banco, usuario, tipo=TR, objeto="café torrado e açúcar", vetor=vetor, julgar=julgar, nomes=lambda espera: {"nomes": OS_TRES_NOMES, "comum": ""}, **mais)
    return {**r, "lidas": lidas}


def test_o_vetor_corre_com_o_preparo_e_os_cartoes_com_o_modelo_e_a_lista_e_a_mesma_da_chamada_so(con, usuario, base, capsys):  # noqa: F811
    _grava_vetores(con, {base["cafe"]: _unitario((0, 1.0)), base["acucar"]: _unitario((1, 1.0), (0, 0.2)), base["ambulancia"]: _unitario((2, 1.0))})
    banco, sozinho = _Banco(con), _Banco(con, falha="a funcao do banco nao respondeu")
    junto, em_fila = _listar(banco, usuario, secretaria="saude"), _listar(sozinho, usuario, junto=False, secretaria="saude")
    assert banco.ops == [PREPARAR, CANDIDATAS, CARTOES] and sozinho.ops == [PREPARAR, CANDIDATAS]
    assert junto["compras"] == em_fila["compras"] and junto["sugerida"] == em_fila["sugerida"] == base["acucar"]
    assert junto["lidas"] == em_fila["lidas"] and junto["modelo_disse"] == "escolheu" and len(junto["compras"]) == 3
    assert "preparo da busca" in capsys.readouterr().err                      # a falha fica no registro, e a pessoa recebe a lista
    assert {"ms_do_vetor", "ms_do_preparo", "ms_do_banco", "ms_dos_cartoes", "ms_do_modelo", "ms_total"} <= set(junto["medida"])


def test_o_pedido_sem_palavra_que_sirva_e_recusado_sem_segunda_tentativa(con, usuario, base):  # noqa: F811
    banco = _Banco(con, falha="recusado: o objeto nao tem nenhuma palavra que a busca entenda")
    with pytest.raises(tela.FonteIndisponivel, match="palavra que a busca entenda"):
        _listar(banco, usuario, junto=False)
    assert banco.ops == [PREPARAR]


def test_o_preparo_feito_por_outra_copia_da_funcao_nao_esconde_a_compra_que_entrou(con, usuario, base, monkeypatch):  # noqa: F811
    executar = lambda op, **a: compras_banco.executar(con, op, {"usuario_id": usuario, **a})  # noqa: E731
    preparo = executar(PREPARAR, objeto="café torrado")
    nova = _compra_com_partes(con, MUNICIPIO, 30, "Aquisição de café torrado em grão", _parte(TR, 1, [_texto(30)]))
    monkeypatch.setattr(compras_banco, "_compras", ComprasNaMemoria())
    com = executar(CANDIDATAS, tipo=TR, objeto="café torrado", preparo=preparo, com_o_cartao=False)["candidatas"]
    assert nova in {c["chave_compra"] for c in com} and "documentos" not in com[0]


@pytest.mark.parametrize("op, argumentos", [
    (PREPARAR, {"objeto": "ab"}),
    (CANDIDATAS, {"tipo": TR, "objeto": "café", "com_o_cartao": "nao"}),
    (CANDIDATAS, {"tipo": TR, "objeto": "café", "preparo": {"versao": "x"}}),
    (CANDIDATAS, {"tipo": TR, "objeto": "café", "preparo": {"versao": "x", "palavras": {"a": 7}}}),
    (CANDIDATAS, {"tipo": TR, "objeto": "café", "preparo": {"versao": "x", "palavras": {"a": True}}}),
    (CARTOES, {"tipo": TR, "candidatas": "x"}),
    (CARTOES, {"tipo": TR, "candidatas": [{"chave_compra": "a", "objeto": "x", "linhas_da_mesma_compra": ["b"]}]}),
    (CARTOES, {"tipo": TR, "candidatas": [{"chave_compra": "nao-existe", "objeto": "x", "linhas_da_mesma_compra": ["nao-existe"]}]}),
])
def test_a_entrada_das_operacoes_novas_e_conferida(con, usuario, base, op, argumentos):  # noqa: F811
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, op, {"usuario_id": usuario, **argumentos})
    assert {PREPARAR, CARTOES} <= set(compras_banco.OPERACOES) and escolher.CANDIDATAS_DA_PAGINA == 20


def test_o_vetor_sai_antes_de_a_pagina_ler_o_processo(monkeypatch):
    comecou, solta = threading.Event(), threading.Event()

    def devagar(objeto):
        comecou.set()
        assert solta.wait(ESPERA_S)
        return "vetor", {"objeto": objeto}
    monkeypatch.setattr(tela, "vetor_do_pedido", devagar)
    adiantada = tela.adiantar_a_busca("café")           # volta na hora, com a conta correndo
    assert comecou.wait(ESPERA_S) and not adiantada.done()
    solta.set()
    assert adiantada.result(ESPERA_S) == ("vetor", {"objeto": "café"})


# ---------- a pergunta ao modelo pela conexão guardada ----------

class _Conexao:
    def __init__(self, status=200, corpo=b"{}", cai=False):
        self.status, self.corpo, self.cai, self.sock = status, corpo, cai, self
        self.pedidos = []

    def settimeout(self, segundos):
        self.espera = segundos

    def request(self, *a, **k):
        self.pedidos.append((a, k))
        if self.cai:
            raise http.client.RemoteDisconnected("a conexao guardada caiu")


@pytest.fixture
def reserva(monkeypatch):
    fila = []

    @contextlib.contextmanager
    def conexao(host):
        assert host == juiz.HOST
        yield fila.pop(0)

    def inteira(con):
        resposta = http.client.HTTPMessage()
        return type("Resposta", (), {"status": con.status, "reason": "x", "headers": resposta})(), con.corpo
    monkeypatch.setattr(nuvem, "conexao", conexao)
    monkeypatch.setattr(nuvem, "resposta_inteira", inteira)
    return fila


def test_a_conexao_que_caiu_repete_a_pergunta_uma_vez_e_o_erro_da_anthropic_sai_sem_a_chave(reserva):
    boa = _Conexao(corpo=b'{"ok": 1}')
    reserva += [_Conexao(cai=True), boa]
    assert juiz.chamar("segredo-x", {"model": "m"}) == {"ok": 1} and reserva == [] and boa.espera == juiz.TEMPO_DA_CHAMADA_S
    metodo, caminho = boa.pedidos[0][0]
    assert (metodo, caminho) == ("POST", "/v1/messages") and json.loads(boa.pedidos[0][1]["body"]) == {"model": "m"}
    reserva += [_Conexao(cai=True), _Conexao(cai=True)]
    with pytest.raises(juiz.ErroDoJuiz, match="RemoteDisconnected"):
        juiz.chamar("segredo-x", {"model": "m"})
    reserva += [_Conexao(status=401, corpo=b'{"error": {"type": "authentication_error", "message": "invalid segredo-x"}}')]
    with pytest.raises(juiz.ErroDoJuiz, match=r"HTTP 401 authentication_error: invalid \[oculto\]"):
        juiz.chamar("segredo-x", {"model": "m"})
    reserva += [_Conexao(status=529)]
    with pytest.raises(urllib.error.HTTPError):
        juiz._abrir(urllib.request.Request(juiz.URL, data=b"{}", method="POST"), 1.0)
