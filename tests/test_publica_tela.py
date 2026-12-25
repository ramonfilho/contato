"""O que o scripts/publica.py mostra e grava (23/12/2026): o arquivo de cada rodada, o aviso do que está esperando e a frase do
Ctrl+C. A publicação é de mentira, e nenhum teste chama a nuvem nem escreve na pasta de verdade."""
import os
import re
import signal
import subprocess
import sys
import textwrap
import time

import pytest

from tests.test_publica import (HORA0, RAIZ, Mundo, Resposta, _vez_da_contagem_do_teste,  # noqa: F401
                                publica, rodada_do_leitor, rodadas_gh)
from tests.test_publica_contagem import linhas
from tests.vizinhos import TempoDoModulo


class MundoLento(Mundo):
    """O mundo de mentira em que o comando escolhido demora de verdade, ou recebe um Ctrl+C."""

    def __init__(self, comeco=(), demora_s=0.0, ctrl_c=False, vez=1, **kw):
        super().__init__(**kw)
        self.comeco, self.demora_s, self.ctrl_c, self.falta = tuple(comeco), demora_s, ctrl_c, vez

    def __call__(self, args):
        r = super().__call__(args)
        if self.comeco and " ".join(self.comeco) in " ".join(str(a) for a in args):
            self.falta -= 1
            if self.falta == 0:
                time.sleep(self.demora_s)
                if self.ctrl_c:
                    raise KeyboardInterrupt
        return r


def na_tela(mundo, *opcoes):
    """Roda o programa como no terminal, sem o escreve do teste: a saída vai para a tela e para o arquivo da rodada."""
    def dorme(segundos):
        mundo.relogio += segundos

    return publica.publica(["60", *opcoes], roda=mundo, agora=lambda: mundo.relogio, dorme=dorme,
                           relogio=lambda: HORA0 + mundo.relogio)


def arquivos():
    return sorted(publica.PASTA_DAS_RODADAS.glob("*.txt"))


# ---------------------------------------------------------------- o arquivo da rodada


def test_a_rodada_grava_tudo_o_que_a_tela_mostra_com_a_hora_em_cada_linha(capsys):
    assert na_tela(Mundo(arquivos=["docs/x.md"])) == publica.CERTO
    tela = capsys.readouterr().out.splitlines()
    (arquivo,) = arquivos()
    assert re.fullmatch(r"pacote-60_\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d\.txt", arquivo.name)
    gravadas = arquivo.read_text(encoding="utf-8").splitlines()
    assert all(re.match(r"\d\d:\d\d:\d\d ", linha) for linha in gravadas)
    sem_hora = [linha[9:] for linha in gravadas]
    assert sem_hora[1:-1] == tela and str(arquivo) in tela[0]
    assert "comando: python3 " in sem_hora[0] and sem_hora[-1] == "O programa terminou com a saída 0."


def test_a_linha_esta_no_arquivo_antes_de_o_programa_terminar(capsys):
    vistas = []

    class Olha(Mundo):
        def __call__(self, args):
            if [str(a) for a in args[:3]] == ["gh", "pr", "merge"]:
                vistas.append(arquivos()[0].read_text(encoding="utf-8"))
            return super().__call__(args)

    assert na_tela(Olha(arquivos=["docs/x.md"])) == publica.CERTO
    assert "verde e terminada" in vistas[0]


def test_duas_rodadas_no_mesmo_segundo_tem_um_arquivo_cada(capsys):
    registros = [publica.Registro("60") for _ in range(3)]
    assert len({r.caminho for r in registros}) == 3
    for r in registros:
        r.fecha()


def test_pasta_que_nao_se_grava_avisa_e_a_publicacao_segue(tmp_path, monkeypatch, capsys):
    (tmp_path / "ocupado").write_text("um arquivo no lugar da pasta")
    monkeypatch.setattr(publica, "PASTA_DAS_RODADAS", tmp_path / "ocupado" / "rodadas")
    assert na_tela(Mundo(arquivos=["docs/x.md"])) == publica.CERTO
    assert "não pôde ser gravado" in capsys.readouterr().out


def test_disco_que_enche_no_meio_avisa_uma_vez_e_segue(capsys):
    registro = publica.Registro("60")

    class Cheio:
        def write(self, _):
            raise OSError(28, "No space left on device")

    registro._arquivo.close()
    registro._arquivo = Cheio()
    registro.escreve("primeira")
    registro.escreve("segunda")
    tela = capsys.readouterr().out
    assert "primeira" in tela and "segunda" in tela and tela.count("não pôde ser gravado") == 1


# Todo valor abaixo é inventado. O que casa com a trava de segredo da CI vem em dois pedaços, como nos outros testes.
@pytest.mark.parametrize("texto, segredo", [
    ("falhou em postgresql://dono:" + "s3nhaDoBanco@host/contato", "s3nhaDoBanco"),
    ("https://usuario:abc123@exemplo.com/x", "abc123"),
    ("Authorization: Bearer abcdefgh.12345", "abcdefgh.12345"),
    ("GET /1/cards?key=chavecurta&token=tokencurto", "tokencurto"),
    ("GET /1/cards?key=chavecurta&token=tokencurto", "chavecurta"),
    ('{"password": "s3nha com espaço"}', "s3nha com espaço"),
    ("senha" + "=segredo1", "segredo1"),
    ("aws_secret_access_key = abc/def+ghi", "abc/def+ghi"),
    ("a chave AKIAIOSFODNN7EXAMPLE", "AKIAIOSFODNN7EXAMPLE"),
    ("token ghp_" + "a1" * 10, "ghp_"),
    ("sk-" + "ant-" + "b2" * 12, "b2b2"),
    ("solto " + "c3" * 20, "c3c3"),
    ("valor-da-variavel-de-ambiente", "valor-da-variavel"),
])
def test_senha_chave_e_token_nunca_vao_para_o_arquivo(texto, segredo, monkeypatch, capsys):
    monkeypatch.setenv("UM_TOKEN_QUALQUER", "valor-da-variavel-de-ambiente")
    registro = publica.Registro("60")
    registro.escreve(texto)
    registro.fecha()
    gravado = registro.caminho.read_text(encoding="utf-8")
    assert segredo not in gravado and "[oculto]" in gravado


def test_o_link_do_github_e_as_contagens_ficam_no_arquivo():
    frase = ("A rodada de publicação é https://github.com/ramonfilho/contato/actions/runs/48266727504. A tabela publicacao "
             "tinha 70230 linhas antes e tem 76081 depois.")
    assert publica.sem_credencial_no_arquivo(frase) == frase


def test_erro_que_derruba_o_programa_vai_para_o_arquivo(capsys):
    class Quebra(Mundo):
        def __call__(self, args):
            if [str(a) for a in args[:3]] == ["gh", "pr", "merge"]:
                raise ZeroDivisionError("defeito de teste")
            return super().__call__(args)

    with pytest.raises(ZeroDivisionError):
        na_tela(Quebra(arquivos=["docs/x.md"]))
    texto = arquivos()[0].read_text(encoding="utf-8")
    assert "defeito de teste" in texto and "caiu com o erro acima" in texto


# ---------------------------------------------------------------- o aviso do que está esperando


def test_o_silencio_nunca_passa_de_30_s():
    assert publica.AVISO_A_CADA_S < 30


@pytest.mark.parametrize("opcoes, comeco, trecho", [
    ({}, ("aws", "lambda", "invoke"), "Esperando a contagem das tabelas na nuvem, há"),
    ({}, ("espera_ci.py",), "Esperando os testes da PR 60 no GitHub, há"),
    ({}, ("--commit",), "Esperando a publicação no GitHub terminar, há"),
    ({}, ("gh", "run", "view"), "Esperando o log da publicação ficar pronto no GitHub, há"),
    ({"contagens": [linhas(("outra", 40, None)), linhas(("outra", 40, 65))]}, (publica.GRUPO_DA_MIGRACAO,),
     "Esperando a contagem que já está rodando na nuvem terminar, há"),
    ({"arquivos": ["contato/migrations/0023_exemplo.sql"], "leitores": [rodada_do_leitor(300)]},
     ("scheduler", "list-schedules"), "Esperando o porteiro liberar o merge, entre as rodadas dos leitores do Portal, há"),
    ({"arquivos": ["carga_mapa/terraform/variables.tf"]}, (publica.GRUPO_DO_LEITOR,),
     "Esperando a rodada do leitor do Portal, que começa a cada 15 minutos, terminar, há"),
])
def test_cada_espera_diz_o_que_espera_e_quanto_falta(opcoes, comeco, trecho, monkeypatch):
    monkeypatch.setattr(publica, "AVISO_A_CADA_S", 0.05)
    if comeco[0] == publica.GRUPO_DO_LEITOR:
        comeco = ("--log-group-name " + publica.GRUPO_DO_LEITOR,)
    mundo = MundoLento(comeco, demora_s=0.3, **{"arquivos": ["docs/x.md"], **opcoes})
    assert mundo.roda_o_programa() == publica.CERTO, mundo.texto
    avisos = [s for s in mundo.saida if s.startswith(trecho)]
    assert len(avisos) >= 2 and all("até o limite" in a for a in avisos)


def test_a_vez_de_outro_programa_do_mac_tambem_avisa(monkeypatch):
    monkeypatch.setattr(publica, "AVISO_A_CADA_S", 0.05)
    saida, voltas = [], []
    with publica.vez_da_contagem(time.sleep, time.time, saida.append):
        def dorme(_):
            time.sleep(0.2)
            voltas.append(1)
            if len(voltas) == 2:
                raise publica.Falha("chega")

        with pytest.raises(publica.Falha, match="chega"):
            with publica.vez_da_contagem(dorme, time.time, saida.append):
                pass
    assert any(s.startswith("Esperando a contagem de outro publica.py deste Mac terminar, há") for s in saida)


def test_depois_da_espera_nenhum_aviso_atrasado_aparece(monkeypatch):
    monkeypatch.setattr(publica, "AVISO_A_CADA_S", 0.02)
    saida = []
    with pytest.raises(publica.Falha):
        with publica.avisa_enquanto_espera("x", 10, saida.append):
            time.sleep(0.1)
            raise publica.Falha("parou")
    quantos = len(saida)
    time.sleep(0.1)
    assert quantos >= 2 and len(saida) == quantos


def test_a_frase_diz_quanto_falta_pela_ultima_vez_e_pelo_limite():
    f = publica.frase_da_espera
    assert f("a contagem", 50, 960) == "Esperando a contagem, há 50 s. Falta no máximo 15 min 10 s até o limite."
    assert f("a contagem", 50, 960, 163) == ("Esperando a contagem, há 50 s. Da última vez levou 2 min 43 s, então falta mais ou "
                                             "menos 1 min 53 s, e no máximo 15 min 10 s até o limite.")
    assert "está demorando mais. Falta no máximo 13 min até" in f("a contagem", 180, 960, 163)


def test_a_duracao_da_contagem_boa_fica_para_a_proxima_e_a_que_falhou_nao(monkeypatch):
    tempo = [0.0]
    monkeypatch.setattr(publica, "time", TempoDoModulo(monotonic=lambda: tempo[0]))
    for vale, levou in ((True, 163), (False, 900)):
        with publica.avisa_enquanto_espera("x", 960, print, duracao="contagem") as medida:
            tempo[0] += levou
            medida["vale"] = vale
    assert publica._duracoes() == {"contagem": 163}
    publica.DURACOES.write_text("isto não é JSON")
    assert publica._duracoes() == {}


# ---------------------------------------------------------------- o Ctrl+C


PELA_FILA = "quem retoma é o mesmo comando do roteiro da fila, roda_lote_fila.sh"
SO_CONFERE = r"este comando retoma só a conferência: python3 \S+/scripts/publica\.py 60 --sem-merge"


@pytest.mark.parametrize("opcoes, comeco, vez, trechos, retoma", [
    ({}, ("gh", "pr", "view"), 1, ["ainda não tinha pedido o merge da PR 60 e não publicou nada"], PELA_FILA),
    ({}, ("aws", "lambda", "invoke"), 1, ["não publicou nada", "a contagem das tabelas, que só lê, continua na nuvem"], PELA_FILA),
    ({}, ("espera_ci.py",), 1, ["os testes da PR 60 continuam no GitHub", "nada foi publicado"], PELA_FILA),
    ({}, ("gh", "pr", "merge"), 1, ["o pedido de merge da PR 60 já tinha saído"], SO_CONFERE),
    ({}, ("--commit",), 1, ["a publicação dela continua rodando no GitHub"], SO_CONFERE),
    ({"pr_estado": "MERGED"}, ("aws", "lambda", "invoke"), 1, ["ainda não tinha pedido o merge", "continua na nuvem"], PELA_FILA),
    ({}, ("aws", "lambda", "invoke"), 2, ["já está no ar e faltou só terminar a conferência", "continua na nuvem"], SO_CONFERE),
])
def test_ctrl_c_diz_em_uma_frase_o_que_ficou_na_nuvem_e_como_retomar(opcoes, comeco, vez, trechos, retoma, capsys):
    mundo = MundoLento(comeco, ctrl_c=True, vez=vez, arquivos=["docs/x.md"], **opcoes)
    assert na_tela(mundo) == publica.INTERROMPIDO
    tela = capsys.readouterr().out.splitlines()
    assert tela[-1].startswith("O programa parou com o Ctrl+C: ") and all(t in tela[-1] for t in trechos)
    assert re.search(rf", e {retoma}$", tela[-1])
    assert ". " not in tela[-1] and not any("Traceback" in linha for linha in tela)
    assert "terminou com a saída 130" in arquivos()[0].read_text(encoding="utf-8")


def test_a_conferencia_direta_interrompida_retoma_com_o_mesmo_comando():
    andamento = {"fase": "publicacao"}
    frase = publica.frase_da_interrupcao("60", andamento, False, "python3 scripts/publica.py 60 --sem-merge")
    assert frase.endswith("e o mesmo comando retoma: python3 scripts/publica.py 60 --sem-merge") and frase.count("--sem-merge") == 1


def test_o_mesmo_comando_retoma_a_publicacao_que_ficou_no_github(capsys):
    mundo = MundoLento(("--commit",), ctrl_c=True, arquivos=["docs/x.md"], rodadas=[rodadas_gh("in_progress"), rodadas_gh()])
    assert na_tela(mundo) == publica.INTERROMPIDO
    assert na_tela(mundo) == publica.CERTO
    assert len(mundo.chamou("gh", "pr", "merge")) == 1 and "o merge foi pulado" in capsys.readouterr().out


def test_sinal_de_verdade_durante_um_comando_parado_sai_com_a_frase(tmp_path):
    """Um processo à parte, com um comando que dorme no lugar da contagem, recebe o SIGINT que o Ctrl+C manda."""
    programa = tmp_path / "roda.py"
    programa.write_text(textwrap.dedent(f"""
        import json, sys
        from pathlib import Path
        sys.path.insert(0, {str(RAIZ / "scripts")!r})
        import publica
        publica.PASTA_DAS_RODADAS = Path({str(tmp_path / "rodadas")!r})
        publica.VEZ_DA_CONTAGEM = Path({str(tmp_path / "c.vez")!r})
        publica.DURACOES = Path({str(tmp_path / "d.json")!r})
        publica.AVISO_A_CADA_S = 0.2

        class R:
            returncode, stderr = 0, ""
            def __init__(self, stdout): self.stdout = stdout

        def roda(args):
            args = [str(a) for a in args]
            if args[:3] == ["aws", "lambda", "invoke"]:
                return publica.roda_de_verdade([sys.executable, "-c", "import time; time.sleep(60)"])
            return R(json.dumps({{"body": "Item do checklist: nenhum"}}) if args[0] == "gh" else "[]")

        sys.exit(publica.publica(["60"], roda=roda))
    """), encoding="utf-8")
    p = subprocess.Popen([sys.executable, str(programa)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         env={**os.environ, "PYTHONUNBUFFERED": "1"})
    try:
        lidas = []
        while not (lidas and lidas[-1].startswith("Esperando a contagem das tabelas na nuvem")):
            lidas.append(p.stdout.readline())
            assert lidas[-1], p.stderr.read()
        p.send_signal(signal.SIGINT)
        saida, erro = p.communicate(timeout=20)
    finally:
        p.kill()
    assert p.returncode == publica.INTERROMPIDO and erro == ""
    assert "continua na nuvem por até 15 min" in saida.splitlines()[-1]
    (arquivo,) = (tmp_path / "rodadas").glob("*.txt")
    assert "Esperando a contagem das tabelas na nuvem" in arquivo.read_text(encoding="utf-8")
