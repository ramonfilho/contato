"""Carga da medida e do método dos textos que o Mac subiu para a nuvem em 19/12/2026 (passo da publicação da migração 0018).

Entrada: o arquivo do Mac com uma linha JSON por texto (chave_compra, sequencial_documento, metodo, texto e a medida da época), hoje
~/Desktop/bring_data/leitura_do_piloto_2026-12-18/textos_dos_documentos_com_legibilidade_2026-12-19.jsonl (376 linhas).
O que acontece:
1- Cada texto é medido de novo por contato/qualidade_do_texto.py, o mesmo código que a nuvem usa ao gravar. A medida do arquivo não
   é copiada: em 160 das 376 linhas o lixo do arquivo difere em até 0,002 do código de hoje, porque foi calculado com uma lista de
   caracteres anterior.
2- Cada linha vira um item com o md5 do texto como o banco o guarda (documentos_da_compra.texto_guardado), o método e a medida. O
   texto não vai de novo para a nuvem.
3- Sem --envia, o script só mostra o que mandaria. Com --envia, manda lotes de 100 à operação documentos_da_compra.gravar_medidas da
   função carga-mapa-compras-banco, que grava a medida só onde o md5 do texto do banco confere. O texto do banco que é outro (o Mac
   melhorou depois de subir) e o que não existe voltam contados, e medir_textos mede esses depois, com o método nulo.
Saída: o resumo em JSON. Repetir regrava a mesma medida, sem duplicar nada.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from contato import documentos_da_compra
from contato import qualidade_do_texto as qualidade

FUNCAO = "carga-mapa-compras-banco"
LOTE = 100
CAMPOS_DA_MEDIDA = ("legibilidade", "lixo", "paginas", "paginas_ruins", "ilegivel")


def item(linha: dict) -> dict:
    texto = linha["texto"]
    n = qualidade.nota(texto)
    return {"chave_compra": linha["chave_compra"], "sequencial_documento": int(linha["sequencial_documento"]),
            "metodo": linha.get("metodo") or None,
            "md5": hashlib.md5(documentos_da_compra.texto_guardado(texto).encode("utf-8")).hexdigest(),
            "legibilidade": n.legibilidade, "lixo": n.lixo, "paginas": n.paginas, "paginas_ruins": n.paginas_ruins,
            "ilegivel": n.ilegivel, "fonte_quebrada": n.fonte_quebrada, "motivo": n.motivo}


def itens_do_arquivo(arquivo: Path) -> tuple[list[dict], dict]:
    itens, metodos, medida_mudou, ruins = [], collections.Counter(), 0, 0
    for texto_da_linha in Path(arquivo).read_text(encoding="utf-8").splitlines():
        linha = json.loads(texto_da_linha)
        if not linha.get("texto"):
            continue
        i = item(linha)
        itens.append(i)
        metodos[i["metodo"]] += 1
        medida_mudou += any(k in linha and linha[k] != i[k] for k in CAMPOS_DA_MEDIDA)
        ruins += i["motivo"] is not None
    return itens, {"linhas_com_texto": len(itens), "metodos": dict(metodos), "medida_do_arquivo_diferente_da_de_hoje": medida_mudou,
                   "textos_que_nao_sao_bons": ruins}


def _roda(comando: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(comando, capture_output=True, text=True, check=False)


def envia(itens: list[dict], perfil: str = "agentes", roda=_roda, lote: int = LOTE) -> dict:
    soma = collections.Counter()
    diferentes, ausentes = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for inicio in range(0, len(itens), lote):
            entrada, saida = Path(tmp) / "in.json", Path(tmp) / "out.json"
            saida.unlink(missing_ok=True)
            entrada.write_text(json.dumps({"op": "documentos_da_compra.gravar_medidas", "medidas": itens[inicio:inicio + lote]}))
            roda(["aws", "lambda", "invoke", "--profile", perfil, "--region", "us-east-1", "--function-name", FUNCAO,
                  "--cli-binary-format", "raw-in-base64-out", "--cli-read-timeout", "120", "--payload", f"fileb://{entrada}", str(saida)])
            resposta = json.loads(saida.read_text()) if saida.exists() else {"ok": False, "erro": "sem resposta"}
            if not resposta.get("ok"):
                return {"ok": False, "parou_no_item": inicio, "erro": resposta.get("erro"), **soma}
            r = resposta["resultado"]
            soma.update({k: r[k] for k in ("gravadas", "enfileirados", "texto_diferente", "sem_texto")})
            diferentes += r["diferentes"]
            ausentes += r["ausentes"]
    return {"ok": True, **soma, "diferentes": diferentes, "ausentes": ausentes}


def principal(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("arquivo", type=Path)
    ap.add_argument("--envia", action="store_true", help="manda à nuvem. Sem ele, só mostra o que mandaria")
    ap.add_argument("--perfil", default="agentes")
    args = ap.parse_args(argv)
    itens, resumo = itens_do_arquivo(args.arquivo)
    if args.envia:
        resumo["nuvem"] = envia(itens, args.perfil)
    print(json.dumps(resumo, ensure_ascii=False, indent=1))
    return 0 if resumo.get("nuvem", {"ok": True})["ok"] else 1


if __name__ == "__main__":
    sys.exit(principal())
