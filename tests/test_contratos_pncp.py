"""A lista de contratos do PNCP no mesmo leitor das compras (migração 0007, 08/12/2026).

O banco é o Postgres de teste, pela Lambda banco chamada direto, e o PNCP é a FonteFalsa de test_carga_mapa, sem rede.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.parse
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from carga_mapa import armazem as arm  # noqa: E402
from carga_mapa import compra, laco, pncp  # noqa: E402
from carga_mapa import publicacao as leitor  # noqa: E402
from contato import publicacao  # noqa: E402
from contato.lambdas import banco  # noqa: E402
from tests.test_carga_mapa import FonteFalsa, FonteQueAnda, FonteQueCai, FonteQueRepete, cliente_de, cliente_que_volta  # noqa: E402
from tests.test_lambdas import FUNCAO_BANCO, InvocadorLocal, na_banco, url_dona  # noqa: E402, F401
from tests.test_publicacao import AGORA, item, ler, marcar_completos, pecas, quantas  # noqa: E402

CAMPO = pncp.CAMPO_HORA[pncp.ROTA_CONTRATOS]
DIA = "2026-12-04"  # um dia fechado em 08/12/2026
DE_SP = {"ufSigla": "SP", "codigoIbge": "3550308", "municipioNome": "São Paulo", "codigoUnidade": "1",
         "nomeUnidade": "Prefeitura Municipal"}


def contrato(n: int, dia: str = DIA, **mudar) -> dict:
    """Um contrato como a lista /v1/contratos devolve, só com os campos que o leitor usa."""
    base = {
        "numeroControlePNCP": f"{n:014d}-2-{n:06d}/2026",
        "numeroControlePncpCompra": f"{n:014d}-1-{n:06d}/2026",
        "anoContrato": 2026,
        "sequencialContrato": n,
        "processo": f"{n}/2026",
        "tipoContrato": {"id": 1, "nome": "Contrato (termo inicial)"},
        "objetoContrato": f"objeto do contrato {n}",
        "tipoPessoa": "PJ",
        "niFornecedor": f"{n + 500:014d}",
        "nomeRazaoSocialFornecedor": f"FORNECEDOR {n} LTDA",
        "valorInicial": 120000.0,
        "valorGlobal": 132000.5,
        "dataAssinatura": "2026-11-30",
        "dataVigenciaInicio": "2026-12-01",
        "dataVigenciaFim": "2027-11-30",
        "dataPublicacaoPncp": f"{dia}T08:{n // 60 % 60:02d}:{n % 60:02d}",
        "dataAtualizacaoGlobal": f"{dia}T09:00:00",
        "usuarioNome": "Sistema de Contratos Exemplo",
        "orgaoEntidade": {"cnpj": f"{n:014d}", "razaoSocial": f"MUNICIPIO {n}", "esferaId": "M", "poderId": "E"},
        "unidadeOrgao": {"ufSigla": "MG", "codigoIbge": "3106200", "municipioNome": "Exemplópolis",
                         "codigoUnidade": "1", "nomeUnidade": "Prefeitura Municipal"},
    }
    base.update(mudar)
    return base


class FonteDasDuas:
    """As duas listas do PNCP no teste: a rota de contratos devolve os contratos e as outras devolvem as compras."""

    def __init__(self, compras: list[dict], contratos: list[dict]) -> None:
        self.compras, self.contratos = FonteFalsa(compras), FonteFalsa(contratos)
        self.urls: list[str] = []

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.urls.append(url)
        return (self.contratos if "/v1/contratos" in url else self.compras)(url)

    def pediu_contratos(self) -> bool:
        return any("/v1/contratos" in url for url in self.urls)


def marcar_contratos_completos(memoria: leitor.BancoMemoria, agora: datetime, *menos: str) -> None:
    """Põe no registro, como completos (zero de zero), os dias da janela de 365 dias que o teste não quer ler."""
    for data in laco.dias_fechados(agora, laco.DIAS_CONFERIDOS_CONTRATOS):
        if data.isoformat() not in menos:
            memoria.gravar_leituras([leitor.leitura_contratos(data.strftime("%Y%m%d"), 0)])


def ler_contratos(cfg: laco.Config, fonte, armazem, publicador, agora: datetime, banco_do_teste) -> dict:
    return laco.reler_incompletos(cfg, 0, cliente_de(fonte), armazem, publicador, agora, lambda: True, banco_do_teste,
                                  laco.lista_de_contratos(cfg))


# ---------- o pedido ao PNCP ----------

def test_url_dos_contratos_pede_a_pagina_de_500_sem_modalidade_e_sem_uf():
    url = pncp.montar_url(pncp.ROTA_CONTRATOS, "20261204", 0, 3, uf="MG")
    assert url.startswith("https://www.pncp.gov.br/api/consulta/v1/contratos?")
    assert urllib.parse.parse_qs(urllib.parse.urlsplit(url).query) == {
        "dataInicial": ["20261204"], "dataFinal": ["20261204"], "pagina": ["3"], "tamanhoPagina": ["500"]}
    assert CAMPO == "dataPublicacaoPncp"
    # a lista de compras continua com a página de 50
    assert "tamanhoPagina=50" in pncp.montar_url("publicacao", "20261204", 8, 1)


def test_a_espera_do_pedido_de_contratos_cabe_na_margem_que_o_laco_guarda_para_ele():
    assert (pncp.TAMANHO_PAGINA_CONTRATOS, pncp.LIMITE_CONTRATOS_S) == (500, 55.0)
    # o Portal que não responde: cada pedido gasta os 55 s inteiros. Só cabem dois no teto da página, e o terceiro não começa
    agora = [0.0]

    def nao_responde(url: str) -> tuple[int, bytes]:
        agora[0] += pncp.LIMITE_CONTRATOS_S
        raise TimeoutError("timed out")

    cliente = pncp.cliente_contratos()
    cliente._buscar, cliente._relogio = nao_responde, lambda: agora[0]
    cliente._dormir = lambda s: agora.__setitem__(0, agora[0] + s)
    with pytest.raises(pncp.FonteFora, match="TimeoutError"):
        cliente.pagina(pncp.ROTA_CONTRATOS, "20261204", 0, 1)
    assert cliente.pedidos == 2 and agora[0] == 112.0 <= pncp.TETO_DA_PAGINA_CONTRATOS_S
    assert pncp.TETO_DA_PAGINA_CONTRATOS_S * 1000 < laco.MARGEM_CONTRATOS_MS == 150_000
    assert laco.MARGEM_CONTRATOS_MS > laco.MARGEM_MS


# ---------- a linha do contrato ----------

def test_a_linha_do_contrato_leva_orgao_fornecedor_valor_vigencia_link_e_a_compra_de_origem():
    linha = leitor.linha_contrato(contrato(7), CAMPO)
    assert set(linha) == set(publicacao.CAMPOS)  # o leitor manda exatamente os campos que o banco confere
    assert (linha["fonte"], linha["etapa"], linha["chave_origem"]) == ("pncp", "contrato", "00000000000007-2-000007/2026")
    assert (linha["cnpj_orgao"], linha["orgao"], linha["esfera"], linha["poder"]) == (
        "00000000000007", "MUNICIPIO 7", "M", "E")
    assert (linha["uf"], linha["ibge"], linha["municipio"]) == ("MG", "3106200", "Exemplópolis")
    assert (linha["objeto"], linha["processo"]) == ("objeto do contrato 7", "7/2026")
    assert (linha["fornecedor_cnpj"], linha["fornecedor"]) == ("00000000000507", "FORNECEDOR 7 LTDA")
    assert (linha["valor_estimado"], linha["valor_final"]) == (120000.0, 132000.5)
    assert (linha["assinada_em"], linha["vigencia_inicio"], linha["vigencia_fim"]) == (
        "2026-11-30", "2026-12-01", "2027-11-30")
    assert linha["publicada_em"] == "2026-12-04T08:00:07-03:00"
    assert linha["chave_compra"] == "00000000000007-1-000007/2026"
    assert linha["link_fonte"] == "https://pncp.gov.br/app/contratos/00000000000007/2026/7"
    assert (linha["tipo"], linha["plataforma"]) == ("Contrato (termo inicial)", "Sistema de Contratos Exemplo")
    # a lista de contratos não traz modalidade, base legal, situação nem endereço de documento
    vazias = ("modalidade", "modalidade_nome", "modo_disputa", "amparo_legal", "registro_preco", "permite_adesao",
              "situacao", "abre_em", "encerra_em", "link_origem", "documento_url", "numero_da_compra", "atualizada_no_portal_em")
    assert all(linha[coluna] is None for coluna in vazias) and linha["cancelada"] == 0


def test_fornecedor_pessoa_fisica_nao_sai_do_leitor_e_campo_que_falta_vira_nulo():
    fisica = contrato(8, tipoPessoa="PF", niFornecedor="***000000**", nomeRazaoSocialFornecedor="PESSOA DE EXEMPLO",
                      dataVigenciaFim="", dataAssinatura="2026-11-30T00:00:00", numeroControlePncpCompra=None,
                      sequencialContrato=None, tipoContrato={"id": 7, "nome": "Empenho"})
    linha = leitor.linha_contrato(fisica, CAMPO)
    assert (linha["fornecedor_cnpj"], linha["fornecedor"]) == (None, None)
    assert (linha["vigencia_fim"], linha["assinada_em"]) == (None, "2026-11-30")
    assert (linha["tipo"], linha["chave_compra"], linha["link_fonte"]) == ("Empenho", None, None)


def test_as_linhas_dos_contratos_cortam_pela_uf_no_codigo_e_nao_repetem_o_numero_de_controle():
    de_sp = contrato(3, unidadeOrgao=DE_SP)
    itens = [contrato(1), contrato(2), de_sp, contrato(1, objetoContrato="objeto novo"),
             {"objetoContrato": "sem número de controle"}]
    todas = leitor.linhas_contratos(itens, CAMPO)
    assert [linha["chave_origem"] for linha in todas] == [
        contrato(1)["numeroControlePNCP"], contrato(2)["numeroControlePNCP"], de_sp["numeroControlePNCP"]]
    assert todas[0]["objeto"] == "objeto novo"  # a última leitura do mesmo número vale
    assert [linha["uf"] for linha in leitor.linhas_contratos(itens, CAMPO, uf="MG")] == ["MG", "MG"]


def test_a_linha_do_registro_dos_contratos_nao_tem_modalidade():
    leitura = leitor.leitura_contratos("20261204", 9057)
    assert leitura == {"fonte": "pncp", "lista": "contrato", "pedaco": DIA, "etapa": "contrato", "modalidade": None,
                       "dia": DIA, "total_fonte": 9057}
    assert set(leitura) == set(publicacao.CAMPOS_LEITURA)


# ---------- a chave e a janela ----------

def test_o_terraform_leva_a_chave_dos_contratos_e_ela_esta_ligada():
    terraform = Path(__file__).resolve().parent.parent / "carga_mapa" / "terraform"
    laco_tf = (terraform / "laco.tf").read_text(encoding="utf-8")
    # com o robô de histórico ligado, só ele lê contrato, e a chave do laço fica em 0
    # com ele desligado (11/12/2026), a chave do laço volta a 1
    assert 'CARGA_GRAVA_CONTRATOS = var.grava_contratos ? "1" : "0"' in laco_tf
    # a chave entra só na função do laço, porque a reserva diária não lê contrato
    assert laco_tf.count("CARGA_GRAVA_CONTRATOS") == 1
    variaveis = (terraform / "variables.tf").read_text(encoding="utf-8")
    # ligada desde 08/12/2026, e desligar é uma PR que volta o padrão para false
    assert re.search(r'variable "grava_contratos" \{[^}]*default\s*=\s*true', variaveis, re.DOTALL)


def test_a_chave_dos_contratos_nasce_desligada_e_so_vale_junto_com_o_banco(tmp_path):
    assert laco.config_do_ambiente({}).grava_contratos is False
    assert laco.config_do_ambiente({"CARGA_GRAVA_CONTRATOS": "1"}).grava_contratos is True
    assert laco.config_do_ambiente({}).paginas_contratos == 10
    assert laco.config_do_ambiente({"CARGA_PAGINAS_CONTRATOS": "4"}).paginas_contratos == 4
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    marcar_completos(memoria, AGORA)
    # sem a chave dos contratos, o laço com o banco não pede a lista de contratos
    fonte = FonteDasDuas([item(1, "2026-12-08")], [contrato(1)])
    resultado = laco.rodar(laco.Config(grava_publicacao=True), cliente_de(fonte), armazem, publicador, AGORA,
                           registrar=lambda _: None, banco=memoria)
    assert resultado["erros"] == [] and "contratos" not in resultado and not fonte.pediu_contratos()
    # com a chave dos contratos e sem o banco (a chave da publicação desligada), também não pede
    resultado = laco.rodar(laco.Config(grava_contratos=True), cliente_de(fonte), armazem, publicador,
                           AGORA + timedelta(minutes=15), registrar=lambda _: None)
    assert resultado["erros"] == [] and "contratos" not in resultado and not fonte.pediu_contratos()
    assert all(linha["etapa"] == "compra" for linha in memoria.publicacoes.values())


def test_a_janela_dos_contratos_tem_365_dias_e_anda_do_dia_mais_novo_para_o_mais_velho(tmp_path):
    dias = laco.dias_fechados(AGORA, laco.DIAS_CONFERIDOS_CONTRATOS)
    assert laco.DIAS_CONFERIDOS_CONTRATOS == 365
    assert (dias[0].isoformat(), dias[-1].isoformat(), len(dias)) == ("2026-12-05", "2025-12-08", 363)
    assert len(laco.dias_fechados(AGORA)) == 28  # a janela das compras continua com 30 dias
    antigo, novo = "2025-12-10", "2026-12-03"
    itens = [contrato(n, antigo) for n in range(3)] + [contrato(n, novo) for n in range(10, 15)]
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    marcar_contratos_completos(memoria, AGORA, antigo, novo)
    cfg = laco.Config(grava_publicacao=True, grava_contratos=True, paginas_contratos=3)
    resumo = ler_contratos(cfg, FonteFalsa(itens), armazem, publicador, AGORA, memoria)
    assert (resumo["dias"], resumo["paginas"], resumo["publicacoes"]) == ([novo, antigo], 2, 8)
    assert resumo["abaixo"] == [] and resumo["alertas"] == []
    assert memoria.leituras[("pncp", "contrato", antigo)]["total_gravado"] == 3


# ---------- a leitura em fatias ----------

def test_a_leitura_dos_contratos_anda_em_fatias_e_a_rodada_seguinte_continua_do_cursor(tmp_path):
    itens = [contrato(n) for n in range(1200)]  # 3 páginas de 500
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    marcar_contratos_completos(memoria, AGORA, DIA)
    cfg = laco.Config(grava_publicacao=True, grava_contratos=True, paginas_contratos=2)
    fonte = FonteFalsa(itens)
    chave = ("pncp", "contrato", DIA)

    primeira = ler_contratos(cfg, fonte, armazem, publicador, AGORA, memoria)
    assert (primeira["dias"], primeira["paginas"], primeira["novos"], primeira["publicacoes"]) == ([DIA], 2, 1000, 1000)
    assert primeira["abaixo"] == [DIA] and primeira["alertas"] == []
    # o dia fecha contra o total que o Portal disse ter
    assert (memoria.leituras[chave]["total_fonte"], memoria.leituras[chave]["total_gravado"]) == (1200, 1000)
    estado = arm.ler_json(armazem, arm.chave_releitura(pncp.ROTA_CONTRATOS, 0))
    assert estado["cursores"][DIA]["pagina"] == 2 and DIA not in estado["relidos"]
    assert all("/v1/contratos?" in url and "tamanhoPagina=500" in url for url in fonte.urls)

    segunda = ler_contratos(cfg, fonte, armazem, publicador, AGORA + timedelta(minutes=15), memoria)
    assert (segunda["paginas"], segunda["novos"], segunda["abaixo"]) == (2, 200, [])
    assert memoria.leituras[chave]["total_gravado"] == 1200 and laco.completo(memoria.leituras[chave])
    estado = arm.ler_json(armazem, arm.chave_releitura(pncp.ROTA_CONTRATOS, 0))
    assert estado["cursores"] == {} and DIA in estado["relidos"]

    terceira = ler_contratos(cfg, fonte, armazem, publicador, AGORA + timedelta(minutes=30), memoria)
    assert (terceira["paginas"], terceira["dias"]) == (0, [])  # o dia completo não é lido de novo
    # contrato não vira evento, e o bruto fica na pasta da rota de contratos
    assert publicador.entradas == [] and (primeira["eventos"], primeira["abertas"]) == (0, 0)
    assert len(memoria.publicacoes) == 1200
    assert all(linha["etapa"] == "contrato" for linha in memoria.publicacoes.values())
    assert len(list(tmp_path.glob("bruto/pncp/contratos/**/*.json"))) == 2  # um arquivo por fatia


def _le_ate_completar(fonte, tmp_path) -> tuple[leitor.BancoMemoria, list[dict]]:
    """Roda a conferência dos contratos do dia 04/12, com um dia entre uma rodada e outra, até o registro ter o dia inteiro."""
    (armazem, publicador), memoria, rodadas = pecas(tmp_path), leitor.BancoMemoria(), []
    cfg = laco.Config(grava_publicacao=True, grava_contratos=True, paginas_contratos=40)
    for n in range(3):
        agora = AGORA + timedelta(hours=25 * n)
        marcar_contratos_completos(memoria, agora, DIA)
        rodadas.append(ler_contratos(cfg, fonte, armazem, publicador, agora, memoria))
        if laco.completo(memoria.leituras.get(("pncp", "contrato", DIA))):
            break
    return memoria, rodadas


def _fora_do_banco(fonte: FonteFalsa, memoria: leitor.BancoMemoria) -> list[str]:
    return [i["numeroControlePNCP"] for i in fonte.itens if ("pncp", i["numeroControlePNCP"]) not in memoria.publicacoes]


def test_achado_a5_uma_resposta_vazia_por_engano_nao_da_por_lido_o_dia_inteiro_de_contratos(tmp_path):
    fonte = FonteQueAnda([contrato(n) for n in range(1200)], vazias={1})
    memoria, rodadas = _le_ate_completar(fonte, tmp_path)
    assert _fora_do_banco(fonte, memoria) == [] and len(rodadas) == 2
    assert "vazia" in rodadas[0]["erro"] and rodadas[0]["dias"] == []  # na primeira o dia ficou sem linha no registro


def test_achado_a5_a_lista_de_contratos_que_vem_vazia_ate_no_mes_nunca_da_o_dia_por_lido(tmp_path):
    fonte = FonteFalsa([])
    memoria, rodadas = _le_ate_completar(fonte, tmp_path)
    assert len(rodadas) == 3 and ("pncp", "contrato", DIA) not in memoria.leituras
    assert [rodada["abaixo"] for rodada in rodadas] == [[DIA]] * 3  # e ele aparece na lista do que falta


@pytest.mark.parametrize("sai", [3, 900])  # um contrato já lido e um que ainda não foi lido
def test_achado_a7_o_contrato_excluido_durante_a_leitura_nao_deixa_outro_fora_do_banco(tmp_path, sai):
    fonte = FonteQueAnda([contrato(n) for n in range(2100)],
                         lambda f: f.itens.pop(sai) if len(f.itens) == 2100 and len(f.urls) == 2 else None)
    memoria, rodadas = _le_ate_completar(fonte, tmp_path)
    assert len(fonte.itens) == 2099 and _fora_do_banco(fonte, memoria) == []
    assert len(rodadas) <= 2 and laco.completo(memoria.leituras[("pncp", "contrato", DIA)])


def test_o_contrato_que_entra_no_meio_da_lista_ja_lida_e_achado_na_leitura_seguinte(tmp_path):
    # Um contrato já lido sai, e outro entra na parte já lida. O total volta ao que era, e a conta bateria sem o que entrou.
    def mexe(fonte: FonteFalsa) -> None:
        if len(fonte.urls) == 2 and len(fonte.itens) == 2100:
            fonte.itens.pop(3)
        elif len(fonte.urls) == 5 and len(fonte.itens) == 2099:
            fonte.itens.insert(10, contrato(7000))

    fonte = FonteQueAnda([contrato(n) for n in range(2100)], mexe)
    memoria, rodadas = _le_ate_completar(fonte, tmp_path)
    if len(rodadas) == 1:  # o registro já dava o dia por completo, e quem o traz de volta é a conta da leitura
        marcar_contratos_completos(memoria, AGORA + timedelta(hours=25), DIA)
        cfg = laco.Config(grava_publicacao=True, grava_contratos=True, paginas_contratos=40)
        ler_contratos(cfg, fonte, *pecas(tmp_path), AGORA + timedelta(hours=25), memoria)
    assert _fora_do_banco(fonte, memoria) == []


def test_a_conta_e_a_da_leitura_e_o_contrato_a_mais_no_banco_nao_esconde_o_que_nao_veio(tmp_path):
    # O banco tem um contrato que o órgão excluiu do Portal, e na leitura do dia outro não veio. O banco fica com 1.200 de 1.200.
    fonte, (armazem, publicador), memoria = FonteQueRepete([contrato(n) for n in range(1200)], pagina=2), pecas(tmp_path), leitor.BancoMemoria()
    memoria.gravar_publicacoes(leitor.linhas_contratos([contrato(9000)], CAMPO, None))
    cfg = laco.Config(grava_publicacao=True, grava_contratos=True, paginas_contratos=40)
    rodadas = []
    for n in range(2):
        marcar_contratos_completos(memoria, AGORA + timedelta(hours=25 * n), DIA)
        rodadas.append(ler_contratos(cfg, fonte, armazem, publicador, AGORA + timedelta(hours=25 * n), memoria))
        if n == 0:
            assert laco.completo(memoria.leituras[("pncp", "contrato", DIA)]) and rodadas[0]["abaixo"] == [DIA]
    assert _fora_do_banco(fonte, memoria) == [] and rodadas[1]["abaixo"] == []


class FonteComDiaRuim(FonteFalsa):
    """A FonteFalsa que devolve o código ruim em todo pedido de certos dias."""

    def __init__(self, itens: list[dict], ruins: dict[str, int]) -> None:
        super().__init__(itens)
        self.ruins = ruins

    def __call__(self, url: str) -> tuple[int, bytes]:
        dia = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["dataInicial"][0]
        if dia in self.ruins:
            self.urls.append(url)
            return self.ruins[dia], b""
        return super().__call__(url)

    def dias(self) -> list[str]:
        """Os dias pedidos desde a última pergunta, sem repetir os seguidos."""
        dias = [urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["dataInicial"][0] for url in self.urls]
        self.urls.clear()
        return [dia for n, dia in enumerate(dias) if n == 0 or dias[n - 1] != dia]


@pytest.mark.parametrize("codigo", [403, 500, 429])
@pytest.mark.parametrize("ja_lido", [False, True])
def test_o_dia_fechado_que_o_portal_recusa_sempre_nao_segura_os_mais_velhos_e_vai_para_o_alerta(tmp_path, codigo, ja_lido):
    """Até 25/12/2026 toda rodada recomeçava pelo dia recusado, que é o mais novo, e os mais velhos nunca eram relidos."""
    dias = ("2026-12-02", "2026-12-03", "2026-12-04")
    cfg, memoria = laco.Config(grava_publicacao=True, grava_contratos=True, paginas_contratos=60), leitor.BancoMemoria()
    armazem, publicador = pecas(tmp_path)
    for amanha in (0, 1):  # a última rodada é do dia seguinte, com um dia fechado a mais na janela
        marcar_contratos_completos(memoria, AGORA + timedelta(days=amanha), *dias)
    fonte = FonteComDiaRuim([contrato(10 * n + k, dia) for n, dia in enumerate(dias) for k in range(3)], {"20261204": codigo})
    if ja_lido:  # o registro do dia já existe, abaixo do total
        memoria.gravar_leituras([leitor.leitura_contratos("20261204", 3)])

    def rodada(quando: datetime) -> dict:
        return ler_contratos(cfg, fonte, armazem, publicador, quando, memoria)

    primeira = rodada(AGORA)
    assert fonte.dias() == ["20261204"] and primeira["publicacoes"] == 0 and f"HTTP {codigo}" in primeira["erro"]
    segunda = rodada(AGORA + timedelta(minutes=15))
    assert fonte.dias() == ["20261203", "20261202", "20261204"] and segunda["publicacoes"] == 6
    for minutos in (30, 45, 60):  # na mesma queda ninguém é avisado
        assert rodada(AGORA + timedelta(minutes=minutos))["alertas"] == []
    seguinte = rodada(AGORA + timedelta(hours=21))
    assert seguinte["alertas"] == seguinte["abaixo"] == ["2026-12-04"]
    detalhe = json.loads(publicador.entradas[-1]["Detail"])
    assert detalhe["quantos"] == 1 and detalhe["dias"].startswith("2026-12-04: o portal recusou 2 vezes, a última em ")
    fonte.ruins = {}
    volta = rodada(AGORA + timedelta(hours=22))
    assert (volta["publicacoes"], volta["abaixo"], len(memoria.publicacoes)) == (3, [], 9)


def test_dois_dias_recusados_nao_se_seguram_um_ao_outro(tmp_path):
    dias = ("2026-12-02", "2026-12-03", "2026-12-04")
    cfg, memoria = laco.Config(grava_publicacao=True, grava_contratos=True, paginas_contratos=60), leitor.BancoMemoria()
    armazem, publicador = pecas(tmp_path)
    marcar_contratos_completos(memoria, AGORA, *dias)
    fonte, pedidos = FonteComDiaRuim([contrato(n, dia) for n, dia in enumerate(dias)], {"20261204": 403, "20261203": 500}), []
    for n in range(5):
        ler_contratos(cfg, fonte, armazem, publicador, AGORA + timedelta(minutes=15 * n), memoria)
        pedidos.append(fonte.dias())
    assert pedidos == [["20261204"], ["20261203"], ["20261202", "20261204", "20261203"], ["20261204", "20261203"], ["20261204", "20261203"]]


def test_com_uf_na_configuracao_o_registro_fica_sem_o_total_e_o_dia_no_meio_continua_do_cursor(tmp_path):
    itens = [contrato(n) for n in range(1100)] + [contrato(n, unidadeOrgao=DE_SP) for n in range(1100, 1200)]
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    marcar_contratos_completos(memoria, AGORA, DIA)
    cfg = laco.Config(uf="MG", grava_publicacao=True, grava_contratos=True, paginas_contratos=2)
    fonte = FonteFalsa(itens)
    primeira = ler_contratos(cfg, fonte, armazem, publicador, AGORA, memoria)
    linha = memoria.leituras[("pncp", "contrato", DIA)]
    # o total do Portal é do Brasil inteiro e não serve de régua para uma UF
    assert (primeira["publicacoes"], linha["total_fonte"], linha["total_gravado"]) == (1000, None, 1000)
    segunda = ler_contratos(cfg, fonte, armazem, publicador, AGORA + timedelta(minutes=15), memoria)
    assert segunda["dias"] == [DIA] and segunda["publicacoes"] == 100  # os 100 de SP ficam fora
    assert memoria.leituras[("pncp", "contrato", DIA)]["total_gravado"] == 1100
    assert {linha["uf"] for linha in memoria.publicacoes.values()} == {"MG"}


# ---------- a rodada inteira ----------

def test_rodar_le_os_contratos_depois_das_compras_e_sem_tempo_nao_pede_pagina(tmp_path):
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    marcar_completos(memoria, AGORA)
    marcar_contratos_completos(memoria, AGORA, DIA)
    cfg = laco.Config(grava_publicacao=True, grava_contratos=True)
    fonte = FonteDasDuas([item(n, "2026-12-08") for n in range(3)], [contrato(n) for n in range(4)])
    registros: list[str] = []
    # sem tempo para um pedido inteiro de contratos, a rodada lê as compras e não pede a lista de contratos
    resultado = laco.rodar(cfg, cliente_de(fonte), armazem, publicador, AGORA, registrar=registros.append,
                           banco=memoria, tem_tempo_contratos=lambda: False)
    assert resultado["erros"] == [] and resultado["contratos"] == {"sem_tempo": True}
    assert not fonte.pediu_contratos()
    assert json.loads(registros[-1]) == {"laco": "pncp", "lista": "contrato", "sem_tempo": True}

    das_compras, dos_contratos = cliente_de(fonte), cliente_de(fonte)
    resultado = laco.rodar(cfg, das_compras, armazem, publicador, AGORA + timedelta(minutes=15),
                           registrar=registros.append, banco=memoria,
                           cliente_contratos=dos_contratos)
    assert resultado["erros"] == []
    assert (resultado["contratos"]["dias"], resultado["contratos"]["publicacoes"]) == ([DIA], 4)
    assert dos_contratos.pedidos == 1 and resultado["pedidos"] == das_compras.pedidos + 1
    # o primeiro pedido de contratos vem depois do último pedido de compras
    primeiro = next(n for n, url in enumerate(fonte.urls) if "/v1/contratos" in url)
    assert all("/v1/contratos" in url for url in fonte.urls[primeiro:])
    etapas = sorted(linha["etapa"] for linha in memoria.publicacoes.values())
    assert etapas == ["compra"] * 3 + ["contrato"] * 4
    assert json.loads(registros[-1])["lista"] == "contrato"


def test_pncp_fora_so_na_lista_de_contratos_nao_derruba_a_rodada_das_compras(tmp_path):
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    marcar_completos(memoria, AGORA)
    marcar_contratos_completos(memoria, AGORA, DIA)
    cfg = laco.Config(grava_publicacao=True, grava_contratos=True)
    fonte = FonteDasDuas([item(n, "2026-12-08") for n in range(3)], [contrato(n) for n in range(4)])
    fonte.contratos.falhas = [500] * 40
    resultado = laco.rodar(cfg, cliente_de(fonte), armazem, publicador, AGORA, registrar=lambda _: None,
                           banco=memoria)
    assert resultado["erros"] == [] and resultado["contratos"]["erro"]
    assert resultado["contratos"]["publicacoes"] == 0


def test_banco_que_recusa_o_contrato_vira_erro_da_rodada_sem_perder_as_compras(tmp_path):
    class BancoQueRecusaContrato(leitor.BancoMemoria):
        def gravar_publicacoes(self, lista: list[dict]) -> int:
            if any(linha["etapa"] == "contrato" for linha in lista):
                raise compra.CompraNaoGravada("a função do banco recusou o contrato")
            return super().gravar_publicacoes(lista)

    armazem, publicador = pecas(tmp_path)
    memoria = BancoQueRecusaContrato()
    marcar_completos(memoria, AGORA)
    marcar_contratos_completos(memoria, AGORA, DIA)
    cfg = laco.Config(grava_publicacao=True, grava_contratos=True)
    fonte = FonteDasDuas([item(n, "2026-12-08") for n in range(3)], [contrato(n) for n in range(4)])
    resultado = laco.rodar(cfg, cliente_de(fonte), armazem, publicador, AGORA, registrar=lambda _: None,
                           banco=memoria)
    assert resultado["erros"] == ["contratos: a função do banco recusou o contrato"]
    assert resultado["contratos"] == {"erro": "a função do banco recusou o contrato"}
    assert len(memoria.publicacoes) == 3


# ---------- o banco de verdade ----------

def test_os_contratos_entram_no_banco_de_verdade_com_as_colunas_da_migracao_0007(na_banco, tmp_path, monkeypatch):
    """O caminho inteiro: o laço lê o dia 04/12 da lista de contratos e o banco fecha o dia contra o total do Portal."""
    itens = [contrato(n) for n in range(7)] + [
        contrato(7, tipoPessoa="PF", niFornecedor="***000000**", nomeRazaoSocialFornecedor="PESSOA DE EXEMPLO")]
    nuvem = leitor.BancoLambda(InvocadorLocal(), FUNCAO_BANCO)
    armazem, publicador = pecas(tmp_path)
    monkeypatch.setattr(laco, "DIAS_DA_PROVA", 400)  # o contrato de hoje prova os 362 dias vazios, com 2 pedidos em cada um
    cfg = laco.Config(grava_publicacao=True, grava_contratos=True, paginas_contratos=800)
    resumo = ler_contratos(cfg, FonteFalsa([*itens, contrato(900, "2026-12-08")]), armazem, publicador, AGORA, nuvem)
    assert resumo["erro"] is None and resumo["publicacoes"] == 8 and resumo["abaixo"] == []
    registro = {linha["dia"]: linha for linha in nuvem.ler_leituras("pncp", "contrato", "2025-12-08")}
    assert (registro[DIA]["total_fonte"], registro[DIA]["total_gravado"]) == (8, 8)
    assert len(registro) == 363 and all(laco.completo(linha) for linha in registro.values())

    linhas = {linha["chave_origem"]: linha for linha in ler(na_banco, "SELECT * FROM publicacao")}
    uma = linhas[contrato(1)["numeroControlePNCP"]]
    assert (uma["etapa"], uma["chave_compra"], uma["tipo"]) == (
        "contrato", contrato(1)["numeroControlePncpCompra"], "Contrato (termo inicial)")
    assert uma["link_fonte"] == "https://pncp.gov.br/app/contratos/00000000000001/2026/1"
    assert (uma["fornecedor_cnpj"], uma["fornecedor"], uma["valor_final"]) == (
        "00000000000501", "FORNECEDOR 1 LTDA", 132000.5)
    assert (uma["assinada_em"], uma["vigencia_inicio"], uma["vigencia_fim"]) == (
        "2026-11-30", "2026-12-01", "2027-11-30")
    fisica = linhas[contrato(7)["numeroControlePNCP"]]
    assert (fisica["fornecedor_cnpj"], fisica["fornecedor"]) == (None, None)

    # a compra continua entrando sem os três campos novos, e as duas etapas convivem na tabela
    da_compra = leitor.linhas([item(1, DIA)], pncp.CAMPO_HORA["publicacao"])
    r = banco.handler({"op": "publicacoes.gravar", "publicacoes": da_compra}, None)
    assert r["ok"] is True and quantas(na_banco, "publicacao") == 9
    (compra_gravada,) = ler(na_banco, "SELECT * FROM publicacao WHERE etapa = 'compra'")
    assert (compra_gravada["chave_compra"], compra_gravada["link_fonte"], compra_gravada["tipo"]) == (None, None, None)
    # cada lista conta só a sua etapa no mesmo dia
    (das_compras,) = nuvem.gravar_leituras([leitor.leitura("20261204", 8, 1)])
    (dos_contratos,) = nuvem.gravar_leituras([leitor.leitura_contratos("20261204", 8)])
    assert (das_compras["total_gravado"], dos_contratos["total_gravado"]) == (1, 8)


# ---------- o robô de histórico dos contratos (09/12/2026) ----------

CHAVE_CONTRATOS = arm.chave_releitura(pncp.ROTA_CONTRATOS, 0)


def historico(cfg: laco.Config, fonte, armazem, publicador, agora: datetime, memoria, tem_tempo=lambda: True) -> dict:
    return laco.rodar_historico(cfg, cliente_de(fonte), armazem, publicador, agora, tem_tempo, memoria,
                                registrar=lambda _: None)


def paginas_de(urls: list[str]) -> list[int]:
    return [int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["pagina"][0]) for url in urls]


def test_o_robo_de_historico_le_so_contratos_e_sai_sem_pedir_pagina_quando_o_historico_fechou(tmp_path):
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    marcar_contratos_completos(memoria, AGORA, DIA, "2026-12-03")
    fonte = FonteDasDuas([item(n, "2026-12-08") for n in range(3)],
                         [contrato(n) for n in range(1200)] + [contrato(n + 5000, dia="2026-12-03") for n in range(300)])
    cfg = laco.Config(grava_publicacao=True, paginas_contratos=3)

    primeira = historico(cfg, fonte, armazem, publicador, AGORA, memoria)  # o dia 04 inteiro, e o teto chega antes do 03
    assert (primeira["paginas"], primeira["contratos_gravados"], primeira["dias"]) == (3, 1200, [DIA])
    assert (primeira["faltam_dias"], primeira["janela_dias"], primeira["fim"]) == (1, 363, False)
    assert primeira["erros"] == [] and primeira["erro"] is None

    segunda = historico(cfg, fonte, armazem, publicador, AGORA + timedelta(minutes=15), memoria)
    assert (segunda["paginas"], segunda["contratos_gravados"], segunda["dias"]) == (1, 300, ["2026-12-03"])
    assert (segunda["faltam_dias"], segunda["fim"]) == (0, True)

    antes = len(fonte.urls)
    terceira = historico(cfg, fonte, armazem, publicador, AGORA + timedelta(minutes=30), memoria)
    assert len(fonte.urls) == antes  # o histórico fechou: a rodada sai sem pedir página ao Portal
    assert (terceira["paginas"], terceira["contratos_gravados"], terceira["fim"]) == (0, 0, True)
    # o robô só pede a lista de contratos, e não grava compra, evento nem cursor das compras
    assert all("/v1/contratos?" in url for url in fonte.urls)
    assert publicador.entradas == [] and armazem.ler("estado/pncp_publicacao_8.json") is None
    assert len(memoria.publicacoes) == 1500


def test_o_robo_de_historico_continua_da_pagina_em_que_o_leitor_parou(tmp_path):
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    marcar_contratos_completos(memoria, AGORA, DIA)
    fonte = FonteFalsa([contrato(n) for n in range(1700)])  # 4 páginas de 500
    do_leitor = laco.Config(grava_publicacao=True, grava_contratos=True, paginas_contratos=2)
    ler_contratos(do_leitor, fonte, armazem, publicador, AGORA, memoria)  # o leitor de 15 minutos parou na página 2
    antes = len(fonte.urls)

    cfg = laco.Config(grava_publicacao=True, paginas_contratos=2)
    primeira = historico(cfg, fonte, armazem, publicador, AGORA + timedelta(minutes=15), memoria)
    assert paginas_de(fonte.urls[antes:]) == [2, 3]  # continua do cursor que o leitor guardou, sem voltar à página 1
    assert (primeira["paginas"], primeira["contratos_gravados"], primeira["faltam_dias"]) == (2, 500, 1)
    assert (primeira["dia_em_leitura"], primeira["pagina"], primeira["total_paginas_do_dia"]) == (DIA, 3, 4)

    antes = len(fonte.urls)
    segunda = historico(cfg, fonte, armazem, publicador, AGORA + timedelta(minutes=30), memoria)
    assert paginas_de(fonte.urls[antes:]) == [3, 4]
    assert (segunda["contratos_gravados"], segunda["faltam_dias"], segunda["dia_em_leitura"], segunda["fim"]) == (
        200, 0, None, True)
    assert len(memoria.publicacoes) == 1700


def test_portal_fora_no_meio_do_historico_guarda_o_lote_anterior_e_a_rodada_seguinte_continua(tmp_path, monkeypatch):
    monkeypatch.setattr(laco, "LOTE_RELEITURA", 2)
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    marcar_contratos_completos(memoria, AGORA, DIA)
    fonte = FonteQueCai([contrato(n) for n in range(2200)], fora={4})  # 5 páginas de 500, e a página 4 responde 503
    cfg = laco.Config(grava_publicacao=True, paginas_contratos=40)

    primeira = historico(cfg, fonte, armazem, publicador, AGORA, memoria)
    assert (primeira["contratos_gravados"], primeira["dia_em_leitura"], primeira["pagina"]) == (1500, DIA, 3)
    assert "pagina 4" in primeira["erro"] and primeira["erros"] == []  # o Portal fora não vira erro da função
    assert arm.ler_json(armazem, CHAVE_CONTRATOS)["cursores"][DIA]["pagina"] == 3

    fonte.fora.clear()
    antes = len(fonte.urls)
    segunda = historico(cfg, fonte, armazem, publicador, AGORA + timedelta(minutes=15), memoria)
    assert paginas_de(fonte.urls[antes:]) == [3, 4, 4, 5]  # dois lotes de 2 páginas, do cursor em diante
    assert (segunda["contratos_gravados"], segunda["erro"], segunda["fim"]) == (700, None, True)
    assert len(memoria.publicacoes) == 2200


def test_com_o_robo_ligado_o_leitor_e_o_robo_nao_disputam_cursor(tmp_path):
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    marcar_completos(memoria, AGORA)
    marcar_contratos_completos(memoria, AGORA, DIA)
    fonte = FonteDasDuas([item(n, "2026-12-08") for n in range(3)], [contrato(n) for n in range(700)])
    # o leitor como o Terraform o deixa com o robô ligado: a chave dos contratos em 0
    do_leitor = laco.config_do_ambiente({"CARGA_GRAVA_PUBLICACAO": "1", "CARGA_GRAVA_CONTRATOS": "0"})
    resultado = laco.rodar(do_leitor, cliente_de(fonte), armazem, publicador, AGORA, registrar=lambda _: None,
                           banco=memoria)
    assert resultado["erros"] == [] and "contratos" not in resultado
    assert not fonte.pediu_contratos() and armazem.ler(CHAVE_CONTRATOS) is None  # o leitor não toca no cursor do robô

    das_compras = ("estado/pncp_publicacao_8.json", arm.chave_releitura("publicacao", 8))
    cursores_antes = {chave: armazem.ler(chave) for chave in das_compras}
    assert cursores_antes["estado/pncp_publicacao_8.json"] is not None
    antes = len(fonte.urls)
    resumo = historico(laco.Config(grava_publicacao=True, paginas_contratos=40), fonte, armazem, publicador, AGORA,
                       memoria)
    assert resumo["contratos_gravados"] == 700 and all("/v1/contratos?" in url for url in fonte.urls[antes:])
    assert {chave: armazem.ler(chave) for chave in das_compras} == cursores_antes  # o robô não toca nos das compras
    assert armazem.ler(CHAVE_CONTRATOS) is not None


def test_o_robo_de_historico_existe_sem_relogio_e_o_laco_le_os_contratos():
    terraform = Path(__file__).resolve().parent.parent / "carga_mapa" / "terraform"
    historico_tf = (terraform / "historico.tf").read_text(encoding="utf-8")
    funcao = re.search(r'resource "aws_lambda_function" "historico" \{(.+?)\n\}', historico_tf, re.DOTALL).group(1)
    assert 'command = ["carga_mapa.laco.handler_historico"]' in funcao and re.search(r"timeout\s*=\s*900\b", funcao)
    assert "image_uri     = var.imagem_laco_uri" in funcao  # a mesma imagem do leitor
    assert "CARGA_PAGINAS_CONTRATOS = tostring(var.paginas_historico_contratos)" in funcao
    assert "CARGA_GRAVA_CONTRATOS" not in funcao  # o robô lê contrato pela entrada dele, sem a chave do laço
    # a carga dos 12 meses fechou em 10/12/2026: o relógio saiu em 23/12/2026, com a variável que tirava os contratos do laço
    assert "aws_scheduler_schedule" not in historico_tf
    assert not [tf.name for tf in terraform.glob("*.tf") if "historico_contratos_ligado" in tf.read_text(encoding="utf-8")]
    variaveis = (terraform / "variables.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "paginas_historico_contratos" \{[^}]*default\s*=\s*40\b', variaveis, re.DOTALL)
    assert laco.MARGEM_HISTORICO_MS == 90_000  # a rodada de 900 s para de pedir página 90 s antes do fim
    # a rodada que falha não é repetida pela Lambda
    laco_tf = (terraform / "laco.tf").read_text(encoding="utf-8")
    assert re.search(r"historico\s+= aws_lambda_function\.historico\[0\]\.function_name", laco_tf)


# ---------- a queda do Portal no meio do lote de contratos (09/12/2026) ----------


def test_o_robo_grava_as_paginas_lidas_quando_o_portal_cai_no_meio_do_lote(tmp_path):
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    marcar_contratos_completos(memoria, AGORA, DIA)
    fonte = FonteQueCai([contrato(n) for n in range(2200)], fora={4})  # 5 páginas de 500, e a página 4 responde 503
    cfg = laco.Config(grava_publicacao=True, paginas_contratos=40)
    pausas = []
    primeira = laco.rodar_historico(cfg, cliente_que_volta(fonte, pausas, volta_na=99), armazem, publicador, AGORA,
                                    lambda: True, memoria, registrar=lambda _: None)
    # as páginas 1 a 3 do lote de 10 foram gravadas, em vez de se perderem com a queda na página 4
    assert (primeira["paginas"], primeira["contratos_gravados"], len(memoria.publicacoes)) == (3, 1500, 1500)
    assert (primeira["dia_em_leitura"], primeira["pagina"], primeira["fim"]) == (DIA, 3, False)
    assert arm.ler_json(armazem, CHAVE_CONTRATOS)["cursores"][DIA]["pagina"] == 3
    # a página 4 ganhou 2 tentativas a mais, e o Portal fora não vira erro da função
    assert (pausas, primeira["novas_tentativas"]) == ([laco.PAUSA_TENTATIVA_S] * 2, 2)
    assert "pagina 4" in primeira["erro"] and primeira["erros"] == []

    fonte.fora.clear()
    antes = len(fonte.urls)
    segunda = historico(cfg, fonte, armazem, publicador, AGORA + timedelta(minutes=15), memoria)
    assert paginas_de(fonte.urls[antes:]) == [3, 4, 5]
    assert (segunda["contratos_gravados"], segunda["erro"], segunda["fim"]) == (700, None, True)
    assert len(memoria.publicacoes) == 2200


def test_o_robo_tenta_de_novo_a_pagina_que_falhou_e_termina_o_dia_na_mesma_rodada(tmp_path):
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    marcar_contratos_completos(memoria, AGORA, DIA)
    fonte = FonteQueCai([contrato(n) for n in range(2200)], fora={4})
    cfg = laco.Config(grava_publicacao=True, paginas_contratos=40)
    pausas = []
    resumo = laco.rodar_historico(cfg, cliente_que_volta(fonte, pausas, volta_na=1), armazem, publicador, AGORA,
                                  lambda: True, memoria, registrar=lambda _: None)
    assert (resumo["contratos_gravados"], resumo["erro"], resumo["fim"]) == (2200, None, True)
    assert (pausas, resumo["novas_tentativas"]) == ([laco.PAUSA_TENTATIVA_S], 1)
    assert len(memoria.publicacoes) == 2200


def test_o_leitor_de_15_minutos_guarda_o_lote_parcial_dos_contratos_mas_nao_insiste(tmp_path, monkeypatch):
    pausas = []
    monkeypatch.setattr(pncp.Cliente, "pausar", lambda self, segundos: pausas.append(segundos))
    armazem, publicador = pecas(tmp_path)
    memoria = leitor.BancoMemoria()
    marcar_contratos_completos(memoria, AGORA, DIA)
    fonte = FonteQueCai([contrato(n) for n in range(2200)], fora={4})
    do_leitor = laco.Config(grava_publicacao=True, grava_contratos=True, paginas_contratos=40)
    ler_contratos(do_leitor, fonte, armazem, publicador, AGORA, memoria)
    assert len(memoria.publicacoes) == 1500 and pausas == []  # a rodada de 600 s não gasta tempo com nova tentativa
    assert arm.ler_json(armazem, CHAVE_CONTRATOS)["cursores"][DIA]["pagina"] == 3
