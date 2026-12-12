"""Contagem em leitura das cidades de cada consórcio (passo 4 do desenho de 11/12/2026), feita em 12/12/2026.

Entrada: os arquivos de contratos do TCE-MG já baixados no Mac (~/sistemas/venda/tce_mg/dt=2026-12-11/, os anos de
2022 a 2026, 853 cidades de Minas em cada), a lista da medição da Receita de 11/12/2026
(dados/desenho_inclusao_orgaos_2026-12-11_lista.json, com 666 consórcios: 646 pelo registro e 20 pelo nome) e, quando
o perfil agentes está disponível, os consórcios que já estão no cadastro, lidos pela operação consulta.ler da função
contato-venda-banco (só leitura).

Processamento: o leitor contato/fontes/tce_mg_consorcios.py acha o contrato de cada cidade cujo contratado é um
consórcio (pelo CNPJ nas duas listas ou pelo nome), e daí sai um par por consórcio e cidade. A contagem cruza os pares
com as duas listas.

Saída: quantos consórcios ficam com cidade conhecida, quantos ficam sem e quantos são de Minas, na lista da Receita e
no cadastro, mais os pares, as cidades por consórcio e os consórcios achados só pelo nome. Nada é gravado no banco. O
JSON com os pares vai para a pasta de dados do Escritório (--saida), fora do repositório.

Roda a partir da raiz do repositório, com o Python do venv:
  ~/.venvs/contato/bin/python analises/contagens/conta_cidades_de_cada_consorcio.py [--sem-nuvem]
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from contato.fontes import tce_mg_consorcios as tce

PERFIL, REGIAO, FUNCAO = "agentes", "us-east-1", "contato-venda-banco"
ESCRITORIO = Path.home() / "Desktop/empregabilidade/estrategia/escritorio_2026-10/dados"
PASTA_TCE = Path.home() / "sistemas/venda/tce_mg/dt=2026-12-11"
LISTA_DA_RECEITA = ESCRITORIO / "desenho_inclusao_orgaos_2026-12-11_lista.json"
SAIDA = ESCRITORIO / "cidades_de_cada_consorcio_2026-12-12.json"
SQL_CADASTRO = "SELECT cnpj, ibge, razao FROM orgao WHERE tipo = 'consorcio' ORDER BY cnpj"


def consorcios_da_receita(caminho: Path) -> dict[str, str]:
    """CNPJ do consórcio e a UF, pela lista da medição de 11/12/2026 (o registro 1210 e 1228, e o nome de consórcio)."""
    lista = json.loads(caminho.read_text(encoding="utf-8"))
    return {item["cnpj"]: item["uf"] for item in lista
            if item["tipo"] in ("consorcio", "nome_consorcio_outra_natureza")}


def consorcios_do_cadastro() -> dict[str, dict]:
    """Os consórcios que estão hoje em orgao, lidos pela consulta.ler (só leitura, até 500 linhas)."""
    with tempfile.TemporaryDirectory() as pasta:
        resposta = Path(pasta) / "resposta.json"
        subprocess.run(["aws", "lambda", "invoke", "--profile", PERFIL, "--region", REGIAO, "--function-name", FUNCAO,
                        "--cli-binary-format", "raw-in-base64-out",
                        "--payload", json.dumps({"op": "consulta.ler", "sql": SQL_CADASTRO}), str(resposta)],
                       check=True, capture_output=True, text=True)
        corpo = json.loads(resposta.read_text(encoding="utf-8"))
    if not corpo.get("ok"):
        raise SystemExit(f"consulta.ler falhou: {corpo}")
    resultado = corpo["resultado"]
    if resultado.get("cortada"):
        raise SystemExit("a consulta foi cortada em 500 linhas: o cadastro tem mais consórcios do que a leitura traz")
    colunas = resultado["colunas"]
    return {dict(zip(colunas, linha))["cnpj"]: dict(zip(colunas, linha)) for linha in resultado["linhas"]}


def resumo(nome: str, universo: dict[str, str], cidades_por_consorcio: dict[str, set[str]]) -> dict:
    """Para uma lista de consórcios (CNPJ e UF): quantos têm cidade conhecida, quantos não têm e quantos são de Minas."""
    com = {cnpj for cnpj in universo if cidades_por_consorcio.get(cnpj)}
    minas = {cnpj for cnpj, uf in universo.items() if uf == "MG"}
    return {"lista": nome, "consorcios": len(universo), "com_cidades_conhecidas": len(com),
            "sem_cidades_conhecidas": len(universo) - len(com), "de_minas": len(minas),
            "de_minas_com_cidades_conhecidas": len(com & minas), "de_minas_sem_cidades_conhecidas": len(minas - com),
            "com_duas_cidades_ou_mais": sum(1 for cnpj in com if len(cidades_por_consorcio[cnpj]) >= 2)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pasta", type=Path, default=PASTA_TCE)
    parser.add_argument("--lista", type=Path, default=LISTA_DA_RECEITA)
    parser.add_argument("--saida", type=Path, default=SAIDA)
    parser.add_argument("--sem-nuvem", action="store_true", help="não lê o cadastro pela consulta.ler")
    args = parser.parse_args()

    receita = consorcios_da_receita(args.lista)
    cadastro = {} if args.sem_nuvem else consorcios_do_cadastro()
    uf_do_cadastro = {cnpj: ("MG" if (linha.get("ibge") or "").startswith("31") else "outra")
                      for cnpj, linha in cadastro.items()}
    conhecidos = set(receita) | set(cadastro)

    lido = tce.ler(args.pasta, consorcios=conhecidos)
    pares = lido["pares"]
    cidades_por_consorcio: dict[str, set[str]] = {}
    for par in pares:
        cidades_por_consorcio.setdefault(par["cnpj_do_consorcio"], set()).add(par["ibge_da_cidade"])
    achados = set(cidades_por_consorcio)
    so_pelo_nome = achados - conhecidos
    tamanhos = [len(c) for c in cidades_por_consorcio.values()]
    sede_entre_as_cidades = sum(1 for cnpj, linha in cadastro.items()
                                if linha.get("ibge") in cidades_por_consorcio.get(cnpj, set()))

    saida = {
        "lido": {chave: lido[chave] for chave in ("arquivos", "cidades", "contratos", "contratos_com_consorcio")},
        "pares": len(pares),
        "pares_por_fonte": dict(Counter(par["de_onde_veio"] for par in pares)),
        "consorcios_com_cidade_conhecida": len(achados),
        "cidades_por_consorcio": {"mediana": statistics.median(tamanhos) if tamanhos else 0,
                                  "maximo": max(tamanhos, default=0),
                                  "com_uma_so": sum(1 for t in tamanhos if t == 1)},
        "achados_so_pelo_nome": len(so_pelo_nome),
        "receita": resumo("lista da Receita de 11/12/2026", receita, cidades_por_consorcio),
        "cadastro": None if args.sem_nuvem else resumo("cadastro (orgao) em 12/12/2026", uf_do_cadastro,
                                                        cidades_por_consorcio),
        "cadastro_com_a_sede_entre_as_cidades": None if args.sem_nuvem else sede_entre_as_cidades,
        "nas_duas_listas": len(set(receita) & set(cadastro)),
    }
    print(json.dumps(saida, ensure_ascii=False, indent=1))
    args.saida.write_text(json.dumps({"contagem": saida, "pares": pares, "so_pelo_nome": sorted(so_pelo_nome)},
                                     ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"pares gravados em {args.saida}", file=sys.stderr)


if __name__ == "__main__":
    main()
