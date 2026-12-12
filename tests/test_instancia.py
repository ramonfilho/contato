"""A instância (roadmap 1.4): a guarda recusa o banco da outra, o job vazio grava runs (e a visão heartbeat lê) sem
chamar modelo, o PAUSADO faz o job sair sem fazer nada, e o portão do limite responde antes de todo
modelo. Nenhum nome de teste cita uma instância, porque o caminho do tmp_path leva o nome do teste e a
guarda leria a palavra. Desde 05/11/2026 (fase 1 do porte) o banco é a URL do Postgres de teste (fixture banco_url)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

from contato import __version__, config, db, guarda, heartbeat, limite
from contato.jobs import base, vazio

URL_QUE_CITA_A_VENDA = "postgresql://127.0.0.1:5499/venda"
URL_QUE_CITA_O_PARTIDO = "postgresql://127.0.0.1:5499/partido"

# A guarda (contato/guarda.py)


def test_guarda_recusa_destino_da_outra(tmp_path):
    with pytest.raises(guarda.BancoErrado):
        guarda.conferir_destino("venda", URL_QUE_CITA_O_PARTIDO)
    with pytest.raises(guarda.BancoErrado):
        guarda.conferir_destino("partido", "postgresql://contato:" + "x@host:5432/contato?options=-c%20search_path%3Dvenda")
    with pytest.raises(guarda.BancoErrado):
        guarda.conferir_destino("partido", "host=h dbname=venda")
    with pytest.raises(guarda.BancoErrado):
        guarda.conferir_destino("venda", str(tmp_path / "venda.db"))  # caminho de arquivo nao e destino de Postgres
    assert guarda.conferir_destino("venda", URL_QUE_CITA_A_VENDA) == URL_QUE_CITA_A_VENDA
    assert guarda.conferir_destino("venda", "host=h dbname=contato") == "host=h dbname=contato"


def test_guarda_recusa_pasta_da_outra(tmp_path):
    with pytest.raises(guarda.BancoErrado):
        guarda.conferir_pasta("venda", tmp_path / "partido")
    with pytest.raises(guarda.BancoErrado):
        guarda.conferir_pasta("partido", "~/sistemas/venda/logs")
    assert guarda.conferir_pasta("venda", tmp_path / "venda") == tmp_path / "venda"
    assert guarda.conferir_pasta("venda", "~/sistemas/venda/logs") == Path("~/sistemas/venda/logs").expanduser()


def test_guarda_nao_mostra_a_senha_ao_recusar():
    with pytest.raises(guarda.BancoErrado) as erro:
        guarda.conferir_destino("venda", "postgresql://contato:" + "segredo123@host:5432/partido")
    assert "segredo123" not in str(erro.value)
    assert "***" in str(erro.value)


def test_guarda_recusa_ambiente_da_outra():
    with pytest.raises(guarda.BancoErrado):
        guarda.conferir_ambiente("partido", {"CONTATO_BANCO": URL_QUE_CITA_A_VENDA})
    with pytest.raises(guarda.BancoErrado):
        guarda.conferir_ambiente("partido", {"CONTATO_VENDA_ANTHROPIC": "x"})
    with pytest.raises(guarda.BancoErrado):
        guarda.conferir_ambiente("partido", {"CONTATO_VENDA_BANCO_URL": "x"})
    guarda.conferir_ambiente("partido", {"CONTATO_BANCO": URL_QUE_CITA_O_PARTIDO, "HOME": "/x/venda"})
    guarda.conferir_ambiente("venda", {})


def test_guarda_recusa_banco_reivindicado_pela_outra(novo_banco_url):
    url = novo_banco_url()
    db.conectar("venda", url).close()
    with pytest.raises(guarda.BancoErrado):
        guarda.conferir("partido", url)
    assert guarda.conferir("venda", url) == url
    vazio_url = novo_banco_url()
    assert guarda.conferir("partido", vazio_url) == vazio_url


def test_guarda_banco_sem_meta_nao_tem_dona(banco_url):
    con = db.abrir(banco_url)
    con.execute("CREATE TABLE x (id INTEGER)")
    assert guarda.dona_do_banco(con) is None
    assert guarda.conferir_banco(con, "venda") is None
    assert guarda.destino_de(con).startswith("postgresql://")
    con.close()
    crua = psycopg.connect(banco_url, autocommit=True)  # sem o destino guardado, o endereco vem da propria conexao
    assert guarda.destino_de(crua).startswith("postgresql://") and "contato_teste" in guarda.destino_de(crua)
    crua.close()


def test_guarda_instancia_desconhecida():
    with pytest.raises(guarda.BancoErrado):
        guarda.outras("outra")


def test_guarda_linha_de_comando(banco_url, capsys):
    db.conectar("venda", banco_url).close()
    assert guarda.main(["venda", banco_url]) == 0
    assert "ok:" in capsys.readouterr().out
    assert guarda.main(["partido", banco_url]) == 3
    assert "RECUSADO" in capsys.readouterr().err
    assert guarda.main(["venda"]) == 2
    assert "uso:" in capsys.readouterr().err
    assert guarda.main(["venda", "postgresql://127.0.0.1:1/fora_do_ar"]) == 3
    assert "RECUSADO" in capsys.readouterr().err


def test_db_continua_expondo_a_guarda():
    assert db.BancoErrado is guarda.BancoErrado
    with pytest.raises(db.BancoErrado):
        db.guarda_destino("venda", URL_QUE_CITA_O_PARTIDO)


# A configuração por instância: o prefixo do launchd


@pytest.mark.parametrize("nome", config.INSTANCIAS)
def test_prefixo_do_launchd_por_instancia(nome):
    cfg = config.carregar(nome)
    assert cfg.prefixo_launchd == f"com.bringdata.{nome}"
    assert cfg.rotulo_launchd("batimento") == f"com.bringdata.{nome}-batimento"


# O job vazio (contato/jobs/vazio.py) e o molde (contato/jobs/base.py)


def test_job_vazio_grava_runs_e_heartbeat(banco_url, capsys):
    assert vazio.main(["--instancia", "venda", "--banco", banco_url]) == 0
    assert "[vazio] ok" in capsys.readouterr().out
    con = db.conectar("venda", banco_url)
    run = con.execute("SELECT * FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()
    assert run["job"] == "vazio"
    assert "instancia" not in dict(run)  # a dona do banco mora em meta, uma vez só
    assert run["estado"] == "ok"
    assert run["versao"] == f"v{__version__}"
    assert run["itens"] == 0
    assert run["modelo"] is None
    assert run["custo_usd"] == 0
    assert run["fim"] is not None
    batimento = heartbeat.ler(con, "vazio", "venda")
    assert batimento["ultima_ok"] is not None
    assert batimento["ultima_falha"] is None
    assert batimento["falhas_seguidas"] == 0
    assert heartbeat.do_dia(con, "vazio", "venda", batimento["ultima_ok"][:10])
    assert not heartbeat.do_dia(con, "vazio", "venda", "1999-01-01")
    assert heartbeat.ler(con, "outro", "venda") is None
    con.close()


def test_job_vazio_duas_rodadas_uma_linha_de_heartbeat(banco_url):
    assert vazio.main(["--instancia", "venda", "--banco", banco_url]) == 0
    assert vazio.main(["--instancia", "venda", "--banco", banco_url]) == 0
    con = db.conectar("venda", banco_url)
    assert con.execute("SELECT COUNT(*) FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()[0] == 2
    assert con.execute("SELECT COUNT(*) FROM heartbeat").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(DISTINCT run_id) FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()[0] == 2
    con.close()


def test_job_recusa_banco_da_outra_no_ambiente(banco_url, monkeypatch, capsys):
    monkeypatch.setenv("CONTATO_BANCO", URL_QUE_CITA_A_VENDA)
    assert vazio.main(["--instancia", "partido", "--banco", banco_url]) == 3
    assert "RECUSADO" in capsys.readouterr().err
    con = db.abrir(banco_url)
    assert guarda.dona_do_banco(con) is None  # nada foi gravado no esquema
    con.close()


def test_job_recusa_pela_linha_de_comando(banco_url):
    """O aceite da 1.4: python -m contato.jobs.vazio --instancia partido recusa com o banco da venda no ambiente."""
    ambiente = {**os.environ, "CONTATO_BANCO": URL_QUE_CITA_A_VENDA}
    comando = [sys.executable, "-m", "contato.jobs.vazio", "--instancia", "partido", "--banco", banco_url]
    proc = subprocess.run(comando, env=ambiente, capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 3, proc.stderr
    assert "RECUSADO" in proc.stderr


def test_job_pausado_sai_sem_fazer_nada(banco_url, capsys):
    """A pausa e a chave pausado em meta (python -m contato.db pausar): o job abre o banco, ve a pausa e sai
    sem gravar runs. Retomar devolve o job ao normal."""
    con = db.conectar("venda", banco_url)
    db.pausar(con, "viagem ate 30/10")
    assert vazio.main(["--instancia", "venda", "--banco", banco_url]) == 0
    assert "PAUSADO (viagem ate 30/10)" in capsys.readouterr().out
    assert con.execute("SELECT COUNT(*) FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()[0] == 0
    db.retomar(con)
    assert vazio.main(["--instancia", "venda", "--banco", banco_url]) == 0
    assert con.execute("SELECT COUNT(*) FROM historico_de_execucao_dos_programas_com_custo_e_erro").fetchone()[0] == 1
    assert db.main(["pausar", "venda"]) == 2 and db.main(["retomar", "venda", "x"]) == 2
    con.close()


def test_job_com_corpo_que_falha_grava_falhou_e_soma_falhas(banco_url, capsys):
    def quebra(cfg, con):
        raise RuntimeError("boom")

    argv = ["--instancia", "venda", "--banco", banco_url]
    assert base.executar("teste", quebra, argv) == 1
    assert "boom" in capsys.readouterr().err
    assert base.executar("teste", quebra, argv) == 1
    con = db.conectar("venda", banco_url)
    estados = [linha[0] for linha in con.execute("SELECT estado FROM historico_de_execucao_dos_programas_com_custo_e_erro ORDER BY id").fetchall()]
    assert estados == ["falhou", "falhou"]
    assert "boom" in con.execute("SELECT erro FROM historico_de_execucao_dos_programas_com_custo_e_erro ORDER BY id LIMIT 1").fetchone()[0]
    batimento = heartbeat.ler(con, "teste", "venda")
    assert batimento["falhas_seguidas"] == 2
    assert batimento["ultima_falha"] is not None
    assert batimento["ultima_ok"] is None
    con.close()
    assert base.executar("teste", lambda cfg, con: 3, argv) == 0
    con = db.conectar("venda", banco_url)
    batimento = heartbeat.ler(con, "teste", "venda")
    assert batimento["falhas_seguidas"] == 0
    assert batimento["ultima_ok"] is not None
    assert con.execute("SELECT itens FROM historico_de_execucao_dos_programas_com_custo_e_erro ORDER BY id DESC LIMIT 1").fetchone()[0] == 3
    con.close()


def test_job_sem_instancia_e_recusado():
    with pytest.raises(SystemExit):
        vazio.main([])
    with pytest.raises(SystemExit):
        vazio.main(["--instancia", "outra"])


# O portão do limite (contato/limite.py)


def _gestor_falso(tmp_path, corpo: str):
    caminho = tmp_path / "limite.py"
    caminho.write_text(corpo, encoding="utf-8")
    return caminho


def test_limite_ok_libera(tmp_path):
    caminho = _gestor_falso(tmp_path, "import json\nprint(json.dumps({'situacao': 'ok', 'motivo': ''}))\n")
    assert limite.pode_chamar_modelo("teste", caminho) == (True, "")
    assert limite.status(caminho)["situacao"] == "ok"


def test_limite_acima_segura(tmp_path):
    corpo = "import json\nprint(json.dumps({'situacao': 'acima', 'motivo': 'uso em 25%, e o teto de hoje e 20%'}))\n"
    pode, motivo = limite.pode_chamar_modelo("teste", _gestor_falso(tmp_path, corpo))
    assert pode is False
    assert "teto de hoje" in motivo
    assert "[teste]" in motivo


def test_limite_sem_leitura_segura(tmp_path):
    corpo = "import json\nprint(json.dumps({'situacao': 'sem_leitura', 'motivo': ''}))\n"
    pode, motivo = limite.pode_chamar_modelo("teste", _gestor_falso(tmp_path, corpo))
    assert pode is False
    assert "sem_leitura" in motivo


def test_limite_ausente_segura(tmp_path):
    pode, motivo = limite.pode_chamar_modelo("teste", tmp_path / "nao_existe.py")
    assert pode is False
    assert "nao encontrado" in motivo


def test_limite_saida_invalida_segura(tmp_path):
    pode, motivo = limite.pode_chamar_modelo("teste", _gestor_falso(tmp_path, "print('isto nao e json')\n"))
    assert pode is False
    assert "nao e JSON" in motivo
    pode, motivo = limite.pode_chamar_modelo("teste", _gestor_falso(tmp_path, "import sys\nsys.exit(4)\n"))
    assert pode is False
    assert "codigo 4" in motivo
    pode, motivo = limite.pode_chamar_modelo("teste", _gestor_falso(tmp_path, "print('[1, 2]')\n"))
    assert pode is False
    assert "situacao" in motivo


def test_limite_de_verdade_responde_json_quando_existe():
    """No Mac dele o gestor existe e responde. Fora dele (CI) o portão fecha com o motivo."""
    pode, motivo = limite.pode_chamar_modelo("teste")
    if limite.CAMINHO.exists():
        dados = limite.status()
        assert dados["situacao"] in ("ok", "acima", "sem_leitura")
        assert pode is (dados["situacao"] == "ok")
    else:
        assert pode is False
        assert "nao encontrado" in motivo
    assert json.dumps({"pode": pode})
