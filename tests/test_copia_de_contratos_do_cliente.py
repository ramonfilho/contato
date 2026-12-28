"""A cópia noturna dos contratos do cliente para o banco do piloto de compras (passos 7 e 8, 18/12/2026).

Dois bancos de teste: um faz o papel da captação (instância venda, com a tabela comum publicacao e a comparação entre
fontes) e outro o do piloto (instância compras, com a migração 0006). As duas fontes têm nome inventado."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from contato import comparacao_entre_fontes as peca
from contato import compras_contratos, config, contratos_do_cliente, db
from contato.lambdas import EventoInvalido, banco, compras_banco
from tests import migracoes_reservadas

RAIZ = Path(__file__).resolve().parent.parent
A, B = "fonte_a", "fonte_b"
CNPJ = "18715508000131"
OUTRO_CNPJ = "99999999000199"
FORNECEDOR = "11222333000181"
CLIENTE = {"cnpjs": [CNPJ], "ibge": "3118601"}


def ao_piloto_de(piloto, gravar=None):
    """A função do banco do piloto de mentira: a lista de órgãos (que mora no banco) e a gravação dos contratos."""
    def ao_piloto(op, argumentos):
        if op == "orgaos_do_cliente.listar":
            return {"cnpjs": [CNPJ]}
        if op == "orgaos_do_cliente.classificar":  # as compras da lista têm teste próprio (tests/test_compras_pela_lista_da_captacao.py)
            return {"orgaos_novos": 0}
        if op == "compras_do_cliente.gravar":
            return {"novas": 0, "mudadas": 0, "iguais": 0, "de_fora_mudadas": 0}
        if op in ("copia.conferir", "contratos_do_cliente.marcar_copia"):  # as duas de verdade, no banco do piloto de teste
            return compras_banco.executar(piloto, op, argumentos)
        if gravar:
            gravar()
        return compras_contratos.gravar_lidos(piloto, argumentos["contratos"], argumentos["ligacoes"])
    return ao_piloto


@pytest.fixture()
def captacao(banco_url, monkeypatch):
    monkeypatch.setattr(peca, "PARES", ((A, B),))
    con = db.conectar("venda", banco_url)
    yield con
    con.close()


@pytest.fixture()
def pasta_do_piloto(tmp_path):
    """A 0001 do piloto, a 0006 renomeada para 0002 e a coluna da chave da compra (0009) como 0003, para a numeração fechar sem as migrações das outras peças."""
    origem = RAIZ / "contato" / "migracoes_compras"
    pasta = tmp_path / "migracoes_compras"
    pasta.mkdir()
    for arquivo in origem.glob("0001_*.sql"):
        shutil.copy(arquivo, pasta / arquivo.name)
    for arquivo in origem.glob("0006_*.sql"):
        shutil.copy(arquivo, pasta / arquivo.name.replace("0006_", "0002_"))
    (pasta / "0003_chave_da_compra.sql").write_text("ALTER TABLE contrato_do_cliente ADD COLUMN chave_da_compra TEXT;\n", encoding="utf-8")  # a parte da 0009 que este arquivo usa
    return pasta


@pytest.fixture()
def piloto(novo_banco_url, pasta_do_piloto):
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=pasta_do_piloto)
    yield con
    con.close()


def contrato(con, fonte, chave, cnpj=CNPJ, ibge=None, valor=1000.0, objeto="SISTEMA DE OUVIDORIA", unidade="Saude",
             codigo="7", fim="2026-12-31", fim_aditivos=None, rescindido=None, rescindido_em=None, aditivos=None,
             link=None, assinada_em="2026-01-10", cancelada=0):
    agora = db.agora_iso()
    with db.escrever(con):
        con.execute(
            "INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, unidade_codigo, unidade, ibge, "
            "fornecedor_cnpj, objeto, valor_final, assinada_em, vigencia_fim, fim_da_vigencia_nos_aditivos, aditivos, "
            "rescindido, rescindido_em, link_fonte, cancelada, lido_em, atualizado_em) "
            "VALUES (%s, %s, 'contrato', %s, 'PREFEITURA', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (fonte, chave, cnpj, codigo, unidade, ibge, FORNECEDOR, objeto, valor, assinada_em, fim, fim_aditivos,
             aditivos, rescindido, rescindido_em, link, cancelada, agora, agora))


def ligar(con, fonte, chave, outra, chave_outra):
    with db.escrever(con):
        con.execute(
            "INSERT INTO comparacao_do_contrato_com_outra_fonte (fonte, chave_origem, outra_fonte, resultado, "
            "chave_origem_na_outra_fonte, regra_que_casou, comparado_em) VALUES (%s, %s, %s, 'tem', %s, 'mesmo_valor', %s)",
            (fonte, chave, outra, chave_outra, db.agora_iso()))


def pedir_de(con):
    return lambda op, argumentos: banco.executar(con, op, argumentos)


def total(con, tabela):
    return int(con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0])


# ---------- passo 7: a comparação pela lista de CNPJs ----------

def test_a_comparacao_do_cliente_pega_o_contrato_que_nao_e_suspeito_e_deixa_o_dos_outros(captacao):
    contrato(captacao, A, "1", valor=500.0)
    contrato(captacao, A, "2", cnpj=OUTRO_CNPJ)
    contrato(captacao, B, "x1", valor=500.0)
    resposta = peca.comparar(captacao, A, B, cnpjs=[CNPJ])
    assert resposta["comparadas"] == 1 and resposta["tem"] == 1 and resposta["proxima"] is None
    linhas = captacao.execute("SELECT chave_origem, chave_origem_na_outra_fonte FROM comparacao_do_contrato_com_outra_fonte").fetchall()
    assert [tuple(l) for l in linhas] == [("1", "x1")]


def test_a_comparacao_do_cliente_anda_por_posicao_e_nao_repete_o_que_ja_tem_resultado(captacao):
    for numero in range(1, 4):
        contrato(captacao, A, str(numero), valor=100.0 * numero)
        contrato(captacao, B, f"x{numero}", valor=100.0 * numero)
    primeira = peca.comparar(captacao, A, B, cnpjs=[CNPJ], limite=2)
    assert primeira["comparadas"] == 2 and primeira["proxima"] == "2"
    segunda = peca.comparar(captacao, A, B, cnpjs=[CNPJ], limite=2, depois_de=primeira["proxima"])
    assert segunda["comparadas"] == 1 and segunda["proxima"] is None
    de_novo = peca.comparar(captacao, A, B, cnpjs=[CNPJ], limite=2)
    assert de_novo["comparadas"] == 0
    refeita = peca.comparar(captacao, A, B, cnpjs=[CNPJ], refazer=True)
    assert refeita["comparadas"] == 3 and total(captacao, "comparacao_do_contrato_com_outra_fonte") == 3


def test_o_contrato_sem_cnpj_do_orgao_entra_pela_cidade(captacao):
    contrato(captacao, A, "1", cnpj=None, ibge="3118601")
    contrato(captacao, A, "2", cnpj=None, ibge="3106200")
    resposta = peca.comparar(captacao, A, B, cnpjs=[CNPJ], ibge="3118601")
    assert resposta["comparadas"] == 1


@pytest.mark.parametrize("pedido", [
    {"cnpjs": []}, {"cnpjs": ["123"]}, {"cnpjs": "18715508000131"}, {"cnpjs": [CNPJ], "ibge": "31"},
    {"cnpjs": [CNPJ], "so_suspeitos": False}, {"cnpjs": [CNPJ], "refazer_resultado": "tem"}, {"ibge": "3118601"},
])
def test_a_comparacao_do_cliente_recusa_pedido_fora_da_regra(captacao, pedido):
    with pytest.raises(peca.PedidoInvalido):
        peca.comparar(captacao, A, B, **pedido)
    with pytest.raises(peca.PedidoInvalido):
        peca.comparar(captacao, cnpjs=[CNPJ])  # sem o par


def test_a_operacao_do_banco_aceita_cnpjs_e_a_nova_leitura_esta_na_lista(captacao):
    assert "contratos.ler_do_cliente" in banco.OPERACOES
    contrato(captacao, A, "1")
    resposta = banco.executar(captacao, "contratos.comparar_entre_fontes", {"fonte": A, "outra_fonte": B, "cnpjs": [CNPJ]})
    assert resposta["comparadas"] == 1
    with pytest.raises(EventoInvalido):
        banco.executar(captacao, "contratos.ler_do_cliente", {"ibge": "3118601"})


# ---------- a leitura da captação ----------

def test_a_leitura_anda_em_paginas_e_traz_contratos_e_ligacoes(captacao):
    for numero in range(1, 4):
        contrato(captacao, A, str(numero), valor=100.0 * numero)
        contrato(captacao, B, f"x{numero}", valor=100.0 * numero, link=f"https://fonte_b/{numero}")
        ligar(captacao, A, str(numero), B, f"x{numero}")
    contrato(captacao, A, "9", cnpj=OUTRO_CNPJ)
    contratos, ligacoes = compras_contratos.ler_da_captacao(pedir_de(captacao), CLIENTE, pagina=2)
    assert [(c["fonte"], c["chave_origem"]) for c in contratos] == [(A, "1"), (A, "2"), (A, "3"), (B, "x1"), (B, "x2"), (B, "x3")]
    assert [l["chave_origem"] for l in ligacoes] == ["1", "2", "3"]
    assert ligacoes[0]["link_da_outra_fonte"] == "https://fonte_b/1"
    assert all(c["cnpj_orgao"] == CNPJ for c in contratos)


def test_a_leitura_nao_grava_nada_na_captacao(captacao):
    contrato(captacao, A, "1")
    antes = (total(captacao, "publicacao"), total(captacao, "comparacao_do_contrato_com_outra_fonte"))
    compras_contratos.ler_da_captacao(pedir_de(captacao), CLIENTE)
    assert (total(captacao, "publicacao"), total(captacao, "comparacao_do_contrato_com_outra_fonte")) == antes


@pytest.mark.parametrize("pedido", [{"cnpjs": []}, {"cnpjs": [CNPJ], "limite": 0}, {"cnpjs": [CNPJ], "limite": 5000},
                                   {"cnpjs": [CNPJ], "depois_de": {"parte": "outra"}}])
def test_a_leitura_recusa_pedido_fora_da_regra(captacao, pedido):
    with pytest.raises(contratos_do_cliente.PedidoInvalido):
        contratos_do_cliente.ler(captacao, **pedido)


# ---------- passo 8: a cópia para o banco do piloto ----------

def dois_contratos_ligados(captacao):
    contrato(captacao, A, "1", valor=1000.0, fim="2026-12-31", fim_aditivos="2027-06-30", aditivos=1,
             link="https://fonte_a/1", unidade=None, codigo=None)
    contrato(captacao, B, "x1", valor=1000.0, fim="2026-12-31", link="https://fonte_b/1", unidade="Saude", codigo="7")
    ligar(captacao, A, "1", B, "x1")


def test_o_par_de_copias_entra_uma_vez_so_com_as_duas_fontes_e_a_secretaria(captacao, piloto):
    dois_contratos_ligados(captacao)
    contagem = compras_contratos.copiar(piloto, pedir_de(captacao), CLIENTE)
    assert contagem["contratos_novos"] == 1 and contagem["copias_novas"] == 2 and contagem["absorvidos"] == 0
    assert total(piloto, "contrato_do_cliente") == 1 and total(piloto, "copia_do_contrato_do_cliente") == 2
    linha = piloto.execute("SELECT * FROM contrato_do_cliente_sem_duplicado").fetchone()
    assert (linha["fonte"], linha["chave_origem"]) == (A, "1")
    assert linha["fontes"] == f"{A}, {B}" and linha["links"] == "https://fonte_a/1 | https://fonte_b/1"
    assert (linha["secretaria"], linha["secretaria_codigo"]) == ("Saude", "7")  # a cópia principal veio sem secretaria
    assert linha["fim_da_vigencia_corrigido"] == "2027-06-30" and linha["aditivos"] == 1


def test_a_segunda_rodada_seguida_grava_zero_linhas(captacao, piloto):
    dois_contratos_ligados(captacao)
    compras_contratos.copiar(piloto, pedir_de(captacao), CLIENTE)
    antes = piloto.execute("SELECT fonte, chave_origem, atualizado_em FROM contrato_do_cliente").fetchall()
    segunda = compras_contratos.copiar(piloto, pedir_de(captacao), CLIENTE)
    assert segunda["contratos_novos"] == segunda["contratos_mudados"] == segunda["copias_novas"] == segunda["copias_mudadas"] == 0
    assert segunda["sem_mudanca"] == 1
    assert piloto.execute("SELECT fonte, chave_origem, atualizado_em FROM contrato_do_cliente").fetchall() == antes


def test_contrato_que_mudou_na_captacao_e_atualizado_sem_duplicar(captacao, piloto):
    dois_contratos_ligados(captacao)
    compras_contratos.copiar(piloto, pedir_de(captacao), CLIENTE)
    with db.escrever(captacao):
        captacao.execute("UPDATE publicacao SET valor_final = 1500, rescindido = 1, rescindido_em = '2027-01-15' "
                         "WHERE fonte = %s AND chave_origem = '1'", (A,))
    contagem = compras_contratos.copiar(piloto, pedir_de(captacao), CLIENTE)
    assert contagem["contratos_mudados"] == 1 and contagem["contratos_novos"] == 0
    linha = piloto.execute("SELECT valor, rescindido, fim_da_vigencia_corrigido FROM contrato_do_cliente").fetchone()
    assert (linha["valor"], linha["rescindido"], linha["fim_da_vigencia_corrigido"]) == (1500.0, 1, "2027-01-15")
    assert total(piloto, "contrato_do_cliente") == 1


def test_a_ligacao_que_chega_depois_junta_as_copias_sem_apagar_linha(captacao, piloto):
    contrato(captacao, A, "1", link="https://fonte_a/1")
    contrato(captacao, B, "x1", link="https://fonte_b/1")
    primeira = compras_contratos.copiar(piloto, pedir_de(captacao), CLIENTE)
    assert primeira["contratos_novos"] == 2 and total(piloto, "contrato_do_cliente_sem_duplicado") == 2
    ligar(captacao, A, "1", B, "x1")
    segunda = compras_contratos.copiar(piloto, pedir_de(captacao), CLIENTE)
    assert segunda["absorvidos"] == 1
    assert total(piloto, "contrato_do_cliente") == 2  # nada foi apagado
    assert total(piloto, "contrato_do_cliente_sem_duplicado") == 1
    absorvido = piloto.execute("SELECT absorvido_por_fonte, absorvido_por_chave FROM contrato_do_cliente WHERE fonte = %s", (B,)).fetchone()
    assert tuple(absorvido) == (A, "1")
    copias = piloto.execute("SELECT fonte, contrato_fonte, contrato_chave FROM copia_do_contrato_do_cliente ORDER BY fonte").fetchall()
    assert [tuple(c) for c in copias] == [(A, A, "1"), (B, A, "1")]
    assert compras_contratos.copiar(piloto, pedir_de(captacao), CLIENTE)["absorvidos"] == 0  # e a terceira não muda nada


def test_a_cadeia_de_tres_copias_vira_um_contrato(captacao, piloto, monkeypatch):
    C = "fonte_c"
    contrato(captacao, A, "1")
    contrato(captacao, B, "x1")
    contrato(captacao, C, "y1")
    ligar(captacao, A, "1", B, "x1")
    ligar(captacao, B, "x1", C, "y1")
    contagem = compras_contratos.copiar(piloto, pedir_de(captacao), CLIENTE)
    assert contagem["grupos"] == 1 and total(piloto, "contrato_do_cliente") == 1 and total(piloto, "copia_do_contrato_do_cliente") == 3


def test_a_copia_achada_fora_da_lista_de_cnpjs_entra_so_com_o_link(captacao, piloto):
    contrato(captacao, A, "1", link="https://fonte_a/1")
    contrato(captacao, B, "x1", cnpj=OUTRO_CNPJ, link="https://fonte_b/1")
    ligar(captacao, A, "1", B, "x1")
    compras_contratos.copiar(piloto, pedir_de(captacao), CLIENTE)
    assert total(piloto, "contrato_do_cliente") == 1
    linha = piloto.execute("SELECT fontes, links FROM contrato_do_cliente_sem_duplicado").fetchone()
    assert linha["fontes"] == f"{A}, {B}" and linha["links"] == "https://fonte_a/1 | https://fonte_b/1"


def test_leitura_que_passa_do_tempo_falha_sem_gravar_nada(captacao, piloto):
    for numero in range(1, 4):
        contrato(captacao, A, str(numero))
    relogio = iter([0.0, 100.0, 200.0, 300.0, 400.0])
    with pytest.raises(compras_contratos.CopiaFalhou):
        compras_contratos.copiar(piloto, pedir_de(captacao), CLIENTE, pagina=1, relogio=lambda: next(relogio))
    assert total(piloto, "contrato_do_cliente") == 0 and total(piloto, "copia_do_contrato_do_cliente") == 0


def _lida_em_conjunto(con, cnpjs, ibge, pagina):
    """A leitura antiga: todos os CNPJs num pedido só, página a página."""
    contratos, ligacoes, depois = [], [], None
    while True:
        argumentos = {"cnpjs": cnpjs, "ibge": ibge, "limite": pagina}
        if depois is not None:
            argumentos["depois_de"] = depois
        resposta = banco.executar(con, "contratos.ler_do_cliente", argumentos)
        contratos += resposta["contratos"]
        ligacoes += resposta["ligacoes"]
        depois = resposta["proxima"]
        if depois is None:
            return contratos, ligacoes


def test_a_leitura_com_25_cnpjs_pede_um_cnpj_por_vez_e_devolve_o_mesmo_que_a_leitura_conjunta(captacao):
    cnpjs = [f"{10000000000000 + n}" for n in range(25)]
    cnpjs[0] = CNPJ
    for n, cnpj in enumerate(cnpjs):
        contrato(captacao, A, f"a{n}", cnpj=cnpj)
        contrato(captacao, B, f"b{n}", cnpj=cnpj)
        ligar(captacao, A, f"a{n}", B, f"b{n}")
    contrato(captacao, A, "sem_cnpj", cnpj=None, ibge="3118601")  # o contrato sem CNPJ entra uma vez só
    contrato(captacao, A, "de_fora", cnpj=OUTRO_CNPJ)
    pedidos = []

    def pedir(op, argumentos):
        pedidos.append(argumentos)
        return banco.executar(captacao, op, argumentos)

    cliente = {"cnpjs": cnpjs, "ibge": "3118601"}
    contratos, ligacoes = compras_contratos.ler_da_captacao(pedir, cliente, pagina=7)
    assert all(len(p["cnpjs"]) == 1 for p in pedidos)
    assert {p["cnpjs"][0] for p in pedidos} == set(cnpjs) and sum("ibge" in p for p in pedidos) >= 1
    assert all(p["cnpjs"] == [cnpjs[0]] for p in pedidos if "ibge" in p)
    esperados, ligacoes_esperadas = _lida_em_conjunto(captacao, cnpjs, "3118601", 7)
    assert len(contratos) == 51 and len(ligacoes) == 25
    assert contratos == sorted(esperados, key=lambda c: (c["fonte"], c["chave_origem"]))
    assert ligacoes == sorted(ligacoes_esperadas, key=lambda x: (x["fonte"], x["chave_origem"], x["outra_fonte"]))


def test_a_leitura_por_cnpj_nao_repete_o_cnpj_da_lista(captacao):
    contrato(captacao, A, "1")
    pedidos = []

    def pedir(op, argumentos):
        pedidos.append(argumentos)
        return banco.executar(captacao, op, argumentos)

    contratos, _ = compras_contratos.ler_da_captacao(pedir, {"cnpjs": [CNPJ, CNPJ], "ibge": None})
    assert len(contratos) == 1 and len(pedidos) == 2  # as duas partes (contratos e ligações) de um CNPJ só


def test_pagina_cortada_pelo_tempo_do_banco_repete_com_metade_e_nao_perde_contrato(captacao):
    for n in range(12):
        contrato(captacao, A, f"c{n:02d}")
    limites = []

    def pedir(op, argumentos):
        limites.append(argumentos["limite"])
        if argumentos["limite"] > 10:  # o banco corta a consulta de página grande, como na página do Município no TCE-MG
            raise compras_contratos.CopiaFalhou("a captacao recusou contratos.ler_do_cliente: QueryCanceled: canceling statement due to statement timeout")
        return banco.executar(captacao, op, argumentos)

    contratos, _ = compras_contratos.ler_da_captacao(pedir, {"cnpjs": [CNPJ], "ibge": None}, pagina=40)
    assert len(contratos) == 12 and limites[:3] == [40, 20, 10]


def test_outro_erro_da_captacao_nao_vira_repeticao(captacao):
    def pedir(op, argumentos):
        raise compras_contratos.CopiaFalhou("a captacao recusou contratos.ler_do_cliente: EventoInvalido")

    with pytest.raises(compras_contratos.CopiaFalhou):
        compras_contratos.ler_da_captacao(pedir, {"cnpjs": [CNPJ], "ibge": None})


def test_a_captacao_que_recusa_o_pedido_vira_erro_sem_gravar(captacao, piloto):
    def pedir(op, argumentos):
        raise compras_contratos.CopiaFalhou("a captacao recusou contratos.ler_do_cliente")
    with pytest.raises(compras_contratos.CopiaFalhou):
        compras_contratos.copiar(piloto, pedir, CLIENTE)
    assert total(piloto, "contrato_do_cliente") == 0


# ---------- a configuração, a rotina e a numeração ----------

def test_o_cliente_e_a_funcao_da_captacao_vem_da_configuracao():
    cfg = config.carregar("compras")
    cliente = compras_contratos.cliente_da_config(cfg)
    assert cliente["ibge"] == "3118601" and set(cliente) == {"cnpjs", "ibge"}
    # a lista dos órgãos saiu do cadastro e mora no banco do piloto (tabela orgao_do_cliente, migração 0011)
    assert cliente["cnpjs"] == []
    assert cfg.dados["captacao"]["funcao_do_banco"] == "contato-venda-banco"
    assert compras_contratos.par_da_config(cfg) in peca.PARES


def test_nenhum_programa_novo_traz_o_nome_da_cidade_nem_de_uma_fonte():
    import ast
    for arquivo in ("contato/compras_contratos.py", "contato/contratos_do_cliente.py"):
        arvore = ast.parse((RAIZ / arquivo).read_text(encoding="utf-8"))
        textos = [no.value for no in ast.walk(arvore) if isinstance(no, ast.Constant) and isinstance(no.value, str)]
        docstrings = {ast.get_docstring(no, clean=False) for no in ast.walk(arvore)
                      if isinstance(no, (ast.Module, ast.FunctionDef, ast.ClassDef))}
        for texto in textos:
            if texto in docstrings:
                continue
            for palavra in ("Contagem", "Minas", "tce_mg", "pncp", "3118601", "18715508000131"):
                assert palavra.lower() not in texto.lower(), (arquivo, palavra, texto[:60])
    migracao = (RAIZ / "contato/migracoes_compras/0006_contrato_do_cliente_sem_duplicado.sql").read_text(encoding="utf-8")
    codigo = "\n".join(l for l in migracao.splitlines() if not l.startswith("--"))
    assert not any(p in codigo.lower() for p in ("contagem", "tce_mg", "pncp"))


def test_a_copia_nao_e_mais_rotina_da_funcao_do_banco_e_roda_na_funcao_de_fora_da_rede():
    assert "contratos_do_cliente" not in compras_banco.ROTINAS
    assert "contratos_do_cliente.gravar" in compras_banco.OPERACOES


def test_a_rotina_que_falha_nao_para_as_outras_e_a_operacao_diz_qual(monkeypatch):
    chamadas = []
    monkeypatch.setattr(compras_banco, "ROTINAS", {"quebra": lambda con: 1 / 0, "segue": lambda con: chamadas.append(1) or {}})
    with pytest.raises(RuntimeError, match="quebra"):
        compras_banco.rotinas(None)
    assert chamadas == [1]


def test_a_pasta_do_piloto_tem_a_0006_e_a_numeracao_fecha_sem_buraco():
    nomes = sorted(p.name for p in (RAIZ / "contato" / "migracoes_compras").glob("*.sql"))
    assert any(n.startswith("0006_") for n in nomes) and any(n.startswith("0005_ligacao") for n in nomes)
    numeros = sorted([int(n[:4]) for n in nomes] + migracoes_reservadas.faltam())  # os reservados entram com os pacotes deles
    assert numeros == list(range(1, len(numeros) + 1))
    assert len(db.listar_migracoes(RAIZ / "contato" / "migracoes_compras")) == len(numeros)


# ---------- a função de fora da rede: ler de uma, gravar na outra ----------

def test_enxugar_deixa_a_copia_igual_e_o_pedido_menor(captacao, piloto):
    contrato(captacao, A, "1", link="https://fonte_a/1")
    contrato(captacao, B, "x1", link="https://fonte_b/1")
    ligar(captacao, A, "1", B, "x1")
    lidos, ligacoes = compras_contratos.ler_da_captacao(pedir_de(captacao), CLIENTE)
    magros, ligacoes_magras = compras_contratos.enxugar(lidos, ligacoes)
    assert all(set(c) == set(compras_contratos.CAMPOS_LIDOS) for c in magros)
    assert len(json.dumps(magros)) < len(json.dumps(lidos))
    com_tudo = compras_contratos.gravar_lidos(piloto, lidos, ligacoes)
    outro = json.dumps(sorted(tuple(l) for l in piloto.execute("SELECT * FROM contrato_do_cliente ORDER BY fonte").fetchall()), default=str)
    piloto.execute("DELETE FROM copia_do_contrato_do_cliente")
    piloto.execute("DELETE FROM contrato_do_cliente")
    magro = compras_contratos.gravar_lidos(piloto, magros, ligacoes_magras)
    assert magro == com_tudo
    depois = json.dumps(sorted(tuple(l) for l in piloto.execute("SELECT * FROM contrato_do_cliente ORDER BY fonte").fetchall()), default=str)
    # só os carimbos de hora mudam entre as duas gravações
    assert len(outro) == len(depois)


def test_a_rotina_de_fora_da_rede_le_da_captacao_e_manda_gravar_na_funcao_do_piloto(captacao, piloto):
    contrato(captacao, A, "1")
    pedidos = []

    def ao_piloto(op, argumentos):
        pedidos.append(op)
        return ao_piloto_de(piloto)(op, argumentos)
    resultado = compras_contratos.rotina("compras", pedir=pedir_de(captacao), pedir_ao_piloto=ao_piloto, par=(A, B))
    assert pedidos == ["orgaos_do_cliente.listar", "contratos_do_cliente.gravar", "copia.conferir", "contratos_do_cliente.marcar_copia",
                       "orgaos_do_cliente.classificar"]
    assert resultado["ultima_copia"] == compras_contratos.ultima_copia(piloto)
    assert resultado["contratos_novos"] == 1 and resultado["compras"]["compras_lidas"] == 0
    assert resultado["conferencia"]["contratos"] == {"enviadas": 1, "no_piloto": 1, "faltam": [], "total_que_falta": 0}
    assert total(piloto, "contrato_do_cliente") == 1


def test_so_a_copia_gravada_e_conferida_muda_a_data_da_ultima_copia_boa(captacao, piloto, monkeypatch):
    contrato(captacao, A, "1")
    rodar = lambda ao_piloto: compras_contratos.rotina("compras", pedir=pedir_de(captacao), pedir_ao_piloto=ao_piloto, par=(A, B))  # noqa: E731
    normal = ao_piloto_de(piloto)
    assert compras_contratos.ultima_copia(piloto) is None
    monkeypatch.setattr(db, "agora_iso", lambda *a, **k: "2026-12-21T23:52:00-03:00")
    rodar(normal)
    assert compras_contratos.ultima_copia(piloto) == "2026-12-21T23:52:00-03:00"

    def sem_gravar(op, argumentos):
        if op == "contratos_do_cliente.gravar":
            raise compras_contratos.CopiaFalhou("o banco recusou")
        return normal(op, argumentos)

    def conferencia_com_falta(op, argumentos):
        if op == "copia.conferir" and "contratos" in argumentos:
            return {"contratos": {"enviadas": 1, "no_piloto": 0, "faltam": [[A, "1"]], "total_que_falta": 1}}
        return normal(op, argumentos)
    monkeypatch.setattr(db, "agora_iso", lambda *a, **k: "2026-12-22T23:52:00-03:00")
    for quebrada in (sem_gravar, conferencia_com_falta):
        with pytest.raises(compras_contratos.CopiaFalhou, match="contratos: "):
            rodar(quebrada)
        assert compras_contratos.ultima_copia(piloto) == "2026-12-21T23:52:00-03:00"
    assert rodar(normal)["contratos_novos"] == 0   # a noite sem contrato novo também renova a data
    assert compras_contratos.ultima_copia(piloto) == "2026-12-22T23:52:00-03:00"


def test_a_rotina_compara_antes_de_ler_e_a_ligacao_entra_na_mesma_noite(captacao, piloto):
    contrato(captacao, A, "1", valor=500.0)
    contrato(captacao, B, "x1", valor=500.0)  # a cópia do mesmo contrato na outra fonte, sem ligação gravada ainda
    assert total(captacao, "comparacao_do_contrato_com_outra_fonte") == 0
    ordem = []

    def pedir(op, argumentos):
        ordem.append(op)
        return banco.executar(captacao, op, argumentos)
    resultado = compras_contratos.rotina(
        "compras", pedir=pedir, par=(A, B),
        pedir_ao_piloto=ao_piloto_de(piloto))
    assert ordem[0] == "contratos.comparar_entre_fontes" and "contratos.ler_do_cliente" in ordem
    assert ordem.index("contratos.comparar_entre_fontes") < ordem.index("contratos.ler_do_cliente")
    assert resultado["comparacao"]["completa"] is True and resultado["comparacao"]["comparadas"] == 1
    assert total(captacao, "comparacao_do_contrato_com_outra_fonte") == 1
    assert total(piloto, "contrato_do_cliente") == 1 and resultado["absorvidos"] == 0  # um só contrato, duas cópias
    assert total(piloto, "copia_do_contrato_do_cliente") == 2


def test_comparacao_que_estoura_o_tempo_para_a_copia_segue_e_o_resultado_diz_que_ficou_pela_metade(captacao, piloto, monkeypatch):
    for numero in range(1, 4):
        contrato(captacao, A, str(numero), valor=100.0 * numero)
        contrato(captacao, B, f"x{numero}", valor=100.0 * numero)
    monkeypatch.setattr(compras_contratos, "PAGINA_DA_COMPARACAO", 1)
    monkeypatch.setattr(compras_contratos, "TEMPO_DA_COMPARACAO_S", 0.0)
    monkeypatch.setattr(compras_contratos, "TEMPO_MAXIMO_S", 10_000.0)  # a config real tem 25 CNPJs, cada um lido por vez
    tic = iter(range(0, 100_000, 5))  # cada leitura do relógio avança 5 s, então a primeira página já passa do tempo
    resultado = compras_contratos.rotina(
        "compras", pedir=pedir_de(captacao), par=(A, B), relogio=lambda: next(tic),
        pedir_ao_piloto=ao_piloto_de(piloto))
    assert resultado["comparacao"]["completa"] is False and "continua" in resultado["comparacao"]["motivo"]
    assert resultado["comparacao"]["comparadas"] == 1  # uma pagina de um contrato, e parou
    assert total(piloto, "contrato_do_cliente") == 5  # a cópia rodou com o que havia: 6 lidos, só um par ligado
    # a rodada seguinte continua de onde a fila parou: o que já tem resultado não entra de novo
    monkeypatch.setattr(compras_contratos, "TEMPO_DA_COMPARACAO_S", 90.0)
    monkeypatch.setattr(compras_contratos, "PAGINA_DA_COMPARACAO", 200)
    segunda = compras_contratos.rotina(
        "compras", pedir=pedir_de(captacao), par=(A, B),
        pedir_ao_piloto=ao_piloto_de(piloto))
    assert segunda["comparacao"]["completa"] is True and segunda["comparacao"]["comparadas"] == 2
    assert total(piloto, "contrato_do_cliente_sem_duplicado") == 3  # nada é apagado, os absorvidos só saem da visão


def test_a_leitura_da_rotina_anda_de_50_em_50(captacao, piloto):
    contrato(captacao, A, "1")
    limites = []

    def pedir(op, argumentos):
        if op == "contratos.ler_do_cliente":
            limites.append(argumentos["limite"])
        return banco.executar(captacao, op, argumentos)
    compras_contratos.rotina("compras", pedir=pedir, par=(A, B),
                             pedir_ao_piloto=ao_piloto_de(piloto))
    assert compras_contratos.PAGINA == 50 and limites and set(limites) == {50}


def test_a_contagem_do_piloto_diz_total_absorvidos_e_secretaria(captacao, piloto):
    assert compras_banco.executar(piloto, "contratos_do_cliente.contar", {}) == {
        "contratos": 0, "absorvidos": 0, "sem_duplicado": 0, "com_secretaria": 0, "sem_duplicado_com_secretaria": 0,
        "com_chave_da_compra": 0, "copias": 0}
    contrato(captacao, A, "1", unidade="Saude")
    contrato(captacao, A, "2", unidade=None, codigo=None)
    contrato(captacao, B, "x1", unidade=None, codigo=None)
    ligar(captacao, A, "2", B, "x1")
    lidos, ligacoes = compras_contratos.ler_da_captacao(pedir_de(captacao), CLIENTE)
    compras_contratos.gravar_lidos(piloto, lidos, ligacoes)
    contagem = compras_banco.executar(piloto, "contratos_do_cliente.contar", {})
    assert contagem["contratos"] == 2 and contagem["com_secretaria"] == 1 and contagem["copias"] == 3
    assert contagem["absorvidos"] == 0 and contagem["sem_duplicado"] == 2
    with pytest.raises(EventoInvalido):
        compras_banco.executar(piloto, "contratos_do_cliente.contar", {"x": 1})


def test_erro_na_comparacao_nao_derruba_a_copia(captacao, piloto):
    contrato(captacao, A, "1")

    def pedir(op, argumentos):
        if op == "contratos.comparar_entre_fontes":
            raise compras_contratos.CopiaFalhou("a captacao recusou")
        return banco.executar(captacao, op, argumentos)
    resultado = compras_contratos.rotina(
        "compras", pedir=pedir, par=(A, B),
        pedir_ao_piloto=ao_piloto_de(piloto))
    assert resultado["comparacao"]["completa"] is False and "recusou" in resultado["comparacao"]["motivo"]
    assert resultado["contratos_novos"] == 1



def test_o_contrato_que_nao_chegou_ao_piloto_faz_a_rotina_falhar_com_a_chave_dele(captacao, piloto):
    """Item 0.1.19: a cópia confere no piloto cada contrato que mandou gravar, e a falta vira falha da rodada com a chave."""
    contrato(captacao, A, "1")
    contrato(captacao, A, "2", valor=2000.0, objeto="OUTRO OBJETO")

    def ao_piloto(op, argumentos):
        if op == "copia.conferir":  # a cópia do contrato 2 some do piloto entre a gravação e a conferência
            with db.escrever(piloto):
                piloto.execute("DELETE FROM copia_do_contrato_do_cliente WHERE fonte = %s AND chave_origem = '2'", (A,))
        return ao_piloto_de(piloto)(op, argumentos)
    with pytest.raises(compras_contratos.CopiaFalhou, match=f"contratos: faltam 1 de 2 contratos no piloto \\({A}/2\\)"):
        compras_contratos.rotina("compras", pedir=pedir_de(captacao), pedir_ao_piloto=ao_piloto, par=(A, B))
    assert total(piloto, "contrato_do_cliente") == 2  # a gravação aconteceu, e só a conferência acusou a falta


def test_pedido_grande_demais_nao_grava_nada(captacao, monkeypatch):
    contrato(captacao, A, "1")
    monkeypatch.setattr(compras_contratos, "LIMITE_DO_PEDIDO_BYTES", 10)
    with pytest.raises(compras_contratos.CopiaFalhou, match="nao cabe"):
        compras_contratos.rotina("compras", pedir=pedir_de(captacao), pedir_ao_piloto=ao_piloto_de(piloto, gravar=lambda: pytest.fail("gravou")), par=(A, B))


def test_a_operacao_de_gravar_recusa_o_que_nao_e_contrato(piloto):
    for argumentos in ({}, {"contratos": [], "ligacoes": [], "x": 1}, {"contratos": [{"fonte": "a"}], "ligacoes": []},
                       {"contratos": [], "ligacoes": [{"fonte": "a"}]}, {"contratos": "x", "ligacoes": []}):
        with pytest.raises(EventoInvalido):
            compras_banco.executar(piloto, "contratos_do_cliente.gravar", argumentos)
    assert compras_banco.executar(piloto, "contratos_do_cliente.gravar", {"contratos": [], "ligacoes": []})["contratos_lidos"] == 0


def test_a_funcao_de_fora_devolve_o_resultado_ou_levanta_o_erro(monkeypatch):
    from contato import vetor_de_sentido
    from contato.lambdas import compras_copia
    vetores, nomes = [], []

    def do_banco(op, argumentos):
        nomes.append((op, argumentos))
        if len(nomes) == 3:
            raise RuntimeError("o banco nao respondeu")
        return {"no_pacote": 9, "guardadas": 9}
    monkeypatch.setattr(compras_copia, "_ao_piloto", lambda: do_banco)
    monkeypatch.setattr(vetor_de_sentido, "preencher", lambda pedir: vetores.append(1) or {"gravados": 2})
    monkeypatch.setattr(compras_contratos, "rotina", lambda instancia: {"contratos_novos": 3})
    assert compras_copia.handler({}) == {"ok": True, "op": "copiar", "resultado": {"contratos_novos": 3, "vetores": {"gravados": 2}, "nomes_prontos": {"no_pacote": 9, "guardadas": 9}}}
    def quebra(instancia):
        raise compras_contratos.CopiaFalhou("a captacao recusou")
    monkeypatch.setattr(compras_contratos, "rotina", quebra)
    with pytest.raises(RuntimeError, match="a captacao recusou"):
        compras_copia.handler({})
    # os vetores das compras rodam mesmo quando a cópia falha (22/12/2026), e os nomes prontos também
    assert len(vetores) == 2 and nomes == [("respostas_guardadas.guardar_os_nomes_prontos", {})] * 2
    monkeypatch.setattr(compras_contratos, "rotina", lambda instancia: {"contratos_novos": 3})
    with pytest.raises(RuntimeError, match="nomes prontos: .*o banco nao respondeu"):          # e a falha deles não fica calada
        compras_copia.handler({})
    assert len(vetores) == 3


def test_a_configuracao_diz_qual_e_a_funcao_do_banco_do_piloto():
    assert config.carregar("compras").dados["piloto"]["funcao_do_banco"] == "carga-mapa-compras-banco"


# ---------- pacote 2 do item 9: a chave da compra que deu origem ao contrato ----------

def _com_chave_da_compra(captacao, fonte, chave_do_contrato, chave_da_compra):
    with db.escrever(captacao):
        captacao.execute("UPDATE publicacao SET chave_compra = %s WHERE fonte = %s AND chave_origem = %s",
                         (chave_da_compra, fonte, chave_do_contrato))


def test_a_chave_da_compra_do_contrato_da_captacao_chega_ao_piloto(captacao, piloto):
    contrato(captacao, A, "1")
    contrato(captacao, A, "2")
    _com_chave_da_compra(captacao, A, "1", "18715508000131-1-000123/2026")
    assert "chave_compra" in contratos_do_cliente.COLUNAS_DO_CONTRATO
    lidos, ligacoes = compras_contratos.ler_da_captacao(pedir_de(captacao), CLIENTE)
    assert {l["chave_origem"]: l["chave_compra"] for l in lidos} == {"1": "18715508000131-1-000123/2026", "2": None}
    compras_contratos.gravar_lidos(piloto, lidos, ligacoes)
    gravadas = {l["chave_origem"]: l["chave_da_compra"] for l in piloto.execute("SELECT chave_origem, chave_da_compra FROM contrato_do_cliente").fetchall()}
    assert gravadas == {"1": "18715508000131-1-000123/2026", "2": None}
    assert compras_banco.executar(piloto, "contratos_do_cliente.contar", {})["com_chave_da_compra"] == 1
    de_novo = compras_contratos.gravar_lidos(piloto, lidos, ligacoes)
    assert de_novo["contratos_novos"] == 0 and de_novo["contratos_mudados"] == 0


def test_a_chave_da_compra_de_uma_copia_vale_para_o_contrato_unido(captacao, piloto):
    contrato(captacao, A, "1")
    contrato(captacao, B, "x1")
    ligar(captacao, A, "1", B, "x1")
    _com_chave_da_compra(captacao, B, "x1", "18715508000131-1-000777/2026")
    lidos, ligacoes = compras_contratos.ler_da_captacao(pedir_de(captacao), CLIENTE)
    compras_contratos.gravar_lidos(piloto, lidos, ligacoes)
    linha = piloto.execute("SELECT chave_da_compra FROM contrato_do_cliente WHERE absorvido_por_fonte IS NULL").fetchall()
    assert [l["chave_da_compra"] for l in linha] == ["18715508000131-1-000777/2026"]


# ---------- a página dos contratos pelo índice do órgão (21/12/2026) ----------

# A consulta de antes, copiada como estava: o OR entre o CNPJ do órgão e a cidade, na ordem da chave primária.
_CONSULTA_DE_ANTES = (
    "SELECT p.fonte, p.chave_origem FROM publicacao p WHERE p.etapa = 'contrato' AND "
    "(p.cnpj_orgao = ANY(%(cnpjs)s::text[]) OR (p.cnpj_orgao IS NULL AND p.ibge = %(ibge)s::text)) "
    "ORDER BY p.fonte, p.chave_origem"
)


def _contratos_variados(con):
    for n in range(14):
        contrato(con, A if n % 3 else B, f"c{n:02d}", cnpj=CNPJ)
    for n in range(4):
        contrato(con, "tce_x", f"t{n}", cnpj=None, ibge="3118601")  # sem CNPJ de órgão, da cidade do cliente
    contrato(con, A, "sem_cnpj_de_outra_cidade", cnpj=None, ibge="3106200")
    contrato(con, A, "sem_cnpj_sem_cidade", cnpj=None, ibge=None)
    contrato(con, A, "de_fora", cnpj=OUTRO_CNPJ, ibge="3118601")  # órgão de fora da lista, mesmo com a cidade do cliente
    with db.escrever(con):
        con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, lido_em, atualizado_em) "
                    "VALUES ('pncp', 'compra1', 'compra', %s, %s, %s)", (CNPJ, db.agora_iso(), db.agora_iso()))  # compra não é contrato


@pytest.mark.parametrize("pagina", [1, 3, 5, 50])
@pytest.mark.parametrize("ibge", ["3118601", None])
def test_a_pagina_dos_contratos_devolve_as_mesmas_linhas_que_a_consulta_de_antes_em_qualquer_tamanho_de_pagina(captacao, pagina, ibge):
    _contratos_variados(captacao)
    esperadas = [(f, c) for f, c in captacao.execute(_CONSULTA_DE_ANTES, {"cnpjs": [CNPJ], "ibge": ibge}).fetchall()]
    assert len(esperadas) == (18 if ibge else 14)
    lidas, depois_de = [], None
    while True:
        argumentos = {"cnpjs": [CNPJ], "limite": pagina, **({"ibge": ibge} if ibge else {}), **({"depois_de": depois_de} if depois_de else {})}
        resposta = contratos_do_cliente.ler(captacao, **argumentos)
        lidas += [(c["fonte"], c["chave_origem"]) for c in resposta["contratos"]]
        depois_de = resposta["proxima"]
        if depois_de is None or depois_de["parte"] != "contratos":
            break
    assert lidas == esperadas  # as mesmas chaves, na mesma ordem, sem repetir nem pular na virada de página


def test_a_pagina_dos_contratos_nao_usa_o_or_que_fazia_o_banco_andar_a_tabela_pela_chave_primaria():
    consulta = contratos_do_cliente._CONTRATOS
    assert " OR " not in consulta and "MATERIALIZED" in consulta
    assert "cnpj_orgao = ANY(%(cnpjs)s::text[])" in consulta and "cnpj_orgao IS NULL AND ibge = %(ibge)s::text" in consulta


def test_a_copia_leva_todos_os_contratos_do_cliente_com_pagina_de_50_e_com_a_reducao_ate_5(captacao):
    _contratos_variados(captacao)
    esperados = {(f, c) for f, c in captacao.execute(_CONSULTA_DE_ANTES, {"cnpjs": [CNPJ], "ibge": "3118601"}).fetchall()}
    tamanhos = []

    def pedir(op, argumentos):
        tamanhos.append(argumentos["limite"])
        if argumentos["limite"] > 5:  # o banco corta toda página maior que 5, e a cópia reduz até a menor
            raise compras_contratos.CopiaFalhou("a captacao recusou contratos.ler_do_cliente: QueryCanceled: canceling statement due to statement timeout")
        return banco.executar(captacao, op, argumentos)

    contratos, _ = compras_contratos.ler_da_captacao(pedir, {"cnpjs": [CNPJ], "ibge": "3118601"}, pagina=50)
    assert {(c["fonte"], c["chave_origem"]) for c in contratos} == esperados and len(contratos) == len(esperados)
    assert tamanhos[:4] == [50, 25, 12, 6] and 5 in tamanhos
