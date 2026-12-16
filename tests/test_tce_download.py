"""O download mensal do Tribunal de Contas de Minas (contato/jobs/tce_download.py), sem Safari e sem rede.

O que os testes seguram: o teste de robô nunca é tocado (o programa só lê a tela, para aos 60 segundos e não tenta de
novo no mesmo dia), a recusa do site para a rodada e trava as seguintes, o arquivo cortado é pego pelo fim do zip, o
aviso do chat nunca passa de 3 linhas, e todo comando que toca a janela de trabalho a devolve minimizada. O envio para a
nuvem roda contra o S3 de mentira de tests/fonte_fechada_apoio.py: o que falha fica pendente e sobe na rodada seguinte.
"""
import base64
import datetime
import io
import json
import re
import zipfile
from pathlib import Path

import pytest

from contato import fonte_fechada
from contato.jobs import tce_download as m
from tests.fonte_fechada_apoio import BALDE, S3Falso


class RelogioFalso(m.Relogio):
    def __init__(self):
        self.t = 1_000_000.0

    def agora(self):
        return self.t

    def dorme(self, segundos):
        self.t += segundos

    def pausa(self, base=m.PAUSA_S):
        self.t += base


def pacote(cidades=2, linhas=3, ano=2026):
    """Um pacote de Contratos de mentira: um zip por cidade, cada um com o CSV de contratos."""
    fora = io.BytesIO()
    with zipfile.ZipFile(fora, "w", zipfile.ZIP_DEFLATED) as z:
        for k in range(cidades):
            dentro = io.BytesIO()
            with zipfile.ZipFile(dentro, "w") as zi:
                corpo = "a;b\n" + "".join(f"{i};x\n" for i in range(linhas))
                zi.writestr(f"{ano}.31{k:05d}.contrato.contratos.csv", corpo)
            z.writestr(f"{ano}.31{k:05d}.contrato.zip", dentro.getvalue())
    return fora.getvalue()


class Portal:
    """O portal de mentira: responde a cada trecho de JavaScript pelo marcador do começo dele e guarda os pedidos."""

    def __init__(self, arquivos=None, quadro=lambda leitura: False, rejeitado=False):
        self.arquivos, self.quadro, self.rejeitado = arquivos or {}, quadro, rejeitado
        self.passo, self.ano, self.escolhido, self.caixa = "entrada", None, None, None
        self.ganchos, self.pac, self.full, self.ch = False, None, None, None
        self.pedidos, self.aberturas, self.leituras = [], 0, 0
        self.janela, self.ultimo_min = 77, "min=true"

    def abre(self, url):
        self.aberturas += 1
        self.passo, self.ganchos = "entrada", False
        return "navegada"

    def js(self, codigo, limite=90):
        marca = codigo.split("*/")[0].replace("/*", "").strip()
        self.pedidos.append(marca)
        if marca == "TELA":
            self.leituras += 1
            q = self.quadro(self.leituras)
            return json.dumps({
                "host": m.HOST, "hash": "#/public/jurisdicionado/download" if self.passo == "pacote" else "#/",
                "carregando": False, "capt": 1 if q else 0, "aut": q, "rej": self.rejeitado,
                "cartao": self.passo == "entrada" and not q, "contratos": self.passo == "juris",
                "municipio": self.passo == "form", "pacote": self.passo == "pacote",
                "ano": self.ano if self.passo == "pacote" else None, "linhas": [], "ganchos": self.ganchos, "xhr": []})
        if marca == "GANCHOS":
            self.ganchos = True
            return "ok"
        if marca == "CARTAO":
            self.passo = "juris" if "cliqueJurisdicionado" in codigo else "form"
            return "ok"
        if marca == "CAIXA":
            self.caixa = re.search(r"formcontrolname=(\w+)", codigo).group(1)
            return "ok"
        if marca == "ESCOLHE":
            alvo = json.loads(re.search(r"var alvo=(.*?);\n", codigo).group(1))
            if self.caixa in ("dscExercicio", "descExercicio"):
                self.escolhido = alvo
                if self.passo == "pacote":
                    self.ano = alvo
            return "ok " + alvo
        if marca == "PROSSEGUIR":
            self.passo, self.ano = "pacote", self.escolhido
            return "ok"
        if marca == "BAIXAR":
            chave = (int(self.ano), "contrato" if "contratos" in codigo else "orgao")
            if chave not in self.arquivos:
                return "SEM_LINHA"
            self.full = chave
            return "ok linha"
        if marca == "ENDERECO":
            return "https://exemplo/dadosAbertos/baixarArquivoPct/1" if self.full else ""
        if marca == "BUSCA":
            self.pac, self.full = self.arquivos[self.full], None
            return "ok"
        if marca == "ANDAMENTO":
            tem = self.pac is not None
            return json.dumps({"g": self.ganchos, "fst": 200 if tem else None, "ferr": None, "fct": "application/zip",
                               "tam": len(self.pac) if tem else None})
        if marca == "PEDACO":
            a, b = map(int, re.search(r"slice\((\d+),(\d+)\)", codigo).groups())
            self.ch = base64.b64encode(self.pac[a:b]).decode()
            return "ok"
        if marca == "LE_PEDACO":
            return self.ch
        if marca in ("SOLTA", "DESISTE"):
            self.pac = None
            return "ok"
        raise AssertionError("trecho de JavaScript sem resposta no portal de mentira: " + marca)


@pytest.fixture
def s3(monkeypatch):
    """O S3 de mentira do envio, no lugar do programa aws."""
    falso = S3Falso()
    monkeypatch.setattr(m.envio_de_fonte_fechada, "S3PeloAws", lambda: falso)
    return falso


@pytest.fixture
def casa(tmp_path, monkeypatch, s3):
    """A pasta dos arquivos e o arquivo de avisos numa pasta do teste, e a máquina sempre pronta."""
    monkeypatch.setenv("TCE_PASTA", str(tmp_path / "tce_mg"))
    monkeypatch.setattr(m, "AVISOS", tmp_path / "avisos" / "ativos.json")
    monkeypatch.setattr(m, "maquina_pronta", lambda: True)
    monkeypatch.setattr(m, "MEMBROS_CONTRATO", 2)
    return tmp_path


def estado(casa):
    return json.loads((casa / "tce_mg" / "estado.json").read_text(encoding="utf-8"))


def aviso(casa):
    return json.loads((casa / "avisos" / "ativos.json").read_text(encoding="utf-8"))["avisos"][m.CHAVE_AVISO]


def todos_os_arquivos():
    ano = datetime.date.today().year
    arquivos = {(a, "contrato"): pacote(ano=a) for a in (ano, ano - 1, *m.ANOS_ANTIGOS)}
    arquivos.update({(a, "orgao"): pacote(cidades=1, ano=a) for a in (ano, ano - 1)})
    return arquivos


def test_o_quadro_que_nao_some_para_a_rodada_sem_clicar_e_sem_tentar_de_novo_no_dia(casa):
    aba, rel = Portal(quadro=lambda leitura: True), RelogioFalso()
    inicio = rel.agora()
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1
    assert estado(casa)["situacao"] == "parou_no_teste_de_robo"
    assert aba.aberturas == 1, "uma entrada só, sem recarregar"
    assert set(aba.pedidos) == {"TELA"}, "com o quadro na tela o programa só lê, e nunca clica"
    assert m.ESPERA_QUADRO_S <= rel.agora() - inicio < m.ESPERA_QUADRO_S + 10
    parada = aviso(casa)["parada"]
    assert len(parada["linhas"]) <= m.MAX_LINHAS_AVISO
    assert m.ENTRADA in " ".join(parada["linhas"]), "o aviso leva o link da tela"
    assert "Safari" in " ".join(parada["linhas"])
    pedidos = len(aba.pedidos)
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1
    assert (aba.aberturas, len(aba.pedidos)) == (1, pedidos), "no mesmo dia a segunda rodada não toca na aba"


def test_o_quadro_que_some_sozinho_deixa_a_rodada_seguir_e_o_tempo_fica_medido():
    aba, rel = Portal(quadro=lambda leitura: leitura <= 2), RelogioFalso()
    q = m.espera_quadro(aba, rel)
    assert q["visto_s"] == 0.0
    assert 0 < q["sumiu_s"] < m.ESPERA_QUADRO_S
    assert set(aba.pedidos) == {"TELA"}


def test_o_quadro_que_volta_no_meio_para_a_rodada_sem_esperar_e_sem_clicar(casa):
    aba, rel = Portal(arquivos=todos_os_arquivos(), quadro=lambda leitura: leitura >= 12), RelogioFalso()
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1
    st = estado(casa)
    assert st["situacao"] == "parou_no_teste_de_robo"
    assert "voltou no meio" in st["motivo"]
    assert st["rodada"]["quadro_voltou"] == 1
    assert aba.aberturas == 1, "uma entrada só, sem recarregar"
    assert list(aba.pedidos)[-1] == "TELA", "depois de ver o quadro de volta o programa não pede mais nada à página"
    assert len(aviso(casa)["parada"]["linhas"]) <= m.MAX_LINHAS_AVISO
    pedidos = len(aba.pedidos)
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1
    assert (aba.aberturas, len(aba.pedidos)) == (1, pedidos), "no mesmo dia a segunda rodada não toca na aba"


def test_a_recusa_do_site_para_na_hora_e_trava_as_rodadas_seguintes(casa):
    aba, rel = Portal(rejeitado=True), RelogioFalso()
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1
    assert estado(casa)["situacao"] == "recusa_do_site"
    assert set(aba.pedidos) == {"TELA"}
    assert m.rodar("venda", 5000, forca=True, rel=rel, aba=aba) == 1
    assert aba.aberturas == 1, "depois da recusa nenhuma rodada entra de novo no portal"
    assert len(aviso(casa)["parada"]["linhas"]) <= m.MAX_LINHAS_AVISO


def test_a_rodada_inteira_baixa_confere_e_manda_a_pasta_para_a_nuvem(casa, s3):
    aba, rel = Portal(arquivos=todos_os_arquivos()), RelogioFalso()
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 0
    st = estado(casa)
    assert st["situacao"] == "carga_boa"
    assert st["ultimo_bom"] == datetime.date.today().isoformat()
    assert st["antigos_ok"] is True
    assert aba.aberturas == 1
    pasta = Path(st["rodada"]["pasta"])
    manifesto = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    assert len(manifesto["arquivos"]) == 7
    assert all((pasta / a["nome"]).stat().st_size == a["bytes"] for a in manifesto["arquivos"])
    assert [a["linhas_contratos"] for a in manifesto["arquivos"]][:5] == [6] * 5
    assert not list(pasta.glob("*.part"))
    # O envio: os 7 arquivos e o manifesto por último, e a nuvem já acha o download completo.
    assert (manifesto["completo"], manifesto["falta"]) == (True, [])
    assert (st["envio"]["situacao"], st["envio"]["enviados"], st["envio"]["ja_estavam"]) == ("enviado", 8, 0)
    assert s3.mandados[-1] == f"bruto/tce_mg/{pasta.name}/manifesto.json" and len(s3.mandados) == 8
    assert fonte_fechada.download_mais_novo(s3, BALDE, fonte_fechada.fonte("tce_mg")).dia == st["ultimo_bom"]
    assert aviso(casa)["parada"] is None
    assert aviso(casa)["data_base"] == st["ultimo_bom"]
    # a rodada seguinte, antes dos 28 dias, sai sem abrir nada e sem mandar nada
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 0
    assert aba.aberturas == 1 and len(s3.mandados) == 8


def test_o_envio_que_falha_fica_pendente_avisa_no_chat_e_a_rodada_seguinte_manda_o_que_falta(casa, s3):
    aba, rel = Portal(arquivos=todos_os_arquivos()), RelogioFalso()
    s3.cai_no = f"SICOM.{datetime.date.today().year}.todos_municipios.orgao.zip"
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1, "o download ficou bom, e o envio falhou"
    st = estado(casa)
    assert st["situacao"] == "carga_boa" and st["ultimo_bom"] == datetime.date.today().isoformat()
    assert st["envio"]["situacao"] == "pendente" and "a rede caiu" in st["envio"]["motivo"]
    linhas = aviso(casa)["parada"]["linhas"]
    assert len(linhas) <= m.MAX_LINHAS_AVISO and "não subiu para a nuvem" in linhas[0]
    mandados, pedidos = len(s3.mandados), len(aba.pedidos)
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1, "continua sem rede, e a rodada falha de novo"
    assert len(s3.mandados) == mandados
    s3.cai_no = ""
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 0
    st = estado(casa)
    assert (st["envio"]["situacao"], st["envio"]["ja_estavam"]) == ("enviado", mandados)
    assert len(s3.mandados) == 8, "nenhum arquivo subiu duas vezes"
    assert aviso(casa)["parada"] is None
    assert (aba.aberturas, len(aba.pedidos)) == (1, pedidos), "o envio não toca o portal"


def test_o_envio_pendente_sobe_mesmo_com_o_download_travado_pela_recusa_do_site(casa, s3):
    aba, rel = Portal(arquivos=todos_os_arquivos()), RelogioFalso()
    s3.cai_no = "manifesto.json"
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1
    base = m.pasta_base("venda")
    m.grava_estado(base, {**estado(casa), "situacao": "recusa_do_site", "motivo": "HTTP 403", "quando": "hoje"})
    s3.cai_no = ""
    pedidos = len(aba.pedidos)
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1, "o download continua travado"
    st = estado(casa)
    assert (st["situacao"], st["envio"]["situacao"]) == ("recusa_do_site", "enviado")
    assert len(aba.pedidos) == pedidos
    assert "recusa do site" in aviso(casa)["parada"]["linhas"][0], "a parada do download continua no aviso"


def test_sem_rede_o_envio_espera_a_proxima_rodada_sem_aviso(casa, s3, monkeypatch):
    aba, rel = Portal(arquivos=todos_os_arquivos()), RelogioFalso()
    s3.cai_no = "manifesto.json"
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1
    antes = estado(casa)["envio"]
    monkeypatch.setattr(m, "maquina_pronta", lambda: False)
    s3.cai_no = ""
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 0
    assert estado(casa)["envio"] == antes


def test_o_estado_de_antes_do_envio_nao_e_pendente_e_nao_manda_nada(casa, s3):
    """O estado.json de 11/12/2026 tem o envio como texto, e a pasta daquele dia já subiu à mão."""
    ontem = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    m.grava_estado(m.pasta_base("venda"), {"situacao": "carga_boa", "ultimo_bom": ontem, "antigos_ok": True,
                                           "tamanhos_bons": {}, "envio": "desligado: o destino ainda não existe"})
    aba = Portal()
    assert m.rodar("venda", 5000, rel=RelogioFalso(), aba=aba) == 0
    assert s3.mandados == [] and aba.aberturas == 0
    assert aviso(casa)["parada"] is None


def test_a_segunda_rodada_do_dia_nao_entra_de_novo_no_portal_e_guarda_o_motivo_da_primeira(casa):
    arquivos = todos_os_arquivos()
    del arquivos[(datetime.date.today().year, "orgao")]
    aba, rel = Portal(arquivos=arquivos), RelogioFalso()
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1
    antes, pedidos = estado(casa), len(aba.pedidos)
    assert antes["situacao"] == "tela_mudada"
    for forca in (False, True):
        assert m.rodar("venda", 5000, forca=forca, rel=rel, aba=aba) == 1
    assert estado(casa) == antes
    assert (aba.aberturas, len(aba.pedidos)) == (1, pedidos)


def test_o_arquivo_cortado_e_baixado_de_novo_ate_3_vezes_e_depois_a_rodada_para(casa):
    arquivos = todos_os_arquivos()
    ano = datetime.date.today().year
    arquivos[(ano, "contrato")] = arquivos[(ano, "contrato")][:-40]  # sem o índice do fim do zip
    aba, rel = Portal(arquivos=arquivos), RelogioFalso()
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1
    st = estado(casa)
    assert st["situacao"] == "arquivo_cortado"
    assert st["rodada"]["itens"][0]["tentativas"] == m.TENTATIVAS_ARQUIVO
    assert aba.pedidos.count("BAIXAR") == m.TENTATIVAS_ARQUIVO
    assert not list(Path(st["rodada"]["pasta"]).glob("*.zip"))


def test_o_arquivo_que_a_tela_nao_tem_fica_fora_e_os_outros_continuam(casa, s3):
    arquivos = todos_os_arquivos()
    ano = datetime.date.today().year
    del arquivos[(ano, "orgao")]
    aba, rel = Portal(arquivos=arquivos), RelogioFalso()
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1
    st = estado(casa)
    assert st["situacao"] == "tela_mudada"
    assert st["ultimo_bom"] is None
    assert [i["fase"] for i in st["rodada"]["itens"]].count("ok") == 6
    # O manifesto diz que o download não terminou inteiro, e a pasta não sobe.
    manifesto = json.loads((Path(st["rodada"]["pasta"]) / "manifesto.json").read_text(encoding="utf-8"))
    assert manifesto["completo"] is False and manifesto["falta"][0].startswith(f"{ano} orgao")
    assert "envio" not in st and s3.mandados == []


def test_confere_zip_pega_o_cortado_o_tamanho_errado_e_o_pacote_incompleto(tmp_path):
    bom = pacote(cidades=3, linhas=4)
    arq = tmp_path / "bom.zip"
    arq.write_bytes(bom)
    inv = m.confere_zip(arq, "contrato", False, len(bom), None)
    assert (inv["membros"], inv["zips_internos"], inv["linhas_contratos"]) == (3, 3, 12)
    assert len(inv["sha256"]) == 64
    with pytest.raises(ValueError, match="diferente do que a página recebeu"):
        m.confere_zip(arq, "contrato", False, len(bom) + 1, None)
    with pytest.raises(ValueError, match="853"):
        m.confere_zip(arq, "contrato", True, len(bom), None)
    with pytest.raises(ValueError, match="90%"):
        m.confere_zip(arq, "contrato", False, len(bom), len(bom) * 2)
    cortado = tmp_path / "cortado.zip"
    cortado.write_bytes(bom[:-40])
    with pytest.raises(ValueError, match="cortado"):
        m.confere_zip(cortado, "contrato", False, len(bom) - 40, None)


def test_a_janela_abre_aos_28_dias_do_ultimo_arquivo_bom():
    hoje = datetime.date(2026, 12, 11)
    assert m.deve_rodar({"ultimo_bom": None}, hoje)
    assert not m.deve_rodar({"ultimo_bom": (hoje - datetime.timedelta(days=27)).isoformat()}, hoje)
    assert m.deve_rodar({"ultimo_bom": (hoje - datetime.timedelta(days=28)).isoformat()}, hoje)
    assert (m.DIAS_TENTA, m.DIAS_AVISA) == (28, 31)


@pytest.mark.parametrize("situacao", ["parou_no_teste_de_robo", "recusa_do_site", "arquivo_cortado", "tela_mudada"])
def test_o_aviso_nunca_passa_de_3_linhas(situacao):
    assert 1 <= len(m.linhas_da_parada(situacao, "motivo", 77, "11/12/2026 21:00:00")) <= 3
    assert 1 <= len(m.linhas_do_atraso()) <= 3
    assert all(len(linha.format(data="11/12/2026", dias=31)) <= 600 for linha in m.linhas_do_atraso())


def test_todo_comando_que_toca_a_janela_de_trabalho_a_devolve_minimizada():
    """O comando guarda se a janela estava minimizada e a devolve assim no mesmo comando (molde de 04/11/2026)."""
    assert "set eraMin to miniaturized of window id w" in m.APPLESCRIPT
    assert "set miniaturized of window id w to true" in m.APPLESCRIPT
    assert 'return "min="' in m.APPLESCRIPT
    assert "set miniaturized of window id novo to true" in m.APPLESCRIPT_JANELA


def test_a_fonte_do_programa_esta_no_registro_das_fontes_fechadas(monkeypatch):
    monkeypatch.delenv("TCE_PASTA", raising=False)
    assert fonte_fechada.fonte(m.FONTE).nome == m.pasta_base("venda").name == "tce_mg"
