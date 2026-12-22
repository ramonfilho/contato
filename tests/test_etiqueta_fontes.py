"""A etiqueta da imagem das fontes sai do conteúdo dos arquivos de que a imagem depende (scripts/aws/etiqueta_fontes.py).

Em 10/12/2026 toda publicação montava a imagem das fontes de novo, uns 6 minutos a mais, porque a etiqueta era a do
commit. Estes testes seguram as três partes do conserto: a etiqueta só muda quando muda um arquivo que entra na
imagem, tudo o que o Dockerfile copia está na conta, e o workflow não monta a imagem cuja etiqueta já está no ECR.
"""
import importlib.util
import re
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("etiqueta_fontes", RAIZ / "scripts" / "aws" / "etiqueta_fontes.py")
etiqueta_fontes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(etiqueta_fontes)


def _repositorio(pasta: Path) -> Path:
    conteudo = {
        "carga_mapa/Dockerfile": "FROM python:3.13-slim AS fontes\n",
        "carga_mapa/fontes.py": "print('fontes')\n",
        "carga_mapa/dbt/modelo.sql": "select 1\n",
        "carga_mapa/terraform/main.tf": "# terraform\n",
        "carga_mapa/terraform/auxiliar.py": "print('fora da imagem')\n",
        "contato/__init__.py": "__version__ = '0'\n",
        "contato/migrations/0001_init.sql": "select 1;\n",
        "instancias/produtos.toml": "[produto]\n",
        "scripts/aws/requisitos_lambda.txt": "psycopg\n",
        "scripts/publica.py": "print('publica')\n",
        "tests/test_x.py": "def test_x(): pass\n",
        "README.md": "leia\n",
    }
    for caminho, texto in conteudo.items():
        arquivo = pasta / caminho
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(texto, encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(pasta)], check=True)
    subprocess.run(["git", "-C", str(pasta), "add", "-A"], check=True)
    return pasta


def _muda(pasta: Path, caminho: str, texto: str) -> str:
    (pasta / caminho).parent.mkdir(parents=True, exist_ok=True)
    (pasta / caminho).write_text(texto, encoding="utf-8")
    subprocess.run(["git", "-C", str(pasta), "add", "-A"], check=True)
    return etiqueta_fontes.etiqueta(pasta)


def test_a_etiqueta_so_muda_quando_muda_um_arquivo_que_entra_na_imagem(tmp_path):
    pasta = _repositorio(tmp_path)
    primeira = etiqueta_fontes.etiqueta(pasta)
    assert re.fullmatch(r"entradas-[0-9a-f]{16}", primeira)
    assert etiqueta_fontes.etiqueta(pasta) == primeira  # o mesmo conteúdo dá a mesma etiqueta
    # o que não entra na imagem não muda a etiqueta: teste, documento, Terraform, workflow e os outros scripts
    for caminho in ("tests/test_x.py", "README.md", "carga_mapa/terraform/main.tf", "carga_mapa/terraform/auxiliar.py",
                    "scripts/publica.py", ".github/workflows/publica.yml", "docs/novo.md"):
        assert _muda(pasta, caminho, "mudou\n") == primeira, caminho
    # cada arquivo que entra na imagem muda a etiqueta, inclusive a migração nova do pacote contato
    vistas = {primeira}
    for caminho in ("contato/__init__.py", "contato/migrations/0002_nova.sql", "carga_mapa/fontes.py",
                    "carga_mapa/dbt/modelo.sql", "carga_mapa/Dockerfile", "instancias/produtos.toml",
                    "scripts/aws/requisitos_lambda.txt"):
        nova = _muda(pasta, caminho, f"mudou {caminho}\n")
        assert nova not in vistas, caminho
        vistas.add(nova)


def test_pasta_sem_os_arquivos_da_imagem_da_erro_em_vez_de_etiqueta(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert etiqueta_fontes.main([str(tmp_path)]) == 1


def test_tudo_o_que_o_alvo_fontes_do_dockerfile_copia_entra_na_etiqueta():
    """Se o Dockerfile passar a copiar um arquivo novo para a imagem, ele tem de entrar em ENTRADAS."""
    texto = (RAIZ / "carga_mapa" / "Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ")
    alvo = texto[texto.index("AS fontes"):]
    na_conta = set(etiqueta_fontes.arquivos(RAIZ))
    assert "carga_mapa/Dockerfile" in na_conta and len(na_conta) > 50
    copiados = 0
    for linha in alvo.splitlines():
        if not linha.startswith("COPY "):
            continue
        partes = linha.split()[1:]
        do_repositorio = partes[0] == "--from=contato"  # o contexto contato é a raiz do repositório
        origens = [p for p in partes if not p.startswith("--")][:-1]
        for origem in origens:
            caminho = origem if do_repositorio else f"carga_mapa/{origem}"
            versionados = subprocess.run(["git", "-C", str(RAIZ), "ls-files", "--", caminho], capture_output=True,
                                         text=True, check=True).stdout.split()
            assert versionados, f"o Dockerfile copia {caminho}, que não tem arquivo versionado"
            assert set(versionados) <= na_conta, f"o Dockerfile copia {caminho}, que está fora de ENTRADAS"
            copiados += len(versionados)
    assert copiados > 50


def test_o_workflow_usa_a_etiqueta_do_conteudo_e_nao_monta_a_imagem_que_ja_esta_no_ecr():
    workflow = (RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    assert 'etiqueta_fontes="$(python3 scripts/aws/etiqueta_fontes.py)"' in workflow
    assert 'echo "imagem_fontes=${registro}/${PREFIXO}-fontes:${etiqueta_fontes}"' in workflow
    passo = workflow[workflow.index("- name: imagem das fontes no ECR"):workflow.index("- uses: actions/setup-python")]
    confere = passo.index('--repository-name "${PREFIXO}-fontes" --image-ids imageTag="${{ steps.conta.outputs.etiqueta_fontes }}"')
    sai = passo.index("exit 0")
    monta = passo.index("--target fontes --build-context contato=.")
    prova = passo.index("import carga_mapa.fontes, contato.jobs.carga_fontes")
    assert confere < sai < monta < prova  # com a etiqueta no ECR o passo acaba antes de montar
    # Desde 13/12/2026 o trabalho roda em máquina arm64 e a imagem é montada sem emulação. O trabalho que voltar para a
    # máquina x86 sem a emulação quebra na montagem, antes de qualquer apply.
    trabalho = workflow[workflow.index("  publica:"):workflow.index("  pacote:")]
    assert "runs-on: ubuntu-24.04-arm" in trabalho and "binfmt" not in workflow
    # depois do apply a definição de tarefa tem de apontar para a imagem desta etiqueta, montada agora ou antes
    assert workflow.index("terraform apply -input=false") < workflow.index("não aponta para a imagem das fontes")


def test_a_etiqueta_do_modelo_de_sentido_so_depende_da_pasta_dele(tmp_path):
    pasta = _repositorio(tmp_path)
    _muda(pasta, "carga_mapa/sentido/sentido.py", "x = 1\n")
    fontes, sentido = etiqueta_fontes.etiqueta(pasta), etiqueta_fontes.etiqueta(pasta, etiqueta_fontes.ENTRADAS_SENTIDO)
    assert _muda(pasta, "carga_mapa/sentido/sentido.py", "x = 2\n") == fontes  # a imagem das fontes não é montada por causa do modelo
    outra = etiqueta_fontes.etiqueta(pasta, etiqueta_fontes.ENTRADAS_SENTIDO)
    assert outra != sentido
    _muda(pasta, "contato/__init__.py", "mudou\n")
    assert etiqueta_fontes.etiqueta(pasta, etiqueta_fontes.ENTRADAS_SENTIDO) == outra


def test_a_imagem_do_modelo_de_sentido_prova_um_vetor_antes_de_ir_ao_ecr():
    workflow = (RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    passo = workflow[workflow.index("- name: imagem do modelo de sentido no ECR"):workflow.index("- uses: actions/setup-python")]
    ordem = ["RepositoryNotFoundException", "aws ecr describe-images", "docker buildx build", "sentido.handler", "docker push"]
    assert [passo.index(p) for p in ordem] == sorted(passo.index(p) for p in ordem)
    assert '-var "imagem_sentido_uri=${{ steps.sentido.outputs.imagem }}"' in workflow
