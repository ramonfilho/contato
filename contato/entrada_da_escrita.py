"""O que o sistema entrega a quem escreve o estudo técnico e o termo de referência de uma compra (31/12/2026).

Para que serve: as duas versões do programa que escreve recebem a mesma entrada, no molde em que as duas foram medidas. Assim nada aqui muda com a escolha entre elas.
Entrada: a compra, por usuário e processo. Processamento: `entrada` junta o pedido, a forma, os preços com a fonte de cada um, a compra parecida, o estudo já escrito e as respostas, e
`montar` põe tudo no molde, sem abrir banco. Dado que o sistema não tem vai como VAZIO, e quem escreve abre a pergunta. O que a pessoa ainda não confirmou vai como
"(sugestão: de onde veio)", que o conversor (contato/escrita_da_compra.py) tira do texto e mostra na tela como sugestão.
Saída, o pacote:
  caso                 "compra 12", só para o registro
  entrada              o molde: data, documento, forma, base legal, pedido, anexos, compra parecida, preços, plano, lei e o que vai além. O pedido traz `codigo_da_secretaria`, que é
                       por onde se escolhe o formato do termo. O item que indica fabricante ou modelo traz `fabricante_ou_modelo`, e a lei pede o motivo dele. O que só cita um,
                       como "para impressora HP", traz `cita_o_fabricante` (contato/fabricante_no_pedido.py). `respostas_ja_dadas` só existe quando alguém já respondeu
  texto_da_parecida    o termo de referência da compra parecida de Contagem. Vazio quando não há
  parecida_de_fora     a chave da compra parecida de outro órgão, ou None. O texto dela sai por edital_de_fora.texto, que só a função fora da rede do banco alcança
  texto_do_anexo       sempre vazio: o sistema ainda não recebe anexo
  texto_do_estudo      o estudo desta compra, quando se pede o termo e ele já está escrito
  verba                {um, valores}: a verba que está no campo da compra, {valor, confirmado} ou None, e tudo o que ele já guardou. O texto gravado traz a marca no lugar do código
                       (contato/verba_da_compra.py), e quem escreve recebe o código
  perguntas_do_estudo  as perguntas que ele fez, para `ja_feitas` do conversor
  respostas            as respostas como a tela as grava, para `com_respostas`
Quem chama: a operação documento.entrada da função do banco, ou a função `entrada`, para quem já está nela. As duas recusam com a chave CONTATO_ESCRITA_DA_COMPRA desligada, que é como ela nasce.
Como se prova: tests/test_entrada_da_escrita.py.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from contato import (
    acesso_do_piloto,
    codigo_da_dotacao,
    complemento_do_pedido,
    compra_em_andamento,
    compras_para_escolher,
    db,
    documentos_do_processo,
    dotacao_da_compra,
    escrita_da_compra,
    estudo_dispensado,
    fabricante_no_pedido,
    forma_da_compra,
    medidas_do_preco,
    objeto_regulado,
    obra,
    pesquisa_de_precos,
    regras_do_edital,
    troca_do_dado,
    verba_da_compra,
)
from contato.compra_em_andamento import CompraInvalida
from contato.escrita_da_compra import ESTUDO, NA_ORDEM, TERMO
from contato.processo_da_compra import FORA_DO_ALCANCE
from contato.redator_palavras import simples

VAZIO, NAO_SE_APLICA = "VAZIO", "não se aplica"
DESLIGADA = "a escrita nova dos documentos está desligada"
PEDIDO, PRECOS, PLANO, CADASTRO, DA_FORMA = "[pedido]", "[pesquisa de preços]", "[plano anual]", "[cadastro]", "[forma da compra]"
LEI, DA_TABELA = "Lei 14.133/2021", "(sugestão: tabela das normas por objeto, achada pelas palavras do pedido)"
# forma: (como o molde a chama, a base legal). O inciso da dispensa por valor sai de forma_da_compra.limite, e o do fornecedor único ninguém pergunta
FORMAS = {forma_da_compra.DISPENSA: ("dispensa, menor preço", f"{LEI}, art. 75, "), forma_da_compra.LICITACAO: ("pregão eletrônico, menor preço", f"{LEI}, art. 28, I"),
          forma_da_compra.UNICO: ("inexigibilidade", f"{LEI}, art. 74. O inciso é VAZIO"), forma_da_compra.EMERGENCIA: ("dispensa de emergência, menor preço", f"{LEI}, art. 75, VIII"),
          forma_da_compra.ATA: ("compra por ata de registro de preços", "Decreto municipal 846/2023")}
SEMPRE = (f"{LEI}, art. 6º, XXIII (partes do termo)", "Decreto municipal 361/2021 (termo em todo processo)", "Decreto municipal 826/2023 (pesquisa de preços)",
          "Decreto municipal 827/2023 (bem comum e de luxo)", "Decreto municipal 832/2023 (estudo técnico)", "Decreto municipal 847/2023 (gestor e fiscal)",
          "Decreto municipal 299/2006, com a redação do Decreto 1.936/2020 (reajuste pelo IPCA)", "Decreto municipal 1.316/2024 (plano anual)")
SEM_ESTUDO = "Decreto municipal 832/2023, art. 4º, § 1º, {} (estudo facultado, com justificativa aprovada)"
DA_FORMA_A_NORMA = {
    forma_da_compra.LICITACAO: (f"{LEI}, art. 18 (estudo técnico), art. 28, I (pregão) e art. 33, I (menor preço)", "Decreto municipal 973/2023 (licitação)"),
    forma_da_compra.DISPENSA: ("Decreto municipal 875/2023 (dispensa por valor)", f"{LEI}, art. 95, I (a ordem de fornecimento pode ficar no lugar do contrato)"),
    forma_da_compra.UNICO: (f"{LEI}, art. 74 (inexigibilidade)", f"{LEI}, art. 72 (papéis da compra direta)", f"{LEI}, art. 23, § 4º (como provar o preço na inexigibilidade)"),
    forma_da_compra.EMERGENCIA: (f"{LEI}, art. 75, VIII, e § 6º (emergência, até 1 ano, sem prorrogar)", f"{LEI}, art. 72 (papéis da compra direta)",
                                 "Decreto municipal 832/2023, art. 4º, § 2º, IV (na emergência o estudo é dispensável)"),
    forma_da_compra.ATA: ()}
# O elemento da natureza da despesa que paga serviço. O 40, da informática, paga licença e serviço, e por isso não decide
DE_SERVICO = ("33", "35", "36", "37", "39")
_SEPARARIA = re.compile(r"(, | e )(?=[a-zà-ú])")
_NATUREZA = re.compile(r"[34]\d{3}(\d{2})")
_PARECE_SERVICO = re.compile(r"(?:(?:contratacao|prestacao|execucao|realizacao|empresa|servicos?|de|do|da|para|com)\s+)*(?:servicos?|manutencao|locacao|aluguel|consultoria|assessoria|auditoria|treinamento|capacitacao|"
                             r"cursos?|oficinas?|palestras?|transporte|limpeza|lavagem|consertos?|reparos?|projetos?|pareceres|parecer|exames?|monitoramento|mapeamento)\b")
POR_TEMPO = ("hora", "diaria", "mes", "plantao", "servico")          # a unidade que só serviço tem
DO_FABRICANTE = f"{LEI}, art. 41, I (quando se pode indicar o fabricante)"
DO_REGISTRO = f"{LEI}, arts. 82 a 86, e Decreto municipal 846/2023, com a redação do Decreto 1.799/2025 (registro de preços)"


def _dia(iso: Any) -> str:
    return date.fromisoformat(str(iso)[:10]).strftime("%d/%m/%Y")


def _limpo(texto: Any) -> str:
    return " ".join(str(texto or "").split()).rstrip(" .")


def _um(valor: Any) -> str:
    """O preço de uma unidade: dois algarismos depois da vírgula, e mais só quando o preço os tem."""
    inteiro, _, resto = regras_do_edital.preco(float(valor)).partition(",")
    return f"{inteiro},{resto[:2]}{resto[2:].rstrip('0')}"


def _dito(valor: str, um: Mapping[str, Any], origem: str = PEDIDO) -> str:
    """O valor com a origem ao lado. O que ninguém confirmou leva a frase que o conversor lê como sugestão."""
    if um.get("confirmado"):
        return f"{valor} {origem}"
    de_onde = _limpo(_limpo(um.get("origem")).split(". ")[0].replace("(", "").replace(")", "")) or "sugestão do sistema"
    return f"{valor} (sugestão: {de_onde[:1].lower() + de_onde[1:]}, e a secretaria ainda não confirmou)"


def _numero(valor: Any) -> int | float:
    n = Decimal(str(valor))
    return int(n) if n == n.to_integral_value() else float(n)


def e_servico(compra: Mapping[str, Any]) -> bool:
    """O que se compra é serviço, e não produto: a lei pede outras partes no termo. Vale o tipo do Catálogo Federal. No item sem código, vale a natureza da dotação e, sem ela, o começo do que a
    pessoa escreveu ou a unidade. Com um produto no pedido, a compra é de produto."""
    sem_tipo = [i for i in compra["itens"] if not i["tipo"]]
    if not sem_tipo or any(i["tipo"] == "material" for i in compra["itens"]):
        return all(i["tipo"] == "servico" for i in compra["itens"])
    lidos = [codigo_da_dotacao.ler(c) for c in verba_da_compra.codigos(compra["pedido"].get("dotacao"))]
    natureza = _NATUREZA.match(lidos[0].natureza) if lidos and lidos[0] else None
    elemento = natureza[1] if natureza else ""
    if elemento in (*complemento_do_pedido.DE_MATERIAL, *DE_SERVICO):
        return elemento in DE_SERVICO
    return all(_PARECE_SERVICO.match(simples(i["texto"])) or simples(i["unidade"] or "") in POR_TEMPO for i in sem_tipo)


def _codigo(item: Mapping[str, Any]) -> dict[str, str]:
    return {"codigo_do_catalogo_federal": f"{item['codigo']}", "descricao_do_catalogo_federal": item["descricao"] or VAZIO} if item.get("codigo") else {"codigo_do_catalogo_federal": VAZIO}


def _fabricante(texto: str, servico: bool) -> dict[str, str]:
    """O fabricante só se escolhe no que se compra. O nome que aparece num serviço, como em "manutenção de impressora HP", é o do bem que a prefeitura já tem."""
    achado = None if servico else fabricante_no_pedido.achar(texto)
    return {"fabricante_ou_modelo" if achado.escolhe else "cita_o_fabricante": achado.nome} if achado else {}


def _entrega(e: Mapping[str, Any], servico: bool) -> dict[str, str]:
    if not e:
        return dict.fromkeys(("endereco", "numero_de_entregas", "intervalo_entre_entregas", "prazo_de_entrega_ou_inicio"), VAZIO)
    partes, dias = int(e.get("partes") or 1), int(e.get("prazo_dias") or 0)
    prazo = f"{dias} {('dia útil' if e.get('prazo_uteis') else 'dia corrido') if dias == 1 else ('dias úteis' if e.get('prazo_uteis') else 'dias corridos')}"
    prazo += " para começar, contados da ordem de serviço" if servico else ", contados da ordem de fornecimento"
    return {"endereco": _dito(_limpo(e["endereco"]), e) if e.get("endereco") else VAZIO,
            "numero_de_entregas": f"{partes} {PEDIDO}",
            "intervalo_entre_entregas": f"{e['cada_dias']} dias {PEDIDO}" if partes > 1 and e.get("cada_dias") else VAZIO if partes > 1 else NAO_SE_APLICA,
            "prazo_de_entrega_ou_inicio": _dito(prazo, e) if dias else VAZIO}


def _tamanhos(variacoes: Sequence[Mapping[str, Any]], itens: Sequence[Mapping[str, Any]]) -> str:
    ordem = {i["id"]: n for n, i in enumerate(itens, start=1)}
    ditas = [f"item {ordem[v['item_id']]}, por {v['nome']}: " + (_dito(", ".join(f"{x['nome']} | {complemento_do_pedido._numero_br(x['quantidade'])}" for x in v["partes"]), v) if v.get("partes") else VAZIO)
             for v in variacoes if v["item_id"] in ordem and (v.get("partes") or not v.get("confirmado"))]
    return ". ".join(ditas) or NAO_SE_APLICA


def _dotacao(d: Mapping[str, Any]) -> str:
    if d.get("registro_de_precos"):
        return _dito("registro de preços", d)
    ditas, sem_fonte = [], False
    for lido in filter(None, map(codigo_da_dotacao.ler, verba_da_compra.codigos(d))):
        conta = ".".join(x for x in (lido.unidade, lido.funcao, lido.subfuncao, lido.programa, lido.acao) if x)
        ditas.append(conta + (f", natureza {lido.natureza}" if lido.natureza else "") + (f", fonte {lido.fonte}" if lido.fonte else ""))
        sem_fonte = sem_fonte or not lido.fonte
    return _dito(" e ".join(ditas), d) + (". A fonte do dinheiro é VAZIO" if sem_fonte else "") if ditas else VAZIO


def _medidas(objeto: Mapping[str, Any] | None) -> str:
    return ". ".join(f"item {m['item']}, {m['nome']} | " + _dito(_limpo(m["vale"]), {"confirmado": m["origem"] == medidas_do_preco.DA_PESSOA, "origem": m["origem"]})
                     for m in medidas_do_preco.valendo(objeto)) or VAZIO


def _do_pedido(compra: Mapping[str, Any], servico: bool) -> dict[str, Any]:
    p, pedido = compra["processo"], compra["pedido"]
    motivo = pedido.get("motivo") or {}
    ditos = {"motivo": motivo, "entrega": pedido.get("entrega") or {}, "plano anual": pedido.get("linha_do_plano") or {}, "dotação": pedido.get("dotacao") or {}}
    faltam = [nome for nome, um in ditos.items() if not um.get("confirmado")]
    return {"secretaria": f"{p['secretaria']} {CADASTRO}", "codigo_da_secretaria": p["secretaria_slug"],
            "itens": [{"numero": n, "texto": _limpo(i["texto"]), "quantidade": _numero(i["quantidade"]), "unidade": i["unidade"] or "unidade", **_codigo(i), **_fabricante(_limpo(i["texto"]), servico)} for n, i in enumerate(compra["itens"], start=1)],
            "motivo": _dito(_limpo(motivo["motivo"]) + ("." if motivo.get("confirmado") else ""), motivo) if motivo.get("motivo") else VAZIO,
            "data_em_que_precisa": _dito(_dia(motivo["data"]), motivo) if motivo.get("data") else VAZIO,
            "prioridade": _dito(motivo["prioridade"], motivo) if motivo.get("prioridade") else VAZIO,
            "depende_de_outro_pedido": (_dito(f"sim, do pedido {motivo['vinculo']}" if motivo.get("vinculo") else "não", motivo)) if motivo.get("confirmado") else VAZIO,
            **_entrega(ditos["entrega"], servico), "tamanhos": _tamanhos(pedido.get("variacoes") or [], compra["itens"]), "dotacao": _dotacao(ditos["dotação"]),
            "medidas_que_mudam_o_preco": _medidas(compra.get("objeto")), "confirmado_pelo_servidor": "não, falta confirmar: " + ", ".join(faltam) if faltam else "sim"}


def _um_preco(p: Mapping[str, Any]) -> str:
    if "anexo" in p or p.get("fonte") == "Resposta da empresa":          # o nome da empresa fica na tabela da pesquisa, e não vai para quem escreve
        return f"{_um(p['vale'])}, resposta de empresa ao pedido de preço, em {_dia(p['dia'])}"
    era = f", que era {_um(p['preco'])} e foi corrigido pelo IPCA" if p.get("conta") else ""
    onde = "/".join(x for x in (p.get("cidade"), p.get("uf")) if x)
    return f"{_um(p['vale'])}{era}, compra pública de {_limpo(p.get('orgao')) or 'órgão sem nome'}{f', {onde}' if onde else ''}, em {_dia(p['dia'])}, {p['fonte']}"


def _dos_precos(pesquisa: Mapping[str, Any] | None) -> dict[str, Any]:
    itens = (pesquisa or {}).get("itens") or []
    usados = [[x for x in (*i["precos"], *i["cotacoes"]) if x["usa"]] for i in itens]
    poucos = [(n, i) for n, i in enumerate(itens, start=1) if i["falta"] != "sem_pesquisa" and i["valem"] < 3]
    # a compra só tem total quando todo item tem preço. A soma sem um deles seria um número errado
    fechado = bool(itens) and all(i["total"] is not None and not i.get("espera") for i in itens)
    return {"por_item": [{"numero": n, "valor_de_um": f"{_um(i['unitario'])} {PRECOS}" if i["unitario"] is not None else VAZIO,
                          "total": f"{regras_do_edital.reais(float(i['total']))} {PRECOS}" if i["total"] is not None else VAZIO, "quantos_precos": i["valem"]} for n, i in enumerate(itens, start=1)],
            "total_da_compra": f"{regras_do_edital.reais(float(pesquisa['total']))} {PRECOS}" if fechado and pesquisa else VAZIO,
            "fontes": " ".join([*(f"Item {n}: {'. '.join(map(_um_preco, dele)) or VAZIO}." for n, dele in enumerate(usados, start=1)), f"O valor de cada item é a mediana dos preços dele. {PRECOS}"])
            if any(usados) else VAZIO,
            "justificativa_com_menos_de_3": NAO_SE_APLICA if itens and not poucos else
            " ".join(f"Item {n}: {_limpo(i['justificativa'])}." for n, i in poucos) if poucos and all(i["justificativa"].strip() for _, i in poucos) else VAZIO}


def _do_plano(linha: Mapping[str, Any]) -> dict[str, str]:
    if linha.get("fora_do_plano") and linha.get("confirmado"):
        return {"linha": f"não está no plano {PEDIDO}", "valor_e_data_da_linha": NAO_SE_APLICA}
    if linha.get("no_plano") and linha.get("confirmado"):          # a página pergunta só se está no plano. O número da linha nem a lei nem o decreto pedem
        return {"linha": f"Está no plano anual de contratações. O número da linha é VAZIO. {PEDIDO}", "valor_e_data_da_linha": VAZIO}
    if not linha.get("numero"):
        return {"linha": VAZIO, "valor_e_data_da_linha": VAZIO}
    partes = [str(linha["ano"]), f"item {linha['numero']}", _limpo(linha.get("classe")).lower(), _limpo(linha.get("secretaria"))]
    valor = [f"{regras_do_edital.reais(float(linha['valor']))}" if linha.get("valor") else "", f"para {_dia(linha['data'])}" if linha.get("data") else ""]
    return {"linha": _dito(" | ".join(x for x in partes if x), linha), "valor_e_data_da_linha": f"{', '.join(x for x in valor if x)} {PLANO}" if any(valor) else VAZIO}


def _normas(compra: Mapping[str, Any], forma: str, registro: bool, servico: bool, poucos: bool, dia: date) -> list[str]:
    sem_estudo, teto = estudo_dispensado.no_lugar_do_estudo(compra), regras_do_edital.limite_da_micro_empresa(dia)[0]
    saem = [*SEMPRE, f"Lei Complementar 123/2006, art. 48 (pequena empresa, item de até {regras_do_edital.reais(teto)} em {dia.year})", *DA_FORMA_A_NORMA[forma]]
    if forma == forma_da_compra.DISPENSA:
        valor, ato, inciso = forma_da_compra.limite(compra, dia.year)
        saem.append(f"{LEI}, art. 75, {inciso}, com o limite de {regras_do_edital.reais(float(valor))}, que vale em {dia.year}" + (f" ({ato})" if ato else ""))
    if sem_estudo and estudo_dispensado.chave(compra) and not estudo_dispensado.dispensavel(compra):
        saem.append(SEM_ESTUDO.format("III"))
    elif sem_estudo and forma in (forma_da_compra.DISPENSA, forma_da_compra.UNICO):
        saem.append(SEM_ESTUDO.format("I"))
    return saem + [norma for vale, norma in (
        (registro or forma == forma_da_compra.ATA, DO_REGISTRO), (not servico, f"{LEI}, art. 40, § 1º (o que se soma na compra de produto)"),
        (any("fabricante_ou_modelo" in _fabricante(_limpo(i["texto"]), servico) for i in compra["itens"]), DO_FABRICANTE),
        (compra.get("de_informatica"), "Decreto municipal 1.379/2024 (compra de informática)"), (poucos, "Decreto municipal 826/2023, art. 6º, § 6º (menos de três preços)")) if vale]


def _regulado(compra: Mapping[str, Any], dia: date) -> str:
    """A tabela acha o objeto pelas palavras do pedido e às vezes erra: "antena de 5 estágios" casa com estagiário. Por isso a exigência vai como sugestão, e não como fato.
    Quem escreve separa uma exigência da outra pela vírgula, e a frase da tabela tem vírgula no meio. A marca escrita_da_compra.NAO_SEPARA a mantém inteira, e o conversor a tira."""
    dela = {**compra["processo"], **compra}
    if objeto_regulado.sem_exigencia(dela):
        return NAO_SE_APLICA
    ditas = ". ".join(f"{_limpo(x['exigencia'])}: {_limpo(x['medida'])}, {x['norma']} {DA_TABELA}" for x in objeto_regulado.exigencias(dela, dia))
    return _SEPARARIA.sub(rf"\1{escrita_da_compra.NAO_SEPARA}", ditas) or VAZIO


def _estudo(compra: Mapping[str, Any], forma: str) -> str:
    if not estudo_dispensado.no_lugar_do_estudo(compra):
        return "feito nesta compra e aprovado" if estudo_dispensado.aprovado(compra) else "não existe ainda. O agente escreve o estudo desta compra antes do termo"
    if estudo_dispensado.dispensavel(compra):          # na emergência ninguém aprova a justificativa, porque o decreto não pede
        return f"não feito, porque a compra é de emergência. A aprovação da justificativa {NAO_SE_APLICA}"
    if estudo_dispensado.chave(compra):
        dito = "reaproveitado do estudo de uma compra anterior"
    else:
        dito = "dispensado, com justificativa: " + (_limpo(estudo_dispensado.porque_da_pessoa(compra)) or ("não há outra solução para comparar" if forma == forma_da_compra.UNICO else "a solução já está definida"))
    sim = next((a for a in reversed(compra["andamentos"]) if a["etapa"] == estudo_dispensado.ETAPA), None) if estudo_dispensado.sem_estudo_novo(compra) else None
    return f"{dito}. " + (f"A autoridade aprovou a justificativa em {_dia(sim['feito_em'])}" if sim else "A aprovação da autoridade é VAZIO")


def _da_parecida(p: Mapping[str, Any] | None) -> dict[str, str]:
    """A compra que serve de modelo, com o nome dela antes da primeira vírgula, que é como o texto a cita."""
    if not p or not p.get("objeto"):
        return {"compra": VAZIO, "o_que_ela_tem_de_diferente": VAZIO}
    numero = f"{_limpo(p['numero_da_compra'])}/{p['ano_da_compra']}" if p.get("numero_da_compra") and p.get("ano_da_compra") else ""
    nome = f"{_limpo(p['modalidade_nome']).split(' - ')[0]} {numero}" if numero and p.get("modalidade_nome") else f"Compra de {_limpo(p.get('orgao')).replace(',', '') or 'outro órgão'}"
    saem = {"compra": ", ".join(x for x in (nome, f"processo {_limpo(p['processo'])}" if p.get("processo") else "", _limpo(p["objeto"])) if x)}
    if p.get("publicada_em"):
        saem["data_dela"] = _dia(p["publicada_em"])
    return {**saem, "orgao": _limpo(p.get("orgao")) or VAZIO, "documento_dela": p.get("link_do_portal") or VAZIO,
            "o_que_ela_tem_de_diferente": f"O valor estimado dela era {regras_do_edital.reais(p['valor_estimado'])}" if p.get("valor_estimado") else VAZIO}


def _respondidas(ficha: Mapping[str, Any]) -> list[dict[str, str]]:
    """O que já foi respondido, em palavras. A resposta que só escolhe uma opção, sem lugar no texto, sai com o texto da pergunta, enquanto ela estiver na ficha."""
    perguntas = {q["id"]: q for tipo in NA_ORDEM for q in escrita_da_compra.da_ficha(ficha, tipo)["perguntas"]}
    saem: list[dict[str, str]] = []
    for numero, r in (ficha.get("respostas") or {}).items():
        saem += [{"dado": nome, "resposta": texto} for nome, texto in (r.get("valores") or {}).items() if texto]
        q = perguntas.get(numero)
        if not r.get("valores") and q and (n := escrita_da_compra.opcao_da_resposta(q, r)) is not None:
            saem.append({"dado": q["texto"], "resposta": q["opcoes"][n]["rotulo"]})
    return saem


def montar(compra: Mapping[str, Any], *, tipo: str, dia: date, pesquisa: Mapping[str, Any] | None = None, parecida: Mapping[str, Any] | None = None,
           ficha: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """A entrada no molde. `compra` é a de compra_em_andamento.ler, `pesquisa` a de pesquisa_de_precos.ler, e `dia` o do começo do documento: é por ele que se escolhem o limite e a norma."""
    vale = forma_da_compra.da_compra(compra, dia.year)
    forma, servico = vale["forma"], e_servico(compra)
    registro = forma == forma_da_compra.LICITACAO and bool((compra["pedido"].get("dotacao") or {}).get("registro_de_precos"))
    nome, base = FORMAS[forma]
    if forma == forma_da_compra.DISPENSA:
        base += forma_da_compra.limite(compra, dia.year)[2]
    precos, cargo = _dos_precos(pesquisa), (compra.get("quem_elabora") or {}).get(tipo, {}).get("cargo")
    respondidas = _respondidas(ficha or {})
    return {"data_da_compra": dia.strftime("%d/%m/%Y"), "documento_pedido": "termo" if estudo_dispensado.no_lugar_do_estudo(compra) else "estudo e termo",
            "forma_da_compra": f"{nome}{', com registro de preços' if registro else ''} {DA_FORMA}", "base_legal": f"{base}{', e arts. 82 a 86' if registro else ''} {DA_FORMA}",
            "pedido": _do_pedido(compra, servico), "arquivos_anexados": VAZIO, "compra_parecida": _da_parecida(parecida), "precos": precos,
            "plano_anual": _do_plano(compra["pedido"].get("linha_do_plano") or {}),
            "lei": {"normas_na_data_da_compra": _normas(compra, forma, registro, servico, any(i["quantos_precos"] < 3 for i in precos["por_item"]), dia), "objeto_regulado": _regulado(compra, dia)},
            "alem_das_seis": {"estudo_da_mesma_compra": _estudo(compra, forma), "quem_elabora": f"{_limpo(cargo)} {CADASTRO}" if cargo else VAZIO,
                              **({"motivo_da_forma": f"{_limpo(vale['motivo'])} {DA_FORMA}"} if vale["motivo"] else {})},
            **({"respostas_ja_dadas": respondidas} if respondidas else {})}


def _por_extenso(partes: Sequence[Mapping[str, Any]]) -> str:
    """O documento escrito, em texto corrido, com cada tabela no lugar dela."""
    return "\n\n".join(x for p in partes for x in (f"{p['ordem']}. {p['titulo']}", escrita_da_compra.por_extenso(p)) if x)


def _a_parecida(con: db.Conexao, usuario_id: int, processo_id: int) -> tuple[dict[str, Any] | None, str, str | None]:
    """(a compra parecida, o termo dela, a chave quando ela é de outro órgão)."""
    lido = compras_para_escolher.modelo(con, usuario_id, processo_id, tipo=TERMO)
    escolha = lido["escolha"]
    if not escolha or escolha["origem"] == compras_para_escolher.SEM_MODELO:
        return None, "", None
    da_base = con.execute("SELECT orgao, numero_da_compra, ano_da_compra, processo, modalidade_nome, valor_estimado, publicada_em, link_do_portal FROM compra_publicada_do_orgao WHERE chave_origem = %s",
                          (escolha["chave_compra"],)).fetchone()
    texto = "\n\n".join(p["texto"] for p in lido["partes"] if p["vale"] and p["texto"])
    return {**escolha, **(da_base or {})}, texto, escolha["chave_compra"] if escolha["origem"] == compras_para_escolher.OUTRO_ORGAO else None


def entrada(con: db.Conexao, usuario_id: int, processo_id: int, *, tipo: str) -> dict[str, Any]:
    """O pacote de quem escreve o documento. Só lê."""
    if not escrita_da_compra.versao():
        raise CompraInvalida(DESLIGADA)
    if tipo not in NA_ORDEM:
        raise CompraInvalida(f"o documento tem de ser um destes: {', '.join(NA_ORDEM)}")
    compra = compra_em_andamento.ler(con, usuario_id, processo_id)
    if compra is None:
        raise CompraInvalida(FORA_DO_ALCANCE)
    if not obra.o_sistema_escreve(compra, tipo):
        raise CompraInvalida(obra.SO_A_ENGENHARIA)
    pesquisa = pesquisa_de_precos.ler(con, usuario_id, processo_id, procura=False)
    parecida, texto, de_fora = _a_parecida(con, usuario_id, processo_id)
    do_estudo = compra["documentos"].get(ESTUDO) if tipo == TERMO and not estudo_dispensado.no_lugar_do_estudo(compra) else None
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        ficha, _ = troca_do_dado.ler_ficha(v, processo_id)
        verba = {"um": dotacao_da_compra.de_agora(v, processo_id), "valores": dotacao_da_compra.valores_para_guardar(v, processo_id)}
        partes = [verba_da_compra.parte_na_tela(dict(p), verba["um"]) for p in v.execute(documentos_do_processo.PARTES_DE_AGORA, (do_estudo["id"],)).fetchall()] if do_estudo and do_estudo["estado"] == "pronto" else []
    documento = compra["documentos"].get(tipo)
    dia = date.fromisoformat((documento["comecou_em"] if documento else db.agora_iso())[:10])
    return {"caso": f"compra {processo_id}", "entrada": montar(compra, tipo=tipo, dia=dia, pesquisa=pesquisa, parecida=parecida, ficha=ficha), "texto_da_parecida": texto, "parecida_de_fora": de_fora,
            "texto_do_anexo": "", "verba": {"um": verba["um"] and {k: verba["um"][k] for k in ("valor", "confirmado")}, "valores": verba["valores"]}, "texto_do_estudo": _por_extenso(partes), "perguntas_do_estudo": escrita_da_compra.da_ficha(ficha, ESTUDO)["perguntas"] if partes else [],
            "respostas": ficha.get("respostas") or {}}
