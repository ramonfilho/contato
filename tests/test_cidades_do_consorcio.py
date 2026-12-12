"""As cidades que compõem cada consórcio (contato/cidades_do_consorcio.py, o leitor contato/fontes/tce_mg_consorcios.py
e as operações consorcios.* da função do banco)."""
from __future__ import annotations

import io
import zipfile

import pytest

from contato import cidades_do_consorcio as cidades
from contato import db
from contato.fontes import tce_mg_consorcios as tce
from contato.lambdas import EventoInvalido, banco
from contato.publicacao import PedidoInvalido
from tests.test_lambdas import na_banco, url_dona  # noqa: F401 - fixtures do pytest

BH, ABAETE, NATERCIA, SAO_PAULO = "3106200", "3100203", "3144409", "3550308"
PREFEITURA, CONSORCIO_DO_VALE, CONSORCIO_DO_SUL = "11111111000111", "44444444000144", "55555555000155"
FORA_DO_CADASTRO, DA_LISTA, AGENCIA = "66666666000166", "99999999000199", "88888888000188"
RATEIO, OUTRO = cidades.RATEIO, cidades.OUTRO_CONTRATO
TABELA = cidades.TABELA


def povoar(con) -> None:
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES (%s, 'Belo Horizonte', 'MG'), (%s, 'Abaeté', 'MG'), "
                    "(%s, 'Natércia', 'MG'), (%s, 'São Paulo', 'SP')", (BH, ABAETE, NATERCIA, SAO_PAULO))
        for cnpj, ibge, tipo, razao in ((PREFEITURA, BH, "prefeitura", "MUNICIPIO DE EXEMPLOPOLIS"),
                                        (CONSORCIO_DO_VALE, BH, "consorcio", "CONSORCIO INTERMUNICIPAL DO VALE"),
                                        (CONSORCIO_DO_SUL, SAO_PAULO, "consorcio", "CONSORCIO DO SUL")):
            con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES (%s, %s, %s, %s)", (cnpj, ibge, tipo, razao))


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("venda", novo_banco_url())
    povoar(conexao)
    yield conexao
    conexao.close()


def par(cnpj: str, ibge: str, fonte: str = RATEIO, data: str | None = "2026-03-01") -> dict:
    return {"cnpj_do_consorcio": cnpj, "ibge_da_cidade": ibge, "de_onde_veio": fonte, "contrato_mais_recente_em": data}


def gravados(con, cnpj: str) -> dict:
    linhas = con.execute(f"SELECT * FROM {TABELA} WHERE cnpj_do_consorcio = %s", (cnpj,))
    return {linha["ibge_da_cidade"]: (linha["de_onde_veio"], linha["contrato_mais_recente_em"]) for linha in linhas}


def test_gravar_grava_o_par_novo_deixa_de_fora_quem_nao_esta_no_cadastro_e_so_fortalece_o_par_que_existe(con):
    primeira = cidades.gravar(con, [par(CONSORCIO_DO_VALE, BH), par(CONSORCIO_DO_VALE, ABAETE, OUTRO, "2024-05-10"),
                                    par(CONSORCIO_DO_SUL, SAO_PAULO, OUTRO, None), par(FORA_DO_CADASTRO, BH),
                                    par(PREFEITURA, ABAETE), par(CONSORCIO_DO_VALE, "9999999")])
    assert primeira == {"gravadas": 3, "atualizadas": 0, "ja_estavam_iguais": 0, "consorcio_fora_do_cadastro": 1,
                        "nao_e_consorcio_no_cadastro": 1, "cidade_fora_do_mapa": 1,
                        "consorcios_fora_do_cadastro": [FORA_DO_CADASTRO]}
    assert gravados(con, CONSORCIO_DO_VALE) == {BH: (RATEIO, "2026-03-01"), ABAETE: (OUTRO, "2024-05-10")}
    assert gravados(con, CONSORCIO_DO_SUL) == {SAO_PAULO: (OUTRO, None)}

    de_novo = cidades.gravar(con, [par(CONSORCIO_DO_VALE, BH), par(CONSORCIO_DO_VALE, ABAETE, OUTRO, "2024-05-10")])
    assert (de_novo["gravadas"], de_novo["atualizadas"], de_novo["ja_estavam_iguais"]) == (0, 0, 2)

    # O rateio mais recente fortalece o par de Abaeté. O outro contrato, mais antigo, não enfraquece o par de BH.
    terceira = cidades.gravar(con, [par(CONSORCIO_DO_VALE, ABAETE, RATEIO, "2025-01-15"),
                                    par(CONSORCIO_DO_VALE, BH, OUTRO, "2020-01-01"),
                                    par(CONSORCIO_DO_SUL, SAO_PAULO, OUTRO, "2023-02-02")])
    assert (terceira["gravadas"], terceira["atualizadas"], terceira["ja_estavam_iguais"]) == (0, 2, 1)
    assert gravados(con, CONSORCIO_DO_VALE) == {BH: (RATEIO, "2026-03-01"), ABAETE: (RATEIO, "2025-01-15")}
    assert gravados(con, CONSORCIO_DO_SUL) == {SAO_PAULO: (OUTRO, "2023-02-02")}
    assert con.execute("SELECT COUNT(*) FROM orgao").fetchone()[0] == 3                 # orgao não é tocada


@pytest.mark.parametrize("linhas", [
    [], "x", [par(CONSORCIO_DO_VALE, BH), "x"], [{"cnpj_do_consorcio": CONSORCIO_DO_VALE, "ibge_da_cidade": BH}],
    [{**par(CONSORCIO_DO_VALE, BH), "nome": "x"}], [par("123", BH)], [par(CONSORCIO_DO_VALE, "31062")],
    [par(CONSORCIO_DO_VALE, BH, "site_do_consorcio")], [par(CONSORCIO_DO_VALE, BH, RATEIO, "10/03/2026")],
    [par(CONSORCIO_DO_VALE, BH, RATEIO, 2026)], [par(CONSORCIO_DO_VALE, BH)] * (cidades.LIMITE_DE_LINHAS + 1),
])
def test_gravar_recusa_o_pedido_fora_da_regra_antes_de_gravar_qualquer_par(con, linhas):
    with pytest.raises(PedidoInvalido):
        cidades.gravar(con, linhas)
    assert con.execute(f"SELECT COUNT(*) FROM {TABELA}").fetchone()[0] == 0


def test_as_leituras_listam_por_consorcio_e_por_cidade_e_dizem_se_a_sede_esta_entre_as_cidades(con):
    cidades.gravar(con, [par(CONSORCIO_DO_VALE, BH), par(CONSORCIO_DO_VALE, ABAETE, OUTRO, "2024-05-10"),
                         par(CONSORCIO_DO_SUL, ABAETE, OUTRO, None)])
    antes = [dict(linha) for linha in con.execute(f"SELECT * FROM {TABELA} ORDER BY 1, 2")]

    do_vale = cidades.cidades_de_um_consorcio(con, CONSORCIO_DO_VALE)
    assert (do_vale["no_cadastro"], do_vale["nome"], do_vale["ibge_da_sede"], do_vale["tipo_no_cadastro"],
            do_vale["total"], do_vale["a_sede_esta_entre_as_cidades"]) == \
        (True, "CONSORCIO INTERMUNICIPAL DO VALE", BH, "consorcio", 2, True)
    assert do_vale["cidades"] == [
        {"ibge": ABAETE, "cidade": "Abaeté", "uf": "MG", "de_onde_veio": OUTRO, "contrato_mais_recente_em": "2024-05-10",
         "e_a_sede": False},
        {"ibge": BH, "cidade": "Belo Horizonte", "uf": "MG", "de_onde_veio": RATEIO,
         "contrato_mais_recente_em": "2026-03-01", "e_a_sede": True}]
    do_sul = cidades.cidades_de_um_consorcio(con, CONSORCIO_DO_SUL)
    assert (do_sul["total"], do_sul["a_sede_esta_entre_as_cidades"]) == (1, False)   # a sede é São Paulo
    desconhecido = cidades.cidades_de_um_consorcio(con, FORA_DO_CADASTRO)
    assert (desconhecido["no_cadastro"], desconhecido["nome"], desconhecido["cidades"], desconhecido["total"]) == \
        (False, None, [], 0)

    abaete = cidades.consorcios_de_uma_cidade(con, ABAETE)
    assert (abaete["no_mapa"], abaete["cidade"], abaete["uf"], abaete["total"]) == (True, "Abaeté", "MG", 2)
    assert abaete["consorcios"] == [
        {"cnpj": CONSORCIO_DO_SUL, "nome": "CONSORCIO DO SUL", "ibge_da_sede": SAO_PAULO, "de_onde_veio": OUTRO,
         "contrato_mais_recente_em": None},
        {"cnpj": CONSORCIO_DO_VALE, "nome": "CONSORCIO INTERMUNICIPAL DO VALE", "ibge_da_sede": BH, "de_onde_veio": OUTRO,
         "contrato_mais_recente_em": "2024-05-10"}]
    assert cidades.consorcios_de_uma_cidade(con, SAO_PAULO)["total"] == 0
    assert cidades.consorcios_de_uma_cidade(con, "9999999") == {"ibge_da_cidade": "9999999", "no_mapa": False,
                                                                "cidade": None, "uf": None, "consorcios": [], "total": 0}
    for pedido in ("123", 1, None, "3106200x", ["3106200"]):
        with pytest.raises(PedidoInvalido):
            cidades.cidades_de_um_consorcio(con, pedido)
        with pytest.raises(PedidoInvalido):
            cidades.consorcios_de_uma_cidade(con, pedido)
    assert [dict(linha) for linha in con.execute(f"SELECT * FROM {TABELA} ORDER BY 1, 2")] == antes   # só leu


def test_contar_separa_quem_tem_cidade_conhecida_quem_nao_tem_e_quem_e_de_minas(con):
    assert cidades.contar(con) == {
        "consorcios": {"no_cadastro": 2, "com_cidades_conhecidas": 0, "sem_cidades_conhecidas": 2,
                       "com_duas_cidades_ou_mais": 0, "com_a_sede_entre_as_cidades": 0},
        "de_minas": {"no_cadastro": 1, "com_cidades_conhecidas": 0, "sem_cidades_conhecidas": 1},
        "pares": 0, "pares_por_fonte": {RATEIO: 0, OUTRO: 0}}
    cidades.gravar(con, [par(CONSORCIO_DO_VALE, BH), par(CONSORCIO_DO_VALE, ABAETE, OUTRO),
                         par(CONSORCIO_DO_SUL, NATERCIA, OUTRO)])
    conta = cidades.contar(con)
    assert conta["consorcios"] == {"no_cadastro": 2, "com_cidades_conhecidas": 2, "sem_cidades_conhecidas": 0,
                                   "com_duas_cidades_ou_mais": 1, "com_a_sede_entre_as_cidades": 1}
    assert conta["de_minas"] == {"no_cadastro": 1, "com_cidades_conhecidas": 1, "sem_cidades_conhecidas": 0}
    assert (conta["pares"], conta["pares_por_fonte"]) == (3, {RATEIO: 1, OUTRO: 2})


def test_a_lambda_banco_grava_le_e_conta_as_cidades_dos_consorcios(na_banco):
    assert {"consorcios.gravar_cidades", "consorcios.cidades_de_um_consorcio", "consorcios.de_uma_cidade",
            "consorcios.contar_cidades_conhecidas"} <= set(banco.OPERACOES)
    dono = db.conectar("venda", na_banco)
    povoar(dono)
    gravou = banco.handler({"op": "consorcios.gravar_cidades", "linhas": [par(CONSORCIO_DO_VALE, ABAETE)]}, None)
    assert gravou["ok"] is True and gravou["resultado"]["gravadas"] == 1
    lido = banco.handler({"op": "consorcios.cidades_de_um_consorcio", "cnpj": CONSORCIO_DO_VALE}, None)
    assert [cidade["ibge"] for cidade in lido["resultado"]["cidades"]] == [ABAETE]
    assert banco.handler({"op": "consorcios.de_uma_cidade", "ibge": ABAETE}, None)["resultado"]["total"] == 1
    assert banco.handler({"op": "consorcios.contar_cidades_conhecidas"}, None)["resultado"]["pares"] == 1
    assert banco.handler({"op": "consorcios.gravar_cidades", "linhas": []}, None)["ok"] is False
    for op, argumentos in (("consorcios.gravar_cidades", {"pares": []}), ("consorcios.cidades_de_um_consorcio", {}),
                           ("consorcios.de_uma_cidade", {"ibge": ABAETE, "uf": "MG"}),
                           ("consorcios.contar_cidades_conhecidas", {"uf": "MG"})):
        with pytest.raises(EventoInvalido):
            banco.executar(dono, op, argumentos)
    dono.close()


# O leitor dos contratos do TCE-MG.

CABECALHO_CONTRATOS = ("seq_contrato;seq_orgao;cod_municipio;cod_orgao;num_anoexercicio;dsc_objetocontrato;"
                       "dat_assinatura;vlr_contrato")
CABECALHO_CONTRATADOS = "seq_contratado;seq_contrato;seq_orgao;cod_orgao;num_doc_credor;dsc_nome_credor"


def _csv(cabecalho: str, linhas: list[str]) -> str:
    return "\n".join([cabecalho, *linhas]) + "\n"


def _zip_da_cidade(ano: int, ibge: str, contratos: list[str], contratados: list[str], codificacao: str = "utf-8") -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        z.writestr(f"{ano}.{ibge}.contrato.contratos.csv", _csv(CABECALHO_CONTRATOS, contratos).encode(codificacao))
        z.writestr(f"{ano}.{ibge}.contrato.contContrato.csv", _csv(CABECALHO_CONTRATADOS, contratados).encode(codificacao))
        z.writestr(f"{ano}.{ibge}.contrato.itemContrato.csv", "seq_item_contrato;seq_contrato\n")
    return saida.getvalue()


def _pasta_do_tce(tmp_path):
    de_2025 = {
        BH: _zip_da_cidade(2025, BH, [
            f"1;10;{BH};01;2025;CONTRATO DE RATEIO 2025 DO CONSORCIO;20250110;1000",
            f"2;10;{BH};01;2025;COMPRA DE PAPEL;20250201;500",
            f"3;10;{BH};01;2025;SERVICOS DE SAUDE;20250601;700",
            f"4;10;{BH};01;2025;SEM CONTRATADO;20250701;1"],
            [f"11;1;10;01;{CONSORCIO_DO_VALE};CONSORCIO INTERMUNICIPAL DO VALE",
             "12;2;10;01;19952313000178;PAPELARIA EXEMPLO LTDA",
             f"13;3;10;01;{DA_LISTA};ASSOCIACAO DE EMPRESAS DE SAUDE"]),
    }
    de_2026 = {
        BH: _zip_da_cidade(2026, BH, [f"5;10;{BH};01;2026;SERVICOS DE SAUDE DO CONSORCIO;20260301;900"],
                           [f"14;5;10;01;{CONSORCIO_DO_VALE};CONSORCIO INTERMUNICIPAL DO VALE"]),
        ABAETE: _zip_da_cidade(2026, ABAETE, [
            f"6;20;{ABAETE};01;2026;Rateio das despesas do consórcio;20260115;300",
            f"7;20;{ABAETE};01;2026;REGULACAO;20260120;100",
            f"8;20;{ABAETE};01;2026;SHOW;20260130;100",
            "9;20;;01;2026;SEM CIDADE;20260130;1"],
            [f"15;6;20;01;{CONSORCIO_DO_SUL};CONSÓRCIO DO SUL",
             f"16;7;20;01;{AGENCIA};AGENCIA REGULADORA DO CONSORCIO DO SUL",
             "17;8;20;01;085***066**;ARTISTA DA CIDADE",
             f"18;9;20;01;{CONSORCIO_DO_SUL};CONSÓRCIO DO SUL"], codificacao="latin-1"),
    }
    for ano, cidades_do_ano in ((2025, de_2025), (2026, de_2026)):
        with zipfile.ZipFile(tmp_path / f"SICOM.{ano}.todos_municipios.contrato.zip", "w") as z:
            for ibge, conteudo in cidades_do_ano.items():
                z.writestr(f"SICOM.{ano}.{ibge}.contrato.zip", conteudo)
    (tmp_path / "SICOM.2026.todos_municipios.orgao.zip").write_bytes(b"nao e lido")
    (tmp_path / "manifesto.json").write_text("{}", encoding="utf-8")
    return tmp_path


def test_o_leitor_do_tce_mg_liga_a_cidade_ao_consorcio_pelo_contrato_e_o_rateio_vale_mais(tmp_path):
    pasta = _pasta_do_tce(tmp_path)
    assert [a.name for a in tce.arquivos_de_contratos(pasta)] == ["SICOM.2025.todos_municipios.contrato.zip",
                                                                  "SICOM.2026.todos_municipios.contrato.zip"]
    lido = tce.ler(pasta, consorcios=[DA_LISTA])
    assert (lido["arquivos"], lido["cidades"], lido["contratos"], lido["contratos_com_consorcio"]) == \
        (["SICOM.2025.todos_municipios.contrato.zip", "SICOM.2026.todos_municipios.contrato.zip"], 2, 8, 4)
    assert lido["pares"] == [
        {"cnpj_do_consorcio": CONSORCIO_DO_VALE, "ibge_da_cidade": BH, "de_onde_veio": RATEIO,
         "contrato_mais_recente_em": "2026-03-01", "contratos": 2, "nome_do_consorcio": "CONSORCIO INTERMUNICIPAL DO VALE"},
        {"cnpj_do_consorcio": CONSORCIO_DO_SUL, "ibge_da_cidade": ABAETE, "de_onde_veio": RATEIO,
         "contrato_mais_recente_em": "2026-01-15", "contratos": 1, "nome_do_consorcio": "CONSÓRCIO DO SUL"},
        {"cnpj_do_consorcio": DA_LISTA, "ibge_da_cidade": BH, "de_onde_veio": OUTRO,
         "contrato_mais_recente_em": "2025-06-01", "contratos": 1, "nome_do_consorcio": "ASSOCIACAO DE EMPRESAS DE SAUDE"}]
    assert tce.linhas_para_gravar(lido["pares"])[2] == par(DA_LISTA, BH, OUTRO, "2025-06-01")
    # Sem a lista, o contratado que só é consórcio pelo CNPJ fica de fora, e a agência reguladora continua fora.
    assert [p["cnpj_do_consorcio"] for p in tce.ler(pasta)["pares"]] == [CONSORCIO_DO_VALE, CONSORCIO_DO_SUL]


def test_os_pares_do_leitor_entram_na_tabela_pela_gravacao(con, tmp_path):
    lido = tce.ler(_pasta_do_tce(tmp_path), consorcios=[DA_LISTA])
    resultado = cidades.gravar(con, tce.linhas_para_gravar(lido["pares"]))
    assert (resultado["gravadas"], resultado["consorcio_fora_do_cadastro"], resultado["consorcios_fora_do_cadastro"]) == \
        (2, 1, [DA_LISTA])
    assert cidades.contar(con)["consorcios"]["com_cidades_conhecidas"] == 2
