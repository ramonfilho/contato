"""A prova do lote do modelo de linguagem na nuvem (12/12/2026): 100 contratos já classificados pelos agentes.

Entrada: os lotes e as respostas dos agentes da passada grande, lidos pelo git no ramo medicao-agente-termos-2026-12-12
(PR 95), e o texto inteiro do objeto de cada contrato, lido do banco pela operação consulta.ler da função
contato-venda-banco, com o perfil agentes e só SELECT.
O que acontece:
  monta    escolhe 100 das 7.609 respostas (as primeiras na ordem do resumo SHA-1 do id, que espalha produtos e
           categorias sem escolha à mão), lê o objeto inteiro de cada contrato e tira dele CPF, e-mail e a palavra que o
           pedido de 12/12/2026 tirou dos arquivos da passada (a mesma limpeza do prepara_lotes_agente.py). O contrato
           em que a palavra sobra depois da troca sai, e entra o seguinte da ordem. Depois monta o arquivo de lote do
           Bedrock com o roteiro do classifica.py (o mesmo SISTEMA e o mesmo pedido, agora com o objeto inteiro) e
           escreve o volume e o custo, aos preços do lote da função carga-mapa-lote-modelo.
  compara  lê as respostas do Bedrock (o arquivo .jsonl.out baixado da pasta de saída) e compara a categoria de cada
           contrato com a do agente, nos seis valores e nos quatro lados (produto nosso, módulo, serviço de pessoas e
           fora).
Saída: lote.jsonl (a entrada do Bedrock) e referencia.jsonl (a resposta do agente para cada recordId) na pasta dada, e
a conta impressa. Nenhum modelo é chamado aqui: quem pede o trabalho é a função carga-mapa-lote-modelo, depois da
publicação.

Uso, da raiz da sala:
  python3 analises/prova_lote_bedrock_2026-12-12/prova_lote.py monta <pasta fora do repositório>
  python3 analises/prova_lote_bedrock_2026-12-12/prova_lote.py compara <pasta> <arquivo .jsonl.out>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tomllib
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from carga_mapa import lote_modelo  # noqa: E402  (os preços e o teto são os da função)

RAMO = "origin/medicao-agente-termos-2026-12-12"
PASTA_LOTES = "analises/medicao_modelo_termos_2026-12-11/lotes_agente"
LOTES = 26
QUANTOS = 100
MAX_TOKENS = 120  # o mesmo maxTokens do classifica.py
CATEGORIAS = ["licenca", "modulo", "servico_pessoas", "curso", "coincidencia", "outro"]
PRODUTO_QUE_E_CURSO = "treino_ia"

# O roteiro do classifica.py (ramo da PR 95), com uma troca só: o objeto agora vem inteiro, e não cortado em 400.
SISTEMA = """Você confere contratos públicos brasileiros. Você recebe o nome de um tipo de produto de software, o termo de busca que achou o contrato, o órgão comprador e o objeto do contrato (o texto inteiro). Diga em qual categoria o contrato cai em relação a esse tipo de produto. O tipo de produto vale para qualquer fornecedor, inclusive o produto de outra empresa.

Categorias:
- licenca: o contrato compra o próprio sistema ou serviço digital desse tipo, como licença, assinatura, locação, criação, implantação, manutenção, suporte ou hospedagem dele.
- modulo: esse tipo de produto aparece só como um módulo ou uma parte de um sistema maior, ou de um pacote com vários sistemas.
- servico_pessoas: o contrato compra trabalho feito por pessoas (mão de obra, assessoria, consultoria, execução manual), e não um sistema.
- curso: curso, treinamento, capacitação, palestra, congresso ou inscrição em evento.
- coincidencia: as palavras do termo aparecem só como número de processo ou de protocolo, como sigla com outro sentido ou como texto quebrado, sem relação com o que se compra.
- outro: nenhuma das anteriores.

Regra do Papel Zero (Ramon, 12/12/2026: "Digitalização feita por empresa é justamente o papel zero."): quando o tipo de produto é o Papel Zero e o contrato compra o serviço de digitalização de documentos ou de acervo executado por uma empresa, com ou sem sistema junto, a categoria é licenca, e não servico_pessoas. Locação de impressora ou outsourcing de impressão que só cita digitalização continua em outro, e consultoria arquivística sem digitalizar continua em servico_pessoas.

Responda só com um JSON de uma linha: {"categoria": "<uma das seis>", "motivo": "<até 15 palavras>"}"""

# A limpeza do prepara_lotes_agente.py. A letra entre colchetes deixa a palavra fora deste arquivo.
TROCAS = [
    (re.compile(r"\blogom[a]rca(s?)\b", re.IGNORECASE), "logotipo", "logotipos"),
    (re.compile(r"\bcom[a]rca(s?)\b", re.IGNORECASE), "circunscrição", "circunscrições"),
    (re.compile(r"\bdem[a]rca[cç](ão|ao|ões|oes)\b", re.IGNORECASE), "delimitação", "delimitações"),
    (re.compile(r"\brem[a]rca[cç](ão|ao|ões|oes)\b", re.IGNORECASE), "reagendamento", "reagendamentos"),
    (re.compile(r"\bm[a]rca[cç](ão|ao|ões|oes)\b", re.IGNORECASE), "agendamento", "agendamentos"),
    (re.compile(r"\bm[a]rca(s?)\b", re.IGNORECASE), "fabricante", "fabricantes"),
]
RESTO = re.compile(r"m[a]rca", re.IGNORECASE)
CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
CHAVE_PNCP = re.compile(r"[0-9]{14}-[0-9]-[0-9]{6}/[0-9]{4}")


def limpa(texto: str) -> str:
    texto = EMAIL.sub("[e-mail retirado]", CPF.sub("[CPF retirado]", texto or ""))
    for expressao, singular, plural in TROCAS:
        def troca(m, singular=singular, plural=plural):
            sufixo = (m.group(1) or "").lower()
            escolhida = plural if sufixo in ("s", "ões", "oes") else singular
            achado = m.group(0)
            return escolhida.upper() if achado.isupper() else (
                escolhida[:1].upper() + escolhida[1:] if achado[:1].isupper() else escolhida)
        texto = expressao.sub(troca, texto)
    return " ".join(texto.split())


def git_show(caminho: str) -> str:
    r = subprocess.run(["git", "-C", str(RAIZ), "show", f"{RAMO}:{caminho}"], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"o git não leu {caminho} no ramo {RAMO}: {r.stderr.strip()[:300]}")
    return r.stdout


def linhas_jsonl(texto: str) -> list[dict]:
    return [json.loads(linha) for linha in texto.splitlines() if linha.strip()]


def respostas_dos_agentes() -> list[dict]:
    """Cada contrato dos 26 lotes com a resposta do agente ao lado, na ordem do resumo SHA-1 do id."""
    juntas = []
    for n in range(1, LOTES + 1):
        lote = {linha["id"]: linha for linha in linhas_jsonl(git_show(f"{PASTA_LOTES}/lote_{n:02d}.jsonl"))}
        for resposta in linhas_jsonl(git_show(f"{PASTA_LOTES}/respostas_agente_lote_{n:02d}.jsonl")):
            if resposta.get("id") in lote and resposta.get("categoria") in CATEGORIAS:
                juntas.append({**lote[resposta["id"]], "categoria": resposta["categoria"],
                               "duvida": bool(resposta.get("duvida"))})
    return sorted(juntas, key=lambda linha: hashlib.sha1(linha["id"].encode("utf-8")).hexdigest())


def objetos_inteiros(chaves: list[str], pasta: Path) -> dict[str, str]:
    """O objeto inteiro de cada contrato do PNCP, pela consulta.ler da função do banco (só SELECT, perfil agentes)."""
    if not all(CHAVE_PNCP.fullmatch(chave) for chave in chaves):
        raise SystemExit("chave do PNCP fora do formato, e a consulta não sai")
    lista = ", ".join(f"'{chave}'" for chave in sorted(set(chaves)))
    sql = ("SELECT chave_origem, objeto FROM publicacao WHERE fonte = 'pncp' AND etapa = 'contrato' "
           f"AND chave_origem IN ({lista}) ORDER BY chave_origem, publicada_em DESC")
    destino = pasta / "consulta.json"
    r = subprocess.run(["aws", "lambda", "invoke", "--profile", "agentes", "--region", "us-east-1", "--function-name",
                        "contato-venda-banco", "--cli-binary-format", "raw-in-base64-out", "--payload",
                        json.dumps({"op": "consulta.ler", "sql": sql}), str(destino)],
                       capture_output=True, text=True, timeout=90, check=False)
    if r.returncode != 0:
        raise SystemExit(f"a consulta falhou: {(r.stderr or r.stdout).strip()[:300]}")
    resposta = json.loads(destino.read_text(encoding="utf-8"))
    destino.unlink()
    resultado = resposta.get("resultado", {})
    if not resposta.get("ok") or resultado.get("cortada"):
        raise SystemExit(f"a consulta não voltou inteira: {json.dumps(resposta, ensure_ascii=False)[:300]}")
    objetos: dict[str, str] = {}
    for chave, objeto in resultado["linhas"]:
        objetos.setdefault(chave, objeto or "")
    return objetos


def registro(linha: dict, objeto: str, nomes: dict[str, str], record_id: str) -> dict:
    pedido = (f"Tipo de produto: {nomes[linha['produto']]}\nTermo de busca que achou o contrato: {linha['termo']}\n"
              f"Órgão: {limpa(linha['orgao'])}\nObjeto: {objeto}")
    return {"recordId": record_id, "modelInput": {
        "anthropic_version": "bedrock-2023-05-31", "max_tokens": MAX_TOKENS, "temperature": 0, "system": SISTEMA,
        "messages": [{"role": "user", "content": [{"type": "text", "text": pedido}]}]}}


def comando_monta(args) -> None:
    pasta = Path(args.pasta).expanduser().resolve()
    if RAIZ in pasta.parents or pasta == RAIZ:
        raise SystemExit("a pasta de saída fica fora do repositório: o arquivo leva o texto dos contratos")
    pasta.mkdir(parents=True, exist_ok=True)
    with open(RAIZ / "instancias" / "produtos.toml", "rb") as arquivo:
        nomes = {slug: bloco["nome"] for slug, bloco in tomllib.load(arquivo)["produtos"].items()}
    candidatas = respostas_dos_agentes()
    reserva = candidatas[: QUANTOS * 2]
    objetos = objetos_inteiros([linha["id"].rsplit("|", 1)[1] for linha in reserva], pasta)
    escolhidas, saiu = [], Counter()
    for linha in reserva:
        objeto = limpa(objetos.get(linha["id"].rsplit("|", 1)[1], ""))
        if not objeto:
            saiu["sem objeto no banco"] += 1
            continue
        if RESTO.search(objeto) or RESTO.search(limpa(linha["orgao"])):
            saiu["palavra que sobrou depois da troca"] += 1
            continue
        escolhidas.append((linha, objeto))
        if len(escolhidas) == QUANTOS:
            break
    if len(escolhidas) < QUANTOS:
        raise SystemExit(f"só {len(escolhidas)} contratos serviram, e o lote pede {QUANTOS}")
    with open(pasta / "lote.jsonl", "w", encoding="utf-8") as lote, \
            open(pasta / "referencia.jsonl", "w", encoding="utf-8") as referencia:
        for n, (linha, objeto) in enumerate(escolhidas, start=1):
            record_id = f"PROVA{n:06d}"  # 11 letras e números, o formato do recordId no guia do lote do Bedrock
            lote.write(json.dumps(registro(linha, objeto, nomes, record_id), ensure_ascii=False) + "\n")
            referencia.write(json.dumps({"recordId": record_id, "id": linha["id"], "produto": linha["produto"],
                                         "categoria": linha["categoria"], "duvida": linha["duvida"],
                                         "caracteres_do_objeto": len(objeto)}, ensure_ascii=False) + "\n")
    linhas, caracteres, saida = lote_modelo.confere_linhas((pasta / "lote.jsonl").read_text(encoding="utf-8"))
    print(json.dumps({
        "linhas": linhas, "caracteres_dos_pedidos": caracteres, "objeto_medio_em_caracteres":
            round(sum(len(o) for _, o in escolhidas) / len(escolhidas)),
        "tokens_de_entrada_estimados_a_4_caracteres": caracteres // 4,
        "tokens_de_entrada_no_maximo_a_2_caracteres": caracteres // lote_modelo.CARACTERES_POR_TOKEN,
        "tokens_de_saida_no_maximo": saida,
        "custo_estimado_em_dolares": round(caracteres / 4 / 1e6 * lote_modelo.PRECO_ENTRADA_POR_MILHAO
                                           + linhas * 40 / 1e6 * lote_modelo.PRECO_SAIDA_POR_MILHAO, 4),
        "custo_maximo_em_dolares": lote_modelo.custo_maximo(caracteres, saida),
        "teto_em_dolares": lote_modelo.TETO_EM_DOLARES, "precos_por_milhao": [lote_modelo.PRECO_ENTRADA_POR_MILHAO,
                                                                              lote_modelo.PRECO_SAIDA_POR_MILHAO],
        "categorias_do_agente": Counter(linha["categoria"] for linha, _ in escolhidas),
        "duvidas_do_agente": sum(linha["duvida"] for linha, _ in escolhidas), "sairam": saiu,
    }, ensure_ascii=False, indent=1))


def lado(produto: str, categoria: str) -> str:
    """Os quatro lados das frases do Ramon: produto nosso, módulo, serviço de pessoas e fora."""
    if categoria == "licenca" or (categoria == "curso" and produto == PRODUTO_QUE_E_CURSO):
        return "produto"
    return {"modulo": "modulo", "servico_pessoas": "servico"}.get(categoria, "fora")


def categoria_da_saida(registro_saida: dict) -> str:
    texto = "".join(parte.get("text", "") for parte in (registro_saida.get("modelOutput") or {}).get("content", []))
    achado = re.search(r"\{.*\}", texto, re.S)
    try:
        dito = json.loads(achado.group(0)) if achado else {}
    except json.JSONDecodeError:
        dito = {}
    return dito.get("categoria") if dito.get("categoria") in CATEGORIAS else "invalida"


def comando_compara(args) -> None:
    referencia = {linha["recordId"]: linha for linha in linhas_jsonl(
        (Path(args.pasta).expanduser() / "referencia.jsonl").read_text(encoding="utf-8"))}
    saidas = linhas_jsonl(Path(args.saida).expanduser().read_text(encoding="utf-8"))
    conta, trocas = Counter(), Counter()
    for saida in saidas:
        ref = referencia.get(saida.get("recordId"))
        if ref is None:
            conta["fora_da_referencia"] += 1
            continue
        if saida.get("error"):
            conta["com_erro"] += 1
            continue
        categoria = categoria_da_saida(saida)
        uso = (saida.get("modelOutput") or {}).get("usage", {})
        conta["tokens_de_entrada"] += uso.get("input_tokens", 0)
        conta["tokens_de_saida"] += uso.get("output_tokens", 0)
        conta["respondidas"] += 1
        conta["iguais_nos_seis"] += categoria == ref["categoria"]
        igual = lado(ref["produto"], categoria) == lado(ref["produto"], ref["categoria"])
        conta["iguais_nos_quatro_lados"] += igual
        conta["invalidas"] += categoria == "invalida"
        if not igual:
            trocas[f"{lado(ref['produto'], ref['categoria'])} (agente) -> {lado(ref['produto'], categoria)} (lote)"] += 1
    conta["custo_em_dolares"] = round(conta["tokens_de_entrada"] / 1e6 * lote_modelo.PRECO_ENTRADA_POR_MILHAO
                                      + conta["tokens_de_saida"] / 1e6 * lote_modelo.PRECO_SAIDA_POR_MILHAO, 4)
    print(json.dumps({"conta": conta, "diferencas_nos_quatro_lados": trocas}, ensure_ascii=False, indent=1))


def main() -> None:
    analisador = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = analisador.add_subparsers(dest="comando", required=True)
    m = sub.add_parser("monta", help="monta o lote de prova e escreve volume e custo")
    m.add_argument("pasta")
    m.set_defaults(funcao=comando_monta)
    c = sub.add_parser("compara", help="compara as respostas do lote com as dos agentes")
    c.add_argument("pasta")
    c.add_argument("saida")
    c.set_defaults(funcao=comando_compara)
    args = analisador.parse_args()
    args.funcao(args)


if __name__ == "__main__":
    main()
