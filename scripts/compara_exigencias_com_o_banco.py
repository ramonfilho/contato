"""Compara o texto das exigências guardado no banco do piloto com os dois arquivos do repositório (item 0.1.5, 23/12/2026).

Para que serve: provar que cada exigência em vigor no banco tem o mesmo texto do arquivo que a publicação carregou.
Entrada: o arquivo JSON com a resposta da operação exigencias.textos da função do banco. Este programa não chama a nuvem.
O que acontece: junta as linhas pela chave e compara todos os campos com contato/dados/exigencias_da_lei_e_dos_decretos.jsonl e
contato/dados/exigencias_das_decisoes.jsonl, letra por letra.
Saída: uma linha com as contagens e uma linha por exigência que falta, sobra ou difere (com os campos). Código 0 quando tudo é igual,
1 quando há diferença e 2 quando a resposta é de erro.

Uso: python scripts/compara_exigencias_com_o_banco.py RESPOSTA.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contato import exigencias_da_compra as lista  # noqa: E402


def dos_arquivos() -> dict[str, dict]:
    """As duas listas do repositório pela chave. A da lei e dos decretos não tem link nem tribunal, e no banco os dois ficam vazios."""
    linhas = [{"link": None, "tribunal": None, **e} for e in lista.carregar()] + lista.carregar_decisoes()
    return {e["chave"]: e for e in linhas}


def main(argumentos: list[str]) -> int:
    if len(argumentos) != 1:
        print("uso: compara_exigencias_com_o_banco.py RESPOSTA.json", file=sys.stderr)
        return 2
    resposta = json.loads(Path(argumentos[0]).read_text(encoding="utf-8"))
    if resposta.get("ok") is not True or resposta.get("op") != "exigencias.textos":
        print(f"a resposta nao e de exigencias.textos com ok: {resposta.get('erro')}", file=sys.stderr)
        return 2
    linhas = resposta["resultado"]["exigencias"]
    banco, arquivo = {e["chave"]: e for e in linhas}, dos_arquivos()
    diferentes = {chave: [c for c in lista.CAMPOS_DECISAO if banco[chave].get(c) != arquivo[chave][c]]
                  for chave in sorted(set(banco).intersection(arquivo))}
    iguais = sum(not campos for campos in diferentes.values())
    print(f"{len(linhas)} no banco, {len(arquivo)} nos arquivos, {iguais} iguais em todos os campos")
    for chave in sorted(set(arquivo) - set(banco)):
        print(f"falta no banco: {chave}")
    for chave in sorted(set(banco) - set(arquivo)):
        print(f"sobra no banco: {chave}")
    for chave, campos in diferentes.items():
        if campos:
            print(f"diferente: {chave} ({', '.join(campos)})")
    return 0 if iguais == len(arquivo) == len(linhas) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
