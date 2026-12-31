"""Nenhuma saída do sistema de compras mostra CPF (contato/porta_do_cpf.py). Todo CPF daqui é inventado.

O teste percorre as operações da função do banco e da função dos outros órgãos, as rotas da tela, o que vai ao modelo e o que vai a log. A saída
nova que nascer sem a regra reprova aqui, e a exceção nova só passa quando entra na lista deste arquivo."""
from __future__ import annotations

import ast
import importlib
import json
import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from contato import busca_do_piloto, classificador_das_decisoes, conferencia_dos_numeros, db, documentos_da_compra, entrega_do_edital_de_fora, nuvem, numeros_em_duvida, porta_do_cpf, processo_da_compra, vetor_de_sentido
from contato import juiz_da_base_de_leitura as juiz
from contato import redator
from contato import tela_compras_parecidas as pagina
from contato import tela_do_piloto as tela
from contato.cpf_no_texto import OCULTO, cpf_mal_lido_com_bolinhas
from contato.lambdas import compras_banco, falha
from contato.lambdas import redator as na_nuvem
from contato.porta_do_cpf import CAMPOS_FORA, CODIGOS, FORA, resposta_sem_cpf
from tests.test_compras_para_escolher import TR, compras, con, processo, site, usuarios  # noqa: F401 - as fixtures
from tests.test_tela_do_piloto import consultar

RAIZ = Path(__file__).resolve().parents[1]
CPF = "123.456.789-" + "09"
FORMAS = [CPF, CPF.replace(".", " "), "12345678909", "CPF: 12345678911", "CPF: 123 IDA 45 67", "CPF 123.4a6.789-09"]
PESSOA = f"Joana CPF {CPF} e Rosa CPF: 123 IDA 45 67 de Teste"
VAZOU = re.compile(r"123.?456.?789|123.?4a6|\b45 67\b|12345678911")
CODIGO = (RAIZ / "contato/lambdas/compras_banco.py").read_text(encoding="utf-8")

@pytest.fixture(autouse=True)
def sem_a_trava_das_etapas(monkeypatch):
    """Aqui se testa o movimento em si. Que ele só vale depois do edital pronto está em tests/test_compra_em_andamento.py."""
    from contato import processo_da_compra as p
    monkeypatch.setattr(p, "PRIMEIRA_ETAPA_FORA_DA_PAGINA", "pedido")


def _limpo(saida) -> None:
    escrito = saida if isinstance(saida, str) else json.dumps(saida, ensure_ascii=False, default=str)
    achou = VAZOU.search(escrito)
    assert not achou, escrito[max(0, achou.start() - 120):achou.end() + 40]


# ---------- as exceções são só estas. Mexer aqui é decidir que uma saída pode mostrar CPF

def test_as_excecoes_sao_so_as_combinadas():
    assert set(FORA) == {"leitura_de_imagem.paginas_pendentes", "exigencias.textos"} and all(FORA.values())
    assert {op: set(c) for op, c in CAMPOS_FORA.items()} == {
        "compras_para_escolher.pedido": {"texto", "texto_buscado"}, "pedido.encaixar": {"texto", "descricao"}, "pedido.candidatos": {"descricao"}, "pedido.medidas": {"descricao"},
        "catalogo.buscar": {"descricao"},
        "busca.buscar": {"termo"}}
    assert set(FORA).union(CAMPOS_FORA) <= set(compras_banco.OPERACOES)
    assert CODIGOS.isdisjoint({"texto", "titulo", "objeto", "trecho", "nome", "motivo", "orgao", "fornecedor", "credor", "linha", "comeco", "erro"})


# ---------- toda operação da função do banco

@pytest.mark.parametrize("op", compras_banco.OPERACOES)
def test_toda_operacao_da_funcao_do_banco_sai_pela_porta(op, monkeypatch):
    """A operação nova entra em OPERACOES e cai aqui sozinha: a resposta dela, em qualquer campo de texto, sai sem CPF."""
    cru = {"campo_novo": FORMAS, "dentro": [{"titulo": PESSOA, "chave_compra": "18715508000131-1-000027/2025", "valor": 12.5}], "nada": None}
    monkeypatch.setattr(compras_banco, "_executar", lambda con, qual, argumentos: cru)
    r = compras_banco.executar(None, op, {})
    if op in FORA:
        assert r is cru
        return
    _limpo(r)
    assert r["dentro"][0]["chave_compra"] == "18715508000131-1-000027/2025" and r["dentro"][0]["valor"] == 12.5 and r["nada"] is None


def test_so_a_porta_chama_as_operacoes_por_dentro():
    chamam = [n for n in ast.walk(ast.parse(CODIGO)) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_executar"]
    assert len(chamam) == 1 and "return resposta_sem_cpf(_executar(con, op, argumentos), op)" in CODIGO
    for arquivo in (RAIZ / "contato").rglob("*.py"):
        assert "compras_banco._executar" not in arquivo.read_text(encoding="utf-8"), arquivo


def test_a_porta_guarda_codigos_numeros_e_tamanho():
    resumo, vetor = "12345678909" + "a" * 53, "A1b2" * 100
    r = {"texto": f"valor R$ 1.234,56, processo 038/2025, Lei 14.133/2021, CNPJ 12.345.678/0001-95, tel (31) 98765-4321, {CPF}", "sha": resumo, "v": vetor,
         "numero": "12345678909", "link": "https://portal.invalid/12345678909", "linhas_da_mesma_compra": ["12345678909"], "par": (1, CPF)}
    s = resposta_sem_cpf(r)
    assert s["texto"] == r["texto"].replace(CPF, "•••.•••.•••-••") and s["par"] == (1, "•••.•••.•••-••")
    assert {c: s[c] for c in r if c not in ("texto", "par")} == {c: r[c] for c in r if c not in ("texto", "par")}
    assert resposta_sem_cpf({"fornecedor_cnpj": "12345678900"}) == {"fornecedor_cnpj": "•" * 11}
    assert resposta_sem_cpf({"fornecedor_cnpj": "12345678000195"}) == {"fornecedor_cnpj": "12345678000195"}


@pytest.mark.parametrize("texto", [*FORMAS, PESSOA, "CPF: 123.456.7 x 150 casas", f"Joana, CPF {OCULTO} 150 unidades", f"CPF: {CPF} 150 unidades"])
def test_passar_a_regra_duas_vezes_da_o_mesmo(texto):
    uma = cpf_mal_lido_com_bolinhas(texto)
    assert cpf_mal_lido_com_bolinhas(uma) == uma and ("150 unidades" in uma) == ("150 unidades" in texto)


# ---------- com o banco de verdade: CPF em todo campo de texto que vem de documento ou de pessoa

@pytest.fixture
def cheio(con, compras, usuarios, processo):  # noqa: F811
    with db.escrever(con):
        con.execute("UPDATE compra_publicada_do_orgao SET objeto = objeto || ' ' || %s, situacao = %s, amparo_legal = %s", (PESSOA, PESSOA, PESSOA))
        con.execute("UPDATE documento_da_compra SET titulo = 'doc ' || %s", (PESSOA,))
        con.execute("UPDATE parte_do_documento_da_compra SET titulo = 'parte ' || %s, texto = %s || chr(10) || texto", (PESSOA, PESSOA))
        con.execute("UPDATE texto_do_documento_da_compra SET texto = 'berimbau ' || %s || ' ' || texto", (PESSOA,))
        con.execute("INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, total_de_itens, valor_total, lido_em, conferido_em) "
                    "VALUES ('PCA-TESTE/2026', '18715508000131', 2026, 1, 0, '2026-12-24', '2026-12-24')")
        con.execute("INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, descricao, categoria, valor_total, data_desejada, lido_em) "
                    "VALUES ('PCA-TESTE/2026', 1, '18715508000131', 2026, %s, 'Material', 10, '2026-05-10', '2026-12-24')", (f"berimbau {PESSOA}",))
        con.execute("INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, objeto, valor, fornecedor_cnpj, fornecedor, assinada_em, copiado_em, "
                    "atualizado_em) VALUES ('tce_mg', 'CT-1', '18715508000131', %s, 1, '12345678909', %s, '2026-03-02', '2026-12-24T10:00:00-03:00', '2026-12-24T10:00:00-03:00')",
                    (f"berimbau {PESSOA}", f"JOANA DE TESTE {CPF}"))
    novo = processo_da_compra.abrir(con, usuarios["saude"], sistema="edital-com-ia", secretaria="saude", referencia="2026/2", titulo=f"café {PESSOA}")["id"]
    etapas = [linha["slug"] for linha in con.execute("SELECT slug FROM etapa_do_processo ORDER BY passo").fetchall()]
    processo_da_compra.avancar(con, usuarios["saude"], novo, para_etapa=etapas[2])
    processo_da_compra.devolver(con, usuarios["saude"], novo, para_etapa=etapas[1], motivo=PESSOA)
    return {"processo": novo, "saude": usuarios["saude"], "central": usuarios["central"], "cafe": compras["cafe"]}


def test_as_leituras_do_banco_cheio_de_cpf_saem_limpas(con, cheio):  # noqa: F811
    u, p, cafe = cheio["central"], cheio["processo"], cheio["cafe"]
    compras_banco.executar(con, "compras_para_escolher.escolher", {
        "usuario_id": cheio["saude"], "processo_id": p, "tipo": TR, "origem": "contagem", "mostradas": [cafe], "chave_compra": cafe,
        "texto_buscado": f"café {PESSOA}"})
    pedidos = [
        ("busca.buscar", {"usuario_id": u, "q": "berimbau"}), ("base_de_leitura.buscar", {"usuario_id": u, "tipo": TR, "objeto": f"café torrado e moído {PESSOA}"}),
        ("base_de_leitura.buscar", {"usuario_id": u, "tipo": TR, "objeto": "café torrado e moído", "candidatas_do_juiz": True}),
        ("compras_para_escolher.candidatas", {"usuario_id": u, "tipo": TR, "objeto": f"café torrado {PESSOA}"}),
        ("compras_para_escolher.modelo", {"usuario_id": cheio["saude"], "processo_id": p, "tipo": TR}),
        ("compras_para_escolher.mostradas", {"usuario_id": cheio["saude"], "processo_id": p, "tipo": TR}),
        ("partes_do_documento_da_compra.buscar", {"usuario_id": u, "chave_compra": cafe}), ("processo.listar", {"usuario_id": cheio["saude"]}),
        ("processo.ler", {"usuario_id": cheio["saude"], "processo_id": p}), ("acesso.processos", {"usuario_id": cheio["saude"], "sistema": "edital-com-ia"}),
        ("vetor_de_sentido.pendentes", {}),
        *(("leitura.pagina", {"conjunto": c}) for c in ("compras", "documentos", "itens_do_plano", "contratos"))]
    for op, argumentos in pedidos:
        r = compras_banco.executar(con, op, argumentos)
        _limpo(r)
        assert "Joana" in json.dumps(r, ensure_ascii=False, default=str), op      # o texto da pessoa chegou, só que sem o número
    pedido = compras_banco.executar(con, "compras_para_escolher.pedido", {"usuario_id": cheio["saude"], "processo_id": p, "tipo": TR})
    assert CPF in pedido["texto"] and CPF in pedido["estado"]["escolha"]["texto_buscado"]      # o servidor relê o que digitou
    _limpo({**pedido, "texto": "", "estado": {**pedido["estado"], "escolha": {**pedido["estado"]["escolha"], "texto_buscado": ""}}})
    assert CPF in con.execute("SELECT texto FROM parte_do_documento_da_compra LIMIT 1").fetchone()["texto"]      # o guardado não muda


def test_as_paginas_da_tela_saem_limpas_menos_a_caixa_do_pedido(cheio, site):  # noqa: F811
    for rota, consulta in (("/processos", ""), ("/busca", "q=berimbau"), ("/fornecedores", ""), ("/", "")):
        r = consultar(site.fonte, rota, consulta, site.sessao)
        assert r["statusCode"] == 200, rota
        _limpo(r["body"])
    corpo = site.abrir(f"processo={cheio['processo']}&tipo={TR}")["body"]
    assert "Começo do documento" in corpo
    _limpo(re.sub(r'<textarea.*?</textarea>|<input type="hidden" name="(?:texto|lista)"[^>]*>', "", corpo, flags=re.S))
    inteira = site.so_abrir(f"processo={cheio['processo']}&tipo={TR}")["body"]
    assert any(CPF in caixa for caixa in re.findall(r"<textarea.*?</textarea>", inteira, re.S))


def test_a_tela_so_fala_com_o_banco_pela_porta():
    for nome in ("tela_do_piloto.py", "tela_compras_parecidas.py", "fornecedores_na_tela.py", "tela_visual.py"):
        assert ".execute(" not in (RAIZ / "contato" / nome).read_text(encoding="utf-8"), nome


# ---------- a função dos outros órgãos

@pytest.mark.parametrize("op", sorted(entrega_do_edital_de_fora.CAMPOS))
def test_toda_operacao_dos_outros_orgaos_sai_limpa_e_o_log_tambem(op, monkeypatch, capsys):
    resultado = {"situacao": "entregue", "motivo": PESSOA, "texto": PESSOA, "compras": [{"chave": "k", "objeto": PESSOA}], "contratos": [{"objeto": PESSOA}],
                 "ha_mais": False, "tempos_ms": {}, "documento": {"titulo": PESSOA}}
    for nome in ("sugerir", "texto", "adiantar", "conferidas", "contratos_da_empresa"):
        monkeypatch.setattr(entrega_do_edital_de_fora, nome, lambda *a, **k: resultado)
    r = entrega_do_edital_de_fora.handler({"op": op})
    assert r["ok"] is True and "•" in json.dumps(r, ensure_ascii=False)
    _limpo(r)
    _limpo("".join(capsys.readouterr()))


# ---------- o que vai ao modelo

# quem fala com um modelo, e onde a regra entra. Arquivo novo que chame um modelo tem de entrar aqui
FALAM_COM_MODELO = {
    "contato/juiz_da_base_de_leitura.py": "pergunta passa a regra", "contato/vetor_de_sentido.py": "texto_do_vetor passa a regra",
    "contato/classificador_das_decisoes.py": "pedido passa a regra", "contato/tela_do_piloto.py": "só pelo juiz e pelo vetor",
    "contato/copias_do_sentido.py": "só o toque, sem texto", "contato/nuvem.py": "só o transporte",
    "contato/modelo.py": "da venda, fora do sistema de compras", "contato/fontes/pncp_assinatura.py": "da captação, fora do sistema de compras",
    "contato/fontes/portal_prefeitura.py": "da captação, fora do sistema de compras", "carga_mapa/rota_do_modelo.py": "da captação, fora do sistema de compras",
    "carga_mapa/leitura_do_modelo.py": "da captação, fora do sistema de compras",
    "contato/lambdas/redator.py": "toda chamada passa a regra, em EscritorDaChavePaga"}


def test_nenhum_arquivo_novo_fala_com_um_modelo_sem_entrar_na_lista():
    sinais = re.compile(r"api\.anthropic\.com|messages\.create|funcao_do_modelo|invocar_modelo|bedrock-runtime")
    achados = {str(a.relative_to(RAIZ)) for pasta in ("contato", "carga_mapa") for a in (RAIZ / pasta).rglob("*.py") if sinais.search(a.read_text(encoding="utf-8"))}
    assert achados == set(FALAM_COM_MODELO)


@pytest.mark.parametrize("cpf", FORMAS)
def test_o_modelo_nao_le_o_cpf_do_pedido_nem_das_compras(cpf, monkeypatch):
    texto, enviados = f"café para Joana {cpf}", []
    enviados.append(juiz.corpo(texto, [{"numero": 1, "chave_compra": "k", "objeto": texto}], juiz.SISTEMA_COM_PARECIDA))
    enviados.append(classificador_das_decisoes.pedido(texto, "claude-haiku-5-5"))

    def modelo(funcao, evento, **_):
        enviados.append(evento)
        raise nuvem.NuvemErro("fora do ar")
    monkeypatch.setattr(vetor_de_sentido, "funcao_do_modelo", lambda: "f")
    with pytest.raises(nuvem.NuvemErro):
        vetor_de_sentido.calcular_um(texto, modelo)
    pagina.buscar_de_fora(texto, "funcao", "edital", None, modelo)

    def do_redator(**pedido):
        enviados.append(pedido)
        raise redator.ServicoForaDoAr("fora do ar")
    cliente = SimpleNamespace(api_key="x", messages=SimpleNamespace(stream=do_redator))
    escritor = na_nuvem.EscritorDaChavePaga(lambda: cliente, SimpleNamespace(documento="", gravar=lambda **_: None), lambda: 900.0)
    with pytest.raises(redator.ServicoForaDoAr):
        escritor.escrever(texto, texto, tarefa="redacao_escreve")
    assert len(enviados) == 5
    for enviado in enviados:
        assert "café para joana" in json.dumps(enviado, ensure_ascii=False).lower()
        _limpo(enviado)


def test_a_busca_de_fora_limpa_o_pedido_que_chega_direto():
    vistos = []
    entrega_do_edital_de_fora.sugerir(f"café {PESSOA}", buscar=lambda objeto, registro: vistos.append(objeto) or [])
    assert vistos and vistos[0].startswith("café Joana")
    _limpo(vistos)


# ---------- o que vai a log

COM_LOG = ("tela_do_piloto", "tela_compras_parecidas", "fornecedores_na_tela", "entrega_do_edital_de_fora", "deposito_de_um_dia", "leitura_de_imagem",
           "leitor_da_noite", "copias_do_sentido", "documentos_da_compra", "documentos_da_compra_leitor", "compras_leitor", "base_de_leitura",
           "busca_do_piloto", "compras_para_escolher", "processo_da_compra", "numeros_em_duvida", "partes_no_banco", "vetor_de_sentido",
           "juiz_da_base_de_leitura", "leitura_do_piloto", "fila_da_leitura_de_imagem", *(f"lambdas/{a.stem}" for a in (RAIZ / "contato/lambdas").glob("compras_*.py")))


@pytest.mark.parametrize("nome", COM_LOG)
def test_todo_aviso_de_log_passa_pela_porta(nome):
    arvore = ast.parse((RAIZ / f"contato/{nome}.py").read_text(encoding="utf-8"))
    for n in ast.walk(arvore):
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "print" and n.args:
            assert all(isinstance(a, ast.Constant) or getattr(getattr(a, "func", None), "id", "") == "para_o_log" for a in n.args), f"{nome}:{n.lineno}"


def test_o_erro_e_o_aviso_saem_sem_cpf():
    _limpo(falha("x", ValueError(PESSOA)))
    _limpo(porta_do_cpf.para_o_log(f"[tela] {PESSOA}"))


# ---------- o corte vem depois da regra: o CPF que começa antes do corte e acaba depois dele não deixa pedaço

NUMEROS = [CPF, CPF.replace(".", " ").replace("-", " "), "12345678909"]
_DO_CPF = re.compile(r"1234|123[ .]4|(?<!\d)12?3?\s?\Z")


def _cortados(tamanho: int):
    """O texto comprido com um CPF sem a palavra CPF antes, em cada posição em que o corte cai dentro dele."""
    for numero in NUMEROS:
        for dentro in range(1, len(numero)):
            yield (("palavra da Joana de Teste " * (tamanho // 20 + 1))[:tamanho - dentro - 1] + " " + numero + " e mais palavras no fim do texto").replace("\n", " ")


def _sem_pedaco(saida: str) -> None:
    assert "palavra" in saida and not _DO_CPF.search(saida), saida[-60:]


def _estoura(texto):
    def chamada(*_, **__):
        raise nuvem.NuvemErro(texto)
    return chamada


CORTES = {
    "a porta": (300, lambda t: porta_do_cpf.corta_sem_cpf(t, 300)),
    "o texto que o banco guardou cortado": (400, lambda t: resposta_sem_cpf({"linha": t[:400]}, "documentos_da_compra.citacoes")["linha"]),
    "o titulo que o banco guardou cortado": (120, lambda t: resposta_sem_cpf([{"titulo": t[:120]}], "leitura_de_imagem.saidas")[0]["titulo"]),
    "o titulo da parte": (160, lambda t: resposta_sem_cpf({"titulo_da_parte": t[:160]}, "base_de_leitura.buscar")["titulo_da_parte"]),
    "o titulo do documento na busca geral": (120, lambda t: busca_do_piloto._titulo_do_documento(t[:120])),
    "o motivo da parte": (60, lambda t: porta_do_cpf.corta_sem_cpf(t, 60)),
    "o vetor": (vetor_de_sentido.TAMANHO_MAXIMO_DO_TEXTO, vetor_de_sentido.texto_do_vetor),
    "o erro devolvido": (480, lambda t: falha("x", ValueError(t))["erro"]),
    "o erro da funcao dos outros orgaos": (300, lambda t: _erro_dos_outros_orgaos(t)),
    "o erro da busca de fora": (300, lambda t: _erro_da_busca(t)),
    "o erro do vetor": (200, lambda t: tela.vetor_do_pedido("café", _estoura(t), lambda: 1e12)[1]["erro"]),
}


def _erro_dos_outros_orgaos(texto):
    with pytest.MonkeyPatch.context() as m:
        m.setattr(entrega_do_edital_de_fora, "contratos_da_empresa", _estoura(texto))
        return entrega_do_edital_de_fora.handler({"op": entrega_do_edital_de_fora.OP_CONTRATOS})["erro"]


def _erro_da_busca(texto):
    with pytest.raises(entrega_do_edital_de_fora.BuscaFalhou) as erro:
        entrega_do_edital_de_fora.busca_na_captacao("café", invocar=_estoura(texto), funcao="f")
    return str(erro.value)


@pytest.mark.parametrize("onde", CORTES)
def test_o_corte_dentro_do_cpf_nao_deixa_pedaco(onde):
    tamanho, corta = CORTES[onde]
    for texto in _cortados(tamanho):
        _sem_pedaco(corta(texto))


def test_o_pedido_comprido_vai_sem_pedaco_de_cpf_ao_modelo_e_a_pagina():
    n = pagina.TAMANHO_DO_TEXTO
    for texto in _cortados(n):
        p = {"tipo": TR, "processo": {"id": 1}, "estado": {"motivo": None, "situacao": "perguntar", "escolha": None}}
        for digitado in (texto[:n], " ".join(texto[:n].split())):      # o formulário tira o espaço que sobrou no fim
            pg = pagina._Pagina("", "s", 1, {"token": "t"}, p, digitado, None)
            _sem_pedaco(pg.texto_para_fora)
            assert pg.texto == digitado and f'value="{digitado}"' in pg.escondidos("buscar", texto=pg.texto)      # a caixa fica como ele digitou
    curto = pagina._Pagina("", "s", 1, {"token": "t"}, p, "café, 12", None)
    assert curto.texto_para_fora == "café, 12"


def test_o_pedido_comprido_pela_pagina_inteira(cheio, site, monkeypatch):  # noqa: F811
    enviados = []
    monkeypatch.setattr(tela, "vetor_do_pedido", lambda objeto: enviados.append(objeto) or (None, {}))
    monkeypatch.setattr(tela, "julgar_candidatas", lambda objeto, candidatas, **_: enviados.append(objeto) or {"escolha": None, "custo_usd": 0.0})
    # no pedido comprido só entra a compra que tem um dos nomes que o modelo disse, e a pergunta deles também leva o texto para fora
    monkeypatch.setattr(tela, "adiantar_os_nomes", lambda objeto, fonte=None: enviados.append(objeto) or (lambda espera=False: {"nomes": ["café"], "comum": None, "custo_usd": 0.0}))
    site.ligar_a_busca_de_fora()
    for texto in list(_cortados(pagina.TAMANHO_DO_TEXTO))[::4]:
        espera = site.so_abrir(f"processo={cheio['processo']}&tipo={TR}")["body"]
        lista = site.enviar(espera, acao="buscar", texto="café " + texto[5:], qual=-1)["body"]
        frase = re.search(r'class="lista-antiga"[^>]*>(.*?)</p>', lista, re.S)
        _sem_pedaco(frase[1].rstrip("”.\n "))
        site.enviar(lista, acao="de_fora")
    enviados += [evento["objeto"] for _, evento in site.pedidos if "objeto" in evento]
    assert len(enviados) >= 20
    for enviado in enviados:
        _sem_pedaco(enviado)


def test_o_objeto_da_escolha_e_o_do_juiz_sao_cortados_depois_da_regra(con, cheio):  # noqa: F811
    errado = "CPF: 123 IDA 45 67"      # só a regra do CPF mal lido o reconhece
    for dentro in range(1, len(errado)):
        objeto = "Aquisição de café torrado e moído " + ("palavra " * 60)[:400 - dentro - 35] + " " + errado + " fim"
        with db.escrever(con):
            con.execute("UPDATE compra_publicada_do_orgao SET objeto = %s WHERE chave_origem = %s", (objeto, cheio["cafe"]))
        r = compras_banco._executar(con, "base_de_leitura.buscar", {"usuario_id": cheio["central"], "tipo": TR, "objeto": "café torrado", "candidatas_do_juiz": True})
        compras_banco.executar(con, "compras_para_escolher.escolher", {
            "usuario_id": cheio["saude"], "processo_id": cheio["processo"], "tipo": TR, "origem": "contagem", "mostradas": [cheio["cafe"]],
            "chave_compra": cheio["cafe"], "texto_buscado": "café"})
        with db.escrever(con):
            con.execute("SELECT set_config('app.papel', 'carga', false)")
        do_juiz = next(c["objeto"] for c in r["juiz"]["candidatas"] if c["chave_compra"] == cheio["cafe"])
        assert len(do_juiz) == 400 and not re.search(r"\d", do_juiz), do_juiz[-40:]


def test_nenhum_erro_e_cortado_antes_da_regra():
    """`str(erro)[:200]` corta primeiro. O certo é para_o_log(erro)[:200], ou corta_sem_cpf para o texto."""
    antes = re.compile(r"\bstr\((?:erro|falha|motivo|mensagem|e)\)\[:|\bleft\((?:\w\.)?(?:objeto|titulo|texto|linha|descricao), \d")
    for nome in (*COM_LOG, "nuvem", "chamadas_de_ia", "compras_contratos", "orgaos_do_cliente", "classificador_das_decisoes"):
        assert not antes.search((RAIZ / f"contato/{nome}.py").read_text(encoding="utf-8")), nome


# ---------- os achados da conferência de 24/12/2026

A, B, C, D = "123", "456", "789", "09"
UM_A_UM = " ".join(f"{A}.{B}.{C}-" + D)
COMECOS = ["CPF nº", "CPF sob o nº.", "CPF:", "CPF/MF sob o nº", "CPF do responsável legal:", "Joana de Teste,", "inscrito no CPF sob o\nnº",
           "portadora do documento", "representante legal, CPF n.º", "CPF", "Joana de Teste -"]


def _quebras():
    """As 781 combinações do conferente: 11 começos, a linha seguinte com 10 recuos e 7 lugares da quebra, e o um a um sem quebra."""
    for comeco in COMECOS:
        yield f"{comeco} {UM_A_UM}"
        for recuo in (0, 1, 2, 3, 4, 6, 8, 10, 16, 24):
            q = "\n" + " " * recuo
            for numero in (f"{q}{A}.{B}.{C}-" + D, q + A + B + C + D, q + UM_A_UM, f" {A}.{q}{B}.{C}-" + D, f" {A}.{B}.{q}{C}-" + D, f" {A}.{B}.{C}-{q}" + D,
                           f"{q}{A}.{B}.{C}-{q}" + D):
                yield comeco + numero


def test_o_cpf_certo_some_com_a_quebra_de_linha_e_escrito_um_a_um():
    casos = list(_quebras())
    a_vista = [c for c in casos if re.search(r"\d", porta_do_cpf.texto_sem_cpf(f"Joana, inscrita no {c}, residente em Contagem"))]
    assert len(casos) == 781 and a_vista == []


@pytest.mark.parametrize("sinal", ["\u2212", "\u00ad", "\u200b", "\u00b7", "_", "-", "\u2013"])
def test_o_cpf_certo_some_com_outro_sinal_no_lugar_do_traco(sinal):
    for antes in ("CPF ", "CPF: ", "portador do documento ", "Joana de Teste, "):
        for numero in (f"{A}.{B}.{C}{sinal}{D}", sinal.join((A, B, C, D))):
            assert not re.search(r"\d", porta_do_cpf.texto_sem_cpf(f"Contratada: {antes}{numero}, residente")), (antes, numero)


def test_a_quebra_e_o_um_a_um_nao_apagam_outros_numeros_nem_travam():
    for texto in ("itens 1 2 3 4 5 6 7 8 9 1 0", "123\n   456\n   789\n   01", "lote 1 2 3 4 5 6 7 8 9 0 9 7", "1.\n2.\n3.\n4."):
        assert porta_do_cpf.texto_sem_cpf(texto) == texto
    inicio = time.process_time()
    for texto in ("123" + "\n" * 50_000, ("123" + " " * 50 + "\n") * 2_000, "1 " * 50_000, "123.456.789" + " " * 50_000):
        porta_do_cpf.texto_sem_cpf(texto)
        porta_do_cpf.ponta_do_corte(texto)
    assert time.process_time() - inicio < 20


@pytest.mark.parametrize("fim", [" ", "\u2013", " - ", "-\n"])
@pytest.mark.parametrize("primeira", ["Contratada: Joana de Teste, 12/05/2026, residente em Contagem", "Contratada: Joana de Teste, residente em Contagem",
                                      f"Contratada: Joana de Teste, CPF {A}.{B}.{C[:2]} - {D}, residente em Contagem"])
def test_a_segunda_leitura_nao_mostra_os_nove_primeiros_do_cpf(primeira, fim):
    segunda = f"Contratada: Joana de Teste, CPF {A}.{B}.{C}{fim}{D}, residente em Contagem"
    conferencia = {"arquivo_sha256": "0" * 64, "paginas_conferidas": [{"pagina": 1, "inicio": 0, "fim": len(primeira)}], "paginas_pendentes": [],
                   "paginas_sem_conferencia": [], "numeros": [{"pagina": 1, **n} for n in conferencia_dos_numeros.divergencias(primeira, segunda)]}
    numeros_em_duvida.conferir_o_formato(conferencia, primeira)
    lidos = numeros_em_duvida.com_trecho(conferencia, primeira)
    assert lidos and not re.search(r"\d{3}", " ".join(str(n[c] or "") for n in lidos for c in ("primeira", "segunda", "trecho")).replace("2026", ""))


# descrições do catálogo federal na forma das que perdiam a referência do fabricante, e uma de cada tamanho que a regra apagava
DO_CATALOGO = ["ARRUELA LISA, REFERÊNCIA: 12345678911", "CORRENTE MOTOSSERRA, REFERÊNCIA FABRIL: 36890000098", "PEÇA, FABRICANTE: 12345678911",
               "PEÇA, CÓDIGO REFERÊNCIA:12345678909", *(("PAPEL SULFITE " * 200)[:n - 11] + " FORMATO: A4"[-11:] for n in (80, 120, 160, 200, 300, 400, 500, 600, 2000))]


@pytest.mark.parametrize("descricao", DO_CATALOGO)
def test_a_descricao_do_catalogo_e_a_referencia_do_fabricante_ficam(descricao):
    item = {"tipo": "material", "codigo": 1, "descricao": descricao}
    r = {"encaixes": [{"texto": "t", "item": item, "alternativas": [item]}]}
    assert resposta_sem_cpf(r, "pedido.encaixar") == r and resposta_sem_cpf({"itens": [item]}, "catalogo.buscar") == {"itens": [item]}
    if "12345678909" not in descricao:      # no título do processo o CPF certo some, e a referência que não é um fica
        assert resposta_sem_cpf({"processos": [{"titulo": descricao}]}, "processo.listar") == {"processos": [{"titulo": descricao}]}


def test_o_fim_do_texto_so_some_no_campo_que_o_banco_corta():
    for n in (80, 120, 160, 200, 300, 400, 500, 600, 2000):
        texto = ("palavra " * 300)[:n - 3] + " 44"
        for op in compras_banco.OPERACOES:
            cortes = porta_do_cpf.CORTES_GUARDADOS.get(op, {})
            r = resposta_sem_cpf({c: texto for c in ("titulo", "nome", "descricao", "objeto", "linha", "orgao", "trecho")}, op)
            assert {c for c, v in r.items() if v != texto} == {c for c in r if n in cortes.get(c, ())}, (op, n)
    assert not any(op.startswith(("processo.", "acesso.", "pedido.", "catalogo.")) for op in porta_do_cpf.CORTES_GUARDADOS)


@pytest.mark.parametrize("tamanho", [499, 500])
def test_o_pedido_guardado_cortado_nao_mostra_o_comeco_do_cpf_ao_redator(tamanho):
    """O corte em 500 que cai num espaço deixa 499, porque a gravação tira o espaço do fim."""
    for texto in _cortados(tamanho):
        escolha = {"texto_buscado": texto[:tamanho]}
        r = resposta_sem_cpf({"tipo": TR, "situacao": "escolhida", "escolha": escolha, "partes": []}, "compras_para_escolher.modelo")
        _sem_pedaco(r["escolha"]["texto_buscado"])
        assert resposta_sem_cpf({"estado": {"escolha": escolha}}, "compras_para_escolher.pedido")["estado"]["escolha"] == escolha      # a caixa dele


# ---------- todo corte de texto que vai ao banco, e por onde o campo sai

LIMPO = "a regra passa antes do corte"
NADA = "não é texto de documento nem de pessoa"
BASE, MODELO, PARTES, PAGINA = "base_de_leitura.buscar", "compras_para_escolher.modelo", "partes_do_documento_da_compra.buscar", "leitura.pagina"
IMAGEM = ("leitura_de_imagem.pendentes", "leitura_de_imagem.saidas")
TITULO_DA_PARTE = [(BASE, "titulo_da_parte"), (MODELO, "titulo"), (PARTES, "titulo")]
# (arquivo, corte): as saídas que devolvem o campo cortado, ou por que ele não precisa delas
GRAVAM_CORTADO = {
    ("documentos_da_compra", "MAXIMO_DO_TITULO"): [(BASE, "titulo_do_documento"), (PAGINA, "titulo"), *((op, "titulo") for op in IMAGEM)],
    ("documentos_da_compra", "MAXIMO_DO_MOTIVO"): [(PAGINA, "motivo"), (PAGINA, "lista_motivo")],
    ("documentos_da_compra", "400"): [("documentos_da_compra.citacoes", "linha"), (PAGINA, "linha")],
    ("referencia_ao_plano", "MAXIMO_DA_LINHA"): [("documentos_da_compra.citacoes", "linha"), (PAGINA, "linha")],
    ("documentos_da_compra", "MAXIMO_DO_TEXTO"): "o texto inteiro só sai na segunda leitura da imagem, que está em FORA. A busca mostra um pedaço dele",
    ("leitura_de_imagem", "MAXIMO_DO_TEXTO"): "é o mesmo texto de documentos_da_compra",
    ("partes_no_banco", "MAXIMO_DO_TITULO"): TITULO_DA_PARTE, ("bordas_do_documento", "MAXIMO_DO_TITULO"): TITULO_DA_PARTE,
    ("partes_no_banco", "MAXIMO_DO_MOTIVO"): [(PARTES, "motivo")], ("partes_no_banco", "MAXIMO_DO_TEXTO_DA_PARTE"): [(MODELO, "texto"), (PARTES, "texto")],
    ("compra_de_fora", "MAXIMO_DO_OBJETO"): [(BASE, "objeto"), (PAGINA, "objeto")],
    ("compra_de_fora", "200"): [(op, campo) for op in (BASE, PAGINA) for campo in ("orgao", "unidade")],
    ("tela_compras_parecidas", "TAMANHO_DO_TEXTO"): [(MODELO, "texto_buscado")],
    ("documentos_da_compra", "120"): LIMPO, ("compras_para_escolher", "400"): LIMPO, ("compras_para_escolher", "200"): LIMPO,
    ("compras_para_escolher", "TAMANHO_DO_COMECO"): LIMPO, ("orgaos_do_cliente", "160"): LIMPO, ("fila_da_leitura_de_imagem", "MAXIMO_DO_RESULTADO"): LIMPO,
    ("tela_compras_parecidas", "TAMANHO_DO_OBJETO"): LIMPO,
    ("tela_compras_parecidas", "200"): LIMPO, ("tela_compras_parecidas", "80"): LIMPO, ("tela_compras_parecidas", "160"): LIMPO,
    ("compras_da_copia", "orgaos_do_cliente.TAMANHO_DO_TEXTO"): "só sai na pista do órgão, cortada em 160 depois da regra",
    ("compras_para_escolher", "TAMANHO_DO_TEXTO[1]"): "não corta o que grava: recusa o comprido. A saída é a caixa do próprio servidor",
    ("processo_da_compra", "TAMANHO_DO_TITULO"): "o fim do título é a medida ou o código do produto do catálogo",
    ("documentos_da_compra", "80"): NADA, ("documentos_da_compra", "64"): NADA, ("documentos_da_compra", "60"): NADA, ("partes_no_banco", "MAXIMO_DA_VERSAO"): NADA,
    ("documentos_da_compra", "MAXIMO_DE_PALAVRAS_NOVAS"): NADA, ("compra_de_fora", "80"): NADA, ("compra_de_fora", "120"): NADA, ("compra_de_fora", "300"): NADA,
    ("fila_da_leitura_de_imagem", "60"): NADA, ("leitura_de_imagem", "MAXIMO_NO_ZIP"): NADA, ("referencia_ao_plano", "MAXIMO_NO_ZIP"): NADA,
    ("leitura_de_imagem", "300"): LIMPO, ("leitura_de_imagem", "120"): LIMPO,
}


def _cortes_do_codigo() -> set[tuple[str, str]]:
    """Cada [:N] e cada _texto(..., N) dos arquivos que gravam texto, com N de 60 para cima ou uma constante de tamanho."""
    achados = set()
    for nome in {arquivo for arquivo, _ in GRAVAM_CORTADO}:
        for n in ast.walk(ast.parse((RAIZ / f"contato/{nome}.py").read_text(encoding="utf-8"))):
            corte = None
            if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Slice) and n.slice.lower is None:
                corte = n.slice.upper
            elif isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("_texto", "_texto_ou_nulo", "corta_sem_cpf") and len(n.args) > 1:
                corte = n.args[-1]
            if isinstance(corte, ast.Constant) and isinstance(corte.value, int) and corte.value >= 60 or corte is not None and re.match(r"(\w+\.)?(MAXIMO|TAMANHO|CORTE)", ast.unparse(corte)):
                achados.add((nome, ast.unparse(corte)))
    return achados


def test_todo_corte_que_vai_ao_banco_esta_na_porta():
    """O corte novo reprova até entrar na lista, e a lista exige a operação, o campo e o tamanho em CORTES_GUARDADOS."""
    assert _cortes_do_codigo() == set(GRAVAM_CORTADO)
    for (arquivo, corte), saidas in GRAVAM_CORTADO.items():
        if isinstance(saidas, str):
            continue
        tamanho = int(corte) if corte.isdigit() else getattr(importlib.import_module(f"contato.{arquivo}"), corte)
        for op, campo in saidas:
            assert op in compras_banco.OPERACOES and tamanho in porta_do_cpf.CORTES_GUARDADOS[op].get(campo, ()), (arquivo, corte, op, campo)
    assert busca_do_piloto.TAMANHO_DO_TITULO_GUARDADO == documentos_da_compra.MAXIMO_DO_TITULO
