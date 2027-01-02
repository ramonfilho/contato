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

from contato import estudo_dispensado, falta_no_pedido, forma_da_compra
from contato import etapas_da_compra as etapas
from contato import obra
from contato import tabela_dos_precos
from contato.escrita_em_pdf import CORPO, ENTRE, Escrita, Trecho

FUSO = dt.timezone(dt.timedelta(hours=-3))
FALTA = re.compile(r"\[FALTA:\s*([^\]]+)\]")
MAPA = "mapa_de_precos"
SO_COMPLETO = ("pedido", "requisicao", MAPA)      # os papéis que esperam os campos que alguém ainda responde. O estudo, o termo e o edital são conferidos pelo redator
NO_CADASTRO = "na tela Usuários"                  # o fim da falta que se responde no cadastro da pessoa, em qualquer etapa
# o nome no papel, que na prefeitura é mais comprido que o da tela
NO_PAPEL = {"pedido": "Documento de Formalização da Demanda", obra.FOLHA: "Folha dos Papéis da Engenharia", "estudo_tecnico": "Estudo Técnico Preliminar", MAPA: "Mapa de Apuração de Pesquisa de Preços",
            "termo_de_referencia": "Termo de Referência", "requisicao": "Requisição de Compra", "edital": "Edital", "minuta_do_contrato": "Minuta do Contrato"}
# na ordem em que a compra anda, que é a ordem do processo
NA_ORDEM = ("pedido", "estudo_tecnico", MAPA, "termo_de_referencia", "requisicao", "edital", "minuta_do_contrato")
DA_LICITACAO = ["Secretaria Municipal de Licitação e Contratos", "Subsecretaria de Licitação e Contratos"]
FAZEM_O_PROPRIO_EDITAL = ("saude", "saúde", "obras")
SO_DO_SISTEMA = "Modelo dos documentos"         # a parte do pedido que a tela mostra e que não é assunto do processo
PREVISAO = "Previsão de Recursos Orçamentários"         # o formulário do decreto 361/2021, que vem na última parte da requisição e se assina à parte
APROVO = "Aprovo o termo de referência e a realização do processo licitatório."
APROVO_SEM_DISPUTA = "Aprovo o termo de referência e a justificativa desta contratação sem licitação."
JUSTIFICATIVA = "Justificativa da Compra sem Estudo Técnico Novo"       # sai no lugar do estudo, quando a compra segue sem escrever um (contato/estudo_dispensado.py)
APROVO_A_JUSTIFICATIVA = "Aprovo a justificativa, e a compra segue sem um estudo técnico novo."
# as linhas do alto da capa do edital, que na prefeitura ficam na faixa cinza
_DA_CAPA = re.compile(r"((?:EDITAL DE LICITA|PROCESSO LICITAT|PREG[ÃA]O ELETR|CONCORR[ÊE]NCIA ELETR)\S+)\s+(?:N[º°]|N[ÚU]MERO)\s+(\S.*?)\.?", re.IGNORECASE)
_ANEXO = re.compile(r"ANEXO ([IVXLC]+)(?:, ITEM (\d+))?: (.+)", re.IGNORECASE)
# as duas últimas linhas da previsão de recursos, que no papel viram os lugares de assinar
_SE_ASSINA_FORA = re.compile(r"(?m)^(?:Responsável pela elaboração: .*|De acordo do ordenador de despesa: .*)assinatura no SEI\.$")
_EM_BRANCO = {"nome": "", "matricula": "", "cargo": ""}


class FaltaPreencher(ValueError):
    """O papel não sai com campo que alguém ainda pode preencher. `campos` diz o que falta, com as palavras da tela."""

    def __init__(self, campos: list[str]) -> None:
        super().__init__(f"falta preencher: {', '.join(campos)}")
        self.campos = campos


def por_preencher(partes: list[dict[str, Any]]) -> list[tuple[int, str]]:
    """[(a parte, o que falta nela)], na ordem do documento e sem repetir. É a mesma marca que a tela pinta de amarelo, no texto e nas tabelas."""
    ditos: dict[str, int] = {}
    for p in partes:
        for t in (p["texto"] or "", *(str(c) for q in p["quadros"] for l in q["linhas"] for c in l)):
            for m in FALTA.finditer(t):
                ditos.setdefault(m[1].strip(), p["ordem"])
    return [(ordem, dito) for dito, ordem in ditos.items()]


def ainda_se_preenche(compra: dict[str, Any], tipo: str) -> bool:
    """Se os dados deste papel ainda mudam: os do pedido até a compra ficar pronta para publicar, e os da requisição até a aprovação. Depois disso ninguém os escreve, e o papel sai com a falta marcada,
    porque a CCOAF precisa dele para responder (31/12/2026)."""
    if tipo == "pedido":
        return not compra.get("cancelada") and not (etapas.DO_BANCO.get(compra["processo"]["etapa"]) == "pronto" and etapas.numeros_gravados(compra))
    return tipo != "requisicao" or etapas.estado_do_documento(compra, tipo) != "aprovado"


def o_que_segura(compra: dict[str, Any], tipo: str, partes: list[dict[str, Any]]) -> list[tuple[int, str]]:
    """O que falta e alguém ainda pode preencher, no formato de por_preencher. Enquanto houver algum, o papel não sai."""
    faltam = por_preencher([p for p in partes if p["titulo"] != SO_DO_SISTEMA]) if tipo in SO_COMPLETO else []
    if tipo == "pedido":          # o cargo de uma conta apagada ninguém preenche, e ele sai marcado
        faltam = [f for f in faltam if not re.fullmatch(r"(?:o cargo|a matrícula|o cargo e a matrícula)", f[1])]
        from contato import complemento_do_pedido as cp  # só aqui: ele lê as etapas e o orçamento
        if not cp.ainda_muda(compra["processo"].get("etapa")):          # dos preços em diante a página não pergunta mais os tamanhos, e eles saem marcados
            faltam = [f for f in faltam if f[1] != cp.CONFIRMAR["variacao"]]
        if not faltam and ainda_se_preenche(compra, tipo):          # o campo vazio que não deixa marca no papel, como quem pede na compra que o setor abriu
            faltam = [(1, falta_no_pedido.NOMES[c]) for c in falta_no_pedido.falta(compra)]
    return faltam if not faltam or ainda_se_preenche(compra, tipo) else [f for f in faltam if f[1].endswith(NO_CADASTRO)]


def _trechos(texto: str, negrito: bool = False) -> list[Trecho]:
    """O texto com o dado que falta separado, com as mesmas palavras da tela: Falta a dotação."""
    saida: list[Trecho] = []
    onde = 0
    for m in FALTA.finditer(texto):
        saida += [(texto[onde:m.start()], negrito, False), (f"Falta {m[1].strip()}", negrito, True)]
        onde = m.end()
    return [t for t in (*saida, (texto[onde:], negrito, False)) if t[0]]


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


def _curto(nome: str, cabem: int = 70) -> str:
    """O nome do item nas tabelas que o repetem. O inteiro está na primeira tabela do mapa, com o mesmo número."""
    return nome if len(nome) <= cabem else nome[:cabem].rsplit(" ", 1)[0].rstrip(" ,.:-") + "..."


def _por_item(colunas: list[str], linhas: list[list[str]]) -> dict[str, Any]:
    """Os preços coletados, para o papel: o nome do item aparece uma vez, numa linha só dele, a fonte vai junto da compra e o CNPJ junto da empresa. Com o nome repetido em cada preço, 450
    preços de verdade davam 138 páginas, com a letra no corpo 7."""
    grupos, saida, ultimo = {}, [], None
    for linha in linhas:
        l = dict(zip(colunas, linha, strict=True))
        if l["Item"] != ultimo:
            ultimo = l["Item"]
            grupos[len(saida)] = (f'Item {ultimo}. {_curto(l["Nome"], 900)}', f'Item {ultimo}. {_curto(l["Nome"])}')
        saida.append([l["Produto como foi vendido"], "\n".join(x for x in (l["Compra de origem"], l["Fonte"]) if x), "\n".join(x for x in (l["Empresa"], l["CNPJ"]) if x), l["Data"], l["Preço"],
                      f'{l["Vale"]}. {l["Motivo"]}' if l["Motivo"] else l["Vale"]])
    return {"titulo": "", "cabeca": ["Produto como foi vendido", "Compra de origem e fonte", "Empresa e CNPJ", "Data", "Preço", "Vale para a conta"], "linhas": saida, "grupos": grupos}


def _no_papel(titulo: str, colunas: list[str], linhas: list[list[Any]], primeira: bool) -> dict[str, Any]:
    """Uma tabela da pesquisa de preços como ela sai no papel: sem a coluna que veio toda vazia, e com o preço que não existe dito em vez de em branco."""
    escritas = [[tabela_dos_precos._escrito(c) for c in l] for l in linhas]
    if {"Item", "Nome", "Produto como foi vendido", "Vale", "Motivo"} <= set(colunas):
        return _por_item(colunas, escritas)
    com_algo = [n for n, nome in enumerate(colunas) if not escritas or nome != "Descrição" or any(l[n] for l in escritas)]
    for l in escritas:
        for n, nome in enumerate(colunas):
            if nome == "Nome" and not primeira:
                l[n] = _curto(l[n])
            elif nome in ("Preço de cada um", "Preço do meio", "Total") and not l[n]:
                l[n] = "sem preço"
    return {"titulo": titulo, "cabeca": [colunas[n] for n in com_algo], "linhas": [[l[n] for n in com_algo] for l in escritas]}


def nome_no_papel(compra: dict[str, Any], tipo: str) -> str:
    """Na compra sem licitação, os dois documentos do fim têm o nome do que são, como Aviso da Dispensa e Contrato da Dispensa."""
    if tipo == "estudo_tecnico" and estudo_dispensado.sem_estudo_novo(compra):
        return JUSTIFICATIVA
    if tipo in etapas.DOCUMENTOS["edital"] and forma_da_compra.sem_disputa(forma_da_compra.gravada(compra)):
        return " ".join(p if p in ("da", "de", "por", "pela") else p[0].upper() + p[1:] for p in etapas.nome_do_documento(compra, tipo).split())
    return NO_PAPEL[tipo]


def justificativa(compra: dict[str, Any], *, prefeitura: str = "Prefeitura Municipal de Contagem", agora: dt.datetime | None = None) -> bytes:
    """O papel que fica no lugar do estudo, com o texto que foi aprovado na etapa dele. Na emergência ninguém o aprova."""
    no_portal = estudo_dispensado.no_portal(compra)
    texto = estudo_dispensado.justificativa(compra) + (f"\n\nO estudo aproveitado está em {no_portal}." if no_portal else "")
    return _monta(compra, "estudo_tecnico", [{"ordem": 1, "titulo": "Por que não há um estudo técnico novo", "texto": texto, "quadros": []}], prefeitura=prefeitura, agora=agora)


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
    """Quem responde pela etapa: o responsável escrito nela ou, sem ele, quem enviou por último. A aprovação escreve o que faltava (compra_em_andamento.andar), e por isso mudar o
    cadastro depois não troca o nome no documento aprovado. O cargo e a matrícula vêm do cadastro."""
    pessoas = compra.get("pessoas", {})
    if etapa == "pedido" and compra.get("campos", {}).get(etapa, {}).get(falta_no_pedido.QUEM_PEDE):
        escolhida = falta_no_pedido.responsavel(compra)
        return {c: escolhida.get(c) or "" for c in _EM_BRANCO}
    nome = compra.get("campos", {}).get(etapa, {}).get("responsavel", "")
    enviou = compra["processo"].get("aberto_por") if etapa == "pedido" or etapa == estudo_dispensado.ETAPA and estudo_dispensado.sem_estudo_novo(compra) else etapas.quem_enviou(compra, etapa)
    achada = next((p for p in pessoas.values() if p["nome"] == nome), None) if nome else pessoas.get(str(enviou))
    return {"nome": nome or (achada or {}).get("nome", ""), "matricula": (achada or {}).get("matricula") or "", "cargo": (achada or {}).get("cargo") or ""}


def _campo(rotulo: str, quem: dict[str, str] | None = None, *linhas: str) -> dict[str, Any]:
    """Um lugar de assinar. Com `quem`, saem o nome, a matrícula e o cargo, em branco para quem assina preencher quando o sistema não sabe."""
    if quem is None:
        return {"rotulo": rotulo, "linhas": list(linhas)}
    return {"rotulo": rotulo, "linhas": [f'Nome: {quem["nome"]}', f'Matrícula: {quem["matricula"]}', *([quem["cargo"]] if quem["cargo"] else [])]}


def assinam(compra: dict[str, Any], tipo: str) -> list[dict[str, Any]]:
    secretario = _campo(secretario_de(compra["processo"]["secretaria"]), _EM_BRANCO)
    etapa = {"pedido": "pedido", obra.FOLHA: "pedido", MAPA: "pesquisa-de-precos"}.get(tipo) or etapas.ETAPA_DO_DOCUMENTO[tipo]
    quem = _pessoa(compra, etapa)
    if tipo == "edital":
        da_casa = any(x in compra["processo"]["secretaria"].lower() for x in FAZEM_O_PROPRIO_EDITAL)
        return [secretario if da_casa else _campo(secretario_de(DA_LICITACAO[0]), _EM_BRANCO)]
    if tipo == "minuta_do_contrato":
        testemunha = _campo("Testemunha", None, "Nome:", "RG:", "CPF:")
        return [_campo("Contratante", None, "Município de Contagem", secretario["rotulo"]), _campo("Contratada", None, "Nome:", "CPF:"), testemunha, testemunha]
    rotulo = {"pedido": "Responsável pelo pedido", obra.FOLHA: "Responsável pelo pedido", "estudo_tecnico": "Responsável pela elaboração", MAPA: "Responsável pela pesquisa de preços",
              "termo_de_referencia": "Responsável pela consolidação do termo", "requisicao": "Requisitante"}[tipo]
    if tipo == "estudo_tecnico" and estudo_dispensado.dispensavel(compra):          # na emergência o decreto não pede aprovação
        return [_campo("Responsável pelo pedido", quem)]
    if tipo == "estudo_tecnico" and estudo_dispensado.sem_estudo_novo(compra):
        secretario = {**secretario, "aprova": ("Aprovação da justificativa", APROVO_A_JUSTIFICATIVA)}
    if tipo == "termo_de_referencia":
        secretario = {**secretario, "aprova": ("Aprovação do termo de referência", APROVO_SEM_DISPUTA if forma_da_compra.sem_disputa(forma_da_compra.gravada(compra)) else APROVO)}
    return [_campo(rotulo, quem)] if tipo in (MAPA, obra.FOLHA) else [_campo(rotulo, quem), secretario]


def _assina(folha: Escrita, o_dia: str, campos: list[dict[str, Any]], lado_a_lado: bool = False) -> None:
    """Quem aprova assina depois, com a frase da aprovação e o dia dele, como no termo de referência que a prefeitura publica (edital 063/2026, itens 17 e 18)."""
    if fizeram := [c for c in campos if "aprova" not in c]:
        folha.assinaturas(o_dia, fizeram, lado_a_lado)
    for c in campos:
        if "aprova" in c:
            folha.titulo(c["aprova"][0])
            folha.paragrafo([[(c["aprova"][1], False, False)]])
            folha.assinaturas(o_dia, [c])


def e_rascunho(compra: dict[str, Any], tipo: str) -> bool:
    """O que ainda não foi enviado, e o que voltou para corrigir. O documento do pedido já nasce pronto."""
    if tipo in ("pedido", obra.FOLHA):
        return False
    if tipo == MAPA:
        s = etapas.situar(compra)
        antes = etapas.ORDEM[s["etapa"]] < etapas.ORDEM["pesquisa-de-precos"]          # os preços são procurados adiantado, e até a etapa deles o mapa não existe para ninguém
        return antes or s["etapa"] == "pesquisa-de-precos" and s["momento"] in ("conferir", "corrigir")
    return etapas.estado_do_documento(compra, tipo) in ("nao", "escrevendo", "pronto", "devolvido")


def _para_assinar(texto: str) -> tuple[str, bool, list[str]]:
    """(o texto sem as linhas de assinar do fim, se havia a linha do dia, quem assina). O edital e a minuta trazem no texto "CONTRATANTE: ________", que no papel vira campo de assinatura."""
    pedacos, quem, dia = re.split(r"\n\s*\n", texto), [], False
    while pedacos and (m := re.fullmatch(r"([^_\n]{3,200}):\s*_{4,}\.?|(Contagem, _+ de _+ de _+\.?)", pedacos[-1].strip())):
        pedacos.pop()
        dia, quem = dia or bool(m[2]), [m[1].strip(), *quem] if m[1] else quem
    return ("\n\n".join(pedacos), dia, quem) if quem else (texto, False, [])


def _da_capa(texto: str) -> tuple[list[str], str]:
    """(as linhas com o número do edital, do processo e do pregão, o resto da capa). Na prefeitura esses números ficam na faixa cinza, e não no meio do texto."""
    pedacos, linhas = re.split(r"\n\s*\n", texto.strip()), []
    while pedacos and (m := _DA_CAPA.fullmatch(pedacos[0].strip())):
        linhas.append(f"{m[1].upper()} NÚMERO {m[2]}")
        pedacos.pop(0)
    return linhas, "\n\n".join(pedacos)


def _monta(compra: dict[str, Any], tipo: str, partes: list[dict[str, Any]], *, prefeitura: str, agora: dt.datetime | None, deitado: bool = False) -> bytes:
    p, partes = compra["processo"], [dict(x) for x in partes if tipo != "pedido" or x["titulo"] != SO_DO_SISTEMA]
    if faltam := o_que_segura(compra, tipo, partes):
        raise FaltaPreencher([dito for _, dito in faltam])
    no_alto = _linhas_do_alto(compra, tipo, prefeitura)
    no_sei = next((c["processo_no_sei"] for c in compra.get("campos", {}).values() if c.get("processo_no_sei")), "")
    de_qual = [p["referencia"], *([f"Processo no SEI: {no_sei}"] if no_sei else [])]
    folha = Escrita(linhas_do_alto=no_alto, rascunho=e_rascunho(compra, tipo), deitado=deitado, brasao="contagem" in prefeitura.lower(), carimbo=DA_LICITACAO[1] in no_alto,
                    no_pe=f"{nome_no_papel(compra, tipo)}. {de_qual[-1]}")
    da_capa = []
    if tipo == "edital" and partes and "capa" in partes[0]["titulo"].lower():
        da_capa, partes[0]["texto"] = _da_capa(partes[0]["texto"] or "")
    folha.faixa([_trechos(l, True) for l in da_capa] or [nome_no_papel(compra, tipo).upper(), *de_qual])
    o_dia = "Contagem, ____ de ______________________ de ________." if folha.brasao else "Data: ____/____/________"
    assinada, anexo, no_fim = False, "", assinam(compra, tipo)
    for n, parte in enumerate(partes):
        quadros = [(q["titulo"], [_celula(c) for c in q["cabeca"]], [[_celula(c) for c in l] for l in q["linhas"]], q.get("grupos")) for q in parte["quadros"]]
        texto, com_dia, quem = (parte["texto"] or "").strip(), False, []
        if n == len(partes) - 1 or "assinatura" in parte["titulo"].lower():
            texto, com_dia, quem = _para_assinar(texto)
        if tipo == "requisicao":
            texto = re.sub(r"que está pronta na parte \d+, para assinar", "que vem depois desta, para assinar", texto)
        folha.volta_a_folha()
        titulo = f'{parte["ordem"]}. {parte["titulo"]}'
        if da_capa and not n or parte.get("chave") == "fora_do_pregao":          # o nome já está na faixa do alto
            titulo = ""
        elif do_anexo := _ANEXO.fullmatch(parte["titulo"].strip()) if tipo == "edital" else None:
            # cada anexo começa numa página, com o nome dele na faixa cinza, e o item do termo de referência leva o número que o texto do edital cita
            if do_anexo[1] != anexo:
                anexo = do_anexo[1]
                folha.pagina_nova(False)
                folha.faixa([f'ANEXO {anexo}: {NO_PAPEL["termo_de_referencia"] if do_anexo[2] else do_anexo[3]}'.upper()])
            titulo = f"{do_anexo[2]}. {do_anexo[3]}" if do_anexo[2] else ""
        elif parte.get("chave") == "previsao":
            _assina(folha, o_dia, assinam(compra, tipo))
            folha.outro_papel(f"{PREVISAO}. {de_qual[-1]}")
            folha.faixa([PREVISAO.upper(), *de_qual])
            titulo, texto = "", _SE_ASSINA_FORA.sub("", texto).strip()
            no_fim = [_campo("Responsável pela elaboração", _pessoa(compra, "requisicao")), _campo("De acordo, ordenador(a) de despesa", _EM_BRANCO)]
        if quadros and not texto and folha.quadro_deita(*quadros[0][1:3]) != folha.folha["deitada"]:
            folha.pagina_nova(not folha.folha["deitada"])          # o título vai para a página deitada, junto da tabela
        if titulo:
            folha.titulo(titulo, segue=2 * CORPO * ENTRE if texto or not quadros else folha.comeco_do_quadro(*quadros[0]))
        _texto_da_parte(folha, texto)
        for q in quadros:
            folha.quadro(*q)
        if quem:
            # a minuta ganha as duas testemunhas, e no edital assina quem o texto diz, antes dos anexos
            campos = assinam(compra, tipo) if tipo == "minuta_do_contrato" else [_campo(rotulo, _EM_BRANCO) for rotulo in quem]
            _assina(folha, o_dia if com_dia else "", campos, n < len(partes) - 1)
            assinada = True
    if not assinada:
        _assina(folha, o_dia, no_fim, folha.papel > 0)
    return folha.bytes(f'{nome_no_papel(compra, tipo)} - {p["referencia"]}', prefeitura, agora or dt.datetime.now(FUSO))


def pdf(lido: dict[str, Any], tipo: str, *, prefeitura: str = "Prefeitura Municipal de Contagem", agora: dt.datetime | None = None) -> bytes:
    """`lido` é o que documento.ler devolve. No documento do pedido, `partes` é o que tela_do_documento._do_pedido monta."""
    return _monta(lido["compra"], tipo, lido["partes"], prefeitura=prefeitura, agora=agora)


def mapa(compra: dict[str, Any], tabela: dict[str, Any], *, prefeitura: str = "Prefeitura Municipal de Contagem", agora: dt.datetime | None = None) -> bytes:
    """A pesquisa de preços, em folhas deitadas. `tabela` é {titulo, quadros: [(titulo, frases, colunas, linhas)]}, a mesma que a página e a planilha dos preços mostram."""
    cortado = any(len(str(l[colunas.index("Nome")])) > len(_curto(str(l[colunas.index("Nome")]))) for _, _, colunas, linhas in tabela["quadros"] if "Nome" in colunas for l in linhas)
    partes = [{"ordem": n, "titulo": titulo, "texto": "\n\n".join([*frases, *(["O nome inteiro de cada item está na parte 1."] if cortado and n > 1 and "Nome" in colunas and "Motivo" not in colunas else [])]),
               "quadros": [_no_papel("", colunas, linhas, n == 1)] if colunas else []} for n, (titulo, frases, colunas, linhas) in enumerate(tabela["quadros"], 1)]
    return _monta(compra, MAPA, partes, prefeitura=prefeitura, agora=agora, deitado=True)
