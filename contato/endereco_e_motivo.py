"""O endereço da entrega e o motivo mudam a qualquer hora, até a compra ficar pronta para publicar (aprovado pelo Ramon em 01/01/2027, às 18:00:18).

Para que serve: os outros dados do Complete o pedido fecham na pesquisa de preços. Quem descobria depois que o endereço estava errado não tinha onde trocar.
Entrada: o endereço e o motivo que a pessoa escreveu, e o que já está gravado em complemento_do_pedido (assuntos entrega e motivo). O dia, o prazo e o número de entregas ficam como estavam.
O que acontece:
1- `trocar` grava o endereço e o motivo novos. O documento do pedido e o que ainda vai ser escrito já saem com eles;
2- o texto já escrito não muda sozinho. Quando a compra tem a ficha (contato/ficha_guardada.py), o endereço novo entra nela, e a página de cada documento mostra a frase que ainda diz o de antes. O termo aprovado
   que diz outro endereço segura o edital até alguém o devolver ou dizer que está certo assim, como já era com os outros dados (contato/troca_do_dado.py);
3- `trocas` conta ao histórico cada mudança, com o que era e o que ficou;
4- `de_antes` diz quais documentos enviados ou aprovados são de quando o endereço ou o motivo era outro. A página da compra e a do endereço mostram o nome de cada um.
Saída: as linhas novas em complemento_do_pedido. Quem usa: contato/lambdas/compras_banco.py e contato/compra_em_andamento.py. Como se prova: tests/test_endereco_e_motivo.py.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

from contato import acesso_do_piloto, complemento_do_pedido, db, etapas_da_compra, falta_no_pedido, ficha_guardada, redator_ficha, responsavel_do_pedido, troca_do_dado, verba_da_compra
from contato.complemento_do_pedido import ComplementoInvalido

CAMPOS = {"entrega": "endereco", "motivo": "motivo"}          # o assunto do complemento, e o pedaço dele que muda aqui
NAO_PODE = "a compra já está pronta para publicar, e o endereço e o motivo não mudam mais"


def trocar_endereco(con: db.Conexao, usuario_id: int, processo_id: int, *, endereco: str, motivo: dict[str, Any], visto: int | None = None, entrega: dict[str, Any] | None = None,
                    plano: dict[str, Any] | None = None, seguir: bool | None = None, quem_pede: dict[str, str] | None = None) -> dict[str, Any]:
    """Grava o endereço e o motivo que a pessoa escreveu. `mudou` diz se algum dos dois é outro. O que nunca foi preenchido, como a entrega inteira e a resposta do plano anual, também entra aqui, para o pedido
    não ficar incompleto para sempre. Campo obrigatório vazio volta em `faltam`, e nada é gravado, até a pessoa seguir sem preencher."""
    from contato import compra_em_andamento  # ele lê este arquivo
    cp = complemento_do_pedido
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    p, cadastro, hoje = cp._o_pedido(con, usuario_id, processo_id), compra_em_andamento.do_cadastro(con, usuario_id, processo_id), date.fromisoformat(db.agora_iso()[:10])
    gravadas = {g["assunto"]: g for g in p["gravadas"]}
    antes, ditos = {a: g["valor"] for a, g in gravadas.items()}, {"motivo": motivo, "entrega": {**(entrega or {}), "endereco": endereco}, "plano": plano or {}}
    faltava = {a: falta_no_pedido.falta_no_assunto(a, antes.get(a), bool(gravadas.get(a, {}).get("confirmado"))) for a in falta_no_pedido.DO_ASSUNTO}
    abertos = [a for a, veio in (("motivo", "data" in motivo), ("entrega", entrega is not None), ("plano", plano is not None)) if veio and faltava[a]]          # o que a página mostrou inteiro
    vazios = cp._vazios(p, motivo, ditos["entrega"], ditos["plano"], {"registro_de_precos": not faltava["dotacao"]})
    faltam = [c for a, campos in falta_no_pedido.DO_ASSUNTO.items() for c in campos if c in vazios and (a in abertos or a == "dotacao" or c in ("motivo", "endereco") and a in antes)]
    if seguir is False and "verba" in faltam and not etapas_da_compra.pode_trocar_a_verba({"id": usuario.id, "papel": usuario.papel}, compra_em_andamento.ler(con, usuario_id, processo_id)):
        faltam.remove("verba")          # a pergunta só cita o que esta pessoa preenche nesta página (02/01/2027)
    responde = None if quem_pede is None else responsavel_do_pedido.conferir(con, usuario_id, p["secretaria_id"], p["aberto_por"], p["responsavel"], quem_pede)
    sem_responsavel = responde["falta"] if responde else falta_no_pedido.falta_no_responsavel(p["responsavel"])
    if seguir is False and (faltam or sem_responsavel):
        return {"feito": False, "faltam": [*(["responsavel"] if sem_responsavel else []), *faltam]}
    novos, pela_metade = [], []
    conferido = {"motivo": lambda: {**cp._do_govplan(gravadas.get("motivo")), **cp._motivo_conferido(motivo, p["outros_pedidos"], hoje, p["itens"], p["nome"])},
                 "entrega": lambda: {**cp._entrega_conferida(ditos["entrega"]), **cp._e_servico(p["itens"])},
                 "plano": lambda: cp._plano_conferido(ditos["plano"], cp.linhas_do_plano(con, p["secretaria"]), cp.ano_da_compra(hoje))}
    for a in abertos:
        valor = None
        if not any(c in faltam for c in falta_no_pedido.DO_ASSUNTO[a]):          # quem disse que segue não é recusada por um campo (complemento_do_pedido.confirmar)
            valor = cp._se_vale(conferido[a]) if seguir else conferido[a]()
        if valor is None:
            pela_metade.append((a, {**cp._pela_metade(a, motivo, ditos["entrega"], p, hoje, antes.get(a, {})), falta_no_pedido.SEGUIU: True}))
        else:
            novos.append((a, None, valor))
    if "entrega" in antes and "entrega" not in abertos and (endereco.strip() or "endereco" not in faltam):
        novos.append(("entrega", None, {**antes["entrega"], "endereco": cp.endereco_conferido(endereco)}))
    if "motivo" in antes and "motivo" not in abertos and "motivo" not in faltam:
        dela, igual = antes["motivo"], lambda k: " ".join(str(motivo.get(k) or "").split()) == " ".join(str(antes["motivo"].get(k) or "").split())
        ficam = {k: v for k, v in dela.items() if k in ("data", "prioridade", "vinculo")}
        # quem só troca o endereço não muda o motivo, nem quando a frase gravada é de uma versão antiga da página
        novos.append(("motivo", None, dela if all(map(igual, ("motivo", "aconteceu", "outro"))) else {**ficam, **cp.frase_conferida(motivo, p["itens"], p["nome"])}))
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)
        if not etapas_da_compra.pode_mudar_o_endereco({"id": usuario.id, "papel": usuario.papel}, compra):
            raise ComplementoInvalido(NAO_PODE)
        cp._se_outra_confirmou([g for g in cp._gravadas(a, processo_id) if g["assunto"] in ("entrega", "motivo", "plano")], usuario_id, visto)
        cp._gravar_o_conferido(a, usuario_id, processo_id, novos)
        if responde:
            responsavel_do_pedido.gravar(a, usuario_id, processo_id, responde)
        for assunto, valor in pela_metade:
            cp._gravar(a, usuario_id, processo_id, assunto, None, valor, [], "Escrito por quem fez o pedido.")
        mudou = [assunto for assunto, _, valor in novos if assunto in CAMPOS and valor[CAMPOS[assunto]] != antes.get(assunto, {}).get(CAMPOS[assunto])]
        if "entrega" in mudou:
            _na_ficha(a, usuario_id, processo_id, next(valor for assunto, _, valor in novos if assunto == "entrega"))
    return {"feito": True, "mudou": mudou}


def _na_ficha(a: db.Conexao, usuario_id: int, processo_id: int, entrega: dict[str, Any]) -> None:
    """O endereço novo na ficha da compra, com quem o trocou. Sem ficha, nenhum documento foi escrito ainda."""
    ficha, _ = troca_do_dado.ler_ficha(a, processo_id)
    if not ficha:
        return
    regra = redator_ficha.regras({"pedido": {"entrega": {"endereco": entrega["endereco"], "confirmado": True}}}, "material", {}, {})["local"]
    nova = ficha_guardada.do_dia(ficha, {"local": regra})
    documento = a.execute("SELECT documento_id FROM ficha_da_compra WHERE processo_id = %s ORDER BY id DESC LIMIT 1", (processo_id,)).fetchone()["documento_id"]
    troca_do_dado.inserir_ficha(a, processo_id, documento, usuario_id, "pessoa", nova, [{**m, "onde": "pedido"} for m in ficha_guardada.comparar(ficha, nova)])


def de_antes(v: db.Conexao, compra: Mapping[str, Any]) -> dict[str, list[dict[str, str]]]:
    """{"entrega": [{"tipo", "estado", "antes"}], "motivo": [...]}: os documentos enviados ou aprovados quando o endereço ou o motivo era outro, com o que valia no envio de cada um."""
    gravadas = [g for g in complemento_do_pedido._gravadas(v, compra["processo"]["id"], todas=True) if g["assunto"] in CAMPOS]
    saem: dict[str, list[dict[str, str]]] = {assunto: [] for assunto in CAMPOS}
    for tipo, etapa in etapas_da_compra.ETAPA_DO_DOCUMENTO.items():
        estado = etapas_da_compra.estado_do_documento(dict(compra), tipo) if compra["documentos"].get(tipo) else ""
        enviado = next((x["feito_em"] for x in reversed(compra["andamentos"]) if x["etapa"] == etapa and x["acao"] == "enviou"), None)
        if estado not in ("enviado", "aprovado") or not enviado:
            continue
        for assunto, campo in CAMPOS.items():
            dela = [g for g in gravadas if g["assunto"] == assunto]
            valia = next((g["valor"].get(campo) for g in dela if g["gravado_em"] < enviado), None)
            if valia and valia != dela[0]["valor"].get(campo):
                saem[assunto].append({"tipo": tipo, "estado": estado, "antes": valia})
    return saem


O_QUE_MUDOU = {"entrega": "o endereço da entrega", "motivo": "o motivo", "dotacao": "a verba"}


def trocas(v: db.Conexao, processo_id: int) -> list[dict[str, Any]]:
    """[{o_que, antes, depois, usuario_id, gravado_em}]: cada vez que uma pessoa mudou o endereço, o motivo ou a verba que já tinham resposta. Nada novo é gravado para isto: cada troca já é uma linha de
    complemento_do_pedido, e a de antes continua lá. A sugestão do sistema que a pessoa confirma ou corrige pela primeira vez não é troca. A que ela tira, e deixa o campo vazio, entra, com quem tirou."""
    from contato import dotacao_da_compra  # ele lê o complemento
    dito = {"entrega": lambda x: x.get("endereco"), "motivo": lambda x: "" if x.get("falta_o_porque") else x.get("motivo"), "dotacao": dotacao_da_compra._dita}
    linhas = [g for g in reversed(complemento_do_pedido._gravadas(v, processo_id, todas=True)) if g["assunto"] in dito]
    escrito = {**dito, "dotacao": verba_da_compra.com_o_nome}          # a troca se conta pelo código, e a verba aparece com o nome junto
    saem, valia, era, respondeu = [], {}, {}, set()
    for g in linhas:
        assunto, agora = g["assunto"], dito[g["assunto"]](g["valor"]) or ""
        dela = g["confirmado"] or g["valor"].get(falta_no_pedido.SEGUIU)
        if not dela and assunto in respondeu:          # a sugestão que o sistema gravou depois da resposta dela não é troca
            continue
        if dela and assunto in valia and agora != valia[assunto] and (assunto in respondeu or not agora):
            saem.append({"o_que": O_QUE_MUDOU[assunto], "antes": era[assunto], "depois": escrito[assunto](g["valor"]) or "", "usuario_id": g["usuario_id"], "gravado_em": g["gravado_em"]})
        respondeu |= {assunto} if dela else set()
        valia[assunto], era[assunto] = agora, escrito[assunto](g["valor"]) or ""
    return sorted(saem, key=lambda x: x["gravado_em"])
