"""Mede se um modelo de linguagem separa, nos exemplos rotulados à mão, o contrato que é do produto do que não é.

Entrada: os exemplos de extrai_rotulados.py (produto, termo, rótulo à mão, objeto e órgão) e o catálogo de produtos
(instancias/produtos.toml), de onde sai o nome de cada produto.
O que acontece: o comando "roda" manda ao modelo, pelo Bedrock, o nome do tipo de produto, o termo de busca, o órgão e
o objeto de cada exemplo, e guarda a categoria que o modelo devolve, uma linha por exemplo. Ele para sozinho no prazo
em segundos e no teto em dólar, e continua de onde parou na rodada seguinte. Nenhum dado de fornecedor ou de pessoa
vai no pedido. O comando "compara" não chama modelo: ele cruza a categoria com o rótulo à mão e escreve as tabelas.
Saída: um arquivo .jsonl com a resposta de cada exemplo e, no "compara", o relato em markdown na tela.

As seis categorias são descritivas: licenca (licença ou assinatura do produto), modulo (produto como módulo de um
sistema maior), servico_pessoas (serviço feito por pessoas), curso (curso ou treinamento), coincidencia (número de
processo ou sigla) e outro. O rótulo à mão tem três valores: "1" (o produto), "p" (módulo) e "0" (fora).

Uso:
  python3 classifica.py roda <exemplos.json> <produtos.toml> <respostas.jsonl> --modelo <perfil de inferência>
  python3 classifica.py compara <exemplos.json> <respostas.jsonl>
"""
import argparse
import json
import re
import subprocess
import threading
import time
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

# Teto em dólares deste script, pela regra de 12/12/2026 (seção 12 de sistema/regras/escritorio.md, "teto em dólares no
# código"): a conta acumulada para o laço ao atingir este valor, sem esperar aviso da nuvem. O --teto-dolar nunca passa dele.
TETO_EM_DOLARES = 2.0
# Preço de tabela do modelo da medição (Claude Haiku 4.5 no Bedrock), em dólar por milhão de tokens.
PRECO_ENTRADA_POR_MILHAO = 1.0
PRECO_SAIDA_POR_MILHAO = 5.0

CATEGORIAS =["licenca", "modulo", "servico_pessoas", "curso", "coincidencia", "outro"]
NOME = {"licenca": "licença ou assinatura do produto", "modulo": "produto como módulo de um sistema maior",
        "servico_pessoas": "serviço feito por pessoas", "curso": "curso ou treinamento",
        "coincidencia": "coincidência de número de processo ou sigla", "outro": "outro"}
# O único produto do conjunto que é, ele mesmo, um curso. Nele a categoria "curso" é o produto.
PRODUTO_QUE_E_CURSO = "treino_ia"

SISTEMA = """Você confere contratos públicos brasileiros. Você recebe o nome de um tipo de produto de software, o termo de busca que achou o contrato, o órgão comprador e o objeto do contrato (só os primeiros 400 caracteres, que podem vir cortados). Diga em qual categoria o contrato cai em relação a esse tipo de produto. O tipo de produto vale para qualquer fornecedor, inclusive o produto de outra empresa.

Categorias:
- licenca: o contrato compra o próprio sistema ou serviço digital desse tipo, como licença, assinatura, locação, criação, implantação, manutenção, suporte ou hospedagem dele.
- modulo: esse tipo de produto aparece só como um módulo ou uma parte de um sistema maior, ou de um pacote com vários sistemas.
- servico_pessoas: o contrato compra trabalho feito por pessoas (mão de obra, assessoria, consultoria, execução manual), e não um sistema.
- curso: curso, treinamento, capacitação, palestra, congresso ou inscrição em evento.
- coincidencia: as palavras do termo aparecem só como número de processo ou de protocolo, como sigla com outro sentido ou como texto quebrado, sem relação com o que se compra.
- outro: nenhuma das anteriores.

Regra do Papel Zero (Ramon, 12/12/2026: "Digitalização feita por empresa é justamente o papel zero."): quando o tipo de produto é o Papel Zero e o contrato compra o serviço de digitalização de documentos ou de acervo executado por uma empresa, com ou sem sistema junto, a categoria é licenca, e não servico_pessoas. Locação de impressora ou outsourcing de impressão que só cita digitalização continua em outro, e consultoria arquivística sem digitalizar continua em servico_pessoas.

Responda só com um JSON de uma linha: {"categoria": "<uma das seis>", "motivo": "<até 15 palavras>"}"""


def chave(exemplo):
    return f"{exemplo['produto']}|{exemplo['termo']}|{exemplo['posicao']}"


def pedido(exemplo, nomes):
    return (f"Tipo de produto: {nomes[exemplo['produto']]}\nTermo de busca que achou o contrato: {exemplo['termo']}\n"
            f"Órgão: {exemplo['orgao']}\nObjeto: {exemplo['objeto']}")


def le_respostas(caminho):
    respostas = {}
    try:
        with open(caminho, encoding="utf-8") as arquivo:
            for linha in arquivo:
                if linha.strip():
                    r = json.loads(linha)
                    respostas[r["id"]] = r
    except FileNotFoundError:
        pass
    return respostas


def custo_chamada(entrada, saida, preco_entrada=PRECO_ENTRADA_POR_MILHAO, preco_saida=PRECO_SAIDA_POR_MILHAO):
    """O custo de uma chamada em dólar: tokens de entrada e de saída vezes o preço de tabela por milhão."""
    return entrada / 1e6 * preco_entrada + saida / 1e6 * preco_saida


def dolar(respostas, preco_entrada, preco_saida):
    entrada = sum(r["entrada"] for r in respostas)
    saida = sum(r["saida"] for r in respostas)
    return entrada, saida, custo_chamada(entrada, saida, preco_entrada, preco_saida)


class TetoAtingido(RuntimeError):
    """O gasto acumulado chegou ao teto em dólares. O laço para e nenhuma chamada nova sai."""


class Acumulado:
    """A conta do gasto, chamada a chamada. soma() e confere() levantam TetoAtingido quando o acumulado chega ao teto.
    Só o caminho que chama a API usa esta conta. O arquivo escrito pelo agente (sem chamada de API) não passa por ela."""

    def __init__(self, inicial, teto, preco_entrada=PRECO_ENTRADA_POR_MILHAO, preco_saida=PRECO_SAIDA_POR_MILHAO):
        self.gasto, self.teto = inicial, teto
        self.preco_entrada, self.preco_saida = preco_entrada, preco_saida
        self.trava = threading.Lock()

    def confere(self):
        if self.gasto >= self.teto:
            raise TetoAtingido(f"gasto acumulado US$ {self.gasto:.4f} atingiu o teto de US$ {self.teto:.2f}")

    def soma(self, entrada, saida):
        with self.trava:
            self.gasto += custo_chamada(entrada, saida, self.preco_entrada, self.preco_saida)
            self.confere()


def chama(modelo, perfil, regiao, texto):
    """Uma chamada ao modelo pela linha de comando da AWS. Devolve (categoria, motivo, entrada, saída) ou levanta erro."""
    comando = ["aws", "bedrock-runtime", "converse", "--profile", perfil, "--region", regiao, "--model-id", modelo,
               "--system", json.dumps([{"text": SISTEMA}], ensure_ascii=False),
               "--messages", json.dumps([{"role": "user", "content": [{"text": texto}]}], ensure_ascii=False),
               "--inference-config", json.dumps({"maxTokens": 120, "temperature": 0}), "--output", "json"]
    r = subprocess.run(comando, capture_output=True, text=True, timeout=90)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:600])
    corpo = json.loads(r.stdout)
    bruto = corpo["output"]["message"]["content"][0]["text"]
    achado = re.search(r"\{.*\}", bruto, re.S)
    categoria, motivo = "invalida", bruto[:200]
    if achado:
        try:
            dito = json.loads(achado.group(0))
            if dito.get("categoria") in CATEGORIAS:
                categoria, motivo = dito["categoria"], str(dito.get("motivo", ""))[:200]
        except json.JSONDecodeError:
            pass
    return categoria, motivo, corpo["usage"]["inputTokens"], corpo["usage"]["outputTokens"]


def roda(args):
    with open(args.exemplos, encoding="utf-8") as arquivo:
        exemplos = json.load(arquivo)
    with open(args.produtos, "rb") as arquivo:
        nomes = {slug: bloco["nome"] for slug, bloco in tomllib.load(arquivo)["produtos"].items()}
    feitas = le_respostas(args.respostas)
    faltam = [e for e in exemplos if chave(e) not in feitas]
    trava, parar, erros = threading.Lock(), threading.Event(), []
    fim = time.time() + args.segundos
    novas = []
    # O teto da linha de comando nunca passa da constante do código (regra de 12/12/2026).
    teto = min(args.teto_dolar, TETO_EM_DOLARES)
    acumulado = Acumulado(dolar(list(feitas.values()), args.preco_entrada, args.preco_saida)[2], teto,
                          args.preco_entrada, args.preco_saida)
    teto_batido = []

    def uma(exemplo):
        if parar.is_set() or time.time() > fim:
            return
        try:
            acumulado.confere()
        except TetoAtingido as aviso:
            parar.set()
            teto_batido.append(str(aviso))
            return
        try:
            categoria, motivo, entrada, saida = chama(args.modelo, args.perfil, args.regiao, pedido(exemplo, nomes))
        except Exception as erro:  # o erro fica na lista e o exemplo volta na rodada seguinte
            with trava:
                erros.append(str(erro))
            if "AccessDenied" in str(erro) or "use case" in str(erro):
                parar.set()
            return
        linha = {"id": chave(exemplo), "modelo": args.modelo, "categoria": categoria, "motivo": motivo,
                 "entrada": entrada, "saida": saida}
        with trava:
            novas.append(linha)
            with open(args.respostas, "a", encoding="utf-8") as arquivo:
                arquivo.write(json.dumps(linha, ensure_ascii=False) + "\n")
        try:
            acumulado.soma(entrada, saida)  # a resposta já paga fica gravada, e o laço para aqui
        except TetoAtingido as aviso:
            parar.set()
            teto_batido.append(str(aviso))

    with ThreadPoolExecutor(max_workers=args.paralelo) as fila:
        list(fila.map(uma, faltam))
    todas = list(feitas.values()) + novas
    entrada, saida, gasto = dolar(todas, args.preco_entrada, args.preco_saida)
    print(f"feitas nesta rodada: {len(novas)}. total: {len(todas)} de {len(exemplos)}. erros: {len(erros)}")
    print(f"tokens de entrada {entrada}, de saída {saida}, gasto US$ {gasto:.4f}")
    for erro in sorted(set(erros))[:3]:
        print("ERRO:", erro)
    if teto_batido:
        faltaram = len(exemplos) - len(todas)
        print(f"TETO: gasto acumulado US$ {acumulado.gasto:.4f} atingiu o teto de US$ {teto:.2f}. "
              f"O laço parou e faltaram {faltaram} contratos de {len(exemplos)}.")
        raise TetoAtingido(f"{teto_batido[0]}. Faltaram {faltaram} contratos.")


def como_rotulo(produto, categoria, servico):
    """A categoria do modelo na régua de três valores do rótulo à mão. O serviço feito por pessoas entra como o
    parâmetro servico mandar, porque a leitura à mão ora contou o serviço como o produto, ora como fora."""
    if categoria == "licenca":
        return "1"
    if categoria == "modulo":
        return "p"
    if categoria == "curso":
        return "1" if produto == PRODUTO_QUE_E_CURSO else "0"
    if categoria == "servico_pessoas":
        return servico
    return "0"


def pelo_criterio(produto, categoria):
    """A linha em que o contrato cai pelas frases do Ramon de 09/12, de 11/12 e de 12/12/2026 ("serviços feitos por
    pessoa entram no nosso alvo, só que com prioridade mais baixa")."""
    if categoria == "licenca" or (categoria == "curso" and produto == PRODUTO_QUE_E_CURSO):
        return "produto nosso"
    if categoria == "modulo":
        return "não tem, prioridade baixa"
    if categoria == "servico_pessoas":
        return "alvo, prioridade baixa (serviço de pessoas)"
    return "fora"


QUATRO = ["produto", "modulo", "servico", "fora"]


def quatro_valores(produto, categoria):
    """A categoria do modelo na régua de quatro valores de 12/12/2026: produto nosso, módulo de sistema maior,
    serviço feito por pessoas (alvo, prioridade baixa) e fora."""
    if categoria == "licenca" or (categoria == "curso" and produto == PRODUTO_QUE_E_CURSO):
        return "produto"
    if categoria == "modulo":
        return "modulo"
    if categoria == "servico_pessoas":
        return "servico"
    return "fora"


def referencia_quatro(exemplo, ajuste):
    """O rótulo à mão (três valores) na régua de quatro valores. O rótulo "0" vira "servico" quando o id está na
    lista "servico" do arquivo de ajuste (leitura dos contratos "fora" que compram trabalho de pessoas no assunto do
    produto), e qualquer rótulo vira "produto" quando o id está na lista "produto" (a regra da digitalização)."""
    k = chave(exemplo)
    if k in ajuste.get("produto", ()):
        return "produto"
    if k in ajuste.get("servico", ()):
        return "servico"
    return {"1": "produto", "p": "modulo", "0": "fora"}[exemplo["rotulo"]]


def compara_quatro(pares, ajuste):
    n = len(pares)
    certos = [(e, r) for e, r in pares if quatro_valores(e["produto"], r["categoria"]) == referencia_quatro(e, ajuste)]
    print(f"\nAcerto nos quatro valores (produto, módulo, serviço de pessoas como alvo de prioridade baixa, fora): {pct(len(certos), n)}\n")
    print("| Referência | " + " | ".join(QUATRO) + " | total |")
    print("|---|" + "---|" * (len(QUATRO) + 1))
    for ref in QUATRO:
        conta = Counter(quatro_valores(e["produto"], r["categoria"]) for e, r in pares if referencia_quatro(e, ajuste) == ref)
        print(f"| {ref} | " + " | ".join(str(conta[c]) for c in QUATRO) + f" | {sum(conta.values())} |")
    print("\n| Produto | Exemplos | Acerto nos quatro valores |")
    print("|---|---|---|")
    for produto in sorted({e["produto"] for e, _ in pares}):
        grupo = [(e, r) for e, r in pares if e["produto"] == produto]
        ok = sum(1 for e, r in grupo if quatro_valores(e["produto"], r["categoria"]) == referencia_quatro(e, ajuste))
        print(f"| {produto} | {len(grupo)} | {pct(ok, len(grupo))} |")
    print("\nDivergências nos quatro valores\n")
    for e, r in pares:
        dito, ref = quatro_valores(e["produto"], r["categoria"]), referencia_quatro(e, ajuste)
        if dito != ref:
            print(f"- {chave(e)}: referência {ref}, agente {dito} (\"{r['motivo']}\"). {e['orgao']}: \"{' '.join(e['objeto'].split())[:160]}\"")


def pct(parte, todo):
    return f"{parte} de {todo} ({round(100 * parte / todo) if todo else 0}%)"


def compara(args):
    with open(args.exemplos, encoding="utf-8") as arquivo:
        exemplos = json.load(arquivo)
    respostas = le_respostas(args.respostas)
    pares = [(e, respostas[chave(e)]) for e in exemplos if chave(e) in respostas]
    n = len(pares)
    modelos = sorted({r["modelo"] for _, r in pares})
    print(f"Modelo: {', '.join(modelos)}. Classificados: {n} de {len(exemplos)}. "
          f"Resposta fora do formato: {sum(1 for _, r in pares if r['categoria'] == 'invalida')}.\n")

    print("Tabela cruzada (linha: rótulo à mão, coluna: categoria do modelo)\n")
    colunas = CATEGORIAS + ["invalida"]
    print("| Rótulo à mão | " + " | ".join(colunas) + " | total |")
    print("|---|" + "---|" * (len(colunas) + 1))
    for rotulo, nome in (("1", "o produto"), ("p", "módulo"), ("0", "fora")):
        conta = Counter(r["categoria"] for e, r in pares if e["rotulo"] == rotulo)
        print(f"| {nome} | " + " | ".join(str(conta[c]) for c in colunas) + f" | {sum(conta.values())} |")

    def acerto(grupo, servico):
        return sum(1 for e, r in grupo if como_rotulo(e["produto"], r["categoria"], servico) == e["rotulo"])

    print(f"\nAcerto nos três valores, com o serviço feito por pessoas lido como o produto: {pct(acerto(pares, '1'), n)}")
    print(f"Acerto nos três valores, com o serviço feito por pessoas lido como fora: {pct(acerto(pares, '0'), n)}\n")

    print("Acerto por valor do rótulo à mão\n")
    print("| Rótulo à mão | Exemplos | Acerto (serviço como o produto) | Acerto (serviço como fora) |")
    print("|---|---|---|---|")
    for rotulo, nome in (("1", "o produto"), ("p", "módulo"), ("0", "fora")):
        grupo = [(e, r) for e, r in pares if e["rotulo"] == rotulo]
        print(f"| {nome} | {len(grupo)} | {pct(acerto(grupo, '1'), len(grupo))} | {pct(acerto(grupo, '0'), len(grupo))} |")

    print("\nPor produto\n")
    print("| Produto | Exemplos | Acerto (serviço como o produto) | Acerto (serviço como fora) | " + " | ".join(CATEGORIAS) + " |")
    print("|---|---|---|---|" + "---|" * len(CATEGORIAS))
    for produto in sorted({e["produto"] for e, _ in pares}):
        grupo = [(e, r) for e, r in pares if e["produto"] == produto]
        conta = Counter(r["categoria"] for _, r in grupo)
        print(f"| {produto} | {len(grupo)} | {pct(acerto(grupo, '1'), len(grupo))} | {pct(acerto(grupo, '0'), len(grupo))} | "
              + " | ".join(str(conta[c]) for c in CATEGORIAS) + " |")

    print("\nPor termo\n")
    print("| Produto | Termo | Exemplos | Acerto (serviço como o produto) | Acerto (serviço como fora) |")
    print("|---|---|---|---|---|")
    for produto, termo in sorted({(e["produto"], e["termo"]) for e, _ in pares}):
        grupo = [(e, r) for e, r in pares if (e["produto"], e["termo"]) == (produto, termo)]
        print(f"| {produto} | {termo} | {len(grupo)} | {acerto(grupo, '1')} | {acerto(grupo, '0')} |")

    print("\nA conta pelas frases de 09/12 e 11/12/2026 (categoria do modelo, sem o rótulo à mão)\n")
    linhas = ["produto nosso", "não tem, prioridade baixa", "oportunidade de contrato", "fora"]
    print("| Produto | " + " | ".join(linhas) + " |")
    print("|---|" + "---|" * len(linhas))
    for produto in sorted({e["produto"] for e, _ in pares}) + ["TODOS"]:
        conta = Counter(pelo_criterio(e["produto"], r["categoria"]) for e, r in pares if produto in (e["produto"], "TODOS"))
        print(f"| {produto} | " + " | ".join(str(conta[linha]) for linha in linhas) + " |")

    print("\nDivergências (até 10, com o serviço lido como o produto)\n")
    rotulo_nome = {"1": "o produto", "p": "módulo", "0": "fora"}
    diverge = [(e, r) for e, r in pares if como_rotulo(e["produto"], r["categoria"], "1") != e["rotulo"]]
    for i, (e, r) in enumerate(diverge[::max(1, len(diverge) // 10)][:10], 1):
        objeto = " ".join(e["objeto"].split())[:260]
        print(f"{i}. {e['produto']}, termo \"{e['termo']}\". À mão: {rotulo_nome[e['rotulo']]}. Modelo: {NOME.get(r['categoria'], r['categoria'])} "
              f"(\"{r['motivo']}\"). Órgão: {e['orgao']}. Objeto: \"{objeto}\"")
    print(f"\nTotal de divergências nessa leitura: {len(diverge)} de {n}.")

    if args.ajuste:
        with open(args.ajuste, encoding="utf-8") as arquivo:
            compara_quatro(pares, json.load(arquivo))

    entrada, saida, gasto = dolar([r for _, r in pares], args.preco_entrada, args.preco_saida)
    if n:
        por_contrato = gasto / n
        print(f"\nGasto: {entrada} tokens de entrada e {saida} de saída, US$ {gasto:.4f} "
              f"(a US$ {args.preco_entrada} e US$ {args.preco_saida} por milhão). Média de {entrada / n:.0f} tokens de entrada "
              f"e {saida / n:.0f} de saída por contrato, US$ {por_contrato:.5f} por contrato.")
        print(f"Projeção: {args.base} contratos custam US$ {por_contrato * args.base:.2f}, e {args.mes} por mês custam US$ {por_contrato * args.mes:.2f}.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="comando", required=True)
    r = sub.add_parser("roda")
    r.add_argument("exemplos")
    r.add_argument("produtos")
    r.add_argument("respostas")
    r.add_argument("--modelo", required=True)
    r.add_argument("--perfil", default="agentes")
    r.add_argument("--regiao", default="us-east-1")
    r.add_argument("--segundos", type=float, default=120)
    r.add_argument("--paralelo", type=int, default=6)
    r.add_argument("--teto-dolar", type=float, default=TETO_EM_DOLARES,
                   help=f"teto em dólar da rodada, nunca acima de TETO_EM_DOLARES ({TETO_EM_DOLARES})")
    c = sub.add_parser("compara")
    c.add_argument("exemplos")
    c.add_argument("respostas")
    c.add_argument("--base", type=int, default=25000)
    c.add_argument("--mes", type=int, default=2000)
    c.add_argument("--ajuste", help="JSON com as listas 'servico' e 'produto' de ids, para o acerto nos quatro valores")
    for comando in (r, c):
        comando.add_argument("--preco-entrada", type=float, default=PRECO_ENTRADA_POR_MILHAO,
                             help="dólar por milhão de tokens de entrada")
        comando.add_argument("--preco-saida", type=float, default=PRECO_SAIDA_POR_MILHAO,
                             help="dólar por milhão de tokens de saída")
    args = p.parse_args()
    {"roda": roda, "compara": compara}[args.comando](args)


if __name__ == "__main__":
    main()
