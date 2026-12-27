"""O scripts/publica.py só publica quando o roteiro da fila o chama (24/12/2026). O roteiro confere o veredito e a medida de cada pacote, e quem chamava
o programa direto passava por fora. Sem GitHub e sem AWS: o ps é de mentira, e os dois processos de verdade daqui param antes de qualquer pedido."""
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import publica  # noqa: E402

FILA = "bash /Users/alguem/dados/roda_lote_fila.sh 17 18 400 decimo-oitavo-lote"


class Ps:
    """Os processos acima do programa, de baixo para cima: a linha de comando de cada um."""

    def __init__(self, *comandos):
        self.acima = {100 + i: (101 + i if i + 1 < len(comandos) else 1, c) for i, c in enumerate(comandos)}
        self.lidos = 0

    def __call__(self, args):
        assert args[:-1] == ["ps", "-ww", "-o", "ppid=", "-o", "command=", "-p"]
        self.lidos += 1
        pai = self.acima.get(int(args[-1]))
        return subprocess.CompletedProcess(args, 0 if pai else 1, f"  {pai[0]} {pai[1]}\n" if pai else "", "")


@pytest.mark.parametrize(("comandos", "da_fila"), [
    ((FILA, "caffeinate -i " + FILA, "-zsh"), True), (("/bin/bash roda_lote_fila.sh 17 18 400 x",), True), (("bash /pyenv/shims/python3 -u x.py", FILA), True),
    (("-zsh",), False), (("bash /Users/alguem/dados/roda_lote.sh 17 18 400 x", "-zsh"), False), ((), False),
    (("/bin/zsh -c cat roda_lote_fila.sh; python3 scripts/publica.py 400", "claude"), False),          # só cita o nome do roteiro
    (("bash -c 'python3 scripts/publica.py 400' roda_lote_fila.sh",), False), (("vim roda_lote_fila.sh",), False)])
def test_so_o_roteiro_da_fila_acima_do_programa_conta(comandos, da_fila):
    assert publica.pela_fila(Ps(*comandos), 100) is da_fila


def test_a_busca_para_no_limite_e_no_ps_que_nao_responde():
    ps = Ps(*["sh"] * 30, FILA)
    assert publica.pela_fila(ps, 100) is False and ps.lidos == publica.ACIMA_NO_MAXIMO


def test_direto_o_programa_nao_publica_e_diz_como_e(monkeypatch):
    monkeypatch.setattr(publica.os, "getppid", lambda: 100)
    dito = []
    assert publica.recusa_fora_da_fila(["400"], Ps("-zsh"), dito.append) == publica.FALHOU
    assert "não começou" in dito[0] and "/roda_lote_fila.sh <lote anterior> <este lote>" in dito[0] and "--sem-merge" in dito[0] and "emergência" in dito[0]
    assert publica.recusa_fora_da_fila(["400"], Ps(FILA), dito.append) is None and len(dito) == 1


def test_a_conferencia_de_quem_ja_entrou_continua_direta():
    """O --sem-merge nunca faz o merge, e é com ele que se retoma a publicação interrompida."""
    ps = Ps("-zsh")
    assert publica.recusa_fora_da_fila(["400", "--sem-merge"], ps) is None and ps.lidos == 0


def test_o_runbook_diz_o_caminho_de_emergencia_que_a_recusa_cita():
    secao = (RAIZ / "docs" / "runbook.md").read_text(encoding="utf-8").split("## Publicar e conferir a publicação")[1].split("\n## ")[0]
    assert "### Emergência: voltar atrás sem o roteiro" in secao and "gh pr merge" in secao and "--sem-merge" in secao


def test_com_processos_de_verdade(tmp_path):
    """O arquivo chamado direto para com a saída 1. A mesma pergunta feita de dentro de um roteiro com esse nome, montado como o de verdade, dá sim."""
    direto = subprocess.run([sys.executable, str(RAIZ / "scripts" / "publica.py"), "400"], capture_output=True, text=True, timeout=60)
    assert direto.returncode == publica.FALHOU and "A publicação não começou." in direto.stdout and "gravado em" not in direto.stdout
    pergunta = f"import sys; sys.path.insert(0, {str(RAIZ / 'scripts')!r}); import publica; print(publica.pela_fila())"
    roteiro = tmp_path / "roda_lote_fila.sh"
    roteiro.write_text(f'#!/bin/bash\nprincipal() {{ "{sys.executable}" -c "{pergunta}"; }}\n( principal ) 2>&1 | tee /dev/null\n')
    outro = tmp_path / "outro.sh"
    outro.write_text(roteiro.read_text())
    assert [subprocess.run(["bash", str(r), "17", "18"], capture_output=True, text=True, timeout=60).stdout.strip() for r in (roteiro, outro)] == ["True", "False"]
