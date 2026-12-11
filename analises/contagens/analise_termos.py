#!/usr/bin/env python3
"""Análise dos termos de busca na base de contratos, para o Ramon julgar termo por termo (11/12/2026).

Entrada: o catálogo instancias/produtos.toml desta pasta (os termos de cada produto) e o perfil da AWS.
O que acontece: a base de contratos é dividida em 20 fatias pela chave do contrato (os dois primeiros dígitos do CNPJ
do órgão, de 5 em 5). Cada fatia é lida em pedidos seguidos à função contato-venda-banco, operação
contratos.contar_por_termo (contato/medicao.py), que só lê: ela conta os contratos que cada termo acha pela regra de
texto da marca de produto e sorteia os exemplos pelo md5 de uma semente fixa. Este programa soma as fatias, fica com
os 10 exemplos de menor número de sorteio por termo e escreve o arquivo em Markdown. Nenhum modelo lê nem classifica
contrato, e o programa não julga termo: o veredito é do Ramon.
Com --estado, o que já foi lido fica guardado, e rodar de novo com o mesmo arquivo continua de onde parou. O programa
para sozinho quando o tempo de --teto-s acaba e sai com 3, para ser chamado de novo.
Saída: o arquivo de --saida e, na tela, um resumo em JSON só com contagens.

Uso:
  python3 analises/contagens/analise_termos.py --perfil agentes --estado /caminho/estado.json --saida /caminho/analise.md
  (para contar de novo do zero, apague o arquivo de estado ou passe outro caminho)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ))

from contato import config, medicao  # noqa: E402 - o pacote entra no caminho na linha de cima

FUNCAO = "contato-venda-banco"
OPERACAO = "contratos.contar_por_termo"
EXEMPLOS = medicao.EXEMPLOS_POR_TERMO
CORTE_NO_ARQUIVO = 200
TENTATIVAS = 4
CERTO, FALHOU, FALTA_TEMPO = 0, 1, 3
QUEM_COMPRA = {"prefeitura": "prefeitura", "camara": "Câmara", "fundo_saude": "fundo municipal de saúde",
               "saae": "serviço de água e esgoto", "rpps": "instituto de previdência"}
VEREDITO = {"entra": "entra", "entra_com_condicao": "entra com condição", "nao_entra": "não entra"}
EVIDENCIA = {"pacote": "o produto vem dentro de um sistema maior",
             "sem_ia": "é a versão comum do produto, sem inteligência artificial",
             "servico_de_gente": "é o serviço feito por gente"}


def documentos_json(texto: str) -> list:
    """Os documentos JSON de um texto, na ordem: o aws lambda invoke escreve a resposta e o resumo na mesma saída."""
    leitor, achados, i = json.JSONDecoder(), [], 0
    while i < len(texto or ""):
        if texto[i] not in "{[":
            i += 1
            continue
        try:
            documento, fim = leitor.raw_decode(texto, i)
        except ValueError:
            i += 1
            continue
        achados.append(documento)
        i = fim
    return achados


def pede(perfil: str, regiao: str, pedido: dict) -> dict | None:
    """O resultado da operação, ou None quando a função falhou ou passou do tempo."""
    r = subprocess.run(["aws", "lambda", "invoke", "--profile", perfil, "--region", regiao, "--function-name", FUNCAO,
                        "--cli-binary-format", "raw-in-base64-out", "--cli-read-timeout", "40",
                        "--payload", json.dumps(pedido), "/dev/stdout"], capture_output=True, text=True, check=False)
    resposta = next((d for d in documentos_json(r.stdout) if isinstance(d, dict) and "ok" in d), None)
    return resposta["resultado"] if resposta and resposta.get("ok") is True else None


def fatias() -> list[tuple]:
    """A chave do contrato de 5 em 5 nos dois primeiros dígitos, com a primeira fatia sem começo e a última sem fim."""
    pontos = [None, *[f"{n:02d}" for n in range(5, 100, 5)], None]
    return list(zip(pontos, pontos[1:]))


def junta(acumulado: dict, termos: list) -> None:
    """Soma as contagens de um pedido no acumulado e fica com os exemplos de menor número de sorteio."""
    for item in termos:
        chave = f"{item['produto']}|{item['termo']}"
        soma = acumulado.setdefault(chave, {"so_o_termo": 0, "achou": 0, "prefeitura": 0, "camara": 0, "exemplos": []})
        for campo in ("so_o_termo", "achou", "prefeitura", "camara"):
            soma[campo] += item[campo]
        soma["exemplos"] = sorted(soma["exemplos"] + item["exemplos"], key=lambda e: e["sorteio"])[:EXEMPLOS]


def conta(perfil: str, regiao: str, estado: dict, grava, catalogo_do_pedido: dict | None, trabalhadores: int,
          teto_s: float) -> list[str]:
    """Lê as fatias que faltam, algumas ao mesmo tempo, e devolve as que falharam. O estado é atualizado a cada pedido."""
    trava, falhas, prazo = threading.Lock(), [], time.monotonic() + teto_s

    def anda(fatia: tuple) -> None:
        de, ate = fatia
        chave = f"{de}|{ate}"
        while True:
            with trava:
                parte = estado["fatias"].setdefault(chave, {"proxima": None, "fim": False, "lidos": 0, "pedidos": 0,
                                                            "termos": {}})
                if parte["fim"] or time.monotonic() > prazo:
                    return
                proxima = parte["proxima"]
            pedido = {"op": OPERACAO, "semente": estado["semente"]}
            for campo, valor in (("chave_de", de), ("chave_ate", ate), ("depois_de", proxima),
                                 ("catalogo", catalogo_do_pedido)):
                if valor is not None:
                    pedido[campo] = valor
            resultado = None
            for tentativa in range(TENTATIVAS):
                resultado = pede(perfil, regiao, pedido)
                if resultado is not None:
                    break
                time.sleep(5 * (tentativa + 1))
            with trava:
                if resultado is None:
                    falhas.append(chave)
                    return
                junta(parte["termos"], resultado["termos"])
                parte["lidos"] += resultado["lidos"]
                parte["pedidos"] += 1
                parte["fim"], parte["proxima"] = resultado["fim"], resultado["proxima"]
                estado["termos_no_catalogo_da_nuvem"] = resultado["termos_no_catalogo"]
                grava()

    with ThreadPoolExecutor(max_workers=trabalhadores) as grupo:
        list(grupo.map(anda, fatias()))
    return falhas


def milhar(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def contratos(n: int) -> str:
    return "1 contrato" if n == 1 else f"{milhar(n)} contratos"


def sao_de(n: int, de_quem: str) -> str:
    if n == 0:
        return f"nenhum é de {de_quem}"
    return f"1 é de {de_quem}" if n == 1 else f"{milhar(n)} são de {de_quem}"


def lista_em_frase(itens: list[str], liga: str = "e") -> str:
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + f" {liga} " + itens[-1]


def limpa(texto: str | None, corte: int | None = None) -> str:
    """O texto numa linha só, com vírgula no lugar do ponto e vírgula e hífen no lugar do travessão, cortado em corte."""
    limpo = " ".join((texto or "").replace(";", ",").replace("—", "-").replace("–", "-").split())
    if corte is not None and len(limpo) > corte:
        limpo = limpo[:corte].rstrip() + "..."
    return limpo


def linha_do_exemplo(posicao: int, exemplo: dict) -> str:
    cidade = limpa(exemplo.get("municipio"))
    if cidade and exemplo.get("uf"):
        cidade = f"{cidade}/{exemplo['uf']}"
    partes = [limpa(exemplo.get("orgao")) or "órgão sem nome", cidade or "cidade não informada",
              exemplo.get("ano") or "sem data"]
    return f"{posicao}. {limpa(exemplo.get('objeto'), CORTE_NO_ARQUIVO) or 'objeto em branco'} ({', '.join(partes)})"


def escreve(catalogo: dict, soma: dict, lidos: int, contado_em: str, nota: str) -> tuple[str, dict]:
    """O texto do arquivo e o resumo: termos, produtos, soma dos achados e os termos que não acharam nada."""
    com_termo = [(produto, bloco) for produto, bloco in catalogo.items() if bloco.get("termos")]
    total_de_termos = sum(len(bloco["termos"]) for _, bloco in com_termo)
    linhas = [
        "# Análise dos termos de busca na base de contratos",
        "",
        f"Este arquivo mostra, para cada um dos {total_de_termos} termos de busca dos {len(com_termo)} produtos que já "
        f"têm termo, quantos contratos da base o termo acha e {EXEMPLOS} contratos sorteados entre os achados, para você "
        "julgar termo por termo. "
        f"A contagem foi feita em {contado_em}, nos {milhar(lidos)} contratos assinados que o sistema guardou do Portal "
        "Nacional de Contratações Públicas, pela mesma regra que o sistema usa hoje para marcar contrato (o termo como "
        "palavra inteira, sem contar acento nem maiúscula), por um programa sem modelo de IA e com sorteio de semente "
        "fixa. "
        'Para responder, escreva depois de "Veredito do Ramon:" se o termo entra, entra com condição (e qual é a '
        "condição) ou não entra. " + nota,
        "",
    ]
    soma_dos_achados, zeros, sem_marca = 0, [], []
    for numero, (produto, bloco) in enumerate(com_termo, start=1):
        termos = bloco["termos"]
        compradores = lista_em_frase([QUEM_COMPRA.get(quem, quem) for quem in bloco.get("quem_compra", [])])
        outro_nome = bloco.get("tambem_chamado") or []
        linhas += [
            f"## {numero}. {bloco['nome']}",
            "",
            f"No catálogo este produto tem o identificador `{produto}`"
            + (f", também é chamado de {lista_em_frase(outro_nome)}" if outro_nome else "")
            + (f", quem compra é {compradores}" if compradores else "")
            + f" e ele tem {len(termos)} termo{'s' if len(termos) != 1 else ''} de busca.",
            "",
        ]
        if all(termo["veredito"] == "nao_entra" for termo in termos):
            sem_marca.append((numero, produto, bloco))
        for posicao, termo in enumerate(termos, start=1):
            achado = soma.get(f"{produto}|{termo['termo']}",
                              {"so_o_termo": 0, "achou": 0, "prefeitura": 0, "camara": 0, "exemplos": []})
            soma_dos_achados += achado["achou"]
            linhas += [f'### {numero}.{posicao} "{termo["termo"]}"', ""]
            if achado["achou"] == 0:
                zeros.append(f"{termo['termo']} ({bloco['nome']})")
                linhas.append("O termo não achou nenhum contrato.")
            else:
                linhas.append(f"O termo achou {contratos(achado['achou'])}. Desses, "
                              f"{sao_de(achado['prefeitura'], 'prefeitura')} e {sao_de(achado['camara'], 'Câmara')}.")
            if termo.get("variantes"):
                escritas = lista_em_frase([f'"{forma}"' for forma in termo["variantes"]], "ou")
                linhas.append(f"A conta também vale para o termo escrito assim: {escritas}.")
            if termo.get("acompanhantes"):
                linhas.append("A regra de hoje só conta o contrato que traz junto uma palavra começada por "
                              f"{lista_em_frase(termo['acompanhantes'], 'ou')}.")
            if termo.get("excluem"):
                linhas.append("A regra de hoje deixa de fora o contrato que traz uma palavra começada por "
                              f"{lista_em_frase(termo['excluem'], 'ou')}.")
            if (termo.get("acompanhantes") or termo.get("excluem")) and achado["so_o_termo"] != achado["achou"]:
                linhas.append(f"Sem essa condição, o termo aparece em {contratos(achado['so_o_termo'])}.")
            situacao = f'No catálogo de hoje o termo está como "{VEREDITO[termo["veredito"]]}"'
            if termo["veredito"] == "nao_entra":
                situacao += (", e por isso o sistema não marca nada com ele. A contagem acima mostra o que ele acharia "
                             "se entrasse.")
            else:
                situacao += ", e o sistema marca contrato com ele."
                rotulo = EVIDENCIA.get(termo.get("evidencia", "especifico"))
                if rotulo:
                    situacao += (f' A marca sai com o rótulo "{termo["evidencia"]}", que quer dizer que {rotulo}.')
            linhas += [situacao, ""]
            exemplos = achado["exemplos"]
            if exemplos:
                if achado["achou"] > len(exemplos):
                    linhas.append(f"Estes são {len(exemplos)} contratos sorteados entre os {milhar(achado['achou'])}:")
                elif len(exemplos) == 1:
                    linhas.append("Este é o único contrato achado:")
                else:
                    linhas.append(f"Estes são todos os {len(exemplos)} contratos achados:")
                linhas.append("")
                linhas += [linha_do_exemplo(i, exemplo) for i, exemplo in enumerate(exemplos, start=1)]
                linhas.append("")
            linhas += ["Veredito do Ramon:", "", ""]
    sem_termo = [(produto, bloco) for produto, bloco in catalogo.items() if not bloco.get("termos")]
    linhas += [
        "## Produtos que ainda não têm termo",
        "",
        "Os produtos abaixo não têm hoje nenhum termo que marque contrato. Escreva na linha de cada um os termos que "
        "você quer testar, e a contagem roda de novo com eles.",
        "",
    ]
    for produto, bloco in sem_termo:
        linhas += [f"### {bloco['nome']}", "",
                   f"Este produto (identificador `{produto}` no catálogo) não tem nenhum termo escrito.", "",
                   "Termos do Ramon:", "", ""]
    for numero, produto, bloco in sem_marca:
        quantos = len(bloco["termos"])
        linhas += [f"### {bloco['nome']}", "",
                   f"Este produto (identificador `{produto}` no catálogo) tem {quantos} "
                   f"termo{'s' if quantos != 1 else ''} na seção {numero} acima, e todos estão como \"não entra\".", "",
                   "Termos do Ramon:", "", ""]
    texto = "\n".join(linhas).rstrip("\n") + "\n"
    resumo = {"termos": total_de_termos, "produtos_com_termo": len(com_termo), "contratos_lidos": lidos,
              "soma_dos_achados_por_termo": soma_dos_achados, "termos_que_acharam_zero": zeros,
              "produtos_sem_termo_que_marque": [bloco["nome"] for _, bloco in sem_termo]
              + [bloco["nome"] for _, _, bloco in sem_marca],
              "linhas_do_arquivo": texto.count("\n")}
    return texto, resumo


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--perfil", default="agentes")
    p.add_argument("--regiao", default="us-east-1")
    p.add_argument("--estado", type=Path, required=True, help="guarda o que já foi lido, e rodar de novo continua daqui")
    p.add_argument("--saida", type=Path, required=True, help="o arquivo em Markdown que o Ramon lê")
    p.add_argument("--catalogo", type=Path, help="outro produtos.toml, para medir termo que ainda não está no catálogo")
    p.add_argument("--nota", default="", help="uma frase a mais no parágrafo do topo do arquivo")
    p.add_argument("--trabalhadores", type=int, default=3, help="quantas fatias são lidas ao mesmo tempo")
    p.add_argument("--teto-s", type=float, default=520, help="segundos desta rodada, e depois disso o programa sai com 3")
    args = p.parse_args()

    if args.catalogo:
        catalogo = tomllib.loads(args.catalogo.read_text(encoding="utf-8"))["produtos"]
        catalogo_do_pedido = {produto: {"termos": bloco.get("termos", [])} for produto, bloco in catalogo.items()}
        assinatura = hashlib.md5(json.dumps(catalogo_do_pedido, sort_keys=True).encode("utf-8")).hexdigest()
    else:
        catalogo, catalogo_do_pedido, assinatura = dict(config.produtos_da_captacao()), None, "catalogo em uso"
    local = {f"{produto}|{termo['termo']}" for produto, bloco in catalogo.items() for termo in bloco.get("termos", [])}

    estado = json.loads(args.estado.read_text(encoding="utf-8")) if args.estado.exists() else {
        "semente": medicao.SEMENTE_DO_SORTEIO, "catalogo": assinatura, "fatias": {}}
    if (estado["semente"], estado["catalogo"]) != (medicao.SEMENTE_DO_SORTEIO, assinatura):
        print("O arquivo de estado é de outra semente ou de outro catálogo. Passe outro caminho em --estado.",
              file=sys.stderr)
        return FALHOU

    def grava() -> None:
        args.estado.write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")

    falhas = conta(args.perfil, args.regiao, estado, grava, catalogo_do_pedido, args.trabalhadores, args.teto_s)
    faltam = [chave for chave in (f"{de}|{ate}" for de, ate in fatias())
              if not estado["fatias"].get(chave, {}).get("fim")]
    lidos = sum(parte["lidos"] for parte in estado["fatias"].values())
    if faltam:
        print(json.dumps({"pronto": False, "contratos_lidos_ate_agora": lidos, "fatias_que_faltam": faltam,
                          "fatias_que_falharam": falhas,
                          "o_que_fazer": "rode de novo com o mesmo --estado"}, ensure_ascii=False, indent=2))
        return FALHOU if falhas else FALTA_TEMPO
    if "contado_em" not in estado:
        estado["contado_em"] = datetime.now().strftime("%d/%m/%Y às %H:%M")
        grava()
    soma: dict = {}
    for parte in estado["fatias"].values():
        junta(soma, [{"produto": chave.split("|", 1)[0], "termo": chave.split("|", 1)[1], **item}
                     for chave, item in parte["termos"].items()])
    fora = sorted(set(soma) - local)
    if fora or estado.get("termos_no_catalogo_da_nuvem") != len(local):
        print(json.dumps({"pronto": False, "motivo": "o catálogo desta pasta não é o mesmo que a função usou",
                          "termos_na_nuvem": estado.get("termos_no_catalogo_da_nuvem"), "termos_aqui": len(local),
                          "termos_so_na_nuvem": fora}, ensure_ascii=False, indent=2))
        return FALHOU
    texto, resumo = escreve(catalogo, soma, lidos, estado["contado_em"], args.nota.strip())
    args.saida.write_text(texto, encoding="utf-8")
    print(json.dumps({"pronto": True, "saida": str(args.saida), "contado_em": estado["contado_em"],
                      "pedidos": sum(parte["pedidos"] for parte in estado["fatias"].values()), **resumo},
                     ensure_ascii=False, indent=2))
    return CERTO


if __name__ == "__main__":
    sys.exit(main())
