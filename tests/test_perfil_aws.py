"""Nenhum programa de scripts/ tem o login do administrador da AWS como perfil padrão.

Por que existe (11/12/2026): o login do administrador (perfil ramon-admin) vence em 12 horas, e o scripts/publica.py o
usava como padrão. A conferência da publicação da PR 76 parou nele, pela segunda vez na semana, e o Ramon pediu que o
login deixasse de ser preciso. O perfil agentes (usuário agentes-captacao) tem chave própria no Keychain e não vence.
"""
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import publica  # noqa: E402

# As três formas em que um perfil vira padrão ou fica preso num comando: default="...", ${AWS_PROFILE:-...} e
# --profile escrito direto.
PADRAO_DE_ADMINISTRADOR = re.compile(
    r"""default\s*=\s*["']ramon-admin["']|:-ramon-admin\}|--profile["',\s]+ramon-admin""")

# O que continua com o login do administrador, e por quê. Entrada nova aqui pede o motivo escrito.
SO_O_ADMINISTRADOR = {
    "scripts/aws/segredo_migracao.sh": "grava a URL do dono do banco na função da migração, só quando a senha troca",
}


def programas():
    return sorted(p for p in (RAIZ / "scripts").rglob("*") if p.suffix in (".py", ".sh"))


def test_nenhum_programa_de_scripts_tem_o_administrador_como_padrao():
    achados = [str(p.relative_to(RAIZ)) for p in programas()
               if PADRAO_DE_ADMINISTRADOR.search(p.read_text(encoding="utf-8"))]
    assert sorted(achados) == sorted(SO_O_ADMINISTRADOR), achados


def test_a_excecao_ainda_existe_e_tem_motivo():
    for caminho, motivo in SO_O_ADMINISTRADOR.items():
        assert (RAIZ / caminho).is_file() and motivo


def test_a_publicacao_confere_com_o_perfil_dos_agentes():
    assert publica.PERFIL_PADRAO == "agentes"
