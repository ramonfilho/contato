"""Os documentos da compra em PDF, com o cabeçalho da prefeitura, para a pessoa pôr no SEI, o sistema oficial de processos dela (27/12/2026).

Entrada: o que documento.ler devolve ({compra, documento, partes}), ou a tabela da pesquisa de preços como tabela_dos_precos.documento a monta.
Processamento: as partes saem na ordem e com o texto da tela (parágrafo, lista e quadro lidos do mesmo jeito que tela_do_documento.py). O dado que só a prefeitura sabe sai sobre
amarelo. O documento que ainda não foi enviado, ou que voltou para corrigir, leva a palavra Rascunho em toda página. No fim vão os campos de assinatura.
Saída: os bytes do PDF. Quem desenha a página é contato/escrita_em_pdf.py. Este arquivo não abre banco nem monta tela.

De onde veio o papel: o brasão à esquerda, as linhas no centro, a faixa cinza com o nome e "Página 1 de 70" no pé são os dos editais 018, 030 e 059 de 2026 de Contagem. Os nomes
são os dos papéis dela, e o Mapa de Apuração de Pesquisa de Preços é o do decreto 361/2021. Quem assina cada um saiu do estudo e da formalização da Secretaria de Obras, do termo e do edital do
pregão 018/2026 e da ata dele, que tem as duas testemunhas.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from contato import etapas_da_compra as etapas
from contato import tabela_dos_precos
from contato.escrita_em_pdf import CORPO, ENTRE, Escrita, Trecho

FUSO = dt.timezone(dt.timedelta(hours=-3))
FALTA = re.compile(r"\[FALTA:\s*([^\]]+)\]")
MAPA = "mapa_de_precos"
# o nome no papel, que na prefeitura é mais comprido que o da tela
NO_PAPEL = {"pedido": "Documento de Formalização da Demanda", "estudo_tecnico": "Estudo Técnico Preliminar", MAPA: "Mapa de Apuração de Pesquisa de Preços",
            "termo_de_referencia": "Termo de Referência", "requisicao": "Requisição de Compra", "edital": "Edital", "minuta_do_contrato": "Minuta do Contrato"}
# na ordem em que a compra anda, que é a ordem do processo
NA_ORDEM = ("pedido", "estudo_tecnico", MAPA, "termo_de_referencia", "requisicao", "edital", "minuta_do_contrato")
DA_LICITACAO = ["Secretaria Municipal de Licitação e Contratos", "Subsecretaria de Licitação e Contratos"]
FAZEM_O_PROPRIO_EDITAL = ("saude", "saúde", "obras")


def _trechos(texto: str) -> list[Trecho]:
    """O texto com o dado que falta separado, com as mesmas palavras da tela: Falta a dotação."""
    saida: list[Trecho] = []
    onde = 0
    for m in FALTA.finditer(texto):
        saida += [(texto[onde:m.start()], False, False), (f"Falta {m[1].strip()}", False, True)]
        onde = m.end()
    return [t for t in (*saida, (texto[onde:], False, False)) if t[0]]


def blocos(texto: str) -> list[tuple[bool, list[str]]]:
    """[(é lista, linhas)], o mesmo na tela e no papel. O parágrafo se separa por linha vazia, e o item de lista começa com "- ". Depois do primeiro item, a linha sem o traço
    também é item: o texto padrão da prefeitura vem assim, como em "- advertência; multa; impedimento de licitar"."""
    saida: list[tuple[bool, list[str]]] = []
    for bloco in re.split(r"\n\s*\n", (texto or "").strip()):
        linhas = bloco.split("\n")
        primeiro = next((n for n, l in enumerate(linhas) if l.startswith("- ")), len(linhas))
        saida += [(False, linhas[:primeiro])] if primeiro and bloco else []
        saida += [(True, [l.removeprefix("- ") for l in linhas[primeiro:] if l.strip()])] if primeiro < len(linhas) else []
    return saida


def _texto_da_parte(folha: Escrita, texto: str) -> None:
    for lista, linhas in blocos(texto):
        if lista:
            folha.lista([_trechos(l) for l in linhas])
        else:
            folha.paragrafo([_trechos(l) for l in linhas])


def _celula(valor: Any) -> Any:
    texto = "" if valor is None else str(valor)
    return [_trechos(l) for l in texto.split("\n")] if "[FALTA:" in texto else texto


def nome_da_secretaria(nome: str) -> str:
    return nome if re.match(r"(secretaria|funda|autarquia|gabinete|controladoria|procuradoria|guarda|instituto|transcon|companhia)", nome, re.IGNORECASE) else f"Secretaria Municipal de {nome}"


def secretario_de(nome: str) -> str:
    inteiro = nome_da_secretaria(nome)
    return re.sub(r"^secretaria", "Secretário(a)", inteiro, flags=re.IGNORECASE) if inteiro.lower().startswith("secretaria") else f"Responsável por {inteiro}"


def _linhas_do_alto(compra: dict[str, Any], tipo: str, prefeitura: str) -> list[str]:
    secretaria = nome_da_secretaria(compra["processo"]["secretaria"])
    embaixo = [secretaria.upper()]
    if tipo in etapas.DOCUMENTOS["edital"] and not any(x in secretaria.lower() for x in FAZEM_O_PROPRIO_EDITAL):
        embaixo = [DA_LICITACAO[0].upper(), DA_LICITACAO[1]]
    return [prefeitura.upper(), *embaixo]


def _pessoa(compra: dict[str, Any], etapa: str) -> dict[str, str]:
    """Quem responde pela etapa: o nome escrito na página da compra ou, sem ele, quem enviou por último. O cargo e a matrícula vêm do cadastro."""
    pessoas = compra.get("pessoas", {})
    nome = compra.get("campos", {}).get(etapa, {}).get("responsavel", "")
    enviou = next((a["usuario_id"] for a in reversed(compra["andamentos"]) if a["etapa"] == etapa and a["acao"] == "enviou"), None)
    if etapa == "pedido":
        enviou = compra["processo"].get("aberto_por")
    achada = next((p for p in pessoas.values() if p["nome"] == nome), None) if nome else pessoas.get(str(enviou))
    return {"nome": nome or (achada or {}).get("nome", ""), "matricula": (achada or {}).get("matricula") or "", "cargo": (achada or {}).get("cargo") or ""}


def _campo(rotulo: str, quem: dict[str, str] | None = None, *linhas: str) -> dict[str, Any]:
    if quem is None:
        return {"rotulo": rotulo, "linhas": list(linhas)}
    return {"rotulo": rotulo, "linhas": [f'Nome: {quem["nome"]}', f'Matrícula: {quem["matricula"]}', *([quem["cargo"]] if quem["cargo"] else [])]}


def assinam(compra: dict[str, Any], tipo: str) -> list[dict[str, Any]]:
    secretario = _campo(secretario_de(compra["processo"]["secretaria"]), {"nome": "", "matricula": "", "cargo": ""})
    etapa = {"pedido": "pedido", MAPA: "pesquisa-de-precos"}.get(tipo) or etapas.ETAPA_DO_DOCUMENTO[tipo]
    quem = _pessoa(compra, etapa)
    if tipo == "edital":
        da_casa = any(x in compra["processo"]["secretaria"].lower() for x in FAZEM_O_PROPRIO_EDITAL)
        return [secretario if da_casa else _campo(secretario_de(DA_LICITACAO[0]), {"nome": "", "matricula": "", "cargo": ""})]
    if tipo == "minuta_do_contrato":
        testemunha = _campo("Testemunha", None, "Nome:", "RG:", "CPF:")
        return [_campo("Contratante", None, "Município de Contagem", secretario["rotulo"]), _campo("Contratada", None, "Nome:", "CPF:"), testemunha, testemunha]
    rotulo = {"pedido": "Responsável pelo pedido", "estudo_tecnico": "Responsável pela elaboração", MAPA: "Responsável pela pesquisa de preços",
              "termo_de_referencia": "Responsável pela consolidação do termo", "requisicao": "Requisitante"}[tipo]
    return [_campo(rotulo, quem)] if tipo == MAPA else [_campo(rotulo, quem), secretario]


def e_rascunho(compra: dict[str, Any], tipo: str) -> bool:
    """O que ainda não foi enviado, e o que voltou para corrigir. O documento do pedido já nasce pronto."""
    if tipo == "pedido":
        return False
    if tipo == MAPA:
        s = etapas.situar(compra)
        return s["etapa"] == "pesquisa-de-precos" and s["momento"] in ("conferir", "corrigir")
    return etapas.estado_do_documento(compra, tipo) in ("nao", "escrevendo", "pronto", "devolvido")


def _para_assinar(texto: str) -> tuple[str, bool, list[str]]:
    """(o texto sem as linhas de assinar do fim, se havia a linha do dia, quem assina). O edital e a minuta trazem no texto "CONTRATANTE: ________", que no papel vira campo de assinatura."""
    pedacos, quem, dia = re.split(r"\n\s*\n", texto), [], False
    while pedacos and (m := re.fullmatch(r"([^_\n]{3,200}):\s*_{4,}\.?|(Contagem, _+ de _+ de _+\.?)", pedacos[-1].strip())):
        pedacos.pop()
        dia, quem = dia or bool(m[2]), [m[1].strip(), *quem] if m[1] else quem
    return ("\n\n".join(pedacos), dia, quem) if quem else (texto, False, [])


def _monta(compra: dict[str, Any], tipo: str, partes: list[dict[str, Any]], *, prefeitura: str, agora: dt.datetime | None, deitado: bool = False) -> bytes:
    p = compra["processo"]
    folha = Escrita(linhas_do_alto=_linhas_do_alto(compra, tipo, prefeitura), rascunho=e_rascunho(compra, tipo), deitado=deitado, brasao="contagem" in prefeitura.lower())
    no_sei = next((c["processo_no_sei"] for c in compra.get("campos", {}).values() if c.get("processo_no_sei")), "")
    folha.faixa([NO_PAPEL[tipo].upper(), p["referencia"], *([f"Processo no SEI: {no_sei}"] if no_sei else [])])
    o_dia = "Contagem, ____ de ______________________ de ________." if folha.brasao else "Data: ____/____/________"
    assinada = False
    for n, parte in enumerate(partes):
        quadros = [(q["titulo"], [_celula(c) for c in q["cabeca"]], [[_celula(c) for c in l] for l in q["linhas"]]) for q in parte["quadros"]]
        texto, com_dia, quem = (parte["texto"] or "").strip(), False, []
        if n == len(partes) - 1 or "assinatura" in parte["titulo"].lower():
            texto, com_dia, quem = _para_assinar(texto)
        folha.volta_a_folha()
        if quadros and not texto and folha.quadro_deita(*quadros[0][1:]) != folha.folha["deitada"]:
            folha.pagina_nova(not folha.folha["deitada"])          # o título vai para a página deitada, junto da tabela
        folha.titulo(f'{parte["ordem"]}. {parte["titulo"]}', segue=2 * CORPO * ENTRE if texto or not quadros else folha.comeco_do_quadro(*quadros[0]))
        _texto_da_parte(folha, texto)
        for q in quadros:
            folha.quadro(*q)
        if quem:
            # a minuta ganha as duas testemunhas, e no edital assina quem o texto diz, antes dos anexos
            campos = assinam(compra, tipo) if tipo == "minuta_do_contrato" else [_campo(rotulo, {"nome": "", "matricula": "", "cargo": ""}) for rotulo in quem]
            folha.assinaturas(o_dia if com_dia else "", campos)
            assinada = True
    if not assinada:
        folha.assinaturas(o_dia, assinam(compra, tipo))
    return folha.bytes(f'{NO_PAPEL[tipo]} - {p["referencia"]}', prefeitura, agora or dt.datetime.now(FUSO))


def pdf(lido: dict[str, Any], tipo: str, *, prefeitura: str = "Prefeitura Municipal de Contagem", agora: dt.datetime | None = None) -> bytes:
    """`lido` é o que documento.ler devolve. No documento do pedido, `partes` é o que tela_do_documento._do_pedido monta."""
    return _monta(lido["compra"], tipo, lido["partes"], prefeitura=prefeitura, agora=agora)


def mapa(compra: dict[str, Any], tabela: dict[str, Any], *, prefeitura: str = "Prefeitura Municipal de Contagem", agora: dt.datetime | None = None) -> bytes:
    """A pesquisa de preços, em folhas deitadas. `tabela` é {titulo, quadros: [(titulo, frases, colunas, linhas)]}, a mesma que a página e a planilha dos preços mostram."""
    partes = [{"ordem": n, "titulo": titulo, "texto": "\n\n".join(frases), "quadros": [{"titulo": "", "cabeca": colunas, "linhas": [[tabela_dos_precos._escrito(c) for c in l] for l in linhas]}] if colunas else []}
              for n, (titulo, frases, colunas, linhas) in enumerate(tabela["quadros"], 1)]
    return _monta(compra, MAPA, partes, prefeitura=prefeitura, agora=agora, deitado=True)
