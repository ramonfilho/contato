"""O caminho do leitor (scripts/caminho_do_leitor.py): a publicação só espera a rodada do carga-mapa-laco-pncp na PR
que muda alguma coisa que essa rodada usa. Os testes de árvore de mentira conferem cada regra, e os da árvore de
verdade conferem que os nomes fixos do programa (as funções, a pasta da imagem, o pacote da Lambda) continuam batendo
com o repositório. Nenhum teste usa rede."""
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import caminho_do_leitor as caminho  # noqa: E402

COMMIT = "1eea6b2" + "0" * 33

# Um pacote contato pequeno, com a mesma forma do de verdade: as duas raízes, um módulo que elas carregam, um arquivo
# de dados lido pelo nome e um módulo do piloto de compras que nenhuma das duas carrega.
ARVORE = {
    "contato/__init__.py": "",
    "contato/lambdas/__init__.py": "from contato.guarda import sem_senha\n",
    "contato/lambdas/banco.py": "from contato import db\nfrom .. import marca\n",
    "contato/lambdas/migracao.py": "def handler(e, c):\n    from contato.db import aplica\n    return aplica()\n",
    "contato/db.py": "PASTA = 'migrations'\n",
    "contato/guarda.py": "def sem_senha(t):\n    return t\n",
    "contato/marca.py": "RETRATO = 'dados/retrato_inicial_do_catalogo.json'\n",
    "contato/dados/retrato_inicial_do_catalogo.json": "{}",
    "contato/compras_banco.py": "from contato import db\n",
    "contato/migracoes_compras/0001_x.sql": "select 1;",
    "contato/tela_estatica/tela.css": "body {}",
}


class Git:
    """O git de mentira: responde ao cat-file, ao fetch, ao ls-tree e ao show com a árvore dada."""

    def __init__(self, arvore=None, tem_o_commit=True, fetch_traz=True, ls_tree_falha=False, show_falha=False):
        self.arvore = dict(ARVORE if arvore is None else arvore)
        self.tem_o_commit, self.fetch_traz = tem_o_commit, fetch_traz
        self.ls_tree_falha, self.show_falha = ls_tree_falha, show_falha
        self.chamadas = []

    def __call__(self, args):
        args = [str(a) for a in args]
        self.chamadas.append(args)
        assert args[:3] == ["git", "-C", "/repo"], args
        comando = args[3]
        if comando == "cat-file":
            return Resposta(returncode=0 if self.tem_o_commit else 128)
        if comando == "fetch":
            self.tem_o_commit = self.tem_o_commit or self.fetch_traz
            return Resposta()
        if comando == "ls-tree":
            if self.ls_tree_falha:
                return Resposta(returncode=128)
            return Resposta("\n".join(sorted(self.arvore)) + "\n")
        if comando == "show":
            arquivo = args[4].split(":", 1)[1]
            if self.show_falha or arquivo not in self.arvore:
                return Resposta(returncode=128)
            return Resposta(self.arvore[arquivo])
        raise AssertionError(f"comando que o teste não esperava: {args}")

    def comandos(self):
        return [c[3] for c in self.chamadas]


class Resposta:
    def __init__(self, stdout="", returncode=0):
        self.stdout, self.returncode, self.stderr = stdout, returncode, ""


def pr(*caminhos):
    return [{"path": c, "additions": 1, "deletions": 0} for c in caminhos]


def decide(arquivos, git=None):
    git = git or Git()
    return caminho.mexe_no_leitor(arquivos, COMMIT, "/repo", git)


def carregados(arvore=ARVORE):
    return set(caminho.modulos_carregados(set(arvore), arvore.__getitem__))


# ---------------------------------------------------------------- os módulos que as funções carregam


def test_segue_import_absoluto_relativo_dentro_de_funcao_e_o_init_de_cima():
    assert carregados() == {"contato/__init__.py", "contato/lambdas/__init__.py", "contato/lambdas/banco.py",
                            "contato/lambdas/migracao.py", "contato/db.py", "contato/guarda.py", "contato/marca.py"}


def test_pacote_vem_antes_do_modulo_com_o_mesmo_nome():
    arvore = {**ARVORE, "contato/db/__init__.py": "X = 1\n"}
    assert "contato/db/__init__.py" in carregados(arvore)
    assert "contato/db.py" not in carregados(arvore)


def test_import_pelo_nome_entra_com_os_nomes_escritos_no_texto():
    arvore = {**ARVORE, "contato/db.py": "import importlib\nLEITOR = 'contato.tce_mg'\n"
                                         "def carrega(n):\n    return importlib.import_module(n)\n",
              "contato/tce_mg.py": ""}
    assert "contato/tce_mg.py" in carregados(arvore)


def test_import_pelo_nome_sem_nome_escrito_e_duvida():
    arvore = {**ARVORE, "contato/db.py": "import importlib\ndef carrega(n):\n    return importlib.import_module(n)\n"}
    with pytest.raises(caminho.Duvida, match="carrega módulo pelo nome"):
        carregados(arvore)


def test_texto_que_nao_compila_e_duvida():
    with pytest.raises(caminho.Duvida, match="não compila"):
        carregados({**ARVORE, "contato/db.py": "def (:\n"})


def test_raiz_que_sumiu_e_duvida():
    arvore = {k: v for k, v in ARVORE.items() if k != "contato/lambdas/migracao.py"}
    with pytest.raises(caminho.Duvida, match="contato.lambdas.migracao não está no commit"):
        carregados(arvore)


# ---------------------------------------------------------------- a decisão


def test_pr_fora_de_contato_e_do_caminho_fixo_nao_espera_e_nao_le_o_git():
    git = Git()
    espera, frase = decide(pr("docs/x.md", "tests/test_x.py", "scripts/publica.py", "carga_mapa_leia.txt"), git)
    assert not espera
    assert git.chamadas == []
    assert frase.startswith("A conferência não espera a rodada do leitor carga-mapa-laco-pncp: nenhum dos 4 arquivos")
    assert "nenhum arquivo em contato/" in frase


@pytest.mark.parametrize("arquivo", [
    "carga_mapa/laco.py", "carga_mapa/Dockerfile", "carga_mapa/terraform/variables.tf",
    "contato/migrations/0030_x.sql", "scripts/aws/montar_pacote_lambda.sh", "scripts/aws/requisitos_lambda.txt",
    "infra/limite_publicacao.json", ".github/workflows/publica.yml", "instancias/venda.toml",
    "instancias/produtos.toml",
])
def test_arquivo_no_caminho_fixo_espera_sem_ler_o_git(arquivo):
    git = Git()
    espera, frase = decide(pr("docs/x.md", arquivo), git)
    assert espera
    assert git.chamadas == []
    assert frase == (f"A conferência espera a rodada do leitor carga-mapa-laco-pncp, como antes: a PR muda {arquivo}, "
                     "no caminho dele.")


@pytest.mark.parametrize("arquivo", ["contato/db.py", "contato/lambdas/banco.py", "contato/__init__.py",
                                     "contato/lambdas/__init__.py", "contato/guarda.py"])
def test_modulo_que_as_funcoes_carregam_espera(arquivo):
    espera, frase = decide(pr("tests/test_x.py", arquivo))
    assert espera
    assert frase.endswith(f"a PR muda {arquivo}, que a função do banco ou a da migração carrega ou pode ler.")


def test_modulo_que_nenhuma_funcao_carrega_nao_espera():
    git = Git()
    espera, frase = decide(pr("contato/compras_banco.py", "contato/migracoes_compras/0001_x.sql",
                              "contato/tela_estatica/tela.css", "tests/test_compras.py"), git)
    assert not espera
    assert git.comandos() == ["cat-file", "ls-tree"] + ["show"] * 7
    assert "nenhum dos 7 módulos de contato/ que a função do banco e a da migração carregam" in frase


@pytest.mark.parametrize("arquivo, motivo", [
    ("contato/dados/retrato_inicial_do_catalogo.json", "o nome dele está escrito no marca.py"),
    ("contato/precos.json", "fica na pasta de um módulo carregado"),
    ("contato/lambdas/config.json", "fica na pasta de um módulo carregado"),
])
def test_arquivo_de_dados_que_as_funcoes_podem_ler_espera(arquivo, motivo):
    espera, _ = decide(pr(arquivo))
    assert espera, motivo


def test_arquivo_novo_de_dados_que_nenhum_modulo_nomeia_nao_espera():
    """Os lotes 4 e 5 de 23/12/2026 esperaram o leitor só porque a palavra dados aparece no texto dos módulos."""
    arvore = {**ARVORE, "contato/guarda.py": '"""Fala de contato/dados/ no texto solto."""\nfrom pathlib import Path\n'
                                             'A = Path(__file__).parent / "dados" / "retrato_inicial_do_catalogo.json"\n'}
    espera, _ = decide(pr("contato/dados/outro.jsonl"), Git(arvore))
    assert not espera


@pytest.mark.parametrize("codigo", [
    "from pathlib import Path\nPASTA = Path(__file__).parent / 'dados'\n",
    "import os\nPASTA = os.path.join('contato', 'dados')\n",
    "def le(n):\n    return open(f'contato/dados/{n}.jsonl')\n",
    "def le(p, n):\n    return (p / 'dados' / n).read_text()\n",
    "def le(n):\n    return open('dados/{}.jsonl'.format(n))\n",
    "def le(p):\n    return list((p / 'dados').glob('*.jsonl'))\n",
])
def test_modulo_que_abre_a_pasta_sem_dizer_o_arquivo_espera(codigo):
    espera, _ = decide(pr("contato/dados/outro.jsonl"), Git({**ARVORE, "contato/guarda.py": codigo}))
    assert espera


def test_na_arvore_de_verdade_as_listas_novas_do_piloto_nao_esperam_e_as_migracoes_esperam():
    existentes, le = arvore_de_verdade()
    textos = caminho.modulos_carregados(existentes, le)
    novos = ["contato/dados/exigencias_das_decisoes.jsonl", "contato/dados/decisoes_com_texto_completado.jsonl"]
    assert caminho.usados_pelas_funcoes(novos, existentes, textos) == []
    assert "migrations" in caminho.pastas_abertas(textos)


def test_nenhuma_funcao_do_banco_carrega_as_telas():
    """28/12/2026: o documento aprovado trazia as páginas para dentro da função do banco, a do leitor e a do piloto. Toda tela importa a tela_visual."""
    existentes, le = arvore_de_verdade()
    textos = caminho.modulos_carregados(existentes, le, (*caminho.RAIZES, "contato.lambdas.compras_banco"))
    assert "contato/papel_da_compra.py" in textos and "contato/tela_visual.py" not in textos


def test_pr_que_muda_o_relogio_do_leitor():
    for arquivo in caminho.ARQUIVOS_DO_RELOGIO:
        assert (RAIZ / arquivo).is_file() and caminho.muda_o_relogio(pr("docs/x.md", arquivo))
    assert not caminho.muda_o_relogio(pr("carga_mapa/terraform/compras_tela.tf", "infra/github/main.tf"))
    assert caminho.muda_o_relogio(None) and caminho.muda_o_relogio([])
    # O relógio e o papel dele moram num arquivo só. Quem mudar isso de lugar atualiza a lista.
    donos = [p.name for p in (RAIZ / "carga_mapa" / "terraform").glob("*.tf")
             if 'resource "aws_scheduler_schedule" "laco"' in p.read_text() or 'resource "aws_iam_role" "relogio"' in p.read_text()]
    assert donos == ["laco.tf"]


def test_modulo_que_lista_pasta_inteira_faz_todo_arquivo_esperar():
    arvore = {**ARVORE, "contato/db.py": "from pathlib import Path\nTUDO = list(Path('.').rglob('*'))\n"}
    espera, _ = decide(pr("contato/migracoes_compras/0001_x.sql"), Git(arvore))
    assert espera
    arvore = {**ARVORE, "contato/db.py": "from pathlib import Path\nTUDO = list(Path('.').glob('**/*.sql'))\n"}
    espera, _ = decide(pr("contato/migracoes_compras/0001_x.sql"), Git(arvore))
    assert espera


def test_py_apagado_que_um_modulo_carregado_cita_espera():
    # O banco.py ainda escreve o nome do módulo que a PR apagou: o import vai quebrar na Lambda.
    arvore = {k: v for k, v in ARVORE.items() if k != "contato/guarda.py"}
    espera, frase = decide(pr("contato/guarda.py"), Git(arvore))
    assert espera
    assert "a PR muda contato/guarda.py" in frase


def test_py_apagado_que_nenhum_modulo_carregado_cita_nao_espera():
    arvore = {k: v for k, v in ARVORE.items() if k != "contato/compras_banco.py"}
    espera, _ = decide(pr("contato/compras_banco.py"), Git(arvore))
    assert not espera


def test_pacote_apagado_conta_pelo_nome_da_pasta():
    arvore = {**ARVORE, "contato/guarda/__init__.py": ""}
    del arvore["contato/guarda.py"]
    espera, _ = decide(pr("contato/guarda/__init__.py"), Git({k: v for k, v in arvore.items()
                                                              if k != "contato/guarda/__init__.py"}))
    assert espera


@pytest.mark.parametrize("arquivos, motivo", [
    (None, "o gh não devolveu a lista dos arquivos que a PR muda"),
    ("texto", "o gh não devolveu a lista dos arquivos que a PR muda"),
    ([], "a lista dos arquivos que a PR muda veio vazia"),
    ([{"additions": 1}], "um arquivo da lista da PR veio sem caminho"),
    ([{"path": "  "}], "um arquivo da lista da PR veio sem caminho"),
    (pr(*[f"docs/{n}.md" for n in range(100)]), "a PR muda 100 arquivos ou mais, e a lista do gh pode ter vindo cortada"),
])
def test_lista_em_duvida_espera(arquivos, motivo):
    git = Git()
    espera, frase = decide(arquivos, git)
    assert espera
    assert git.chamadas == []
    assert frase == f"A conferência espera a rodada do leitor carga-mapa-laco-pncp como antes, na dúvida: {motivo}."


def test_commit_que_nao_esta_na_copia_vem_da_origin():
    git = Git(tem_o_commit=False)
    espera, _ = decide(pr("contato/compras_banco.py"), git)
    assert not espera
    assert git.comandos()[:4] == ["cat-file", "fetch", "cat-file", "ls-tree"]


@pytest.mark.parametrize("git, trecho", [
    (Git(tem_o_commit=False, fetch_traz=False), "o git não achou o commit 1eea6b2 na cópia nem na main da origin"),
    (Git(ls_tree_falha=True), "o git não listou a pasta contato/ do commit 1eea6b2"),
    (Git(show_falha=True), "o git não leu o contato/"),
])
def test_falha_do_git_espera_na_duvida(git, trecho):
    espera, frase = decide(pr("contato/compras_banco.py"), git)
    assert espera
    assert "como antes, na dúvida: " + trecho in frase


# ---------------------------------------------------------------- a árvore de verdade


def arvore_de_verdade():
    existentes = {p.relative_to(RAIZ).as_posix() for p in (RAIZ / "contato").rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts}
    return existentes, lambda c: (RAIZ / c).read_text(encoding="utf-8")


def test_na_arvore_de_verdade_as_funcoes_carregam_o_banco_e_nao_o_piloto_de_compras():
    existentes, le = arvore_de_verdade()
    textos = caminho.modulos_carregados(existentes, le)
    for usado in ("contato/lambdas/banco.py", "contato/lambdas/migracao.py", "contato/db.py", "contato/marca.py",
                  "contato/classificacao_do_contrato.py", "contato/config.py"):
        assert usado in textos
    for fora in ("contato/lambdas/compras_banco.py", "contato/lambdas/compras_migracao.py",
                 "contato/lambdas/compras_leitor.py", "contato/tela_do_piloto.py"):
        assert fora not in textos
    usados = caminho.usados_pelas_funcoes(sorted(existentes), existentes, textos)
    for dado in ("contato/dados/retrato_inicial_do_catalogo.json",
                 "contato/dados/classificacao_da_passada_grande_2026-12-12.jsonl"):
        if dado in existentes:
            assert dado in usados


def test_a_funcao_do_banco_do_leitor_e_a_contato_venda_banco_com_o_handler_da_raiz():
    # O leitor grava pela função em CARGA_FUNCAO_BANCO, e o caminho_do_leitor segue os import do handler dela.
    laco = (RAIZ / "carga_mapa/terraform/laco.tf").read_text(encoding="utf-8")
    assert "CARGA_FUNCAO_BANCO = var.funcao_banco" in laco
    variaveis = (RAIZ / "carga_mapa/terraform/variables.tf").read_text(encoding="utf-8")
    assert 'default     = "contato-venda-banco"' in variaveis
    assert "FUNCAO_BANCO: contato-venda-banco" in (RAIZ / ".github/workflows/publica.yml").read_text(encoding="utf-8")
    pacote = (RAIZ / "scripts/aws/montar_pacote_lambda.sh").read_text(encoding="utf-8")
    assert '"contato.lambdas.banco.handler"' in pacote
    migracao = (RAIZ / "carga_mapa/terraform/migracao.tf").read_text(encoding="utf-8")
    assert 'handler       = "contato.lambdas.migracao.handler"' in migracao
    assert caminho.RAIZES == ("contato.lambdas.banco", "contato.lambdas.migracao")


def test_a_imagem_do_leitor_sai_so_da_pasta_carga_mapa():
    # A pasta carga_mapa/ inteira está no caminho fixo porque a imagem do leitor é montada dela, sem nada de fora.
    publica_yml = (RAIZ / ".github/workflows/publica.yml").read_text(encoding="utf-8")
    assert '--target laco --provenance=false --push \\\n            --tag "${{ steps.conta.outputs.imagem_laco }}" carga_mapa' \
        in publica_yml
    dockerfile = (RAIZ / "carga_mapa/Dockerfile").read_text(encoding="utf-8").split("FROM ")
    laco = next(trecho for trecho in dockerfile if " AS laco" in trecho.splitlines()[0])
    assert "--from=" not in laco
    assert "carga_mapa/" in caminho.PASTAS_DO_LEITOR
