"""O mesmo texto dá as mesmas compras na busca do alto e no pedido, e o modelo responde uma vez só (contato/parecidas_na_busca.py, 27/12/2026).

O modelo daqui muda de resposta a cada pergunta, como o de verdade. Se a segunda procura perguntasse de novo, as compras sairiam outras.
"""
from __future__ import annotations

import html
import os
import random
import re
import threading
import time
from types import SimpleNamespace

import pytest

from contato import acesso_do_piloto as acesso, busca_na_tela, db, juiz_da_base_de_leitura as juiz, nuvem, parecidas_na_busca, vetor_de_sentido
from contato import entrega_do_edital_de_fora as de_fora
from contato import tela_compras_parecidas as pagina
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco

TEXTOS = ("postes de concreto", "oxigênio medicinal", "cadeira de rodas", "luva de procedimento", "papel A4", "ar condicionado", "uniforme escolar", "extintor de incêndio",
          "seringa descartável", "limpeza urbana")
CASCATA = {"usuario": {"nome": "Ana", "papel": "central", "permissoes": []}, "secretarias": [{"slug": "saude", "nome": "Saúde"}], "prefeitura": {"nome": "Contagem", "slug": "contagem"}, "setor": {"nome": "Setor de Compras"}, "sistemas": [], "token": "t"}


class Bancada:
    """A tela ligada ao banco `con`, com o modelo trocado por um que sorteia a resposta e conta cada pergunta."""

    def __init__(self, con, monkeypatch, usuario_id, candidatas=None):
        self.usuario_id, self.sorte, self.perguntas, self.listas, self.movimento = usuario_id, random.Random(27), [], [], []
        trava, guardadas = threading.Lock(), {}

        def chamar(op, argumentos, leitura_s=None):
            """No ar cada chamada tem a conexão dela. Aqui a conexão é uma só, e a página chama de várias linhas: sem a trava em todas, as transações se cruzam, e o teste caía 9 vezes em 14."""
            self.movimento.append(op)
            try:
                with trava:
                    return candidatas(con, op, argumentos) if candidatas and op.startswith("compras_para_escolher.") else compras_banco.executar(con, op, argumentos)
            finally:
                self.movimento.append(op)
        self.fonte = tela.Fonte(chamar, disparar=chamar)
        tres = self.fonte.tres_compras
        self.fonte.tres_compras = lambda *a, **k: self._anota("contagem", tres(*a, **k))
        de_verdade = pagina.buscar_de_fora
        monkeypatch.setattr(pagina, "buscar_de_fora", lambda *a, **k: self._anota("fora", de_verdade(*a, **k)))
        monkeypatch.setattr(pagina, "adiantar_os_textos", lambda *a, **k: None)
        for prazo in ("PRAZO_DA_LISTA_S", "PRAZO_DAS_DUAS_S", "PRAZO_SEM_NADA_S"):          # o que se mede aqui são as compras e as perguntas, e não a pressa do computador
            monkeypatch.setattr(pagina, prazo, 30.0)
        monkeypatch.setenv(pagina.VARIAVEL_FUNCAO_DE_FORA, "funcao-de-fora")
        monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/parametro")
        monkeypatch.setattr(juiz, "chave_do_parametro", lambda _nome: "chave")
        monkeypatch.setattr(tela, "_aquecer_o_modelo", lambda: None)
        monkeypatch.setattr(tela, "_VETORES_FEITOS", {})
        monkeypatch.setattr(vetor_de_sentido, "calcular_um", self._vetor)
        monkeypatch.setattr(tela, "julgar_candidatas", self._escolhe)
        monkeypatch.setattr(juiz, "nomes_da_coisa", self._nomes)
        monkeypatch.setattr(de_fora, "sugerir", self._sugere)
        monkeypatch.setattr(de_fora, "_indice_do_arquivo", lambda: SimpleNamespace(pasta="indice-do-dia"))
        deposito = SimpleNamespace(resposta=guardadas.get, guardar_resposta=guardadas.__setitem__, vistos=None, pegar_a_vez_da_resposta=lambda _vez, _segundos: "minha",
                                   soltar_a_vez_da_resposta=lambda _vez: None)
        monkeypatch.setattr(nuvem, "invocar", lambda _funcao, evento, leitura_s=None: {"ok": True, "resultado": de_fora.sugerir_ou_repetir(evento, evento["documento"], deposito)})

    def _anota(self, parte, lista):
        self.listas.append((parte, frozenset(c["chave_compra"] for c in lista["compras"]), lista["sugerida"]))
        return lista

    def _vetor(self, _texto, _invocar=None):
        self.perguntas.append("sentido")
        return [0.1] * vetor_de_sentido.DIMENSOES, {"custo_usd": 0.0}

    def _escolhe(self, _objeto, candidatas):
        self.perguntas += ["escolha"] * 3
        escolha, parecida = self.sorte.choice(candidatas)["chave_compra"], self.sorte.choice(candidatas)["chave_compra"]
        return self.sorte.choice(({"escolha": escolha}, {"escolha": None, "parecida": parecida}, {"escolha": None}))

    def _nomes(self, _objeto, _chave, _chamada=None):
        self.perguntas.append("nomes")
        return {"nomes": [self.sorte.choice(("poste", "coluna", "torre"))], "comum": None, "custo_usd": 0.0}

    def _sugere(self, _objeto, _forma, _documento, _prova, nomes, _comum, ja_vistos=None, comecou=None):
        self.perguntas += ["fora"] * 3 + ([] if nomes else ["nomes"] * juiz.VOTOS_DOS_NOMES)
        compras = [{"chave": f"{self.sorte.randrange(10 ** 13, 10 ** 14)}-1-000001/2026", "objeto": "Compra de fora", "orgao": "Outra", "relacao": "igual", "escolhida_pelo_juiz": n == 0}
                   for n in range(3)]
        return {"situacao": "encontradas", "compras": compras, "reserva": [], "custo_do_modelo_usd": 0.0}

    def na_busca(self, texto):
        return [parecidas_na_busca.atender(tela, {"texto": texto, "parte": parte, "pedaco": "1"}, self.fonte, self.usuario_id, lambda: CASCATA, "") for parte in parecidas_na_busca.PARTES]

    def no_pedido(self, texto):
        p = {"achou": True, "processo": {"id": 1, "referencia": "PED-1", "titulo": texto, "etapa_nome": "Pedido", "secretaria": "saude"}, "tipo": "estudo_tecnico", "texto": texto,
             "estado": {"situacao": "perguntar", "escolha": None, "motivo": None}}
        self.fonte.pedido_para_escolher = lambda *a: p
        pede = lambda **c: pagina.atender(tela, "POST", {}, {"processo": "1", "texto": texto, "pedaco": "1", **c}, self.fonte, self.usuario_id, lambda: CASCATA, "s" * 40, "")  # noqa: E731
        lista = pede(acao="buscar")
        nomes = re.search(r'name="nomes" value="([^"]*)"', lista["body"])      # o tela.js manda na busca de fora os nomes que vieram com a lista de Contagem
        return [lista, pede(acao="de_fora", motivo="sem_parecida", nomes=html.unescape(nomes[1]) if nomes else "poste||")]

    def _sossegar(self):
        """Espera o que a página deixou correndo depois de voltar, como a guarda das respostas: 0,15 s sem nenhuma chamada nova nem em curso."""
        for _ in range(60):
            antes = len(self.movimento)
            time.sleep(0.15)
            if len(self.movimento) == antes and antes % 2 == 0:
                return
        raise AssertionError("a página não parou de chamar o banco")

    def vez(self, onde, texto):
        """Uma procura: o que saiu e o que ela perguntou ao modelo, já com o que fica guardado depois de a página voltar."""
        antes_p, antes_l = len(self.perguntas), len(self.listas)
        respostas = onde(texto)
        self._sossegar()
        assert [r["statusCode"] for r in respostas] == [200, 200], texto
        return sorted(self.listas[antes_l:], key=lambda l: l[0]), self.perguntas[antes_p:], respostas


@pytest.fixture
def con(banco_url):
    c = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(c, acesso.carregar_cadastro())            # a resposta guardada é da prefeitura de quem pergunta
    assert acesso.criar_usuario(c, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central", senha_clara="c" * 40) == 1
    yield c
    c.close()


def _de_mentira(con, op, argumentos):
    """O banco com 20 compras que mudam com o texto, e a chave da resposta guardada de verdade."""
    if op == "compras_para_escolher.corrigir":
        return {"texto": argumentos["objeto"], "trocas": {}}
    from contato import respostas_guardadas
    from contato.mesmas_palavras import para_o_modelo
    palavras = para_o_modelo(argumentos.get("objeto", ""))
    if op.endswith(".preparar"):
        return {"versao": "1", "palavras": {}}
    if op.endswith(".cartoes"):
        return {"candidatas": argumentos["candidatas"]}
    lista = [{"chave_compra": f"18715508000131-1-{sum(map(ord, palavras)) + n:06d}/2026", "objeto": f"{palavras} {n}", "secretaria": "Saúde", "mesma_secretaria": n % 2 == 0, "ano_da_compra": 2026,
              "documentos": {}} for n in range(20)]
    lista = [{**c, "linhas_da_mesma_compra": [c["chave_compra"]]} for c in lista]
    chave = respostas_guardadas.chave_da_pergunta("compra_parecida", palavras, [[c["chave_compra"], c["objeto"]] for c in lista], versao=argumentos["pergunta"])
    de_quem = con.execute("SELECT prefeitura_id FROM usuario WHERE id = %s", (argumentos["usuario_id"],)).fetchone()["prefeitura_id"]
    return {"candidatas": lista, "chave_da_resposta": chave, "resposta_guardada": respostas_guardadas.ler(con, "compra_parecida", [chave], prefeitura=de_quem).get(chave)}


def test_dez_textos_dao_as_mesmas_compras_nos_dois_lugares_e_a_segunda_vez_nao_pergunta_nada(con, monkeypatch):
    b = Bancada(con, monkeypatch, 1, _de_mentira)
    for n, texto in enumerate(TEXTOS):
        primeiro, segundo = (b.na_busca, b.no_pedido) if n % 2 == 0 else (b.no_pedido, b.na_busca)
        uma, perguntas, _ = b.vez(primeiro, texto)
        assert perguntas.count("escolha") == 3 and perguntas.count("fora") == 3 and perguntas.count("nomes") == juiz.VOTOS_DOS_NOMES and perguntas.count("sentido") == 1, texto
        outra, de_novo, _ = b.vez(segundo, texto.upper() if n > 5 else texto)
        assert outra == uma and [parte for parte, *_ in uma] == ["contagem", "fora"], texto
        assert [p for p in de_novo if p != "sentido"] == [] and (n > 5 or de_novo == []), (texto, de_novo)


def test_a_pagina_da_busca_abre_com_o_lugar_das_duas_partes_e_sem_procurar_nada(monkeypatch):
    monkeypatch.setenv(pagina.VARIAVEL_FUNCAO_DE_FORA, "funcao-de-fora")
    vazio = {"grupos": [{"tipo": "compra", "rotulo": "Compras", "total": 0, "itens": []}]}
    corpo = busca_na_tela.pagina(base="", cascata=CASCATA, p={"q": "postes de concreto", "tipo": "", "pagina": 1}, resultado=vazio)
    assert corpo.count("data-parecidas") == 2 and "Em Contagem" in corpo and "Em outros órgãos" in corpo and 'value="postes de concreto"' in corpo
    assert "data-parecidas" not in busca_na_tela.pagina(base="", cascata=CASCATA, p={"q": "42/2026", "tipo": "", "pagina": 1}, resultado=vazio), "número não tem compra parecida"
    monkeypatch.delenv(pagina.VARIAVEL_FUNCAO_DE_FORA)
    corpo = busca_na_tela.pagina(base="", cascata=CASCATA, p={"q": "postes de concreto", "tipo": "", "pagina": 1}, resultado=vazio)
    assert corpo.count("data-parecidas") == 1 and "Em outros órgãos" not in corpo
    assert os.environ.get(pagina.VARIAVEL_FUNCAO_DE_FORA) is None


def test_a_busca_que_cai_volta_503_para_a_pagina_pedir_de_novo_e_sem_javascript_vem_a_pagina(con, monkeypatch):
    b = Bancada(con, monkeypatch, 1, _de_mentira)
    inteira = parecidas_na_busca.atender(tela, {"texto": "papel A4", "parte": "contagem"}, b.fonte, 1, lambda: CASCATA, "")
    assert inteira["statusCode"] == 200 and "<h1>Compras parecidas</h1>" in inteira["body"] and "papel a4 0" in inteira["body"].lower()

    def caiu(*_a, **_k):
        raise tela.FonteIndisponivel("fora do ar")
    b.fonte.tres_compras = caiu
    assert parecidas_na_busca.atender(tela, {"texto": "papel A4", "parte": "contagem", "pedaco": "1"}, b.fonte, 1, lambda: CASCATA, "")["statusCode"] == 503
    assert parecidas_na_busca.atender(tela, {"texto": "papel A4", "parte": "outra", "pedaco": "1"}, b.fonte, 1, lambda: CASCATA, "")["statusCode"] == 404


# o texto de um pedido tem até 500 letras. A palavra que diz a coisa vem depois da letra 80, onde a busca do alto cortava
LONGO = ("Contratação de empresa especializada para o fornecimento parcelado, conforme a demanda da secretaria, de postes de concreto armado de seção circular, com altura de nove metros, "
         "para a troca dos que estão danificados na rede de iluminação das praças, das escolas e das unidades de saúde do município")


@pytest.mark.parametrize("texto", [LONGO, LONGO + ", com entrega no almoxarifado central" * 12], ids=["inteiro", "maior que o limite"])
def test_o_texto_comprido_da_as_mesmas_compras_na_busca_do_alto_e_no_pedido(con, monkeypatch, texto):
    banca = Bancada(con, monkeypatch, 1, _de_mentira)
    q = busca_na_tela.parametros({"q": texto})["q"]                                               # o que a página da busca faz com o endereço
    na_pagina = html.unescape(re.search(r'name="texto" value="([^"]*)"', parecidas_na_busca.secao("", q, CASCATA))[1])
    assert na_pagina == texto[:500]
    da_busca, perguntas, _ = banca.vez(banca.na_busca, na_pagina)
    do_pedido, de_novo, _ = banca.vez(banca.no_pedido, texto[:500])                               # o formulário do pedido tem o mesmo limite
    assert da_busca == do_pedido and len(da_busca) == 2 and perguntas and de_novo == []


def test_o_limite_do_texto_e_um_so_na_busca_do_alto_e_no_item_do_pedido_e_as_compras_parecidas_leem_o_texto_inteiro():
    """A procura das compras parecidas lê até 2.000 letras desde o lote 38 (8a03121b), e por isso nunca corta o que chega da busca do alto."""
    from contato import busca_do_piloto, processo_da_compra, tela_visual
    assert {busca_do_piloto.TAMANHO_MAXIMO, processo_da_compra.TAMANHO_DO_TEXTO_DO_PEDIDO, tela_visual.TAMANHO_DA_BUSCA} == {500} and pagina.TAMANHO_DO_TEXTO == 2000
    casca = tela_visual.pagina_com_casca("Busca", "", base="", cascata=CASCATA, busca=LONGO)
    assert f'value="{html.escape(LONGO)}" maxlength="500"' in casca
