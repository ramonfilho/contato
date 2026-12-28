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
         "multa_outra_obrigacao": "Multa por descumprir outra obrigação", "multa_extincao": "Multa na extinção do contrato", "dotacao": "Dotação orçamentária", "plano": "Linha do plano anual"}
MEDIDA, NOME_DA_MEDIDA = "medida", "Medida do que é pedido"
NOMES_DOS_DOCUMENTOS = {
    "pedido": ("Documento do pedido", "o documento do pedido"), "estudo_tecnico": ("Estudo técnico", "o estudo técnico"),
    "termo_de_referencia": ("Termo de referência", "o termo de referência"), "requisicao": ("Requisição", "a requisição"),
    "edital": ("Edital", "o edital"), "minuta_do_contrato": ("Minuta do contrato", "a minuta do contrato")}
O_QUE_SE_ESCREVE = {"estudo-tecnico": "o estudo técnico", "termo-de-referencia": "o termo de referência", "requisicao": "a requisição", "edital": "o edital e a minuta"}
SECRETARIA, COMPRAS = "secretaria", "compras"
APROVADOR = "aprovador"          # o servidor nomeado para aprovar o estudo técnico ou o termo de referência de uma secretaria (acesso_do_piloto.nomear_aprovador)
DAS_APROVACOES = ("juridico", "autoridade")          # as duas de depois do edital, na ordem. A do orçamento vem antes, no fim da requisição (Decisão 278)
QUEM_APROVA = {"orcamento": ("CCOAF", "da CCOAF"), "juridico": ("Jurídico", "do jurídico"), "autoridade": ("Autoridade", "da autoridade")}
DE_FORA = tuple(QUEM_APROVA)          # as três liberações que vêm de fora do setor de compras, na ordem em que saem
QUEM_E_A_CCOAF = "o grupo da Secretaria de Planejamento que libera o dinheiro"
O_QUE_FALTA_DE_FORA = {"orcamento": ("Falta a CCOAF dizer se há dinheiro para a compra.", "Registrar a resposta da CCOAF"),
                       "juridico": ("Falta o parecer do jurídico.", "Registrar o parecer"), "autoridade": ("Falta a autorização da autoridade.", "Registrar a autorização")}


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


def _ultima_resposta(compra: dict[str, Any], etapa: str) -> dict[str, Any] | None:
    """O último envio, aprovação ou devolução da etapa nesta volta. O sim do orçamento, do jurídico ou da autoridade não conta aqui, e a devolução deles conta."""
    return next((a for a in reversed(_da_volta_de_agora(compra, etapa)) if a["por"] in (SECRETARIA, COMPRAS, APROVADOR) or a["acao"] == "devolveu"), None)


def estado_do_documento(compra: dict[str, Any], tipo: str) -> str:
    """nao, escrevendo, pronto, enviado, devolvido ou aprovado. É o que a etiqueta do documento diz em toda tela."""
    documento, etapa = compra["documentos"].get(tipo), ETAPA_DO_DOCUMENTO[tipo]
    atual = etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None)
    if ORDEM[atual] > ORDEM[etapa]:
        # o edital está escrito e enviado, e só vira aprovado com o parecer e a autorização do fim
        return "aprovado" if etapa != "edital" or atual == "pronto" else "enviado"
    if documento is None or ORDEM[atual] < ORDEM[etapa]:
        return "nao" if documento is None else "pronto"
    if documento["estado"] == "escrevendo":
        return "escrevendo"
    ultimo = _ultima_resposta(compra, etapa)
    if ultimo is not None:
        return {"enviou": "enviado", "aprovou": "aprovado", "devolveu": "devolvido"}[ultimo["acao"]]
    return "devolvido" if devolvida_das_aprovacoes(compra) else "pronto"


def devolvida_das_aprovacoes(compra: dict[str, Any]) -> dict[str, Any] | None:
    """O movimento que trouxe a compra do parecer e da autorização de volta para o edital, quando é o último dela."""
    ultimo = compra["movimentos"][-1] if compra["movimentos"] else None
    return ultimo if ultimo and ultimo["tipo"] == "devolucao" and ultimo["para_etapa"] == "edital" else None


def o_que_completa(compra: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """[(o nome na página da compra, como se fala dele no meio da frase, a resposta)] do que a página Complete o pedido pergunta, só o que tem texto.
    A linha do plano que chegou depois da confirmação (compra["plano"]) fica fora: ela tem o lugar dela na página da compra, e não segura a compra."""
    pedido = compra.get("pedido") or {"variacoes": []}
    servico = (pedido.get("entrega") or {}).get("servico")
    uns = [("Motivo e prazo", "o motivo e o prazo", pedido.get("motivo")), ("Onde e quando", "onde e quando o serviço será feito", pedido.get("entrega")) if servico else ("Entrega", "a entrega", pedido.get("entrega")),
           *((f"Quantos de cada {v['nome']}", f"quantos de cada {v['nome']}", v) for v in pedido["variacoes"]), ("Plano anual de contratações", "a linha do plano anual", None if compra.get("plano") else pedido.get("linha_do_plano")),
           ("Dotação orçamentária", "a dotação orçamentária", pedido.get("dotacao"))]
    return [(nome, falado, um) for nome, falado, um in uns if um and um["texto"]]


def falta_confirmar(compra: dict[str, Any]) -> list[str]:
    """O que ainda espera a confirmação na página Complete o pedido, na ordem dela. Vazio com o pedido confirmado, e também na compra em que ele não muda mais. Enquanto falta, a compra tem um botão principal só,
    o de completar o pedido, e nada começa a ser escrito (Ramon, 27/12/2026: "ELE QUER APERTAR UM BOTÃO E TER PRONTO.")."""
    if ORDEM[etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None)] > ORDEM["pesquisa-de-precos"]:
        return []
    ditos = o_que_completa(compra)
    return [falado for _, falado, um in ditos if not um["confirmado"]] or ([] if len(ditos) >= 3 else ["os dados do pedido"])


def falta_responder(compra: dict[str, Any]) -> list[str]:
    """O que o sistema estimou para o preço e ninguém confirmou. Com um que seja, o banco não deixa o estudo nem o termo seguir (complemento_do_pedido.o_que_impede), e a página diz isso antes do clique."""
    if etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None) not in ("estudo-tecnico", "termo-de-referencia"):
        return []
    preco = compra.get("preco") or {}
    return [q.get("nome") or q["pergunta"] for parte in ("perguntas", "resto") for q in preco.get(parte) or [] if not q["resposta"]]


def liberacoes(compra: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{orcamento, juridico, autoridade: o andamento} do sim que vale agora. A devolução do jurídico ou da autoridade derruba os dois, e a da CCOAF derruba tudo."""
    valem: dict[str, dict[str, Any]] = {}
    for a in compra["andamentos"]:
        if a["por"] in DE_FORA:
            valem = {**valem, a["por"]: a} if a["acao"] == "aprovou" else {k: v for k, v in valem.items() if k == "orcamento" and a["por"] != "orcamento"}
    return valem


def devolvida_por_quem_libera(compra: dict[str, Any]) -> dict[str, Any] | None:
    """A resposta de fora que trouxe a compra de volta, enquanto ninguém enviou de novo. É dela que a página tira o motivo, o dia e o arquivo."""
    ultimo = next((a for a in reversed(compra["andamentos"]) if a["acao"] in ("enviou", "devolveu")), None)
    return ultimo if ultimo and ultimo["acao"] == "devolveu" and ultimo["por"] in DE_FORA else None


def numeros_gravados(compra: dict[str, Any]) -> bool:
    """O setor de compras já gravou os números do edital, do processo e do pregão (contato/publicacao_da_compra.py). Daqui a compra não volta: ela só vai para a disputa."""
    return compra["processo"]["etapa"] != PARA_O_BANCO["pronto"] or any(a["etapa"] == PARA_O_BANCO["pronto"] for a in compra["andamentos"])


def situar(compra: dict[str, Any]) -> dict[str, Any]:
    """Em que ponto a compra está. `vez` é secretaria ou compras, e `momento` diz o que se faz agora."""
    etapa = etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None)

    def ponto(momento: str, vez: str | None, falta: str, botao: str, motivo: str | None = None) -> dict[str, Any]:
        return {"etapa": etapa, "numero": ORDEM[etapa] + 1, "nome": NOMES[etapa], "momento": momento, "vez": vez, "falta": falta, "botao": botao, "motivo": motivo}

    if etapa == "modelo":
        # quem confirma o pedido não escolhe nada: o sistema escolhe o modelo e segue (contato/segue_sozinho.py). A compra só para aqui quando o pedido espera a confirmação
        if compra.get("pedido") and not falta_confirmar(compra):
            return ponto("escolher", SECRETARIA, "Falta escolher o modelo.", "Escolher o modelo")          # sem o redator ligado, a pessoa escolhe
        return ponto("escolher", SECRETARIA, "Falta confirmar o pedido.", "Completar o pedido")
    if etapa == "pronto":
        if numeros_gravados(compra):
            return ponto("pronto", COMPRAS, "O edital está pronto para publicar.", "Ver os documentos")
        return ponto("numeros", COMPRAS, "Faltam os números do edital, do processo e do pregão.", "Preencher os números")
    if etapa == "aprovacoes":
        dadas = {a["por"] for a in _da_volta_de_agora(compra, etapa) if a["acao"] == "aprovou"}
        falta = next((q for q in DAS_APROVACOES if q not in dadas), DAS_APROVACOES[-1])
        return ponto(falta, COMPRAS, *O_QUE_FALTA_DE_FORA[falta])
    ultimo = _ultima_resposta(compra, etapa)
    if etapa == "pesquisa-de-precos":
        if ultimo and ultimo["acao"] == "enviou":
            return ponto("aprovar", COMPRAS, "Falta conferir os preços e fechar o valor da compra.", "Conferir e fechar o valor")
        if ultimo and ultimo["acao"] == "devolveu":
            return ponto("corrigir", SECRETARIA, "A pesquisa de preços voltou para corrigir.", "Corrigir os preços", ultimo["motivo"])
        return ponto("conferir", SECRETARIA, "Falta conferir os preços e enviar.", "Conferir os preços")
    oque, dono = O_QUE_SE_ESCREVE[etapa], COMPRAS if etapa == "edital" else SECRETARIA
    if etapa == "requisicao" and ultimo and ultimo["acao"] == "aprovou":
        return ponto("orcamento", COMPRAS, *O_QUE_FALTA_DE_FORA["orcamento"])
    if ultimo and ultimo["acao"] == "enviou":
        return ponto("aprovar", APROVADOR if quem_aprova(compra, etapa) else COMPRAS, f"Falta conferir {oque} e aprovar.", "Conferir e aprovar")
    estados = [(compra["documentos"].get(tipo) or {"estado": "nao"})["estado"] for tipo in DOCUMENTOS[etapa]]
    if "escrevendo" in estados:
        return ponto("escrevendo", dono, f"O sistema está escrevendo {oque}.", "Ver a escrita")
    if "nao" in estados:
        return ponto("escrever", dono, f"Falta escrever {oque}.", f"Escrever {oque}")
    voltou = ultimo if ultimo and ultimo["acao"] == "devolveu" else devolvida_das_aprovacoes(compra) if etapa == "edital" else None
    if voltou:
        return ponto("corrigir", dono, f"{oque[0].upper()}{oque[1:]} {'voltaram' if etapa == 'edital' else 'voltou'} para corrigir.", "Corrigir e enviar", voltou["motivo"])
    escrito = "estão escritos" if etapa == "edital" else "está escrita" if etapa == "requisicao" else "está escrito"
    return ponto("conferir", dono, f"{oque[0].upper()}{oque[1:]} {escrito}. Falta conferir e {'mandar para o parecer' if etapa == 'edital' else 'enviar'}.", "Conferir e enviar")


def faz_a_parte_de(quem: dict[str, Any], compra: dict[str, Any]) -> tuple[str, ...]:
    """De quem é a parte que esta pessoa ({id, papel}) faz nesta compra. O aprovador nomeado faz a dele, seja de que perfil for. O setor de compras faz também a da secretaria na compra que ele mesmo abriu em nome dela: ninguém
    da secretaria entrou no sistema para continuar, e sem isso a compra pararia no Modelo (confirmado em 27/12/2026)."""
    do_perfil = (SECRETARIA,) if quem["papel"] != "central" else (COMPRAS, SECRETARIA) if compra["processo"]["aberta_pelo_central"] else (COMPRAS,)
    nomeado = any(a["id"] == quem["id"] for a in quem_aprova(compra, etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None)))
    return (*do_perfil, APROVADOR) if nomeado else do_perfil


def e_a_vez_de(quem: dict[str, Any], compra: dict[str, Any], situacao: dict[str, Any]) -> bool:
    return situacao["vez"] in faz_a_parte_de(quem, compra)


def pode_escolher_o_modelo(quem: dict[str, Any], compra: dict[str, Any], tipo: str) -> bool:
    """A primeira escolha é de quem faz a parte da secretaria. O modelo de um documento muda até o texto dele ser enviado. Depois, o do estudo aprovado fica como está."""
    etapa = etapa_na_tela(compra["processo"]["etapa"], compra["modelo"] is not None)
    if etapa == "modelo":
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


def dados_que_faltam(compra: dict[str, Any], tipo: str) -> int:
    """Os dados que ainda faltam no documento. Os números da capa do edital não entram: eles só são obrigatórios no Pronto para publicar."""
    d = compra["documentos"].get(tipo)
    return d["faltas"] - d.get("faltas_da_capa", 0) if d else 0


def pode_mexer_no_texto(quem: dict[str, Any], compra: dict[str, Any], tipo: str, chave: str | None = None) -> bool:
    """Escrever e corrigir só enquanto a etapa é a do documento, ele não foi enviado e a parte é de quem pede. A capa do edital se completa também durante as aprovações."""
    situacao = situar(compra)
    if chave and chave.startswith(ANEXO_I):
        return False
    if tipo == "edital" and chave == CAPA_DO_EDITAL and situacao["etapa"] == "aprovacoes":
        return quem_escreve(tipo) in faz_a_parte_de(quem, compra)
    return (situacao["etapa"] == ETAPA_DO_DOCUMENTO[tipo] and situacao["momento"] in ("escrever", "escrevendo", "conferir", "corrigir")
            and quem_escreve(tipo) in faz_a_parte_de(quem, compra))


def ainda_procura_precos(situacao: dict[str, Any]) -> bool:
    """O preço de cada item se procura até a secretaria enviar a pesquisa, e de novo quando ela volta para corrigir. Depois disso, abrir a página não muda o valor da compra."""
    return ORDEM[situacao["etapa"]] <= ORDEM["pesquisa-de-precos"] and situacao["momento"] != "aprovar"


def pode_mexer_nos_precos(quem: dict[str, Any], compra: dict[str, Any]) -> bool:
    """Tirar, pôr, justificar e anotar preço só antes de enviar, ou depois de devolvida. O preço enviado ou fechado não muda, nem por um envio direto."""
    situacao = situar(compra)
    return situacao["etapa"] == "pesquisa-de-precos" and situacao["momento"] in ("conferir", "corrigir") and e_a_vez_de(quem, compra, situacao)
