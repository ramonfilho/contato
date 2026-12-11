"""Monta o conjunto de exemplos rotulados à mão no estudo dos termos de 11/12/2026, para medir um modelo de linguagem.

Entrada: o arquivo soma.json da contagem dos termos (para cada "produto|termo", a lista de exemplos sorteados, cada um
com objeto e órgão) e os rótulos abaixo, dados à mão na leitura do estudo, um caractere por exemplo, na ordem da lista.
O que acontece: o programa casa os 10 primeiros exemplos de cada termo com o rótulo da mesma posição e guarda só os
decididos.
Saída: um JSON com uma linha por exemplo (produto, termo, posição, rótulo, objeto e órgão) e a contagem na tela.

Os rótulos: "1" é o produto, "p" é o produto como módulo de um sistema maior, "0" não é o produto, "?" ficou sem
decisão (o termo aparece depois dos 400 caracteres guardados) e "=" é contrato repetido. Só "1", "p" e "0" entram.
O objeto tem os primeiros 400 caracteres e o exemplo não traz fornecedor nem dado de pessoa.

Uso: python3 extrai_rotulados.py <soma.json> <saida.json>
"""
import json
import sys

ROT = {
    "redacao_legislativa|elaboração de proposições": "?000000",
    "processo_legislativo|processo legislativo eletrônico": "pp=p11=11=",
    "processo_legislativo|sistema legislativo": "1ppp1?p?1p",
    "processo_legislativo|SAPL": "1p1111?1p1",
    "processo_legislativo|sistema de apoio ao processo legislativo": "11111p?p11",
    "processo_legislativo|gestão legislativa": "111111111p",
    "papel_zero|gestão eletrônica de documentos": "?p11p1p1==",
    "papel_zero|digitalização de documentos": "01001001=1",
    "papel_zero|digitalização de acervo": "p111111111",
    "papel_zero|gestão documental": "10011110p1",
    "treino_ia|capacitação em inteligência artificial": "1111111111",
    "treino_ia|curso de inteligência artificial": "1111111111",
    "treino_ia|treinamento em inteligência artificial": "1",
    "treino_ia|inteligência artificial": "00?010100?",
    "emendas|emendas impositivas": "0000=00000",
    "emendas|emendas parlamentares": "0000000000",
    "emendas|gestão de emendas": "?0100=00p=",
    "redes|monitoramento de redes sociais": "11100011",
    "redes|monitoramento de mídias sociais": "1000",
    "redes|análise de sentimento": "10",
    "site|site institucional": "110ppp1p11",
    "site|portal institucional": "1p10?11p?0",
    "site|sítio eletrônico": "1111pp0110",
    "hospedagem|hospedagem de site": "p11p1pp111",
    "hospedagem|hospedagem de sistemas": "011p1=?1?=",
    "hospedagem|hospedagem em nuvem": "pppppp?ppp",
    "email|e-mail institucional": "?11ppp1p1p",
    "email|correio eletrônico": "1111p00111",
    "email|contas de e-mail": "p11ppp1ppp",
    "email|Google Workspace": "1111111111",
    "participacao|participação popular": "00000p?000",
    "participacao|participação cidadã": "0?1=0===",
    "gabinete|gestão de gabinete": "pppp=pp",
    "gabinete|atividade parlamentar": "00000000=",
    "automacao|automação de processos": "?011000???",
    "automacao|automação de tarefas": "001001=?",
    "automacao|RPA": "0000000000",
}


def exemplos(bloco):
    """A lista de exemplos de um termo, que é o único valor em lista do bloco dele."""
    for valor in bloco.values():
        if isinstance(valor, list):
            return valor
    return []


def monta(soma):
    linhas = []
    for chave, rotulos in ROT.items():
        produto, termo = chave.split("|", 1)
        lidos = exemplos(soma[chave])[:10]
        if len(lidos) != len(rotulos):
            raise SystemExit(f"{chave}: {len(lidos)} exemplos e {len(rotulos)} rótulos")
        for posicao, (exemplo, rotulo) in enumerate(zip(lidos, rotulos)):
            if rotulo in "1p0":
                linhas.append({"produto": produto, "termo": termo, "posicao": posicao, "rotulo": rotulo,
                               "objeto": exemplo["objeto"], "orgao": exemplo.get("orgao", "")})
    return linhas


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    with open(sys.argv[1], encoding="utf-8") as entrada:
        linhas = monta(json.load(entrada))
    with open(sys.argv[2], "w", encoding="utf-8") as saida:
        json.dump(linhas, saida, ensure_ascii=False, indent=1)
    conta = {r: sum(1 for linha in linhas if linha["rotulo"] == r) for r in "1p0"}
    sem_decisao = sum(r.count("?") for r in ROT.values())
    repetidos = sum(r.count("=") for r in ROT.values())
    print(f"{len(linhas)} exemplos decididos em {len(ROT)} termos e {len({c.split('|')[0] for c in ROT})} produtos: {conta}")
    print(f"fora do conjunto: {sem_decisao} sem decisão e {repetidos} repetidos")


if __name__ == "__main__":
    main()
