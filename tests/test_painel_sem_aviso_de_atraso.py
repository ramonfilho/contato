"""A chave avisa_atraso_do_plano da seção [cliente] de instancias/compras.toml (18/12/2026): desligada (o caso de Contagem e o padrão de
quem não escreve a chave), nenhuma palavra de atraso aparece na tela nem na planilha. Ligada, tudo volta como estava. As duas posições
são conferidas na função do banco, na tela (painel, filtro, detalhe), no CSV e no XLSX, e na fonte de ensaio (580 linhas). Os R$ 1.643.502.889,79 em 580 linhas das respostas gravadas do portal são conferidos em scripts/imagens_do_painel.py."""
import base64
import io
import re
import zipfile
from decimal import Decimal

import pytest

from contato import busca_do_piloto, config
from contato import painel_do_plano as pp
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco
from tests.test_painel_do_plano import (HOJE, PCA, _csv, _linhas, _totais_do_csv, _uid, _xlsx, con, fonte,  # noqa: F401 (fixtures)
                                        fonte_com_atraso)
from tests.test_tela_do_piloto import (BASE, CASCATA_TODAS, CHAVE_CENTRAL, CHAVE_SAUDE, EX, EX_COM_ATRASO, SEGREDO, consultar, entrar,
                                       pedido, tratar)


def _tem_atraso(texto: str) -> bool:
    return re.search(r"atrasad|atraso", texto, re.I) is not None


class _Cfg:
    def __init__(self, dados):
        self.dados = dados


def test_contagem_esta_desligada_no_arquivo_de_configuracao_e_quem_nao_escreve_a_chave_tambem():
    assert config.carregar("compras").dados["cliente"][pp.CHAVE_DO_ATRASO] is False
    assert pp.avisa_atraso(config.carregar("compras")) is False
    assert pp.avisa_atraso(_Cfg({"cliente": {"nome": "Outra"}})) is False
    assert pp.avisa_atraso(_Cfg({})) is False and pp.avisa_atraso(None) is False
    assert pp.avisa_atraso(_Cfg({"cliente": {pp.CHAVE_DO_ATRASO: "true"}})) is False   # só o true do TOML liga
    assert pp.avisa_atraso(_Cfg({"cliente": {pp.CHAVE_DO_ATRASO: True}})) is True
    assert "atrasada" not in pp.situacoes_da(False) and "atrasada" in pp.situacoes_da(True)


def test_a_funcao_do_banco_desligada_nao_marca_nenhuma_linha_e_ligada_marca(con):
    uid = _uid(con, "central@teste.invalid")
    desligada = compras_banco.executar(con, "painel.plano", {"usuario_id": uid, "hoje": HOJE})
    assert desligada["avisa_atraso"] is False and not any(i["atrasada"] for i in desligada["itens"]) and len(desligada["itens"]) == 7
    assert all(i["data_desejada"] for i in desligada["itens"])   # a data prevista continua como dado da linha
    chave = busca_do_piloto.chave_do_item(PCA, 3)
    d = compras_banco.executar(con, "painel.detalhe", {"usuario_id": uid, "chave": chave, "hoje": HOJE})
    assert d["atrasada"] is False and d["avisa_atraso"] is False and d["data_desejada"] == "2026-05-01"
    ligada = pp.ler(con, uid, HOJE, True)
    assert ligada["avisa_atraso"] is True and sum(i["atrasada"] for i in ligada["itens"]) == 3
    assert sum(i["atrasada"] for i in _linhas(con, "central@teste.invalid", False).values()) == 0


def test_a_tela_desligada_nao_diz_atraso_em_cartao_filtro_tabela_etiqueta_nem_detalhe(fonte):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    _, saude = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    for sessao in (central, saude):
        for consulta in ("ano=2026", "ano=2026&ordem=situacao&dir=desc", "ano=2026&ordem=data", "ano=2027"):
            corpo = consultar(fonte, "/plano-anual", consulta, sessao)["body"]
            assert not _tem_atraso(corpo), consulta
    corpo = consultar(fonte, "/plano-anual", "ano=2026", central)["body"]
    assert "Itens por situação" in corpo and corpo.count('<li><span class="br-tag sit') == 3   # três cartões de situação, nenhum vazio
    assert "Sem compra encontrada" in corpo and "Por secretaria" in corpo and "Data desejada" in corpo
    assert corpo.count('<th scope="col" class="num">') == 6   # tabela por secretaria (Itens, Valor, 3 situações) e Valor da tabela de linhas
    # o endereço antigo do filtro de atraso não filtra nada e não vira erro: mostra as 7 linhas do ano
    r = consultar(fonte, "/plano-anual", "ano=2026&situacao=atrasada", central)
    assert r["statusCode"] == 200 and "1 a 7 de 7" in re.sub(r"\s+", " ", r["body"]) and 'value="atrasada"' not in r["body"]
    for numero in range(1, 8):
        detalhe = tratar(fonte, f"/plano-anual/{busca_do_piloto.chave_do_item(PCA, numero)}", sessao=central)
        assert detalhe["statusCode"] == 200 and not _tem_atraso(detalhe["body"]), numero


def test_a_tela_ligada_volta_a_dizer_atraso(fonte_com_atraso):
    _, central = entrar(fonte_com_atraso, "central@teste.invalid", CHAVE_CENTRAL)
    corpo = consultar(fonte_com_atraso, "/plano-anual", "ano=2026", central)["body"]
    assert "Atrasada" in corpo and 'value="atrasada"' in corpo and "Atrasada é a linha que passou da data desejada" in corpo
    assert corpo.count('<th scope="col" class="num">') == 7   # uma coluna a mais: Atrasada
    filtrada = consultar(fonte_com_atraso, "/plano-anual", "ano=2026&situacao=atrasada", central)["body"]
    assert "1 a 3 de 3" in re.sub(r"\s+", " ", filtrada)
    detalhe = tratar(fonte_com_atraso, f"/plano-anual/{busca_do_piloto.chave_do_item(PCA, 3)}", sessao=central)["body"]
    assert "Atrasada" in detalhe


def test_a_planilha_desligada_nao_leva_coluna_nem_total_de_atraso(fonte):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    _, saude = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    todas = _csv(fonte, central, "ano=2026")
    assert todas[0] == "Objeto;Secretaria;Valor (R$);Situação;Data desejada;Compra;Contrato;Link da compra" and len(todas) == 1 + 7
    assert all(len(l.split(";")) == 8 for l in todas) and not any(_tem_atraso(l) for l in todas) and not any(";Sim;" in l or ";Não;" in l for l in todas)
    da_saude = _csv(fonte, saude, "ano=2026")
    assert da_saude[0] == "Objeto;Valor (R$);Situação;Data desejada;Compra;Contrato;Link da compra" and len(da_saude) == 1 + 5
    assert len(_csv(fonte, central, "ano=2026&situacao=atrasada")) == 1 + 7   # o filtro antigo é ignorado
    corpo = consultar(fonte, "/plano-anual/exportar", "ano=2026", central)["body"]
    assert not _tem_atraso(corpo)
    c = _totais_do_csv(fonte, central, "ano=2026")
    assert c[-1][1:3] == ["7", "1548000,00"] and all(len(l) == 6 for l in c) and c[1][1:] == ["5", "1038000,00", "1", "1", "3"]
    cabecalho_totais = corpo.split("\r\n\r\n")[1].strip().split("\r\n")[1]
    assert cabecalho_totais == "Secretaria;Itens;Valor (R$);Com contrato;Com compra publicada;Sem compra encontrada"


def test_a_planilha_ligada_leva_a_coluna_e_o_total_de_atraso(fonte_com_atraso):
    _, central = entrar(fonte_com_atraso, "central@teste.invalid", CHAVE_CENTRAL)
    ligada = _csv(fonte_com_atraso, central, "ano=2026")
    assert "Atrasada" in ligada[0] and len(ligada[0].split(";")) == 9
    assert _totais_do_csv(fonte_com_atraso, central, "ano=2026")[1][1:] == ["5", "1038000,00", "1", "1", "3", "2"]


def _texto_do_xlsx(arquivo: zipfile.ZipFile) -> str:
    return " ".join(arquivo.read(n).decode("utf-8", "replace") for n in arquivo.namelist())


def test_o_xlsx_desligado_nao_tem_a_coluna_nem_o_total_de_atraso_em_aba_nenhuma(fonte):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    arquivo = _xlsx(fonte, central, "ano=2026")
    assert not _tem_atraso(_texto_do_xlsx(arquivo)) and "Sem compra encontrada" in _texto_do_xlsx(arquivo)
    # a linha do plano continua inteira: 7 linhas e a data desejada
    aba = arquivo.read("xl/worksheets/sheet1.xml").decode()
    assert aba.count("<row ") == 1 + 7


def test_o_xlsx_ligado_leva_a_coluna_de_atraso(fonte_com_atraso):
    _, central = entrar(fonte_com_atraso, "central@teste.invalid", CHAVE_CENTRAL)
    assert "Atrasada" in _texto_do_xlsx(_xlsx(fonte_com_atraso, central, "ano=2026"))


def test_a_fonte_de_ensaio_desligada_mantem_as_580_linhas_e_o_valor_sem_dizer_atraso(fonte):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    todos = EX.itens(CASCATA_TODAS)
    total = sum((i.valor for i in todos), Decimal(0))   # o R$ 1.643.502.889,79 de verdade é conferido em scripts/imagens_do_painel.py, sobre as respostas gravadas do portal
    assert len(todos) == 580 and total == Decimal("168790828.88")
    corpo = tratar(fonte, "/plano-anual", sessao=central, plano=EX)["body"]
    assert "580</p>" in corpo and "168.790.828,88" in corpo and not _tem_atraso(corpo)
    csv_r = tela.tratar({**pedido("/plano-anual/exportar", sessao=central), "rawQueryString": "ano=2026"}, fonte, SEGREDO, BASE, plano=EX)
    assert len(csv_r["body"].split("\r\n\r\n")[0].split("\r\n")) == 1 + 580 and not _tem_atraso(csv_r["body"])
    xlsx_r = tela.tratar({**pedido("/plano-anual/exportar", sessao=central), "rawQueryString": "ano=2026&formato=xlsx"}, fonte, SEGREDO, BASE, plano=EX)
    assert not _tem_atraso(_texto_do_xlsx(zipfile.ZipFile(io.BytesIO(base64.b64decode(xlsx_r["body"])))))
    detalhe = tratar(fonte, "/plano-anual/1", sessao=central, plano=EX)["body"]
    assert "Data desejada" in detalhe and not _tem_atraso(detalhe)
    ligada = tratar(fonte, "/plano-anual", sessao=central, plano=EX_COM_ATRASO)["body"]
    assert "Atrasada" in ligada
