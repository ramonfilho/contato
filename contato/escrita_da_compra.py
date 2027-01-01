"""O formato único em que o termo de referência e o estudo técnico chegam ao sistema, e o conversor que o monta (31/12/2026).

Para que serve: há duas versões do programa que escreve, uma só com código e outra com inteligência artificial, e o Ramon ainda não escolheu. O resto do sistema lê só este formato, e
por isso não muda com a escolha.
Entrada: o texto de cada documento e a lista do que conferir, como as duas versões entregam. Saída: uma escrita por documento, só com dicionários e listas, que cabe em JSON.
Este arquivo não abre banco, não chama a nuvem e não monta tela. Como se prova: tests/test_escrita_da_compra.py.

A ESCRITA DE UM DOCUMENTO
  partes      [{ordem, chave, titulo, texto, quadros: [{titulo, cabeca, linhas}]}]   as mesmas partes de parte_do_documento
  perguntas   [{id, numero, assunto, texto, ja_feita, lugares, partes, opcoes: [{rotulo, entra, pede}]}]   na ordem de importância
  sugestoes   [{ordem, trecho, valor, origem}]
O LUGAR ABERTO é [FALTA: x], no texto e na célula. O x é o nome do lugar. O mesmo nome é o mesmo dado, nos dois documentos, e é por ele que tudo se acha. Não há posição guardada.
A PERGUNTA diz em `lugares` os nomes que a resposta preenche, e em `partes` onde ela aparece. Sem lugar, ela é só um aviso, ou da parte dela ou do documento inteiro. `ja_feita` é a que
  o outro documento já fez. Ela não conta no limite.
A OPÇÃO diz em `entra` o que vai para cada lugar, {nome: texto}, e em `pede` os nomes que a pessoa ainda tem de escrever. "Outro prazo" não traz nada em `entra`. A pergunta sem opção
  pede todos os lugares dela. O certo é a versão dizer o que entra, entre chaves, no fim da opção: "(a) 135 por mês {quantidade total = 1.620 caixas}". O nome é o que ela escreveu no lugar.
  Sem as chaves, o conversor só preenche `entra` quando o texto da opção cabe na frase. Na dúvida ele pede, porque número errado no papel é pior que um campo a mais.
A SUGESTÃO já está no texto. `trecho` é a frase dela, letra por letra, e `valor` é o pedaço dessa frase que o "Mudar" troca. A origem fica fora do texto, e por isso não sai no PDF.
A RESPOSTA, que a tela grava (contato/resposta_no_documento.py): {id da pergunta: {opcao: número da opção ou None, rotulo: o texto dela, valores: {nome do lugar: texto}}}. Vale o rótulo,
  porque a mesma pergunta pode ser escrita de novo com as opções noutra ordem (opcao_da). O lugar sem pergunta usa id_do_lugar, com o mesmo formato. O "Mudar" de uma sugestão usa id_da_sugestao, e leva mais {sugestao: {trecho, valor, agora}}. com_respostas aplica os três, e também na escrita nova.
A CONTA: o total de uma linha é a quantidade vezes o valor de um, e o da tabela é a soma. com_respostas escreve o total que estava aberto assim que os números dele existem (da_conta).

QUEM GRAVA (o nascimento do documento)
  escritas = converter({"termo_de_referencia": texto}, lista, ja_feitas=[as perguntas do estudo])
  escrita = com_respostas(no_limite(escritas["termo_de_referencia"], ja_na_compra=quantas o estudo fez), respostas)
  documento.partes recebe lista_das_partes(escrita). Para cada item de partes_prontas(escrita), documento.gravar_parte recebe antes {ordem, estado: "escrevendo"}, e depois o item.
    Vale também para a parte que a pessoa corrigiu: o texto dela não muda, e as tabelas passam a ser as da escrita nova.
  documento.guardar_ficha recebe na_ficha(ficha, tipo, escrita), com a escrita que com_respostas devolveu. A ficha guarda em ficha["escrita"][tipo] todas as perguntas, também as respondidas, as
    sugestões e, em `sem`, como as partes eram antes de as respostas entrarem, o texto de um lado e cada célula das tabelas do outro. É por ele que a pessoa muda uma resposta depois de o documento
    ser escrito de novo, ou de ela corrigir a frase da mesma parte. Em `com` ficam as respostas que entraram no texto. As de agora, da compra inteira, ficam em ficha["respostas"].
QUEM MOSTRA (a tela e o PDF)
  da_ficha(ficha, tipo) devolve as perguntas e as sugestões. em_ordem(texto, quadros) põe cada quadro depois do item dele. Documento antigo sai como hoje, com os quadros no fim.
QUEM RESPONDE
  preencher(parte, {nome do lugar: texto}) troca o lugar no texto e nas células, e devolve a parte nova.
  A resposta que chega no meio de uma escrita não se perde: ficha_guardada.com_as_correcoes leva ficha["respostas"] da ficha de antes para a nova.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from contato import fabricante_no_pedido
from contato.ficha_guardada import frases
from contato.redator_palavras import FALTA, simples

ESTUDO, TERMO = "estudo_tecnico", "termo_de_referencia"
NA_ORDEM = (ESTUDO, TERMO)
# A chave que liga a escrita nova. Sem ela, ou com outro valor, nada muda no sistema.
VARIAVEL_DA_VERSAO, VERSOES = "CONTATO_ESCRITA_DA_COMPRA", ("sem_ia", "agente_redator")
# Os limites de perguntas. O 5 por compra, somando o estudo e o termo, é o das Decisões 374 e 379. O de cada documento nasce igual, e assim não corta nada a mais.
VARIAVEL_POR_DOCUMENTO, VARIAVEL_POR_COMPRA, PADRAO = "CONTATO_PERGUNTAS_POR_DOCUMENTO", "CONTATO_PERGUNTAS_POR_COMPRA", 5

Escrita = dict[str, Any]


class EscritaInvalida(ValueError):
    """O texto não serve de documento. A mensagem diz o que falta, e nunca traz o texto da compra."""


def versao() -> str:
    """A versão ligada, ou vazio quando a escrita nova está desligada."""
    dita = os.environ.get(VARIAVEL_DA_VERSAO, "")
    return dita if dita in VERSOES else ""


def limites() -> tuple[int, int]:
    """(perguntas por documento, perguntas por compra)."""
    def numero(variavel: str) -> int:
        dito = os.environ.get(variavel, "")
        return int(dito) if re.fullmatch(r"\d{1,2}", dito) else PADRAO
    return numero(VARIAVEL_POR_DOCUMENTO), numero(VARIAVEL_POR_COMPRA)


# --- o que as duas versões escrevem ---------------------------------------------------------------------------------------------------------------------

# A entrada o põe depois da vírgula e do "e" que não separam nada, como em "Lei 6.360/1976, art. 12" (contato/entrada_da_escrita.py). Não se vê, e sai aqui
NAO_SEPARA = "\u2060"
_PARTE = re.compile(r"(\d{1,3})\.\s+(\S.*?)\s*$")
_ITEM = re.compile(r"(\d{1,3}(?:\.\d{1,3})+)\.?\s")
_ALINEA = re.compile(r"\s*[a-z]{1,2}\)\s")
_LINHA_DE_TRACO = re.compile(r"[\s|:-]+")
# [ABERTO 3: x] e [ABERTO: x] são da versão com IA. [PREENCHER, pergunta 3: x], [ESCOLHER, pergunta 3: x] e [R$ 1,00 ou R$ 2,00] são da versão sem IA
_LUGAR = re.compile(r"\[(?:(?:ABERTO|PREENCHER|ESCOLHER)(?:,?\s*(?:pergunta\s+)?(\d{1,2}))?\s*(?::\s*([^\]\n]+))?|(R\$ [^\]\n]+ ou R\$ [^\]\n]+))\]")
SUGESTAO = re.compile(r"\s*\(sugest[ãa]o\b[:,]?\s*(?:tirada\s+d[aeo]s?\s+)?((?:[^()]|\([^()]*\))+)\)", re.IGNORECASE)
# a frase que manda conferir na lista: no sistema a lista tem outro lugar, e o número dela não diz nada no documento
_REFERENCIA = re.compile(r"\s*\(pergunta (\d{1,2})\)|\s*\b(?:Conferir na|O certo sai da) pergunta (\d{1,2})\.|,? na pergunta (\d{1,2})\b", re.IGNORECASE)
_SOBROU = re.compile(r"\[(?:ABERTO|PREENCHER|ESCOLHER)\b|\(sugest[ãa]o\b", re.IGNORECASE)
_JA_NO_CABECALHO = re.compile(r"(?:estudo tecnico(?: preliminar)?|termo de referencia|prefeitura (?:municipal )?de contagem)")
_QUADRO_DO_ITEM = re.compile(r"Quadro(?: \d+)? do item ([\d.]+)")
DO_COMECO = "Quadro do começo da parte"

# O título de cada parte, sem acento, e a chave que o resto do sistema conhece: o edital lê o termo por ela (contato/leitura_do_termo.py). Vale a primeira linha que casa.
_CHAVES = ((r"responsave(?:l|is) pela elaboracao|^assinaturas", "responsavel_pela_elaboracao"), (r"^(?:de acordo|aprovacao) da (?:superintendencia|diretoria)", "de_acordo_da_superintendencia"),
           (r"^(?:ciente|ciencia) da subsecretaria", "ciente_da_subsecretaria"), (r"ordenador(?:es)? d[ea] despesa", "aprovacao_do_ordenador"), (r"^d?o?s? ?objeto|^condicoes gerais da contratacao", "objeto"),
           (r"^introducao", "introducao"), (r"plano (?:de contratacoes )?anual", "alinhamento_ao_plano_anual"), (r"resultados pretendidos", "resultados"),
           (r"parcela", "parcelamento"), (r"correlatas", "contratacoes_correlatas"), (r"^providencias", "providencias"), (r"^impactos? ambientai?s?", "impactos_ambientais"),
           (r"mercado", "levantamento_de_mercado"), (r"^viabilidade|^conclusao", "viabilidade"), (r"quantidades?\b", "quantidades"),
           (r"^anexo sigiloso", "anexo_sigiloso"), (r"^(?:d?a? ?estimativas? do (?:valor|preco)|valor estimado)", "valor_estimado"), (r"adequacao orcamentaria|dotac", "orcamento"),
           (r"necessidade|justificativa|fundamentacao", "justificativa"), (r"^descricao da solucao", "solucao"), (r"^requisitos", "requisitos"), (r"^documentos de habilitacao", "documentos_de_habilitacao"),
           (r"qualificacao", "qualificacao_tecnica"), (r"^d?a? ?habilitacao", "habilitacao"), (r"selecao do fornecedor", "selecao_do_fornecedor"), (r"^recebimento", "recebimento"), (r"execucao do (?:objeto|contrato)", "execucao"),
           (r"^garantia a execucao", "garantia_da_contratacao"), (r"ata de registro", "gerenciamento_da_ata"), (r"gest(?:ao|or)\b", "gestao_e_fiscalizacao"), (r"medic(?:ao|oes)|pagamentos?$", "medicao_e_pagamento"),
           (r"^obrigacoes d[ao] contratad[ao]", "obrigacoes_da_contratada"), (r"^obrigacoes d[ao] contratante", "obrigacoes_do_contratante"), (r"obrigacoes", "obrigacoes"),
           (r"sanc(?:ao|oes)|penalidades", "sancoes"), (r"reajust", "reajuste"), (r"^d?a?s? ?alteracoes", "alteracoes"), (r"subcontratacao", "subcontratacao"), (r"proposta de preco", "proposta_de_precos"),
           (r"^normas ambientais", "normas_ambientais"), (r"^documentos tecnicos", "documentos_tecnicos"), (r"dados|sigilo", "sigilo_e_dados_pessoais"), (r"^acesso a informacao", "acesso_a_informacao"), (r"^d?a?s? ?condicoes gerais", "condicoes_gerais"),
           (r"garantias?\b", "garantia_do_objeto"), (r"extincao|rescisao", "extincao"), (r"^d?a?s? ?disposicoes", "disposicoes_finais"), (r"^especificacoes", "especificacoes"), (r"^local e condicoes", "local_e_condicoes_de_entrega"),
           (r"^cronograma", "cronograma"), (r"^prazos de execucao", "prazos_de_execucao_e_vigencia_do_contrato"), (r"^prazo", "prazo"), (r"^definicoes", "definicoes"), (r"riscos", "mapa_de_riscos"))


def chave_do_titulo(titulo: str, tipo: str) -> str:
    t = simples(titulo)
    achada = next((c for padrao, c in _CHAVES if re.search(padrao, t)), None) or re.sub(r"[^a-z0-9]+", "_", t).strip("_")[:80] or "parte"
    return "necessidade" if achada == "justificativa" and tipo == ESTUDO else achada


def _celulas(linha: str) -> list[str]:
    linha = linha.strip()
    return [c.strip() for c in (linha[1:-1] if linha.startswith("|") and linha.endswith("|") else linha).split("|")]


def _quadro(titulo: str, linhas: Sequence[str]) -> dict[str, Any]:
    """A tabela fechada: toda linha com as colunas da cabeça. Na linha curta, como "TOTAL | R$ 10,00", o que vem depois do nome é das últimas colunas. A célula a mais ganha uma coluna
    sem nome, e nada se perde."""
    lidas = [_celulas(l) for l in linhas if not _LINHA_DE_TRACO.fullmatch(l)]
    largura = max(map(len, lidas))
    cabeca, *corpo = lidas
    return {"titulo": titulo, "cabeca": cabeca + [""] * (largura - len(cabeca)), "linhas": [l[:1] + [""] * (largura - len(l)) + l[1:] for l in corpo]}


def _miolo(linhas: Sequence[str]) -> tuple[str, list[dict[str, Any]]]:
    """O texto e os quadros de uma parte. Cada item numerado e cada alínea é um parágrafo, porque o edital lê o termo por parágrafo. O quadro leva no título o item em que ele estava."""
    paragrafos: list[list[str]] = []
    quadros: list[dict[str, Any]] = []
    item, novo, n = "", True, 0
    while n < len(linhas):
        fim = n
        while fim < len(linhas) and "|" in linhas[fim]:
            fim += 1
        if fim - n >= 2 and not all(map(_LINHA_DE_TRACO.fullmatch, linhas[n:fim])):
            nome = f"do item {item}" if item else DO_COMECO.removeprefix("Quadro ")
            repetido = sum(q["titulo"].endswith(nome) for q in quadros)
            quadros.append(_quadro(f"Quadro {repetido + 1} {nome}" if repetido else f"Quadro {nome}", linhas[n:fim]))
            n, novo = fim, True
            continue
        linha = linhas[n].strip()
        numerado = _ITEM.match(linha)
        item = numerado[1] if numerado else item
        if linha:
            if novo or numerado or _ALINEA.match(linha):
                paragrafos.append([])
            paragrafos[-1].append(linha)
        novo = not linha
        n += 1
    return "\n\n".join("\n".join(p) for p in paragrafos), quadros


def _em_maiusculas(titulo: str) -> bool:
    """O título de parte. A versão com IA às vezes põe nele uma citação em minúsculas, como "(Lei nº 14.133)"."""
    letras = [c for c in titulo.partition("(")[0] if c.isalpha()]
    return bool(letras) and sum(c.isupper() for c in letras) > 0.7 * len(letras)


def em_pedacos(texto: str) -> tuple[str, list[str]]:
    """(o que vem antes da primeira parte, o texto de cada parte com o título dela), letra por letra."""
    pedacos = [""]
    for linha in re.findall(r"[^\n]*\n|[^\n]+\Z", texto.replace("\r", "")):
        m = _PARTE.match(linha.rstrip("\n"))
        if m and int(m[1]) == len(pedacos) and _em_maiusculas(m[2]):          # a lista numerada no meio do texto não abre parte
            pedacos.append("")
        pedacos[-1] += linha
    return pedacos[0], pedacos[1:]


def _partes(texto: str, tipo: str) -> list[dict[str, Any]]:
    alto, pedacos = em_pedacos(texto)
    abertura = alto.split("\n")
    achadas = [(_PARTE.match(titulo)[2], linhas) for titulo, *linhas in (p.split("\n") for p in pedacos)]          # type: ignore[index]
    if not achadas:
        raise EscritaInvalida("o documento nao tem nenhuma parte numerada")
    # o nome do documento e o da prefeitura já saem no cabeçalho do papel. O resto da abertura fica no alto da primeira parte
    dela = [l.strip() for l in abertura if l.strip() and not _JA_NO_CABECALHO.fullmatch(simples(l))]
    saem = []
    for ordem, (titulo, linhas) in enumerate(achadas, 1):
        corrido, quadros = _miolo([*dela, "", *linhas] if ordem == 1 and dela else linhas)
        corrido = corrido if corrido or quadros else "[ABERTO: o texto desta parte]"
        saem.append({"ordem": ordem, "chave": chave_do_titulo(titulo, tipo), "titulo": titulo[:300], "texto": corrido, "quadros": quadros})
    return saem


# --- o nome de cada lugar aberto ------------------------------------------------------------------------------------------------------------------------

_DE_PESSOA = re.compile(r"\b(?:nome|cargo|matricula|assinatura|assina|cpf)\b(?!.* d[aeo]s? (?!assinatura|responsave))")
_VAGO = re.compile(r"(?:dado|resposta|numero|data|qual\b.*|prazo|quantidade|valor|motivo|regra)")
_DE_CADA_LINHA = re.compile(r"(?:preco|valor|total|quantidade|custo)\b")
_QUEM_ABRE = re.compile(r"([^.:;|\n\[\]()]{3,80}):\s*$")
_ABRE_O_PARAGRAFO = re.compile(r"(?:[\d.]+\s+)?([^.:;|\n\[\]()]{3,80}):")


def _nome_do_lugar(dito: str, antes: str, titulo: str) -> str:
    """O nome que diz sozinho o que falta. "Nome, cargo e matrícula" serve ao gestor e ao fiscal, e "resposta" serve a tudo: esses ganham as palavras de antes ou o título da parte."""
    dito = " ".join(dito.split()).strip(" .")
    if re.match(r"\d|R\$", dito):
        return f"a escolha: {dito}"[:300]
    chao = simples(dito)
    if not (_DE_PESSOA.search(chao) or _VAGO.fullmatch(chao)):
        return dito[:300]
    abre = [m[1].strip() for m in (_QUEM_ABRE.search(antes), _ABRE_O_PARAGRAFO.match(antes)) if m]
    de_quem = next((a for a in abre if simples(a) not in chao), None) or titulo.capitalize()
    return f"{dito} ({de_quem})"[:300]


_POR_QUE, _RAZOES = r"\b(?:motivos?|justific\w+|razao|razoes|por ?que)\b", r"\b(?:padroniz|compatib|exclusiv)\w+"
_FABRICANTE = r"\b(?:fabricantes?|marcas?|modelos?)\b"
_MOTIVO_DO_FABRICANTE = re.compile(rf"{_POR_QUE}.*{_FABRICANTE}|{_FABRICANTE}.*{_POR_QUE}")
# "Por que o item 1 precisa ser Zebra?": o nome próprio depois de "ser" é o do fabricante, mesmo que o sistema não o conheça
_PRECISA_SER = re.compile(r"\b(?:item|itens|produtos?)\b.*\b(?:precisa|deve|t[eê]m (?:de|que)|t[eê]m)m?\b (?:\w+ )?ser (?:d[aeo]s? )?(?:marca |fabricante )?[A-Z]", re.DOTALL)


def _pergunta_do_fabricante(texto: str) -> bool:
    """A pergunta que pede o motivo de escolher o fabricante, com ou sem essas palavras: "Por que o item 1 precisa ser HP original?"."""
    chao = simples(texto)
    return re.search(_POR_QUE, chao) is not None and (_MOTIVO_DO_FABRICANTE.search(chao) is not None or _PRECISA_SER.search(texto) is not None or fabricante_no_pedido.achar(texto) is not None)


def motivos_do_fabricante(documentos: Collection[str], perguntas: Sequence[Mapping[str, Any]]) -> set[str]:
    """O que a versão escreveu em cada lugar que pede o motivo do fabricante. A versão com IA dá ao lugar o nome que quiser, como "por que precisa ser HP". O que ele pede está no nome, na frase logo
    antes dele ou na pergunta dele. Sem reconhecer o lugar, o documento seria enviado com o motivo em aberto."""
    delas = {p["numero"] for p in perguntas if _pergunta_do_fabricante(p["texto"])}
    saem, das_perguntas = set(), {n: [] for n in delas}          # type: ignore[var-annotated]
    for texto in documentos:
        for m in _LUGAR.finditer(texto):
            dito, antes = simples(m[2] or ""), simples(re.split(r"\n|(?<=[^\d])\. ", texto[max(0, m.start() - 400):m.start()])[-1])
            pede_motivo = re.search(f"{_POR_QUE}|{_RAZOES}", dito) is not None
            if dito and (pede_motivo or _VAGO.fullmatch(dito)) and re.search(rf"(?:{_MOTIVO_DO_FABRICANTE.pattern})[^.]{{0,80}}$" if not pede_motivo else _FABRICANTE, antes):
                saem.add(dito)
            if dito and m[1] and int(m[1]) in delas:
                das_perguntas[int(m[1])].append((pede_motivo, dito))
    for ditos in das_perguntas.values():          # a pergunta pode ter mais de um lugar: valem os que pedem motivo e, sem nenhum, todos
        saem |= {d for pede, d in ditos if pede} or {d for _, d in ditos}
    return saem


class _Leitor:
    """Passa por um documento e troca as marcas da versão pelo formato do sistema, anotando o número da pergunta de cada lugar. `do_fabricante` é o que motivos_do_fabricante achou."""

    def __init__(self, do_fabricante: Collection[str] = ()) -> None:
        self.do_fabricante = do_fabricante
        self.lugares: dict[int, dict[str, bool]] = {}          # {número da pergunta: {nome do lugar: o texto da opção cabe ali inteiro}}
        self.ditos: dict[int, dict[str, list[str]]] = {}       # {número da pergunta: {o que a versão escreveu no lugar: os nomes que ele ganhou}}
        self.citada: dict[int, list[int]] = {}                 # {número da pergunta: as partes em que ela aparece}
        self.sugestoes: list[dict[str, Any]] = []

    def _anota(self, numero: str | None, ordem: int) -> None:
        if numero and ordem not in self.citada.setdefault(int(numero), []):
            self.citada[int(numero)].append(ordem)

    def texto(self, bruto: str, parte: Mapping[str, Any], linha: str = "", repetidos: Collection[str] = ()) -> str:
        """Um parágrafo ou uma célula. `linha` é o nome da linha do quadro, quando a coluna tem um valor em cada uma. `repetidos` são as marcas que a coluna repete em mais de uma linha:
        o nome do gestor e o do fiscal são dois dados, mesmo quando a versão escreve só "nome" nos dois."""
        ordem = parte["ordem"]

        def lugar(m: re.Match) -> str:
            antes = bruto[:m.start()].rpartition("\n")[2]
            nome = _nome_do_lugar(m[2] or m[3] or "dado", antes, parte["titulo"])
            if m[2] and simples(m[2]) in self.do_fabricante and not e_do_fabricante(nome):
                nome = f"motivo do fabricante ({nome})"[:300]
            if linha and (_DE_CADA_LINHA.match(simples(nome)) or m[0] in repetidos) and simples(linha) not in simples(nome):
                nome = f"{nome}, {linha}"[:300]
            self._anota(m[1], ordem)
            if m[1]:
                sozinho = (not antes.strip() or antes.rstrip().endswith(":")) and re.match(r"\s*(?:[.;]|$)", bruto[m.end():]) is not None
                dela = self.lugares.setdefault(int(m[1]), {})
                dela[nome] = dela.get(nome, True) and sozinho
                nomes = self.ditos.setdefault(int(m[1]), {}).setdefault(simples(m[2] or m[3] or ""), [])
                nomes += [nome] if nome not in nomes else []
            return f"[FALTA: {nome}]"

        def referencia(m: re.Match) -> str:
            self._anota(next(g for g in m.groups() if g), ordem)
            return ""
        lido = _REFERENCIA.sub(referencia, _LUGAR.sub(lugar, bruto))
        limpo, onde, marcas = "", 0, []
        for m in SUGESTAO.finditer(lido):
            limpo += lido[onde:m.start()]
            onde = m.end()
            marcas.append((len(limpo), " ".join(m[1].split())))
        limpo += lido[onde:]
        self.sugestoes += [{"ordem": ordem, **_a_frase(limpo, lugar, marcas[n - 1][0] if n else 0), "origem": origem} for n, (lugar, origem) in enumerate(marcas)]
        return limpo

    def parte(self, p: Mapping[str, Any]) -> dict[str, Any]:
        quadros = []
        for q in p["quadros"]:
            # a coluna com o lugar aberto em duas linhas ou mais tem um valor em cada uma, como o preço de cada item
            marcas = [[{m[0] for m in _LUGAR.finditer(l[c])} for l in q["linhas"] if _nome_da_linha(l)] for c in range(len(q["cabeca"]))]
            em_cada = [sum(map(bool, da_coluna)) > 1 for da_coluna in marcas]
            repetidos = [{m for n, dela in enumerate(da_coluna) for m in dela if any(m in outra for outra in da_coluna[n + 1:])} for da_coluna in marcas]
            quadros.append({**q, "linhas": [[self.texto(c, p, _nome_da_linha(l) if em_cada[k] else "", repetidos[k]) for k, c in enumerate(l)] for l in q["linhas"]]})
        return {**p, "texto": "\n\n".join(self.texto(t, p) for t in p["texto"].split("\n\n")), "quadros": quadros}


def _nome_da_linha(linha: Sequence[str]) -> str:
    if simples(linha[0]).startswith("total"):          # o total não é mais um item: o que falta nele já tem nome próprio
        return ""
    # a primeira célula também pode ser um lugar aberto, e o nome dela não leva a marca
    return f"item {linha[0]}" if re.fullmatch(r"\d{1,3}", linha[0]) else re.sub(r"[\[\]]", "", _LUGAR.sub(lambda m: m[2] or "", linha[0])).strip()


# um valor com a unidade, e com o extenso quando ele vem. "Das 8 às 17 horas" é horário, e não prazo
_VALOR = re.compile(r"R\$ ?\d[\d.]*(?:,\d+)?(?:\s*\([^)\d]{2,120}\))?|(?<![àa]s )(?<![\d.,])\d[\d.]*(?:,\d+)?(?:\s*\([^)]{2,60}\))?\s*(?:%(?:\s*\([^)\d]{2,60}\))?|(?:por cento|dias?|horas?|minutos?|m[eê]s(?:es)?|anos?|semanas?|parcelas?|vezes)\b(?:\s+(?:[uú]teis|corridos))?)", re.IGNORECASE)


def _a_frase(texto: str, lugar: int, desde: int) -> dict[str, str]:
    """A frase em que a sugestão estava, e o valor dela. Quando a frase não traz um valor só, o que se troca é a frase inteira."""
    linha = texto[:lugar].rfind("\n") + 1
    linha += len(m[0]) if (m := _ALINEA.match(texto[linha:lugar])) else 0
    fim = texto.find("\n", lugar)
    corrido, onde = texto[linha:fim if fim >= 0 else len(texto)], 0
    trecho = corrido.strip()
    for f in frases(corrido):
        comeco = corrido.index(f, onde)
        onde = comeco + len(f)
        if comeco < lugar - linha <= onde:
            trecho = f
            break
    inicio = texto.index(trecho, linha)
    ditos = [m[0].strip() for m in _VALOR.finditer(texto[max(inicio, desde):lugar])]
    return {"trecho": trecho, "valor": ditos[0] if len(ditos) == 1 and trecho.count(ditos[0]) == 1 else trecho}


# --- a lista do que conferir ----------------------------------------------------------------------------------------------------------------------------

_PERGUNTA = re.compile(r"\s*(\d{1,2})[.)]\s+(?:\[([^\]]+)\]\s*)?(\S.*)")
_ONDE = re.compile(r"\s*\(Onde: [^()]*\)\s*$")
_ESCREVE = re.compile(r"_{2,}|\b(?:outr[oa]s?|inform\w+|qual|quais|dizendo|enviar|a juntar|anexar|as duas|os dois)\b", re.IGNORECASE)
_SO_VALOR = re.compile(rf"(?:{_VALOR.pattern}|\d[\d.]*(?:,\d+)?)", re.IGNORECASE)
# a opção que responde "sim" ou "não" só cabe no lugar que pergunta isso. "Fonte do recurso: sim" não diz nada
_SIM_OU_NAO, _PEDE_SIM_OU_NAO = re.compile(r"(?:sim|n[ãa]o)\b", re.IGNORECASE), re.compile(r"(?:se|ha|uso|aprovacao|exigencia)\b")
_MANDA = re.compile(r"(?:usar|manter|mantid[oa]|trocar)\b", re.IGNORECASE)
# o que a versão já diz que entra: "(a) 135 caixas por mês {quantidade total = 1.620 caixas}"
_JA_DIZ = re.compile(r"\s*\{([^{}=]+)=([^{}]+)\}")
# o comentário de um valor, que explica de onde ele vem e não entra no documento
_COMENTARIO = re.compile(r",\s*(?:o (?:prazo )?mais comum|como n[ao]|m[eé]dia d|segundo|edital|estudo|portal|termo|dfd|tabela)\b.*$", re.IGNORECASE)


def _separa_as_opcoes(texto: str) -> tuple[str, list[str]]:
    """(a pergunta, as opções). Uma versão escreve "( ) Sim ( ) Não", e a outra "(a) sim (b) não"."""
    if "( )" in texto:
        pergunta, *ditas = re.split(r"\s*\( \)\s*", texto)
        return pergunta, [d.strip() for d in ditas]
    marcas = []
    for m in re.finditer(r"\(([a-h])\)\s+", texto):
        if m[1] == "abcdefgh"[len(marcas):len(marcas) + 1]:
            marcas.append(m)
    if len(marcas) < 2:
        if m := re.search(r"[:,]?\s*\(?\bsim ou não\)?\s*[?.]?\s*$", texto, re.IGNORECASE):
            return texto[:m.start()].rstrip("?") + "?", ["Sim", "Não"]
        return texto, []
    pergunta = texto[:marcas[0].start()].strip()
    ditas = [texto[m.end():(marcas[n + 1].start() if n + 1 < len(marcas) else len(texto))] for n, m in enumerate(marcas)]
    # o que vem depois da última opção é da pergunta: "(c) outro? Se a quantidade mudar, o total será recalculado."
    ultima = next(iter(frases(re.sub(r"\?\s+", ".\n", ditas[-1]))), ditas[-1])
    if resto := ditas[-1][len(ultima):].strip(" ?."):
        pergunta, ditas[-1] = f"{re.sub(r':$', '?', pergunta)} {resto}.", ultima
    return pergunta, [re.sub(r"(?:\s*[,;])?(?:\s+ou)?\s*$", "", d.strip()).strip().rstrip("?.") for d in ditas]


def _opcao(dita: str, lugares: Mapping[str, bool], ditos: Mapping[str, Sequence[str]]) -> dict[str, Any]:
    """O que a opção põe em cada lugar. Vale o que a versão disse entre chaves. Sem isso, só entra o que cabe com certeza: um valor sozinho, ou a frase da opção no lugar que é a resposta
    inteira. `ditos` são os nomes de cada lugar pelo que a versão escreveu."""
    rotulo = _JA_DIZ.sub("", dita).strip()
    entra: dict[str, str] = {}
    for m in _JA_DIZ.finditer(dita):
        nomes = [m[1].strip()] if m[1].strip() in lugares else ditos.get(simples(m[1]), [])
        if len(nomes) == 1:          # "preço unitário" que virou um por item não diz de qual item é
            entra[nomes[0]] = m[2].strip()
    if not entra and len(lugares) == 1 and not _ESCREVE.search(rotulo):
        nome, sozinho = next(iter(lugares.items()))
        valor = _COMENTARIO.sub("", rotulo).strip()
        if _SO_VALOR.fullmatch(valor):
            entra = {nome: valor}
        elif sozinho and not _SO_VALOR.match(rotulo) and not _MANDA.match(rotulo) and (not _SIM_OU_NAO.match(rotulo) or _PEDE_SIM_OU_NAO.match(simples(nome))):
            entra = {nome: valor}
    return {"rotulo": rotulo, "entra": entra, "pede": [l for l in lugares if l not in entra]}


def id_da_pergunta(texto: str) -> str:
    """A mesma pergunta tem o mesmo id nos dois documentos e em toda reescrita."""
    return "p-" + hashlib.md5(simples(texto).encode(), usedforsecurity=False).hexdigest()[:10]


def perguntas_da_lista(lista: str) -> list[dict[str, Any]]:
    """As perguntas da lista do que conferir, cada uma com o número, o assunto e as opções como foram escritas, em `ditas`."""
    saem = []
    for linha in lista.split("\n"):
        if m := _PERGUNTA.fullmatch(linha):
            texto, ditas = _separa_as_opcoes(_ONDE.sub("", m[3]).strip())
            saem.append({"id": id_da_pergunta(texto), "numero": int(m[1]), "assunto": (m[2] or "").strip(), "texto": texto, "ditas": ditas})
    return saem


def converter(documentos: Mapping[str, str], lista: str, *, ja_feitas: Sequence[Mapping[str, Any]] = ()) -> dict[str, Escrita]:
    """{tipo: escrita}, com os documentos que vieram. `lista` é a do que conferir, da compra inteira. `ja_feitas` são as perguntas que outro documento da compra já fez. A pergunta que não
    aparece em nenhum dos documentos fica no primeiro deles."""
    tipos = [t for t in NA_ORDEM if documentos.get(t)]
    if not tipos or set(documentos) - set(NA_ORDEM):
        raise EscritaInvalida(f"os documentos tem de ser destes: {list(NA_ORDEM)}")
    lidos: dict[str, tuple[_Leitor, list[dict[str, Any]]]] = {}
    feitas, todas, saem = {p["id"] for p in ja_feitas}, perguntas_da_lista(lista.replace(NAO_SEPARA, "")), {}
    do_fabricante = motivos_do_fabricante([documentos[t] for t in tipos], todas)
    for t in tipos:
        leitor = _Leitor(do_fabricante)
        lidos[t] = leitor, [leitor.parte(p) for p in _partes(documentos[t].replace(NAO_SEPARA, ""), t)]
    sem_lugar = {p["numero"] for p in todas if not any(p["numero"] in lidos[t][0].citada for t in tipos)}
    for t in tipos:
        leitor, partes = lidos[t]
        perguntas = []
        for p in todas:
            if p["numero"] not in leitor.citada and (p["numero"] not in sem_lugar or t != tipos[0] or p["id"] in feitas):
                continue
            lugares = leitor.lugares.get(p["numero"], {})
            perguntas.append({**{k: p[k] for k in ("id", "numero", "assunto", "texto")}, "ja_feita": p["id"] in feitas, "lugares": list(lugares), "partes": leitor.citada.get(p["numero"], []),
                              "opcoes": [_opcao(d, lugares, leitor.ditos.get(p["numero"], {})) for d in p["ditas"]]})
        feitas |= {p["id"] for p in perguntas}
        saem[t] = {"partes": partes, "perguntas": perguntas, "sugestoes": leitor.sugestoes}
        conferir(saem[t])
    return saem


# --- a mesma pergunta, escrita com outras palavras ------------------------------------------------------------------------------------------------------

_DO_ITEM = re.compile(r"\bite(?:m|ns) (\d+(?:(?:, | e |,)\d+)*)")


def _raizes(texto: str) -> set[str]:
    return {p[:5] for p in re.findall(r"[a-z]{4,}|\d+", simples(texto))}


def parecidos(um: str, outro: str, minimo: float) -> bool:
    """As duas frases usam quase as mesmas palavras, e falam dos mesmos itens."""
    a, b = _raizes(um), _raizes(outro)
    juntas = a.intersection(b)
    return len(juntas) >= 3 and len(juntas) >= minimo * len(a.union(b)) and _DO_ITEM.findall(simples(um)) == _DO_ITEM.findall(simples(outro))


def mesma_pergunta(nova: Mapping[str, Any], velha: Mapping[str, Any]) -> bool:
    """A versão com IA escreve a mesma pergunta com outras palavras a cada vez. É a mesma quando o texto de antes está inteiro no começo, quando um lugar dela tem o mesmo nome, quando as palavras são
    quase todas iguais, ou quando as duas pedem o motivo do fabricante dos mesmos itens. Na dúvida ela é outra: um campo a mais é melhor que a resposta no lugar errado."""
    das_duas = [{n for l in p["lugares"] if len(n := simples(l)) >= 8 and not _VAGO.fullmatch(n)} for p in (nova, velha)]
    return simples(nova["texto"]).startswith(simples(velha["texto"]).rstrip("?. ")) or not das_duas[0].isdisjoint(das_duas[1]) or parecidos(nova["texto"], velha["texto"], 0.75) or (
        all(_pergunta_do_fabricante(p["texto"]) for p in (nova, velha)) and _DO_ITEM.findall(simples(nova["texto"])) == _DO_ITEM.findall(simples(velha["texto"])))


# --- o que o resto do sistema usa -----------------------------------------------------------------------------------------------------------------------

def escritos(parte: Mapping[str, Any]) -> list[str]:
    return [parte.get("texto") or "", *(str(c) for q in parte.get("quadros") or [] for l in q["linhas"] for c in l)]


def lugares(partes: Sequence[Mapping[str, Any]]) -> dict[str, list[int]]:
    """{nome do lugar aberto: as partes em que ele está}, na ordem do documento."""
    saem: dict[str, list[int]] = {}
    for p in partes:
        for nome in dict.fromkeys(m[7:-1].strip() for t in escritos(p) for m in FALTA.findall(t)):
            saem.setdefault(nome, []).append(p["ordem"])
    return saem


def conferir(escrita: Escrita) -> None:
    """Levanta EscritaInvalida quando o formato não fecha. Quem entrega a escrita pronta, sem o conversor, passa por aqui também."""
    partes, erros = escrita["partes"], []
    if not partes or [p["ordem"] for p in partes] != list(range(1, len(partes) + 1)):
        erros.append("a ordem das partes nao e 1, 2, 3")
    por_ordem, abertos = {p["ordem"]: "\n".join(escritos(p)) for p in partes}, lugares(partes)
    erros += [f"a parte {n} ainda traz marca de quem escreveu" for n, t in por_ordem.items() if _SOBROU.search(t)]
    erros += [f"um quadro da parte {p['ordem']} nao fecha" for p in partes for q in p["quadros"] if any(len(l) != len(q["cabeca"]) for l in q["linhas"])]
    erros += [f"a sugestao da parte {s['ordem']} nao esta no texto" for s in escrita["sugestoes"]
              if s["trecho"] not in por_ordem.get(s["ordem"], "") or not s["valor"] or s["valor"] not in s["trecho"] or not s["origem"]]
    for p in escrita["perguntas"]:
        if not set(p["lugares"]) <= set(abertos):
            erros.append(f"a pergunta {p['numero']} aponta para um lugar que nao existe")
        if any(sorted([*o["entra"], *o["pede"]]) != sorted(p["lugares"]) for o in p["opcoes"]):
            erros.append(f"uma opcao da pergunta {p['numero']} esquece um lugar")
    if erros:
        raise EscritaInvalida("; ".join(erros[:5]))


def e_do_gestor(nome: str) -> bool:
    """O lugar do gestor do contrato. Ele é campo fixo da tela, e não conta como pergunta nem como dado que falta (decisão do Ramon, 31/12/2026)."""
    return re.search(r"\bgestora?\b", simples(nome)) is not None and re.search(r"\b(?:nome|cargo|matricula|quem)\b|^(?:o )?gestora?(?: do contrato)?$", simples(nome)) is not None and "fiscal" not in simples(nome)


def e_do_fabricante(nome: str) -> bool:
    """O motivo de escolher o fabricante. Sem ele escrito, o documento não é enviado (decisão do Ramon, 31/12/2026)."""
    return _MOTIVO_DO_FABRICANTE.search(simples(nome)) is not None


def sem_o_motivo_do_fabricante(partes: Sequence[Mapping[str, Any]]) -> list[int]:
    """As partes em que o motivo do fabricante ainda está aberto. Cada item tem o lugar dele, e um só aberto já conta."""
    return sorted({n for nome, ordens in lugares(partes).items() if e_do_fabricante(nome) for n in ordens})


def falta_o_motivo(partes: Sequence[int]) -> str:
    onde = f"na parte {partes[0]}" if len(partes) == 1 else "nas partes " + ", ".join(map(str, partes[:-1])) + f" e {partes[-1]}"
    return f"falta escrever {onde} o motivo de escolher o fabricante. Ele vale para cada item que indica um, e o documento segue quando estiver escrito"


def _sem_o_gestor(p: Mapping[str, Any]) -> dict[str, Any]:
    fica = [l for l in p["lugares"] if not e_do_gestor(l)]
    return {**p, "lugares": fica, "opcoes": [{**o, "entra": {k: v for k, v in o["entra"].items() if k in fica}, "pede": [l for l in o["pede"] if l in fica]} for o in p["opcoes"]]}


def no_limite(escrita: Escrita, *, ja_na_compra: int = 0, teto: tuple[int, int] | None = None, respondidas: Collection[str] = ()) -> Escrita:
    """Só as primeiras perguntas, até o limite do documento e o da compra. `ja_na_compra` é quantas os outros documentos dela fizeram, mais as que já foram respondidas
    em qualquer versão. `respondidas` são os ids destas, e por isso elas não contam de novo. A que sai deixa o lugar aberto, sem pergunta.
    O gestor não é pergunta: o lugar dele sai das que o pedem, e a que só pedia ele não fica."""
    por_documento, por_compra = teto or limites()
    cabem, ficam = max(0, min(por_documento, por_compra - ja_na_compra)), []
    for p in [s for p in escrita["perguntas"] if (s := _sem_o_gestor(p))["lugares"] or not p["lugares"]]:
        livre = p["ja_feita"] or p["id"] in respondidas
        cabem -= not livre
        if livre or cabem >= 0:
            ficam.append(p)
    return {**escrita, "perguntas": ficam}


def _troca(texto: str, valores: Mapping[str, str]) -> str:
    return FALTA.sub(lambda m: valores.get(m[0][7:-1].strip()) or m[0], texto)


def preencher(parte: Mapping[str, Any], valores: Mapping[str, str]) -> dict[str, Any]:
    """A parte com o valor em cada lugar aberto de nome igual, no texto e nas células. O que não tem valor continua aberto."""
    return {**parte, "texto": _troca(parte.get("texto") or "", valores),
            "quadros": [{**q, "linhas": [[_troca(c, valores) if isinstance(c, str) else c for c in l] for l in q["linhas"]]} for q in parte.get("quadros") or []]}


def id_do_lugar(nome: str) -> str:
    """O id da resposta de um lugar aberto que nenhuma pergunta preenche."""
    return "l-" + hashlib.md5(nome.encode(), usedforsecurity=False).hexdigest()[:10]


def id_da_sugestao(s: Mapping[str, Any]) -> str:
    """A mesma frase com o mesmo valor tem o mesmo id em toda reescrita. A sugestão que já passou por com_respostas leva o id com ela, porque a frase muda."""
    return s.get("id") or "s-" + hashlib.md5(f"{simples(s['trecho'])}|{s['valor']}".encode(), usedforsecurity=False).hexdigest()[:10]


def marca_da_opcao(rotulo: str) -> str:
    return hashlib.md5(simples(rotulo).encode(), usedforsecurity=False).hexdigest()[:8]


def opcao_da(pergunta: Mapping[str, Any], n: Any, lida: str = "") -> int | None:
    """O número que a opção escolhida tem na pergunta de agora. `lida` é a marca do texto que a pessoa leu: escrita de novo, a pergunta pode trazer as opções noutra ordem, e o número sozinho poria
    outro valor no papel. None quando ela não escolheu nenhuma, ou quando a que ela leu saiu."""
    marcas = [marca_da_opcao(o["rotulo"]) for o in pergunta["opcoes"]]
    if not isinstance(n, int):
        return None
    return n if 0 <= n < len(marcas) and lida in ("", marcas[n]) else marcas.index(lida) if lida in marcas else None


def opcao_da_resposta(pergunta: Mapping[str, Any], r: Mapping[str, Any]) -> int | None:
    return opcao_da(pergunta, r.get("opcao"), marca_da_opcao(r["rotulo"]) if r.get("rotulo") else "")


_NUMERO = re.compile(r"(?:R\$ ?)?(\d{1,3}(?:\.\d{3})+|\d+)(,\d+)?(?: ?(mil|milh[ãa]o|milh[õo]es)\b)?((?:(?<=\w) [^\d\[]*)?)", re.IGNORECASE)
_EXTENSO, _VEZES = re.compile(r"\([^()\d\[]*\)"), {"mil": 1_000, "milhao": 1_000_000, "milhoes": 1_000_000}
# a palavra depois do número que muda a conta: "2 dúzias", "3 e meia", "50 centavos", "10 caixas com doze", "R$ 200 por mês". O sistema não adivinha, e a pessoa escreve o total
_MUDA_A_CONTA = re.compile(r"\b(?:duzias?|dezenas?|centenas?|centos?|cem|milhar(?:es)?|milheiros?|grosas?|mil|mi|k|bi|milh(?:ao|oes)|bilh(?:ao|oes)|centavos?|meia|meio|metade|e|ou|ate|%|"
                           r"dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|catorze|quatorze|quinze|vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|\w+centos|"
                           r"(?:por|ao|a cada|cada|no) (?:hora|dia|semana|quinzena|mes|bimestre|trimestre|semestre|ano)|mensal|mensais|anual|anuais)(?!\w)|%")
_MILHAR_OU_DECIMAL = re.compile(r"(?:^|\s)[1-9]\d{0,2},\d{3}(?!\d)")          # "1,200" é mil e duzentos ou 1 vírgula 2. Na quantidade, a página pede o total
_POR_ALGUEM = re.compile(r"\b(?:por|cada|ao|aos)\b")          # "10 por escola" não diz a quantidade
_QUANTIDADE, _DE_UM = re.compile(r"quantidade(?! por\b)(?! de precos).*"), re.compile(r"(?:valor|preco) (?:unitario|de um|por (?:unidade|litro|quilo|hora|metro))(?: r)?")
_DO_TOTAL, _DO_TEMPO = re.compile(r"(?:valor )?total(?: do item| geral)?(?: r)?"), re.compile(r"\b(?:mes|meses|mensal|parcelas?|vezes|diarias?)\b")


def numero(texto: str) -> Decimal | None:
    """O número de uma célula, como "R$ 1.234,50", "48 vasos", "3 mil" ou "20 (vinte) caixas". Duas quantidades na mesma célula não são um número, nem a que vem com uma palavra que muda a conta."""
    m = _NUMERO.fullmatch(" ".join(_EXTENSO.sub(" ", texto).split()))
    if not m or _MUDA_A_CONTA.search(simples(m[4])) or (m[3] and "." in m[1]):
        return None
    return Decimal(m[1].replace(".", "") + (m[2] or "").replace(",", ".")) * (_VEZES[simples(m[3])] if m[3] else 1)


def em_reais(valor: Decimal) -> str:
    return "R$ " + f"{valor.quantize(Decimal('0.01'), ROUND_HALF_UP):,.2f}".translate(str.maketrans(",.", ".,"))


def _so_lugar(celula: str) -> str:
    """O nome do lugar que é a célula inteira, ou vazio."""
    m = FALTA.fullmatch(celula.strip())
    return m[0][7:-1].strip() if m else ""


def _colunas_da_conta(cabeca: Sequence[str]) -> tuple[int | None, int | None, int] | None:
    """(a coluna da quantidade, a do valor de um, a do total). Só a tabela em que cada nome aparece uma vez e nada fala de meses, porque ali a conta é outra."""
    nomes = [re.sub(r"[^a-z ]+", " ", simples(c)).strip() for c in cabeca]
    nomes = [" ".join(n.split()) for n in nomes]
    quais = [[n for n, c in enumerate(nomes) if padrao.fullmatch(c)] for padrao in (_QUANTIDADE, _DE_UM, _DO_TOTAL)]
    if len(quais[2]) != 1 or any(_DO_TEMPO.search(c) for c in nomes if not _QUANTIDADE.fullmatch(c)):
        return None
    return (quais[0][0], quais[1][0], quais[2][0]) if len(quais[0]) == len(quais[1]) == 1 else (None, None, quais[2][0])


def _do_quadro(q: Mapping[str, Any]) -> list[tuple[str, bool, Decimal | None]]:
    """[(o lugar do total, se ele só espera a pessoa escrever a quantidade ou o preço, o total quando os dois já têm número)] de uma tabela."""
    if not (quais := _colunas_da_conta(q["cabeca"])):
        return []
    quantidade, de_um, total = quais

    def linha(lugar: str, celulas: Sequence[str], numeros: Sequence[Decimal | None], conta: Callable[[Sequence[Any]], Any]) -> tuple[str, bool, Decimal | None]:
        tem = bool(celulas) and None not in numeros
        return _so_lugar(lugar), not tem and all(n is not None or bool(_so_lugar(c)) for c, n in zip(celulas, numeros, strict=True)), conta(numeros) if tem else None
    itens, saem = [l for l in q["linhas"] if not simples(l[0]).startswith("total")], []
    for l in itens if quantidade is not None and de_um is not None else ():
        quantos = None if _POR_ALGUEM.search(simples(l[quantidade])) or _MILHAR_OU_DECIMAL.search(l[quantidade]) else numero(l[quantidade])
        saem.append(linha(l[total], [l[quantidade], l[de_um]], [quantos, numero(l[de_um])], lambda n: n[0] * n[1]))
    saem += [linha(l[total], [i[total] for i in itens], [numero(i[total]) for i in itens], sum) for l in q["linhas"] if simples(l[0]).startswith("total")]
    return [s for s in saem if s[0]]


def da_conta(partes: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """{nome do lugar: o total} dos totais que ainda estão abertos e cujos números já existem."""
    saem: dict[str, set[str]] = {}
    for p in partes:
        for q in p.get("quadros") or []:
            for nome, _, valor in _do_quadro(q):
                if valor is not None:
                    saem.setdefault(nome, set()).add(em_reais(valor))
    return {nome: next(iter(ditos)) for nome, ditos in saem.items() if len(ditos) == 1}          # duas contas diferentes para o mesmo nome: a pessoa escreve


def esperam_a_conta(partes: Sequence[Mapping[str, Any]]) -> set[str]:
    """Os totais abertos que o sistema calcula sozinho assim que a pessoa escrever a quantidade ou o preço deles. A página não os pede."""
    return {nome for p in partes for q in p.get("quadros") or [] for nome, espera, _ in _do_quadro(q) if espera}


def valores_das_respostas(escrita: Escrita, respostas: Mapping[str, Mapping[str, Any]]) -> dict[str, str]:
    """{nome do lugar: texto} de tudo o que as pessoas responderam, com o que a opção escolhida põe."""
    valores = {nome: v for r in respostas.values() for nome, v in (r.get("valores") or {}).items() if v}
    for p in escrita["perguntas"]:
        r = respostas.get(p["id"])
        if not r:
            continue
        if (n := opcao_da_resposta(p, r)) is not None:          # o outro documento pode dar outro nome ao lugar da mesma pergunta
            valores = {**p["opcoes"][n]["entra"], **valores}
        if len(ditos := [v for v in (r.get("valores") or {}).values() if v]) == 1 == len(p["lugares"]):
            valores.setdefault(p["lugares"][0], ditos[0])
    return valores


def _na_parte(parte: Mapping[str, Any], de: str, para: str) -> dict[str, Any] | None:
    """A parte com a frase trocada uma vez, no texto ou na célula em que ela está. None quando ela não está ali."""
    if de in (texto := parte.get("texto") or ""):
        return {**parte, "texto": texto.replace(de, para, 1)}
    for i, q in enumerate(parte.get("quadros") or []):
        for j, l in enumerate(q["linhas"]):
            for c, celula in enumerate(l):
                if isinstance(celula, str) and de in celula:
                    linhas = [*q["linhas"][:j], [*l[:c], celula.replace(de, para, 1), *l[c + 1:]], *q["linhas"][j + 1:]]
                    return {**parte, "quadros": [*parte["quadros"][:i], {**q, "linhas": linhas}, *parte["quadros"][i + 1:]]}
    return None


def montar(escrita: Escrita, respostas: Mapping[str, Mapping[str, Any]], valores: Mapping[str, str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(as partes, as sugestões) com estes valores nos lugares abertos e com o que a pessoa mudou nas sugestões."""
    partes, sugestoes = {p["ordem"]: dict(p) for p in escrita["partes"]}, []
    for s in escrita["sugestoes"]:
        trecho, valor, r = s["trecho"], s["valor"], respostas.get(id_da_sugestao(s))
        agora = (r.get("sugestao") or {}).get("agora") if r else None
        if agora and agora != valor and s["ordem"] in partes:
            novo = trecho.replace(valor, agora, 1)
            # a parte que a pessoa corrigiu pode já trazer a frase preenchida
            nova = _na_parte(partes[s["ordem"]], trecho, novo) or _na_parte(partes[s["ordem"]], _troca(trecho, valores), _troca(novo, valores))
            if nova:
                partes[s["ordem"]], trecho, valor = nova, novo, agora
        sugestoes.append({**s, "trecho": _troca(trecho, valores), "valor": _troca(valor, valores), **({"id": id_da_sugestao(s)} if r else {})})
    return [preencher(p, valores) for p in partes.values()], sugestoes


def com_a_conta(escrita: Escrita, respostas: Mapping[str, Mapping[str, Any]]) -> dict[str, str]:
    """As respostas, com os totais que saem delas. O total de um item entra na soma da tabela, e por isso a conta roda até não sair nada novo."""
    valores = valores_das_respostas(escrita, respostas)
    while novos := {k: v for k, v in da_conta(montar(escrita, respostas, valores)[0]).items() if k not in valores}:
        valores.update(novos)
    return valores


def com_respostas(escrita: Escrita, respostas: Mapping[str, Mapping[str, Any]]) -> Escrita:
    """A escrita nova com o que as pessoas já responderam: o valor entra em todo lugar do mesmo nome, o total que dependia dele é calculado, e a pergunta respondida não volta. A que ainda
    tem lugar aberto fica. `sem` é a escrita que entrou, sem as respostas, e `com` são elas: na_ficha guarda os dois, para a resposta ainda poder mudar."""
    partes, sugestoes = montar(escrita, respostas, com_a_conta(escrita, respostas))
    abertos, ficam = lugares(partes), []
    for p in escrita["perguntas"]:
        faltam = [l for l in p["lugares"] if l in abertos]
        if faltam or (not p["lugares"] and p["id"] not in respostas):
            ficam.append({**p, "lugares": faltam, "opcoes": [{**o, "entra": {k: v for k, v in o["entra"].items() if k in faltam}, "pede": [l for l in o["pede"] if l in faltam]} for o in p["opcoes"]]})
    return {"partes": partes, "perguntas": ficam, "sugestoes": sugestoes, "sem": escrita, "com": respostas}


def _marca(dado: Any) -> str:
    return hashlib.sha256(json.dumps(dado, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:20]


def _molde(quadros: Sequence[Mapping[str, Any]]) -> str:
    """A marca das tabelas sem o que está nas linhas: o título, a cabeça e quantas linhas são."""
    return _marca([[q["titulo"], q["cabeca"], len(q["linhas"])] for q in quadros])


def sem_as_respostas(de: Sequence[Mapping[str, Any]], montadas: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """{ordem: {texto, montado, molde, celulas}} das partes em que entrou alguma resposta. O texto e as tabelas são guardados em separado, porque a pessoa corrige o texto à mão e a tabela só muda pelo
    campo dela: `texto` é o de antes das respostas e `montado` a marca do que ficou com elas, e `celulas` é {"tabela.linha.coluna": [como era, como ficou]}."""
    saem: dict[str, dict[str, Any]] = {}
    for p, m in zip(de, montadas, strict=True):
        dela: dict[str, Any] = {}
        if (era := (p.get("texto") or "").strip()) != (ficou := (m.get("texto") or "").strip()):
            dela = {"texto": era, "montado": _marca(ficou)}
        celulas = {f"{i}.{j}.{c}": [antes, agora] for i, (q, n) in enumerate(zip(p.get("quadros") or [], m.get("quadros") or [], strict=True))
                   for j, (l, k) in enumerate(zip(q["linhas"], n["linhas"], strict=True)) for c, (antes, agora) in enumerate(zip(l, k, strict=True)) if antes != agora}
        if celulas:
            dela |= {"molde": _molde(p["quadros"]), "celulas": celulas}
        if dela:
            saem[str(p["ordem"])] = dela
    return saem


def sem_resposta(parte: Mapping[str, Any], sem: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """A parte gravada, como ela é sem as respostas. O texto que a pessoa corrigiu passa a ser o texto sem respostas, e as tabelas da mesma parte continuam com o campo de cada lugar. A célula que
    alguém trocou por outro caminho fica como está, e só ela."""
    dela, parte = sem.get(str(parte["ordem"])) or {}, dict(parte)
    if "montado" in dela and dela["montado"] == _marca((parte.get("texto") or "").strip()):
        parte["texto"] = dela["texto"]
    if dela.get("celulas") and dela["molde"] == _molde(quadros := parte.get("quadros") or []):
        def era(onde: str, celula: Any) -> Any:
            antes, ficou = dela["celulas"].get(onde) or (celula, celula)
            return antes if ficou == celula else celula
        parte["quadros"] = [{**q, "linhas": [[era(f"{i}.{j}.{c}", celula) for c, celula in enumerate(l)] for j, l in enumerate(q["linhas"])]} for i, q in enumerate(quadros)]
    return parte


def lista_das_partes(escrita: Escrita) -> list[dict[str, Any]]:
    """O campo `partes` de documento.partes."""
    return [{k: p[k] for k in ("ordem", "chave", "titulo")} for p in escrita["partes"]]


def partes_prontas(escrita: Escrita) -> list[dict[str, Any]]:
    """Os campos de documento.gravar_parte, um por parte."""
    return [{"ordem": p["ordem"], "estado": "pronta", "texto": p["texto"], "quadros": p["quadros"], "avisos": [], "exigencias": []} for p in escrita["partes"]]


def na_ficha(ficha: Mapping[str, Any] | None, tipo: str, escrita: Escrita) -> dict[str, Any]:
    """A ficha da compra com as perguntas, as sugestões e o texto sem respostas deste documento. O que ela já tinha, com as respostas e o outro documento, continua."""
    nova, de = copy.deepcopy(dict(ficha or {})), escrita.get("sem") or escrita
    nova.setdefault("regras", {})
    nova.setdefault("decide", {})
    nova.setdefault("respostas", {})
    nova.setdefault("escrita", {})[tipo] = copy.deepcopy({"perguntas": de["perguntas"], "sugestoes": de["sugestoes"], "sem": sem_as_respostas(de["partes"], escrita["partes"]), "com": escrita.get("com") or {}})
    return nova


def da_ficha(ficha: Mapping[str, Any] | None, tipo: str) -> dict[str, Any]:
    """{perguntas, sugestoes} do documento. Vazias no documento que a escrita nova não escreveu."""
    dele = ((ficha or {}).get("escrita") or {}).get(tipo) or {}
    return {"perguntas": dele.get("perguntas") or [], "sugestoes": dele.get("sugestoes") or []}


def por_extenso(parte: Mapping[str, Any]) -> str:
    """O texto da parte, sem o título, com cada tabela no lugar dela."""
    return "\n\n".join(x if isinstance(x, str) else "\n".join(" | ".join(map(str, l)) for l in (x["cabeca"], *x["linhas"])) for x in em_ordem(parte.get("texto") or "", parte.get("quadros") or []))


def em_ordem(texto: str, quadros: Sequence[Mapping[str, Any]]) -> list[str | Mapping[str, Any]]:
    """O texto e os quadros na ordem de leitura: cada quadro logo depois do item que o título dele diz. O que não diz item, ou cujo item saiu do texto, fica no fim, como sempre foi."""
    paragrafos = [p for p in re.split(r"\n\s*\n", texto or "") if p.strip()]
    donos = [m[1] if (m := _ITEM.match(p)) else "" for p in paragrafos]
    depois_de: dict[int, list[Mapping[str, Any]]] = {}
    for q in quadros:
        m = _QUADRO_DO_ITEM.fullmatch(q["titulo"])
        n = donos.index(m[1]) if m and m[1] in donos else -1 if q["titulo"].endswith(DO_COMECO.removeprefix("Quadro ")) else len(paragrafos) - 1
        depois_de.setdefault(n, []).append(q)
    saem: list[str | Mapping[str, Any]] = [*depois_de.pop(-1, [])] if paragrafos else list(quadros)
    juntos: list[str] = []
    for n, p in enumerate(paragrafos):
        juntos.append(p)
        if n in depois_de or n == len(paragrafos) - 1:
            saem += ["\n\n".join(juntos), *depois_de.get(n, [])]
            juntos = []
    return saem
