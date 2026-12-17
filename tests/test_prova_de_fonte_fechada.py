"""O comando que prova a cadeia de uma fonte fechada (contato/prova_de_fonte_fechada.py, 16/12/2026).

O arquivo sai de uma pasta do Mac pelo envio de verdade, chega ao S3 de mentira de tests/fonte_fechada_apoio.py, o job da
nuvem carrega no banco de teste, e o comando segue um contrato até a lista alvo. O arquivo é o recorte de
tests/fixtures/tce_mg/dt=2026-12-11/, com contratos de ouvidoria que o teste acrescenta. Nada fala com a nuvem.
"""
import datetime as dt
import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from contato import db, envio_de_fonte_fechada, prova_de_fonte_fechada, tce_mg, termo_do_contrato
from contato.jobs import carga_fonte_fechada as job
from contato.prova_de_fonte_fechada import EloFaltando, prova
from tests.fonte_fechada_apoio import BALDE, S3Falso, no_balde, pasta_de_download
from tests.test_carga_fonte_fechada import (INVENTADA, _consulta, _rodada, banco_com_mapa, nuvem,  # noqa: F401 - fixtures
                                            segunda_fonte)
from tests.test_tce_mg import CNPJ_PREFEITURA, FIXTURE, IBGE, PACOTE

DIA = "2027-01-08"
OBJETO = "LICENCA DE USO DE SOFTWARE DE OUVIDORIA"
VENCE_LOGO = dt.datetime.now(db.FUSO).date() + dt.timedelta(days=60)  # dentro dos 120 dias da lista alvo
VALE = dt.datetime.now(db.FUSO).date() + dt.timedelta(days=400)


def _troca_no_zip(dados: bytes, fim_do_nome: str, troca) -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(dados)) as de, zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as para:
        for nome in de.namelist():
            corpo = de.read(nome)
            para.writestr(nome, troca(corpo) if nome.endswith(fim_do_nome) else corpo)
    return saida.getvalue()


def _download_com(raiz: Path, contratos: dict[str, dt.date], dia: str = DIA) -> Path:
    """O recorte do teste com um contrato de ouvidoria a mais da prefeitura para cada chave, com o fim da vigência dela."""
    def com_os_novos(csv: bytes) -> bytes:
        linhas = csv.decode("utf-8").splitlines()
        cabecalho = linhas[0].split(";")
        modelo = dict(zip(cabecalho, next(linha for linha in linhas if linha.startswith("4026483;")).split(";")))
        linhas += [";".join({**modelo, "seq_contrato": chave, "dsc_objetocontrato": OBJETO,
                             "dat_fimvigencia": f"{vence:%Y%m%d}"}.values()) for chave, vence in contratos.items()]
        return ("\n".join(linhas) + "\n").encode("utf-8")

    pasta = Path(raiz) / f"dt={dia}"
    pasta.mkdir(parents=True)
    manifesto = json.loads((FIXTURE / "manifesto.json").read_text(encoding="utf-8"))
    for arquivo in manifesto["arquivos"]:
        corpo = (FIXTURE / arquivo["nome"]).read_bytes()
        if arquivo["nome"] == PACOTE.name:
            corpo = _troca_no_zip(corpo, ".zip", lambda cidade: _troca_no_zip(cidade, "contratos.csv", com_os_novos))
        (pasta / arquivo["nome"]).write_bytes(corpo)
        arquivo.update(bytes=len(corpo), sha256=hashlib.sha256(corpo).hexdigest())
    (pasta / "manifesto.json").write_text(json.dumps({**manifesto, "completo": True, "falta": []}), encoding="utf-8")
    return pasta


class BancoQueAnota(tce_mg.DestinoBanco):
    """O banco de teste pelas operações da função do banco, com a lista das operações que o comando pediu."""

    def __init__(self, con):
        super().__init__(con)
        self.pedidas: list[str] = []

    def pedir(self, op, argumentos):
        self.pedidas.append(op)
        return super().pedir(op, argumentos)


@pytest.fixture
def banco(banco_com_mapa):  # noqa: F811 - fixture
    con = db.conectar("venda", banco_com_mapa)
    yield BancoQueAnota(con)
    con.close()


def _envia_e_carrega(url: str, nuvem, pasta: Path, fonte: str = "tce_mg") -> None:  # noqa: F811 - fixture
    envio_de_fonte_fechada.envia(fonte, pasta, nuvem.s3, diz=lambda *_: None)
    assert job.main(_rodada(url, fonte=fonte)) == 0


def _segue(nuvem, banco, pasta: Path, **extras) -> dict:  # noqa: F811 - fixture
    return prova("tce_mg", pasta, nuvem.s3, banco, diz=lambda *_: None, **extras)


def _classifica(banco, classificacao: str, *chaves: str, produto: str = "ouvidoria") -> None:
    """A leitura do objeto, gravada sem dúvida pela operação da função do banco."""
    (termo,) = {linha[0] for linha in banco.con.execute(
        "SELECT termo FROM contrato_potencial WHERE chave_origem = ANY(%s)", (list(chaves),)).fetchall()}
    banco.pedir("classificacoes.gravar", {"classificacoes": [{
        "fonte": "tce_mg", "chave_origem": chave, "produto": produto, "termo": termo, "classificacao": classificacao,
        "em_duvida": False, "motivo": None, "classificada_por": "agente-opus", "versao_do_criterio": "2026-12-13",
        "origem": "leitura_diaria"} for chave in chaves]})


def _muda(banco, sql: str, *valores) -> None:
    with db.escrever(banco.con):
        assert banco.con.execute(sql, valores).rowcount == 1


# ---------------------------------------------------------------- a cadeia inteira

def test_um_contrato_que_so_o_arquivo_novo_tem_e_seguido_do_mac_ate_a_lista_alvo(banco_com_mapa, nuvem, banco, tmp_path):  # noqa: F811
    assert job.main(_rodada(banco_com_mapa)) == 0  # o arquivo de dezembro, que não tem contrato de produto nosso
    pasta = _download_com(tmp_path, {"5000001": VENCE_LOGO})
    _envia_e_carrega(banco_com_mapa, nuvem, pasta)
    falas: list[str] = []
    fatos = prova("tce_mg", pasta, nuvem.s3, banco, diz=falas.append)
    assert fatos["arquivo"] == {"origem": f"s3://{BALDE}/bruto/tce_mg/dt={DIA}", "arquivos": 3,
                                "bytes": sum(p.stat().st_size for p in pasta.iterdir())}
    # A rodada é a última do histórico, a que carregou o arquivo de janeiro. Dos 6 contratos dele, só um é novo.
    ((run_id, itens),) = _consulta(banco_com_mapa, "SELECT run_id, itens FROM "
                                   "historico_de_execucao_dos_programas_com_custo_e_erro ORDER BY id DESC LIMIT 1")
    assert (fatos["rodada"]["run_id"], fatos["rodada"]["itens"], itens) == (run_id, 1, 1)
    assert fatos["contrato"] == {
        "chave_origem": "5000001", "produto": "ouvidoria", "cnpj_do_orgao": CNPJ_PREFEITURA,
        "orgao": "MUNICIPIO DE NATERCIA", "municipio": "Natércia", "uf": "MG", "objeto": OBJETO,
        "assinada_em": "2026-07-13", "vigencia_inicio": "2026-07-13", "vigencia_fim": VENCE_LOGO.isoformat(),
        "valor_final": fatos["contrato"]["valor_final"], "situacao": "vence", "coluna_na_lista_alvo": "em_duvida",
        "entrou_nesta_rodada": True}
    assert fatos["tentados"] == []
    assert [fala[:2] for fala in falas] == ["1.", "2.", "3.", "4.", "5."]
    # O comando só pede as três operações de leitura.
    assert set(banco.pedidas) == {"consulta.ler", "situacao_do_orgao.consultar", "situacao_do_orgao.orgaos_com_potencial"}


def test_o_contrato_que_entrou_naquela_rodada_vem_antes_e_o_antigo_pode_ser_pedido(banco_com_mapa, nuvem, banco, tmp_path):  # noqa: F811
    _envia_e_carrega(banco_com_mapa, nuvem, _download_com(tmp_path, {"5000002": VENCE_LOGO}, "2026-12-12"))
    _muda(banco, "UPDATE publicacao SET lido_em = '2026-12-12T10:00:00-03:00' WHERE chave_origem = '5000002'")
    pasta = _download_com(tmp_path, {"5000001": VENCE_LOGO - dt.timedelta(days=30), "5000002": VENCE_LOGO})
    _envia_e_carrega(banco_com_mapa, nuvem, pasta)
    contrato = _segue(nuvem, banco, pasta)["contrato"]
    assert (contrato["chave_origem"], contrato["entrou_nesta_rodada"]) == ("5000001", True)
    # O 5000002 veio igual na segunda pasta, a carga não o regravou, e mesmo assim a prova o segue quando ele é pedido.
    _muda(banco, "UPDATE publicacao SET atualizado_em = '2026-12-12T10:00:00-03:00' WHERE chave_origem = '5000002'")
    contrato = _segue(nuvem, banco, pasta, contrato="5000002")["contrato"]
    assert (contrato["chave_origem"], contrato["entrou_nesta_rodada"]) == ("5000002", False)


def test_a_carga_que_parou_no_meio_e_provada_pela_rodada_que_a_terminou(banco_com_mapa, nuvem, banco, tmp_path):  # noqa: F811
    """Uma cidade da mesma data entrou antes, na rodada que caiu, e a rodada ok só gravou a última."""
    pasta = _download_com(tmp_path, {"5000001": VENCE_LOGO})
    _envia_e_carrega(banco_com_mapa, nuvem, pasta)
    _muda(banco, "INSERT INTO progresso_da_leitura_por_data_e_fonte (fonte, lista, pedaco, etapa, dia, total_fonte, "
                 "total_gravado, primeira_leitura_em, lido_em) VALUES ('tce_mg', 'contrato/2026', '3100104', 'contrato', "
                 "%s, 1, 1, '2026-12-01T21:00:00-03:00', '2026-12-01T21:00:00-03:00')", DIA)
    fatos = _segue(nuvem, banco, pasta)
    assert (fatos["contrato"]["chave_origem"], fatos["rodada"]["linhas_do_progresso"]) == ("5000001", 2)


# ---------------------------------------------------------------- a cadeia quebrada, elo por elo

def test_a_prova_para_no_primeiro_elo_que_falta(banco_com_mapa, nuvem, banco, tmp_path):  # noqa: F811
    pasta = _download_com(tmp_path, {"5000001": VENCE_LOGO})
    with pytest.raises(EloFaltando, match=r"o arquivo não chegou ao S3: .*contrato\.zip não está em s3://"):
        _segue(nuvem, banco, pasta)
    nuvem.s3.objetos.update(no_balde("tce_mg", pasta))  # subiu à mão, sem o hash que o envio manda
    with pytest.raises(EloFaltando, match="está no S3 sem o hash, porque não subiu pelo envio"):
        _segue(nuvem, banco, pasta)
    nuvem.s3.hashes = {chave: "0" * 64 for chave in nuvem.s3.objetos}
    with pytest.raises(EloFaltando, match="no S3 não é o do Mac: .*, e o hash é outro"):
        _segue(nuvem, banco, pasta)
    nuvem.s3 = S3Falso()
    envio_de_fonte_fechada.envia("tce_mg", pasta, nuvem.s3, diz=lambda *_: None)
    with pytest.raises(EloFaltando, match=f"não tem a data {DIA}: a nuvem ainda não carregou esse arquivo, ou uma pasta mais"):
        _segue(nuvem, banco, pasta)
    tce_mg.carregar(str(pasta), banco, diz=lambda *_: None)  # entrou na base à mão, sem rodada no histórico
    with pytest.raises(EloFaltando, match="nenhuma rodada ok de carga_fonte_fechada cobre esse horário"):
        _segue(nuvem, banco, pasta)
    assert job.main(_rodada(banco_com_mapa, "--de-novo")) == 0
    assert _segue(nuvem, banco, pasta)["contrato"]["chave_origem"] == "5000001"


def test_sem_contrato_de_produto_nosso_a_prova_diz_que_nao_ha_o_que_seguir(banco_com_mapa, nuvem, banco):  # noqa: F811
    assert job.main(_rodada(banco_com_mapa)) == 0
    with pytest.raises(EloFaltando, match="nenhum contrato que a rodada gravou está na tabela comum com a fonte tce_mg"):
        _segue(nuvem, banco, FIXTURE)
    with pytest.raises(EloFaltando, match="o contrato 4026477 não está na tabela comum com a fonte tce_mg"):
        _segue(nuvem, banco, FIXTURE, contrato="4026477")


def test_o_contrato_que_a_leitura_deu_como_fora_vai_para_o_fim_da_fila_e_pedido_sai_com_o_motivo(banco_com_mapa, nuvem,  # noqa: F811
                                                                                             banco, tmp_path):
    pasta = _download_com(tmp_path, {"5000001": VENCE_LOGO, "5000002": VENCE_LOGO})
    _envia_e_carrega(banco_com_mapa, nuvem, pasta)
    _muda(banco, "UPDATE publicacao SET lido_em = '2026-12-12T10:00:00-03:00' WHERE chave_origem = '5000002'")
    assert _segue(nuvem, banco, pasta)["contrato"]["chave_origem"] == "5000001"
    _classifica(banco, "fora", "5000001")
    fatos = _segue(nuvem, banco, pasta)
    assert (fatos["contrato"]["chave_origem"], fatos["tentados"]) == ("5000002", [])
    with pytest.raises(EloFaltando, match="- 5000001 .ouvidoria.: ele não explica a situação do órgão em ouvidoria: vence"):
        _segue(nuvem, banco, pasta, contrato="5000001")


def test_o_contrato_que_nao_chega_a_lista_sai_em_tentados_e_a_prova_tenta_o_seguinte(banco_com_mapa, nuvem, banco,  # noqa: F811
                                                                                   tmp_path):
    """O 5000001 cita dois produtos. O órgão já tem o atendimento, pelo 5000002, e a prova segue pela ouvidoria."""
    pasta = _download_com(tmp_path, {"5000001": VENCE_LOGO, "5000002": VALE})
    _envia_e_carrega(banco_com_mapa, nuvem, pasta)
    _muda(banco, "UPDATE contrato_potencial SET produto = 'atendimento' WHERE chave_origem = '5000002'")
    _muda(banco, "INSERT INTO contrato_potencial (fonte, chave_origem, produto, termo, evidencia, marcada_em) "
                 "SELECT fonte, chave_origem, 'atendimento', termo, evidencia, marcada_em FROM contrato_potencial "
                 "WHERE chave_origem = '5000001'")
    _classifica(banco, "produto_nosso", "5000002", produto="atendimento")
    fatos = _segue(nuvem, banco, pasta)
    assert (fatos["contrato"]["chave_origem"], fatos["contrato"]["produto"]) == ("5000001", "ouvidoria")
    assert fatos["tentados"] == [{"contrato": "5000001", "produto": "atendimento",
                                  "motivo": "ele não explica a situação do órgão em atendimento: tem"}]


def test_a_prova_so_termina_bem_com_o_orgao_na_propria_lista_alvo(banco_com_mapa, nuvem, banco, tmp_path, monkeypatch):  # noqa: F811
    pasta = _download_com(tmp_path, {"5000001": VENCE_LOGO})
    _envia_e_carrega(banco_com_mapa, nuvem, pasta)
    pede = banco.pedir
    monkeypatch.setattr(banco, "pedir", lambda op, argumentos: (
        {"orgaos": []} if op == "situacao_do_orgao.orgaos_com_potencial" else pede(op, argumentos)))
    with pytest.raises(EloFaltando, match="- 5000001 .ouvidoria.: o órgão não está na lista alvo com ouvidoria em em_duvida"):
        _segue(nuvem, banco, pasta)


def test_a_prova_compara_a_tabela_comum_com_o_arquivo_do_mac(banco_com_mapa, nuvem, banco, tmp_path):  # noqa: F811
    pasta = _download_com(tmp_path, {"5000001": VENCE_LOGO})
    _envia_e_carrega(banco_com_mapa, nuvem, pasta)
    _muda(banco, "UPDATE publicacao SET valor_final = valor_final + 1 WHERE chave_origem = '5000001'")
    with pytest.raises(EloFaltando, match="não dizem a mesma coisa do contrato 5000001 em: valor_final$"):
        _segue(nuvem, banco, pasta)
    _muda(banco, "UPDATE contrato_potencial SET chave_origem = '4026477' WHERE chave_origem = '5000001'")
    _muda(banco, "UPDATE publicacao SET ano_do_exercicio = 2025 WHERE chave_origem = '4026477'")
    with pytest.raises(EloFaltando, match="o contrato 4026477 está na tabela comum e não está no arquivo do Mac"):
        _segue(nuvem, banco, pasta)


def test_o_contrato_que_so_veio_em_aditivo_fica_fora_da_escolha_porque_o_arquivo_nao_tem_o_original(
        banco_com_mapa, nuvem, banco, tmp_path):  # noqa: F811
    """16/12/2026: a linha dele na tabela comum não tem par no arquivo, e o elo 3 pararia a prova com a cadeia inteira."""
    pasta = _download_com(tmp_path, {"5000001": VENCE_LOGO, "5000002": VENCE_LOGO})
    _envia_e_carrega(banco_com_mapa, nuvem, pasta)
    assert _segue(nuvem, banco, pasta)["contrato"]["chave_origem"] == "5000001"
    _muda(banco, "UPDATE publicacao SET tipo = %s WHERE chave_origem = '5000001'", termo_do_contrato.SEM_O_ORIGINAL)
    fatos = _segue(nuvem, banco, pasta)
    assert (fatos["contrato"]["chave_origem"], fatos["tentados"]) == ("5000002", [])
    with pytest.raises(EloFaltando, match="o contrato 5000001 não está na tabela comum .*, com o contrato original"):
        _segue(nuvem, banco, pasta, contrato="5000001")


def test_o_orgao_que_ja_tem_o_produto_nao_esta_na_lista_alvo_e_a_prova_diz(banco_com_mapa, nuvem, banco, tmp_path):  # noqa: F811
    """O 5000002 vale por mais de 120 dias e a leitura confirmou o produto: o órgão já tem, e o 5000001 não põe ele na
    lista alvo."""
    pasta = _download_com(tmp_path, {"5000001": VENCE_LOGO, "5000002": VALE})
    _envia_e_carrega(banco_com_mapa, nuvem, pasta)
    _classifica(banco, "produto_nosso", "5000001", "5000002")
    with pytest.raises(EloFaltando, match="- 5000001 .ouvidoria.: ele não explica a situação do órgão em ouvidoria: tem"):
        _segue(nuvem, banco, pasta)


# ---------------------------------------------------------------- qualquer fonte fechada

def test_a_segunda_fonte_fechada_e_provada_pelo_mesmo_comando(banco_com_mapa, nuvem, banco, segunda_fonte, tmp_path):  # noqa: F811
    pasta = pasta_de_download(tmp_path / INVENTADA, "2027-01-12", {"contratos.txt": (
        f"78|{CNPJ_PREFEITURA}|papel|{VENCE_LOGO}\n77|{CNPJ_PREFEITURA}|software de ouvidoria|{VENCE_LOGO}\n").encode()})
    _envia_e_carrega(banco_com_mapa, nuvem, pasta, INVENTADA)
    fatos = prova(INVENTADA, pasta, nuvem.s3, banco, diz=lambda *_: None)
    assert fatos["arquivo"]["origem"] == f"s3://{BALDE}/bruto/{INVENTADA}/dt=2027-01-12"
    contrato = fatos["contrato"]
    assert (contrato["chave_origem"], contrato["objeto"], contrato["cnpj_do_orgao"], contrato["coluna_na_lista_alvo"]) == (
        "77", "software de ouvidoria", CNPJ_PREFEITURA, "em_duvida")


def test_o_leitor_do_tribunal_devolve_o_contrato_do_arquivo_igual_ao_da_tabela_comum(banco_com_mapa, nuvem):  # noqa: F811
    assert job.main(_rodada(banco_com_mapa)) == 0
    campos = ("objeto", "assinada_em", "vigencia_inicio", "vigencia_fim", "valor_final")
    linhas = _consulta(banco_com_mapa, f"SELECT chave_origem, ibge, ano_do_exercicio, {', '.join(campos)} FROM publicacao")
    assert len(linhas) == 5
    for chave, ibge, ano, *valores in linhas:
        linha = {"chave_origem": chave, "ibge": ibge, "ano_do_exercicio": ano}
        assert tce_mg.contrato_no_arquivo(str(FIXTURE), linha) == dict(zip(campos, valores))
    certa = {"chave_origem": "3979694", "ibge": IBGE, "ano_do_exercicio": 2026}
    for errada in ({"chave_origem": "1"}, {"ibge": "3100104"}, {"ano_do_exercicio": 2025}):
        assert tce_mg.contrato_no_arquivo(str(FIXTURE), {**certa, **errada}) is None


# ---------------------------------------------------------------- o comando

def test_o_comando_diz_onde_a_cadeia_parou_e_no_fim_mostra_os_fatos(banco_com_mapa, nuvem, banco, tmp_path, capsys,  # noqa: F811
                                                                  monkeypatch):
    monkeypatch.setattr(prova_de_fonte_fechada, "S3PeloAws", lambda balde, perfil: nuvem.s3)
    monkeypatch.setattr(prova_de_fonte_fechada, "DestinoLambda", lambda perfil: banco)
    assert prova_de_fonte_fechada.main(["--fonte", "tce_mg", "--pasta", str(tmp_path / "dt=2027-02-08")]) == 1
    assert capsys.readouterr().out.startswith("A prova não terminou, e o que falta da cadeia não foi conferido: ")
    pasta = _download_com(tmp_path, {"5000001": VENCE_LOGO})
    argv = ["--fonte", "tce_mg", "--pasta", str(pasta)]
    assert prova_de_fonte_fechada.main(argv) == 1
    assert capsys.readouterr().out.startswith("A cadeia parou aqui: o arquivo não chegou ao S3: ")
    _envia_e_carrega(banco_com_mapa, nuvem, pasta)
    capsys.readouterr()
    assert prova_de_fonte_fechada.main([*argv, "--contrato", "5000001"]) == 0
    saida = capsys.readouterr().out
    assert json.loads(saida[saida.index("{"):])["contrato"]["chave_origem"] == "5000001"

    def nao_responde(op, argumentos):
        raise RuntimeError(f"{op}: a funcao nao respondeu: Sandbox.Timedout")

    monkeypatch.setattr(banco, "pedir", nao_responde)  # o limite de 15 s da função não é um elo que falta
    assert prova_de_fonte_fechada.main(argv) == 1
    assert "A prova não terminou, e o que falta da cadeia não foi conferido: consulta.ler: a funcao nao respondeu" in (
        capsys.readouterr().out)
    with pytest.raises(SystemExit):
        prova_de_fonte_fechada.main(["--fonte", "tce_sp", "--pasta", str(pasta)])
