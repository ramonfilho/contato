"""O caminho do leitor de 15 minutos: diz se uma PR mexe em alguma coisa que a rodada do carga-mapa-laco-pncp usa.

Por que existe (19/12/2026): o scripts/publica.py esperava, em toda publicação, a primeira rodada do leitor
carga-mapa-laco-pncp que começava depois do fim da publicação. O relógio dele roda a cada 15 minutos, então a espera ia
de 0 a 15 minutos, mais a própria rodada. Nas 20 publicações de 18 e 19/12/2026 a rodada seguinte começou de 3 a 881 s
depois do fim da publicação, e no dia 19 a conferência somou de 325 a 407 s em cada PR. Nesse dia as PRs eram do piloto
de compras, que não tocam no leitor, e desde as 07:54 as rodadas dele falhavam por tempo esgotado na conexão com o
Portal Nacional, então a conferência reprovava publicações que não tinham mudado nada do leitor.

O que a rodada do leitor usa:
  1. A imagem do leitor, montada da pasta carga_mapa (alvo laco do carga_mapa/Dockerfile), e a configuração dele, na
     mesma pasta (carga_mapa/terraform: variáveis, chaves, relógio e papel).
  2. A função do banco contato-venda-banco, que recebe tudo o que o leitor grava (CARGA_FUNCAO_BANCO em
     carga_mapa/terraform/laco.tf). O zip dela leva o pacote contato inteiro, instancias/venda.toml e
     instancias/produtos.toml (scripts/aws/montar_pacote_lambda.sh venda), mas a função só carrega os módulos que o
     contato/lambdas/banco.py importa, direta ou indiretamente.
  3. O banco: o formato (contato/migrations) e as permissões do usuário restrito, que a função da migração
     (contato/lambdas/migracao.py) concede a cada publicação.
  4. O workflow da publicação, os programas de scripts/aws que ele chama e a pasta infra, com o papel da publicação e os
     tetos de permissão.

Entrada: a lista de arquivos da PR (o campo files do gh pr view), o commit que entrou na main e a pasta do repositório.

O que acontece, nesta ordem:
  1. Lista em dúvida (ausente, vazia, com item sem caminho, com 100 arquivos ou mais): espera.
  2. Arquivo num caminho fixo do leitor (itens 1, 3 e 4 acima, e os dois arquivos de instancias do item 2): espera.
  3. Nenhum arquivo em contato/: não espera, e nada é lido.
  4. Com arquivo em contato/, o git lê a árvore do commit (e busca a main na origin quando o commit não está na cópia),
     e a função modulos_carregados acha os módulos que contato.lambdas.banco e contato.lambdas.migracao carregam,
     seguindo os import do texto de cada módulo (ast), os de dentro de função inclusive, e o __init__.py de cada pacote
     de cima. Módulo que carrega outro pelo nome (importlib) entra com os nomes contato.* escritos no texto dele, e sem
     nenhum nome a resposta é dúvida. A PR que muda um desses módulos espera.
  5. O arquivo de contato/ que não é .py espera em qualquer um destes casos: fica numa pasta que tem um desses módulos
     (contato/ e contato/lambdas/ hoje), o nome dele aparece no texto de um desses módulos, um desses módulos escreve o
     caminho de uma pasta dele sem dizer o arquivo (pastas_abertas, contato/migrations/ hoje), ou um desses módulos lista
     pasta com rglob, walk ou glob com **. Até 23/12/2026 bastava o nome da pasta aparecer como palavra no texto, e todo
     arquivo novo de contato/dados/ fazia a publicação esperar, como nos lotes 4 e 5 desse dia. Os módulos leem os arquivos de dados pelo nome escrito (marca.py e classificacao_do_contrato.py) ou
     listando uma pasta que eles nomeiam (db.py com contato/migrations/).
  6. O .py que a PR apaga espera quando o nome dele (o do arquivo, ou o do pacote no __init__.py) aparece no texto de
     um desses módulos, porque um import dele teria de escrever esse nome, e a árvore do commit já não tem o arquivo
     para a leitura dos import seguir. O texto que não compila e a falha do git são dúvida.

Saída: (espera, frase). A frase é a linha que a publicação escreve, com o caminho tomado e o motivo.

O que este programa não vê: a imagem base do leitor (public.ecr.aws/lambda/python:3.13) é baixada de novo a cada
publicação, e uma troca dela feita pela AWS chega ao leitor mesmo na PR que não mexe em nada dele. Nessa PR quem vê a
rodada ruim é o alarme do leitor (carga_mapa/terraform/alerta.tf), e não a conferência da publicação.

Ele só lê: o git da cópia e o texto dos módulos no commit. Nenhum comando da AWS sai daqui.
"""
import ast
import re
from pathlib import PurePosixPath

LEITOR = "carga-mapa-laco-pncp"
PACOTE = "contato"
# As funções que a rodada do leitor alcança: a do banco, chamada a cada página lida, e a da migração, que muda o banco
# e concede as permissões do usuário restrito a cada publicação.
RAIZES = ("contato.lambdas.banco", "contato.lambdas.migracao")
PASTAS_DO_LEITOR = ("carga_mapa/", "contato/migrations/", "scripts/aws/", "infra/")
# O que decide se o relógio do leitor consegue chamar a função: o relógio e o papel dele (laco.tf), o nome do teto (main.tf) e
# o teto dos serviços. A rodada chamada à mão não passa por nada disso.
ARQUIVOS_DO_RELOGIO = ("carga_mapa/terraform/laco.tf", "carga_mapa/terraform/main.tf",
                       "infra/github/tetos/servicos.json.tftpl")
# Um nome de arquivo escrito por inteiro, com extensão e sem pedaço a preencher.
_ARQUIVO_ESCRITO = re.compile(r"^[^*?{}%]+\.\w+$")
ARQUIVOS_DO_LEITOR = (".github/workflows/publica.yml", "instancias/venda.toml", "instancias/produtos.toml")
MUITOS_ARQUIVOS = 100  # o gh pr view devolve no máximo 100 arquivos
CARREGA_PELO_NOME = frozenset({"import_module", "__import__", "spec_from_file_location", "iter_modules",
                               "walk_packages", "run_module", "run_path"})
LISTA_TUDO = frozenset({"rglob", "walk"})


class Duvida(RuntimeError):
    """Não dá para dizer com certeza que a PR fica fora do caminho do leitor. O texto é o motivo."""


def _mostra(caminhos):
    caminhos = sorted(caminhos)
    return ", ".join(caminhos[:3]) + (f" e mais {len(caminhos) - 3}" if len(caminhos) > 3 else "")


def caminhos_da_pr(arquivos):
    """Os caminhos dos arquivos da PR, ou Duvida com o motivo, como o porteiro (scripts/porteiro_leitores.py)."""
    if not isinstance(arquivos, list):
        raise Duvida("o gh não devolveu a lista dos arquivos que a PR muda")
    if not arquivos:
        raise Duvida("a lista dos arquivos que a PR muda veio vazia")
    if len(arquivos) >= MUITOS_ARQUIVOS:
        raise Duvida(f"a PR muda {MUITOS_ARQUIVOS} arquivos ou mais, e a lista do gh pode ter vindo cortada")
    caminhos = []
    for arquivo in arquivos:
        caminho = arquivo.get("path") if isinstance(arquivo, dict) else None
        if not isinstance(caminho, str) or not caminho.strip():
            raise Duvida("um arquivo da lista da PR veio sem caminho")
        caminhos.append(caminho.strip())
    return caminhos


def no_caminho_fixo(caminho):
    return caminho in ARQUIVOS_DO_LEITOR or caminho.startswith(PASTAS_DO_LEITOR)


# ---------------------------------------------------------------- os módulos que as funções carregam


def arquivo_do_modulo(nome, existentes):
    """O caminho do módulo (contato.x.y vira contato/x/y/__init__.py ou contato/x/y.py), ou None quando não existe. O
    pacote vem antes do módulo, na ordem em que o Python procura."""
    if not nome or nome.split(".")[0] != PACOTE:
        return None
    base = nome.replace(".", "/")
    for caminho in (f"{base}/__init__.py", f"{base}.py"):
        if caminho in existentes:
            return caminho
    return None


def _arvore_do_texto(caminho, texto):
    try:
        return ast.parse(texto, filename=caminho)
    except SyntaxError as e:
        raise Duvida(f"o {caminho} não compila no commit") from e


def _nome_chamado(no):
    funcao = no.func
    if isinstance(funcao, ast.Attribute):
        return funcao.attr
    return funcao.id if isinstance(funcao, ast.Name) else ""


def importados(nome, caminho, texto, existentes):
    """Os módulos do pacote contato que um módulo importa, pelo texto dele."""
    arvore = _arvore_do_texto(caminho, texto)
    pacote = nome if caminho.endswith("/__init__.py") else nome.rpartition(".")[0]
    achados, escritos, pelo_nome = set(), set(), False
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            achados.update(a.name for a in no.names)
        elif isinstance(no, ast.ImportFrom):
            if no.level:
                base = pacote
                for _ in range(no.level - 1):
                    base = base.rpartition(".")[0]
                alvo = f"{base}.{no.module}" if no.module else base
            else:
                alvo = no.module or ""
            achados.add(alvo)
            achados.update(f"{alvo}.{a.name}" for a in no.names)
        elif isinstance(no, ast.Call) and _nome_chamado(no) in CARREGA_PELO_NOME:
            pelo_nome = True
        elif isinstance(no, ast.Constant) and isinstance(no.value, str):
            escritos.add(no.value)
    if pelo_nome:
        pelos_nomes = {n for n in escritos if arquivo_do_modulo(n, existentes)}
        if not pelos_nomes:
            raise Duvida(f"o {caminho} carrega módulo pelo nome, e o texto dele não traz o nome de nenhum módulo do "
                         "contato")
        achados |= pelos_nomes
    return {a for a in achados if arquivo_do_modulo(a, existentes)}


def modulos_carregados(existentes, le, raizes=RAIZES):
    """O texto de cada módulo que as raízes carregam, por caminho. le(caminho) devolve o texto do arquivo."""
    textos, fila = {}, list(raizes)
    for raiz in raizes:
        if not arquivo_do_modulo(raiz, existentes):
            raise Duvida(f"o módulo {raiz} não está no commit")
    while fila:
        nome = fila.pop()
        caminho = arquivo_do_modulo(nome, existentes)
        if caminho is None or caminho in textos:
            continue
        texto = textos[caminho] = le(caminho)
        partes = nome.split(".")
        fila.extend(".".join(partes[:i]) for i in range(1, len(partes)))  # o import roda o __init__ de cada pacote
        fila.extend(importados(nome, caminho, texto, existentes))
    return textos


def lista_tudo(textos):
    """Verdadeiro quando um dos módulos lista pastas por inteiro (rglob, walk ou glob com **): aí qualquer arquivo pode
    ser lido sem o nome dele estar escrito."""
    for caminho, texto in textos.items():
        for no in ast.walk(_arvore_do_texto(caminho, texto)):
            if isinstance(no, ast.Call) and _nome_chamado(no) in LISTA_TUDO:
                return True
            if (isinstance(no, ast.Call) and _nome_chamado(no) == "glob"
                    and any(isinstance(a, ast.Constant) and "**" in str(a.value) for a in no.args)):
                return True
    return False


def _partes_do_caminho(no):
    """As partes de um caminho montado com barra (a / "b" / "c.json"), da esquerda para a direita. None é a parte que não é
    texto escrito."""
    if isinstance(no, ast.BinOp) and isinstance(no.op, ast.Div):
        return _partes_do_caminho(no.left) + _partes_do_caminho(no.right)
    if isinstance(no, ast.Constant) and isinstance(no.value, str):
        return list(no.value.split("/"))
    return [None]


def pastas_abertas(textos):
    """Os nomes das pastas que um dos módulos escreve num caminho sem o nome do arquivo no fim, ou com um nome montado na
    hora: aí qualquer arquivo dela pode ser lido. O caminho que termina no nome de um arquivo só lê esse arquivo."""
    abertas = set()
    for caminho, texto in textos.items():
        arvore = _arvore_do_texto(caminho, texto)
        dentro = set()  # os pedaços de um caminho maior, que é olhado inteiro, e os textos soltos (docstring)
        for no in ast.walk(arvore):
            if isinstance(no, ast.BinOp) and isinstance(no.op, ast.Div):
                dentro.update((id(no.left), id(no.right)))
            elif isinstance(no, ast.Expr):
                dentro.add(id(no.value))
        for no in ast.walk(arvore):
            if id(no) in dentro or not isinstance(no, (ast.BinOp, ast.Constant)):
                continue
            partes = _partes_do_caminho(no)
            if not _ARQUIVO_ESCRITO.match(partes[-1] or ""):
                abertas.update(p for p in partes if p)
    return abertas


def _nome_do_apagado(caminho):
    """O nome que um import do módulo apagado teria de escrever: o do arquivo, ou o do pacote no __init__.py."""
    arquivo = PurePosixPath(caminho)
    return arquivo.parent.name if arquivo.name == "__init__.py" else arquivo.stem


def usados_pelas_funcoes(do_pacote, existentes, textos):
    """Os arquivos da PR dentro de contato/ que a função do banco ou a da migração usa."""
    texto_junto = "\n".join(textos.values())
    pastas_dos_modulos = {str(PurePosixPath(c).parent) for c in textos}
    tudo, abertas = lista_tudo(textos), pastas_abertas(textos)
    usados = []
    for caminho in do_pacote:
        if caminho.endswith(".py"):
            if caminho in textos or (caminho not in existentes and _nome_do_apagado(caminho) in texto_junto):
                usados.append(caminho)
            continue
        arquivo = PurePosixPath(caminho)
        if (tudo or str(arquivo.parent) in pastas_dos_modulos or arquivo.name in texto_junto
                or abertas.intersection(arquivo.parts[1:-1])):
            usados.append(caminho)
    return usados


# ---------------------------------------------------------------- o git


def _git(raiz, roda, *args):
    return roda(["git", "-C", str(raiz), *args])


def arvore_do_commit(commit, raiz, roda):
    """Os arquivos de contato/ no commit e a função que lê o texto de um deles, pelo git da cópia."""
    if _git(raiz, roda, "cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
        _git(raiz, roda, "fetch", "--quiet", "origin", "main")
        if _git(raiz, roda, "cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
            raise Duvida(f"o git não achou o commit {commit[:7]} na cópia nem na main da origin")
    r = _git(raiz, roda, "ls-tree", "-r", "--name-only", commit, "--", PACOTE)
    if r.returncode != 0 or not (r.stdout or "").strip():
        raise Duvida(f"o git não listou a pasta {PACOTE}/ do commit {commit[:7]}")
    existentes = {linha.strip() for linha in r.stdout.splitlines() if linha.strip()}

    def le(caminho):
        lido = _git(raiz, roda, "show", f"{commit}:{caminho}")
        if lido.returncode != 0:
            raise Duvida(f"o git não leu o {caminho} do commit {commit[:7]}")
        return lido.stdout or ""

    return existentes, le


# ---------------------------------------------------------------- a decisão


def muda_o_relogio(arquivos):
    """Verdadeiro quando a PR pode mudar o relógio do leitor ou a permissão dele, e na dúvida sobre a lista de arquivos."""
    try:
        return any(c in ARQUIVOS_DO_RELOGIO for c in caminhos_da_pr(arquivos))
    except Duvida:
        return True


def mexe_no_leitor(arquivos, commit, raiz, roda):
    """(espera, frase): se a conferência da publicação espera a rodada do leitor, e a linha que diz por quê."""
    try:
        caminhos = caminhos_da_pr(arquivos)
        fixos = [c for c in caminhos if no_caminho_fixo(c)]
        if fixos:
            return True, (f"A conferência espera a rodada do leitor {LEITOR}, como antes: a PR muda "
                          f"{_mostra(fixos)}, no caminho dele.")
        do_pacote = sorted(c for c in caminhos if c.startswith(PACOTE + "/"))
        modulos = 0
        if do_pacote:
            existentes, le = arvore_do_commit(commit, raiz, roda)
            textos = modulos_carregados(existentes, le)
            usados = usados_pelas_funcoes(do_pacote, existentes, textos)
            if usados:
                return True, (f"A conferência espera a rodada do leitor {LEITOR}, como antes: a PR muda "
                              f"{_mostra(usados)}, que a função do banco ou a da migração carrega ou pode ler.")
            modulos = len(textos)
    except Duvida as e:
        return True, f"A conferência espera a rodada do leitor {LEITOR} como antes, na dúvida: {e}."
    olhados = (f"nenhum dos {modulos} módulos de {PACOTE}/ que a função do banco e a da migração carregam" if modulos
               else f"nenhum arquivo em {PACOTE}/")
    return False, (f"A conferência não espera a rodada do leitor {LEITOR}: nenhum dos {len(caminhos)} arquivos da PR "
                   "entra no caminho dele. A PR não muda nada em carga_mapa/ (a imagem e a configuração do leitor), "
                   "contato/migrations/, scripts/aws/ e infra/, no workflow da publicação nem em instancias/venda.toml "
                   f"e instancias/produtos.toml, e não muda {olhados}.")
