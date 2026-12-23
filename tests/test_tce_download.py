"""A visita diária ao Tribunal de Contas de Minas (contato/jobs/tce_download.py), sem Safari e sem rede.

O que os testes seguram: a visita entra no portal uma vez por dia e só baixa o ano que mudou, o teste de robô nunca é
tocado (o programa só lê a tela, para aos 60 segundos e não tenta de novo no mesmo dia), a recusa do site para a rodada
e trava as seguintes, o arquivo cortado é pego pelo fim do zip, o aviso do chat nunca passa de 3 linhas, e todo comando
que toca a janela de trabalho a devolve minimizada. O envio para a nuvem roda contra o S3 de mentira de
tests/fonte_fechada_apoio.py: o que falha fica pendente e sobe na rodada seguinte.
"""
import base64
import datetime
import io
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from contato import aviso_do_arquivo_novo, fonte_fechada
from contato.jobs import tce_download as m
from tests.fonte_fechada_apoio import BALDE, S3Falso, pasta_de_download

TCE = fonte_fechada.fonte("tce_mg")
ANOS = (2026, 2025, 2024, 2023, 2022)
VISITA = "bruto/tce_mg/visita.json"


class RelogioFalso(m.Relogio):
    def __init__(self):
        self.t = 1_000_000.0

    def agora(self):
        return self.t

    def dorme(self, segundos):
        self.t += segundos

    def pausa(self, base=m.PAUSA_S):
        self.t += base


def pacote(cidades=2, linhas=3, ano=2026, cat="contrato", gerado=(2026, 11, 27, 11, 0, 0)):
    """Um pacote de mentira: um zip por cidade, com a data em que o tribunal o gerou, e dentro dele o CSV."""
    nome = "contratos" if cat == "contrato" else "orgao"
    fora = io.BytesIO()
    with zipfile.ZipFile(fora, "w") as z:
        for k in range(cidades):
            dentro = io.BytesIO()
            with zipfile.ZipFile(dentro, "w") as zi:
                corpo = "a;b\n" + "".join(f"{i};x\n" for i in range(linhas))
                zi.writestr(zipfile.ZipInfo(f"{ano}.31{k:05d}.{cat}.{nome}.csv", gerado), corpo)
            z.writestr(zipfile.ZipInfo(f"SICOM.{ano}.31{k:05d}.{cat}.zip", gerado), dentro.getvalue(), zipfile.ZIP_DEFLATED)
    return fora.getvalue()


def cinco_anos():
    return {(ano, cat): pacote(ano=ano, cat=cat) for ano in ANOS for cat in ("contrato", "orgao")}


class Portal:
    """O portal de mentira: responde a cada trecho de JavaScript pelo marcador do começo dele e guarda os pedidos. A
    linha de cada pacote tem a forma da que foi lida em 11/12/2026, e cada pacote gerado ganha um número novo."""

    def __init__(self, arquivos=None, quadro=lambda leitura: False, rejeitado=False, mostra=True):
        self.arquivos, self.numeros = {}, {}
        for chave, corpo in (arquivos or {}).items():
            self.gera(chave, corpo)
        self.quadro, self.rejeitado, self.mostra = quadro, rejeitado, mostra
        self.passo, self.ano, self.escolhido, self.caixa = "entrada", None, None, None
        self.ganchos, self.pac, self.full, self.ch = False, None, None, None
        self.pedidos, self.aberturas, self.leituras, self.baixados = [], 0, 0, []
        self.janela, self.ultimo_min = 77, "min=true"
        self.vazia = False  # com o quadro na tela, True é a caixa em que a página do teste não carregou

    def gera(self, chave, corpo):
        self.arquivos[chave] = corpo
        self.numeros[chave] = max(self.numeros.values(), default=109_800) + 1

    def abre(self, url):
        self.aberturas += 1
        self.passo, self.ganchos, self.caixa, self.pac = "entrada", False, None, None
        return "navegada"

    def _escolhe(self, alvo):
        if self.caixa is None:
            return "NAO_ACHOU 0"  # a caixa fechada não tem lista na tela
        if self.caixa in ("dscExercicio", "descExercicio"):
            anos = sorted({str(ano) for ano, _ in self.arquivos})
            if alvo not in anos:
                return f"NAO_ACHOU {len(anos)}"  # a caixa continua aberta
            self.escolhido = alvo
            if self.passo == "pacote":
                self.ano = alvo
        self.caixa = None
        return "ok " + alvo

    def _baixar(self, codigo):
        chave = (int(self.ano), "contrato" if "contratos" in codigo else "orgao")
        if chave not in self.arquivos:
            return "SEM_LINHA"
        self.full = chave
        if not self.mostra:
            return "ok linha"
        nome = "Contratos" if chave[1] == "contrato" else "Órgão"
        mega = len(self.arquivos[chave]) / 1024 ** 2
        return "ok " + f"{nome} 2 BAIXAR - {mega:.2f} MB DOWNLOAD INICIADO, ACOMPANHE O PROCESSO"[:70]

    def js(self, codigo, limite=90):
        trecho = codigo.split("*/")[0].replace("/*", "").strip()
        self.pedidos.append(trecho)
        if trecho == "TELA":
            self.leituras += 1
            q = self.quadro(self.leituras)
            return json.dumps({
                "host": m.HOST, "hash": "#/public/jurisdicionado/download" if self.passo == "pacote" else "#/",
                "carregando": False, "capt": 1 if q else 0, "vazios": 1 if q and self.vazia else 0, "aut": q, "rej": self.rejeitado,
                "cartao": self.passo == "entrada" and not q, "contratos": self.passo == "juris",
                "municipio": self.passo == "form", "pacote": self.passo == "pacote",
                "ano": self.ano if self.passo == "pacote" else None, "linhas": [], "ganchos": self.ganchos, "xhr": []})
        if trecho == "GANCHOS":
            self.ganchos = True
            return "ok"
        if trecho == "CARTAO":
            self.passo = "juris" if "cliqueJurisdicionado" in codigo else "form"
            return "ok"
        if trecho == "CAIXA":  # o clique na caixa aberta a fecha, como no portal
            controle = re.search(r"formcontrolname=(\w+)", codigo).group(1)
            self.caixa = None if self.caixa == controle else controle
            return "ok"
        if trecho == "ESCOLHE":
            return self._escolhe(json.loads(re.search(r"var alvo=(.*?);\n", codigo).group(1)))
        if trecho == "PROSSEGUIR":
            self.passo, self.ano = "pacote", self.escolhido
            return "ok"
        if trecho == "BAIXAR":
            return self._baixar(codigo)
        if trecho == "ENDERECO":
            numero = self.numeros[self.full] if self.full and self.mostra else "x"
            return f"https://{m.HOST}/dadosAbertos/baixarArquivoPct/{numero}" if self.full else ""
        if trecho == "BUSCA":
            self.baixados.append(self.full)
            self.pac, self.full = self.arquivos[self.full], None
            return "ok"
        if trecho == "ANDAMENTO":
            tem = self.pac is not None
            return json.dumps({"g": self.ganchos, "fst": 200 if tem else None, "ferr": None, "fct": "application/zip",
                               "tam": len(self.pac) if tem else None})
        if trecho == "PEDACO":
            a, b = map(int, re.search(r"slice\((\d+),(\d+)\)", codigo).groups())
            self.ch = base64.b64encode(self.pac[a:b]).decode()
            return "ok"
        if trecho == "LE_PEDACO":
            return self.ch
        if trecho in ("SOLTA", "DESISTE"):
            self.pac = None
            return "ok"
        raise AssertionError("trecho de JavaScript sem resposta no portal de mentira: " + trecho)


@pytest.fixture
def s3(monkeypatch):
    """O S3 de mentira do envio, no lugar do programa aws."""
    falso = S3Falso()
    monkeypatch.setattr(m.envio_de_fonte_fechada, "S3PeloAws", lambda: falso)
    return falso


class Casa:
    """O Mac do teste: a pasta dos arquivos, o arquivo de avisos e o dia de hoje, que o teste faz passar."""

    def __init__(self, raiz):
        self.raiz, self.dia = raiz, datetime.date(2026, 12, 17)

    def passa(self, dias=1):
        self.dia += datetime.timedelta(days=dias)

    def roda(self, aba, limite_s=50_000):
        return m.rodar("venda", limite_s, rel=RelogioFalso(), aba=aba)

    @property
    def estado(self):
        return json.loads((self.raiz / "tce_mg" / "estado.json").read_text(encoding="utf-8"))

    @property
    def aviso(self):
        return json.loads((self.raiz / "avisos" / "ativos.json").read_text(encoding="utf-8"))["avisos"][m.CHAVE_AVISO]

    @property
    def pastas(self):
        return sorted(p.name for p in (self.raiz / "tce_mg").glob("dt=*"))

    def manifesto(self, dia):
        return json.loads((self.raiz / "tce_mg" / f"dt={dia}" / "manifesto.json").read_text(encoding="utf-8"))

    def fases(self):
        return {f"{i['ano']} {i['cat']}": i["fase"] for i in self.estado["rodada"]["itens"]}


@pytest.fixture
def casa(tmp_path, monkeypatch, s3):
    """A pasta dos arquivos e o arquivo de avisos numa pasta do teste, e a máquina sempre pronta."""
    casa = Casa(tmp_path)
    monkeypatch.setenv("TCE_PASTA", str(tmp_path / "tce_mg"))
    monkeypatch.setattr(m, "AVISOS", tmp_path / "avisos" / "ativos.json")
    monkeypatch.setattr(m, "maquina_pronta", lambda: True)
    monkeypatch.setattr(m, "hoje", lambda: casa.dia)
    return casa


def na_pasta(dia, *anos):
    """As chaves do S3 de uma pasta com Contratos e Órgão de cada ano, e o manifesto por último."""
    nomes = [f"SICOM.{ano}.todos_municipios.{cat}.zip" for ano in anos for cat in ("contrato", "orgao")]
    return [f"bruto/tce_mg/dt={dia}/{nome}" for nome in (*nomes, "manifesto.json")]


# ---------------------------------------------------------------- o teste de robô e a recusa do site

def test_o_quadro_que_nao_some_para_a_rodada_sem_clicar_e_sem_tentar_de_novo_no_dia(casa):
    aba, rel = Portal(quadro=lambda leitura: True), RelogioFalso()
    inicio = rel.agora()
    assert m.rodar("venda", 5000, rel=rel, aba=aba) == 1
    assert casa.estado["situacao"] == "parou_no_teste_de_robo"
    assert aba.aberturas == 1, "uma entrada só, sem recarregar"
    assert set(aba.pedidos) == {"TELA"}, "com o quadro na tela o programa só lê, e nunca clica"
    assert m.ESPERA_QUADRO_S <= rel.agora() - inicio < m.ESPERA_QUADRO_S + 10
    parada = casa.aviso["parada"]
    assert len(parada["linhas"]) <= m.MAX_LINHAS_AVISO
    assert m.ENTRADA in " ".join(parada["linhas"]), "o aviso leva o link da tela"
    assert "Safari" in " ".join(parada["linhas"])
    pedidos = len(aba.pedidos)
    assert casa.roda(aba) == 1
    assert (aba.aberturas, len(aba.pedidos)) == (1, pedidos), "no mesmo dia a segunda rodada não toca na aba"


def test_o_quadro_que_some_sozinho_deixa_a_rodada_seguir_e_o_tempo_fica_medido():
    aba, rel = Portal(quadro=lambda leitura: leitura <= 2), RelogioFalso()
    q = m.espera_quadro(aba, rel)
    assert q["visto_s"] == 0.0
    assert 0 < q["sumiu_s"] < m.ESPERA_QUADRO_S
    assert set(aba.pedidos) == {"TELA"}


def test_o_quadro_que_volta_no_meio_para_a_rodada_e_outro_dia_comeca_dali_sem_entrar_de_novo(casa, s3):
    aba = Portal(arquivos=cinco_anos())
    aba.quadro = lambda leitura: len(aba.baixados) == 3  # 2026 já veio inteiro, e 2025 está no meio
    assert casa.roda(aba) == 1
    st = casa.estado
    assert st["situacao"] == "parou_no_teste_de_robo"
    assert "voltou no meio" in st["motivo"]
    assert st["rodada"]["quadro_voltou"] == 1
    assert aba.aberturas == 1, "uma entrada só, sem recarregar"
    assert aba.pedidos[-1] == "TELA", "depois de ver o quadro de volta o programa não pede mais nada à página"
    assert len(casa.aviso["parada"]["linhas"]) <= m.MAX_LINHAS_AVISO
    pedidos = len(aba.pedidos)
    assert casa.roda(aba) == 1
    assert (aba.aberturas, len(aba.pedidos)) == (1, pedidos), "no mesmo dia a segunda rodada não toca na aba"
    # O ano que veio inteiro foi para a nuvem no mesmo dia, e a nuvem sabe por que a visita parou.
    enviado = [*na_pasta("2026-12-17", 2026), VISITA]
    assert s3.mandados == enviado
    assert fonte_fechada.visita_no_s3(s3, BALDE, TCE)["situacao"] == "parou_no_teste_de_robo"
    # No dia seguinte, com o quadro ainda na tela, o programa lê uma vez e sai.
    casa.passa()
    assert casa.roda(aba) == 1
    assert aba.pedidos[pedidos:] == ["TELA"] and s3.mandados == enviado
    # Com o quadro resolvido por uma pessoa, a visita do dia começa da mesma aba e não baixa 2026 de novo.
    aba.quadro = lambda leitura: False
    assert casa.roda(aba) == 0
    assert aba.aberturas == 1 and casa.estado["ultima_visita"] == "2026-12-18"
    assert casa.fases()["2026 contrato"] == "mesmo"
    assert s3.mandados == [*enviado, *na_pasta("2026-12-18", *ANOS[1:]), VISITA]


def parado_na_caixa_vazia(casa, **portal):
    """O dia 23/12/2026: o portal abre, e a caixa fica vazia os 60 segundos."""
    aba = Portal(quadro=lambda leitura: True, **portal)
    aba.vazia = True
    assert casa.roda(aba) == 1
    assert casa.estado["situacao"] == "caixa_do_teste_vazia" and aba.aberturas == 1
    return aba


def test_a_caixa_vazia_nao_reabre_no_mesmo_dia_e_o_aviso_nao_pede_nada_ao_ramon(casa, s3):
    aba = parado_na_caixa_vazia(casa)
    texto = " ".join(casa.aviso["parada"]["linhas"])
    assert "abriu vazia" in texto and "Não há teste para resolver" in texto and "resolver o quadro" not in texto
    assert len(casa.aviso["parada"]["linhas"]) == 2, "a linha da carga que falhou, quando existe, ainda cabe ao lado"
    assert "abriu vazia" in fonte_fechada.visita_no_s3(s3, BALDE, TCE)["motivo"], "o e-mail de atraso conta o motivo"
    pedidos = len(aba.pedidos)
    for _ in range(3):
        assert casa.roda(aba) == 1
    assert (aba.aberturas, len(aba.pedidos)) == (1, pedidos), "as outras rodadas do dia não tocam na aba"


@pytest.mark.parametrize("situacao", ["caixa_do_teste_vazia", "parou_no_teste_de_robo"])
def test_a_caixa_vazia_reabre_uma_vez_no_dia_seguinte_e_a_visita_segue(casa, situacao):
    """O estado de 23/12/2026 foi gravado pelo programa antigo, com a situação do teste de robô, e também vale."""
    aba = parado_na_caixa_vazia(casa, arquivos=cinco_anos())
    m.grava_estado(m.pasta_base("venda"), {**casa.estado, "situacao": situacao})
    aba.quadro = lambda leitura: aba.aberturas < 2  # o servidor do teste voltou, e a página nova passa sozinha
    casa.passa()
    assert casa.roda(aba) == 0
    assert (aba.aberturas, casa.estado["situacao"], casa.estado["ultima_visita"]) == (2, "carga_boa", "2026-12-18")
    assert casa.aviso["parada"] is None
    assert casa.roda(aba) == 0 and aba.aberturas == 2


def test_a_caixa_que_continua_vazia_abre_o_portal_uma_vez_por_dia_e_nunca_duas(casa):
    aba = parado_na_caixa_vazia(casa)
    for aberturas in (2, 3):
        casa.passa()
        for _ in range(4):  # as rodadas das 10:00, 13:00, 16:00 e 19:00
            assert casa.roda(aba) == 1
        assert aba.aberturas == aberturas
    assert set(aba.pedidos) == {"TELA"}, "nada é clicado"


def test_o_teste_que_aparece_na_caixa_e_de_uma_pessoa_e_a_rodada_nao_reabre(casa):
    aba = parado_na_caixa_vazia(casa)
    aba.vazia = False
    casa.passa()
    assert casa.roda(aba) == 1
    assert (aba.aberturas, casa.estado["situacao"]) == (1, "parou_no_teste_de_robo")
    assert "resolver o quadro" in " ".join(casa.aviso["parada"]["linhas"])
    # Se a caixa esvazia depois da primeira rodada do dia, a abertura fica para a primeira do dia seguinte.
    aba.vazia = True
    assert casa.roda(aba) == 1
    assert (aba.aberturas, casa.estado["situacao"]) == (1, "caixa_do_teste_vazia")
    casa.passa()
    assert casa.roda(aba) == 1 and aba.aberturas == 2


def test_a_caixa_que_some_durante_a_espera_do_dia_seguinte_deixa_a_visita_comecar_dali(casa):
    aba = parado_na_caixa_vazia(casa, arquivos=cinco_anos())
    lidas = aba.leituras
    aba.quadro = lambda leitura: leitura <= lidas + 1  # uma pessoa abriu a página pouco antes da rodada
    casa.passa()
    assert casa.roda(aba) == 0
    assert aba.aberturas == 1 and casa.estado["ultima_visita"] == "2026-12-18"


def test_a_janela_que_nasceu_na_rodada_ja_e_a_entrada_do_dia(casa, monkeypatch):
    aba = parado_na_caixa_vazia(casa)
    monkeypatch.setattr(m, "janela_de_trabalho", lambda: (78, True))
    monkeypatch.setattr(m, "Aba", lambda janela: aba)
    casa.passa()
    assert casa.roda(None) == 1
    assert aba.aberturas == 1 and casa.estado["rodada"]["entrada_dia"] == "2026-12-18"
    assert casa.roda(None) == 1 and aba.aberturas == 1


@pytest.mark.skipif(not shutil.which("node"), reason="sem node nesta máquina")
@pytest.mark.parametrize("documento, vazia", [
    ("{URL:'about:blank'}", True),   # a página do teste não carregou
    ("null", False),                 # carregou, e o navegador não mostra a página de outro servidor
    ("{URL:'https://x/erro'}", False)])
def test_a_leitura_da_tela_separa_a_caixa_vazia_do_teste_carregado(documento, vazia):
    pagina = ("var quadro={src:'https://arabiasaudita.tce.mg.gov.br:8443/TCEMG-proxy-web/login/captcha.jsf',"
              f"contentDocument:{documento}}};var window={{}};var location={{host:'{m.HOST}',hash:'#/'}};"
              "var document={title:'DADOS ABERTOS',body:{innerText:'AUTENTICANDO'},querySelector:function(){return null;},"
              "querySelectorAll:function(s){return s==='iframe'?[quadro]:[];}};")
    codigo = f"{pagina}console.log(eval({json.dumps(m.JS_TELA)}))"
    saida = subprocess.run(["node", "-e", codigo], capture_output=True, text=True, timeout=30, check=True).stdout
    tela = json.loads(saida)
    assert tela["capt"] == 1 and m.quadro_na_tela(tela) and m.caixa_vazia(tela) is vazia


def test_a_recusa_do_site_para_na_hora_e_trava_as_rodadas_ate_alguem_liberar(casa):
    aba = Portal(arquivos=cinco_anos(), rejeitado=True)
    assert casa.roda(aba) == 1
    assert casa.estado["situacao"] == "recusa_do_site"
    assert set(aba.pedidos) == {"TELA"}
    assert len(casa.aviso["parada"]["linhas"]) <= m.MAX_LINHAS_AVISO
    casa.passa(3)
    assert casa.roda(aba) == 1
    assert aba.aberturas == 1, "depois da recusa nenhuma rodada entra de novo no portal"
    aba.rejeitado = False
    assert m.main(["--instancia", "venda", "--libera"]) == 0
    assert casa.estado["situacao"] == "liberado" and casa.aviso["parada"] is None
    assert casa.roda(aba) == 0
    assert aba.aberturas == 2 and casa.estado["situacao"] == "carga_boa"


# ---------------------------------------------------------------- uma visita por dia, e só o que mudou

def test_a_primeira_visita_baixa_os_cinco_anos_confere_e_manda_a_pasta_para_a_nuvem(casa, s3):
    aba = Portal(arquivos=cinco_anos())
    assert casa.roda(aba) == 0
    st = casa.estado
    assert (st["situacao"], st["ultima_visita"], st["ultimo_bom"]) == ("carga_boa", "2026-12-17", "2026-12-17")
    assert aba.aberturas == 1
    pasta, manifesto = Path(st["rodada"]["pasta"]), casa.manifesto("2026-12-17")
    assert [(a["ano"], a["categoria"]) for a in manifesto["arquivos"]] == [
        (ano, cat) for ano in ANOS for cat in ("contrato", "orgao")]
    assert all((pasta / a["nome"]).stat().st_size == a["bytes"] for a in manifesto["arquivos"])
    assert [a["linhas_contratos"] for a in manifesto["arquivos"]] == [6, 0] * 5
    assert {a["gerado_no_tribunal_em"] for a in manifesto["arquivos"]} == {"2026-11-27 11:00:00"}
    assert (manifesto["completo"], manifesto["falta"]) == (True, [])
    assert not list(pasta.glob("*.part"))
    # O envio: os 10 arquivos, o manifesto por último e depois a data da visita. A nuvem já acha o download completo.
    assert s3.mandados == [*na_pasta("2026-12-17", *ANOS), VISITA]
    assert (st["envio"]["situacao"], st["a_enviar"]) == ("enviado", [])
    assert [d.dia for d in fonte_fechada.downloads_completos(s3, BALDE, TCE)[0]] == ["2026-12-17"]
    visita = fonte_fechada.visita_no_s3(s3, BALDE, TCE)
    assert (visita["ultima_visita"], visita["situacao"]) == ("2026-12-17", "carga_boa")
    assert visita["pacote_mais_novo"] == "2026-11-27 11:00:00", "a data do pacote é outra coisa, e vai ao lado"
    assert casa.aviso["parada"] is None
    assert (casa.aviso["data_base"], casa.aviso["avisa_aos_dias"]) == ("2026-12-17", 2)
    # a rodada seguinte do mesmo dia sai sem abrir nada e sem mandar nada
    pedidos = len(aba.pedidos)
    assert casa.roda(aba) == 0
    assert (aba.aberturas, len(aba.pedidos), len(s3.mandados)) == (1, pedidos, 12)


def test_no_dia_sem_pacote_novo_a_visita_olha_os_cinco_anos_e_nao_baixa_nada(casa, s3):
    aba = Portal(arquivos=cinco_anos())
    assert casa.roda(aba) == 0
    baixados, mandados = list(aba.baixados), len(s3.mandados)
    casa.passa()
    assert casa.roda(aba) == 0
    st = casa.estado
    assert (st["situacao"], st["ultima_visita"], st["ultimo_bom"]) == ("sem_arquivo_novo", "2026-12-18", "2026-12-17")
    assert aba.aberturas == 2, "uma entrada por dia"
    assert aba.baixados == baixados and aba.pedidos.count("BAIXAR") == 10 + 5, "só a linha de Contratos de cada ano"
    assert casa.fases() == {f"{ano} {cat}": fase for ano in ANOS
                            for cat, fase in (("contrato", "mesmo"), ("orgao", "dispensado"))}
    assert casa.pastas == ["dt=2026-12-17"], "o dia sem arquivo novo não deixa pasta"
    assert s3.mandados[mandados:] == [VISITA]
    assert fonte_fechada.visita_no_s3(s3, BALDE, TCE)["ultima_visita"] == "2026-12-18"
    assert casa.aviso["parada"] is None and casa.aviso["data_base"] == "2026-12-18"


def test_o_ano_que_mudou_vem_sozinho_com_os_contratos_e_os_orgaos_dele(casa, s3):
    """O ano antigo também muda: em 11/12/2026 os pacotes de 2022 a 2024 tinham sido gerados de novo em novembro."""
    aba = Portal(arquivos=cinco_anos())
    casa.roda(aba)
    casa.passa()
    aba.gera((2024, "contrato"), pacote(ano=2024, linhas=4, gerado=(2026, 12, 17, 22, 0, 0)))
    aba.gera((2024, "orgao"), pacote(ano=2024, cat="orgao"))
    baixados, mandados = len(aba.baixados), len(s3.mandados)
    assert casa.roda(aba) == 0
    assert aba.baixados[baixados:] == [(2024, "contrato"), (2024, "orgao")]
    assert s3.mandados[mandados:] == [*na_pasta("2026-12-18", 2024), VISITA]
    assert [a["linhas_contratos"] for a in casa.manifesto("2026-12-18")["arquivos"]] == [8, 0]
    st = casa.estado
    assert (st["situacao"], st["ultimo_bom"]) == ("carga_boa", "2026-12-18")
    assert st["pacotes"]["2024.contrato"]["gerado_no_tribunal_em"] == "2026-12-17 22:00:00"
    casa.passa()
    casa.roda(aba)
    assert len(aba.baixados) == baixados + 2 and casa.estado["situacao"] == "sem_arquivo_novo"


def test_o_pacote_gerado_de_novo_com_o_mesmo_conteudo_nao_vai_para_a_nuvem(casa, s3):
    aba = Portal(arquivos=cinco_anos())
    casa.roda(aba)
    casa.passa()
    aba.gera((2025, "contrato"), pacote(ano=2025, gerado=(2026, 12, 18, 9, 0, 0)))
    baixados, mandados = len(aba.baixados), len(s3.mandados)
    assert casa.roda(aba) == 0
    assert aba.baixados[baixados:] == [(2025, "contrato")], "o conteúdo só se conhece baixando, e Órgão não vem"
    assert casa.fases()["2025 contrato"] == "igual"
    assert casa.pastas == ["dt=2026-12-17"] and s3.mandados[mandados:] == [VISITA]
    st = casa.estado
    assert st["situacao"] == "sem_arquivo_novo"
    assert st["pacotes"]["2025.contrato"]["gerado_no_tribunal_em"] == "2026-12-18 09:00:00"
    casa.passa()
    casa.roda(aba)
    assert len(aba.baixados) == baixados + 1, "no outro dia o número novo já é o conhecido"


def test_em_janeiro_o_ano_que_o_portal_ainda_nao_tem_nao_para_a_visita(casa, s3):
    aba = Portal(arquivos=cinco_anos())
    casa.roda(aba)
    casa.dia = datetime.date(2027, 1, 4)
    assert casa.roda(aba) == 0
    st = casa.estado
    assert (st["situacao"], st["ultima_visita"]) == ("sem_arquivo_novo", "2027-01-04")
    assert "o ano 2027 não está na caixa" in st["motivo"]
    visita = fonte_fechada.visita_no_s3(s3, BALDE, TCE)
    assert (visita["ultima_visita"], visita["motivo"]) == ("2027-01-04", ""), "o motivo é só o da visita que parou"
    fases = casa.fases()
    assert (fases["2027 contrato"], fases["2027 orgao"]) == ("sem_pacote", "dispensado")
    assert [fases[f"{ano} contrato"] for ano in ANOS] == ["mesmo"] * 5, "a caixa que não achou o ano fecha antes da próxima"
    # O primeiro pacote do ano entra no dia em que aparece.
    for cat in ("contrato", "orgao"):
        aba.gera((2027, cat), pacote(ano=2027, cat=cat))
    casa.dia = datetime.date(2027, 2, 26)
    assert casa.roda(aba) == 0
    assert s3.mandados[-4:] == [*na_pasta("2027-02-26", 2027), VISITA]
    # Depois de visto uma vez, o ano que some da tela é tela mudada.
    del aba.arquivos[(2027, "contrato")]
    casa.passa()
    assert casa.roda(aba) == 1
    assert casa.estado["situacao"] == "tela_mudada" and casa.estado["ultima_visita"] == "2027-02-26"


def test_o_plano_vai_do_ano_corrente_ate_2022():
    assert [(i["ano"], i["cat"]) for i in m.plano(2027)] == [
        (ano, cat) for ano in (2027, *ANOS) for cat in ("contrato", "orgao")]


def test_o_que_o_portal_mostra_de_um_pacote_sai_da_linha_e_do_endereco():
    """A linha e o endereço são os da visita de 11/12/2026."""
    linha = "ok Contratos 853 BAIXAR - 60.55 MB DOWNLOAD INICIADO, ACOMPANHE O PROCESS"
    assert m.sinais_do_pacote(linha, "https://dadosabertos.tce.mg.gov.br/dadosAbertos/baixarArquivoPct/109887") == {
        "quantidade": 853, "tamanho": "60.55 MB", "numero": "109887"}
    assert m.sinais_do_pacote("ok Contratos", "https://exemplo/baixar") == {
        "quantidade": None, "tamanho": None, "numero": None}


def test_o_portal_que_nao_mostra_nada_do_pacote_para_como_tela_mudada_sem_baixar(casa, s3):
    """Três campos vazios nunca contam como o mesmo pacote, senão uma mudança da página viraria "sem arquivo novo"."""
    aba = Portal(arquivos=cinco_anos(), mostra=False)
    for _ in range(2):
        assert casa.roda(aba) == 1
        assert casa.estado["situacao"] == "tela_mudada" and aba.baixados == []
        casa.passa()
    assert "ultima_visita" not in casa.estado and set(s3.mandados) == {VISITA}


# ---------------------------------------------------------------- a rodada que não termina inteira

def test_a_segunda_rodada_do_dia_nao_entra_de_novo_no_portal_e_guarda_o_motivo_da_primeira(casa):
    aba = Portal(arquivos=cinco_anos())
    del aba.arquivos[(2023, "contrato")]
    assert casa.roda(aba) == 1
    antes, pedidos = casa.estado, len(aba.pedidos)
    assert antes["situacao"] == "tela_mudada"
    assert casa.roda(aba) == 1
    assert casa.estado == antes
    assert (aba.aberturas, len(aba.pedidos)) == (1, pedidos)


def test_o_pacote_que_sumiu_da_tela_para_a_visita_e_o_que_mudou_vai_para_a_nuvem(casa, s3):
    aba = Portal(arquivos=cinco_anos())
    casa.roda(aba)
    casa.passa()
    sumido = aba.arquivos.pop((2023, "contrato"))
    aba.gera((2026, "contrato"), pacote(linhas=9))
    mandados = len(s3.mandados)
    assert casa.roda(aba) == 1
    st = casa.estado
    assert (st["situacao"], st["ultima_visita"]) == ("tela_mudada", "2026-12-17"), "a visita não foi completa"
    assert st["motivo"].startswith("faltou 2023 contrato")
    assert s3.mandados[mandados:] == [*na_pasta("2026-12-18", 2026), VISITA]
    visita = fonte_fechada.visita_no_s3(s3, BALDE, TCE)
    assert (visita["ultima_visita"], visita["situacao"]) == ("2026-12-17", "tela_mudada")
    assert "faltou 2023 contrato" in visita["motivo"], "a nuvem sabe por que a visita parou"
    assert "faltou 2023 contrato" in casa.aviso["parada"]["linhas"][0]
    # De volta à tela, o ano é o mesmo de antes, e 2026 não desce outra vez.
    aba.arquivos[(2023, "contrato")] = sumido
    baixados = len(aba.baixados)
    casa.passa()
    assert casa.roda(aba) == 0
    assert len(aba.baixados) == baixados and casa.estado["ultima_visita"] == "2026-12-19"


def test_o_ano_sem_a_lista_de_orgaos_fica_fora_da_pasta_e_desce_de_novo_no_outro_dia(casa, s3):
    aba = Portal(arquivos=cinco_anos())
    casa.roda(aba)
    casa.passa()
    aba.gera((2026, "contrato"), pacote(linhas=9))
    orgaos, mandados = aba.arquivos.pop((2026, "orgao")), len(s3.mandados)
    assert casa.roda(aba) == 1
    assert casa.fases()["2026 contrato"] == "ok" and casa.fases()["2026 orgao"] == "sem_linha"
    assert casa.pastas == ["dt=2026-12-17"] and s3.mandados[mandados:] == [VISITA]
    aba.arquivos[(2026, "orgao")] = orgaos
    casa.passa()
    assert casa.roda(aba) == 0
    assert s3.mandados[mandados:] == [VISITA, *na_pasta("2026-12-19", 2026), VISITA]


def test_a_lista_de_orgaos_que_falta_no_primeiro_pacote_do_ano_para_a_visita(casa):
    """O ano novo sem Contratos é esperado. Com Contratos e sem Órgão, a tela mudou."""
    aba = Portal(arquivos={chave: corpo for chave, corpo in cinco_anos().items() if chave != (2026, "orgao")})
    assert casa.roda(aba) == 1
    assert casa.estado["situacao"] == "tela_mudada" and casa.fases()["2026 orgao"] == "sem_linha"


def test_o_clique_dado_antes_de_a_tabela_do_ano_aparecer_nao_guarda_o_pacote_errado(casa, s3):
    """A tela já diz 2024, e a linha ainda é a de 2025: o pacote que desce é o de 2025, e a tentativa seguinte acerta."""
    class PortalLento(Portal):
        def _baixar(self, codigo):
            if self.ano == "2024" and (2024, "contrato") not in self.baixados and not self.atrasou:
                self.atrasou, self.ano = True, "2025"
                resposta = super()._baixar(codigo)
                self.ano = "2024"
                return resposta
            return super()._baixar(codigo)

    aba = PortalLento(arquivos=cinco_anos())
    aba.atrasou = False
    assert casa.roda(aba) == 0
    item = next(i for i in casa.estado["rodada"]["itens"] if (i["ano"], i["cat"]) == (2024, "contrato"))
    assert item["falhas"] == ["o pacote traz SICOM.2025.3100000.contrato.zip, que não é de contrato de 2024"]
    assert aba.baixados[4:6] == [(2025, "contrato"), (2024, "contrato")]
    assert casa.estado["pacotes"]["2024.contrato"]["sinais"]["numero"] == str(aba.numeros[(2024, "contrato")])


def test_o_arquivo_cortado_desce_ate_3_vezes_e_o_ano_que_veio_inteiro_vai_para_a_nuvem(casa, s3):
    arquivos = cinco_anos()
    inteiro = arquivos[(2025, "contrato")]
    aba = Portal(arquivos={**arquivos, (2025, "contrato"): inteiro[:-40]})  # sem o índice do fim do zip
    assert casa.roda(aba) == 1
    st = casa.estado
    assert st["situacao"] == "arquivo_cortado"
    assert st["rodada"]["itens"][2]["tentativas"] == m.TENTATIVAS_ARQUIVO
    assert aba.baixados == [(2026, "contrato"), (2026, "orgao")] + [(2025, "contrato")] * m.TENTATIVAS_ARQUIVO
    assert s3.mandados == [*na_pasta("2026-12-17", 2026), VISITA]
    assert sorted(p.name for p in Path(st["rodada"]["pasta"]).iterdir()) == sorted(
        chave.rsplit("/", 1)[1] for chave in na_pasta("2026-12-17", 2026))
    aba.arquivos[(2025, "contrato")] = inteiro
    casa.passa()
    assert casa.roda(aba) == 0
    assert aba.baixados[5:] == [(ano, cat) for ano in ANOS[1:] for cat in ("contrato", "orgao")], "2026 não desce de novo"


def test_o_limite_de_tempo_deixa_a_rodada_para_o_horario_seguinte_sem_entrar_de_novo(casa, s3):
    aba, rodadas = Portal(arquivos=cinco_anos()), 0
    while casa.roda(aba, limite_s=90) == 0 and casa.estado["situacao"] == "em_andamento":
        rodadas += 1
        assert s3.mandados == [] and rodadas < 40, "a pasta só vai depois de fechada"
    assert rodadas >= 1 and casa.estado["situacao"] == "carga_boa"
    assert aba.aberturas == 1 and len(aba.baixados) == 10
    assert s3.mandados == [*na_pasta("2026-12-17", *ANOS), VISITA]


def test_a_rodada_cortada_de_um_dia_fecha_a_pasta_dela_no_dia_seguinte(casa, s3):
    aba = Portal(arquivos=cinco_anos())
    while "ok" not in [f for nome, f in (casa.fases() if aba.pedidos else {}).items() if nome == "2026 orgao"]:
        assert casa.roda(aba, limite_s=60) == 0
    assert casa.estado["situacao"] == "em_andamento" and casa.fases()["2022 contrato"] == "nada"
    casa.passa()
    baixados = len(aba.baixados)
    assert casa.roda(aba) == 0
    prontos = [a["ano"] for a in casa.manifesto("2026-12-17")["arquivos"]][::2]
    assert prontos and (2026, "contrato") not in aba.baixados[baixados:], "o ano pronto de ontem não desce de novo"
    assert s3.mandados == [*na_pasta("2026-12-17", *prontos), *na_pasta("2026-12-18", *ANOS[len(prontos):]), VISITA]
    assert aba.aberturas == 2


# ---------------------------------------------------------------- o envio

def test_o_envio_que_falha_fica_pendente_avisa_no_chat_e_a_rodada_seguinte_manda_o_que_falta(casa, s3):
    aba = Portal(arquivos=cinco_anos())
    s3.cai_no = "SICOM.2026.todos_municipios.orgao.zip"
    assert casa.roda(aba) == 1, "a visita foi boa, e o envio falhou"
    st = casa.estado
    assert (st["situacao"], st["ultima_visita"]) == ("carga_boa", "2026-12-17")
    assert st["envio"]["situacao"] == "pendente" and "a rede caiu" in st["envio"]["motivo"]
    assert st["a_enviar"] == [st["rodada"]["pasta"]]
    linhas = casa.aviso["parada"]["linhas"]
    assert len(linhas) <= m.MAX_LINHAS_AVISO and "não subiu para a nuvem" in linhas[0]
    mandados, pedidos = len(s3.mandados), len(aba.pedidos)
    assert casa.roda(aba) == 1, "continua sem rede, e a rodada falha de novo"
    assert len(s3.mandados) == mandados
    s3.cai_no = ""
    assert casa.roda(aba) == 0
    assert s3.mandados == [*na_pasta("2026-12-17", *ANOS), VISITA], "nenhum arquivo subiu duas vezes"
    assert casa.estado["a_enviar"] == [] and casa.aviso["parada"] is None
    assert (aba.aberturas, len(aba.pedidos)) == (1, pedidos), "o envio não toca o portal"


def test_duas_pastas_pendentes_sobem_na_ordem_e_a_visita_so_depois_delas(casa, s3):
    aba = Portal(arquivos=cinco_anos())
    s3.cai_no = "manifesto.json"
    assert casa.roda(aba) == 1
    casa.passa()
    aba.gera((2026, "contrato"), pacote(linhas=9))
    assert casa.roda(aba) == 1
    assert [Path(p).name for p in casa.estado["a_enviar"]] == ["dt=2026-12-17", "dt=2026-12-18"]
    assert not any("2026-12-18" in chave for chave in s3.mandados), "a segunda pasta espera a primeira"
    assert VISITA not in s3.mandados
    s3.cai_no = ""
    assert casa.roda(aba) == 0
    assert s3.mandados == [*na_pasta("2026-12-17", *ANOS), *na_pasta("2026-12-18", 2026), VISITA]


def test_o_envio_pendente_sobe_mesmo_com_a_visita_travada_pela_recusa_do_site(casa, s3):
    aba = Portal(arquivos=cinco_anos())
    s3.cai_no = "manifesto.json"
    assert casa.roda(aba) == 1
    m.grava_estado(m.pasta_base("venda"), {**casa.estado, "situacao": "recusa_do_site", "motivo": "HTTP 403",
                                           "quando": "hoje"})
    s3.cai_no = ""
    pedidos = len(aba.pedidos)
    assert casa.roda(aba) == 1, "a visita continua travada"
    st = casa.estado
    assert (st["situacao"], st["envio"]["situacao"], st["a_enviar"]) == ("recusa_do_site", "enviado", [])
    assert len(aba.pedidos) == pedidos
    assert "recusa do site" in casa.aviso["parada"]["linhas"][0], "a parada da visita continua no aviso"
    assert fonte_fechada.visita_no_s3(s3, BALDE, TCE)["situacao"] == "recusa_do_site"


def test_a_data_da_visita_que_nao_sobe_avisa_no_chat_e_sobe_na_rodada_seguinte(casa, s3):
    aba = Portal(arquivos=cinco_anos())
    casa.roda(aba)
    casa.passa()
    s3.cai_no = "visita.json"
    assert casa.roda(aba) == 1
    assert "a data da última visita" in casa.aviso["parada"]["linhas"][0]
    s3.cai_no = ""
    assert casa.roda(aba) == 0
    assert aba.aberturas == 2 and casa.aviso["parada"] is None
    assert fonte_fechada.visita_no_s3(s3, BALDE, TCE)["ultima_visita"] == "2026-12-18"


def test_o_pacote_que_mudou_so_avisa_o_chat_se_a_carga_falhar_ou_nao_rodar(casa, s3):
    """Ramon, 17/12/2026: "O aviso é só se falhar, não que precise de conferência." """
    avisos = casa.raiz / "avisos" / "ativos.json"

    def chat():
        return json.loads(avisos.read_text(encoding="utf-8"))["avisos"].get(aviso_do_arquivo_novo.chave("tce_mg"))

    def pendencia():
        arq = aviso_do_arquivo_novo.conferencia(avisos)
        return json.loads(arq.read_text(encoding="utf-8"))["avisos"].get(aviso_do_arquivo_novo.chave("tce_mg")) \
            if arq.exists() else None

    aba = Portal(arquivos=cinco_anos())
    s3.cai_no = "manifesto.json"
    assert casa.roda(aba) == 1
    assert (pendencia()["dia"], pendencia()["estado"]) == ("2026-12-17", aviso_do_arquivo_novo.ESPERANDO_ENVIO)
    assert chat() is None, "o pacote novo nao cria linha no chat"
    assert casa.aviso["parada"] is not None, "o aviso do envio parado continua"
    s3.cai_no = ""
    assert casa.roda(aba) == 0
    assert (pendencia()["estado"], pendencia()["enviado_em"]) == (aviso_do_arquivo_novo.ESPERANDO_CARGA, "2026-12-17")
    assert chat() is None
    # A nuvem gravou a pasta as 21:00: silencio, e a pendencia sai.
    s3.objetos["bruto/tce_mg/carga.json"] = json.dumps({"rodou_em": "2026-12-17T21:05:00-03:00", "pastas": {
        "2026-12-17": {"carga": "gravada", "quando": "2026-12-17T21:05:00-03:00", "contratos": 30,
                       "contratos_novos": 28, "contratos_mudados": 2}}}).encode()
    casa.passa()
    assert casa.roda(aba) == 0 and casa.estado["situacao"] == "sem_arquivo_novo"
    assert chat() is None and pendencia() is None
    # Uma pasta nova que a noite nao grava vira a linha de "nao rodou" na rodada seguinte.
    casa.passa()
    aba.gera((2026, "contrato"), pacote(linhas=9))
    assert casa.roda(aba) == 0
    assert (pendencia()["dia"], pendencia()["estado"]) == ("2026-12-19", aviso_do_arquivo_novo.ESPERANDO_CARGA)
    assert chat() is None
    casa.passa()
    assert casa.roda(aba) == 0
    assert chat()["estado"] == aviso_do_arquivo_novo.NAO_RODOU and pendencia() is None
    assert "não gravou" in chat()["parada"]["linhas"][0] and "19/12/2026" in chat()["parada"]["linhas"][0]
    assert m.main(["--instancia", "venda", "--situacao"]) == 0  # o estado local nao muda com o aviso
    assert aviso_do_arquivo_novo.main(["--fonte", "tce_mg", "--fecha", "--avisos", str(avisos)]) == 0
    assert chat() is None and casa.aviso["data_base"] == "2026-12-20"


def test_a_conferencia_do_aviso_que_quebra_nao_para_a_rodada(casa, s3, monkeypatch):
    def quebra(*_, **__):
        raise OSError("disco cheio")

    monkeypatch.setattr(aviso_do_arquivo_novo, "confere", quebra)
    assert casa.roda(Portal(arquivos=cinco_anos())) == 0
    assert casa.estado["situacao"] == "carga_boa"


def test_sem_rede_o_envio_espera_a_proxima_rodada_sem_aviso_novo(casa, s3, monkeypatch):
    aba = Portal(arquivos=cinco_anos())
    s3.cai_no = "manifesto.json"
    assert casa.roda(aba) == 1
    antes = casa.estado
    monkeypatch.setattr(m, "maquina_pronta", lambda: False)
    s3.cai_no = ""
    assert casa.roda(aba) == 0
    assert casa.estado == antes


# ---------------------------------------------------------------- o estado que a visita de 11/12/2026 deixou

@pytest.fixture
def mac_de_11_de_dezembro(casa):
    """O estado.json de antes da visita diária: 7 pacotes, o envio como texto e nenhum campo novo."""
    velha = pasta_de_download(casa.raiz / "tce_mg", "2026-12-11", {
        f"SICOM.{ano}.todos_municipios.contrato.zip": b"velho" for ano in ANOS})
    itens = [{"ano": ano, "cat": "contrato", "grupo": "mensal", "fase": "ok", "bytes": 5} for ano in ANOS]
    m.grava_estado(m.pasta_base("venda"), {
        "situacao": "carga_boa", "motivo": "", "quando": "11/12/2026 21:45:13", "ultimo_bom": "2026-12-11",
        "antigos_ok": True, "tamanhos_bons": {"2026.contrato": 5}, "envio": "desligado: o destino ainda não existe",
        "rodada": {"dia": "2026-12-11", "entrada_dia": "2026-12-11", "pasta": str(velha), "itens": itens}})
    return {p.name: p.read_bytes() for p in velha.iterdir()}


def _pasta_velha(casa):
    return {p.name: p.read_bytes() for p in (casa.raiz / "tce_mg" / "dt=2026-12-11").iterdir()}


def test_com_o_estado_antigo_a_primeira_visita_baixa_tudo_e_nao_toca_na_pasta_velha(casa, s3, mac_de_11_de_dezembro):
    aba = Portal(arquivos=cinco_anos())
    assert casa.roda(aba) == 0
    assert len(aba.baixados) == 10
    assert s3.mandados == [*na_pasta("2026-12-17", *ANOS), VISITA], "a pasta de 11/12/2026 já subiu à mão"
    assert _pasta_velha(casa) == mac_de_11_de_dezembro


def test_a_parada_antes_da_primeira_visita_nao_mexe_na_rodada_antiga(casa, s3, monkeypatch, mac_de_11_de_dezembro):
    def sem_janela():
        raise m.AbaMorta("a janela de trabalho não existe no Safari")

    monkeypatch.setattr(m, "janela_de_trabalho", sem_janela)
    assert casa.roda(None) == 1
    assert casa.estado["situacao"] == "aba_perdida" and "a_enviar" not in casa.estado
    assert s3.mandados == [VISITA] and _pasta_velha(casa) == mac_de_11_de_dezembro


# ---------------------------------------------------------------- o arquivo, o aviso e a janela

def test_confere_zip_pega_o_cortado_o_tamanho_errado_e_o_pacote_incompleto(tmp_path):
    bom = pacote(cidades=3, linhas=4)
    arq = tmp_path / "bom.zip"
    arq.write_bytes(bom)
    inv = m.confere_zip(arq, 2026, "contrato", len(bom), 3)
    assert (inv["membros"], inv["zips_internos"], inv["linhas_contratos"]) == (3, 3, 12)
    assert len(inv["sha256"]) == 64 and inv["gerado_no_tribunal_em"] == "2026-11-27 11:00:00"
    with pytest.raises(ValueError, match="diferente do que a página recebeu"):
        m.confere_zip(arq, 2026, "contrato", len(bom) + 1)
    with pytest.raises(ValueError, match="traz 3 arquivos, e a tela do portal diz 853"):
        m.confere_zip(arq, 2026, "contrato", len(bom), 853)
    for ano, cat in ((2025, "contrato"), (2026, "orgao")):
        with pytest.raises(ValueError, match=f"que não é de {cat} de {ano}"):
            m.confere_zip(arq, ano, cat, len(bom), 3)
    with pytest.raises(ValueError, match="90%"):
        m.confere_zip(arq, 2026, "contrato", len(bom), 3, len(bom) * 2)
    cortado = tmp_path / "cortado.zip"
    cortado.write_bytes(bom[:-40])
    with pytest.raises(ValueError, match="cortado"):
        m.confere_zip(cortado, 2026, "contrato", len(bom) - 40)


def test_o_conteudo_do_pacote_nao_depende_da_data_em_que_ele_foi_gerado(tmp_path):
    def conteudo(**campos):
        corpo = pacote(**campos)
        (tmp_path / "p.zip").write_bytes(corpo)
        inv = m.confere_zip(tmp_path / "p.zip", 2026, "contrato", len(corpo))
        return inv["conteudo"], inv["sha256"]

    velho, novo, outro = conteudo(), conteudo(gerado=(2026, 12, 18, 9, 0, 0)), conteudo(linhas=4)
    assert velho[0] == novo[0] and velho[1] != novo[1]
    assert outro[0] != velho[0]


@pytest.mark.parametrize("situacao", ["parou_no_teste_de_robo", "caixa_do_teste_vazia", "recusa_do_site", "arquivo_cortado",
                                      "tela_mudada"])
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
