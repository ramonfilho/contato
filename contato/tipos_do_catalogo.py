"""De que tipo é cada classe e cada grupo do Catálogo Federal, material ou serviço, sem ler o catálogo a cada página (31/12/2026).

Para que serve: a pergunta da linha do plano mostra ao modelo só os assuntos do tipo do pedido (contato/complemento_do_pedido.py). O tipo de cada assunto saía de um SELECT DISTINCT no catálogo
inteiro, que tem 350 mil itens e 240 MB em disco. Era a parte mais cara de abrir e de confirmar o Complete o pedido, as páginas que passaram de 3 segundos no teste do ar.
Entrada: contato/dados/tipos_do_catalogo.json, os cerca de 700 nomes de classe e de grupo do catálogo, que é público. Saída: {nome sem acento nem pontuação: "material", "servico" ou "os dois"}.
O nome novo que ainda não está no arquivo vai nas duas listas da pergunta, como já ia o nome que não é do catálogo, e nada quebra.
Para refazer o arquivo, com um banco que tenha o catálogo: CONTATO_COMPRAS_BANCO_URL=<endereço> python -m contato.tipos_do_catalogo
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path

from contato import config, db
from contato.passado_das_compras import mapa_dos_acentos

ARQUIVO = Path(__file__).parent / "dados" / "tipos_do_catalogo.json"
OS_DOIS = "os dois"


def nome_igual(texto: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", mapa_dos_acentos(texto or "").lower())


@lru_cache(maxsize=1)
def tipos() -> Mapping[str, str]:
    return json.loads(ARQUIVO.read_text(encoding="utf-8"))["tipos"]


def do_banco(con: db.Conexao) -> dict[str, str]:
    """A mesma conta, no catálogo que está no banco. Lê a tabela inteira, e por isso nenhuma página a chama."""
    achados: dict[str, set[str]] = defaultdict(set)
    for l in con.execute("SELECT DISTINCT tipo, classe_nome, grupo_nome FROM item_do_catalogo_federal").fetchall():
        for nome in filter(None, map(nome_igual, (l["classe_nome"], l["grupo_nome"]))):
            achados[nome].add(l["tipo"])
    return {nome: next(iter(t)) if len(t) == 1 else OS_DOIS for nome, t in sorted(achados.items())}


def main() -> int:
    novos = do_banco(db.conectar(config.carregar("compras"), migrar_ao_abrir=False))
    ARQUIVO.write_text(json.dumps({"tipos": novos}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(f"{len(novos)} nomes gravados em {ARQUIVO}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
