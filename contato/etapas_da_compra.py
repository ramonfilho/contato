"""As 9 etapas de uma compra, e em que ponto ela está: a etapa, com quem está a vez e o que falta (27/12/2026).

Para que serve: a página da compra, a lista das compras e a página de cada documento dizem a mesma coisa, porque as três perguntam aqui. A operação que envia,
aprova e devolve (contato/compra_em_andamento.py) confere por aqui se a vez é de quem apertou o botão.
Entrada: a compra como compra_em_andamento.ler a devolve (o processo, o modelo escolhido, o estado de cada documento, os andamentos e os preços).
Processamento: a etapa sai do último movimento do processo. Dentro dela, o último andamento e o estado dos documentos dizem o momento.
Saída: `situar` devolve {etapa, numero, momento, vez, falta, botao, motivo}, e `situacoes` devolve a linha de cada uma das 9 etapas.
Este arquivo não abre banco nem monta tela, para os dois lados poderem usá-lo.
"""
from __future__ import annotations

from typing import Any

from contato import estudo_dispensado, forma_da_compra, obra, regras_da_publicacao

ETAPAS: tuple[tuple[str, str], ...] = (
    ("pedido", "Pedido"), ("modelo", "Modelo"), ("estudo-tecnico", "Estudo técnico"), ("pesquisa-de-precos", "Preços"),
    ("termo-de-referencia", "Termo de referência"), ("requisicao", "Requisição"), ("edital", "Edital e minuta"), ("aprovacoes", "Parecer e autorização"),
    ("pronto", "Pronto para publicar"))
NOMES = dict(ETAPAS)
ORDEM = {slug: n for n, (slug, _) in enumerate(ETAPAS)}
# a etapa do banco (etapa_do_processo, migração 0014) que não tem o mesmo nome na tela. O pedido já nasce feito, e por isso "pedido" sem modelo está no Modelo
DO_BANCO = {"conferencia": "termo-de-referencia", "publicacao-e-disputa": "pronto", "vencedor": "pronto", "contrato": "pronto"}
PARA_O_BANCO = {"pronto": "publicacao-e-disputa"}
PROXIMA = {"estudo-tecnico": "pesquisa-de-precos", "pesquisa-de-precos": "termo-de-referencia", "termo-de-referencia": "requisicao", "requisicao": "edital",
           "edital": "aprovacoes", "aprovacoes": "pronto"}
DOCUMENTOS: dict[str, tuple[str, ...]] = {"estudo-tecnico": ("estudo_tecnico",), "termo-de-referencia": ("termo_de_referencia",), "requisicao": ("requisicao",),
                                          "edital": ("edital", "minuta_do_contrato")}
ETAPA_DO_DOCUMENTO = {tipo: etapa for etapa, tipos in DOCUMENTOS.items() for tipo in tipos}
# (nome, com o artigo, como se fala dele num botão)
# Os dados da ficha da compra, com o nome que a pessoa lê (contato/ficha_guardada.py). "medida" é a de qualquer requisito, que tem o nome que o estudo deu a ele
NOMES_DOS_DADOS = {"prazo": "Prazo da entrega", "local": "Local da entrega", "provisorio": "Quem faz o recebimento provisório", "definitivo": "Recebimento definitivo", "troca": "Prazo da troca do item recusado",
         "pagamento": "Prazo do pagamento", "vigencia": "Vigência do contrato", "reajuste": "Índice do reajuste", "garantia": "Garantia do produto", "amostra": "Amostra", "horario": "Horário da entrega",
         "participacao": "Participação de microempresa", "multa_atraso": "Multa por atraso", "multa_fora_da_especificacao": "Multa por entregar fora da especificação",
         "multa_outra_obrigacao": "Multa por descumprir outra obrigação", "multa_extincao": "Multa na extinção do contrato", "dotacao": "Dotação orçamentária", "plano": "Plano anual"}
MEDIDA, NOME_DA_MEDIDA = "medida", "Medida do que é pedido"
NOMES_DOS_DOCUMENTOS = {
    "pedido": ("Documento do pedido", "o documento do pedido"), "estudo_tecnico": ("Estudo técnico", "o estudo técnico"),
    "termo_de_referencia": ("Termo de referência", "o termo de referência"), "requisicao": ("Requisição", "a requisição"),
    "edital": ("Edital", "o edital"), "minuta_do_contrato": ("Minuta do contrato", "a minuta do contrato")}
O_QUE_SE_ESCREVE = {"estudo-tecnico": "o estudo técnico", "termo-de-referencia": "o termo de referência", "requisicao": "a requisição", "edital": "o edital e a minuta"}
SECRETARIA, COMPRAS = "secretaria", "compras"


def _do_fim_sem_disputa(compra: dict[str, Any]) -> tuple[str, str] | None:
    """(o aviso, o contrato) com o nome da forma, na compra que não tem edital, ou nada na licitação."""
    return forma_da_compra.O_QUE_FECHA.get(forma_da_compra.gravada(compra))


def o_edital(compra: dict[str, Any]) -> str:
    """O edital, ou o que fica no lugar dele na compra sem disputa, com o artigo: "o aviso da dispensa"."""
    return (_do_fim_sem_disputa(compra) or ("o edital",))[0]


def nome_do_documento(compra: dict[str, Any], tipo: str) -> str:
    """O nome do documento nesta compra. Sem licitação não há edital: o lugar dele é do aviso da dispensa, da justificativa da inexigibilidade ou do pedido pela ata."""
    if tipo in DOCUMENTOS["edital"] and (dois := _do_fim_sem_disputa(compra)):
        nome = dois[tipo == "minuta_do_contrato"].partition(" ")[2]          # sem o artigo
        return nome[0].upper() + nome[1:]
    return NOMES_DOS_DOCUMENTOS[tipo][0]


MUDAM_A_FORMA = ("central", "secretaria")          # os perfis que mudam a forma da compra. A regra de acesso do banco já deixa cada secretaria ver só as compras dela
APROVADOR = "aprovador"          # o servidor nomeado para aprovar o estudo técnico ou o termo de referência de uma secretaria (acesso_do_piloto.nomear_aprovador)
DAS_APROVACOES = ("juridico", "autoridade")          # as duas de depois do edital, na ordem. A do orçamento vem antes, no fim da requisição (Decisão 278)
QUEM_APROVA = {"orcamento": ("CCOAF", "da CCOAF"), "juridico": ("Jurídico", "do jurídico"), "autoridade": ("Autoridade", "da autoridade")}
TROCAR_A_FORMA = "trocar_a_forma"          # o momento da dispensa por valor em que o total passou do limite: nada anda até a pessoa escolher outra forma (Decisão 418)
DA_ENGENHARIA = "engenharia"          # o momento da compra de obra que espera o projeto e a planilha (contato/obra.py)
CANCELADA = "cancelada"          # o momento do pedido que quem abriu cancelou: ninguém tem parte nele, e ele só se lê
FORA_DO_SISTEMA = "fora_do_sistema"          # o momento da obra que já tem estudo e chegou a um documento que o sistema não escreve nela
DA_RESSALVA = ("ressalvas", "ordenador")          # as duas que entram no lugar do segundo parecer, na ordem: a conferência das correções e o atestado do ordenador de despesas
NO_PEDIDO = "pedido"          # o momento de quem ainda está na página do pedido, a etapa 1
DE_FORA = tuple(QUEM_APROVA)          # as três liberações que vêm de fora do setor de compras, na ordem em que saem
QUEM_E_A_CCOAF = "o grupo da Secretaria de Planejamento que libera o dinheiro"
O_QUE_FALTA_DE_FORA = {"orcamento": ("Falta a CCOAF dizer se há dinheiro para a compra.", "Registrar a resposta da CCOAF"),
                       "juridico": ("Falta o parecer do jurídico.", "Registrar o parecer"),
                       "ressalvas": ("Falta conferir se as correções atendem ao parecer.", "Conferir as correções"), "ordenador": ("Falta o ordenador de despesas atestar as correções.", "Registrar o atestado"),
                       "autoridade": ("Falta a autorização da autoridade.", "Registrar a autorização")}


def feito_fora(compra: dict[str, Any], etapa: str) -> str:
    """O termo, o edital e a minuta de uma obra não saem daqui."""
    oque = O_QUE_SE_ESCREVE[etapa]
    return f"{oque[0].upper()}{oque[1:]} d{obra.TIPOS[obra.tipo(compra)][1]} {'são feitos' if etapa == 'edital' else 'é feito'} fora do sistema."


def etapa_na_tela(do_banco: str, tem_modelo: bool) -> str:
    if do_banco == "pedido":
        return "estudo-tecnico" if tem_modelo else "modelo"
    return DO_BANCO.get(do_banco, do_banco)


def _da_volta_de_agora(compra: dict[str, Any], etapa: str) -> list[dict[str, Any]]:
    """Os andamentos da etapa desde a última vez que a compra chegou nela. A resposta de antes de ela voltar não conta mais."""
    return [a for a in compra["andamentos"] if a["etapa"] == etapa and a["depois_do_movimento"] == compra["ultimo_movimento"]]


def quem_aprova(compra: dict[str, Any], etapa: str) -> list[dict[str, Any]]:
    """[{id, nome}] de quem foi nomeado para aprovar o documento da etapa. Vazio: quem aprova é o setor de compras."""
    return compra.get("aprovadores", {}).get(DOCUMENTOS.get(etapa, ("",))[0], [])


def quem_enviou(compra: dict[str, Any], etapa: str) -> int | None:
    """O número de quem enviou a etapa por último. Sem responsável escrito, é o nome dessa pessoa que sai no documento."""
    return next((a["usuario_id"] for a in reversed(compra["andamentos"]) if a["etapa"] == etapa and a["acao"] == "enviou"), None)


def _ultima_resposta(compra: dict[str, Any], etapa: str) -> dict[str, Any] | None:
    """O último envio, aprovação ou devolução da etapa nesta volta. O sim do orçamento, do jurídico ou da autoridade não conta aqui, e a devolução deles conta."""
    return next((a for a in reversed(_da_volta_de_agora(compra, etapa)) if a["por"] in (SECRETARIA, COMPRAS, APROVADOR) or a["acao"] == "devolveu"), None)


def estado_do_documento(compra: dict[str, Any], tipo: str) -> str:
    """nao, escrevendo, pronto, enviado, devolvido, aprovado, de_antes no estudo que veio de uma compra anterior, sem_estudo na compra que segue sem ele, ou dispensavel na emergência. Na etapa do estudo, a justificativa que está com quem aprova conta como enviada. É o que a etiqueta do documento diz em toda tela."""
    documento, etapa = compra["documentos"].get(tipo), ETAPA_DO_DOCUMENTO[tipo]
    if tipo == "estudo_tecnico" and estudo_dispensado.dispensavel(compra):
        return "dispensavel"
    if tipo == "estudo_tecnico" and estudo_dispensado.no_lugar_do_estudo(compra):
        return {estudo_dispensado.APROVAR: "enviado", estudo_dispensado.JUSTIFICAR: "nao", estudo_dispensado.DEVOLVIDA: "devolvido", estudo_dispensado.SEGUIR: "nao"}.get(estudo_dispensado.caminho(compra), "de_antes" if estudo_dispensado.chave(compra) else "sem_estudo")
    if documento is not None and documento["estado"] == "nao":
        return "nao"
    atual = etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None)
    if ORDEM[atual] > ORDEM[etapa]:
        # o edital está escrito e enviado, e só vira aprovado com o parecer e a autorização do fim
        return "aprovado" if etapa != "edital" or atual == "pronto" else "enviado"
    if documento is None or ORDEM[atual] < ORDEM[etapa]:
        return "nao" if documento is None else "pronto"
    if documento["estado"] == "escrevendo":
        return "escrevendo" if obra.o_sistema_escreve(compra, tipo) else "nao"          # a compra virou obra no meio da escrita, e ninguém a continua
    ultimo = _ultima_resposta(compra, etapa)
    if ultimo is not None:
        return {"enviou": "enviado", "aprovou": "aprovado", "devolveu": "devolvido"}[ultimo["acao"]]
    return "devolvido" if devolvida_das_aprovacoes(compra) else "pronto"


def devolvida_das_aprovacoes(compra: dict[str, Any]) -> dict[str, Any] | None:
    """O movimento que trouxe a compra do parecer e da autorização de volta para o edital, quando é o último dela."""
    ultimo = compra["movimentos"][-1] if compra["movimentos"] else None
    return ultimo if ultimo and ultimo["tipo"] == "devolucao" and ultimo["para_etapa"] == "edital" else None


def o_termo_diz_a_mesma_forma(compra: dict[str, Any]) -> bool:
    """Por que não há licitação, com a forma de agora, é o que foi aprovado no último termo de referência. Vazio dos dois lados na licitação."""
    ultimo = next((a for a in reversed(compra["andamentos"]) if a["etapa"] == "termo-de-referencia" and a["acao"] == "aprovou"), {})
    return (ultimo.get("justificativa") or "") == forma_da_compra.razao(compra)


def a_requisicao_ainda_serve(compra: dict[str, Any]) -> bool:
    """O termo voltou do edital, e a forma continua a que ele e a requisição dizem: aprovado de novo, a compra vai direto ao edital, e a resposta da CCOAF continua valendo. Com outra forma, a requisição
    é montada e aprovada de novo, e a CCOAF responde outra vez."""
    ultimo = compra["movimentos"][-1] if compra.get("movimentos") else {}
    return ultimo.get("tipo") == "devolucao" and ultimo["de_etapa"] == "edital" and ultimo["para_etapa"] == "termo-de-referencia" and o_termo_diz_a_mesma_forma(compra)


def _ainda_vale(compra: dict[str, Any], resposta: dict[str, Any]) -> bool:
    """A resposta de fora só vale enquanto a compra não precisa passar de novo pela etapa em que ela foi dada."""
    etapa = resposta["etapa"]
    if any(m["id"] > resposta["depois_do_movimento"] and m["para_etapa"] == etapa for m in compra.get("movimentos") or []):
        return False
    return ORDEM[etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None)] >= ORDEM[etapa] or etapa == "requisicao" and a_requisicao_ainda_serve(compra)


def liberacoes(compra: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{orcamento, juridico, autoridade: o andamento} do sim que vale agora. A devolução do jurídico ou da autoridade derruba os dois, e a da CCOAF derruba tudo. A compra que passa de novo pela etapa
    da resposta, porque a forma mudou ou porque o termo voltou, espera outra."""
    valem: dict[str, dict[str, Any]] = {}
    chegou = max((m["id"] for m in compra["movimentos"] if m["para_etapa"] == "requisicao"), default=0)
    for a in compra["andamentos"]:
        if a["por"] in DE_FORA:
            valem = {**valem, a["por"]: a} if a["acao"] == "aprovou" else {k: v for k, v in valem.items() if k == "orcamento" and a["por"] != "orcamento"}
    return {por: a for por, a in valem.items() if _ainda_vale(compra, a)}


def a_ccoaf_ja_respondeu(compra: dict[str, Any]) -> bool:
    """A compra passou da requisição com o sim da CCOAF, e está no edital ou depois dele."""
    return ORDEM[situar(compra)["etapa"]] > ORDEM["requisicao"] and "orcamento" in liberacoes(compra)


def ressalva_do_juridico(compra: dict[str, Any]) -> dict[str, Any] | None:
    """O parecer que só pediu correções. Com elas feitas a compra não volta ao jurídico (Decreto 730/2018, artigo 6º): a Gerência de Análise de Ressalvas confere as correções
    (Decreto 1.519/2025, artigo 23, IV e V), e o ordenador de despesas atesta (Decreto 730/2018, artigos 3º, § 2º, e 4º). O parecer novo toma o lugar deste, e a autoridade que devolve pede outro, porque o edital muda por um motivo que o jurídico não leu."""
    ressalva = None
    for a in compra["andamentos"]:
        if a["por"] == "juridico":
            ressalva = a if a["resposta"] == "com_correcoes" else None
        elif a["por"] in DE_FORA and a["acao"] == "devolveu":
            ressalva = None
    # a forma da compra mudou depois do parecer: o jurídico leu outra compra, e dá outro parecer. A que muda com a compra já no termo de referência não gera movimento, e quem diz é o termo aprovado depois
    escolha = (compra.get("forma") or {}).get("escolha")
    if ressalva and escolha and escolha["gravado_em"] > ressalva["feito_em"]:
        termos = [(a["id"] > ressalva["id"], a.get("justificativa")) for a in compra["andamentos"] if a["etapa"] == "termo-de-referencia" and a["acao"] == "aprovou"]
        if any(depois for depois, _ in termos) and termos[-1][1] != next((texto for depois, texto in reversed(termos) if not depois), None):
            return None
    if ressalva and any(m["id"] > ressalva["depois_do_movimento"] and m["tipo"] == "devolucao" and str(m.get("motivo") or "").startswith(MUDOU_A_FORMA) for m in compra.get("movimentos") or []):
        return None
    return ressalva


def atestado(compra: dict[str, Any], ressalva: dict[str, Any]) -> str:
    """O texto que o ordenador de despesas assina, no lugar do segundo parecer. É o do Anexo I do Decreto 730/2018."""
    dia = "/".join(reversed(ressalva["dia"].split("-"))) if ressalva.get("dia") else ""
    qual = f'nº {ressalva["numero"]}' if ressalva.get("numero") else f"de {dia}" if dia else "[FALTA: o número do parecer]"
    return (f'Processo: {compra["processo"]["referencia"]}\nReferência/objeto: {compra["processo"]["titulo"]}\n\nAtesto que foram seguidas as recomendações jurídicas dispostas no Parecer {qual}, cujas ressalvas foram '
            "supridas no caso concreto. Fica, assim, dispensada a remessa dos autos para reexame pela Procuradoria-Geral do Município, conforme autorizado pelo Decreto nº 730, de 2018.")


def da_ressalva(compra: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{ressalvas, ordenador: o andamento} do sim que vale agora. O que foi dito de um edital que voltou depois não vale para o novo."""
    valem: dict[str, dict[str, Any]] = {}
    for a in compra["andamentos"]:
        if a["etapa"] == "aprovacoes" and a["acao"] == "devolveu":
            valem = {}
        elif a["por"] in DA_RESSALVA:
            valem[a["por"]] = a
    return valem


def devolvida_por_quem_libera(compra: dict[str, Any]) -> dict[str, Any] | None:
    """A resposta de fora que trouxe a compra de volta, enquanto ninguém enviou de novo. É dela que a página tira o motivo, o dia e o arquivo."""
    ultimo = next((a for a in reversed(compra["andamentos"]) if a["acao"] in ("enviou", "devolveu")), None)
    return ultimo if ultimo and ultimo["acao"] == "devolveu" and ultimo["por"] in (*DE_FORA, *DA_RESSALVA) else None


def para_onde_vai_o_edital(compra: dict[str, Any]) -> str:
    return "a conferência das correções" if ressalva_do_juridico(compra) else "o parecer"


def numeros_gravados(compra: dict[str, Any]) -> bool:
    """O setor de compras já gravou os números do edital, do processo e do pregão (contato/publicacao_da_compra.py). Daqui a compra não volta: ela só vai para a disputa."""
    return compra["processo"]["etapa"] != PARA_O_BANCO["pronto"] or any(a["etapa"] == PARA_O_BANCO["pronto"] for a in compra["andamentos"])


def situar(compra: dict[str, Any]) -> dict[str, Any]:
    """Em que ponto a compra está. `vez` é secretaria ou compras, e `momento` diz o que se faz agora."""
    etapa = etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None)

    def ponto(momento: str, vez: str | None, falta: str, botao: str, motivo: str | None = None) -> dict[str, Any]:
        return {"etapa": etapa, "numero": ORDEM[etapa] + 1, "nome": NOMES[etapa], "momento": momento, "vez": vez, "falta": falta, "botao": botao, "motivo": motivo}

    if compra.get("cancelada"):          # contato/troca_do_item.py
        return ponto(CANCELADA, None, "Este pedido foi cancelado.", "Ver o pedido")
    if compra.get("pedido_andou") is False and compra["modelo"] is None and compra["processo"]["etapa"] == "pedido" and not obra.chegaram(compra):          # contato/falta_no_pedido.py
        etapa = "pedido"
        return ponto(NO_PEDIDO, SECRETARIA, "Falta completar o pedido.", "Completar o pedido")
    if etapa in ("modelo", "estudo-tecnico") and obra.espera_a_engenharia(compra):          # a obra não escolhe modelo nem escreve estudo: ela espera o projeto e a planilha
        etapa = "estudo-tecnico"
        return ponto(DA_ENGENHARIA, SECRETARIA, obra.frase_da_vez(compra), "Abrir a compra")
    if etapa == "modelo":
        return ponto("escolher", SECRETARIA, "Falta escolher a compra que serve de modelo.", "Abrir a compra")
    if etapa == "pronto":
        if numeros_gravados(compra):
            return ponto("pronto", COMPRAS, "A compra está pronta para publicar." if _do_fim_sem_disputa(compra) else "O edital está pronto para publicar.", "Ver os documentos")
        return ponto("numeros", COMPRAS, "Faltam os números do processo." if forma_da_compra.sem_disputa(forma_da_compra.gravada(compra)) else regras_da_publicacao.o_que_falta(compra), "Preencher os números")
    if etapa == "aprovacoes":
        dadas = {a["por"] for a in _da_volta_de_agora(compra, etapa) if a["acao"] == "aprovou"}
        falta = next((q for q in ((*DA_RESSALVA, "autoridade") if ressalva_do_juridico(compra) else DAS_APROVACOES) if q not in dadas), "autoridade")
        return ponto(falta, COMPRAS, *O_QUE_FALTA_DE_FORA[falta])
    ultimo, onde = _ultima_resposta(compra, etapa), estudo_dispensado.caminho(compra)
    if etapa == estudo_dispensado.ETAPA and onde == estudo_dispensado.APROVAR:
        return ponto("justificativa", APROVADOR if quem_aprova(compra, etapa) else COMPRAS,
                     "Falta dizer se o estudo de uma compra anterior serve." if estudo_dispensado.chave(compra) else "Falta aprovar a justificativa de seguir sem estudo técnico.", "Ler e responder")
    if etapa == estudo_dispensado.ETAPA and onde == estudo_dispensado.TROCAR:
        volta = compra["movimentos"][-1] if compra.get("movimentos") else {}
        return ponto(TROCAR_A_FORMA, SECRETARIA, "O valor passou do limite da dispensa. Falta escolher outra forma para a compra.", "Escolher a forma",
                     forma_da_compra.por_que_nao_cabe(compra) or (volta["motivo"] if volta.get("para_etapa") == estudo_dispensado.ETAPA else None))
    if etapa == estudo_dispensado.ETAPA and onde == estudo_dispensado.SEGUIR:
        return ponto("completar", SECRETARIA, "Falta confirmar o motivo do pedido.", "Completar o pedido")
    if etapa == estudo_dispensado.ETAPA and onde != estudo_dispensado.ESCREVER:
        voltou = ultimo["motivo"] if onde == estudo_dispensado.DEVOLVIDA and ultimo else None
        return ponto("justificar", SECRETARIA, "Quem aprova pediu mudança no estudo técnico." if voltou else "Falta dizer por que esta compra não precisa de estudo técnico.", "Responder", voltou)
    if etapa == "pesquisa-de-precos":
        if ultimo and ultimo["acao"] == "enviou":
            return ponto("aprovar", COMPRAS, "Falta conferir os preços e fechar o valor da compra.", "Conferir e fechar o valor")
        if ultimo and ultimo["acao"] == "devolveu":
            return ponto("corrigir", SECRETARIA, "A pesquisa de preços voltou para corrigir.", "Corrigir os preços", ultimo["motivo"])
        return ponto("conferir", SECRETARIA, "Falta conferir os preços e enviar.", "Conferir os preços")
    oque, dono = " e ".join(dois) if etapa == "edital" and (dois := _do_fim_sem_disputa(compra)) else O_QUE_SE_ESCREVE[etapa], COMPRAS if etapa == "edital" else SECRETARIA
    if etapa == "requisicao" and ultimo and ultimo["acao"] == "aprovou":
        return ponto("orcamento", COMPRAS, *O_QUE_FALTA_DE_FORA["orcamento"])
    if ultimo and ultimo["acao"] == "enviou":
        return ponto("aprovar", APROVADOR if quem_aprova(compra, etapa) else COMPRAS, f"Falta conferir {oque} e aprovar.", "Conferir e aprovar")
    estados = [(compra["documentos"].get(tipo) or {"estado": "nao"})["estado"] for tipo in DOCUMENTOS[etapa]]
    if any(e in estados for e in ("escrevendo", "nao")) and not obra.o_sistema_escreve(compra, DOCUMENTOS[etapa][0]):
        return ponto(FORA_DO_SISTEMA, dono, feito_fora(compra, etapa), "Abrir a compra")
    if "escrevendo" in estados:
        return ponto("escrevendo", dono, f"O sistema está escrevendo {oque}.", "Ver a escrita")
    if "nao" in estados:
        return ponto("escrever", dono, f"Falta escrever {oque}.", f"Escrever {oque}")
    voltou = ultimo if ultimo and ultimo["acao"] == "devolveu" else devolvida_das_aprovacoes(compra) if etapa == "edital" else None
    if voltou:
        return ponto("corrigir", dono, f"{oque[0].upper()}{oque[1:]} {'voltaram' if etapa == 'edital' else 'voltou'} para corrigir.", "Corrigir e enviar", voltou["motivo"])
    escrito = "estão escritos" if etapa == "edital" else "está escrita" if etapa == "requisicao" else "está escrito"
    return ponto("conferir", dono, f"{oque[0].upper()}{oque[1:]} {escrito}. Falta conferir e {f'mandar para {para_onde_vai_o_edital(compra)}' if etapa == 'edital' else 'enviar'}.", "Conferir e enviar")


def faz_a_parte_de(quem: dict[str, Any], compra: dict[str, Any]) -> tuple[str, ...]:
    """De quem é a parte que esta pessoa ({id, papel}) faz nesta compra. O aprovador nomeado faz a dele, seja de que perfil for. O setor de compras faz também a da secretaria na compra que ele mesmo abriu em nome dela: ninguém
    da secretaria entrou no sistema para continuar, e sem isso a compra pararia no Modelo (confirmado em 27/12/2026)."""
    if compra.get("cancelada"):
        return ()
    do_perfil = (SECRETARIA,) if quem["papel"] != "central" else (COMPRAS, SECRETARIA) if compra["processo"]["aberta_pelo_central"] else (COMPRAS,)
    nomeado = any(a["id"] == quem["id"] for a in quem_aprova(compra, etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None)))
    return (*do_perfil, APROVADOR) if nomeado else do_perfil


def e_a_vez_de(quem: dict[str, Any], compra: dict[str, Any], situacao: dict[str, Any]) -> bool:
    return situacao["vez"] in faz_a_parte_de(quem, compra)


def pode_escolher_o_modelo(quem: dict[str, Any], compra: dict[str, Any], tipo: str) -> bool:
    """A primeira escolha é de quem faz a parte da secretaria. O modelo de um documento muda até o texto dele ser enviado. Depois, o do estudo aprovado fica como está."""
    etapa = etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None)
    if not obra.o_sistema_escreve(compra, tipo):          # o modelo serve ao que o sistema escreve
        return False
    if etapa == "modelo" or estudo_dispensado.caminho(compra) != estudo_dispensado.ESCREVER:
        return SECRETARIA in faz_a_parte_de(quem, compra)
    adiante = ORDEM[etapa] < ORDEM[ETAPA_DO_DOCUMENTO[tipo]] and quem_escreve(tipo) in faz_a_parte_de(quem, compra)
    return adiante or pode_mexer_no_texto(quem, compra, tipo)


def o_estudo_ja_saiu_da_mao(compra: dict[str, Any]) -> bool:
    """O estudo técnico foi enviado ou aprovado. Daqui em diante a escolha de outro modelo vale só para o documento da vez, e não para a compra inteira."""
    s = situar(compra)
    return s["numero"] > ORDEM["estudo-tecnico"] + 1 or (s["etapa"] == "estudo-tecnico" and s["momento"] == "aprovar")


def quem_escreve(tipo: str) -> str:
    return COMPRAS if ETAPA_DO_DOCUMENTO[tipo] == "edital" else SECRETARIA


def quem_devolve_o_termo(quem: dict[str, Any], compra: dict[str, Any]) -> str | None:
    """Em nome de quem esta pessoa devolve o termo já aprovado (secretaria ou compras), ou nada. Cabe a quem está com a vez, depois da aprovação do termo e antes de o edital seguir."""
    s = situar(compra)
    cabe = s["etapa"] in ("requisicao", "edital") and s["momento"] in ("conferir", "corrigir", "aprovar", "orcamento") and s["vez"] in (SECRETARIA, COMPRAS)
    return s["vez"] if cabe and e_a_vez_de(quem, compra, s) else None


ANEXO_I = "anexo_i_"                     # as partes do edital que são o termo aprovado, letra por letra (contato/anexo_do_termo.py). Ninguém as corrige no edital
CAPA_DO_EDITAL = "capa"                  # os números do edital, do processo e do pregão só saem depois do parecer, e a capa espera por eles


def pode_mexer_no_texto(quem: dict[str, Any], compra: dict[str, Any], tipo: str, chave: str | None = None) -> bool:
    """Escrever e corrigir só enquanto a etapa é a do documento, ele não foi enviado e a parte é de quem pede. A capa do edital se completa também durante as aprovações."""
    situacao = situar(compra)
    if chave and chave.startswith(ANEXO_I):
        return False
    if tipo == "edital" and chave == CAPA_DO_EDITAL and situacao["etapa"] == "aprovacoes":
        return quem_escreve(tipo) in faz_a_parte_de(quem, compra)
    return (situacao["etapa"] == ETAPA_DO_DOCUMENTO[tipo] and situacao["momento"] in ("escrever", "escrevendo", "conferir", "corrigir")
            and quem_escreve(tipo) in faz_a_parte_de(quem, compra))


def ainda_ha_o_que_corrigir(quem: dict[str, Any], compra: dict[str, Any]) -> bool:
    """Algum documento desta compra ainda passa pela mão desta pessoa, e o texto dele se corrige: o da etapa de agora, enquanto está com ela, ou um dos próximos."""
    agora = ORDEM[situar(compra)["etapa"]]
    return any(ORDEM[ETAPA_DO_DOCUMENTO[t]] > agora and quem_escreve(t) in faz_a_parte_de(quem, compra) or pode_mexer_no_texto(quem, compra, t) for t in ("termo_de_referencia", "requisicao", *DOCUMENTOS["edital"]))


def pode_trocar_a_verba(quem: dict[str, Any], compra: dict[str, Any]) -> bool:
    """A verba muda num campo só, enquanto a compra está com quem escreve: a secretaria até a pesquisa de preços, e depois quem pode corrigir o documento da etapa."""
    if ORDEM[situar(compra)["etapa"]] <= ORDEM["pesquisa-de-precos"]:
        return SECRETARIA in faz_a_parte_de(quem, compra)
    return any(pode_mexer_no_texto(quem, compra, t) for t in ("termo_de_referencia", "requisicao", *DOCUMENTOS["edital"]))


def pode_escrever_o_estudo(quem: dict[str, Any], compra: dict[str, Any]) -> bool:
    """O estudo é facultativo na compra direta, e não proibido: a secretaria que ainda vai justificar, ou que recebeu a justificativa de volta, pode mandar escrever um."""
    return situar(compra)["momento"] == "justificar" and SECRETARIA in faz_a_parte_de(quem, compra)


def pode_mudar_o_endereco(quem: dict[str, Any], compra: dict[str, Any]) -> bool:
    """O endereço da entrega e o motivo mudam até a compra ser publicada (Ramon, 01/01/2027, às 18:00:18). A publicação acontece fora daqui, e o último ponto que o sistema vê antes dela são os números do edital gravados."""
    return pode_mexer_na_obra(quem, compra)


def pode_mexer_na_obra(quem: dict[str, Any], compra: dict[str, Any]) -> bool:
    """A secretaria da compra e o setor de compras mudam o tipo e anotam o que a engenharia mandou, até os números do edital serem gravados. A regra de acesso do banco já deixa cada secretaria ver só as dela."""
    return not compra.get("cancelada") and quem["papel"] in ("central", "secretaria") and not (DO_BANCO.get(compra["processo"]["etapa"]) == "pronto" and numeros_gravados(compra))


def para_onde_leva_o_tipo(compra: dict[str, Any], era: str) -> tuple[str, str, str | None] | None:
    """(devolucao, a etapa, o motivo) que o tipo escolhido agora pede, ou nada quando a compra fica onde está. A que passou do estudo sem ter um volta para esperar a engenharia. Os preços e os
    documentos já feitos ficam guardados. A que tem estudo aprovado segue de onde está."""
    etapa = etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None)
    if era == obra.COMUM and obra.espera_a_engenharia(compra) and ORDEM[etapa] > ORDEM["estudo-tecnico"]:
        return "devolucao", "estudo-tecnico", f"O tipo da compra mudou para {obra.TIPOS[obra.tipo(compra)][0].lower()}. A engenharia traz o projeto e a planilha antes de ela seguir."
    return None


def o_tipo_faz_voltar(compra: dict[str, Any], novo: str) -> bool:
    """Se a troca para o tipo `novo` tira a compra da etapa em que ela está. A página pergunta antes, porque desfazer depois não devolve as aprovações."""
    com_ele = {**compra, "obra": {**(compra.get("obra") or {}), "escolha": {"valor": novo}}}
    return para_onde_leva_o_tipo(com_ele, obra.tipo(compra)) is not None


MUDOU_A_FORMA = "A forma da compra mudou para"


def pode_mudar_a_forma(quem: dict[str, Any], compra: dict[str, Any]) -> bool:
    """A secretaria da compra e o setor de compras mudam a forma em qualquer etapa, com a vez de quem for, até os números do edital serem gravados. Quem só dá uma resposta de fora não muda."""
    etapa = etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None)
    return not compra.get("cancelada") and quem["papel"] in MUDAM_A_FORMA and not (etapa == "pronto" and numeros_gravados(compra))


def pode_responder_as_intencoes(quem: dict[str, Any], compra: dict[str, Any]) -> bool:
    """Se a secretaria entra na compra de outro órgão (contato/intencoes_de_registro.py). Responde quem faz a parte dela, enquanto o estudo está com ela: depois de enviado, o que alguém lê para aprovar não muda."""
    s = situar(compra)
    return s["etapa"] == "estudo-tecnico" and s["vez"] == SECRETARIA and SECRETARIA in faz_a_parte_de(quem, compra)


def depois_do_estudo(compra: dict[str, Any]) -> str:
    """Os preços, ou o termo quando o valor já estava fechado antes de a compra voltar ao estudo e nada mudou nele."""
    fechou = next((a for a in reversed(compra["andamentos"]) if a["etapa"] == "pesquisa-de-precos"), None)
    itens = (compra.get("precos") or {}).get("itens") or []
    vale = fechou and fechou["acao"] == "aprovou" and forma_da_compra.total_firme(compra.get("precos")) is not None and all((i.get("em") or "") <= fechou["feito_em"] for i in itens)
    return "termo-de-referencia" if vale else "pesquisa-de-precos"


def para_onde_leva_a_forma(compra: dict[str, Any], sem_licitacao_de_antes: str) -> tuple[str, str, str | None] | None:
    """(devolucao, a etapa, o motivo) que a forma escolhida agora pede, ou nada quando a compra fica onde está. Nada do que já foi feito se perde: a compra que volta encontra os documentos e os
    preços como estavam. A dispensa e o fornecedor único sem estudo voltam para a justificativa nova ser aprovada antes do termo. As outras voltam ao termo, também quando viram licitação: a requisição diz a
    forma, e é montada de novo depois dele. `sem_licitacao_de_antes` é o motivo que valia com a forma de antes."""
    etapa, forma = etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None), forma_da_compra.gravada(compra)
    motivo = f"{MUDOU_A_FORMA} {forma_da_compra.FORMAS[forma][0].lower()}."
    if ORDEM[etapa] <= ORDEM["estudo-tecnico"] or forma_da_compra.razao(compra) == sem_licitacao_de_antes:          # a pessoa só confirmou a forma que já valia
        return None
    if not estudo_dispensado.tem_estudo(compra) and forma != forma_da_compra.EMERGENCIA:          # a emergência não para na etapa do estudo
        porque = "A justificativa de seguir sem estudo técnico é outra, e precisa ser aprovada." if forma_da_compra.pula_o_estudo(forma) else "Ela passa pelo estudo técnico."
        return "devolucao", "estudo-tecnico", f"{motivo} {porque} Os preços e os documentos já feitos ficam guardados."
    if ORDEM[etapa] > ORDEM["termo-de-referencia"]:          # quem aprova o termo aprova a compra por aquela forma, e a requisição e as liberações vêm depois dele
        de_novo = " As liberações que já saíram são dadas de novo." if ORDEM[etapa] > ORDEM["requisicao"] else ""
        return "devolucao", "termo-de-referencia", f"{motivo} Ela é aprovada junto com o termo de referência, que ficou como estava.{de_novo}"
    return None


def ainda_procura_precos(situacao: dict[str, Any]) -> bool:
    """O preço de cada item se procura até a secretaria enviar a pesquisa, e de novo quando ela volta para corrigir. Depois disso, abrir a página não muda o valor da compra."""
    return ORDEM[situacao["etapa"]] <= ORDEM["pesquisa-de-precos"] and situacao["momento"] not in ("aprovar", CANCELADA)


def pode_mexer_nos_precos(quem: dict[str, Any], compra: dict[str, Any]) -> bool:
    """Tirar, pôr, justificar e anotar preço só antes de enviar, ou depois de devolvida. O preço enviado ou fechado não muda, nem por um envio direto."""
    situacao = situar(compra)
    return situacao["etapa"] == "pesquisa-de-precos" and situacao["momento"] in ("conferir", "corrigir") and e_a_vez_de(quem, compra, situacao)


def o_que_ja_nao_muda(compra: dict[str, Any], etapa: str) -> dict[str, str]:
    """{campo: por que} do responsável e do prazo que não mudam mais nesta etapa, nem por um envio direto. O nome do responsável sai no lugar de assinar do documento
    (contato/documento_em_pdf.py), e documento aprovado não muda. A requisição é aprovada antes de a etapa dela acabar, porque falta o orçamento: ali o nome já não muda, e o prazo ainda sim.
    A última etapa só acaba quando os números do edital, do processo e do pregão estão gravados: até lá ela ainda tem quem responde e prazo."""
    atual = etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None)
    if ORDEM[etapa] < ORDEM[atual] or atual == "pronto" and numeros_gravados(compra):
        return dict.fromkeys(("responsavel", "prazo"), f"a etapa {NOMES[etapa]} já acabou, e o responsável e o prazo dela não mudam mais")
    aprovado = next((NOMES_DOS_DOCUMENTOS[t][1] for t in DOCUMENTOS.get(etapa, ()) if estado_do_documento(compra, t) == "aprovado"), None)
    return {"responsavel": f'{aprovado} já foi aprovad{aprovado[0]}, e o nome de quem assina não muda mais'} if aprovado else {}
