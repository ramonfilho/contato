"""A leitura por IA das linhas do plano que a comparação não ligou com certeza, 18/12/2026 (passo 13, segunda metade).

Entrada: as linhas do plano, a ligação feita por contato/ligacao_do_plano.py e uma função `chamar` que o chamador passa.
Processamento: para cada linha sem ligação certa que tenha candidato, monta o pedido (a linha e até 5 candidatos,
compras e contratos do mesmo ano, com a secretaria não contrária e o valor até 110% da linha, os de mais palavras em
comum primeiro), pede a resposta estruturada {"veredito": "certo" | "duvida" | "nenhum", "candidato": número, "motivo":
texto}, confere o JSON e vira Ligacao com como = "modelo": certo vira ligação certa, dúvida vira dúvida, nenhum não grava
nada. Compra julgada certa leva junto o contrato que a fonte ligou a ela pelo identificador, como na comparação.
Saída: o ResultadoDaLigacao com as ligações novas, e quantas linhas foram lidas, puladas, sem candidato e com resposta
inválida. A primeira falha da chamada (teto de gasto estourado, API fora) para a leitura e devolve o que já foi lido.

Este arquivo não chama modelo nenhum. `chamar(documento, entrada, bloco_fixo)` devolve um objeto com o texto da resposta
(`.texto`). Em produção ela é `chamada_pelo_gateway`, que usa contato/modelo.py (`chamar` com `registro=`), e o registro
de cada chamada é o RegistroDoPiloto de contato/chamadas_de_ia.py (PR 153), com passo PASSO e o documento da linha. O
modelo vem da configuração da instância, nunca daqui. A seção que a instância precisa, em instancias/compras.toml:

    [modelo.tarefas.ligar_plano]
    modelo = "claude-haiku-5-5"   # o modelo barato de leitura do desenho
    max_tokens = 1024
    esforco = "low"
    tipo = "leitura"

Nada aqui leva o nome de uma cidade: o órgão e a secretaria são dado da linha.
"""
from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from contato import ligacao_do_plano as lig
from contato.ligacao_do_plano import Alvo, Ligacao, ResultadoDaLigacao

PASSO = "ligar_plano"
TAREFA = "ligar_plano"
CANDIDATOS_POR_LINHA = 5
TAMANHO_DO_OBJETO = 400           # letras do objeto que vão no pedido
VEREDITOS = ("certo", "duvida", "nenhum")
CARACTERES_POR_TOKEN = 3.0        # estimativa para português sem o contador do modelo: 3 letras por token (conservadora)
TOKENS_DA_RESPOSTA = 120          # {"veredito", "candidato", "motivo"} com o motivo em uma frase

BLOCO_FIXO = (
    "Você liga uma linha do plano anual de contratações de uma prefeitura às compras publicadas e aos contratos assinados "
    "que podem ter nascido dela. Você recebe a linha e uma lista numerada de candidatos. A linha do plano costuma ser uma "
    "categoria ampla, e a compra ou o contrato é um objeto específico dentro dela.\n"
    "Responda só com um JSON: {\"veredito\": \"certo\" | \"duvida\" | \"nenhum\", \"candidato\": número da lista ou null, "
    "\"motivo\": uma frase}.\n"
    "- certo: o candidato é com clareza a contratação que a linha planejou (mesma secretaria, objeto dentro da categoria da "
    "linha e valor compatível).\n"
    "- duvida: algum candidato pode ser, mas falta prova. Diga qual e o que falta.\n"
    "- nenhum: nenhum candidato serve. Use null em candidato.\n"
    "Use só o que está no pedido. Na dúvida, responda duvida, nunca certo."
)


class RespostaInvalida(ValueError):
    """A resposta do modelo não é o JSON pedido. A linha fica como estava."""


@dataclass
class Veredito:
    veredito: str
    candidato: int | None
    motivo: str


@dataclass
class RelatorioDaLeitura:
    lidas: int = 0
    puladas_ja_certas: int = 0
    sem_candidato: int = 0
    respostas_invalidas: int = 0
    certo: int = 0
    duvida: int = 0
    nenhum: int = 0
    parou_por: str | None = None
    ligacoes: list[Ligacao] = field(default_factory=list)


# ---------------------------------------------------------------------------------------------------------
# Os candidatos e o pedido.

def candidatos_para_leitura(linha: Mapping[str, Any], alvos: Iterable[Alvo], quantos: int = CANDIDATOS_POR_LINHA) -> list[Alvo]:
    """Os melhores `quantos` alvos do mesmo ano para a linha: sem secretaria contrária, até 110% do valor da linha e com ao
    menos uma palavra do texto da linha no objeto. Ordem: secretaria igual primeiro, depois mais palavras em comum, depois
    valor mais perto do da linha."""
    raizes = lig.raizes_do_texto(lig._texto_da_linha(linha))
    if not raizes:
        return []
    valor = linha.get("valor_total")
    classificados = []
    for alvo in alvos:
        if lig._ano_de(alvo.data) != linha["ano"]:
            continue
        secretaria = lig.comparar_secretarias(linha.get("unidade_requisitante"), alvo.unidade)
        if secretaria == "outra":
            continue
        if valor and alvo.valor and alvo.valor > valor * lig.TETO_DE_VALOR:
            continue
        em_comum = raizes & lig.raizes_do_texto(alvo.objeto)
        if not em_comum:
            continue
        distancia = abs(math.log((alvo.valor or valor or 1) / valor)) if valor and alvo.valor else 99.0
        classificados.append(((secretaria == "mesma", len(em_comum), -distancia), alvo))
    classificados.sort(key=lambda par: par[0], reverse=True)
    return [alvo for _, alvo in classificados[:quantos]]


def montar_pedido(linha: Mapping[str, Any], candidatos: Sequence[Alvo]) -> str:
    """O texto do pedido: a linha e a lista numerada de candidatos, em JSON."""
    return json.dumps({
        "linha_do_plano": {
            "secretaria": (linha.get("unidade_requisitante") or "").strip() or "não informada",
            "descricao": linha.get("descricao"), "classe": linha.get("classe_nome"), "grupo": linha.get("grupo_contratacao"),
            "valor": linha.get("valor_total"), "data_desejada": linha.get("data_desejada"),
        },
        "candidatos": [
            {"numero": n, "tipo": a.tipo, "secretaria": a.unidade or "não informada", "objeto": (a.objeto or "")[:TAMANHO_DO_OBJETO],
             "valor": a.valor, "data": (a.data or "")[:10]}
            for n, a in enumerate(candidatos, start=1)
        ],
    }, ensure_ascii=False)


def ler_resposta(texto: str, quantos_candidatos: int) -> Veredito:
    """Confere a resposta: JSON com veredito, candidato e motivo. Certo ou dúvida exigem um candidato da lista."""
    try:
        dados = json.loads(texto.strip())
    except (ValueError, AttributeError) as erro:
        raise RespostaInvalida("a resposta não é JSON") from erro
    if not isinstance(dados, dict) or set(dados) != {"veredito", "candidato", "motivo"}:
        raise RespostaInvalida("a resposta tem de ter só veredito, candidato e motivo")
    veredito, candidato, motivo = dados["veredito"], dados["candidato"], dados["motivo"]
    if veredito not in VEREDITOS:
        raise RespostaInvalida(f"veredito fora de {list(VEREDITOS)}")
    if not isinstance(motivo, str) or not motivo.strip():
        raise RespostaInvalida("o motivo é obrigatório")
    if veredito == "nenhum":
        if candidato is not None:
            raise RespostaInvalida("nenhum não leva candidato")
        return Veredito(veredito, None, motivo.strip())
    if isinstance(candidato, bool) or not isinstance(candidato, int) or not 1 <= candidato <= quantos_candidatos:
        raise RespostaInvalida("o candidato tem de ser um número da lista")
    return Veredito(veredito, candidato, motivo.strip())


# ---------------------------------------------------------------------------------------------------------
# A leitura.

def ler_as_linhas(linhas: Sequence[Mapping[str, Any]], comparacao: ResultadoDaLigacao, compras: Iterable[Alvo],
               contratos: Iterable[Alvo], chamar: Callable[[str, str, str], Any], modelo: str | None = None,
               ja_lidas: Iterable[tuple[str, int]] = ()) -> tuple[ResultadoDaLigacao, RelatorioDaLeitura]:
    """Pede o veredito do modelo para cada linha sem ligação certa que tenha candidato. `chamar(documento, entrada,
    bloco_fixo)` é a porta do modelo (e a gravação de cada chamada está nela). `ja_lidas` são as linhas que já têm leitura
    e não são pedidas de novo. Devolve a ligação com as ligações do modelo somadas e o relatório."""
    compras, contratos = list(compras), list(contratos)
    alvos = {(a.tipo, a.fonte, a.chave): a for a in (*compras, *contratos)}
    por_compra: dict[str, list[Alvo]] = {}
    for contrato in contratos:
        if contrato.chave_da_compra:
            por_compra.setdefault(contrato.chave_da_compra, []).append(contrato)
    ja = set(ja_lidas)
    com_certa = {(l.id_pca, l.numero_item) for l in comparacao.ligacoes if l.situacao == "certa"}
    relatorio = RelatorioDaLeitura()
    for linha in linhas:
        chave = (linha["id_pca"], linha["numero_item"])
        if chave in com_certa or chave in ja:
            relatorio.puladas_ja_certas += chave in com_certa
            continue
        candidatos = candidatos_para_leitura(linha, alvos.values())
        if not candidatos:
            relatorio.sem_candidato += 1
            continue
        documento = f"{linha['id_pca']}#{linha['numero_item']}"
        try:
            resposta = chamar(documento, montar_pedido(linha, candidatos), BLOCO_FIXO)
        except Exception as erro:  # noqa: BLE001 - a primeira falha (teto, API fora, registro) para a leitura
            relatorio.parou_por = f"{documento}: {type(erro).__name__}"
            break
        relatorio.lidas += 1
        try:
            v = ler_resposta(getattr(resposta, "texto", resposta), len(candidatos))
        except RespostaInvalida:
            relatorio.respostas_invalidas += 1
            continue
        setattr(relatorio, v.veredito, getattr(relatorio, v.veredito) + 1)
        if v.veredito == "nenhum":
            continue
        alvo = candidatos[v.candidato - 1]
        situacao = "certa" if v.veredito == "certo" else "duvida"
        motivo = {"motivo": v.motivo, "veredito": v.veredito, "modelo": modelo, "tarefa": TAREFA, "candidato": v.candidato}
        relatorio.ligacoes.append(Ligacao(linha["id_pca"], linha["numero_item"], alvo.tipo, alvo.chave, alvo.fonte,
                                          situacao, "modelo", 0, motivo))
        if alvo.tipo == "compra":
            for contrato in por_compra.get(alvo.chave, []):
                relatorio.ligacoes.append(Ligacao(linha["id_pca"], linha["numero_item"], "contrato", contrato.chave,
                                                  contrato.fonte, situacao, "identificador", 4 if situacao == "certa" else 1,
                                                  {"pela_compra": alvo.chave, "situacao_da_compra": situacao}))
    todas = _sem_repetir([*comparacao.ligacoes, *relatorio.ligacoes])
    return ResultadoDaLigacao(todas, lig._estados(linhas, todas)), relatorio


def _sem_repetir(ligacoes: Iterable[Ligacao]) -> list[Ligacao]:
    """A chave da tabela é (linha, tipo, chave, fonte): se a comparação e o modelo falam do mesmo alvo, vale a mais forte."""
    por_chave: dict[tuple, Ligacao] = {}
    for l in ligacoes:
        chave = (l.id_pca, l.numero_item, l.tipo_alvo, l.chave_alvo, l.fonte_do_alvo)
        atual = por_chave.get(chave)
        if atual is None or lig._ordem(l) > lig._ordem(atual):
            por_chave[chave] = l
    return list(por_chave.values())


def chamada_pelo_gateway(cfg: Any, registro_de: Callable[[str], Any], gateway: Any = None,
                         tarefa: str = TAREFA) -> Callable[[str, str, str], Any]:
    """A `chamar` de produção: a porta única do modelo (contato/modelo.py) com a tarefa `tarefa` da instância, gravando cada
    chamada no registro que `registro_de(documento)` devolve (um RegistroDoPiloto com passo PASSO e esse documento, do
    PR 153). `gateway` é o módulo de contato/modelo.py, trocado no teste."""
    def chamar(documento: str, entrada: str, bloco_fixo: str) -> Any:
        porta = gateway
        if porta is None:
            from contato import modelo as porta
        return porta.chamar(cfg, tarefa, entrada, bloco_fixo=bloco_fixo, registro=registro_de(documento))
    return chamar


# ---------------------------------------------------------------------------------------------------------
# O custo.

def tokens_estimados(texto: str) -> int:
    return math.ceil(len(texto) / CARACTERES_POR_TOKEN)


def estimar_custo(pedidos: Sequence[str], modelo: str, precos: Mapping[str, Any], bloco_fixo: str = BLOCO_FIXO,
                  tokens_da_resposta: int = TOKENS_DA_RESPOSTA) -> dict[str, Any]:
    """O custo de ler `pedidos` (um por linha) com `modelo`, no preço normal e no de lote, pela tabela de preços do piloto
    (contato/precos_modelo.json do PR 153, em dólares por milhão de tokens). Entrada de cada chamada = bloco fixo + pedido,
    sem desconto de cache (o cache só baixaria o número). Os tokens são estimados por letras (CARACTERES_POR_TOKEN)."""
    entrada = [tokens_estimados(bloco_fixo) + tokens_estimados(p) for p in pedidos]
    tabela = (precos.get("modelos") or {}).get(modelo)
    if not tabela:
        return {"modelo": modelo, "na_tabela": False, "chamadas": len(pedidos)}
    maior = max(entrada, default=0)
    faixa = next(f for f in tabela["faixas"] if f["ate_tokens_prompt"] is None or maior <= f["ate_tokens_prompt"])
    total_in, total_out = sum(entrada), tokens_da_resposta * len(pedidos)
    normal = (total_in * faixa["entrada"] + total_out * faixa["saida"]) / 1_000_000
    em_lote = (total_in * faixa["lote_entrada"] + total_out * faixa["lote_saida"]) / 1_000_000
    return {"modelo": modelo, "na_tabela": True, "chamadas": len(pedidos), "tokens_de_entrada": total_in,
            "tokens_de_saida": total_out, "custo_normal_usd": round(normal, 4), "custo_em_lote_usd": round(em_lote, 4)}
