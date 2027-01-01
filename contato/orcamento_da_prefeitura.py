"""As dotações do orçamento da prefeitura, para o pedido sugerir de onde sai o dinheiro (27/12/2026).

Dotação é o código que diz de qual parte do orçamento sai o pagamento: a unidade, a função, o programa, a ação, a natureza da despesa e a fonte. A lei do orçamento é
pública e traz a lista inteira no "Quadro de detalhamento da despesa por U.O.".
Entrada: o texto do PDF da lei, tirado com `pdftotext -layout`. Processamento: cada linha do quadro vira uma dotação, com o nome da ação, que ocupa várias linhas à
esquerda do código. Saída: a lista de dotações, gravada em contato/dados/dotacoes_de_contagem.json e carregada na tabela dotacao_do_orcamento (migração 0064).
Para o orçamento do ano seguinte: baixar a lei em https://portal.contagem.mg.gov.br/portal/transparencia/151/loa---lei-orcamentaria-anual/ e rodar
`python -m contato.orcamento_da_prefeitura <ano> <lei.txt> <total da lei em reais>`. O programa recusa a lista cuja soma não bate com o total.
O saldo de cada dotação não é público: quem confirma se há dinheiro é a CCOAF.
"""
from __future__ import annotations

import functools
import json
import re
import sys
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
# o órgão da lei (os 3 primeiros números da unidade) e a secretaria do cadastro. A Funec e o Previcon são unidades de um órgão maior
SECRETARIA_DO_ORGAO = {"102": "gabinete-da-prefeita", "103": "governo-e-participacao-popular", "104": "procuradoria-geral-do-municipio", "105": "controladoria-geral-do-municipio",
                       "106": "comunicacao", "107": "administracao", "108": "fazenda", "109": "planejamento-orcamento-e-gestao", "110": "desenvolvimento-social-e-seguranca-alimentar",
                       "111": "desenvolvimento-urbano", "112": "educacao", "113": "saude", "114": "desenvolvimento-economico", "115": "obras", "116": "transcon", "117": "defesa-social",
                       "118": "direitos-humanos-e-cidadania", "120": "esportes-e-lazer", "121": "meio-ambiente-e-desenvolvimento-sustentavel", "124": "cultura",
                       "125": "tecnologia-da-informacao", "126": "parques-e-pracas-de-contagem", "127": "geral", "128": "licitacao-e-contratos", "129": "habitacao",
                       "130": "servicos-urbanos", "131": "trabalho-e-geracao-de-renda", "132": "mulher-e-da-juventude"}
SECRETARIA_DA_UNIDADE = {"1072": "iprevicon", "1073": "iprevicon", "1074": "iprevicon", "1122": "fundacao-de-ensino-de-contagem"}
FORA_DO_NOME = re.compile(r"Aplicação Programada|Resu\. Ação|EM R\$|^\s*[\d.]+\s*$|TOTAL|Página|PREFEITURA MUNICIPAL", re.IGNORECASE)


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
    """Põe na tabela as dotações do arquivo, por ano. O ano que já está inteiro no banco não é gravado de novo, e o que mudou troca de uma vez.
    O usuário do ar lê, insere e atualiza, e não apaga nada. Por isso a troca é linha por linha, e o arquivo menor do que o banco é recusado, porque a linha que saiu ficaria valendo."""
    novas, troca = 0, ", ".join(f"{c} = EXCLUDED.{c}" for c in CAMPOS)
    for ano, linhas in json.loads(arquivo.read_text(encoding="utf-8"))["anos"].items():
        with db.escrever(con):
            ja = con.execute("SELECT count(*) AS n, COALESCE(sum(valor), 0) AS total FROM dotacao_do_orcamento WHERE ano = %s", (int(ano),)).fetchone()
            if (ja["n"], int(ja["total"])) == (len(linhas), sum(l[-1] for l in linhas)):
                continue
            if ja["n"] > len(linhas):
                raise OrcamentoInvalido(f"o banco tem {ja['n']} dotacoes de {ano}, e o arquivo tem {len(linhas)}: quem tira linha e o dono do banco, numa migracao")
            for ordem, linha in enumerate(linhas, 1):
                con.execute(f"INSERT INTO dotacao_do_orcamento (ano, ordem, {', '.join(CAMPOS)}) VALUES (%s, %s, {', '.join(['%s'] * len(CAMPOS))}) ON CONFLICT (ano, ordem) DO UPDATE SET {troca}", (int(ano), ordem, *linha))
            novas += len(linhas)
    return {"gravadas": novas}


def main(argumentos: list[str]) -> int:
    ano, caminho, total = argumentos
    linhas = ler_quadro(Path(caminho).read_text(encoding="utf-8"))
    if sum(l["valor"] for l in linhas) != int(total):
        raise OrcamentoInvalido(f"{len(linhas)} dotacoes somam {sum(l['valor'] for l in linhas)}, e a lei diz {total}")
    guardado = json.loads(ARQUIVO.read_text(encoding="utf-8")) if ARQUIVO.exists() else {"anos": {}}
    guardado["anos"][ano] = [[l[c] for c in CAMPOS] for l in linhas]
    ARQUIVO.write_text(json.dumps({"campos": CAMPOS, **guardado}, ensure_ascii=False, separators=(",", ":")).replace("],[", "],\n[") + "\n", encoding="utf-8")
    print(f"{len(linhas)} dotacoes de {ano} gravadas em {ARQUIVO}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
