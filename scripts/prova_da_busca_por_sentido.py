"""Calibra e prova a busca por sentido da base de leitura do redator (item 0.1.4, Decisão 91 de 22/12/2026), com os pedidos reais.

Entrada:
- um esquema do Postgres de teste já carregado com a base de Contagem (scripts/prova_da_base_de_leitura.py --etapa carregar --manter);
- os vetores, que saem do modelo da nuvem (desde a Decisão 118, o modelo aberto da função carga-mapa-compras-sentido): o script pede à
  cópia noturna (carga-mapa-compras-copia, operação à mão vetor_de_sentido.calcular, pelo AWS CLI com o perfil agentes), em lotes de
  vs.TEXTOS_POR_CHAMADA textos, o objeto da compra com o tipo "passage" e o pedido com o tipo "query", e guarda cada vetor num arquivo
  de cache (--cache), com o modelo e o tipo na chave, para nenhum texto ser calculado duas vezes;
- o conjunto novo de 22/12/2026 (--conjunto-novo: 20 compras feitas e 20 nunca compradas, cada uma no texto do portal e em paráfrase).
O que acontece:
1- --etapa vetores: calcula o vetor de cada compra do esquema e de cada pedido das listas abaixo, e grava os das compras na tabela
   vetor_de_sentido_da_compra do esquema, pelo mesmo vetor_de_sentido.gravar da função do banco.
2- --etapa calibrar: nas 64 formas da calibração (32 compras, sem TransCon e FUNEC, cada uma no portal e em paráfrase), roda
   base_de_leitura.buscar com o vetor, lê a maior semelhança das palavras e a maior de sentido em Contagem, e acha o limiar de sentido
   que acerta mais rótulos pela regra "tem compra parecida = palavras de 0,300 para cima OU sentido do limiar para cima". Empate: o
   limiar mais longe da nota mais próxima, entre as formas que as palavras sozinhas ainda não acendem (o mesmo método de sempre).
3- --etapa provar --limiar L: com o limiar congelado, roda a busca uma vez no conjunto novo (achadas no portal, achadas em paráfrase,
   falsas) e, para ver se alguma compra deixa de ser achada, nos 52 pedidos, nas 46 formas do gabarito novo e na armadilha da usina.
   Achada é "tem compra parecida" com a compra do topo entre as aceitas. Falsa é "tem" num pedido de coisa que Contagem nunca comprou.
Saída: o relatório no terminal e um JSON com cada pedido (--saida). O custo é o estimado pelo tempo da função do modelo.

Uso: ~/.venvs/contato/bin/python scripts/prova_da_busca_por_sentido.py --esquema base_leitura_N --etapa vetores|calibrar|provar
     [--limiar L] [--conjunto-novo ARQUIVO] [--cache ARQUIVO] [--saida ARQUIVO]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import gabarito_da_base_de_leitura as gabarito  # noqa: E402
import gabarito_do_sinal_da_base_de_leitura as sinal  # noqa: E402

from contato import base_de_leitura, db  # noqa: E402
from contato import vetor_de_sentido as vs  # noqa: E402
from contato.lambdas import compras_banco  # noqa: E402

URL_TESTE = "postgresql://127.0.0.1:5499/contato_teste"
FUNCAO = "carga-mapa-compras-copia"
PERFIL = "agentes"
REGIAO = "us-east-1"
CACHE_PADRAO = Path.home() / "Desktop/bring_data/medidas_do_piloto_2026-12-22/sentido/vetores.json"
CONJUNTO_PADRAO = Path.home() / "Desktop/empregabilidade/estrategia/escritorio_2026-10/dados/conjunto_novo_base_de_leitura_2026-12-22.txt"
LOTE = vs.TEXTOS_POR_CHAMADA


def _chave(texto: str, tipo: str = vs.TIPO_PEDIDO) -> str:
    return hashlib.sha256(f"{vs.MODELO}|{tipo}|{vs.texto_do_vetor(texto)}".encode("utf-8")).hexdigest()


class Vetores:
    """Os vetores do cache e os que faltam, pedidos à cópia na nuvem. Soma o custo do que foi calculado nesta rodada."""
    def __init__(self, cache: Path):
        self.cache = cache
        self.dados = json.loads(cache.read_text()) if cache.exists() else {}
        self.custo = 0.0
        self.chamadas = 0

    def pedir(self, textos: list[str], tipo: str = vs.TIPO_PEDIDO) -> None:
        faltam = sorted({_chave(t, tipo): t for t in textos if _chave(t, tipo) not in self.dados}.items())
        for i in range(0, len(faltam), LOTE):
            lote = faltam[i:i + LOTE]
            with tempfile.TemporaryDirectory() as pasta:
                carga, saida = Path(pasta) / "carga.json", Path(pasta) / "saida.json"
                carga.write_text(json.dumps({"op": "vetor_de_sentido.calcular", "textos": [t for _, t in lote], "tipo": tipo},
                                            ensure_ascii=False))
                subprocess.run(["aws", "lambda", "invoke", "--profile", PERFIL, "--region", REGIAO, "--function-name", FUNCAO,
                                "--cli-binary-format", "raw-in-base64-out", "--cli-read-timeout", "300", "--payload", f"fileb://{carga}",
                                str(saida)], check=True, capture_output=True, timeout=330)
                resposta = json.loads(saida.read_text())
            if not resposta.get("ok"):
                raise SystemExit(f"a cópia recusou o cálculo: {str(resposta)[:300]}")
            r = resposta["resultado"]
            self.custo += r["custo_usd"]
            self.chamadas += len(lote)
            for (chave, _), vetor in zip(lote, r["vetores"], strict=True):
                self.dados[chave] = vetor
            self.cache.parent.mkdir(parents=True, exist_ok=True)
            self.cache.write_text(json.dumps(self.dados))
            print(f"   {len(lote)} vetores ({tipo}, US$ {r['custo_usd']:.6f}, {r['ms']:.0f} ms na nuvem)", flush=True)

    def de(self, texto: str, tipo: str = vs.TIPO_PEDIDO) -> str:
        return self.dados[_chave(texto, tipo)]


def formas_da_calibracao() -> list[tuple[str, bool]]:
    tem, sem = sinal.calibracao_sem_transcon_e_funec(gabarito.CALIBRACAO_TEM_PARECIDA, gabarito.CALIBRACAO_SEM_PARECIDA)
    return [(t, rotulo) for lista, rotulo in ((tem, True), (sem, False)) for k, o in lista for t in (o, sinal.PARAFRASES_DA_CALIBRACAO[k])]


def conjunto_novo(arquivo: Path) -> dict:
    texto = arquivo.read_text(encoding="utf-8")
    return json.loads(texto[texto.index("{"):])


def listas_da_prova(arquivo: Path) -> dict[str, list[tuple[dict, bool]]]:
    novo = conjunto_novo(arquivo)
    return {"conjunto novo": [(c, True) for c in novo["comprou"]] + [(c, False) for c in novo["nunca"]],
            "52 pedidos": [(c, True) for c in sinal.PROVA_COMPROU_SEM_TRANSCON_E_FUNEC] + [(c, False) for c in sinal.PROVA_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC],
            "46 formas": [(c, True) for c in sinal.GABARITO_NOVO_COMPROU_SEM_TRANSCON_E_FUNEC] + [(c, False) for c in sinal.GABARITO_NOVO_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC]}


def todos_os_textos(arquivo: Path) -> list[str]:
    textos = [t for t, _ in formas_da_calibracao()] + [sinal.ARMADILHA_DO_RADICAL]
    for casos in listas_da_prova(arquivo).values():
        textos += [c[forma] for c, _ in casos for forma in ("portal", "parafrase")]
    return textos


def etapa_vetores(con: db.Conexao, vetores: Vetores, arquivo: Path) -> None:
    compras = []
    depois = None
    while True:
        pagina = vs.pendentes(con, vs.COMPRAS_POR_PAGINA, depois)
        compras += pagina["compras"]
        if len(pagina["compras"]) < vs.COMPRAS_POR_PAGINA:
            break
        depois = pagina["compras"][-1]["chave_compra"]
    print(f"compras sem vetor no esquema: {len(compras)}", flush=True)
    textos = todos_os_textos(arquivo)
    vetores.pedir([c["texto"] for c in compras], vs.TIPO_COMPRA)
    vetores.pedir(textos, vs.TIPO_PEDIDO)
    for i in range(0, len(compras), vs.COMPRAS_POR_PAGINA):
        lote = compras[i:i + vs.COMPRAS_POR_PAGINA]
        vs.gravar(con, vs.MODELO, vs.DIMENSOES, [{"chave_compra": c["chave_compra"], "hash_do_texto": c["hash_do_texto"],
                                                  "vetor": vetores.de(c["texto"], vs.TIPO_COMPRA)} for c in lote])
    print(f"gravados: {len(compras)} vetores de compra. Pedidos: {len(set(map(_chave, textos)))} textos diferentes. "
          f"Calculado nesta rodada: {vetores.chamadas} vetores, US$ {vetores.custo:.6f}", flush=True)


def _buscar(con: db.Conexao, usuario: int, texto: str, vetores: Vetores) -> dict:
    return base_de_leitura.buscar(con, usuario, tipo=base_de_leitura.TERMO_DE_REFERENCIA, objeto=texto, vetor_do_pedido=vetores.de(texto))


def melhor_limiar_com_ou(t: list[tuple[float, float]], n: list[tuple[float, float]], limiar_palavras: float) -> tuple[float, int]:
    """O limiar de sentido que acerta mais rótulos com a regra "palavras >= limiar_palavras OU sentido >= limiar". t e n são pares
    (palavras, sentido) das formas com e sem compra parecida. Empate: o limiar mais longe da nota de sentido mais próxima, entre as
    formas que as palavras sozinhas não acendem (as únicas que o limiar de sentido muda)."""
    livres = sorted({s for w, s in t + n if w < limiar_palavras})
    candidatos = [0.0] + [(a + b) / 2 for a, b in zip(livres, livres[1:], strict=False)] + [(livres[-1] if livres else 1.0) + 1e-6]
    def acertos(limiar: float) -> int:
        return sum(w >= limiar_palavras or s >= limiar for w, s in t) + sum(not (w >= limiar_palavras or s >= limiar) for w, s in n)
    melhor = max(acertos(c) for c in candidatos)
    empatados = [c for c in candidatos if acertos(c) == melhor]
    return max(empatados, key=lambda c: min((abs(c - x) for x in livres), default=0.0)), melhor


def etapa_calibrar(con: db.Conexao, usuario: int, vetores: Vetores) -> None:
    base_de_leitura.LIMIAR_DE_SENTIDO = None  # a calibração lê as notas cruas; o sinal ainda é o das palavras
    notas: dict[bool, list[tuple[float, float]]] = {True: [], False: []}
    for texto, rotulo in formas_da_calibracao():
        s = _buscar(con, usuario, texto, vetores)["sinal"]["sentido"]
        notas[rotulo].append((s["maior_semelhanca_em_contagem"], s["maior_em_contagem"]))
    so_palavras = sum(w >= base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA for w, _ in notas[True]) + sum(
        w < base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA for w, _ in notas[False])
    limiar, acertos = melhor_limiar_com_ou(notas[True], notas[False], base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA)
    total = len(notas[True]) + len(notas[False])
    print(f"calibração: {len(notas[True])} formas com compra parecida e {len(notas[False])} sem")
    print(f"   só palavras (limiar {base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA}): acerta {so_palavras} de {total}")
    print(f"   palavras ou sentido: melhor limiar de sentido {limiar:.4f}, acerta {acertos} de {total}")
    for rotulo in (True, False):
        print(f"   sentido das formas {'com' if rotulo else 'sem'} parecida que as palavras não acendem: "
              f"{sorted(round(s, 3) for w, s in notas[rotulo] if w < base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA)}")


def etapa_provar(con: db.Conexao, usuario: int, vetores: Vetores, limiar: float, arquivo: Path, saida: Path | None) -> None:
    base_de_leitura.LIMIAR_DE_SENTIDO = limiar
    resultado = {"limiar_de_palavras": base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA, "limiar_de_sentido": limiar, "res": {}}
    tempos = []
    for lista, casos in listas_da_prova(arquivo).items():
        conta = {"portal": [0, 0], "parafrase": [0, 0], "falsas": 0, "nunca": 0}
        linhas = []
        for caso, comprou in casos:
            aceitas = set(caso.get("aceitas") or [])
            for forma in ("portal", "parafrase"):
                r = _buscar(con, usuario, caso[forma], vetores)
                tempos.append(r["tempos_ms"]["total"])
                tem = r["sinal"]["contagem_tem_compra_parecida"]
                mais = (r["sinal"]["compra_mais_parecida"] or {}).get("chave_compra")
                if comprou:
                    conta[forma][1] += 1
                    conta[forma][0] += bool(tem and mais in aceitas)
                else:
                    conta["nunca"] += 1
                    conta["falsas"] += bool(tem)
                linhas.append({"rot": "comprou" if comprou else "nunca", "nome": caso["nome"], "forma": forma, "tem": tem, "mais": mais,
                               "palavras": r["sinal"]["semelhanca_da_mais_parecida"], "sentido": r["sinal"]["sentido"]["da_mais_parecida"],
                               "lista": [c["chave_compra"] for c in r["compras_parecidas"]], "aceitas": sorted(aceitas)})
        resultado["res"][lista] = {"conta": conta, "linhas": linhas}
        print(f"{lista}: achadas no portal {conta['portal'][0]} de {conta['portal'][1]}, achadas em paráfrase {conta['parafrase'][0]} de "
              f"{conta['parafrase'][1]}, falsas {conta['falsas']} de {conta['nunca']}", flush=True)
    r = _buscar(con, usuario, sinal.ARMADILHA_DO_RADICAL, vetores)
    print(f"armadilha da usina: tem parecida = {r['sinal']['contagem_tem_compra_parecida']} (certo é False), "
          f"sentido {r['sinal']['sentido']['da_mais_parecida']}, palavras {r['sinal']['semelhanca_da_mais_parecida']}")
    tempos.sort()
    print(f"tempo da busca dentro da função, no Mac: mediana {tempos[len(tempos) // 2]:.0f} ms, pior {tempos[-1]:.0f} ms ({len(tempos)} buscas)")
    if saida:
        saida.write_text(json.dumps(resultado, ensure_ascii=False, indent=1))
        print(f"detalhe em {saida}")


def main() -> None:
    uso = argparse.ArgumentParser()
    uso.add_argument("--esquema", required=True)
    uso.add_argument("--etapa", choices=("vetores", "calibrar", "provar"), required=True)
    uso.add_argument("--limiar", type=float, default=None)
    uso.add_argument("--conjunto-novo", type=Path, default=CONJUNTO_PADRAO)
    uso.add_argument("--cache", type=Path, default=CACHE_PADRAO)
    uso.add_argument("--saida", type=Path, default=None)
    a = uso.parse_args()
    if a.etapa == "provar" and a.limiar is None:
        raise SystemExit("--etapa provar pede --limiar (o limiar congelado da calibração)")
    con = db.conectar("compras", f"{URL_TESTE}?options=-c%20search_path%3D{a.esquema}", pasta_migracoes=compras_banco.PASTA)
    vetores = Vetores(a.cache)
    inicio = time.time()
    try:
        usuario = con.execute("SELECT id FROM usuario WHERE email = 'central@prova.invalid'").fetchone()["id"]
        if a.etapa == "vetores":
            etapa_vetores(con, vetores, a.conjunto_novo)
        elif a.etapa == "calibrar":
            etapa_calibrar(con, usuario, vetores)
        else:
            etapa_provar(con, usuario, vetores, a.limiar, a.conjunto_novo, a.saida)
    finally:
        con.close()
    print(f"fim em {time.time() - inicio:.0f} s")


if __name__ == "__main__":
    main()
