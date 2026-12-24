"""Nenhuma saída do sistema de compras mostra CPF (contato/porta_do_cpf.py). Todo CPF daqui é inventado.

O teste percorre as operações da função do banco e da função dos outros órgãos, as rotas da tela, o que vai ao modelo e o que vai a log. A saída
nova que nascer sem a regra reprova aqui, e a exceção nova só passa quando entra na lista deste arquivo."""
from __future__ import annotations

import ast
import json
import re
import time
from pathlib import Path

import pytest

from contato import busca_do_piloto, classificador_das_decisoes, conferencia_dos_numeros, db, entrega_do_edital_de_fora, nuvem, numeros_em_duvida, porta_do_cpf, processo_da_compra, vetor_de_sentido
from contato import juiz_da_base_de_leitura as juiz
from contato import tela_compras_parecidas as pagina
from contato import tela_do_piloto as tela
from contato.cpf_no_texto import OCULTO, cpf_mal_lido_com_bolinhas
from contato.lambdas import compras_banco, falha
from contato.porta_do_cpf import CAMPOS_FORA, CODIGOS, FORA, resposta_sem_cpf
from tests.test_compras_para_escolher import TR, compras, con, processo, site, usuarios  # noqa: F401 - as fixtures
from tests.test_tela_do_piloto import consultar

RAIZ = Path(__file__).resolve().parents[1]
CPF = "123.456.789-" + "09"
FORMAS = [CPF, CPF.replace(".", " "), "12345678909", "CPF: 12345678911", "CPF: 123 IDA 45 67", "CPF 123.4a6.789-09"]
PESSOA = f"Joana CPF {CPF} e Rosa CPF: 123 IDA 45 67 de Teste"
VAZOU = re.compile(r"123.?456.?789|123.?4a6|\b45 67\b|12345678911")
CODIGO = (RAIZ / "contato/lambdas/compras_banco.py").read_text(encoding="utf-8")


def _limpo(saida) -> None:
    escrito = saida if isinstance(saida, str) else json.dumps(saida, ensure_ascii=False, default=str)
    achou = VAZOU.search(escrito)
    assert not achou, escrito[max(0, achou.start() - 120):achou.end() + 40]


# ---------- as exceções são só estas. Mexer aqui é decidir que uma saída pode mostrar CPF

def test_as_excecoes_sao_so_as_combinadas():
    assert set(FORA) == {"leitura_de_imagem.paginas_pendentes", "exigencias.textos"} and all(FORA.values())
    assert {op: set(c) for op, c in CAMPOS_FORA.items()} == {
        "compras_para_escolher.pedido": {"texto", "texto_buscado"}, "pedido.encaixar": {"texto", "descricao"}, "catalogo.buscar": {"descricao"},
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
    for nome in ("sugerir", "texto", "adiantar", "contratos_da_empresa"):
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
    "carga_mapa/leitura_do_modelo.py": "da captação, fora do sistema de compras"}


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
    assert len(enviados) == 4
    for enviado in enviados:
        assert "café para Joana" in json.dumps(enviado, ensure_ascii=False)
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
    monkeypatch.setattr(tela, "julgar_candidatas", lambda objeto, candidatas: enviados.append(objeto) or {"escolha": None, "custo_usd": 0.0})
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
