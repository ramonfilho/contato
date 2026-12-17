"""O aviso do arquivo novo de uma fonte fechada e a prova do aviso de visita atrasada (17/12/2026).

Palavras do Ramon em 17/12/2026: "garanta que o aviso do mac se a rotina não rodar apareça, de forma que nos lembre de
verificar se a execução foi bem sucedida ou não quando o arquivo deles for atualizado."

O aviso (contato/aviso_do_arquivo_novo.py) roda aqui com um arquivo de avisos numa pasta do teste e com o S3 de mentira
de tests/fonte_fechada_apoio.py, que faz o papel do carga.json que a nuvem grava. A prova
(contato/prova_do_aviso_de_atraso.py) roda com o estado e os avisos numa pasta do teste e com um lembrete de mentira que
monta as linhas como o lembrete do chat. Quando o lembrete de verdade está nesta máquina, um teste também passa por ele.
Nada fala com a nuvem.
"""
import datetime as dt
import json
from pathlib import Path

import pytest

from contato import aviso_do_arquivo_novo as aviso
from contato import prova_do_aviso_de_atraso as prova
from contato.jobs import tce_download
from tests.fonte_fechada_apoio import S3Falso

CARGA = "bruto/tce_mg/carga.json"
DIA = dt.date(2026, 12, 18)
LEMBRETE_DE_VERDADE = Path.home() / ".claude/hooks/lembrete_turno.py"


def _dia(dias: int) -> dt.date:
    return DIA + dt.timedelta(days=dias)


def _carga(s3: S3Falso, **pastas) -> None:
    """O carga.json que a carga da nuvem grava, com a última rodada às 21:04 de 18/12/2026."""
    s3.objetos[CARGA] = json.dumps({"rodou_em": "2026-12-18T21:04:00-03:00", "pastas": pastas}).encode()


def _avisos(caminho: Path) -> dict:
    return json.loads(caminho.read_text(encoding="utf-8"))["avisos"]


def _linha(entrada: dict) -> str:
    return entrada["parada"]["linhas"][0]


@pytest.fixture
def caminho(tmp_path):
    """O arquivo de avisos, já com o aviso da visita do Mac, que tem de continuar lá."""
    arquivo = tmp_path / "avisos" / "ativos.json"
    arquivo.parent.mkdir()
    arquivo.write_text(json.dumps({"versao": 1, "avisos": {"tce_mg_download": {"parada": None}}}), encoding="utf-8")
    return arquivo


def test_o_aviso_nasce_com_a_pasta_e_troca_para_o_resultado_da_carga(caminho):
    s3 = S3Falso()
    entrada = aviso.abre("tce_mg", "2026-12-18", caminho)
    assert entrada["estado"] == aviso.ESPERANDO_ENVIO and "mudou no site" in _linha(entrada)
    assert "18/12/2026" in _linha(entrada) and "ainda não subiu" in _linha(entrada)
    assert set(_avisos(caminho)) == {"tce_mg_download", "tce_mg_arquivo_novo"}
    # A pasta ainda está na fila do envio, e nada é lido.
    s3.cai_no = "le"
    assert aviso.confere("tce_mg", DIA, s3, ["2026-12-18"], caminho)["estado"] == aviso.ESPERANDO_ENVIO
    s3.cai_no = ""
    # Subiu, e a noite do envio não passou.
    entrada = aviso.confere("tce_mg", DIA, s3, [], caminho)
    assert (entrada["estado"], entrada["enviado_em"]) == (aviso.ESPERANDO_CARGA, "2026-12-18")
    assert "21:00 de hoje precisa de conferência" in _linha(entrada)
    # A carga da noite falhou.
    _carga(s3, **{"2026-12-18": {"carga": "falhou", "quando": "2026-12-18T21:04:00-03:00",
                                 "erro": "ArquivoInvalido: o pacote veio com outra forma"}})
    entrada = aviso.confere("tce_mg", _dia(1), s3, [], caminho)
    assert entrada["estado"] == aviso.FALHOU
    assert all(trecho in _linha(entrada) for trecho in ("falhou", "18/12/2026", "outra forma", "e-mail"))
    # A noite seguinte gravou, com os contratos novos e os mudados.
    _carga(s3, **{"2026-12-18": {"carga": "gravada", "quando": "2026-12-19T21:03:00-03:00", "contratos": 12,
                                 "contratos_novos": 4, "contratos_mudados": 8, "pastas_na_mesma_carga": 1}})
    entrada = aviso.confere("tce_mg", _dia(2), s3, [], caminho)
    assert entrada["estado"] == aviso.GRAVADA
    assert "carga da nuvem de 19/12/2026, com 4 contratos novos e 8 mudados" in _linha(entrada)
    # A carga gravada não é lida de novo, e o aviso não some sozinho, nem 30 dias depois.
    s3.cai_no = "le"
    assert aviso.confere("tce_mg", _dia(30), s3, [], caminho)["estado"] == aviso.GRAVADA
    assert "tce_mg_arquivo_novo" in _avisos(caminho)
    # Só o comando fecha, e o outro aviso fica.
    assert aviso.main(["--fonte", "tce_mg", "--fecha", "--avisos", str(caminho)]) == 0
    assert set(_avisos(caminho)) == {"tce_mg_download"}
    assert aviso.fecha("tce_mg", caminho) is None


def test_a_carga_que_nao_rodou_aparece_depois_da_noite_do_envio(caminho):
    s3 = S3Falso()
    aviso.abre("tce_mg", "2026-12-18", caminho)
    aviso.confere("tce_mg", DIA, s3, [], caminho)
    # O carga.json existe, de uma carga anterior, e não tem a pasta.
    _carga(s3, **{"2026-12-11": {"carga": "gravada", "quando": "2026-12-11T21:02:00-03:00", "contratos": 5}})
    entrada = aviso.confere("tce_mg", _dia(1), s3, [], caminho)
    assert entrada["estado"] == aviso.NAO_RODOU
    assert "não gravou" in _linha(entrada) and "última carga da nuvem foi 18/12/2026" in _linha(entrada)
    assert "fluxo_fontes_fechadas_ligado" in _linha(entrada)
    # Sem carga.json nenhum, a última carga é nenhuma.
    del s3.objetos[CARGA]
    assert "última carga da nuvem foi nenhuma" in _linha(aviso.confere("tce_mg", _dia(2), s3, [], caminho))
    # A leitura que falha fica escrita no aviso, e o estado de antes continua.
    s3.cai_no = "le"
    entrada = aviso.confere("tce_mg", _dia(3), s3, [], caminho)
    assert entrada["estado"] == aviso.NAO_RODOU and "rede caiu" in entrada["leitura"]
    assert "A leitura do resultado falhou" in _linha(entrada)
    # Sem rede, nada é lido nem trocado. A pasta enviada que a nuvem grava depois troca o aviso.
    assert aviso.confere("tce_mg", _dia(4), None, [], caminho)["estado"] == aviso.NAO_RODOU
    s3.cai_no = ""
    _carga(s3, **{"2026-12-18": {"carga": "gravada", "quando": "2026-12-22T21:03:00-03:00", "contratos": 3}})
    entrada = aviso.confere("tce_mg", _dia(4), s3, [], caminho)
    assert entrada["estado"] == aviso.GRAVADA and "3 contratos gravados" in _linha(entrada) and not entrada["leitura"]


def test_a_pasta_enviada_um_dia_depois_espera_a_noite_do_envio(caminho):
    """A pasta baixada em 18/12 que só subiu em 19/12 é da carga de 19/12, e não vira "não rodou" no dia do envio."""
    s3 = S3Falso()
    aviso.abre("tce_mg", "2026-12-18", caminho)
    assert aviso.confere("tce_mg", DIA, s3, ["2026-12-18"], caminho)["estado"] == aviso.ESPERANDO_ENVIO
    entrada = aviso.confere("tce_mg", _dia(1), s3, [], caminho)
    assert (entrada["estado"], entrada["enviado_em"]) == (aviso.ESPERANDO_CARGA, "2026-12-19")
    assert aviso.confere("tce_mg", _dia(2), s3, [], caminho)["estado"] == aviso.NAO_RODOU


def test_a_pasta_nova_com_o_aviso_aberto_toma_o_lugar_e_guarda_o_anterior(caminho):
    s3 = S3Falso()
    aviso.abre("tce_mg", "2026-12-18", caminho)
    _carga(s3, **{"2026-12-18": {"carga": "gravada", "quando": "2026-12-18T21:04:00-03:00", "contratos": 2,
                                 "contratos_novos": 2, "contratos_mudados": 0}})
    aviso.confere("tce_mg", DIA, s3, [], caminho)
    entrada = aviso.abre("tce_mg", "2026-12-22", caminho)
    assert (entrada["dia"], entrada["estado"]) == ("2026-12-22", aviso.ESPERANDO_ENVIO)
    assert entrada["anterior"] == ("o aviso da pasta de 18/12/2026 ficou aberto em carga_gravada (2 contratos novos e 0 "
                                   "mudados).")
    assert "Antes deste, o aviso da pasta de 18/12/2026" in entrada["parada"]["linhas"][0]
    # A mesma pasta não abre outro aviso por cima do que já anda.
    aviso.confere("tce_mg", _dia(4), s3, [], caminho)
    assert aviso.abre("tce_mg", "2026-12-22", caminho)["estado"] == aviso.ESPERANDO_CARGA


def test_o_aviso_e_uma_linha_que_cabe_no_lembrete_do_chat_e_diz_como_fechar(caminho):
    """O lembrete mostra no máximo 3 linhas de todos os avisos e corta cada uma em 600 caracteres."""
    erro = "x" * 1000
    for estado, carga in ((aviso.ESPERANDO_ENVIO, None), (aviso.ESPERANDO_CARGA, None),
                          (aviso.GRAVADA, {"quando": "2026-12-18T21:04:00-03:00", "contratos": 9}),
                          (aviso.FALHOU, {"quando": "2026-12-18T21:04:00-03:00", "erro": erro}),
                          (aviso.NAO_RODOU, {"ultima": None})):
        for leitura in ("", erro):
            entrada = {"fonte": "tce_mg", "dia": "2026-12-18", "estado": estado, "carga": carga, "leitura": leitura,
                       "anterior": "o aviso da pasta de 11/12/2026 ficou aberto em carga_gravada (2073 contratos novos "
                                   "e 0 mudados)."}
            linhas = aviso.linhas(entrada)
            assert len(linhas) == 1 and len(linhas[0]) <= aviso.LINHA_MAX, (estado, len(linhas[0]))
            assert "Fecha com: python -m contato.aviso_do_arquivo_novo --fonte tce_mg --fecha." in linhas[0]


def test_o_aviso_do_arquivo_novo_nao_esconde_o_aviso_da_visita_atrasada(caminho, monkeypatch, tmp_path):
    """Com os dois avisos abertos, o lembrete mostra a linha do arquivo novo e as 2 linhas do atraso da visita."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(tce_download, "hoje", lambda: DIA)
    st = {"situacao": "sem_arquivo_novo", "ultima_visita": _dia(-3).isoformat()}
    tce_download.grava_aviso(st, caminho=caminho)
    aviso.abre("tce_mg", "2026-12-15", caminho)
    linhas = _lembrete(tmp_path, caminho, hoje=DIA)
    assert len(linhas) == 3
    assert "mudou no site" in linhas[0] and "há 3 dias" in linhas[1] and "com.bringdata.venda-tce-download" in linhas[2]


# ---------------------------------------------------------------- a prova do aviso de visita atrasada

LEMBRETE_DE_MENTIRA = '''
import datetime, json
AVISOS = None
HOJE = None
def avisos_do_escritorio(data):
    """Como o lembrete do chat: as chaves em ordem, a parada como está, o atraso pela data_base, 3 linhas de 600."""
    avisos = json.load(open(AVISOS, encoding="utf-8"))["avisos"]
    linhas = []
    for chave in sorted(avisos):
        a = avisos[chave]
        parada = a.get("parada")
        if isinstance(parada, dict) and isinstance(parada.get("linhas"), list):
            linhas += [str(x) for x in parada["linhas"]]
            continue
        base, limite, atraso = a.get("data_base"), a.get("avisa_aos_dias"), a.get("linhas_atraso")
        if isinstance(base, str) and isinstance(limite, int) and isinstance(atraso, list):
            dia = datetime.date.fromisoformat(base)
            dias = ((HOJE or datetime.date.today()) - dia).days
            if dias >= limite:
                linhas += [str(x).replace("{dias}", str(dias)).replace("{data}", dia.strftime("%d/%m/%Y")) for x in atraso]
    return [" ".join(x.split())[:600] for x in linhas if x.strip()][:3]
'''


def _lembrete(tmp_path: Path, avisos: Path, hoje: dt.date) -> list[str]:
    """As linhas que o lembrete de mentira mostra, com o dia de hoje fixo."""
    import importlib.util
    arquivo = tmp_path / "lembrete_do_teste.py"
    arquivo.write_text(LEMBRETE_DE_MENTIRA, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("lembrete_do_teste", arquivo)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    modulo.AVISOS, modulo.HOJE = str(avisos), hoje
    return modulo.avisos_do_escritorio({})


@pytest.fixture
def mac(tmp_path, monkeypatch):
    """O estado da visita e o arquivo de avisos numa pasta do teste, com a tarefa do Mac fora do launchd."""
    pasta, avisos = tmp_path / "tce_mg", tmp_path / "avisos" / "ativos.json"
    pasta.mkdir()
    (pasta / "estado.json").write_text(json.dumps({"situacao": "parou_no_teste_de_robo", "ultima_visita": "2026-12-16",
                                                   "envio": {"situacao": "pendente"}}), encoding="utf-8")
    monkeypatch.setenv("TCE_PASTA", str(pasta))
    monkeypatch.setattr(tce_download, "AVISOS", avisos)
    monkeypatch.setattr(prova, "tarefa_carregada", lambda instancia: False)
    lembrete = tmp_path / "lembrete_turno.py"
    lembrete.write_text(LEMBRETE_DE_MENTIRA, encoding="utf-8")
    return pasta, avisos, lembrete


def test_a_prova_atrasa_confere_pelo_lembrete_e_devolve_os_arquivos_byte_a_byte(mac, capsys):
    pasta, avisos, lembrete = mac
    estado_antes = (pasta / "estado.json").read_bytes()
    assert not avisos.exists()
    assert prova.main(["--instancia", "venda", "--lembrete", str(lembrete)]) == 0
    saida = json.loads(capsys.readouterr().out)
    assert saida["passou"] is True and any("há 3 dias" in linha for linha in saida["linhas"])
    assert (pasta / "estado.json").read_bytes() == estado_antes
    assert not avisos.exists() and not (pasta / "prova_do_aviso").exists(), "o que não existia volta a não existir"


def test_a_prova_ligada_fica_ate_o_desliga_e_nao_liga_duas_vezes(mac, capsys):
    pasta, avisos, lembrete = mac
    avisos.parent.mkdir()
    avisos.write_text(json.dumps({"versao": 1, "avisos": {"outro": {"parada": None, "data_base": None}}}), encoding="utf-8")
    antes = {arquivo: arquivo.read_bytes() for arquivo in (pasta / "estado.json", avisos)}
    assert prova.main(["--instancia", "venda", "--liga", "--lembrete", str(lembrete)]) == 0
    capsys.readouterr()
    estado = json.loads((pasta / "estado.json").read_text(encoding="utf-8"))
    assert (estado["situacao"], "envio" in estado) == ("sem_arquivo_novo", False)
    assert set(_avisos(avisos)) == {"outro", tce_download.CHAVE_AVISO}
    assert prova.main(["--instancia", "venda", "--liga", "--lembrete", str(lembrete)]) == 2
    assert "já há uma prova ligada" in json.loads(capsys.readouterr().out)["resultado"]
    assert prova.main(["--instancia", "venda", "--desliga"]) == 0
    assert {arquivo: arquivo.read_bytes() for arquivo in antes} == antes
    assert prova.main(["--instancia", "venda", "--desliga"]) == 2


def test_a_prova_nao_comeca_com_a_tarefa_do_mac_carregada(mac, monkeypatch, capsys):
    pasta, _, lembrete = mac
    monkeypatch.setattr(prova, "tarefa_carregada", lambda instancia: True)
    assert prova.main(["--instancia", "venda", "--lembrete", str(lembrete)]) == 2
    assert "launchd" in json.loads(capsys.readouterr().out)["resultado"]
    assert not (pasta / "prova_do_aviso").exists()


@pytest.mark.skipif(not LEMBRETE_DE_VERDADE.is_file(), reason="o lembrete do chat só existe no Mac do Ramon")
def test_a_prova_passa_pelo_lembrete_de_verdade(mac, capsys):
    assert prova.main(["--instancia", "venda", "--lembrete", str(LEMBRETE_DE_VERDADE)]) == 0
    assert json.loads(capsys.readouterr().out)["passou"] is True
