#!/usr/bin/env python3
"""Copia para o sistema as duas versões do programa que escreve o estudo técnico e o termo de referência (01/01/2027).

Para que serve: trocar a versão por uma pasta mais nova é rodar este comando outra vez. Nada no resto do sistema muda com ela.
    python -m scripts.copia_a_escrita --sem-ia PASTA --agente-redator PASTA --tabelas ARQUIVO_FORA_DO_REPOSITORIO
Entrada: a pasta da versão só com código e a do agente redator. A congelada traz em o_que_ela_le/ o que ela usa das outras pastas. Na que não traz, vale a pasta de cima.
O que acontece:
1- entram só o escreve.py de cada versão, o que ele importa e os textos que ele lê. Saída, teste, medida e caso de compra ficam onde estão;
2- o repositório é público. Os dados tirados de compras publicadas (o horário e o endereço da última compra de cada secretaria, o nome do termo de onde saiu cada sugestão e o trecho dele) não
   entram: a tabela fica vazia no arquivo copiado, e o que estava nela vai para ARQUIVO, que se carrega no banco por escrita.guardar_tabelas (contato/tabelas_da_escrita.py);
3- dos casos de compra só sai a contagem dos prazos mais comuns, sem dizer de que compra é cada um;
4- a cópia para, sem gravar nada, quando um arquivo traz CPF, CNPJ, telefone, e-mail ou chave de compra.
Saída: contato/escrita_versoes/sem_ia/, contato/escrita_versoes/agente_redator/ e versoes.json, com o nome da pasta, o sha256 do que foi lido e o de cada arquivo que entrou.
Como se prova: tests/test_escrita_das_versoes.py confere o sha256 de cada arquivo.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "contato" / "escrita_versoes"
LEI, FORMATOS, FORA_DO_PACOTE = "lista_da_lei.txt", "formatos", "ultimas_compras.json"
# a linha do formato que diz de que compra a frase saiu. O programa não a lê
DE_QUE_COMPRA = re.compile(r"^.*chave \d{14}.*\n?", re.MULTILINE)
PROIBIDO = {"CPF": r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b", "CNPJ": r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b", "chave de compra": r"\b\d{14}-\d-\d{6}/\d{4}\b", "telefone": r"\(\s*31\s*\)\s*\d{4}|\b\d{4,5}-\d{4}\b",
            "e-mail": r"[\w.-]+@[\w-]+\.[a-z]{2,}", "número de compra": r"(?:[Pp]reg[ãa]o|[Dd]ispensa|[Ii]nexigibilidade|[Cc]oncorr[êe]ncia|[Cc]redenciamento)(?: [Ee]letr[ôo]nic[oa])? (?:n[º°.]* ?)?\d{1,3}(?:/20\d\d|, processo)"}


def sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def o_que_importa(entrada: Path, pastas: Sequence[Path]) -> list[Path]:
    """O arquivo e todos os que ele importa, direto ou não, procurados nestas pastas, na ordem."""
    achados, fila = [entrada], [entrada]
    while fila:
        for no in ast.walk(ast.parse(fila.pop().read_text(encoding="utf-8"))):
            nomes = [a.name for a in no.names] if isinstance(no, ast.Import) else [no.module or ""] if isinstance(no, ast.ImportFrom) else []
            for nome in nomes:
                arquivo = next((p / f"{nome}.py" for p in pastas if (p / f"{nome}.py").exists()), None)
                if arquivo and arquivo not in achados:
                    achados.append(arquivo)
                    fila.append(arquivo)
    return achados


def _trocado(codigo: str, trocas: Iterable[tuple[ast.expr, str]]) -> str:
    """O código com outro texto no lugar destas expressões. O resto fica letra por letra."""
    linhas = codigo.encode().splitlines(keepends=True)
    onde = [0]
    for l in linhas:
        onde.append(onde[-1] + len(l))
    dados = b"".join(linhas)
    for no, novo in sorted(trocas, key=lambda t: (-t[0].lineno, -t[0].col_offset)):
        a, b = onde[no.lineno - 1] + no.col_offset, onde[(no.end_lineno or 0) - 1] + (no.end_col_offset or 0)
        dados = dados[:a] + novo.encode() + dados[b:]
    return dados.decode()


def _atribuicoes(codigo: str) -> dict[str, ast.expr]:
    return {no.targets[0].id: no.value for no in ast.parse(codigo).body if isinstance(no, ast.Assign) and isinstance(no.targets[0], ast.Name)}


def sem_o_horario(codigo: str) -> str:
    """horario.py sem as compras. Quem as põe de volta na memória é contato/escrita_versoes/roda.py."""
    da = _atribuicoes(codigo)
    return _trocado(codigo, [(da["TABELA"], "[]"), (da["VIZINHO"], "[]"), (da["ENDERECO_DE_OBRAS"], "''")])


def sem_as_fontes(codigo: str) -> str:
    """lista_por_objeto.py sem o nome dos termos publicados e sem o trecho copiado deles. O que é de lei fica."""
    trocas: list[tuple[ast.expr, str]] = []
    fontes = _atribuicoes(codigo)["FONTES"]
    assert isinstance(fontes, ast.Dict)
    de_lei = [f"{ast.get_source_segment(codigo, k)}: {ast.get_source_segment(codigo, v)}" for k, v in zip(fontes.keys, fontes.values, strict=True) if str(ast.literal_eval(k or ast.Constant(""))).startswith("lei")]
    trocas.append((fontes, "{" + ", ".join(de_lei) + "}"))
    for no in ast.walk(ast.parse(codigo)):
        if isinstance(no, ast.Call) and isinstance(no.func, ast.Name) and no.func.id in ("P", "S"):
            n = 4 if no.func.id == "P" else 3
            if len(no.args) > n and isinstance(no.args[n], ast.Constant) and no.args[n].value:
                trocas.append((no.args[n], "''"))
    return _trocado(codigo, trocas)


def _na_pasta(pasta: Path, codigo: str) -> Any:
    """Roda um pedaço de código na pasta da versão, noutro processo, e lê o JSON que ele escreve."""
    r = subprocess.run([sys.executable, "-B", "-c", codigo], cwd=pasta, capture_output=True, text=True, check=False)
    if r.returncode:
        raise SystemExit(f"a pasta {pasta.name} nao respondeu: {r.stderr[-400:]}")
    return json.loads(r.stdout)


def tabelas_da_sem_ia(pasta: Path) -> dict[str, Any]:
    return _na_pasta(pasta, "import json, horario as h, lista_por_objeto as l; print(json.dumps({'horario': [list(x) for x in h.TABELA], 'vizinho': [[a, str(d), f] for a, d, f in h.VIZINHO], "
                            "'endereco_de_obras': h.ENDERECO_DE_OBRAS, 'fontes': {k: [v[0], list(v[1]), ''] for k, v in l.FONTES.items() if not k.startswith('lei')}}, ensure_ascii=False))")


def _base(pasta: Path) -> tuple[Path, str]:
    """(a pasta com a lei, os formatos e as versões, o nome por que esta versão procura os arquivos dela em versoes/). A congelada tem o nome da versão com _congelada no fim."""
    dentro = pasta / "o_que_ela_le"
    return dentro if dentro.is_dir() else pasta.parents[1], pasta.name.removesuffix("_congelada")


def ler_sem_ia(pasta: Path) -> dict[str, bytes]:
    saem = {a.name: a.read_bytes() for a in o_que_importa(pasta / "escreve.py", [pasta])}
    saem["horario.py"] = sem_o_horario(saem["horario.py"].decode()).encode()
    saem["lista_por_objeto.py"] = sem_as_fontes(saem["lista_por_objeto.py"].decode()).encode()
    saem[LEI] = (pasta.parents[1] / LEI).read_bytes()
    return saem


def ler_agente(pasta: Path) -> dict[str, bytes]:
    """Os arquivos do agente redator, nos mesmos lugares em que ele os procura: a pasta de cima com a lei e os formatos, e versoes/ com ele e com a primeira versão, de onde ele usa funções."""
    base, nome_dela = _base(pasta)
    primeira = base / "versoes" / "agente_redator"
    achados = o_que_importa(pasta / "escreve.py", [pasta, base / "versoes", primeira, base / "confere"])
    saem = {f"versoes/{nome_dela}/{a.name}" if a.parent == pasta else str(a.relative_to(base)): a.read_bytes() for a in achados if a.name != "separa_entrada.py"}
    textos = "\n".join(a.read_text(encoding="utf-8") for a in achados)
    for nome in ("especificacao.txt", LEI):
        saem[nome] = (base / nome).read_bytes()
    saem["versoes/agente_redator/como_entregar.txt"] = (primeira / "como_entregar.txt").read_bytes()
    for arquivo in sorted((base / FORMATOS).glob("*.txt")):
        if f"'{arquivo.name}'" in textos:
            saem[f"{FORMATOS}/{arquivo.name}"] = DE_QUE_COMPRA.sub("", arquivo.read_text(encoding="utf-8")).encode()
    for arquivo in sorted((*pasta.glob("*.txt"), *pasta.glob("*.json"))):          # só o que o código dela abre pelo nome
        if f"'{arquivo.name}'" in textos and arquivo.name != FORA_DO_PACOTE:
            saem[f"versoes/{nome_dela}/{arquivo.name}"] = arquivo.read_bytes()
    return saem


def prazos_mais_comuns(pasta: Path) -> dict[str, Any]:
    """A contagem que usos.py faz nas compras dos casos: {"produto" ou "servico": {"quantas": n, "prazos": {nome: {prazo: em quantas}}}}."""
    base, _ = _base(pasta)
    return _na_pasta(base / "versoes" / "agente_redator", "import json, usos; q, s = usos.conta(); print(json.dumps({n: {'quantas': q[b], 'prazos': {k: dict(c.most_common()) for k, c in s[b].items()}} "
                                                          "for n, b in (('produto', True), ('servico', False))}, ensure_ascii=False))")


def o_que_nao_pode(arquivos: dict[str, bytes]) -> list[str]:
    """Os nomes do que não pode ir para um repositório público, sem repetir o dado."""
    return [f"{nome}: {o_que}, linha {texto.count(chr(10), 0, m.start()) + 1}" for nome, dados in arquivos.items() for texto in [dados.decode()] for o_que, padrao in PROIBIDO.items() for m in re.finditer(padrao, texto)]


def _da_pasta(pasta: Path) -> str:
    """O sha256 do que a pasta tem, arquivo por arquivo, menos as saídas: é o que diz que ninguém a mudou."""
    lidos = [p for p in sorted(pasta.rglob("*")) if p.is_file() and p.suffix in (".py", ".txt", ".json", ".yaml") and not re.search(r"saidas|rodada_|__pycache__|testes/", str(p.relative_to(pasta)))]
    return sha("".join(f"{sha(p.read_bytes())}  {p.relative_to(pasta)}\n" for p in lidos).encode())


def copiar(sem_ia: Path, agente: Path, destino: Path, tabelas: Path) -> dict[str, Any]:
    if RAIZ in tabelas.resolve().parents:
        raise SystemExit("o arquivo das tabelas tem de ficar fora do repositorio")
    prontos = {"sem_ia": ler_sem_ia(sem_ia), "agente_redator": ler_agente(agente)}
    prontos["agente_redator"]["prazos_mais_comuns.json"] = (json.dumps(prazos_mais_comuns(agente), ensure_ascii=False, indent=1) + "\n").encode()
    if ruins := [f"{v}/{x}" for v, arquivos in prontos.items() for x in o_que_nao_pode(arquivos)]:
        raise SystemExit("nada foi copiado. O repositorio e publico, e isto nao pode entrar:\n" + "\n".join(ruins))
    versoes = {v: {"pasta": pasta.name, "nome": nome.removesuffix("_congelada"), "sha256_da_pasta": _da_pasta(pasta), "arquivos": {n: sha(d) for n, d in sorted(prontos[v].items())}}
               for v, pasta, nome in (("sem_ia", sem_ia, sem_ia.name), ("agente_redator", agente, agente.name))}
    with tempfile.TemporaryDirectory(dir=destino) as montagem:
        for v, arquivos in prontos.items():
            for nome, dados in arquivos.items():
                (Path(montagem) / v / nome).parent.mkdir(parents=True, exist_ok=True)
                (Path(montagem) / v / nome).write_bytes(dados)
            shutil.rmtree(destino / v, ignore_errors=True)
            os.replace(Path(montagem) / v, destino / v)
    (destino / "versoes.json").write_text(json.dumps(versoes, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    ultimas = agente / FORA_DO_PACOTE
    tabelas.write_text(json.dumps({"sem_ia": tabelas_da_sem_ia(sem_ia), "agente_redator": {"ultimas_compras": [{k: x[k] for k in x if k != "prova"} for x in json.loads(ultimas.read_text(encoding="utf-8"))]}},
                                  ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return versoes


def main(argumentos: Sequence[str] | None = None) -> None:
    a = argparse.ArgumentParser(description="Copia as duas versões do programa que escreve o estudo técnico e o termo de referência")
    a.add_argument("--sem-ia", type=Path, required=True)
    a.add_argument("--agente-redator", type=Path, required=True)
    a.add_argument("--tabelas", type=Path, required=True, help="onde gravar os dados tirados de compras publicadas, fora do repositório")
    a.add_argument("--destino", type=Path, default=DESTINO)
    o = a.parse_args(argumentos)
    versoes = copiar(o.sem_ia.resolve(), o.agente_redator.resolve(), o.destino, o.tabelas)
    for v, x in versoes.items():
        print(f"{v}: {x['pasta']}, {len(x['arquivos'])} arquivos, sha256 da pasta {x['sha256_da_pasta']}")


if __name__ == "__main__":
    main()
