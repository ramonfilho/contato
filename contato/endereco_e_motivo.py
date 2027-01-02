"""O endereço da entrega e o motivo mudam a qualquer hora, até a compra ficar pronta para publicar (aprovado pelo Ramon em 01/01/2027, às 18:00:18).

Para que serve: os outros dados do Complete o pedido fecham na pesquisa de preços. Quem descobria depois que o endereço estava errado não tinha onde trocar.
Entrada: o endereço e o motivo que a pessoa escreveu, e o que já está gravado em complemento_do_pedido (assuntos entrega e motivo). O dia, o prazo e o número de entregas ficam como estavam.
O que acontece:
1- `trocar` grava o endereço e o motivo novos. O documento do pedido e o que ainda vai ser escrito já saem com eles;
2- o texto já escrito não muda sozinho. Quando a compra tem a ficha (contato/ficha_guardada.py), o endereço novo entra nela, e a página de cada documento mostra a frase que ainda diz o de antes. O termo aprovado
   que diz outro endereço segura o edital até alguém o devolver ou dizer que está certo assim, como já era com os outros dados (contato/troca_do_dado.py);
3- `de_antes` diz quais documentos enviados ou aprovados são de quando o endereço ou o motivo era outro. A página da compra e a do endereço mostram o nome de cada um.
Saída: as linhas novas em complemento_do_pedido. Quem usa: contato/lambdas/compras_banco.py e contato/compra_em_andamento.py. Como se prova: tests/test_endereco_e_motivo.py.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from contato import acesso_do_piloto, complemento_do_pedido, db, etapas_da_compra, ficha_guardada, redator_ficha, troca_do_dado
from contato.complemento_do_pedido import ComplementoInvalido

CAMPOS = {"entrega": "endereco", "motivo": "motivo"}          # o assunto do complemento, e o pedaço dele que muda aqui
NAO_PODE = "a compra já está pronta para publicar, e o endereço e o motivo não mudam mais"


def trocar_endereco(con: db.Conexao, usuario_id: int, processo_id: int, *, endereco: str, motivo: dict[str, Any], visto: int | None = None) -> dict[str, Any]:
    """Grava o endereço e o motivo que a pessoa escreveu. `mudou` diz se algum dos dois é outro."""
    from contato import compra_em_andamento  # ele lê este arquivo
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    p, cadastro = complemento_do_pedido._o_pedido(con, usuario_id, processo_id), compra_em_andamento.do_cadastro(con, usuario_id, processo_id)
    antes, novos = {g["assunto"]: g["valor"] for g in p["gravadas"]}, []
    if "entrega" in antes:          # a compra de antes de 27/12/2026 pode não ter um dos dois, e o que falta nela não se inventa aqui
        novos.append(("entrega", None, {**antes["entrega"], "endereco": complemento_do_pedido.endereco_conferido(endereco)}))
    if "motivo" in antes:
        dela, igual = antes["motivo"], lambda k: " ".join(str(motivo.get(k) or "").split()) == " ".join(str(antes["motivo"].get(k) or "").split())
        ficam = {k: v for k, v in dela.items() if k in ("data", "prioridade", "vinculo")}
        # quem só troca o endereço não muda o motivo, nem quando a frase gravada é de uma versão antiga da página
        novos.append(("motivo", None, dela if all(map(igual, ("motivo", "aconteceu", "outro"))) else {**ficam, **complemento_do_pedido.frase_conferida(motivo, p["itens"], p["nome"])}))
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        compra = compra_em_andamento.ler_para_gravar(a, processo_id, cadastro)
        if not etapas_da_compra.pode_mudar_o_endereco({"id": usuario.id, "papel": usuario.papel}, compra):
            raise ComplementoInvalido(NAO_PODE)
        complemento_do_pedido._se_outra_confirmou([g for g in complemento_do_pedido._gravadas(a, processo_id) if g["assunto"] in CAMPOS], usuario_id, visto)
        complemento_do_pedido._gravar_o_conferido(a, usuario_id, processo_id, novos)
        mudou = [assunto for assunto, _, valor in novos if valor[CAMPOS[assunto]] != antes[assunto].get(CAMPOS[assunto])]
        if "entrega" in mudou:
            _na_ficha(a, usuario_id, processo_id, novos[0][2])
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
