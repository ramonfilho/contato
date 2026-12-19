#!/usr/bin/env python3
"""Recusa senha, token ou chave escritos em arquivo de configuração versionado, sem nunca imprimir o valor.

Por que existe (19/12/2026): o grep de segredo da CI (job segredos do .github/workflows/ci.yml) procura a palavra da
senha colada no sinal de igual, o jeito do código e da URL. Num TOML, num Terraform ou num YAML a atribuição tem espaço
dos dois lados (chave = "valor"), e uma senha de verdade escrita assim passava. O grep também imprime a linha que achou,
e o log da CI de um repositório público é público: o segredo que ele pegasse iria junto para o log.

Entrada: os arquivos versionados (git ls-files), ou os caminhos passados na linha de comando.
O que acontece, em duas regras:
  1. Seção [segredos] dos instancias/*.toml: todo valor tem de ser o NOME de uma variável de ambiente (letra maiúscula,
     número e sublinhado, como CONTATO_COMPRAS_APP_SENHA), que é o padrão do contato/segredos.py. Qualquer outro valor
     reprova, porque ali o valor de verdade ocuparia o lugar do nome.
  2. Arquivo de configuração (toml, tf, tfvars, hcl, json, yml, yaml, ini, cfg, conf, env, sh, plist), fora de tests/:
     a chave cujo nome tem senha, password, passwd, secret, segredo, token, api_key ou private_key, com um valor literal
     de 8 caracteres ou mais, reprova. Não reprovam o nome de variável de ambiente, a referência (${...}, ${{ ... }},
     $VAR), o ARN da AWS e o caminho de parâmetro do SSM (/contato/...), porque nenhum deles é o segredo.
O arquivo de usuários fictícios do piloto (PERMITIDOS) passa, e o tests/test_checa_segredos.py confere que ele só tem
e-mail de domínio .invalid.

Saída: uma linha por achado, só com caminho, linha, chave e motivo. Sai 0 sem achado e 1 com achado.

Uso:  python3 scripts/checa_segredos.py [caminho ...]
"""
from __future__ import annotations

import re
import subprocess
import sys
import tomllib
from pathlib import Path, PurePosixPath

RAIZ = Path(__file__).resolve().parent.parent

# O nome de variável de ambiente que [segredos] guarda no lugar do valor (contato/segredos.py).
NOME_DE_VARIAVEL = re.compile(r"[A-Z][A-Z0-9_]*")
# A palavra do segredo entre separadores (sublinhado, hífen, ponto ou a ponta), para "secretaria" não contar.
CHAVE_DE_SEGREDO = re.compile(
    r"(?:^|[_.\-])(?:senha|password|passwd|pwd|secret|segredo|token|api_?key|apikey|private_?key|chave_privada)(?:$|[_.\-])"
)
EXTENSOES = {".toml", ".tf", ".tfvars", ".hcl", ".json", ".yml", ".yaml", ".ini", ".cfg", ".conf", ".env", ".sh",
             ".plist"}
MINIMO = 8
# Caminho e chave que passam, com o motivo. Só arquivo de dado fictício entra aqui, e o teste confere o arquivo.
PERMITIDOS = {
    ("instancias/compras_piloto_usuarios_exemplo.json", "senha"):
        "usuários fictícios de teste, domínio .invalid, e o arquivo nunca é carregado na nuvem",
}

COM_ASPAS = re.compile(
    r"""(?P<chave>[A-Za-z_][\w.\-]*)["']?\s*(?:=|:)\s*(?P<aspas>["'])(?P<valor>[^"'\n]*)(?P=aspas)"""
)
# O valor sem aspas, na sintaxe de cada formato: no shell e no .env a atribuição não tem espaço (CHAVE=valor), o que
# deixa de fora o Python que um script de shell leva dentro (senha = partes.x); no YAML vem depois de "chave: "; no
# ini, cfg e conf vem depois de "=" ou ":". A forma com aspas (COM_ASPAS) vale para todos.
SEM_ASPAS = {
    ".sh": re.compile(r"""^\s*(?:export\s+)?(?P<chave>[A-Za-z_]\w*)=(?P<valor>[^\s"'#$(`][^\s#;]*)"""),
    ".yml": re.compile(r"""^\s*(?:-\s+)?(?P<chave>[\w.\-]+):\s+(?P<valor>[^\s"'#&*|>{\[!][^\s#]*)\s*(?:#.*)?$"""),
    ".ini": re.compile(r"""^\s*(?P<chave>[\w.\-]+)\s*[=:]\s*(?P<valor>[^\s"'#;][^\s#;]*)\s*(?:[#;].*)?$"""),
}
SEM_ASPAS[".env"] = SEM_ASPAS[".sh"]
SEM_ASPAS[".yaml"] = SEM_ASPAS[".yml"]
SEM_ASPAS[".cfg"] = SEM_ASPAS[".conf"] = SEM_ASPAS[".ini"]
CABECALHO_TOML = re.compile(r"^\s*\[\s*([^\]]+?)\s*\]\s*(?:#.*)?$")
LINHA_TOML = re.compile(r"^\s*([A-Za-z0-9_\-]+)\s*=\s*(.+)$")


def _e_referencia(valor: str) -> bool:
    """O valor aponta para o segredo em outro lugar, em vez de ser o segredo."""
    if NOME_DE_VARIAVEL.fullmatch(valor):
        return True
    if "${" in valor or "{{" in valor or valor.startswith("$"):
        return True
    return valor.startswith("arn:aws:") or re.fullmatch(r"/[A-Za-z0-9_./\-]+", valor) is not None


def _secao_segredos(caminho: str, texto: str) -> list[tuple[str, int, str, str]]:
    """Regra 1: na seção [segredos] de um instancias/*.toml, todo valor é nome de variável de ambiente."""
    achados: list[tuple[str, int, str, str]] = []
    vistos: set[str] = set()
    secao = None
    for numero, linha in enumerate(texto.splitlines(), 1):
        cab = CABECALHO_TOML.match(linha)
        if cab:
            secao = cab.group(1)
            continue
        if secao != "segredos":
            continue
        atrib = LINHA_TOML.match(linha)
        if not atrib:
            continue
        chave = atrib.group(1)
        vistos.add(chave)
        try:
            valor = tomllib.loads("v = " + atrib.group(2))["v"]
        except tomllib.TOMLDecodeError:
            achados.append((caminho, numero, f"[segredos].{chave}", "o valor não se lê como TOML de uma linha"))
            continue
        if not (isinstance(valor, str) and NOME_DE_VARIAVEL.fullmatch(valor)):
            achados.append((caminho, numero, f"[segredos].{chave}",
                            "o valor não é nome de variável de ambiente (letra maiúscula, número e sublinhado)"))
    try:
        dados = tomllib.loads(texto)
    except tomllib.TOMLDecodeError:
        return achados
    for chave in dados.get("segredos", {}) if isinstance(dados.get("segredos"), dict) else []:
        if chave not in vistos:
            achados.append((caminho, 0, f"[segredos].{chave}", "chave fora do formato de uma linha"))
    return achados


def _literais(caminho: str, texto: str) -> list[tuple[str, int, str, str]]:
    """Regra 2: chave com nome de segredo e valor literal em arquivo de configuração."""
    sufixo = PurePosixPath(caminho).suffix.lower()
    if PurePosixPath(caminho).name.startswith(".env"):
        sufixo = ".env"
    achados: list[tuple[str, int, str, str]] = []
    for numero, linha in enumerate(texto.splitlines(), 1):
        candidatos = [(m.group("chave"), m.group("valor")) for m in COM_ASPAS.finditer(linha)]
        if sufixo in SEM_ASPAS:
            m = SEM_ASPAS[sufixo].match(linha)
            if m:
                candidatos.append((m.group("chave"), m.group("valor")))
        for chave, valor in candidatos:
            if not CHAVE_DE_SEGREDO.search(chave.lower()):
                continue
            if len(valor) < MINIMO or _e_referencia(valor):
                continue
            if (caminho, chave) in PERMITIDOS:
                continue
            achados.append((caminho, numero, chave, f"valor literal de {len(valor)} caracteres numa chave de segredo"))
    return achados


def verificar(caminho: str, texto: str) -> list[tuple[str, int, str, str]]:
    """Os achados de um arquivo, como (caminho, linha, chave, motivo). Nenhum campo leva o valor."""
    puro = PurePosixPath(caminho)
    achados: list[tuple[str, int, str, str]] = []
    if puro.parts[:1] == ("instancias",) and puro.suffix == ".toml":
        achados += _secao_segredos(caminho, texto)
    eh_config = puro.suffix.lower() in EXTENSOES or puro.name.startswith(".env")
    if eh_config and puro.parts[:1] != ("tests",):
        # A linha que a regra 1 já reprovou não sai duas vezes.
        ja = {numero for _, numero, _, _ in achados}
        achados += [achado for achado in _literais(caminho, texto) if achado[1] not in ja]
    return achados


def versionados(raiz: Path) -> list[str]:
    saida = subprocess.run(["git", "ls-files"], cwd=raiz, capture_output=True, text=True, check=True, timeout=60)
    return [linha for linha in saida.stdout.splitlines() if linha]


def main(argv: list[str], raiz: Path = RAIZ) -> int:
    caminhos = argv or versionados(raiz)
    achados: list[tuple[str, int, str, str]] = []
    for caminho in caminhos:
        arquivo = raiz / caminho
        if not arquivo.is_file():
            continue
        try:
            texto = arquivo.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        achados += verificar(caminho, texto)
    for caminho, numero, chave, motivo in achados:
        print(f"{caminho}:{numero}: {chave}: {motivo}")
    if achados:
        print(f"{len(achados)} segredo(s) possível(is) em arquivo versionado. O valor não é mostrado: abra o arquivo "
              "na linha indicada, mova o valor para o cofre e deixe no arquivo só o nome da variável.")
        return 1
    print(f"nenhum segredo literal em {len(caminhos)} arquivo(s) versionado(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
