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
COLUNAS = ["grupo", "compra", "arquivo", "documento", "situacao", "comecos_aceitos", "fins_aceitos"]
LUGARES = re.compile(r"[1-9]\d*(?:\+[1-9]\d*)?(?: [1-9]\d*(?:\+[1-9]\d*)?)*")          # "33" ou "33+739", um ou mais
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
            sem_pagina = [linha for linha in linhas if not linha["comecos_aceitos"]]
            assert len(sem_pagina) <= 1 and (not sem_pagina or len(linhas) == 1), compra       # ou o documento tem página, ou uma linha diz que ele não existe
            assert all(linha["situacao"] and not linha["fins_aceitos"] for linha in sem_pagina), compra
            assert all(LUGARES.fullmatch(linha[c]) for linha in linhas if linha not in sem_pagina for c in ("comecos_aceitos", "fins_aceitos")), compra


def _ordem(lugar: programa.Lugar) -> tuple[int, float]:
    return lugar[0], float("inf") if lugar[1] is None else lugar[1]          # a página inteira acaba depois de qualquer corte no meio dela


def test_os_lugares_de_cada_documento_estao_em_ordem():
    documentos = programa.gabarito()
    for d in documentos:
        assert list(d.fins) == sorted(set(d.fins), key=_ordem) and list(d.comecos) == sorted(set(d.comecos), key=lambda x: (x[0], x[1] or 0)), d
        assert (d.comecos[-1][0], d.comecos[-1][1] or 0) < _ordem(d.fins[0]), d
        assert all(programa.lugar_de(programa.escreve_lugar(lugar)) == lugar for lugar in d.comecos + d.fins)
    assert len({(d.compra, d.arquivo, d.tipo, d.comecos) for d in documentos}) == len(documentos)


def test_os_cinco_fins_que_a_faixa_escondeu_estao_no_lugar_exato():
    """O 9517321 acabava estes cinco no pé da página, ou no meio da planilha do edital, e o gabarito de páginas aceitava (terceira conferência, 25/12/2026)."""
    fins = {(d.compra[-11:], d.tipo): [programa.escreve_lugar(lugar) for lugar in d.fins] for d in programa.gabarito()}
    assert fins["000279/2024", "edital"] == ["66"] and fins["000118/2024", "termo_de_referencia"] == ["42+275", "56"]
    assert fins["000151/2025", "termo_de_referencia"] == fins["000213/2025", "termo_de_referencia"] == ["47+777"] and fins["000209/2024", "termo_de_referencia"] == ["38+977"]


def test_o_gabarito_tem_a_conta_conferida_em_25_12_2026():
    chegam = Counter((d.grupo, d.tipo) for d in programa.gabarito() if not d.situacao)
    assert [chegam["prefeitura", tipo] for tipo in regra.PRINCIPAIS] == [481, 484, 85]
    assert [chegam["outros órgãos", tipo] for tipo in regra.PRINCIPAIS] == [40, 42, 13]
    assert [chegam["fechado", tipo] for tipo in regra.PRINCIPAIS] == [53, 55, 21]
    assert [chegam["fechado de 25/12", tipo] for tipo in regra.PRINCIPAIS] == [58, 56, 29]
    assert Counter(d.grupo for d in programa.gabarito() if d.situacao) == {"prefeitura": 9, "outros órgãos": 2, "fechado": 2, "fechado de 25/12": 2}


def test_o_grupo_fechado_de_25_12_nao_tem_orgao_de_nenhum_outro_grupo():
    """O número dele só diz quanto a regra acerta em documento novo porque nenhum órgão dele ajudou a escrevê-la."""
    orgaos = {novo: {linha["compra"].split("-")[0] for linha in LINHAS if (linha["grupo"] == "fechado de 25/12") is novo} for novo in (True, False)}
    assert not orgaos[True].intersection(orgaos[False]) and len({linha["compra"] for linha in LINHAS if linha["grupo"] == "fechado de 25/12"}) == 80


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
    assert corrigidos <= {(d.compra, d.arquivo) for d in programa.gabarito()} and len(corrigidos) == 8


# ---------- a conta

PAGINAS = [f"linha um da {n}\nlinha dois da {n}\nlinha três" for n in range(1, 12)]            # 10 letras até o fim da primeira linha das páginas 1 a 9, sem contar espaço


def documento(tipo="termo_de_referencia", comecos="3", fins="8", *, situacao="") -> programa.Documento:
    return programa.Documento("prefeitura", "18715508000131-1-000001/2026", 1, tipo, situacao, *(tuple(map(programa.lugar_de, x.split())) for x in (comecos, fins)))


def parte(tipo="termo_de_referencia", de=3, ate=8, separacao="segura", comeca_em=None, acaba_em=None) -> regra.Parte:
    return regra.Parte(tipo, de, ate, None, separacao, None if separacao == "segura" else "x", comeca_em, acaba_em)


@pytest.mark.parametrize("esperado, partes, conta", [
    (documento(), [parte()], {"certo": 1}),
    (documento(), [], {"errado": 1}),
    (documento(), [parte(separacao="duvidosa")], {"errado": 1}),
    (documento(), [parte(ate=9)], {"errado": 1, "chega e não existe": 1}),
    (documento(fins="8 9"), [parte(ate=9)], {"certo": 1}),
    (documento(fins="6 9"), [parte(ate=8)], {"errado": 1, "chega e não existe": 1}),       # entre dois fins aceitos o corte continua errado
    (documento(comecos="2 3"), [parte(de=2)], {"certo": 1}),
    (documento(), [parte(de=2)], {"errado": 1, "chega e não existe": 1}),
    # o meio da página: a parte tem de cortar na mesma letra
    (documento(comecos="3+10"), [parte()], {"errado": 1, "chega e não existe": 1}),       # sem o corte, a parte leva o fim do documento de antes
    (documento(comecos="3+10"), [parte(comeca_em=PAGINAS[2].index("\n") + 1)], {"certo": 1}),
    (documento(fins="8+10"), [parte()], {"errado": 1, "chega e não existe": 1}),          # a parte que vai até o pé leva o começo do seguinte
    (documento(fins="8+10"), [parte(acaba_em=PAGINAS[7].index("\n"))], {"certo": 1}),
    (documento(fins="8+10"), [parte(acaba_em=PAGINAS[7].rindex("\n"))], {"errado": 1, "chega e não existe": 1}),
    (documento(fins="8"), [parte(acaba_em=len(PAGINAS[7]))], {"certo": 1}),               # o corte depois da última letra é a página inteira
    (documento(fins="7"), [parte(acaba_em=0)], {"certo": 1}),                             # e o corte antes da primeira é a página anterior
    (documento(situacao="o arquivo é de outra compra"), [parte(ate=9)], {"não devia chegar e chegou": 1}),
    (documento(situacao="o arquivo é de outra compra"), [parte(separacao="duvidosa")], {"não devia chegar e não chega": 1}),
])
def test_a_conta_de_um_documento(esperado, partes, conta):
    contado, erros = programa.confere([esperado], partes, PAGINAS)
    assert {quanto: n for (_, quanto), n in contado.items()} == conta
    assert bool(erros) == (set(conta) not in ({"certo"}, {"não devia chegar e não chega"}))


def test_o_titulo_apagado_nao_muda_o_resto_do_texto():
    texto = mentira.arquivo(mentira.edital(), mentira.termo())
    de = len(mentira.edital()) + 1
    sem = programa.sem_os_titulos(texto, [documento(comecos=str(de), fins=str(de + 3))])
    assert "ANEXO I – TERMO DE REFERÊNCIA" in texto and "ANEXO I – TERMO DE REFERÊNCIA" not in sem and "documentodocumento" in sem
    assert [len("".join(pagina.split())) for pagina in sem.split("\f")] == [len("".join(pagina.split())) for pagina in texto.split("\f")]      # os lugares do gabarito continuam valendo
    assert "4. MODELO DE EXECUÇÃO DO OBJETO" in sem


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
        linhas = [["prefeitura", chave, "1", "edital", "", "1", str(edital)], ["prefeitura", chave, "1", "termo_de_referencia", "", str(edital + 1), str(ate_do_termo)],
                  ["prefeitura", chave, "", "estudo_tecnico", "não existe no arquivo", "", ""]]
        (tmp_path / "gabarito.tsv").write_text("\n".join("\t".join(l) for l in [COLUNAS, *linhas]) + "\n", encoding="utf-8")
        monkeypatch.setattr(programa, "GABARITO", tmp_path / "gabarito.tsv")
        monkeypatch.setattr(programa.sys, "argv", ["gabarito", "mede", banco_url])
        return programa.main()

    assert mede(tudo) == 0 and "1 arquivos conferidos, 0 documentos diferentes" in capsys.readouterr().out
    assert mede(tudo - 1) == 1 and "não chega certo: termo_de_referencia" in capsys.readouterr().out
