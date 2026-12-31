"""As 3 compras parecidas e a escolha do servidor (contato/compras_para_escolher.py, contato/tela_compras_parecidas.py, contato/formas_do_documento.py
e a migração 0044), num esquema vazio do Postgres de teste: a lista do caminho C, as três regras da escolha (Decisão 141), a regra da forma só no
edital (Decisão 143), a secretaria no cartão e na ordem (Decisão 145), a busca de fora com os avisos (Decisões 142 e 16), a lista assinada e o acesso
por secretaria. O vetor, o juiz e a função dos outros órgãos são falsos: nada aqui sai para a rede."""
from __future__ import annotations

import html
import http.client
import json
import re
import socket
import threading
import time

import pytest

from contato import acesso_do_piloto as acesso
from contato import compras_para_escolher as escolher
from contato import base_de_leitura, db, formas_do_documento, nuvem, vetor_de_sentido
from contato import entrega_do_edital_de_fora as entrega
from contato import juiz_da_base_de_leitura as juiz
from contato import tela_compras_parecidas as pagina
from contato import tela_do_piloto as tela
from contato.lambdas import EventoInvalido, compras_banco
from tests.test_base_de_leitura import MUNICIPIO, _compra_com_partes, _parte, _texto
from tests.test_documentos_da_compra import como_compras_app  # noqa: F401 - a fixture do papel restrito da nuvem
from tests.test_tela_do_piloto import SEGREDO, consultar, entrar, tratar
from tests.test_tela_velocidade import na_lambda  # noqa: F401 - a fixture do ambiente da Lambda

CHAVE = "senha-de-teste-0001"
JUIZ_DE_VERDADE = tela.julgar_candidatas
VETOR_DE_VERDADE = tela.vetor_do_pedido      # a fixture site troca a função por uma falsa
ETP, TR, EDITAL = "estudo_tecnico", "termo_de_referencia", "edital"
DE_FORA = {"ok": True, "resultado": {"situacao": "encontradas", "compras": [
    {"chave": f"20669834000100-1-00004{n}/2026", "objeto": f"Aquisição de café de fora {n}", "orgao": "MUNICIPIO DE ITUIUTABA", "municipio": "Ituiutaba",
     "uf": "MG", "forma": "pregao_eletronico_registro_de_precos", "escolhida_pelo_juiz": n == 1} for n in (1, 2, 3)]}}

UMA_LIGACAO = threading.RLock()


def _compra(con, numero, objeto, modalidade="Pregão - Eletrônico", unidade="Secretaria Municipal de Saúde", valor=1000.0, tipos=(TR, EDITAL)):
    chave = _compra_com_partes(con, MUNICIPIO, numero, objeto, *[
        _parte(t, 1 + 2 * i, [f"COMEÇO {t} {numero} " + _texto(numero * 10 + i), "fim"]) for i, t in enumerate(tipos)])
    con.execute("UPDATE compra_publicada_do_orgao SET modalidade_nome = %s, unidade = %s, valor_estimado = %s, "
                "link_do_portal = 'https://pncp.gov.br/app/editais/x' WHERE chave_origem = %s", (modalidade, unidade, valor, chave))
    return chave


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    for email, papel, secretaria in (("central@teste.invalid", "central", None), ("saude@teste.invalid", "secretaria", "saude"),
                                     ("educacao@teste.invalid", "secretaria", "educacao")):
        acesso.criar_usuario(conexao, prefeitura="contagem", email=email, nome=email, papel=papel, secretaria=secretaria, senha_clara=CHAVE)
    yield conexao
    conexao.close()


@pytest.fixture
def compras(con):
    return {"cafe": _compra(con, 1, "[Portal de Compras Públicas] - Aquisição de café torrado e moído", "Dispensa", "Unidade Única", 0.0),
            "cha": _compra(con, 2, "Aquisição de café solúvel e chá", unidade="Secretaria Municipal de Educação"),
            "leite": _compra(con, 3, "Aquisição de café com leite em pó"),
            "obra": _compra(con, 4, "Reforma de praça com quiosque de café", "Concorrência - Eletrônica", tipos=(ETP, EDITAL))}


@pytest.fixture
def usuarios(con):
    return {l["email"].split("@")[0]: l["id"] for l in con.execute("SELECT id, email FROM usuario").fetchall()}


@pytest.fixture
def processo(con, usuarios):
    from contato import processo_da_compra
    return processo_da_compra.abrir(con, usuarios["saude"], sistema="edital-com-ia", secretaria="saude", referencia="2026/1",
                                    titulo="aquisição de café")["id"]


def _juiz(escolha):
    def julgar(objeto, candidatas):
        if escolha == "falha":
            raise juiz.ErroDoJuiz("fora do ar")
        assert escolha is None or escolha in {c["chave_compra"] for c in candidatas}
        return {"escolha": escolha, "custo_usd": 0.0002}
    return julgar


@pytest.fixture
def site(con, usuarios, monkeypatch):
    """A tela sobre o banco de teste. `site.juiz` troca o que o modelo diz, e `site.pedidos` guarda o que foi à função dos outros órgãos. Com `site.documentos`
    ({chave: tem ou não tem}) e `site.falharam`, ela responde por eles quais compras de fora têm o documento e qual selecionar, com a regra da função de verdade, e `site.resposta`
    fica só com a busca. `site.relacoes` é o que o modelo diz das compras de Contagem, para a etiqueta (None: ele está fora do ar), e `site.perguntadas`, as que foram a ele."""
    def chamar(op, argumentos, leitura_s=None):
        try:
            with UMA_LIGACAO:      # na nuvem cada chamada tem a ligação dela. Aqui há uma só, e a tela lê a guarda enquanto o banco procura
                return compras_banco.executar(con, op, argumentos)
        except EventoInvalido as erro:      # como a função do banco responde à tela na nuvem
            raise tela.FonteIndisponivel(f"{op} recusado: {erro}") from None

    class Site:
        fonte, pedidos, resposta, adiantados, documentos, falharam, relacoes, perguntadas = tela.Fonte(chamar), [], DE_FORA, [], None, [], None, []

        def juiz(self, escolha, **mais):
            """`mais` traz o que o modelo de verdade também diz: a parecida, a relacao de cada compra e o nome da coisa."""
            monkeypatch.setattr(tela, "julgar_candidatas", lambda objeto, candidatas: {**_juiz(escolha)(objeto, candidatas), **mais})

        def ligar_a_busca_de_fora(self):
            monkeypatch.setenv(pagina.VARIAVEL_FUNCAO_DE_FORA, "funcao-de-fora")

            def invocar(funcao, evento, leitura_s):
                self.pedidos.append((funcao, evento))
                if evento["op"] == pagina.OP_CONFERIDAS and self.documentos is not None:
                    tem = {k: v for k, v in self.documentos.items() if k in evento["chaves"]}
                    escolha = {"escolha": entrega._a_escolha(evento["cartoes"], tem, self.falharam)} if "cartoes" in evento else {}
                    return {"ok": True, "resultado": {"tem": tem, "falharam": self.falharam, **escolha}}
                if isinstance(self.resposta, Exception):
                    raise self.resposta
                return self.resposta
            monkeypatch.setattr(nuvem, "invocar", invocar)
            monkeypatch.setattr(nuvem, "disparar", lambda funcao, evento: self.adiantados.append((funcao, evento)))

        def entrar(self, quem="saude"):
            self.sessao = entrar(self.fonte, f"{quem}@teste.invalid", CHAVE)[1]
            return self

        def so_abrir(self, consulta):
            return consultar(self.fonte, "/compras-parecidas", consulta, self.sessao)

        def abrir(self, consulta):
            """A página com a lista dentro: quem está sem JavaScript aperta o botão que a página de espera traz."""
            r = self.so_abrir(consulta)
            return self.enviar(r["body"], acao="buscar", qual=-1) if "data-lista" in r["body"] else r

        def enviar(self, corpo, **campos):
            """Reenvia o formulário da página com a acao pedida, com os campos escondidos que ela trouxe."""
            forms = [f for f in re.findall(r"<form.*?</form>", corpo, re.S) if f'name="acao" value="{campos["acao"]}"' in f]
            escondidos = {k: html.unescape(v) for k, v in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', forms[campos.pop("qual", 0)])}
            return tratar(self.fonte, "/compras-parecidas", "POST", {**escondidos, **campos}, self.sessao)
    monkeypatch.setattr(tela, "vetor_do_pedido", lambda objeto: (None, {}))
    monkeypatch.delenv(pagina.VARIAVEL_FUNCAO_DE_FORA, raising=False)
    s = Site()

    def dizer_as_relacoes(objeto, compras):
        s.perguntadas.append((objeto, compras))
        if s.relacoes is None:
            raise juiz.ErroDoJuiz("fora do ar")
        return {"relacao": {c["chave"]: s.relacoes[c["chave"]] for c in compras if c["chave"] in s.relacoes}, "custo_usd": 0.0003, "ms": 900.0}
    monkeypatch.setattr(tela, "dizer_as_relacoes", dizer_as_relacoes)
    s.juiz(None)
    return s.entrar()


def _marcada(corpo):
    return re.findall(r'name="escolha" value="([^"]+)"[^>]*? checked', corpo)


def _mostradas(corpo):
    return re.findall(r'name="escolha" value="([^"]+)"', corpo)


# ---------- a lista do caminho C ----------

def _candidata(chave, mesma=False, modalidade="Dispensa"):
    return {"chave_compra": chave, "mesma_secretaria": mesma, "modalidade_nome": modalidade}


def test_a_do_modelo_vem_primeiro_e_as_da_mesma_secretaria_vem_antes_entre_as_que_completam():
    """Num pedido comprido a lista tem sempre 3 compras: as que o modelo diz e, para completar, as mais perto do pedido."""
    lista = [{**_candidata(k, mesma), "objeto": k, "linhas_da_mesma_compra": [k], "documentos": {}} for k, mesma in (("a", False), ("b", True), ("c", False), ("d", True))]

    def as_tres(candidatas, escolha):
        return [c["chave_compra"] for c in pagina.listar(lambda *_, **__: {"candidatas": candidatas}, 1, tipo=TR, objeto="café torrado e moído para todas as escolas", vetor=None,
                                                         julgar=lambda *_: {"escolha": escolha})["compras"]]
    assert as_tres(lista, "c") == ["c", "b", "a"]
    # a da mesma secretaria que está fora das 3 primeiras da busca não entra no lugar de uma mais parecida
    assert as_tres(lista, None) == ["b", "a", "c"]
    assert as_tres([], None) == []


def test_a_regra_da_forma_vale_so_no_edital_e_a_forma_sem_decisao_nunca_sai():
    serve = formas_do_documento.serve
    assert not serve(EDITAL, "licitacao", "Dispensa") and not serve(EDITAL, "dispensa", "Pregão - Eletrônico")
    assert not serve(EDITAL, "licitacao", "Credenciamento") and not serve(EDITAL, "credenciamento", "Dispensa")
    assert serve(EDITAL, "licitacao", "Concorrência - Eletrônica") and serve(EDITAL, "licitacao", "pregao_presencial_registro_de_precos")
    assert serve(EDITAL, "dispensa", "Inexigibilidade") and serve(EDITAL, None, "Dispensa") and serve(EDITAL, "dispensa", None)
    assert all(serve(t, "licitacao", "Dispensa") for t in (ETP, TR, "minuta_de_contrato"))
    assert set(formas_do_documento._regra()[EDITAL].values()) == set(formas_do_documento.GRUPOS)


def test_as_candidatas_trazem_o_cartao_a_secretaria_e_o_comeco_do_documento(con, compras, usuarios):
    r = escolher.candidatas(con, usuarios["saude"], tipo=TR, objeto="aquisição de café", secretaria="educacao")
    por = {c["chave_compra"]: c for c in r["candidatas"]}
    cha, obra = por[compras["cha"]], por[compras["obra"]]
    assert cha["mesma_secretaria"] and not obra["mesma_secretaria"] and "Educação" in cha["secretaria"]
    assert por[compras["cafe"]]["secretaria"] == escolher.SECRETARIA_NAO_INFORMADA and por[compras["cafe"]]["unidade"] == "Unidade Única"
    assert cha["documentos"] == {TR: 2, EDITAL: 2} and cha["comeco"].startswith("COMEÇO termo_de_referencia 2")
    assert obra["documentos"] == {ETP: 2, EDITAL: 2} and obra["comeco"] is None
    assert len(cha["comeco"]) <= escolher.TAMANHO_DO_COMECO and cha["modalidade_nome"] == "Pregão - Eletrônico"
    # a lista da busca que passou do prazo: as mesmas mais perto, sem nome nenhum e sem ler documento
    perto = escolher.candidatas(con, usuarios["saude"], tipo=TR, objeto="aquisição de café", secretaria="educacao", so_as_mais_perto=True)["candidatas"]
    assert {c["chave_compra"] for c in perto} == set(por) and all("bate_por" not in c and "documentos" in c for c in perto)
    with pytest.raises(escolher.EntradaInvalida):
        escolher.candidatas(con, usuarios["saude"], tipo=TR, objeto="aquisição de café", so_as_mais_perto=True, nomes=["café"])


@pytest.mark.parametrize("unidade, no_cartao", [
    # os 8 nomes que o portal trouxe nos 96 cartões da prova de 23/12/2026: os dois primeiros (27 cartões) não dizem a secretaria
    ("Unidade Única", None), ("Prefeitura Municipal de Contagem", None),
    ("Secretaria Municipal de Saúde", "Secretaria Municipal de Saúde"), ("FUNDO MUNICIPAL DE SAúDE", "Secretaria Municipal de Saúde"),
    ("SECRETARIA MUNICIPAL DE OBRAS E SERVIÇOS URBANOS", "Secretaria Municipal de Obras"),
    ("SEC MUN DE OBRAS E SERVICOS URBANOS", "Secretaria Municipal de Obras"),
    ("AUTARQUIA MUNICIPAL DE TRÂNSITO E TRANSPORTE DE CONTAGEM", "Transcon"),
    ("AUTARQUIA MUNICIPAL DE PARQUES E PRAÇAS CONTAGEM - PARC", "Autarquia Municipal de Parques e Praças de Contagem"),
    # outras grafias do mesmo vazio, e nomes que só começam parecido e dizem a unidade
    (None, None), ("  ", None), ("UNIDADE UNICA", None), ("PREFEITURA MUNICIPAL DE CONTAGEM - MG", None), ("Município de Contagem", None),
    ("Prefeitura Municipal de Contagem - Defesa Civil", "Prefeitura Municipal de Contagem - Defesa Civil"),
    ("Unidade de Pronto Atendimento", "Unidade de Pronto Atendimento")])
def test_o_cartao_diz_quando_o_portal_nao_informa_a_secretaria(con, usuarios, unidade, no_cartao):
    _compra(con, 1, "Aquisição de café", unidade=unidade)
    [c] = escolher.candidatas(con, usuarios["saude"], tipo=TR, objeto="café", secretaria="saude")["candidatas"]
    assert c["secretaria"] == (no_cartao or "Secretaria não informada no portal")


def test_a_republicacao_da_mesma_compra_soma_os_documentos_das_linhas(con, usuarios):
    a, b = (_compra(con, n, "Aquisição de café", tipos=t) for n, t in ((1, (EDITAL,)), (2, (TR,))))
    con.execute("UPDATE compra_publicada_do_orgao SET numero_da_compra = '7', processo = '9'")
    [c] = escolher.candidatas(con, usuarios["saude"], tipo=TR, objeto="café")["candidatas"]
    assert c["linhas_da_mesma_compra"] == [a, b] and c["documentos"] == {EDITAL: 2, TR: 2} and c["comeco"].startswith("COMEÇO termo_de_referencia 2")


def _republicada(con, chave, numero="59", processo="189", **mais):
    campos = {"numero_da_compra": numero, "processo": processo, "registro_preco": 1, **mais}
    con.execute(f"UPDATE compra_publicada_do_orgao SET {', '.join(k + ' = %s' for k in campos)} WHERE chave_origem = %s", (*campos.values(), chave))


def test_a_compra_publicada_duas_vezes_conta_como_uma_e_abre_a_que_tem_o_documento(con, site, usuarios, processo):
    objeto = "Registro de preços para aquisição de café torrado e moído"
    a, b = _compra(con, 1, objeto, tipos=(EDITAL,)), _compra(con, 2, objeto.replace("para aquisição", "paraaquisição") + ".", tipos=(ETP, TR), valor=2.0)
    _republicada(con, a)
    _republicada(con, b, processo="189/2025", ano_da_compra=2025)
    outras = {_compra(con, n, f"Café para a escola número {n}") for n in (3, 4, 5)}
    for tipo, aberta in ((EDITAL, a), (TR, b), (ETP, b)):
        lista = escolher.candidatas(con, usuarios["saude"], tipo=tipo, objeto="café")["candidatas"]
        [c] = [c for c in lista if c["publicacoes"] > 1]
        assert c["chave_compra"] == aberta and set(c["linhas_da_mesma_compra"]) == {a, b} and set(c["documentos"]) == {ETP, TR, EDITAL}
        assert c["comeco"].startswith(f"COMEÇO {tipo}") and len(lista) == 4
    site.juiz(a)      # o modelo escolhe pela primeira publicação da busca, e o cartão é o da que tem o documento da vez
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    assert len(_mostradas(corpo)) == 3 and _marcada(corpo) == [b] and a not in _mostradas(corpo) and len(outras.intersection(_mostradas(corpo))) == 2
    assert corpo.count("Esta compra tem 2 publicações no portal.") == 1 and "R$ 2,00 (estimado)" in corpo
    assert site.enviar(corpo, acao="escolher", escolha=b)["statusCode"] == 303
    for tipo, de_onde in ((TR, b), (EDITAL, a)):   # o redator acha cada documento na publicação que o tem
        assert {p["chave_compra"] for p in escolher.modelo(con, usuarios["saude"], processo, tipo=tipo)["partes"]} == {de_onde}


def test_a_compra_que_e_so_parecida_nao_conta_como_repetida():
    base = {"cnpj_orgao": "1", "processo": "189", "numero_da_compra": "59", "modalidade_nome": "Pregão - Eletrônico", "registro_preco": 1,
            "objeto": "[Portal de Compras Públicas] - Aquisição de seringa hipodérmica 1 ml para insulina, com agulha, para a rede do município, lote 1"}
    igual = lambda **m: escolher.mesma_compra(base, {**base, **m})  # noqa: E731
    assert igual(processo="0189/2025", numero_da_compra="059-Republicação") and igual(objeto=base["objeto"][31:].upper().replace("HIPODÉRMICA 1", "HIPODERMICA1"))
    assert not escolher.mesma_compra({**base, "processo": "189/2025"}, {**base, "processo": "189/2026"})
    for troca in ({"cnpj_orgao": "2"}, {"processo": "190"}, {"numero_da_compra": "60"}, {"modalidade_nome": "Dispensa"}, {"registro_preco": 0},
                  {"processo": None}, {"objeto": base["objeto"].replace("lote 1", "lote 2")}, {"objeto": base["objeto"].replace("insulina", "vacinação")}, {"objeto": None}):
        assert not igual(**troca), troca
    assert not escolher.mesma_compra({**base, "processo": None}, {**base, "processo": None})


def test_a_repetida_nao_ocupa_vaga_na_lista_que_o_modelo_le(con, usuarios):
    """A junção vem antes do corte, na página (20) e na busca do redator (10)."""
    objeto = "Aquisição de café torrado e moído para as escolas"
    chaves = [_compra(con, n, objeto + mais, tipos=(TR,)) for n, mais in ((1, ""), (2, "."), (3, " ;"))]
    for chave in chaves:
        _republicada(con, chave)
    for n, nome in enumerate("abacaxi banana caju damasco figo goiaba jaca kiwi laranja manga nabo oliva pera quiabo rabanete salsa tomate uva vagem".split(), 4):
        _compra(con, n, f"Aquisição de café e {nome}", tipos=(TR,))
    lista = escolher.candidatas(con, usuarios["saude"], tipo=TR, objeto="café")["candidatas"]
    repetidas = [c for c in lista if not set(c["linhas_da_mesma_compra"]).isdisjoint(chaves)]
    assert len(lista) == 20 and [c["publicacoes"] for c in repetidas] == [3] and set(repetidas[0]["linhas_da_mesma_compra"]) == set(chaves)
    do_redator = base_de_leitura.buscar(con, usuarios["saude"], tipo=TR, objeto="café torrado", candidatas_do_juiz=True)["juiz"]["candidatas"]
    assert len(do_redator) == 10 and do_redator[0]["linhas_da_mesma_compra"] == chaves


def test_a_escolha_mostra_o_objeto_inteiro_sem_cpf(con, usuarios, processo, site):
    """A cópia da escolha tem até 400 caracteres, e o CPF cortado ao meio nela não pode aparecer."""
    comeco = "Aquisição de café torrado e moído para " + "as escolas da rede municipal, " * 12
    cpf = "111.444." + "777-35"          # inventado, em pedaços por causa do grep da CI
    objeto = comeco[:392] + f" {cpf} e entrega no FIM DO OBJETO"
    chave = _compra(con, 1, objeto)
    _gravar(con, usuarios["saude"], processo, TR, chave)
    guardado = con.execute("SELECT objeto FROM escolha_da_compra_parecida").fetchone()["objeto"]
    assert len(guardado) == 400 and "111" not in guardado
    lido = escolher.modelo(con, usuarios["saude"], processo, tipo=TR)["escolha"]["objeto"]
    assert lido == objeto.replace(cpf, "[CPF oculto]")
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    assert "FIM DO OBJETO" in corpo and "[CPF oculto]" in corpo and "111.444" not in corpo


# ---------- as três regras da escolha ----------

def _gravar(con, usuario, processo, tipo, chave=None, **mais):
    return escolher.escolher(con, usuario, processo, tipo=tipo, origem="contagem" if chave else "sem_modelo", chave_compra=chave,
                             mostradas=[chave] if chave else [], texto_buscado="café", **mais)


def test_a_escolha_vale_para_a_compra_inteira_e_so_pergunta_quando_falta_o_documento(con, compras, usuarios, processo):
    u = usuarios["saude"]
    modelo = lambda tipo, **k: escolher.modelo(con, u, processo, tipo=tipo, **k)  # noqa: E731
    assert (modelo(ETP)["situacao"], modelo(ETP)["motivo"]) == ("perguntar", "sem_escolha")
    _gravar(con, u, processo, ETP, compras["leite"])                 # sem estudo técnico: ele viu o aviso e seguiu
    r = modelo(ETP)
    assert r["situacao"] == "escolhida" and not r["tem_o_documento"] and r["partes"] == []
    r = modelo(TR)
    assert r["situacao"] == "escolhida" and r["tem_o_documento"] and {p["chave_compra"] for p in r["partes"]} == {compras["leite"]}
    assert r["partes"][0]["texto"].startswith("COMEÇO termo_de_referencia 3") and modelo(TR, com_texto=False)["partes"][0]["texto"] is None
    _gravar(con, u, processo, ETP, compras["obra"])                  # trocou: vale a mais nova, que não tem termo de referência
    assert (modelo(TR)["situacao"], modelo(TR)["motivo"]) == ("perguntar", "falta_o_documento")
    _gravar(con, u, processo, TR, compras["cha"], so_o_documento=True)
    assert modelo(TR)["escolha"]["chave_compra"] == compras["cha"]
    assert modelo(EDITAL)["escolha"]["chave_compra"] == compras["obra"]  # a compra inteira continua a mesma
    assert con.execute("SELECT count(*) AS n FROM escolha_da_compra_parecida").fetchone()["n"] == 3


def test_o_modelo_diz_qual_vale_quando_a_compra_publicou_o_termo_duas_vezes(con, compras, usuarios, processo):
    from contato import partes_no_banco
    from tests.test_partes_no_banco import INTEIRO
    con.execute("INSERT INTO documento_da_compra (chave_compra, sequencial_documento, situacao, lido_em) VALUES (%s, 2, 'nao_citou', '2026-12-24')", (compras["cha"],))
    partes_no_banco.gravar(con, chave_compra=compras["cha"], documentos=[{"sequencial_documento": 2, "versao_da_regra": "4", "partes": [
        {"tipo": TR, "pagina_inicial": 1, "pagina_final": 1, "separacao": "segura", "texto": INTEIRO}]}])
    _gravar(con, usuarios["saude"], processo, ETP, compras["cha"])
    for com_texto in (True, False):
        partes = escolher.modelo(con, usuarios["saude"], processo, tipo=TR, com_texto=com_texto)["partes"]
        assert [(p["sequencial_documento"], p["vale"]) for p in partes] == [(1, False), (2, True)]
    assert [p["vale"] for p in escolher.modelo(con, usuarios["saude"], processo, tipo=EDITAL)["partes"]] == [True]


def test_sem_modelo_vale_para_todos_os_documentos(con, usuarios, processo):
    _gravar(con, usuarios["saude"], processo, ETP)
    assert {escolher.modelo(con, usuarios["saude"], processo, tipo=t)["situacao"] for t in escolher.TIPOS} == {"sem_modelo"}


def test_no_edital_a_escolhida_de_outra_forma_conta_como_sem_o_documento(con, compras, usuarios, processo):
    u = usuarios["saude"]
    _gravar(con, u, processo, TR, compras["cafe"])                   # uma dispensa
    assert escolher.modelo(con, u, processo, tipo=EDITAL)["situacao"] == "escolhida"
    assert escolher.modelo(con, u, processo, tipo=EDITAL, forma="dispensa")["situacao"] == "escolhida"
    assert escolher.modelo(con, u, processo, tipo=EDITAL, forma="licitacao")["motivo"] == "falta_o_documento"
    assert escolher.modelo(con, u, processo, tipo=TR, forma="licitacao")["situacao"] == "escolhida"


def test_a_de_outro_orgao_responde_por_todos_os_documentos(con, usuarios, processo):
    u, chave = usuarios["saude"], "20669834000100-1-000045/2026"
    escolher.escolher(con, u, processo, tipo=ETP, origem="outro_orgao", chave_compra=chave, mostradas=[chave], texto_buscado="café", objeto="x", orgao="y")
    for tipo in escolher.TIPOS:
        r = escolher.modelo(con, u, processo, tipo=tipo)
        assert (r["situacao"], r["tem_o_documento"], r["escolha"]["chave_compra"], r["partes"]) == ("escolhida", True, chave, [])


def test_entrada_errada_e_processo_de_outra_secretaria_sao_recusados(con, compras, usuarios, processo):
    u, c = usuarios["saude"], compras["cha"]
    for mais in ({"origem": "contagem", "chave_compra": c, "mostradas": []}, {"origem": "sem_modelo", "chave_compra": c, "mostradas": [c]},
                 {"origem": "contagem", "chave_compra": "nao-existe", "mostradas": ["nao-existe"]}, {"origem": "x", "mostradas": []},
                 {"origem": "contagem", "chave_compra": c, "mostradas": [c], "sugerida": "outra"},
                 {"origem": "contagem", "chave_compra": c, "mostradas": [c], "linhas": ["outra"]}):
        with pytest.raises(escolher.EntradaInvalida):
            escolher.escolher(con, u, processo, tipo=TR, texto_buscado="café", **mais)
    outra = usuarios["educacao"]
    assert escolher.pedido(con, outra, processo) == {"achou": False}
    with pytest.raises(escolher.EntradaInvalida):
        _gravar(con, outra, processo, TR, c)
    with pytest.raises(escolher.EntradaInvalida):
        escolher.modelo(con, outra, processo, tipo=TR)
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "compras_para_escolher.modelo", {"usuario_id": u, "processo_id": processo, "tipo": TR, "forma": "outra"})
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "compras_para_escolher.candidatas", {"usuario_id": u, "tipo": TR, "objeto": "123 456"})
    assert con.execute("SELECT count(*) AS n FROM escolha_da_compra_parecida").fetchone()["n"] == 0


def test_o_dado_de_teste_leva_a_escolha_junto(con, compras, usuarios):
    from contato import processo_da_compra
    p = processo_da_compra.abrir(con, usuarios["saude"], sistema="edital-com-ia", secretaria="saude", referencia="TESTE-1", titulo="café")["id"]
    _gravar(con, usuarios["saude"], p, TR, compras["cha"])
    assert con.execute("SELECT apagar_dado_de_teste() AS a").fetchone()["a"]["escolha_da_compra_parecida"] == 1


# ---------- a página ----------

def test_a_pagina_mostra_as_3_com_a_do_modelo_selecionada_e_grava_a_escolha(con, compras, site, processo):
    assert f"/compras-parecidas?processo={processo}" in consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"]
    site.juiz(compras["cafe"])
    r = site.abrir(f"processo={processo}&tipo={TR}")
    corpo = r["body"]
    assert r["statusCode"] == 200 and len(_mostradas(corpo)) == 3 and _mostradas(corpo)[0] == compras["cafe"] and _marcada(corpo) == [compras["cafe"]]
    assert "[Portal" not in corpo and "Dispensa" in corpo and "Valor não informado" in corpo and "R$ 1.000,00 (estimado)" in corpo
    assert "Secretaria não informada no portal" in corpo and "Unidade Única" not in corpo and "Escrever sem modelo" in corpo and "Voltar para a lista" in corpo and "COMEÇO termo_de_referencia 1" in corpo
    assert "https://pncp.gov.br/app/editais/x" in corpo and "outros órgãos" not in corpo and "cp-forma" not in corpo
    r = site.enviar(corpo, acao="escolher", escolha=compras["cafe"], seguir_com=_mostradas(corpo)[1])   # o botão da compra aberta ganha da marcada
    assert r["statusCode"] == 303
    linha = dict(con.execute("SELECT * FROM escolha_da_compra_parecida").fetchone())
    assert linha["chave_compra"] == _mostradas(corpo)[1] and linha["sugerida"] == compras["cafe"] and linha["mostradas"] == _mostradas(corpo)
    assert linha["vale_para"] == "compra" and linha["origem"] == "contagem" and linha["texto_buscado"] == "aquisição de café"
    depois = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    assert "Compra escolhida como modelo." in depois and _mostradas(depois) == [] and "Escrever sem modelo" not in depois
    assert len(_mostradas(site.abrir(f"processo={processo}&tipo={TR}&trocar=1")["body"])) == 3


def test_a_da_mesma_secretaria_vem_antes_entre_as_que_completam(con, site, processo):
    outra = _compra(con, 11, "Aquisição de café torrado", unidade="Secretaria Municipal de Educação")
    mesma = _compra(con, 12, "Café em pó para a rede, com entrega", unidade="Secretaria Municipal de Saúde")
    assert _mostradas(site.abrir(f"processo={processo}&tipo={TR}")["body"]) == [mesma, outra]


def test_com_o_papel_da_nuvem_a_da_mesma_secretaria_e_reconhecida_e_vem_antes(con, site, usuarios, processo, request):
    """O dono das tabelas, que os outros testes usam, não passa pela regra de acesso por linha. O papel da nuvem passa."""
    outra = _compra(con, 11, "Aquisição de café torrado", unidade="Secretaria Municipal de Educação")
    mesma = _compra(con, 12, "Café em pó para a rede, com entrega", unidade="Secretaria Municipal de Saúde")
    request.getfixturevalue("como_compras_app")
    assert con.execute("SELECT count(*) AS n FROM secretaria").fetchone()["n"] == 0      # sem dizer quem lê, o cadastro vem vazio
    lista = escolher.candidatas(con, usuarios["saude"], tipo=TR, objeto="aquisição de café", secretaria="saude")["candidatas"]
    assert {c["chave_compra"]: c["mesma_secretaria"] for c in lista} == {outra: False, mesma: True}
    # a de outra secretaria também sai com o nome do cadastro, que o servidor da saúde sozinho não enxerga
    assert {c["chave_compra"]: c["secretaria"] for c in lista}[outra] == next(
        s["nome"] for s in acesso.carregar_cadastro()["secretarias"] if s["slug"] == "educacao")
    assert con.execute("SELECT count(*) AS n FROM secretaria").fetchone()["n"] == 0      # a licença de leitura acaba com a transação
    assert _mostradas(site.abrir(f"processo={processo}&tipo={TR}")["body"]) == [mesma, outra]


def test_o_texto_digitado_chega_ao_redator_e_volta_no_trocar(con, compras, site, usuarios, processo):
    """O pedido novo é o texto que o servidor digitou, e não o título do processo."""
    digitado = "reforma de praça"
    corpo = site.enviar(site.abrir(f"processo={processo}&tipo={TR}")["body"], acao="buscar", texto=digitado)["body"]
    achadas = _mostradas(corpo)
    assert achadas[0] == compras["obra"] and site.enviar(corpo, acao="escolher", escolha=compras["obra"])["statusCode"] == 303
    assert escolher.modelo(con, usuarios["saude"], processo, tipo=EDITAL)["escolha"]["texto_buscado"] == digitado
    trocar = site.abrir(f"processo={processo}&tipo={EDITAL}&trocar=1")["body"]
    assert f"{digitado}</textarea>" in trocar and _mostradas(trocar) == achadas


def test_quando_o_vetor_demora_a_pagina_segue_so_pelas_palavras(compras, site, processo, na_lambda, monkeypatch, capsys):  # noqa: F811
    """A função do vetor recebe o pedido e não responde. A lista sai em até 7 s desde o clique (aqui, o vetor tem 0,3 s) e mostra as compras
    da busca por palavras, sem aviso nenhum."""
    site.juiz(compras["leite"])
    assert vetor_de_sentido.ESPERA_S[vetor_de_sentido.TIPO_PEDIDO] == 17.5 and pagina.PRAZO_DA_BUSCA_S < 7
    monkeypatch.setitem(vetor_de_sentido.ESPERA_S, vetor_de_sentido.TIPO_PEDIDO, 0.3)
    with socket.create_server(("127.0.0.1", 0)) as mudo:
        def conexao(host):
            con = http.client.HTTPConnection(*mudo.getsockname(), timeout=5)
            con.connect()
            return con
        monkeypatch.setattr(nuvem, "_conexoes", {})
        monkeypatch.setattr(nuvem, "_conexao_viva", conexao)
        monkeypatch.setattr(tela, "vetor_do_pedido", VETOR_DE_VERDADE)
        r = site.abrir(f"processo={processo}&tipo={TR}")
    medida = json.loads(re.search(r"compras parecidas: (\{.*\})", capsys.readouterr().out)[1])
    assert r["statusCode"] == 200 and len(_mostradas(r["body"])) == 3
    lista = r["body"].split('<div id="lista">')[1]
    assert "br-message" not in lista and _marcada(lista) == [compras["leite"]]
    assert "TimeoutError" in medida["erro_do_vetor"] and 250 <= medida["ms_do_vetor"] < 1500


def test_a_pagina_abre_na_hora_com_a_mensagem_e_a_lista_vem_depois(compras, site, processo, monkeypatch):
    site.juiz(compras["leite"])
    listar, chamadas = site.fonte.tres_compras, []
    monkeypatch.setattr(site.fonte, "tres_compras", lambda *a, **k: chamadas.append(a) or listar(*a, **k))
    r = site.so_abrir(f"processo={processo}&tipo={TR}")
    assert r["statusCode"] == 200 and chamadas == [] and "data-lista" in r["body"] and _mostradas(r["body"]) == []
    frases = json.loads(html.unescape(re.search(r'data-frases="([^"]*)"', r["body"])[1]))
    assert frases == [list(f) for f in pagina.FRASES_DA_ESPERA] and [f[0] for f in frases] == [0, 5, 10, 15] and "cartoes-por-vir" in r["body"]
    assert frases[0][1] == "Um momento, estamos procurando compras parecidas. Isso pode levar alguns segundos."
    assert pagina.ESPERA_DE_FORA == "Um momento, estamos procurando compras parecidas em outros órgãos."      # as duas esperas começam pela mesma frase inteira
    pedaco = site.enviar(r["body"], acao="buscar", qual=-1, pedaco="1")
    assert pedaco["statusCode"] == 200 and pedaco["body"].startswith('<div id="lista">') and "<html" not in pedaco["body"] and len(chamadas) == 1
    assert _marcada(pedaco["body"]) == [compras["leite"]] and len(_mostradas(pedaco["body"])) == 3
    # "Procurar de novo" e "Trocar" passam pela mesma espera, e o texto que a busca não entende volta como aviso no lugar da lista
    assert "cartoes-por-vir" in site.abrir(f"processo={processo}&tipo={TR}")["body"]
    recusa = site.enviar(r["body"], acao="buscar", pedaco="1", texto="123 456")
    assert recusa["statusCode"] == 200 and "e não só com números" in recusa["body"] and recusa["body"].startswith('<div id="lista">')


def test_o_clique_traz_a_pagina_ja_com_a_lista_num_pedido_so(compras, site, processo, monkeypatch, capsys):
    """Com lista=1, que o tela.js põe no clique, a página é a mesma que sairia em dois pedidos."""
    site.juiz(compras["leite"])
    ordem, vetor, cascata = [], tela.vetor_do_pedido, site.fonte.cascata
    monkeypatch.setattr(tela, "vetor_do_pedido", lambda objeto: ordem.append(f"vetor de {objeto}") or vetor(objeto))
    monkeypatch.setattr(site.fonte, "cascata", lambda usuario: ordem.append("cascata") or cascata(usuario))
    r = site.so_abrir(f"processo={processo}&tipo={TR}&lista=1")
    assert ordem == ["vetor de aquisição de café", "cascata"]            # o vetor sai antes de a cascata ser lida, e a página não espera por ela
    assert r["statusCode"] == 200 and "data-lista" not in r["body"] and _marcada(r["body"]) == [compras["leite"]] and len(_mostradas(r["body"])) == 3
    assert json.loads(re.search(r"compras parecidas: (\{.*\})", capsys.readouterr().out)[1])["no_clique"] is True
    sem_o_relogio = lambda corpo: re.sub(r'data-ui-sessao="\d+"', "", corpo)  # noqa: E731 - os segundos que faltam da sessão mudam entre um pedido e outro
    assert sem_o_relogio(r["body"]) == sem_o_relogio(site.abrir(f"processo={processo}&tipo={TR}")["body"])
    assert "Escrever sem modelo" in r["body"] and site.enviar(r["body"], acao="sem_modelo")["statusCode"] == 303
    escolhida = site.so_abrir(f"processo={processo}&tipo={TR}&lista=1")      # quem já respondeu vê a resposta, sem busca
    assert "segue sem compra de modelo" in escolhida["body"] and _mostradas(escolhida["body"]) == []


@pytest.mark.parametrize("como", ["cai", "demora", "erro_de_codigo", "so_numeros"])
def test_no_clique_a_busca_que_falha_ou_demora_nao_segura_a_pagina(con, compras, site, processo, monkeypatch, capsys, como):
    """A página abre com a espera, como a de sempre, e diz ao tela.js quanto a pessoa já esperou."""
    site.juiz(compras["leite"])
    solta, listar = threading.Event(), site.fonte.tres_compras

    def busca(*a, **k):
        if como == "demora":
            solta.wait(20)
        raise {"cai": tela.FonteIndisponivel("tempo esgotado"), "erro_de_codigo": KeyError("escolha")}.get(como, TimeoutError())
    if como == "so_numeros":
        with db.escrever(con):
            con.execute("UPDATE processo SET titulo = '123 456' WHERE id = %s", (processo,))
    else:
        monkeypatch.setattr(site.fonte, "tres_compras", busca)
    monkeypatch.setattr(pagina, "PRAZO_DO_CLIQUE_S", 0.3 if como == "demora" else 5.0)
    inicio = time.monotonic()
    try:
        r = site.so_abrir(f"processo={processo}&tipo={TR}&lista=1")
    finally:
        levou = time.monotonic() - inicio
        solta.set()
    ja = re.search(r'data-lista data-ja-esperou="([\d.]+)"', r["body"])
    assert r["statusCode"] == 200 and levou < 2 and ja and float(ja[1]) >= (0.3 if como == "demora" else 0) and _mostradas(r["body"]) == []
    assert "compras parecidas no clique:" in capsys.readouterr().err and "br-message danger" not in r["body"] and "Escrever sem modelo" in r["body"]
    monkeypatch.setattr(site.fonte, "tres_compras", listar)
    pedaco = site.enviar(r["body"], acao="buscar", qual=-1, pedaco="1")["body"]      # o pedido que o tela.js faz a seguir
    assert "e não só com números" in pedaco if como == "so_numeros" else _marcada(pedaco) == [compras["leite"]]


def test_a_pagina_da_compra_leva_a_espera_para_o_clique_e_o_endereco_comum(site, processo):
    corpo = consultar(site.fonte, "/compra", f"processo={processo}", site.sessao)["body"]
    molde = re.search(r'<template id="molde-compras-parecidas">(.*?)</template>', corpo, re.S)[1]
    assert "<h1>Compras parecidas</h1>" in molde and pagina.CARREGANDO in molde and corpo.count("<template") == 1
    assert f'/compras-parecidas?processo={processo}&amp;de=compra"' in corpo and "lista=1" not in corpo      # sem JavaScript, ou em outra aba, a página abre com a espera
    outra = site.entrar("educacao")
    assert consultar(outra.fonte, "/compra", f"processo={processo}", outra.sessao)["statusCode"] == 404      # a compra de outra secretaria responde como a que não existe


def test_o_modelo_que_demora_nao_segura_a_pagina_alem_do_prazo(compras, site, processo, monkeypatch):
    solta = threading.Event()
    monkeypatch.setattr(tela, "julgar_candidatas", lambda objeto, candidatas: solta.wait(20) and {"escolha": None})
    monkeypatch.setattr(pagina, "PRAZO_DA_BUSCA_S", 0.0)
    monkeypatch.setattr(pagina, "PRAZO_MINIMO_DO_MODELO_S", 0.2)
    try:
        corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
        assert not solta.is_set() and "Não conseguimos" not in corpo and len(_mostradas(corpo)) == 3
    finally:
        solta.set()


def test_quando_a_busca_cai_a_pagina_nao_pede_para_tentar_de_novo(compras, site, processo, monkeypatch):
    """A função do banco não responde. O tela.js recebe 503 e deixa a lista que estava. Sem JavaScript, volta o botão da busca."""
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    vetores = []
    monkeypatch.setattr(tela, "vetor_do_pedido", lambda objeto: vetores.append(objeto) or (None, {}))
    # o último pedido da página sai só pelas palavras, sem chamar o vetor
    assert len(_mostradas(site.enviar(corpo, acao="buscar", texto="café", refaz="1", so_palavras="1")["body"])) == 3 and vetores == []

    def caiu(*a, **k):
        raise tela.FonteIndisponivel("compras_para_escolher.candidatas: tempo esgotado")
    monkeypatch.setattr(site.fonte, "tres_compras", caiu)
    assert site.enviar(corpo, acao="buscar", texto="café", refaz="1")["statusCode"] == 503
    sem_script = site.enviar(corpo, acao="buscar", texto="café")
    assert sem_script["statusCode"] == 200 and "data-lista" in sem_script["body"] and "br-message danger" not in sem_script["body"]
    assert "Tela indisponível" not in sem_script["body"] and 'maxlength' in sem_script["body"]


def test_nada_na_pagina_pede_para_tentar_de_novo():
    """Ramon, 23/12/2026: "Um aviso de tente novamente é inaceitável"."""
    from pathlib import Path
    script = (Path(tela.__file__).parent / "tela_estatica" / "tela.js").read_text(encoding="utf-8")
    assert "Tente de novo em alguns minutos" not in Path(tela.__file__).read_text(encoding="utf-8")
    for texto in (script, Path(pagina.__file__).read_text(encoding="utf-8").split('"""', 2)[2]):
        assert not re.search(r"não respondeu|tent(e|ar) de novo|saiu incompleta|não conseguimos", texto, re.I)


def test_modelo_fora_do_ar_mostra_as_da_busca_sem_selecionar(compras, site, processo):
    site.juiz("falha")
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    assert len(_mostradas(corpo)) == 3 and _marcada(corpo) == [] and "br-message" not in corpo
    assert "Não encontramos compras parecidas em Contagem" not in corpo


def test_sem_parecida_avisa_espera_e_traz_3_de_outros_orgaos_de_uma_busca_so(con, compras, site, processo):
    site.ligar_a_busca_de_fora()
    corpo = site.abrir(f"processo={processo}&tipo={EDITAL}")["body"]
    assert "Não encontramos compras parecidas em Contagem." in corpo and pagina.ESPERA_DE_FORA in corpo and 'data-de-fora="ja"' in corpo
    # o lugar dos 3 cartões já vai na página, vazio e escondido de quem não tem o tela.js, e nada dele vai no formulário
    vazios = re.search(r'<div class="lugar-dos-cartoes" hidden>(.*?)</form>', corpo, re.S)[1]
    assert vazios.count('<li class="vazia">') == 3 and " name=" not in vazios and vazios.count("<button") == 1      # só o botão da busca, que já existia
    assert " ".join(re.sub(r"<[^>]+>|&nbsp;", " ", vazios).split()) == pagina.ESPERA_DE_FORA + " Procurar em outros órgãos"      # o que só guarda lugar não tem texto na página
    assert [s for s, _ in pagina.FRASES_DA_ESPERA_DE_FORA] == [s for s, _ in pagina.FRASES_DA_ESPERA] == [0, 5, 10, 15]
    assert all(html.escape(f) in corpo for _, f in pagina.FRASES_DA_ESPERA_DE_FORA)
    assert not any(ruim in f.lower() for _, f in pagina.FRASES_DA_ESPERA_DE_FORA for ruim in ("erro", "falh", "de novo", "tente", "novamente"))
    assert "As mais próximas em Contagem" in corpo and _marcada(corpo) == [] and site.pedidos == []   # a página não espera a busca de fora
    r = site.enviar(corpo, acao="de_fora", pedaco="1")
    assert site.pedidos == [("funcao-de-fora", {"op": "edital_de_fora.sugerir", "objeto": "aquisição de café", "documento": EDITAL, "prefeitura": "contagem"})]
    pedaco = r["body"]
    assert site.adiantados == [("funcao-de-fora", {"op": pagina.OP_ADIANTAR, "chaves": _mostradas(pedaco), "reserva": [], "documento": EDITAL,
                                                   "objetos": {k: f"Aquisição de café de fora {n}" for n, k in enumerate(_mostradas(pedaco), 1)}, "iguais": [],
                                                   "com_a_forma": _mostradas(pedaco)})]
    assert pedaco.startswith('<section id="de-fora"') and len(_mostradas(pedaco)) == 3 and _marcada(pedaco) == []      # a de fora espera se saber dos documentos
    assert "MUNICIPIO DE ITUIUTABA - Ituiutaba - MG" in pedaco and "Pregão eletrônico, registro de preços" in pedaco
    assert "https://pncp.gov.br/app/editais/20669834000100/2026/41" in pedaco
    assert "<html" in site.enviar(corpo, acao="de_fora")["body"]                                      # sem JavaScript volta a página inteira
    assert site.enviar(pedaco, acao="escolher", escolha=_mostradas(pedaco)[1])["statusCode"] == 303
    linha = dict(con.execute("SELECT * FROM escolha_da_compra_parecida").fetchone())
    assert (linha["origem"], linha["vale_para"], linha["orgao"]) == ("outro_orgao", "compra", "MUNICIPIO DE ITUIUTABA")


def test_o_aviso_das_mais_proximas_so_sai_com_compra_parecida(compras, site, processo, monkeypatch):
    """Decisões 179 e 191: "parecida" traz o aviso que aponta para as de baixo, com ela na frente e nenhuma selecionada. "Nenhuma" não traz."""
    monkeypatch.setattr(tela, "julgar_candidatas", lambda objeto, candidatas: {"escolha": None, "parecida": compras["leite"], "custo_usd": 0.0002})
    corpo = site.abrir(f"processo={processo}&tipo={EDITAL}")["body"]
    aviso = " ".join(re.sub(r"<[^>]+>", " ", corpo).split())
    assert "Não encontramos uma compra igual em Contagem. As mais próximas estão abaixo." in aviso
    assert _mostradas(corpo)[0] == compras["leite"] and _marcada(corpo) == [] and "Não encontramos compras parecidas em Contagem" not in corpo
    site.juiz(None)
    corpo = site.abrir(f"processo={processo}&tipo={EDITAL}")["body"]
    assert "Não encontramos compras parecidas em Contagem." in corpo and "uma compra igual" not in corpo and "estão abaixo" not in corpo


def _cartoes(corpo):
    """O que cada cartão mostra: (chave, está à vista, as etiquetas à vista)."""
    return [(re.search(r'name="escolha" value="([^"]+)"', c)[1], not re.match(r'[^>]*\shidden>', c),
             [e for escondida, e in re.findall(r'<span class="br-tag sit \w+"[^>]*?( hidden)?>.*?<span>(.*?)</span></span>', c, re.S) if not escondida])
            for c in corpo.split('<li class="compra"')[1:]]


def test_as_frases_da_relacao_nao_tem_sigla_nem_jeito_de_erro():
    assert [e[2] for e in pagina.DA_RELACAO.values()] == ["Mesma coisa que o pedido", "Parecida com o pedido", "Sem relação com o pedido"]
    assert set(pagina.DA_RELACAO) == {juiz.IGUAL, juiz.PARECIDA, juiz.NENHUMA}


def _de_fora(*compras, **resultado):
    base = DE_FORA["resultado"]["compras"][0]
    return [{**base, "chave": f"20669834000100-1-00005{n}/2026", "relacao": relacao, "escolhida_pelo_juiz": False, **({} if tem is None else {"tem_o_documento": tem}), **mais}
            for n, relacao, tem, mais in compras]


def test_o_cartao_de_fora_diz_a_relacao_e_se_tem_o_documento(compras, site, processo):
    """Decisão 203 (23/12/2026, "Decisão 203, sim."): o aviso fica no cartão, e a compra continua podendo ser escolhida."""
    site.ligar_a_busca_de_fora()
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    achadas = _de_fora((1, "igual", True, {"escolhida_pelo_juiz": True}), (2, "parecida", None, {"forma": None}), (3, "nenhuma", False, {}))
    site.resposta = {"ok": True, "resultado": {"situacao": "encontradas", "compras": achadas, "reserva": _de_fora((4, "parecida", None, {}))}}
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    a, b, c, d = [x["chave"] for x in achadas] + ["20669834000100-1-000054/2026"]
    assert _cartoes(pedaco) == [(a, True, ["Mesma coisa que o pedido", "Com termo de referência que serve de modelo"]),
                                (b, True, ["Parecida com o pedido"]),                                          # ainda não se sabe: sem o tela.js, não se diz nada
                                (c, True, ["Sem relação com o pedido", "Sem termo de referência que sirva de modelo"]),
                                (d, False, ["Parecida com o pedido"])] and _marcada(pedaco) == []              # a de reserva sai escondida
    assert pedaco.count("Vendo se tem termo de referência") == 4 and [x for x in re.findall(r'data-tem="(\w*)"', pedaco)] == ["sim", "", "nao", ""]
    # só se baixa o que ainda pode ter o documento, e a de reserva vai separada
    objeto = DE_FORA["resultado"]["compras"][0]["objeto"]      # vai junto, para barrar o arquivo de outra compra publicado por engano
    assert site.adiantados == [("funcao-de-fora", {"op": pagina.OP_ADIANTAR, "chaves": [a, b], "reserva": [d], "documento": TR, "objetos": dict.fromkeys((a, b, d), objeto),
                                                   "iguais": [a], "com_a_forma": [a, d]})]      # a b só aparece pelo contrato, e a forma dela quem diz é o edital
    assert site.enviar(pedaco, acao="escolher", escolha=c)["statusCode"] == 303


def test_a_pagina_pergunta_quais_compras_de_fora_tem_o_documento(con, compras, site, processo):
    """O tela.js repete esta pergunta enquanto o sistema abre os documentos. Ela vem com a lista assinada e não passa pelo banco."""
    site.ligar_a_busca_de_fora()
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    achadas, reserva = _de_fora((1, "igual", None, {}), (2, "igual", None, {"forma": None})), _de_fora((3, "igual", None, {}))
    site.resposta = {"ok": True, "resultado": {"situacao": "encontradas", "compras": achadas, "reserva": reserva}}
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    a, b, c = (x["chave"] for x in achadas + reserva)
    assert "data-conferir hidden" in pedaco

    def pergunta(tem, vez="0", falharam=(), **mais):
        site.pedidos.clear()
        site.adiantados.clear()
        site.resposta = tem if isinstance(tem, Exception) else {"ok": True, "resultado": {"tem": tem, "falharam": list(falharam)}}
        r = site.enviar(pedaco, acao="conferir", vez=vez, **mais)
        return r["statusCode"], json.loads(r["body"]), r["headers"]["content-type"]
    com_banco, site.fonte = site.fonte, tela.Fonte(lambda *a, **k: pytest.fail("a pergunta não vai ao banco"))
    assert pergunta({b: True, "outra": True}) == (200, {b: True}, "application/json")
    assert site.pedidos == [("funcao-de-fora", {"op": pagina.OP_CONFERIDAS, "chaves": [a, b, c], "documento": TR, "com_a_forma": [a, c],
                                                 "cartoes": [[a, "igual"], [b, "igual"]]})] and site.adiantados == []
    # a de vez ímpar manda preparar de novo, enquanto falta saber de alguma: a preparação de outra pessoa podia estar na frente
    de_novo = [("funcao-de-fora", {"op": pagina.OP_ADIANTAR, "chaves": [a, b], "reserva": [c], "documento": TR,
                                   "objetos": dict.fromkeys((a, b, c), DE_FORA["resultado"]["compras"][0]["objeto"]), "iguais": [a, b], "com_a_forma": [a, c]})]
    assert pergunta({b: True}, "3")[1] == {b: True} and site.adiantados == de_novo
    assert pergunta({b: True}, "2")[1] == {b: True} and site.adiantados == []
    assert pergunta({a: False, b: False}, "7")[0] == 200 and site.adiantados == de_novo             # nenhuma das que estão à vista tem, e falta a de reserva
    for tem in ({a: False, b: True}, {a: True, b: True, c: True}, {a: False, b: False, c: False}):  # uma das que estão à vista tem, ou nada mais falta saber
        assert pergunta(tem, "3")[1] == tem and site.adiantados == []
    # a que não abriu vai como null, e não faz a página pedir o preparo de novo
    assert pergunta({b: True, c: False}, "3", falharam=[a, "outra"])[1] == {a: None, b: True, c: False} and site.adiantados == []
    assert pergunta(nuvem.NuvemErro("tempo"))[:2] == (200, {})                                     # falhou: é como ainda não saber
    assert pergunta({}, "x")[0] == 200 and site.adiantados == []
    assert pergunta({}, lista="abc.def")[:2] == (400, {}) and site.pedidos == []
    site.fonte = com_banco
    # o selo da pergunta não serve para escolher, e o da escolha não serve para perguntar
    assert site.enviar(pedaco, acao="conferir", token="x")["statusCode"] == 403
    selo = re.search(r'name="lista" value="([^"]+)"', pedaco.split("data-conferir")[1])[1]
    assert site.enviar(corpo, acao="escolher", lista=selo, escolha=a)["statusCode"] == 400
    da_escolha = re.search(r'name="lista" value="([^"]+)"', pedaco)[1]
    assert pergunta({}, lista=da_escolha)[0] == 400
    outra = pagina.selar(SEGREDO, {"u": 999, "t": TR, "k": [[a, "café", 1, "igual"]], "r": []})
    assert pergunta({}, lista=outra)[0] == 400 and con.execute("SELECT count(*) AS n FROM escolha_da_compra_parecida").fetchone()["n"] == 0


def test_a_conferencia_traz_a_escolha_assim_que_ela_esta_decidida(compras, site, processo):
    """26/12/2026: a página seleciona sem esperar a reserva. No meio de uma publicação a função pode ser a de antes, que recusa os cartões, e aí a pergunta vai sem eles."""
    site.ligar_a_busca_de_fora()
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    achadas, reserva = _de_fora((1, "igual", None, {}), (2, "parecida", None, {}), (3, "nenhuma", None, {})), _de_fora((4, "igual", None, {}))
    a, b, c, d = (x["chave"] for x in achadas + reserva)
    site.resposta = {"ok": True, "resultado": {"situacao": "encontradas", "compras": achadas, "reserva": reserva}}
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    pergunta = lambda: json.loads(site.enviar(pedaco, acao="conferir", vez="0")["body"])  # noqa: E731
    for documentos, escolha in (({}, {"decidida": False, "chave": None}), ({a: True}, {"decidida": True, "chave": a}), ({a: False, c: True}, {"decidida": False, "chave": None}),
                                ({a: False, b: True}, {"decidida": True, "chave": b}), ({a: False, b: False, c: True}, {"decidida": True, "chave": None})):
        site.documentos = documentos
        assert pergunta() == {**documentos, "escolha": escolha}
    chamadas = []

    def a_de_antes(funcao, evento, leitura_s):
        chamadas.append(set(evento))
        return {"ok": False, "erro": "EntradaInvalida"} if "cartoes" in evento else {"ok": True, "resultado": {"tem": {a: True}, "falharam": []}}
    linhas = pagina._para_conferir([{"chave_compra": k, "relacao": r} for k, r in ((a, "igual"), (b, None))])
    assert pagina.conferidas("f", linhas, TR, None, a_de_antes, na_tela=linhas) == ({a: True}, None) and ["cartoes" in x for x in chamadas] == [True, False]
    sem = pagina._para_conferir([{"chave_compra": a}])                                             # o modelo não disse a relação de nenhuma: não há o que escolher
    assert pagina.conferidas("f", sem, TR, None, a_de_antes, na_tela=sem) == ({a: True}, None) and "cartoes" not in chamadas[-1] and len(chamadas) == 3


def test_so_a_da_mesma_coisa_ou_parecida_diz_que_o_documento_serve_de_modelo():
    for relacao, frase in (("igual", "Com termo de referência que serve de modelo"), ("parecida", "Com termo de referência que serve de modelo"), ("nenhuma", "Com termo de referência"),
                           (None, "Com termo de referência")):
        etiqueta = re.search(r'data-quando="sim">.*?<span>([^<]+)</span>', pagina._etiquetas({"chave_compra": "k", "documentos": None, "relacao": relacao, "tem_o_documento": True}, TR))
        assert etiqueta[1] == frase


def _etiquetas_de_contagem(corpo):
    """{chave: (relação à vista no cartão, a do atributo)} das compras de Contagem."""
    saida = {}
    for cartao in re.findall(r'<li class="compra".*?</li>', corpo, re.S):
        if "data-lugar-da-relacao" in cartao:
            a_vista = [qual for qual, escondida in re.findall(r'data-qual="(\w+)"( hidden)?', cartao) if not escondida]
            saida[re.search(r'name="escolha" value="([^"]+)"', cartao)[1]] = (a_vista, (re.search(r'data-relacao="(\w+)"', cartao.split(">")[0]) or [None, None])[1])
    return saida


def test_a_etiqueta_de_contagem_diz_a_relacao_sem_se_contradizer_com_o_aviso(compras, site, processo):
    """26/12/2026: cada uma das 3 de Contagem diz se é a mesma coisa que o pedido, parecida ou sem relação. O que a busca já disse vem com o cartão, e das outras o tela.js pergunta."""
    pergunta = lambda corpo, **mais: site.enviar(corpo, acao="relacoes", **mais)  # noqa: E731
    leite, consulta = compras["leite"], f"processo={processo}&tipo={TR}"
    site.juiz(leite)
    corpo = site.abrir(consulta)["body"]
    outras = [k for k in _mostradas(corpo) if k != leite]
    assert _etiquetas_de_contagem(corpo) == {leite: (["igual"], "igual"), **{k: ([], None) for k in outras}} and len(outras) == 2
    site.relacoes = {outras[0]: "parecida", outras[1]: "nenhuma"}
    com_banco, site.fonte = site.fonte, tela.Fonte(lambda op, *a, **k: {"respostas": {}} if op == "respostas_guardadas.ler" else pytest.fail(f"{op} não vai ao banco"))
    r = pergunta(corpo)
    assert (r["statusCode"], json.loads(r["body"]), r["headers"]["content-type"]) == (200, site.relacoes, "application/json")
    objeto, perguntadas = site.perguntadas[-1]      # as de antes são as que a própria lista fez
    assert objeto == "aquisição de café" and [c["chave"] for c in perguntadas] == outras and all(c["objeto"].startswith("Aquisição de") or "café" in c["objeto"] for c in perguntadas)
    site.relacoes = None                                                                           # o modelo caiu: o cartão fica como está
    assert (pergunta(corpo)["statusCode"], pergunta(corpo)["body"]) == (200, "{}")
    assert pergunta(corpo, lista="abc.def")["statusCode"] == 400
    outro = pagina.selar(SEGREDO, {"u": 999, "x": "café", "q": [[leite, "café"]], "m": "escolheu"})
    assert pergunta(corpo, lista=outro)["statusCode"] == 400
    da_escolha = re.search(r'name="lista" value="([^"]+)"', corpo)[1]
    assert pergunta(corpo, lista=da_escolha)["statusCode"] == 400
    site.fonte = com_banco
    assert pergunta(corpo, token="x")["statusCode"] == 403
    # a só parecida vem primeiro, e a que o modelo chama depois de igual sai como parecida: o alto da página diz que não há uma igual
    site.juiz(None, parecida=leite)
    corpo = site.abrir(consulta)["body"]
    assert "Não encontramos uma compra igual em Contagem." in corpo and _etiquetas_de_contagem(corpo)[leite] == (["parecida"], "parecida")
    site.relacoes = {outras[0]: "igual", outras[1]: "nenhuma"}
    assert json.loads(pergunta(corpo)["body"]) == {outras[0]: "parecida", outras[1]: "nenhuma"}
    # o modelo recusou todas: o alto da página já diz isso, e nenhuma aparece (27/12/2026). Nada a perguntar
    site.juiz(None)
    site.relacoes = dict.fromkeys(compras.values(), "nenhuma")
    corpo = site.abrir(consulta)["body"]
    assert "Não encontramos compras parecidas em Contagem." in corpo and _etiquetas_de_contagem(corpo) == {} and "com o pedido" not in corpo
    assert '<li class="compra"' not in corpo and "data-relacoes" not in corpo
    site.relacoes = None
    # com o modelo fora do ar na busca, pergunta-se das 3
    site.juiz("falha")
    corpo = site.abrir(consulta)["body"]
    site.perguntadas.clear()
    assert list(_etiquetas_de_contagem(corpo).values()) == [([], None)] * 3
    pergunta(corpo)
    assert [c["chave"] for c in site.perguntadas[0][1]] == _mostradas(corpo)


def test_a_compra_de_contagem_que_tem_o_documento_da_vez_diz_isso_no_cartao(compras, site, processo):
    com = lambda tipo: {re.search(r'name="escolha" value="([^"]+)"', c)[1] for c in re.findall(r'<li class="compra".*?</li>', site.abrir(f"processo={processo}&tipo={tipo}")["body"], re.S)  # noqa: E731
                        if "data-com-documento" in c.split(">")[0]}
    site.juiz(compras["obra"])
    assert compras["obra"] in com(ETP) and compras["obra"] not in com(TR) and com(TR)


@pytest.mark.parametrize("achou", ["nenhuma_compra", "as_mais_proximas"])
@pytest.mark.parametrize("escolheu_no", [ETP, TR])
def test_seguir_sem_modelo_ao_lado_da_frase_vale_so_para_o_documento_que_faltava(con, compras, site, usuarios, processo, achou, escolheu_no):
    """A escolhida não tem o documento, e fora também não há uma que sirva. O botão da frase não pode desfazer a escolha dos outros documentos. Com a escolha feita já neste documento,
    a página é a da escolha feita, que não tem o botão do rodapé."""
    escolher.escolher(con, usuarios["saude"], processo, tipo=escolheu_no, origem="contagem", chave_compra=compras["obra"], mostradas=[compras["obra"]], texto_buscado="café")
    site.ligar_a_busca_de_fora()
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    assert ("Compra escolhida como modelo." in corpo) is (escolheu_no == TR)
    site.resposta = {"ok": True, "resultado": {"situacao": "nenhuma", "compras": [], "recusadas_pelo_juiz": _de_fora((1, "nenhuma", None, {})) if "proximas" in achou else []}}
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    assert all(html.escape(frase) in pedaco for frase in (pagina.NADA_SERVE_NENHUMA, pagina.SO_CONTAGEM_SERVE)) and pedaco.count('form="fora-sem-modelo"') == 1
    assert site.enviar(pedaco, acao="sem_modelo")["statusCode"] == 303
    tr, etp = (escolher.modelo(con, usuarios["saude"], processo, tipo=tipo, com_texto=False) for tipo in (TR, ETP))
    assert (tr["situacao"], etp["situacao"], etp["escolha"]["chave_compra"]) == ("sem_modelo", "escolhida", compras["obra"])


@pytest.mark.parametrize(("relacao", "falta_a_reserva"), [("igual", False), ("parecida", True)])
def test_so_a_da_mesma_coisa_que_tem_o_documento_dispensa_as_de_reserva(compras, site, processo, relacao, falta_a_reserva):
    """O pedido 3 da medida de 25/12/2026, à tarde: um cartão de outra coisa tinha edital, e a compra certa ficou na reserva sem ser aberta."""
    site.ligar_a_busca_de_fora()
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    achadas, reserva = _de_fora((1, relacao, None, {}), (2, "parecida", None, {}), (3, "parecida", None, {})), _de_fora((4, "parecida", None, {}))
    site.resposta = {"ok": True, "resultado": {"situacao": "encontradas", "compras": achadas, "reserva": reserva}}
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    a, b, c, d = (x["chave"] for x in achadas + reserva)
    assert site.adiantados[0][1]["iguais"] == ([a] if relacao == "igual" else [])
    site.adiantados.clear()
    site.resposta = {"ok": True, "resultado": {"tem": {a: True, b: False, c: False}, "falharam": []}}
    site.enviar(pedaco, acao="conferir", vez="1")
    assert bool(site.adiantados) is falta_a_reserva


def test_a_lista_cheia_de_objetos_compridos_cabe_no_formulario(con, compras, site, processo):
    """A lista assinada volta com até 15 compras, e o pedido grande demais é recusado como se não tivesse a sessão. No limite de antes, de 4.096 letras, a escolha
    de quem escreveu um pedido comprido e recebeu objetos compridos não passava."""
    import random
    r, letras = random.Random(7), "abcdefghijklmnopqrstuvwxyzçãéíõúâ"
    comprido = lambda: " ".join("".join(r.choice(letras) for _ in range(9)) for _ in range(60))  # noqa: E731
    site.ligar_a_busca_de_fora()
    dez = _de_fora(*((n, "igual", None, {"chave": f"20669834000100-1-{n:06d}/2026", "objeto": comprido(), "orgao": comprido()}) for n in range(1, 16)))
    site.resposta = {"ok": True, "resultado": {"situacao": "encontradas", "compras": dez[:3], "reserva": dez[3:]}}
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1", texto=comprido()[:500])["body"]
    assert len(_mostradas(pedaco)) == 15 and 4096 < max(map(len, re.findall(r'name="lista" value="([^"]+)"', pedaco))) < 0.9 * tela.TAMANHO_DA_LISTA_DAS_COMPRAS
    site.documentos = {}
    assert site.enviar(pedaco, acao="conferir", vez="0")["statusCode"] == 200
    assert site.enviar(pedaco, acao="escolher", escolha=dez[9]["chave"], vistas=" ".join([dez[9]["chave"], "inventada", dez[0]["chave"]]))["statusCode"] == 303
    linha = con.execute("SELECT chave_compra, mostradas FROM escolha_da_compra_parecida").fetchone()
    assert linha["chave_compra"] == dez[9]["chave"] and linha["mostradas"] == [dez[9]["chave"], dez[0]["chave"]]      # só as que a pessoa viu, e só da lista assinada


def test_a_escolha_de_fora_guarda_o_que_a_pessoa_viu_e_a_que_a_pagina_selecionou(con, compras, site, processo):
    """A de reserva só aparece quando a pessoa a põe na lista, e aí o tela.js escreve no campo `vistas` as que ficaram à vista. No `sozinha` ele escreve a que a página
    selecionou depois de conferir os documentos."""
    site.ligar_a_busca_de_fora()
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    achadas = _de_fora((1, "igual", None, {"escolhida_pelo_juiz": True}), (2, "igual", None, {}), (3, "parecida", None, {}))
    reserva = _de_fora((4, "igual", None, {}), (5, "igual", None, {}))
    site.resposta = {"ok": True, "resultado": {"situacao": "encontradas", "compras": achadas, "reserva": reserva}}
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    a, b, c, d, e = (x["chave"] for x in achadas + reserva)

    def gravou(**campos):
        assert site.enviar(pedaco, acao="escolher", **campos)["statusCode"] == 303
        linha = con.execute("SELECT chave_compra, mostradas, sugerida FROM escolha_da_compra_parecida ORDER BY id DESC LIMIT 1").fetchone()
        return linha["chave_compra"], linha["mostradas"], linha["sugerida"]
    assert _marcada(pedaco) == [] and gravou(escolha=b, sozinha=b) == (b, [a, b, c], b)      # quem confia segue com um clique, e já com o documento
    assert gravou(escolha=a, sozinha=b, clicou="1") == (a, [a, b, c], b)
    assert gravou(seguir_com=d, vistas=f"{a} {b} {d}") == (d, [a, b, d], None)
    assert gravou(escolha=c, clicou="1", vistas="inventada", sozinha="inventada") == (c, [a, b, c], None)


def test_o_clique_na_que_a_pagina_selecionou_e_escolha_mesmo_na_pagina_velha(con, compras, site, usuarios, processo):
    """A conferência de 25/12/2026: com o processo aberto em duas abas, a escolha da primeira valia, e o clique na sugerida da segunda se perdia."""
    site.ligar_a_busca_de_fora()
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    a, b, _ = _mostradas(pedaco)
    assert _marcada(pedaco) == [] and site.enviar(pedaco, acao="escolher", escolha=b, clicou="1")["statusCode"] == 303       # a primeira aba
    agora = lambda: con.execute("SELECT chave_compra FROM escolha_da_compra_parecida ORDER BY id DESC LIMIT 1").fetchone()["chave_compra"]  # noqa: E731
    assert site.enviar(pedaco, acao="escolher", escolha=a, sozinha=a)["statusCode"] == 303 and agora() == b      # na segunda, sem mexer: vale a que está gravada
    assert site.enviar(pedaco, acao="escolher", escolha=a, sozinha=a, clicou="1")["statusCode"] == 303 and agora() == a      # e com o clique nela, vale o clique
    assert site.enviar(pedaco, acao="escolher", escolha=b)["statusCode"] == 303 and agora() == b                 # sem o tela.js nada vem selecionado, e a marcada é da pessoa


@pytest.fixture
def com_os_nomes(site, monkeypatch):
    """O modelo que diz os nomes da coisa, com a resposta na mão do teste."""
    import threading
    site.ligar_a_busca_de_fora()
    site.perguntas, site.solta = [], threading.Event()
    site.solta.set()

    def nomes_da_coisa(objeto, chave, chamada=None):
        site.perguntas.append(objeto)
        assert site.solta.wait(5)
        return {"nomes": ["café em pó", "café torrado"], "comum": "gêneros alimentícios", "custo_usd": 0.00004}
    monkeypatch.setattr(juiz, "nomes_da_coisa", nomes_da_coisa)
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave-falsa")
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/contato/teste/chave")
    yield site
    site.solta.set()


OS_NOMES = {"nomes": ["café em pó", "café torrado"], "comum": "gêneros alimentícios"}


def _espera_as(site, quantas):
    import time
    ate = time.monotonic() + 5
    while len(site.perguntas) < quantas and time.monotonic() < ate:
        time.sleep(0.01)
    time.sleep(0.05)
    return len(site.perguntas) == quantas


@pytest.mark.parametrize("caminho", ["no_clique", "na_pagina"])
def test_os_nomes_da_coisa_sao_pedidos_junto_da_busca_de_contagem(compras, com_os_nomes, processo, monkeypatch, capsys, caminho):
    """25/12/2026: a pergunta dos nomes somava 1 segundo à busca de fora, e de 31 a 43 em cada 100 passariam de 3 segundos (Decisão 238)."""
    site = com_os_nomes
    listar = site.fonte.tres_compras
    monkeypatch.setattr(site.fonte, "tres_compras", lambda *a, **k: _espera_as(site, juiz.VOTOS_DOS_NOMES) and listar(*a, **k))      # a busca de Contagem demora mais que eles
    endereco = f"processo={processo}&tipo={TR}"
    corpo = (site.so_abrir(endereco + "&lista=1") if caminho == "no_clique" else site.abrir(endereco))["body"]
    assert _escondidos(corpo, "de_fora")["nomes"] and "custo_dos_nomes_usd" in capsys.readouterr().out
    site.enviar(corpo, acao="de_fora", pedaco="1")
    sem_nomes = {"op": "edital_de_fora.sugerir", "objeto": "aquisição de café", "documento": TR, "prefeitura": "contagem"}
    assert site.pedidos[-1][1] == {**sem_nomes, **OS_NOMES, "nomes_do_modelo": True} and len(site.perguntas) == juiz.VOTOS_DOS_NOMES
    # o campo trocado à mão, e os nomes que o modelo disse para outro pedido, não guiam a busca que os colegas recebem guardada
    cadeira = json.loads(tratar(site.fonte, "/compras-parecidas", "POST", {**_escondidos(corpo, "de_fora"), "acao": "nomes", "texto": "cadeira gamer"}, site.sessao)["body"])["nomes"]
    for trocado in ("cadeira gamer||cadeira", cadeira, _escondidos(corpo, "de_fora")["nomes"] + "x"):
        site.enviar(corpo, acao="de_fora", pedaco="1", nomes=trocado)
        assert trocado and site.pedidos[-1][1] == sem_nomes


def test_a_pagina_nao_espera_os_nomes_que_nao_chegaram(compras, com_os_nomes, processo):
    com_os_nomes.solta.clear()
    corpo = com_os_nomes.abrir(f"processo={processo}&tipo={TR}")["body"]
    assert 'name="nomes" value=""' in corpo
    com_os_nomes.enviar(corpo, acao="de_fora", pedaco="1")
    assert "nomes" not in com_os_nomes.pedidos[-1][1]                              # aí quem pergunta é a função dos outros órgãos


def test_a_pagina_sem_busca_pede_os_nomes_antes_do_clique(compras, com_os_nomes, usuarios, con, processo):
    """No Trocar e na página da escolha não há busca de Contagem. O tela.js pede os nomes assim que elas abrem."""
    site = com_os_nomes
    escolher.escolher(con, usuarios["saude"], processo, tipo=TR, origem="contagem", chave_compra=compras["obra"], mostradas=[compras["obra"]], texto_buscado="café 529.982." + "247-25")
    feita = site.so_abrir(f"processo={processo}&tipo={TR}")["body"]
    assert 'data-de-fora="clique"' in feita and 'name="nomes" value=""' in feita and site.perguntas == []
    com_banco, site.fonte = site.fonte, tela.Fonte(lambda op, *a, **k: {"respostas": {}} if op == "respostas_guardadas.ler" else pytest.fail(f"os nomes só leem o que está guardado, e não {op}"), disparar=lambda *a: None)
    r = tratar(site.fonte, "/compras-parecidas", "POST", {**_escondidos(feita, "de_fora"), "acao": "nomes"}, site.sessao)
    assinados = json.loads(r["body"])["nomes"]
    assert assinados and not any("529" in p for p in site.perguntas)
    curto = tratar(site.fonte, "/compras-parecidas", "POST", {**_escondidos(feita, "de_fora"), "acao": "nomes", "texto": "x"}, site.sessao)
    assert json.loads(curto["body"]) == {"nomes": ""}
    site.fonte = com_banco
    site.enviar(feita, acao="de_fora", pedaco="1", nomes=assinados)                # o CPF que saiu do texto não atrapalha: os nomes são deste pedido
    assert {k: site.pedidos[-1][1].get(k) for k in (*OS_NOMES, "nomes_do_modelo")} == {**OS_NOMES, "nomes_do_modelo": True}


def _escondidos(corpo, acao):
    forma = next(f for f in re.findall(r"<form.*?</form>", corpo, re.S) if f'name="acao" value="{acao}"' in f)
    return {k: html.unescape(v) for k, v in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', forma)}


def test_a_funcao_de_antes_que_nao_conhece_os_nomes_e_chamada_sem_eles():
    """No meio de uma publicação a tela nova pode falar com a função antiga, que recusa campo que não conhece."""
    pedidos = []

    def invocar(funcao, pedido, leitura_s):
        pedidos.append(pedido)
        return {"ok": False, "erro": "EntradaInvalida"} if "nomes" in pedido else DE_FORA
    achadas = pagina.buscar_de_fora("café", "f", TR, None, invocar, nomes=OS_NOMES)
    assert achadas["situacao"] == "encontradas" and [set(p) for p in pedidos] == [{"op", "objeto", "documento", "nomes", "comum"}, {"op", "objeto", "documento"}]
    assert pagina.buscar_de_fora("café", "f", TR, None, lambda *a, **k: {"ok": False, "erro": "x"})["situacao"] == "falhou"
    assert pagina._nomes_do_campo("s", "café", "") is pagina._nomes_do_campo("s", "café", "café em pó||") is None and pagina._nomes_no_campo("s", "café", None) == ""


def test_quem_ja_escolheu_ve_o_documento_da_escolhida_e_a_marca_nao_anda_sozinha(con, compras, site, usuarios, processo):
    """A Decisão 138 e o pacote 395: a página só mexe na marca quando ela é a sugestão do sistema."""
    site.ligar_a_busca_de_fora()
    escolher.escolher(con, usuarios["saude"], processo, tipo=TR, origem="outro_orgao", chave_compra=CHAVES_DE_FORA[1], mostradas=CHAVES_DE_FORA, texto_buscado="café",
                      objeto="Café de fora", orgao="MUNICIPIO DE ITUIUTABA")
    feita = site.so_abrir(f"processo={processo}&tipo={TR}")["body"]
    assert "Compra escolhida como modelo." in feita and f'data-documento="{CHAVES_DE_FORA[1]}"' in feita and feita.count("data-conferir") == 1
    assert "Vendo se tem termo de referência" in feita and "br-message warn" not in feita
    site.pedidos.clear()
    site.resposta = {"ok": True, "resultado": {"tem": {CHAVES_DE_FORA[1]: False}}}
    r = site.enviar(feita, acao="conferir", vez="0")
    assert json.loads(r["body"]) == {CHAVES_DE_FORA[1]: False} and site.pedidos[0][1]["chaves"] == [CHAVES_DE_FORA[1]]
    site.resposta = DE_FORA
    corpo = site.enviar(site.so_abrir(f"processo={processo}&tipo={TR}&trocar=1")["body"], acao="buscar", pedaco="1")["body"]
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    assert "data-conferir hidden" in pedaco and _marcada(pedaco) == [CHAVES_DE_FORA[1]]
    # a escolha dele nem está nesta lista: também aí nada é marcado sozinho
    site.resposta = {"ok": True, "resultado": {"situacao": "encontradas", "compras": _de_fora((1, "igual", None, {"escolhida_pelo_juiz": True}))}}
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    assert _marcada(pedaco) == []



def test_o_modelo_que_falha_na_busca_de_fora_mostra_as_3_da_busca_sem_aviso(compras, site, processo):
    """O mesmo da Decisão 193 (23/12/2026, "193 Sim."): em vez de uma tela vazia, as 3 achadas sem o modelo, sem aviso nenhum."""
    site.ligar_a_busca_de_fora()
    corpo = site.abrir(f"processo={processo}&tipo={EDITAL}")["body"]
    primeiras = [{**c, "escolhida_pelo_juiz": False} for c in DE_FORA["resultado"]["compras"]]
    site.resposta = {"ok": True, "resultado": {"situacao": "juiz_falhou", "motivo": "max_tokens", "compras": [], "primeiras_da_busca": primeiras}}
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    assert _mostradas(pedaco) == [c["chave"] for c in primeiras] and _marcada(pedaco) == [] and len(site.adiantados) == 1
    assert "Compras parecidas de outros órgãos" in pedaco and "br-message" not in pedaco and "de novo" not in pedaco
    assert "Procurar em outros órgãos" not in pedaco and site.enviar(pedaco, acao="escolher", escolha=primeiras[0]["chave"])["statusCode"] == 303


def test_quando_o_modelo_recusa_as_de_fora_elas_aparecem_como_so_as_mais_proximas(con, compras, site, processo):
    """Decisão 147: as 3 primeiras da busca aparecem com o aviso, e nenhuma vem selecionada."""
    site.ligar_a_busca_de_fora()
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    recusadas = [{**c, "escolhida_pelo_juiz": False} for c in DE_FORA["resultado"]["compras"]]
    site.resposta = {"ok": True, "resultado": {"situacao": "nenhuma", "compras": [], "recusadas_pelo_juiz": recusadas}}
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    assert "Também não encontramos compras parecidas em outros órgãos." in pedaco and "são só as mais próximas" in pedaco
    assert _mostradas(pedaco) == [c["chave"] for c in recusadas] and _marcada(pedaco) == [] and len(site.adiantados) == 1
    assert site.enviar(pedaco, acao="escolher", escolha=recusadas[1]["chave"])["statusCode"] == 303
    linha = dict(con.execute("SELECT * FROM escolha_da_compra_parecida").fetchone())
    assert (linha["chave_compra"], linha["sugerida"]) == (recusadas[1]["chave"], None)
    site.resposta, site.adiantados[:] = {"ok": True, "resultado": {"situacao": "nenhuma", "compras": []}}, []   # a busca não trouxe nada
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    assert "Também não encontramos" in pedaco and _mostradas(pedaco) == [] and site.adiantados == []


def test_a_busca_de_fora_leva_a_forma_e_o_adiantamento_que_falha_nao_derruba_a_pagina(compras, site, processo, monkeypatch):
    site.ligar_a_busca_de_fora()

    def falha(funcao, evento):
        raise nuvem.NuvemErro("sem permissao")
    monkeypatch.setattr(nuvem, "disparar", falha)
    corpo = site.enviar(site.abrir(f"processo={processo}&tipo={EDITAL}")["body"], acao="buscar", texto="café", forma="licitacao")["body"]
    r = site.enviar(corpo, acao="de_fora", pedaco="1")
    assert r["statusCode"] == 200 and len(_mostradas(r["body"])) == 3 and site.pedidos[-1][1]["forma"] == "pregao_eletronico"
    assert set(pagina.FORMA_PARA_A_BUSCA_DE_FORA) == set(formas_do_documento.GRUPOS)
    assert all(formas_do_documento.serve(EDITAL, g, m) for g, m in pagina.FORMA_PARA_A_BUSCA_DE_FORA.items())


@pytest.mark.parametrize("resposta", [nuvem.NuvemErro("tempo"), {"ok": False, "erro": "x"}, {"ok": True, "resultado": {"situacao": "busca_falhou", "compras": []}},
                                      {"ok": True, "resultado": {}}, {"ok": True, "resultado": {"situacao": "encontradas", "compras": [{}]}}])
def test_a_busca_de_fora_que_falha_volta_so_o_botao(compras, site, processo, resposta):
    site.ligar_a_busca_de_fora()
    site.resposta = resposta
    pedaco = site.enviar(site.abrir(f"processo={processo}&tipo={TR}")["body"], acao="de_fora", pedaco="1")["body"]
    assert site.adiantados == [] and "br-message" not in pedaco and "de novo" not in pedaco and 'id="de-fora"' in pedaco and 'data-de-fora="clique"' in pedaco


def test_nenhuma_das_3_com_o_documento_oferece_a_busca_de_fora_so_para_ele(con, compras, site, processo):
    """A Decisão 16: Contagem tem compra parecida, mas sem o documento pedido."""
    site.ligar_a_busca_de_fora()
    con.execute("UPDATE parte_do_documento_da_compra SET vigente = FALSE WHERE tipo = %s", (ETP,))
    site.juiz(compras["cafe"])
    corpo = site.abrir(f"processo={processo}")["body"]                                                # na etapa do pedido a vez é do estudo técnico
    assert "Nenhuma destas compras de Contagem tem estudo técnico." in corpo and corpo.count("<span>Sem estudo técnico</span>") == 3
    assert 'data-de-fora="clique"' in corpo and _marcada(corpo) == [compras["cafe"]]
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    site.enviar(pedaco, acao="escolher", escolha=_mostradas(pedaco)[0])
    assert con.execute("SELECT vale_para FROM escolha_da_compra_parecida").fetchone()["vale_para"] == "documento"


def test_a_escolhida_sem_o_documento_da_vez_faz_a_pagina_perguntar_so_por_ele(con, compras, site, usuarios, processo):
    _gravar(con, usuarios["saude"], processo, ETP, compras["obra"])
    site.juiz(compras["cha"])
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    assert "A compra escolhida não tem termo de referência que sirva de modelo." in corpo and "Reforma de praça" in corpo
    assert site.enviar(corpo, acao="escolher", escolha=compras["cha"])["statusCode"] == 303
    assert [l["vale_para"] for l in con.execute("SELECT vale_para FROM escolha_da_compra_parecida ORDER BY id")] == ["compra", "documento"]


def test_a_selecionada_sem_o_documento_avisa_e_oferece_outros_orgaos_antes_dos_cartoes(con, compras, site, processo):
    """AVISO-DA-SELECIONADA e ETP-DE-FORA: outra das 3 tem o termo, mas a que vem selecionada não tem."""
    site.juiz(compras["obra"])                                          # a única sem termo de referência
    corpo = site.enviar(site.abrir(f"processo={processo}&tipo={TR}")["body"], acao="buscar", texto="café")["body"]
    assert _marcada(corpo) == [compras["obra"]] and "A compra selecionada não tem termo de referência." in corpo
    assert "Você pode escolher outra da lista." in corpo and 'id="de-fora"' not in corpo       # a busca de fora está desligada
    site.ligar_a_busca_de_fora()
    corpo = site.enviar(corpo, acao="buscar", texto="café")["body"]
    assert "Você pode escolher outra da lista ou procurar em outros órgãos." in corpo and 'data-de-fora="clique"' in corpo
    assert "Procurar termo de referência em outros órgãos</button>" in corpo and corpo.index('id="de-fora"') < corpo.index('id="h-contagem"')
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    site.enviar(pedaco, acao="escolher", escolha=_mostradas(pedaco)[0])
    assert con.execute("SELECT vale_para FROM escolha_da_compra_parecida").fetchone()["vale_para"] == "documento"
    site.juiz(compras["leite"])                                         # a selecionada tem o termo: nenhum aviso, mesmo com outra sem ele
    corpo = site.enviar(corpo, acao="buscar", texto="café")["body"]
    assert "A compra selecionada" not in corpo and 'id="de-fora"' not in corpo


def test_a_oferta_do_estudo_tecnico_de_fora_fica_antes_dos_cartoes(con, compras, site, processo):
    site.ligar_a_busca_de_fora()
    con.execute("UPDATE parte_do_documento_da_compra SET vigente = FALSE WHERE tipo = %s", (ETP,))
    site.juiz(compras["cafe"])
    corpo = site.abrir(f"processo={processo}")["body"]
    assert "Procurar estudo técnico em outros órgãos</button>" in corpo and corpo.index('id="de-fora"') < corpo.index('id="h-contagem"')
    assert "A compra selecionada" not in corpo                          # o aviso de que nenhuma das 3 tem já diz


def test_a_lista_leva_escondida_a_frase_do_pedido_a_que_responde_sem_cpf(compras, site, processo):
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    assert '<p class="lista-antiga" role="status" hidden>As compras abaixo respondem ao pedido “aquisição de café”.</p>' in corpo
    falso = "123.456." + "789-09"
    corpo = site.enviar(corpo, acao="buscar", texto=f"café <de> para {falso}")["body"]
    assert "respondem ao pedido “café &lt;de&gt; para [CPF oculto]”." in corpo


def _sem_busca(site, monkeypatch):
    monkeypatch.setattr(site.fonte, "tres_compras", lambda *a, **k: pytest.fail("a troca buscou de novo"))


def test_trocar_rele_as_mesmas_compras_sem_buscar_nem_perguntar_ao_modelo(con, compras, site, processo, monkeypatch, request):
    site.juiz(compras["leite"])
    antes = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    vistas, buscar = _mostradas(antes), site.fonte.tres_compras
    site.enviar(antes, acao="escolher", escolha=vistas[1])
    _compra(con, 40, "Aquisição de café torrado e moído para todas as escolas")      # a base mudou, e a lista da troca não
    request.getfixturevalue("como_compras_app")                                      # com a regra de acesso por linha da nuvem
    _sem_busca(site, monkeypatch)
    trocar = site.so_abrir(f"processo={processo}&tipo={TR}&trocar=1")["body"]
    lista = lambda corpo: corpo.split('<ol class="compras-parecidas">')[1].split("</ol>")[0].replace(" checked", "")  # noqa: E731
    assert _marcada(antes) == [compras["leite"]] and vistas[1] != compras["leite"]
    assert _mostradas(trocar) == vistas and _marcada(trocar) == [vistas[1]] and lista(trocar) == lista(antes)      # a que ele escolheu, e não a sugerida
    assert "Procurar de novo" in trocar and "data-lista" not in trocar
    assert site.enviar(trocar, acao="escolher", escolha=vistas[2])["statusCode"] == 303
    con.execute("RESET ROLE")
    ultima = con.execute("SELECT * FROM escolha_da_compra_parecida ORDER BY id DESC LIMIT 1").fetchone()
    assert (ultima["chave_compra"], ultima["mostradas"], ultima["sugerida"]) == (vistas[2], vistas, compras["leite"])
    monkeypatch.setattr(site.fonte, "tres_compras", buscar)                          # Procurar de novo busca outra vez
    site.juiz(None)
    assert _mostradas(site.enviar(trocar, acao="buscar", texto="reforma de praça")["body"])[0] == compras["obra"]


def test_trocar_na_republicacao_junta_as_linhas_e_abre_a_que_tem_o_documento_da_vez(con, site, usuarios, processo, monkeypatch):
    objeto = "Registro de preços para aquisição de café torrado e moído"
    a, b = _compra(con, 1, objeto, tipos=(EDITAL,)), _compra(con, 2, objeto + ".", tipos=(ETP, TR))
    _republicada(con, a)
    _republicada(con, b, processo="189/2025", ano_da_compra=2025)
    _compra(con, 3, "Café para a escola")
    site.juiz(a)
    site.enviar(site.abrir(f"processo={processo}&tipo={EDITAL}")["body"], acao="escolher", escolha=a)
    _sem_busca(site, monkeypatch)
    trocar = site.so_abrir(f"processo={processo}&tipo={TR}&trocar=1")["body"]
    assert _marcada(trocar) == [b] and "Esta compra tem 2 publicações no portal." in trocar and "COMEÇO termo_de_referencia 2" in trocar


def test_trocar_busca_quando_nao_da_para_repetir_a_lista(con, compras, site, usuarios, processo, monkeypatch):
    u = usuarios["saude"]
    rele = lambda tipo=TR, **k: compras_banco.executar(con, "compras_para_escolher.mostradas", {  # noqa: E731
        "usuario_id": k.pop("usuario", u), "processo_id": processo, "tipo": tipo, **k})["compras"]
    assert rele() == []                                                              # sem escolha
    escolher.escolher(con, u, processo, tipo=TR, origem="outro_orgao", chave_compra="x", mostradas=["x"], texto_buscado="café", objeto="x", orgao="y")
    assert rele() == [] and "data-lista" in site.so_abrir(f"processo={processo}&tipo={TR}&trocar=1")["body"]
    escolher.escolher(con, u, processo, tipo=TR, origem="contagem", chave_compra=compras["cafe"], mostradas=[compras["cafe"], compras["cha"]], texto_buscado="café")
    assert len(rele()) == 2 and rele(usuario=usuarios["educacao"]) == []             # outra secretaria não lê a escolha
    assert len(rele(EDITAL)) == 2 and rele(EDITAL, forma="licitacao") == []          # a dispensa não serve de modelo para a licitação
    with pytest.raises(EventoInvalido):
        rele(forma="outra")
    antes = con.execute("SELECT chave_origem, objeto, modalidade_nome, numero_da_compra, processo, registro_preco FROM compra_publicada_do_orgao").fetchall()
    con.execute("UPDATE compra_publicada_do_orgao SET objeto = 'Café', modalidade_nome = 'Dispensa', numero_da_compra = '7', processo = '9', registro_preco = 0")
    assert rele() == []                                                              # duas viraram a mesma compra
    for l in antes:
        con.execute("UPDATE compra_publicada_do_orgao SET objeto = %s, modalidade_nome = %s, numero_da_compra = %s, processo = %s, registro_preco = %s "
                    "WHERE chave_origem = %s", (l["objeto"], l["modalidade_nome"], l["numero_da_compra"], l["processo"], l["registro_preco"], l["chave_origem"]))
    assert len(rele()) == 2
    con.execute("UPDATE parte_do_documento_da_compra SET vigente = FALSE WHERE chave_compra = %s", (compras["cha"],))
    assert rele() == []                                                              # uma saiu da base

    def caiu(*a, **k):
        raise tela.FonteIndisponivel("tempo esgotado")
    monkeypatch.setattr(site.fonte, "compras_mostradas", caiu)
    r = site.so_abrir(f"processo={processo}&tipo={TR}&trocar=1")
    assert r["statusCode"] == 200 and "data-lista" in r["body"] and "br-message danger" not in r["body"]


def test_a_leitura_da_troca_que_para_nao_segura_a_pagina(compras, site, processo, na_lambda, monkeypatch, capsys):  # noqa: F811
    """A função do banco recebe o pedido e não responde. Passado o prazo da troca, a página abre com a espera e a busca, sem aviso."""
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    site.enviar(corpo, acao="escolher", escolha=_mostradas(corpo)[0])
    assert 0 < pagina.PRAZO_DA_TROCA_S <= 5
    monkeypatch.setattr(pagina, "PRAZO_DA_TROCA_S", 0.3)
    with socket.create_server(("127.0.0.1", 0)) as mudo:
        def conexao(host):
            con = http.client.HTTPConnection(*mudo.getsockname(), timeout=10)      # sem o prazo da troca, seriam 10 s
            con.connect()
            return con
        monkeypatch.setattr(nuvem, "_conexoes", {})
        monkeypatch.setattr(nuvem, "_conexao_viva", conexao)
        monkeypatch.setattr(site.fonte, "compras_mostradas", tela.fonte_pela_lambda("banco").compras_mostradas)
        inicio = time.perf_counter()
        r = site.so_abrir(f"processo={processo}&tipo={TR}&trocar=1")
        levou = time.perf_counter() - inicio
        assert nuvem._conexoes == {}                      # a conexão parada não volta para a próxima chamada
    assert r["statusCode"] == 200 and 0.25 <= levou < 3 and "TimeoutError" in capsys.readouterr().err
    assert "data-lista" in r["body"] and "cartoes-por-vir" in r["body"] and "br-message danger" not in r["body"]


def test_trocar_sem_sugerida_marca_a_escolhida_e_oferece_outros_orgaos_sem_aviso(compras, site, processo):
    site.ligar_a_busca_de_fora()
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]                       # o modelo disse nenhuma
    contagem = corpo.split('id="h-perto"')[1]
    site.enviar(contagem, acao="escolher", escolha=_mostradas(corpo)[0])
    trocar = site.so_abrir(f"processo={processo}&tipo={TR}&trocar=1")["body"]
    assert len(_mostradas(trocar)) == 3 and _marcada(trocar) == [_mostradas(corpo)[0]]
    assert 'data-de-fora="clique"' in trocar and "br-message" not in trocar


@pytest.mark.parametrize("como", ["continuar", "procurar_de_novo", "outro_orgao", "sem_modelo"])
def test_trocar_a_escolha_que_valia_so_para_um_documento_nao_muda_a_dos_outros(con, compras, site, usuarios, processo, como):
    u = usuarios["saude"]
    site.ligar_a_busca_de_fora()
    _gravar(con, u, processo, ETP, compras["obra"])                                  # a da compra inteira, sem termo de referência
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]                       # o modelo não sugeriu nenhuma
    site.enviar(corpo.split('id="h-perto"')[1], acao="escolher", escolha=compras["cha"])
    trocar = site.so_abrir(f"processo={processo}&tipo={TR}&trocar=1")["body"]
    assert _marcada(trocar) == [compras["cha"]]
    if como == "continuar":
        r = site.enviar(trocar, acao="escolher", escolha=compras["cha"])
    elif como == "procurar_de_novo":
        nova = site.enviar(trocar, acao="buscar", texto="aquisição de café")["body"]
        r = site.enviar(nova.split('id="h-perto"')[1], acao="escolher", escolha=compras["leite"])
    elif como == "outro_orgao":
        pedaco = site.enviar(trocar, acao="de_fora", pedaco="1")["body"]
        r = site.enviar(pedaco, acao="escolher", escolha=_mostradas(pedaco)[0])
    else:
        r = site.enviar(trocar, acao="sem_modelo")
    assert r["statusCode"] == 303
    assert [l["vale_para"] for l in con.execute("SELECT vale_para FROM escolha_da_compra_parecida ORDER BY id")] == (
        ["compra", "documento"] + ["documento"] * (como != "continuar"))                 # sem mexer, nada é gravado de novo
    for tipo in (ETP, EDITAL):
        assert escolher.modelo(con, u, processo, tipo=tipo)["escolha"]["chave_compra"] == compras["obra"]


CHAVES_DE_FORA = [c["chave"] for c in DE_FORA["resultado"]["compras"]]


def _continuar_sem_mexer(site, con, pedaco):
    """O que o navegador manda quando a pessoa só aperta Continuar em cada formulário da lista. Volta a escolha que ficou valendo."""
    for form in re.findall(r"<form.*?</form>", pedaco, re.S):
        if 'value="escolher"' in form:
            marcada = _marcada(form)
            site.enviar(form, acao="escolher", **({"escolha": marcada[0]} if marcada else {}))
    return con.execute("SELECT origem, chave_compra FROM escolha_da_compra_parecida ORDER BY id DESC LIMIT 1").fetchone()


@pytest.mark.parametrize("escolhida", [1, 2])
def test_trocar_a_de_outro_orgao_volta_com_ela_marcada_na_lista_de_fora(con, compras, site, usuarios, processo, escolhida):
    """O modelo não acha em Contagem e sugere a primeira de fora, e o servidor tinha escolhido outra."""
    site.ligar_a_busca_de_fora()
    chave = CHAVES_DE_FORA[escolhida]
    escolher.escolher(con, usuarios["saude"], processo, tipo=TR, origem="outro_orgao", chave_compra=chave, mostradas=CHAVES_DE_FORA, texto_buscado="café",
                      objeto="Café de fora", orgao="MUNICIPIO DE ITUIUTABA")
    abriu = site.so_abrir(f"processo={processo}&tipo={TR}&trocar=1")["body"]
    corpo = site.enviar(abriu, acao="buscar", pedaco="1")["body"]
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    assert _marcada(corpo) == [] and _marcada(pedaco) == [chave] and len(site.pedidos) == 1
    assert _continuar_sem_mexer(site, con, corpo)["chave_compra"] == chave
    assert _continuar_sem_mexer(site, con, pedaco)["chave_compra"] == chave
    assert "A sua escolha atual é “Café de fora”, de MUNICIPIO DE ITUIUTABA. Ela continua valendo até você trocar." in abriu and "data-lista" in abriu


@pytest.mark.parametrize("caminho", ["fora_da_lista_nova", "de_fora_com_sugerida_em_contagem", "sem_modelo", "lista_que_nao_se_repete", "releitura_que_falha",
                                     "procurar_de_novo", "so_palavras", "sem_o_documento"])
def test_continuar_sem_mexer_nunca_muda_a_escolha_do_servidor(con, compras, site, usuarios, processo, monkeypatch, caminho):
    u, k = usuarios["saude"], {"tipo": TR, "texto_buscado": "café"}
    site.ligar_a_busca_de_fora()
    site.juiz(compras["leite"])                                                      # a sugerida, que ele não escolheu
    texto, mais, esperada = {}, "&trocar=1", ("contagem", compras["cha"])
    if caminho in ("fora_da_lista_nova", "de_fora_com_sugerida_em_contagem"):
        esperada = ("outro_orgao", "83102756000179-1-000141/2026")                   # não está entre as de fora de agora
        escolher.escolher(con, u, processo, origem=esperada[0], chave_compra=esperada[1], mostradas=[esperada[1]], objeto="Café", orgao="MUNICIPIO", **k)
        if caminho == "fora_da_lista_nova":
            site.juiz(None)
    elif caminho == "sem_modelo":
        esperada = ("sem_modelo", None)
        escolher.escolher(con, u, processo, origem="sem_modelo", mostradas=[], **k)
    elif caminho == "sem_o_documento":                                               # a tela da escolha feita oferece as de fora para o documento que falta
        esperada, mais = ("contagem", compras["obra"]), ""
        escolher.escolher(con, u, processo, origem="contagem", chave_compra=esperada[1], mostradas=[esperada[1]], **k)
    else:
        escolher.escolher(con, u, processo, origem="contagem", chave_compra=esperada[1], mostradas=[esperada[1], compras["leite"]], **k)
    if caminho == "lista_que_nao_se_repete":
        monkeypatch.setattr(site.fonte, "compras_mostradas", lambda *a: {"compras": [], "sugerida": None})
    if caminho == "releitura_que_falha":
        def caiu(*a):
            raise tela.FonteIndisponivel("tempo esgotado")
        monkeypatch.setattr(site.fonte, "compras_mostradas", caiu)
    corpo = aberta = site.so_abrir(f"processo={processo}&tipo={TR}{mais}")["body"]
    if caminho != "sem_o_documento":
        if caminho in ("procurar_de_novo", "so_palavras"):
            texto = {"texto": "café", **({"so_palavras": "1"} if caminho == "so_palavras" else {})}
        corpo = site.enviar(corpo, acao="buscar", **texto)["body"]
    if 'id="de-fora"' in corpo:
        corpo += site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    assert len(_mostradas(corpo)) >= 3
    marcadas = _marcada(corpo)
    ficou = _continuar_sem_mexer(site, con, corpo)
    assert (ficou["origem"], ficou["chave_compra"]) == esperada
    assert marcadas == ([esperada[1]] if esperada[1] in _mostradas(corpo) else [])
    if mais:
        assert (pagina.SEM_MODELO_ATUAL if caminho == "sem_modelo" else "A sua escolha atual é “") in aberta


def test_dois_cartoes_que_dividem_uma_republicacao_e_a_marcada_e_a_escolhida(con, site, usuarios, processo):
    objeto = "Aquisição de café torrado e moído para a rede municipal"
    a, b, x = (_compra(con, n, objeto) for n in (1, 2, 3))
    for chave, numero, ano in ((a, "189/2024", 2024), (b, "189/2025", 2025), (x, "189", 2026)):      # a sem ano conta como repetida das outras duas
        _republicada(con, chave, processo=numero, ano_da_compra=ano)
    outra = _compra(con, 4, "Café solúvel")
    escolher.escolher(con, usuarios["saude"], processo, tipo=TR, origem="contagem", chave_compra=b, linhas=[b, x], mostradas=[a, b, outra], sugerida=a,
                      texto_buscado="café")
    corpo = site.so_abrir(f"processo={processo}&tipo={TR}&trocar=1")["body"]
    assert _mostradas(corpo) == [a, b, outra] and _marcada(corpo) == [b]


def test_no_edital_dizer_a_forma_e_procurar_de_novo_nao_marca_a_sugerida(con, compras, site, usuarios, processo):
    """A escolhida é um pregão, e a compra nova vira dispensa: a página pergunta de novo só para o edital, sem marcar nenhuma no lugar dele."""
    con.execute("UPDATE compra_publicada_do_orgao SET modalidade_nome = 'Pregão - Eletrônico' WHERE chave_origem = %s", (compras["cha"],))
    u = usuarios["saude"]
    escolher.escolher(con, u, processo, tipo=TR, origem="contagem", chave_compra=compras["cha"], mostradas=[compras["cha"]], texto_buscado="café")
    site.juiz(compras["cafe"])
    corpo = site.enviar(site.so_abrir(f"processo={processo}&tipo={EDITAL}&trocar=1")["body"], acao="buscar", texto="café", forma="dispensa", refaz="1")["body"]
    assert "A compra escolhida não tem edital que sirva de modelo." in corpo and _mostradas(corpo)[0] == compras["cafe"]
    assert _marcada(corpo) == [] and "A sua escolha atual" not in corpo              # o aviso da lista já diz o que vale
    _continuar_sem_mexer(site, con, corpo)
    assert escolher.modelo(con, u, processo, tipo=EDITAL)["escolha"]["chave_compra"] == compras["cha"]


@pytest.mark.parametrize("como", ["sem_mexer", "clica_em_outra", "continuar_com_esta", "clica_na_que_vale"])
def test_na_pagina_velha_o_clique_grava_e_continuar_sem_mexer_deixa_a_escolha_gravada(con, compras, site, usuarios, processo, como):
    site.juiz(compras["leite"])
    velha = site.abrir(f"processo={processo}&tipo={TR}")["body"]                       # aberta sem escolha, com a sugerida marcada
    escolher.escolher(con, usuarios["saude"], processo, tipo=TR, origem="contagem", chave_compra=compras["cha"], mostradas=[compras["cha"]], texto_buscado="café")
    campos, fica = {"sem_mexer": ({"escolha": compras["leite"]}, "cha"), "clica_em_outra": ({"escolha": compras["cafe"]}, "cafe"),
                    "continuar_com_esta": ({"escolha": compras["leite"], "seguir_com": compras["leite"]}, "leite"),
                    "clica_na_que_vale": ({"escolha": compras["cha"]}, "cha")}[como]
    assert _marcada(velha) == [compras["leite"]] and site.enviar(velha, acao="escolher", **campos)["statusCode"] == 303
    assert escolher.modelo(con, usuarios["saude"], processo, tipo=TR)["escolha"]["chave_compra"] == compras[fica]


def test_na_pagina_velha_a_sugerida_para_o_documento_que_falta_nao_muda_a_escolha_dos_outros(con, compras, site, usuarios, processo):
    u = usuarios["saude"]
    site.juiz(compras["leite"])
    velha = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    _gravar(con, u, processo, ETP, compras["obra"])                                  # em outra aba, para todos, e ela não tem termo de referência
    site.enviar(velha, acao="escolher", escolha=_marcada(velha)[0])
    ficou = {t: escolher.modelo(con, u, processo, tipo=t)["escolha"]["chave_compra"] for t in (ETP, TR, EDITAL)}
    assert ficou == {ETP: compras["obra"], TR: compras["leite"], EDITAL: compras["obra"]}


def test_a_escolhida_sem_o_documento_traz_a_sugerida_marcada_em_contagem_e_a_de_fora_espera(con, compras, site, usuarios, processo):
    """Decisão 138: a primeira já vem selecionada, para quem confia seguir com um clique. A de fora só é selecionada depois de se saber que tem o documento (25/12/2026)."""
    u = usuarios["saude"]
    site.ligar_a_busca_de_fora()
    _gravar(con, u, processo, ETP, compras["obra"])
    site.juiz(None)
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    pedaco = site.enviar(corpo, acao="de_fora", pedaco="1")["body"]
    assert _marcada(corpo) == _marcada(pedaco) == [] and "data-sinal data-seleciona " in pedaco and "Escolha uma compra</span>" in pedaco
    site.juiz(compras["leite"])
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    assert "A escolhida continua valendo para os outros: Reforma de praça" in corpo
    assert _marcada(corpo) == [compras["leite"]] == _mostradas(corpo)[:1] and _continuar_sem_mexer(site, con, corpo)["chave_compra"] == compras["leite"]
    assert escolher.modelo(con, u, processo, tipo=ETP)["escolha"]["chave_compra"] == compras["obra"]


def test_a_escolha_atual_so_aparece_na_lista_de_quem_ja_escolheu(con, compras, site, usuarios, processo):
    """Longa, ela é cortada com reticências. Sem CPF, porque é o texto que sai de _vigente."""
    assert "A sua escolha atual" not in site.abrir(f"processo={processo}&tipo={TR}")["body"]
    cpf = "529.982." + "247-25"
    escolher.escolher(con, usuarios["saude"], processo, tipo=TR, origem="outro_orgao", chave_compra="x", mostradas=["x"], texto_buscado="café",
                      objeto=f"Café CPF {cpf} " + "a" * 200)
    assert "A sua escolha atual" not in site.so_abrir(f"processo={processo}&tipo={TR}")["body"]      # a tela da escolha feita já a mostra
    corpo = site.so_abrir(f"processo={processo}&tipo={TR}&trocar=1")["body"]
    assert "aaa...”. Ela continua valendo" in corpo and cpf not in corpo and "de None" not in corpo


def test_trocar_avisa_quando_a_escolhida_que_volta_marcada_nao_tem_o_documento(compras, site, processo):
    site.juiz(compras["leite"])
    site.relacoes = {compras["cha"]: "nenhuma"}
    antes = site.enviar(site.so_abrir(f"processo={processo}&tipo={TR}")["body"], acao="buscar", texto="café")["body"]
    assert compras["obra"] in _mostradas(antes) and _marcada(antes) == [compras["leite"]] and "data-da-selecionada" not in antes
    site.enviar(antes, acao="escolher", escolha=compras["obra"])                     # a única sem termo de referência
    trocar = site.so_abrir(f"processo={processo}&tipo={TR}&trocar=1")["body"]
    assert _marcada(trocar) == [compras["obra"]] and f'data-da-selecionada="{compras["obra"]}"' in trocar


def test_o_pedido_so_pelas_palavras_da_menos_tempo_ao_modelo(compras, site, usuarios, monkeypatch):
    """Ele sai aos 12 s da espera e tem de voltar antes dos 20 s, mesmo com o modelo parado."""
    assert 12 + pagina.PRAZO_SO_PALAVRAS_S <= 17
    solta = threading.Event()
    monkeypatch.setattr(tela, "julgar_candidatas", lambda objeto, candidatas: solta.wait(20) and {"escolha": None})
    monkeypatch.setattr(pagina, "PRAZO_SO_PALAVRAS_S", 0.3)
    monkeypatch.setattr(pagina, "PRAZO_MINIMO_DO_MODELO_S", 0.1)
    try:
        r = site.fonte.tres_compras(usuarios["saude"], TR, "café", so_palavras=True)
        assert r["modelo_disse"] == "falhou" and len(r["compras"]) == 3 and r["medida"]["ms_total"] < 5000 and not solta.is_set()
    finally:
        solta.set()


def test_no_edital_a_forma_informada_tira_as_que_nao_servem(compras, site, processo):
    corpo = site.abrir(f"processo={processo}&tipo={EDITAL}")["body"]
    assert "Como esta compra vai ser feita" in corpo
    site.juiz(None)
    todas = _mostradas(site.abrir(f"processo={processo}&tipo={EDITAL}")["body"])
    licitacao = _mostradas(site.enviar(corpo, acao="buscar", texto="café torrado", forma="licitacao")["body"])
    dispensa = _mostradas(site.enviar(corpo, acao="buscar", texto="café torrado", forma="dispensa")["body"])
    assert compras["cafe"] in todas and compras["cafe"] not in licitacao and licitacao == [] and dispensa == [compras["cafe"]]      # só a dispensa tem o que a pessoa digitou


def test_o_modelo_le_20_e_a_forma_que_nao_serve_nao_ocupa_lugar(con, usuarios):
    """O pedido 24 da prova de 23/12/2026: 5 das 10 vagas foram para compras de outra forma, e a certa ficou fora da lista do modelo."""
    nomes = "abacaxi banana caju damasco figo goiaba jaca kiwi laranja manga nabo oliva pera quiabo rabanete salsa tomate uva vagem xuxu".split()
    for n, nome in enumerate(nomes, 1):
        _compra(con, n, f"Aquisição de café e {nome}", "Dispensa", tipos=(EDITAL,))
    certa = _compra(con, 30, "Aquisição de café e zimbro", tipos=(EDITAL,))
    def lista(**mais):
        return [c["chave_compra"] for c in compras_banco.executar(con, "compras_para_escolher.candidatas", {
            "usuario_id": usuarios["saude"], "tipo": EDITAL, "objeto": "café", **mais})["candidatas"]]
    assert len(lista()) == 20 and certa not in lista()      # a 21ª pela ordem da chave
    assert lista(forma="licitacao") == [certa] and len(lista(forma="dispensa")) == 20
    with pytest.raises(EventoInvalido):
        lista(forma="outra")


def test_a_pagina_pergunta_3_vezes_ao_modelo_e_fica_com_a_maioria(con, compras, usuarios, site, monkeypatch):
    monkeypatch.setattr(tela, "julgar_candidatas", JUIZ_DE_VERDADE)
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/x/chave")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave-falsa")
    respostas = [("nenhuma", None), ("igual", compras["leite"]), ("igual", compras["leite"])]

    def julgar(*a, com_parecida):
        qual, chave = respostas.pop(0)
        return {"modelo": "m", "veredito": qual, "escolha": chave, "parecida": None, "custo_usd": 0.0002}
    monkeypatch.setattr(juiz, "julgar", julgar)
    r = site.fonte.tres_compras(usuarios["saude"], TR, "café")
    assert r["modelo_disse"] == "escolheu" and r["compras"][0]["chave_compra"] == compras["leite"] and respostas == []
    assert not any("relacao" in c for c in r["compras"])          # a etiqueta é só das compras de outros órgãos
    assert r["medida"]["custo_usd"] == 0.0006 and r["medida"]["votos"].count("igual " + compras["leite"]) == 2   # a que disse nenhuma pode chegar depois


def test_a_lista_mexida_de_outra_sessao_ou_sem_token_nao_grava(con, compras, site, processo):
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    r = site.enviar(corpo, acao="escolher", lista="abc.def", escolha=compras["cha"])
    assert r["statusCode"] == 400 and "não vale mais" in r["body"]
    r = site.enviar(corpo, acao="escolher", escolha="chave-inventada")
    assert r["statusCode"] == 400 and "Escolha uma das compras da lista." in r["body"]
    selo = pagina.selar("outro-segredo" * 4, {"u": 1})
    assert pagina.abrir_selo(SEGREDO, selo) is None and pagina.abrir_selo(SEGREDO, "") is None
    assert site.enviar(corpo, acao="escolher", token="x", escolha=compras["cha"])["statusCode"] == 403
    assert con.execute("SELECT count(*) AS n FROM escolha_da_compra_parecida").fetchone()["n"] == 0


def test_processo_de_outra_secretaria_endereco_errado_e_sem_login(compras, site, processo):
    assert tratar(site.fonte, "/compras-parecidas")["statusCode"] == 303
    for consulta in ("", "processo=abc", "processo=999", f"processo={processo}&tipo=contrato", f"processo={processo}&forma=x"):
        assert site.abrir(consulta)["statusCode"] == 404, consulta
    site.entrar("educacao")
    assert site.abrir(f"processo={processo}")["statusCode"] == 404
    site.entrar("central")
    assert site.abrir(f"processo={processo}")["statusCode"] == 200


def test_mudar_o_pedido_seguir_sem_modelo_e_texto_so_de_numeros(con, compras, site, processo):
    corpo = site.abrir(f"processo={processo}&tipo={TR}")["body"]
    novo = site.enviar(corpo, acao="buscar", texto="reforma <de> praça")["body"]
    assert "reforma &lt;de&gt; praça</textarea>" in novo and _mostradas(novo)[0] == compras["obra"]
    r = site.enviar(corpo, acao="buscar", texto="123 456")
    assert r["statusCode"] == 400 and "com palavras" in r["body"]
    assert site.enviar(corpo, acao="buscar", texto="ç" * 2000)["statusCode"] in (200, 400, 403)
    assert site.enviar(novo, acao="sem_modelo")["statusCode"] == 303
    assert "segue sem compra de modelo" in site.abrir(f"processo={processo}&tipo={EDITAL}")["body"]


def test_o_formulario_da_lista_mais_comprida_cabe_no_limite_da_tela(site):
    from urllib.parse import urlencode
    import random
    r = random.Random(7)
    palavra = lambda: "".join(r.choice("abcdefghijçãéõ") for _ in range(8))  # noqa: E731
    texto = lambda n: " ".join(palavra() for _ in range(n // 9))  # noqa: E731
    selo = pagina.selar(SEGREDO, {"u": 1, "p": 1, "t": TR, "x": texto(500), "o": "outro_orgao", "s": "x" * 28, "d": False,
                                  "n": 3, "c": [[f"20669834000100-1-00004{n}/2026", [f"20669834000100-1-00004{n}/2026"], texto(200), texto(80)] for n in range(6)]})
    assert len(urlencode({"token": "x" * 64, "processo": "999999999", "tipo": TR, "acao": "escolher", "forma": "credenciamento", "lista": selo,
                          "sugerida": "x" * 28, "escolha": "x" * 28, "seguir_com": "x" * 28})) <= tela.TAMANHO_MAXIMO_DO_CORPO
    compras = [[f"20669834000100-1-00004{n}/2026", texto(pagina.TAMANHO_DO_OBJETO)] for n in range(6)]
    selo = pagina.selar(SEGREDO, {"u": 1, "t": TR, "k": compras[:3], "r": compras[3:]})
    assert len(urlencode({"token": "x" * 64, "processo": "999999999", "tipo": TR, "acao": "conferir", "forma": "credenciamento", "lista": selo, "vez": "25"})) <= tela.TAMANHO_MAXIMO_DO_CORPO


def test_a_operacao_direta_devolve_as_3_e_recusa_campo_estranho(con, compras, usuarios, site, monkeypatch):
    monkeypatch.setenv(tela.VARIAVEL_FUNCAO, "banco")
    monkeypatch.setattr(tela, "_fonte_do_container", lambda funcao: site.fonte)
    site.juiz(compras["leite"])
    evento = {"op": "compras_para_escolher.listar", "usuario_id": usuarios["saude"], "tipo": TR, "objeto": "café"}
    r = tela.handler(evento)
    assert r["ok"] and [c["chave_compra"] for c in r["resultado"]["compras"]][0] == compras["leite"] and r["resultado"]["medida"]["custo_usd"] == 0.0002
    assert tela.handler({**evento, "x": 1})["ok"] is False
    assert tela.handler({**evento, "rawPath": "/"}).get("statusCode") is not None      # pelo endereço público ela não existe
