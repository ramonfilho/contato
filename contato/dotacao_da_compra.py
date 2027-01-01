"""A verba da compra (a dotação) mora num campo só, e todo documento lê dali (28/12/2026, com o campo único de 31/12/2026).

Para que serve: na prova no ar a CCOAF respondeu que não havia dinheiro, a pessoa trocou o código em duas partes da requisição, e a tabela que se assina continuou com o velho. O programa passou a procurar
o código em cada texto, e três conferências acharam escritas que escapavam. Por isso ninguém mais troca a verba dentro do texto.
Entrada: o que está gravado no campo (complemento_do_pedido, assunto dotacao) e a parte de um documento.
O que acontece:
1- o texto guardado traz uma marca no lugar do código (contato/verba_da_compra.py). `parte_na_tela` põe o código de agora, e a tabela da Previsão de Recursos, na hora de mostrar;
2- quem escreve um código dentro do texto não grava dois: a parte fica com a marca, e a página leva ao campo, já com o código escrito. O número que parece um pedaço da verba e que o sistema não lê é
   recusado, com o texto da pessoa ainda na caixa e o caminho do campo na mensagem;
3- `trocar_verba` grava a lista nova: a pessoa troca, tira e acrescenta. A que está na lei do orçamento leva os nomes que estão nela;
4- a CCOAF diz que há dinheiro para a verba que estava na compra. Trocada depois disso, a compra volta para a requisição, com o motivo na tela, e a resposta de antes deixa de valer;
5- o termo de referência aprovado com outra verba não vai ao edital. O texto dele já diz a nova, mas a aprovação foi dada para a de antes: ele volta à secretaria e é aprovado de novo.
Saída: a verba gravada, e as partes com ela. Quem usa: contato/documentos_do_processo.py, contato/requisicao_no_banco.py, contato/compra_em_andamento.py e contato/troca_do_dado.py.
Como se prova: tests/test_dotacao_da_compra.py e tests/test_verba_da_compra.py.
"""
from __future__ import annotations

import difflib
from collections.abc import Mapping, Sequence
from typing import Any

from contato import acesso_do_piloto, complemento_do_pedido, db, etapas_da_compra, verba_da_compra
from contato.codigo_da_dotacao import achar, juntos, mesma, numeros, parece, perto
from contato.complemento_do_pedido import ComplementoInvalido

CHAVE, NOME = "dotacao", "Dotação orçamentária"
NO_CAMPO = "a verba não se escreve no texto. Ela se troca num campo só, em Trocar a verba, e todos os documentos mudam juntos"
NAO_PODE = "a verba não pode ser trocada agora por este usuário. Ela muda enquanto a compra está com quem escreve os documentos"
VOLTOU = ("A dotação {} depois de a CCOAF responder que há dinheiro, e a resposta dela vale só para o que estava escrito. A requisição já diz a dotação nova. "
          "Confira e envie de novo, para a CCOAF responder outra vez.")


class DotacaoInvalida(ValueError):
    """A correção mexe num pedaço da verba que o sistema não leu. O texto diz por quê, e nada é gravado."""


def historia(v: db.Conexao, processo_id: int) -> list[dict[str, Any]]:
    """O que o campo já guardou, do mais novo para o mais velho. O primeiro é o que vale."""
    return [g for g in complemento_do_pedido._gravadas(v, processo_id, todas=True) if g["assunto"] == CHAVE]


def de_agora(v: db.Conexao, processo_id: int) -> dict[str, Any] | None:
    return next(iter(historia(v, processo_id)), None)


def para_guardar(a: db.Conexao, processo_id: int, parte: Mapping[str, Any]) -> dict[str, Any]:
    """A parte que o sistema grava, sem código nenhum. Com o campo ainda em branco, o código do texto fica: é dele que o campo tira a sugestão."""
    dela = historia(a, processo_id)
    em_branco = not dela or not dela[0]["confirmado"] and not _dita(dela[0]["valor"])
    return dict(parte) if em_branco else verba_da_compra.parte_para_guardar(parte, [g["valor"] for g in dela])


# --- a correção que a pessoa faz no texto -------------------------------------------------------------------------------------------------------------

def _no_lugar_do_codigo(antes: str, depois: str) -> bool:
    """Se um código saiu de uma linha, nenhum entrou nela, e ficou ali um número que não estava antes: é a verba nova numa escrita que o sistema não lê. Quem só apaga a frase não deixa número."""
    a, b = antes.split("\n"), depois.split("\n")
    for tipo, de, ate, para, fim in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        velho, novo = "\n".join(a[de:ate]), "\n".join(b[para:fim])
        if tipo == "replace" and len(list(achar(novo))) < len(list(achar(velho))) and numeros(novo) - numeros(velho):
            return True
    return False


def do_texto(um: Mapping[str, Any] | None, antes: str, texto: str) -> tuple[str, list[str]]:
    """(o texto como ele fica guardado, os códigos que a pessoa escreveu nele). `antes` é o texto guardado. Sem código nenhum escrito por ela, a lista vem vazia, e só a marca toma o lugar da verba."""
    na_tela, marcado = verba_da_compra.mostrar(antes, um), verba_da_compra.marcar(texto, [um["valor"]] if um else [])
    ja_tinha = [] if um else [c.texto for c in verba_da_compra.os_codigos(antes)]          # a compra antiga, em que o código ainda mora no texto
    novos = [c.escrito for c in verba_da_compra.os_codigos(marcado) if c.texto not in ja_tinha]
    if any(c.ao_lado for c in verba_da_compra.os_codigos(marcado) if c.texto not in ja_tinha):          # o ano, o telefone ou a ficha ao lado do código: gravar o apagaria do texto dela
        raise DotacaoInvalida(NO_CAMPO)
    # os nomes da ação e da despesa que o sistema escreve depois do código podem ter número, e ele não é da verba
    nomes = [str(n) for v in verba_da_compra.lista(um["valor"] if um else None) for n in (v.get("nome_da_acao"), v.get("natureza")) if n]
    a, d = na_tela, texto
    for nome in nomes:
        a, d = a.replace(nome, ""), d.replace(nome, "")
    saiu_um = len(list(achar(d))) < len(list(achar(a)))
    if (juntos(d) - juntos(a) or _no_lugar_do_codigo(a, d) or perto(d) - perto(a) or parece(d, saiu_um=saiu_um) - parece(a, saiu_um=saiu_um)):
        raise DotacaoInvalida(NO_CAMPO)
    # com duas verbas ou mais, a outra é lida e a digitada com erro não: o código que o sistema não lê é recusado do mesmo jeito (31/12/2026)
    lidos_antes = {c.texto for c in achar(na_tela)}
    if novos and any(not c.acao and c.texto not in lidos_antes for c in achar(d)):
        raise DotacaoInvalida(NO_CAMPO)
    if not novos:
        # a verba saiu de um lugar do texto e um número entrou, ou alguém escreveu um código com um algarismo a menos: é a verba mexida à mão, e ela só muda no campo
        velhos, sumiu = {c.texto for c in achar(antes)}, marcado.count(verba_da_compra.COMECO) < antes.count(verba_da_compra.COMECO)
        estranhos = [c for c in achar(marcado) if c.texto not in velhos]
        if any(sumiu or len(c.outro) >= 14 for c in estranhos) or sumiu and numeros(marcado) - numeros(antes):
            raise DotacaoInvalida(NO_CAMPO)
        return marcado, []
    ja = verba_da_compra.codigos(um["valor"]) if um else []
    if len(ja) == 1 and all(mesma(n, ja[0]) for n in novos):          # a mesma verba, só escrita de outro jeito
        novos = []
    ficou = verba_da_compra.COMECO in marcado          # quem escreveu a nova ao lado da de antes quer as duas
    return verba_da_compra.sem_os_codigos(marcado), list(dict.fromkeys([*(ja if ficou and novos else []), *novos]))


# --- a troca, que é sempre no campo -------------------------------------------------------------------------------------------------------------------

def _dita(valor: Mapping[str, Any] | None) -> str:
    return "registro de preços" if (valor or {}).get("registro_de_precos") else verba_da_compra.juntas(verba_da_compra.codigos(valor))


def _as_mesmas(a: Mapping[str, Any] | None, b: Mapping[str, Any] | None) -> bool:
    """Se os dois valores dizem as mesmas verbas. A ordem e o jeito de escrever não contam."""
    return bool((a or {}).get("registro_de_precos")) == bool((b or {}).get("registro_de_precos")) and set(verba_da_compra.codigos(a)) == set(verba_da_compra.codigos(b))


def mudou_desde(dela: Sequence[Mapping[str, Any]], quando: str) -> dict[str, Any] | None:
    """{"antes", "agora", "linha"} quando a verba de agora não é a que valia em `quando`, ou nada. `dela` é a história do campo. A hora vai até o segundo, e a troca do mesmo segundo conta como depois."""
    if not dela:
        return None
    valia = next((g for g in dela if g["gravado_em"] < quando), dela[-1])
    return None if _as_mesmas(valia["valor"], dela[0]["valor"]) else {"antes": _dita(valia["valor"]), "agora": _dita(dela[0]["valor"]), "linha": dela[0]}


def no_termo_aprovado(v: db.Conexao, compra: Mapping[str, Any], partes: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """O que mudou na verba depois da última aprovação do termo, quando ele fala dela. `partes` são as do termo. É o que segura o edital até o termo ser aprovado de novo."""
    aprovado = next((x["feito_em"] for x in reversed(compra["andamentos"]) if x["etapa"] == "termo-de-referencia" and x["acao"] == "aprovou"), None)
    if not aprovado or etapas_da_compra.estado_do_documento(compra, "termo_de_referencia") != "aprovado" or not any(map(verba_da_compra.tem, partes)):
        return None
    return mudou_desde(historia(v, compra["processo"]["id"]), aprovado)


def depois_do_sim(v: db.Conexao, compra: Mapping[str, Any]) -> dict[str, Any] | None:
    """O que mudou na verba depois de a CCOAF dizer que há dinheiro, enquanto o sim dela ainda vale."""
    sim = etapas_da_compra.liberacoes(compra).get("orcamento")
    return mudou_desde(historia(v, compra["processo"]["id"]), sim["feito_em"]) if sim else None


def motivo_da_volta(mudou: Mapping[str, Any]) -> str:
    return VOLTOU.format(f"mudou de {mudou['antes']} para {mudou['agora']}" if mudou["antes"] else f"{mudou['agora']} foi escolhida")


def trocar_verba(con: db.Conexao, usuario_id: int, processo_id: int, *, dotacao: Mapping[str, Any], visto: int | None = None) -> dict[str, Any]:
    """A verba escolhida na página dela, em qualquer etapa em que a compra está com quem escreve. `voltou` traz o motivo quando a compra foi para a requisição."""
    from contato import compra_em_andamento  # ele lê o complemento, e o complemento não o lê
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    p, cadastro, voltou = complemento_do_pedido._o_pedido(con, usuario_id, processo_id), compra_em_andamento.do_cadastro(con, usuario_id, processo_id), ""
    valor = complemento_do_pedido._dotacao_conferida(con, usuario_id, processo_id, dotacao, p["secretaria"])
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)
        if not etapas_da_compra.pode_trocar_a_verba({"id": usuario.id, "papel": usuario.papel}, compra):
            raise ComplementoInvalido(NAO_PODE)
        complemento_do_pedido._se_outra_confirmou([g for g in complemento_do_pedido._gravadas(a, processo_id) if g["assunto"] == CHAVE], usuario_id, visto)
        antes = de_agora(a, processo_id)
        complemento_do_pedido._gravar_o_conferido(a, usuario_id, processo_id, [(CHAVE, None, valor)])
        mudou = not _as_mesmas(antes["valor"] if antes else None, valor)
        if mudou and etapas_da_compra.a_ccoaf_ja_respondeu(compra):
            voltou = motivo_da_volta({"antes": _dita(antes["valor"]) if antes else "", "agora": _dita(valor)})
            compra_em_andamento.voltar_a_requisicao(a, usuario_id, processo_id, cadastro, voltou)
    return {"feito": True, "mudou": mudou, "voltou": voltou}
