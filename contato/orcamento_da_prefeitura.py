"""As dotações do orçamento da prefeitura, para o pedido sugerir de onde sai o dinheiro (27/12/2026).

Dotação é o código que diz de qual parte do orçamento sai o pagamento: a unidade, a função, o programa, a ação, a natureza da despesa e a fonte. A lei do orçamento é
pública e traz a lista inteira no "Quadro de detalhamento da despesa por U.O.".
Entrada: o PDF da lei ou do projeto dela. Processamento: o `pdftotext -layout` tira o texto, e cada linha do quadro vira uma dotação, com o nome da ação, que ocupa várias linhas à
esquerda do código. Saída: a lista de dotações, gravada em contato/dados/dotacoes_de_contagem.json e carregada na tabela dotacao_do_orcamento (migração 0064).
O arquivo guarda os anos lado a lado e diz de cada um, em "situacao", se é a lei ou o projeto, a data, a origem e o total. Enquanto a lei de um ano não sai, vale o projeto, e a tela avisa.

QUANDO A LEI SAIR: baixe o PDF dos anexos em https://portal.contagem.mg.gov.br/portal/transparencia/151/loa---lei-orcamentaria-anual/ e rode, com a data e o número da lei,
`python -m contato.orcamento_da_prefeitura 2027 lei.pdf --data DD/MM/AAAA --origem "Lei NÚMERO, no portal da transparência"`. Com `--projeto`, o PDF é o do projeto.
O comando confere a soma com os totais que o próprio PDF traz (o geral, o de cada órgão e o de cada unidade), troca o projeto pela lei no arquivo e mostra o que saiu, o que entrou e o que mudou de
valor. Ele recusa a soma que não bate e o projeto no lugar da lei. Depois, o arquivo vai num pacote, e a publicação o põe no banco sozinha (scripts/aws/carrega_o_orcamento.py).
O saldo de cada dotação não é público: quem confirma se há dinheiro é a CCOAF.
"""
from __future__ import annotations

import functools
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from contato import db
from contato.codigo_da_dotacao import NATUREZAS

ARQUIVO = Path(__file__).parent / "dados" / "dotacoes_de_contagem.json"
CAMPOS = ("unidade", "nome_da_unidade", "funcional", "acao", "nome_da_acao", "natureza", "fonte", "valor")
QUADRO = "QUADRO DE DETALHAMENTO DA DESPESA POR U.O."
ORGAO, UNIDADE = re.compile(r"^\s*Órgão:\s+(\d{3})\s+-\s+(.+?)\s*$"), re.compile(r"^\s*Unidade:\s+(\d)\s+-\s+(.+?)\s*$")
COM_ACAO = re.compile(r"^(.*?)\s*(\d{2}\.\d{3}\.\d{4})\.(\d{4})\s+(\d{8})\s+(\d{8})\s+([\d.]+)\s*$")
SO_NATUREZA = re.compile(r"^(.*?)\s*(\d{8})\s+(\d{8})\s+([\d.]+)\s*$")
# o órgão da lei (os 3 primeiros números da unidade) e a secretaria do cadastro. A Funec é unidade de um órgão maior. O Iprevicon também era, e em 2027 virou o órgão 133
SECRETARIA_DO_ORGAO = {"102": "gabinete-da-prefeita", "103": "governo-e-participacao-popular", "104": "procuradoria-geral-do-municipio", "105": "controladoria-geral-do-municipio",
                       "106": "comunicacao", "107": "administracao", "108": "fazenda", "109": "planejamento-orcamento-e-gestao", "110": "desenvolvimento-social-e-seguranca-alimentar",
                       "111": "desenvolvimento-urbano", "112": "educacao", "113": "saude", "114": "desenvolvimento-economico", "115": "obras", "116": "transcon", "117": "defesa-social",
                       "118": "direitos-humanos-e-cidadania", "120": "esportes-e-lazer", "121": "meio-ambiente-e-desenvolvimento-sustentavel", "124": "cultura",
                       "125": "tecnologia-da-informacao", "126": "parques-e-pracas-de-contagem", "127": "geral", "128": "licitacao-e-contratos", "129": "habitacao",
                       "130": "servicos-urbanos", "131": "trabalho-e-geracao-de-renda", "132": "mulher-e-da-juventude", "133": "iprevicon"}
SECRETARIA_DA_UNIDADE = {"1072": "iprevicon", "1073": "iprevicon", "1074": "iprevicon", "1122": "fundacao-de-ensino-de-contagem"}
FORA_DO_NOME = re.compile(r"Aplicação Programada|Resu\. Ação|EM R\$|^\s*[\d.]+\s*$|TOTAL|Página|PREFEITURA MUNICIPAL", re.IGNORECASE)


SEM_SECRETARIA = ("101",)          # a Câmara Municipal, que não compra pelo sistema
TOTAL_DAS_DESPESAS = re.compile(r"^\s*Total das Despesas\s+([\d.]+)\s*$", re.MULTILINE)
POR_ORGAO = re.compile(r"Código\s+Especificação\s+Total\s*\n(.*?)^\s*Total\s", re.MULTILINE | re.DOTALL)          # a última página do Anexo 9, com uma linha por órgão
UM_ORGAO = re.compile(r"^\s+(\d\d)\s{2,}\S.*?\s{2,}([\d.]+)\s*$", re.MULTILINE)
DA_UNIDADE = re.compile(r"^\s*Total( Geral)?:\s+([\d.]+)\s*$")


class OrcamentoInvalido(ValueError):
    """O texto não tem o quadro, ou a soma das dotações não bate com o total da lei."""


def ler_quadro(texto: str) -> list[dict[str, Any]]:
    """As dotações do quadro, na ordem da lei. O nome da ação fica nas linhas à esquerda, e a última delas é a linha do código."""
    inicio = texto.find(QUADRO)
    if inicio < 0:
        raise OrcamentoInvalido("o texto nao tem o quadro de detalhamento da despesa por unidade")
    orgao = unidade = nome_da_unidade = funcional = acao = nome = ""
    pedacos: list[str] = []
    saida: list[dict[str, Any]] = []
    for linha in texto[inicio:].splitlines():
        if QUADRO in linha:
            pedacos = []
        elif achado := ORGAO.match(linha):
            orgao = achado.group(1)
        elif achado := UNIDADE.match(linha):
            unidade, nome_da_unidade, pedacos = orgao + achado.group(1), achado.group(2), []
        elif achado := COM_ACAO.match(linha) or SO_NATUREZA.match(linha):
            if achado.re is COM_ACAO:
                esquerda, funcional, acao, natureza, fonte, valor = achado.groups()
                nome, pedacos = " ".join(" ".join([*pedacos, esquerda]).split()), []
            else:
                _, natureza, fonte, valor = achado.groups()
            saida.append({"unidade": unidade, "nome_da_unidade": nome_da_unidade, "funcional": funcional, "acao": acao, "nome_da_acao": nome, "natureza": natureza,
                          "fonte": fonte, "valor": int(valor.replace(".", ""))})
        elif linha.strip() and not FORA_DO_NOME.search(linha):
            pedacos.append(linha.strip())
    return saida


def secretaria_da_unidade(unidade: str) -> str | None:
    return SECRETARIA_DA_UNIDADE.get(unidade[:4]) or SECRETARIA_DO_ORGAO.get(unidade[:3])


def tem_unidade(secretaria: str) -> bool:
    """Se a lei do orçamento tem uma unidade desta secretaria. A Chefia de Gabinete não tem."""
    return secretaria in {*SECRETARIA_DO_ORGAO.values(), *SECRETARIA_DA_UNIDADE.values()}


def nome_em_portugues(nome: str) -> str:
    """A lei escreve algumas ações com maiúscula em toda palavra ("Ampliação E Fortalecimento Da Rede"). As palavras curtas voltam para a minúscula."""
    return re.sub(r"(?<=\s)(?:E|O|A|Os|As|De|Da|Do|Das|Dos|Em|Na|No|Nas|Nos|Ao|Aos|À|Às|Com|Para|Por|Pela|Pelo)(?=\s)", lambda m: m.group(0).lower(), nome)


def codigo(dotacao: dict[str, Any]) -> str:
    """Como a dotação se escreve no edital: 1121.10.122.0001.2093.33903900, fonte 01500000."""
    return f"{dotacao['unidade']}.{dotacao['funcional']}.{dotacao['acao']}.{dotacao['natureza']}"


@functools.cache
def do_arquivo(ano: int) -> tuple[str, ...]:
    """Os códigos inteiros da lei do ano, ou da última que o arquivo tem. É para a transação aberta em nome da pessoa, que não lê a tabela da lei: a publicação põe na tabela este mesmo arquivo."""
    guardado = json.loads(ARQUIVO.read_text(encoding="utf-8"))
    linhas = guardado["anos"].get(str(ano)) or guardado["anos"][max(guardado["anos"])]
    return tuple(f"{codigo(d)}.{d['fonte']}" for d in (dict(zip(guardado["campos"], l, strict=True)) for l in linhas))


def carregar(con: db.Conexao, arquivo: Path = ARQUIVO) -> dict[str, int]:
    """Põe na tabela as dotações do arquivo, por ano. O ano que está igual no banco, linha por linha, não é gravado de novo, e o que mudou troca de uma vez.
    O usuário do ar lê, insere e atualiza, e não apaga nada. Por isso a linha que saiu do orçamento vai para o ano negativo (2027 vira -2027), que nenhuma compra lê, e a lei pode ter menos linhas
    do que o projeto. O arquivo vazio, ou que não soma o que declara, é recusado inteiro, antes da primeira gravação."""
    mudadas, troca = 0, ", ".join(f"{c} = EXCLUDED.{c}" for c in CAMPOS)
    for ano, linhas in _do_arquivo(arquivo)["anos"].items():
        with db.escrever(con):
            ja = {l["ordem"]: [l[c] for c in CAMPOS] for l in con.execute(f"SELECT ordem, {', '.join(CAMPOS)} FROM dotacao_do_orcamento WHERE ano = %s", (int(ano),)).fetchall()}
            for ordem, linha in enumerate(linhas, 1):
                if ja.get(ordem) != linha:
                    con.execute(f"INSERT INTO dotacao_do_orcamento (ano, ordem, {', '.join(CAMPOS)}) VALUES (%s, %s, {', '.join(['%s'] * len(CAMPOS))}) ON CONFLICT (ano, ordem) DO UPDATE SET {troca}", (int(ano), ordem, *linha))
                    mudadas += 1
            if len(ja) > len(linhas):
                fora = con.execute("SELECT COALESCE(max(ordem), 0) AS n FROM dotacao_do_orcamento WHERE ano = %s", (-int(ano),)).fetchone()["n"]
                con.execute("UPDATE dotacao_do_orcamento SET ano = -ano, ordem = ordem + %s WHERE ano = %s AND ordem > %s", (fora, int(ano), len(linhas)))
                mudadas += len(ja) - len(linhas)
    return {"gravadas": mudadas}


# ---------------------------------------------------------------------------------------------------------
# O que o arquivo diz de cada ano, e o que a tela diz do código.

@functools.cache
def _do_arquivo(arquivo: Path = ARQUIVO) -> dict[str, Any]:
    """O arquivo inteiro, conferido: cada ano tem linhas, diz se é a lei ou o projeto, e a soma é o total que ele declara."""
    guardado = json.loads(arquivo.read_text(encoding="utf-8"))
    if not guardado["anos"]:
        raise OrcamentoInvalido("o arquivo do orcamento nao tem ano nenhum")
    for ano, linhas in guardado["anos"].items():
        sobre, soma = guardado["situacao"].get(ano) or {}, sum(l[-1] for l in linhas)
        if not linhas or sobre.get("situacao") not in ("lei", "projeto") or soma != sobre.get("total"):
            raise OrcamentoInvalido(f"o orcamento de {ano} tem {len(linhas)} dotacoes que somam {soma}, e o arquivo declara {sobre.get('situacao')} com total {sobre.get('total')}")
    return guardado


def _que_vale(ano: int) -> str:
    """O ano pedido, ou o último do arquivo."""
    anos = _do_arquivo()["anos"]
    return str(ano) if str(ano) in anos else max(anos)


def _sem_a_fonte(codigo_escrito: str) -> str:
    """Os 23 números do código, da unidade ao elemento da despesa, em qualquer pontuação. O subelemento e a fonte não contam. O código incompleto devolve vazio."""
    numeros = re.sub(r"\D", "", codigo_escrito)[:23]
    return numeros if len(numeros) == 23 else ""


@functools.cache
def _codigos(ano: str) -> frozenset[str]:
    return frozenset(_sem_a_fonte(codigo(dict(zip(CAMPOS, l, strict=True)))) for l in _do_arquivo()["anos"][ano])


def _ano_anterior(ano: str) -> str:
    return max((a for a in _do_arquivo()["anos"] if a < ano), default="")


@functools.cache
def _do_mesmo_gasto(ano: str) -> frozenset[tuple[str, str, str]]:
    return frozenset((l[0][:3], l[3], l[5][:6]) for l in _do_arquivo()["anos"][ano])


def no_orcamento_de(ano: int, antigas: list[str]) -> list[str]:
    """Das dotações que uma compra antiga usou, as que o orçamento do ano ainda tem, pelo órgão, pela ação e pela natureza. Sem isto a tela sugeria em 2027 um código que saiu."""
    partes = ((a, a.split(".")) for a in antigas)
    return [a for a, p in partes if (p[0][:3], p[4], p[5][:6]) in _do_mesmo_gasto(_que_vale(ano))]


def _onde(ano: str) -> str:
    return f"{'no projeto da' if _do_arquivo()['situacao'][ano]['situacao'] == 'projeto' else 'na'} lei do orçamento de {ano}"


def so_de_antes(ano: int) -> tuple[str, frozenset[str]]:
    """(o ano da lei anterior, os códigos dela que o orçamento do ano não tem mais), para a página reconhecer o código velho enquanto a pessoa escreve."""
    vale = _que_vale(ano)
    antes = _ano_anterior(vale)
    return antes, _codigos(antes) - _codigos(vale) if antes else frozenset()


def frase_do_antigo(ano: int, qual: str = "que você escreveu") -> str:
    return f"O código {qual} é da lei do orçamento de {so_de_antes(ano)[0]} e não está {_onde(_que_vale(ano))}."


def aviso_da_verba(codigos: list[str], ano: int) -> str:
    """O que a tela diz da verba escolhida: que o código é da lei anterior e saiu, ou que ele vem do projeto, que ainda pode mudar. Vazio quando a lei do ano já saiu e tem o código."""
    vale, saiu = _que_vale(ano), so_de_antes(ano)[1]
    lidos = [(c, _sem_a_fonte(c)) for c in codigos]
    frases = [frase_do_antigo(ano, c) for c, n in lidos if n in saiu]
    if _do_arquivo()["situacao"][vale]["situacao"] == "projeto" and any(n in _codigos(vale) for _, n in lidos):
        frases.append(f"O código está {_onde(vale)}, e a lei publicada pode mudar.")
    return " ".join(frases)


# ---------------------------------------------------------------------------------------------------------
# O comando que lê o PDF.

def _numero(texto: str) -> int:
    return int(texto.replace(".", ""))


def conferir(texto: str, linhas: list[dict[str, Any]]) -> dict[str, int]:
    """Compara a soma das dotações com os totais do próprio PDF: o geral, o de cada órgão (Anexo 9) e o de cada unidade (o fim de cada quadro). Devolve o total e quantos bateram."""
    geral, tabela = TOTAL_DAS_DESPESAS.search(texto), POR_ORGAO.search(texto)
    if not geral or not tabela:
        raise OrcamentoInvalido("o PDF nao traz o total das despesas ou o quadro por orgao (Anexo 9)")
    por_orgao: Counter[str] = Counter()
    por_unidade: Counter[str] = Counter()
    for l in linhas:
        por_orgao[l["unidade"][1:3]] += l["valor"]
        por_unidade[l["unidade"]] += l["valor"]
    orgaos = {c: _numero(v) for c, v in UM_ORGAO.findall(tabela.group(1))}
    unidades: dict[str, int] = {}
    orgao, unidade, dentro = "", "", False
    for linha in texto[texto.find(QUADRO):].splitlines():
        if QUADRO in linha:
            dentro = True
        elif achado := ORGAO.match(linha):
            orgao = achado.group(1)
        elif achado := UNIDADE.match(linha):
            unidade = orgao + achado.group(1)
        elif dentro and (achado := DA_UNIDADE.match(linha)):
            unidades.setdefault(unidade, _numero(achado.group(2)))
            dentro = not achado.group(1)
    total = _numero(geral.group(1))
    erros = [f"o total e {total}, e as dotacoes somam {sum(por_orgao.values())}"] if total != sum(por_orgao.values()) else []
    for nome, do_pdf, somado in (("orgao", orgaos, por_orgao), ("unidade", unidades, por_unidade)):
        erros += [f"{nome} {c}: o PDF diz {do_pdf.get(c, 0)}, e as dotacoes somam {somado[c]}" for c in sorted({*do_pdf, *somado}) if do_pdf.get(c, 0) != somado[c]]
    if erros:
        raise OrcamentoInvalido(". ".join(erros))
    return {"total": total, "orgaos": len(orgaos), "unidades": len(unidades)}


def o_que_mudou(antes: list[list[Any]], depois: list[list[Any]]) -> dict[str, list[str]]:
    """As dotações que saíram, as que entraram e as que mudaram de valor. A mesma dotação é a do mesmo código com a mesma fonte."""
    nomes: dict[str, str] = {}

    def somar(lista: list[list[Any]]) -> Counter[str]:
        somados: Counter[str] = Counter()
        for d in (dict(zip(CAMPOS, l, strict=True)) for l in lista):
            dito = f"{codigo(d)} fonte {d['fonte']}"
            somados[dito] += d["valor"]
            nomes[dito] = d["nome_da_acao"]
        return somados
    a, b = somar(antes), somar(depois)
    x, y = ({(l[0][:3], l[3]): nome_em_portugues(l[4]) for l in lista} for lista in (antes, depois))
    return {"saíram": [f"{c} {nomes[c]}" for c in sorted(a) if c not in b], "entraram": [f"{c} {nomes[c]}" for c in sorted(b) if c not in a],
            "ações mudaram de nome com o mesmo número": [f"{k[0]} {k[1]}: de {x[k]} para {y[k]}" for k in sorted(x) if k in y and re.sub(r"\W", "", x[k].lower()) != re.sub(r"\W", "", y[k].lower())],
            "mudaram de valor": [f"{c} {nomes[c]}: de {a[c]} para {b[c]}" for c in sorted(a) if c in b and a[c] != b[c]]}


def gravar_do_texto(ano: str, texto: str, *, situacao: str, data: str, origem: str, arquivo: Path = ARQUIVO) -> dict[str, Any]:
    """Confere e grava o ano no arquivo, no lugar do que estava lá. Devolve o que bateu e a diferença para o que estava no arquivo, ou para o ano anterior quando o ano é novo."""
    linhas = ler_quadro(texto)
    conferido = conferir(texto, linhas)
    if sem_dona := sorted({f"{l['unidade']} ({l['nome_da_unidade']})" for l in linhas if l["unidade"][:3] not in SEM_SECRETARIA and not secretaria_da_unidade(l["unidade"])}):
        raise OrcamentoInvalido(f"falta ligar a secretaria em SECRETARIA_DO_ORGAO: {', '.join(sem_dona)}")
    guardado = json.loads(arquivo.read_text(encoding="utf-8"))
    de_antes = guardado["situacao"].get(ano)
    if de_antes and de_antes["situacao"] == "lei" and situacao == "projeto":
        raise OrcamentoInvalido(f"o arquivo ja tem a lei de {ano}, e o projeto nao entra no lugar dela")
    comparado = ano if de_antes else max(a for a in guardado["anos"] if a < ano)
    com_o_que = f"{guardado['situacao'][comparado]['situacao']} de {comparado}"
    novas = [[l[c] for c in CAMPOS] for l in linhas]
    mudou = o_que_mudou(guardado["anos"][comparado], novas)
    guardado["situacao"][ano] = {"situacao": situacao, "data": data, "origem": origem, "total": conferido["total"]}
    guardado["anos"][ano] = novas
    guardado = {"campos": CAMPOS, "situacao": dict(sorted(guardado["situacao"].items())), "anos": dict(sorted(guardado["anos"].items()))}
    arquivo.write_text(json.dumps(guardado, ensure_ascii=False, separators=(",", ":")).replace("],[", "],\n[") + "\n", encoding="utf-8")
    return {**conferido, "dotacoes": len(linhas), "comparado": com_o_que, "mudou": mudou}


def main(argumentos: list[str], arquivo: Path = ARQUIVO) -> int:
    import argparse
    le = argparse.ArgumentParser(prog="python -m contato.orcamento_da_prefeitura", description="Lê o PDF do orçamento, grava o arquivo e mostra o que mudou.")
    le.add_argument("ano", type=int)
    le.add_argument("pdf", type=Path)
    le.add_argument("--data", required=True, help="a data da lei ou do projeto, como 30/12/2026")
    le.add_argument("--origem", required=True, help="o número da lei e o lugar de onde o PDF veio")
    le.add_argument("--projeto", action="store_true", help="o PDF é o do projeto, e não o da lei")
    a = le.parse_args(argumentos)
    texto = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(a.pdf), "-"], capture_output=True, timeout=200, check=True).stdout.decode("utf-8")
    feito = gravar_do_texto(str(a.ano), texto, situacao="projeto" if a.projeto else "lei", data=a.data, origem=a.origem, arquivo=arquivo)
    print(f"{feito['dotacoes']} dotações de {a.ano} gravadas em {arquivo}. O total de {feito['total']} bate, e também o de {feito['orgaos']} órgãos e o de {feito['unidades']} unidades.")
    print(f"O que mudou em relação a: {feito['comparado']}")
    for o_que, quais in feito["mudou"].items():
        print(f"\n{len(quais)} {o_que}")
        print("\n".join(f"  {q}" for q in quais))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
