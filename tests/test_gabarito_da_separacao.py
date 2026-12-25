"""O gabarito da separação dos documentos das compras (tests/fixtures/separacao_das_compras) e o programa que mede a regra contra ele (25/12/2026).

A medida inteira precisa da base, que não está no repositório: ela se faz com scripts/gabarito_da_separacao.py mede. Aqui ficam a forma do dado e a conta."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict

import pytest

from contato import db
from contato import partes_do_documento_da_compra as regra
from contato.correcao_das_partes import ARQUIVO as LISTA_DE_CORRECOES
from contato.cpf_no_texto import sem_cpf
from contato.lambdas import compras_banco
from scripts import gabarito_da_separacao as programa
from tests import documentos_de_mentira as mentira

CHAVE = re.compile(r"\d{14}-1-\d{6}/\d{4}")
COLUNAS = ["grupo", "compra", "arquivo", "documento", "situacao", "de", "no_meio", "ate", "ate_no_maximo", "de_no_minimo"]
LINHAS = programa.linhas_de(programa.GABARITO)


def test_cada_compra_diz_se_tem_ou_nao_cada_um_dos_tres_documentos():
    assert list(LINHAS[0]) == COLUNAS
    por_compra: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for linha in LINHAS:
        assert CHAVE.fullmatch(linha["compra"]), linha
        por_compra[linha["compra"]][linha["documento"]].append(linha)
    for compra, documentos in por_compra.items():
        assert set(documentos) == set(regra.PRINCIPAIS), compra
        assert len({linha["grupo"] for linhas in documentos.values() for linha in linhas}) == 1, compra
        for linhas in documentos.values():
            sem_pagina = [linha for linha in linhas if not linha["de"]]
            assert len(sem_pagina) <= 1 and (not sem_pagina or len(linhas) == 1), compra       # ou o documento tem página, ou uma linha diz que ele não existe
            assert all(linha["situacao"] for linha in sem_pagina), compra


def test_as_paginas_de_cada_documento_estao_em_ordem():
    documentos = programa.gabarito()
    assert all(1 <= d.de_no_minimo <= d.de <= d.ate <= d.ate_no_maximo for d in documentos)
    assert len({(d.compra, d.arquivo, d.tipo, d.de, d.no_meio) for d in documentos}) == len(documentos)


def test_o_gabarito_tem_a_conta_conferida_em_25_12_2026():
    chegam = Counter((d.grupo, d.tipo) for d in programa.gabarito() if not d.situacao)
    assert [chegam["prefeitura", tipo] for tipo in regra.PRINCIPAIS] == [481, 484, 85]
    assert [chegam["outros órgãos", tipo] for tipo in regra.PRINCIPAIS] == [40, 42, 13]
    assert [chegam["fechado", tipo] for tipo in regra.PRINCIPAIS] == [53, 55, 21]
    assert Counter(d.grupo for d in programa.gabarito() if d.situacao) == {"prefeitura": 9, "outros órgãos": 2, "fechado": 2}


def test_o_dado_nao_tem_texto_de_documento_nem_cpf():
    """O repositório é público: o gabarito só diz a compra, o arquivo e as páginas."""
    for arquivo in (programa.GABARITO, programa.OUTROS):
        cru = arquivo.read_text(encoding="utf-8")
        assert sem_cpf(cru) == cru and max(len(linha) for linha in cru.splitlines()) < 160
    for linha in LINHAS:
        assert len(linha["situacao"]) <= 60 and not re.search(r"\d", linha["documento"])


def test_os_outros_documentos_sao_dos_mesmos_arquivos_e_dos_tipos_da_regra():
    do_gabarito = {linha["compra"] for linha in LINHAS}
    outros = programa.linhas_de(programa.OUTROS)
    assert {linha["documento"] for linha in outros} <= set(programa.assuntos.TIPOS_DO_CORTE) - set(regra.PRINCIPAIS)
    assert all(linha["compra"] in do_gabarito and 1 <= int(linha["de"]) <= int(linha["ate"]) for linha in outros)


def test_todo_documento_da_lista_de_correcoes_esta_no_gabarito():
    corrigidos = {(d["compra"], d["documento"]) for d in json.loads(LISTA_DE_CORRECOES.read_text(encoding="utf-8"))["documentos"]}
    assert corrigidos <= {(d.compra, d.arquivo) for d in programa.gabarito()} and len(corrigidos) == 9


# ---------- a conta

def documento(tipo="termo_de_referencia", de=3, ate=8, *, situacao="", no_meio=False, no_maximo=None, no_minimo=None) -> programa.Documento:
    return programa.Documento("prefeitura", "18715508000131-1-000001/2026", 1, tipo, situacao, de, no_meio, ate, no_maximo or ate, no_minimo or de)


def parte(tipo="termo_de_referencia", de=3, ate=8, separacao="segura", comeca_em=None) -> regra.Parte:
    return regra.Parte(tipo, de, ate, None, separacao, None if separacao == "segura" else "x", comeca_em)


@pytest.mark.parametrize("esperado, partes, conta", [
    (documento(), [parte()], {"certo": 1}),
    (documento(), [], {"errado": 1}),
    (documento(), [parte(separacao="duvidosa")], {"errado": 1}),
    (documento(), [parte(ate=9)], {"errado": 1, "chega e não existe": 1}),
    (documento(no_maximo=9), [parte(ate=9)], {"certo": 1}),
    (documento(no_maximo=9), [parte(ate=7)], {"errado": 1, "chega e não existe": 1}),
    (documento(no_minimo=2), [parte(de=2)], {"certo": 1}),
    (documento(), [parte(de=2)], {"errado": 1, "chega e não existe": 1}),
    (documento(no_meio=True), [parte()], {"errado": 1, "chega e não existe": 1}),       # sem o lugar da linha, a parte leva o fim do documento de antes
    (documento(no_meio=True), [parte(comeca_em="TERMO")], {"certo": 1}),
    (documento(situacao="o arquivo é de outra compra"), [parte()], {"não devia chegar e chegou": 1}),
    (documento(situacao="o arquivo é de outra compra"), [parte(separacao="duvidosa")], {"não devia chegar e não chega": 1}),
])
def test_a_conta_de_um_documento(esperado, partes, conta):
    contado, erros = programa.confere([esperado], partes)
    assert {quanto: n for (_, quanto), n in contado.items()} == conta
    assert bool(erros) == (set(conta) not in ({"certo"}, {"não devia chegar e não chega"}))


def test_o_titulo_apagado_nao_muda_o_resto_do_texto():
    texto = mentira.arquivo(mentira.edital(), mentira.termo())
    de = len(mentira.edital()) + 1
    sem = programa.sem_os_titulos(texto, [documento(de=de)])
    assert "ANEXO I – TERMO DE REFERÊNCIA" in texto and "ANEXO I – TERMO DE REFERÊNCIA" not in sem
    assert sem.replace("documento", "ANEXO I – TERMO DE REFERÊNCIA", 1).count("\f") == texto.count("\f") and "4. MODELO DE EXECUÇÃO DO OBJETO" in sem


def test_a_medida_le_o_banco_e_sai_com_erro_quando_um_documento_nao_chega_certo(banco_url, tmp_path, monkeypatch, capsys):
    chave = "18715508000131-1-000001/2026"
    texto = mentira.arquivo(mentira.edital(), mentira.termo())
    edital, tudo = len(mentira.edital()), texto.count("\f") + 1
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    agora = db.agora_iso()
    with db.escrever(con):
        con.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, ano_da_compra, numero_da_compra, objeto, lido_em, atualizado_em) "
                    "VALUES (%s, '18715508000131', 2026, '1/2026', %s, %s, %s)", (chave, mentira.OBJETO, agora, agora))
        con.execute("INSERT INTO leitura_de_documentos_da_compra (chave_compra, arquivos_na_lista, lista_lida_em, situacao) VALUES (%s, 1, %s, 'nao_citou')", (chave, agora))
        con.execute("INSERT INTO documento_da_compra (chave_compra, sequencial_documento, situacao, lido_em) VALUES (%s, 1, 'nao_citou', %s)", (chave, agora))
        con.execute("INSERT INTO texto_do_documento_da_compra (chave_compra, sequencial_documento, texto, caracteres, gravado_em) VALUES (%s, 1, %s, %s, %s)",
                    (chave, texto, len(texto), agora))
    con.close()

    class NoMesmoProcesso:
        def __init__(self, _processos):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def map(self, funcao, pedidos, chunksize):
            return map(funcao, pedidos)

    monkeypatch.setattr(programa, "ProcessPoolExecutor", NoMesmoProcesso)

    def mede(ate_do_termo: int) -> int:
        linhas = [["prefeitura", chave, "1", "edital", "", "1", "", str(edital), str(edital), "1"],
                  ["prefeitura", chave, "1", "termo_de_referencia", "", str(edital + 1), "", str(ate_do_termo), str(ate_do_termo), str(edital + 1)],
                  ["prefeitura", chave, "", "estudo_tecnico", "não existe no arquivo", "", "", "", "", ""]]
        (tmp_path / "gabarito.tsv").write_text("\n".join("\t".join(l) for l in [COLUNAS, *linhas]) + "\n", encoding="utf-8")
        monkeypatch.setattr(programa, "GABARITO", tmp_path / "gabarito.tsv")
        monkeypatch.setattr(programa.sys, "argv", ["gabarito", "mede", banco_url])
        return programa.main()

    assert mede(tudo) == 0 and "1 arquivos conferidos, 0 documentos diferentes" in capsys.readouterr().out
    assert mede(tudo - 1) == 1 and "não chega certo: termo_de_referencia" in capsys.readouterr().out
