"""Quantos órgãos a seleção pelo tipo jurídico da carga da Receita acrescenta, por tipo, e quantos ganham a anotação
nome_e_registro_da_receita_discordam, contados na lista da medição de 11/12/2026 e comparados com o desenho (12/12/2026).

    python analises/contagens/conta_filtro_receita_por_tipo_juridico.py <lista.json> [--uf MG]

Entrada: o arquivo `dados/desenho_inclusao_orgaos_2026-12-11_lista.json` da pasta de trabalho do Escritório, com os 3.254
estabelecimentos ativos de novembro de 2026 que estão fora do CNAE alvo e têm nome de água, de previdência ou de consórcio,
ou registro de consórcio (campos: cnpj, tipo, nat, uf, matriz, cnae). Ele não traz o nome, então a regra de nome não roda
aqui: o que a lista chama de "agua" e "previdencia" é o nome lido na medição, "consorcio" é o registro de consórcio (1210 e
1228), e "nome_consorcio_outra_natureza" é a palavra consórcio no nome com registro municipal comum.

O que acontece: cada linha passa pelas listas de código de `contato.fontes.receita` (NATUREZAS_MUNICIPAIS e
NATUREZAS_CONSORCIO) e pela mesma regra de concordância de `nome_e_registro_discordam`, só que lida pelo tipo da lista em vez
do nome. A parte dos 646 com registro de consórcio que tem a palavra no nome não dá para contar sem o nome, e o desenho
mediu 460 com a palavra e 186 sem: o programa usa esses dois números e diz que são do desenho.

Saída: a tabela por tipo (Brasil e a UF pedida), a anotação por grupo e a comparação com o desenho (2.966 que entram pelo
filtro do desenho, mais 186 e 20 que entram com a anotação, 507 com a anotação no total). Nada é gravado em lugar nenhum.

Fora da conta (12/12/2026): a lista não traz o nome nem o registro 3999, então a associação de municípios (tipo
associacao_de_municipios, pelo nome, com registro 3999 ou de consórcio) e a agência reguladora intermunicipal (que fica
fora pelo nome mesmo com registro de consórcio) não dão para separar aqui. Os 646 com registro de consórcio da lista
incluem as 3 associações e as 15 agências que a contagem do Portal achou (consorcios_e_associacoes_2026-12-12.md, no
repositório empregabilidade).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from contato.fontes import receita  # noqa: E402

DESENHO = {"agua": 540, "previdencia": 1966, "consorcio_com_a_palavra": 460, "consorcio_sem_a_palavra": 186,
           "nome_consorcio_outra_natureza": 20, "entram_pelo_filtro_do_desenho": 2966, "anotados": 507, "minas": 417}


def contar(linhas: list[dict], uf: str | None = None) -> dict:
    """Quem entra, por tipo, e quem ganha a anotação, pelas listas de código do filtro."""
    municipais, consorcios = set(receita.NATUREZAS_MUNICIPAIS), set(receita.NATUREZAS_CONSORCIO)
    concordam_com_agua = {receita.NATUREZA_AUTARQUIA_MUNICIPAL}
    concordam_com_previdencia = {receita.NATUREZA_AUTARQUIA_MUNICIPAL, *receita.NATUREZAS_FUNDO_MUNICIPAL}
    entram: Counter = Counter()
    anotados: Counter = Counter()
    fora: Counter = Counter()
    for linha in linhas:
        if uf and linha["uf"] != uf:
            continue
        tipo, nat = linha["tipo"], linha["nat"]
        if tipo == "agua" and nat in municipais:
            entram["saae"] += 1
            anotados["agua_com_outro_registro_municipal"] += nat not in concordam_com_agua
        elif tipo == "previdencia" and nat in municipais:
            entram["rpps"] += 1
            anotados["previdencia_com_outro_registro_municipal"] += nat not in concordam_com_previdencia
        elif tipo == "consorcio" and nat in consorcios:
            entram["consorcio"] += 1
        elif tipo == "nome_consorcio_outra_natureza" and nat in municipais:
            entram["consorcio"] += 1
            anotados["nome_de_consorcio_com_registro_municipal_comum"] += 1
        else:
            fora[f"{tipo}_{nat}"] += 1
    return {"entram": dict(entram), "anotados": dict(anotados), "fora": dict(fora), "total": sum(entram.values())}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("lista")
    parser.add_argument("--uf", default="MG")
    args = parser.parse_args(argv)
    linhas = json.loads(Path(args.lista).read_text(encoding="utf-8"))
    brasil, uf = contar(linhas), contar(linhas, args.uf)
    # Os 646 com registro de consórcio: a palavra no nome não está na lista, e a divisão 460 e 186 é a do desenho.
    com_registro_de_consorcio = brasil["entram"].get("consorcio", 0) - brasil["anotados"].get("nome_de_consorcio_com_registro_municipal_comum", 0)
    sem_a_palavra = DESENHO["consorcio_sem_a_palavra"] if com_registro_de_consorcio == DESENHO["consorcio_com_a_palavra"] + DESENHO["consorcio_sem_a_palavra"] else None
    anotados = sum(brasil["anotados"].values()) + (sem_a_palavra or 0)
    pelo_filtro_do_desenho = brasil["total"] - (sem_a_palavra or 0) - brasil["anotados"].get("nome_de_consorcio_com_registro_municipal_comum", 0)
    resultado = {
        "lista": {"linhas": len(linhas), "uf": args.uf},
        "entram_por_tipo_brasil": brasil["entram"], f"entram_por_tipo_{args.uf}": uf["entram"],
        "entram_no_total": brasil["total"], f"entram_no_total_{args.uf}": uf["total"],
        "anotacao_1_por_grupo": {**brasil["anotados"], "registro_de_consorcio_sem_a_palavra_no_nome (do desenho, sem nome na lista)": sem_a_palavra},
        "anotacao_1_no_total": anotados, "anotacao_0_no_total": brasil["total"] - anotados,
        "ficam_fora_por_tipo_e_registro": brasil["fora"],
        "comparacao_com_o_desenho": {
            "agua": (brasil["entram"].get("saae", 0), DESENHO["agua"]),
            "previdencia": (brasil["entram"].get("rpps", 0), DESENHO["previdencia"]),
            "consorcio_com_registro_de_consorcio": (com_registro_de_consorcio, DESENHO["consorcio_com_a_palavra"] + DESENHO["consorcio_sem_a_palavra"]),
            "nome_de_consorcio_com_registro_municipal_comum": (brasil["anotados"].get("nome_de_consorcio_com_registro_municipal_comum", 0), DESENHO["nome_consorcio_outra_natureza"]),
            "entram_pelo_filtro_do_desenho": (pelo_filtro_do_desenho, DESENHO["entram_pelo_filtro_do_desenho"]),
            "anotados": (anotados, DESENHO["anotados"]),
            f"{args.uf}_pelo_filtro_do_desenho_mais_os_anotados": (uf["total"], DESENHO["minas"]),
        },
    }
    print(json.dumps(resultado, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
