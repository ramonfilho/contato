"""A pesquisa de preços de uma compra: o que o sistema achou, o que a pessoa mudou e o valor que sai (27/12/2026, migração 0058).

Entrada: o id do usuário e o do processo. Quem não vê o processo não vê nem mexe em nada, e quem diz isso é o banco.
O que acontece:
1- Antes de a pessoa abrir a página, contato/preparo_dos_precos.py passa por `a_preparar`, `candidatos` e `guardar`: a busca acha as compras, um modelo pequeno diz quais são o mesmo
   item, e só elas dão o valor. O serviço feito para um contrato só fica sem preço, com o motivo, e vai direto ao pedido de preço a três empresas.
   `ler` procura sozinho, sem o modelo, o item que o preparo não alcançou (contato/busca_de_precos.py), e guarda o que achou como estava naquele dia. Ninguém aperta botão nenhum
   para isso, e a segunda abertura só lê o que ficou guardado. Esse preço é provisório: o preparo seguinte o completa, uma vez só, e a página mostra o que mudou.
   Depois disso o preço só muda quando a pessoa pede uma pesquisa nova (`pedir_de_novo`), e até ela terminar vale o de antes. O provisório que a pessoa confirmou, mexendo no item ou
   enviando, também só muda a pedido. A regra inteira está em `_historia`.
2- O que a pessoa faz (tirar um preço, pôr de volta, justificar, anotar o preço de uma empresa) vira linha nova por cima do que o sistema achou. Nada é apagado.
3- O valor do item é o preço do meio dos preços que valem, e o da compra é a soma dos itens vezes a quantidade (Decisão 257, decreto municipal 826/2023, art. 6º).
Saída: `ler` devolve tudo o que a tela mostra, `resumo` devolve o que os documentos usam (contrato C4) e `o_que_impede` devolve a frase que segura o envio.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import re
import time
import unicodedata
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from contato import acesso_do_piloto, busca_de_precos, db, etapas_da_compra, juiz_dos_precos, respostas_guardadas, vez_da_busca
from contato.cpf_no_texto import sem_cpf

VALE_A_COTACAO = 180        # dias: o preço pedido à empresa vale por seis meses (decreto 826/2023, art. 5º, IV)
ANEXO_MAXIMO = 4_000_000    # bytes
TIPOS_DO_ANEXO = {b"%PDF": "application/pdf", b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg"}
# o que a página manda a pessoa fazer. Não entra na justificativa nem no motivo de um preço, porque os dois vão para o processo
PECA_AS_EMPRESAS = "Peça o preço a pelo menos três empresas."
PECA_DE_NOVO = "Uma resposta de empresa passou de seis meses e saiu da conta. Peça o preço de novo."
PROCURA_POR_VEZ_S = 2.0      # a página abre em até 3 segundos: depois disto nenhum item novo começa, e ela pede o resto em seguida
VEZ_S = 35                  # segundos: a função da tela para em 30, e depois disso a pergunta que ela deixou no meio pode ser feita por outra
CONFERENCIA_MAXIMA = 100    # preços por item: a busca manda 60
TRIBUNAL, PORTAL = "Tribunal de Contas de Minas", "Portal Nacional"        # a fonte de cada preço achado, como a tela e a tabela a escrevem
# e como a justificativa a escreve, por inteiro, porque ela vai para o processo
FONTE_NA_JUSTIFICATIVA = {TRIBUNAL: "do Tribunal de Contas de Minas Gerais", PORTAL: "do Portal Nacional de Contratações Públicas"}
MENOR_PRECO, MAIOR_PRECO = Decimal("0.0001"), Decimal(10) ** 10      # o que cabe na coluna do valor, que guarda quatro casas
FORA_DA_HORA = "Os preços desta compra não mudam agora: ou a etapa dos preços ainda não chegou, ou a pesquisa já foi enviada ou fechada, ou a vez é de outro setor."


class PesquisaInvalida(ValueError):
    """O pedido foge da regra da pesquisa. A frase vai para a pessoa."""


def _andamento() -> Any:
    """compra_em_andamento já importa este arquivo, então a volta só pode ser na hora do uso."""
    from contato import compra_em_andamento
    return compra_em_andamento


_TIPO_DA_SOCIEDADE = re.compile(r"(?: (?:ltda|limitada|me|mei|epp|eireli|slu|s ?a))+$")


def chave_da_empresa(nome: str) -> str:
    """O nome da empresa para comparar com outro: sem acento, sem pontuação, em minúsculas e sem o tipo da sociedade no fim. Papelaria Silva e PAPELARIA SILVA LTDA. - ME são a mesma."""
    simples = " ".join(re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()))
    return _TIPO_DA_SOCIEDADE.sub("", simples).replace(" e ", " ") or simples


def _centavos(valor: float | Decimal) -> Decimal:
    return Decimal(str(valor)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _hoje() -> dt.date:
    return dt.date.fromisoformat(db.agora_iso()[:10])


def _itens(v: db.Conexao, processo_id: int) -> list[dict[str, Any]]:
    return [dict(l) for l in v.execute(
        "SELECT id, texto, descricao, quantidade, unidade FROM item_do_pedido WHERE processo_id = %s ORDER BY id", (processo_id,)).fetchall()]


def _com_nomes(v: db.Conexao, achados: Sequence[dict]) -> list[dict[str, Any]]:
    """O preço como fica guardado: com o nome do órgão e da empresa, e sem o que só serve à busca."""
    ids = [l["id"] for l in achados]
    nomes = {l["id"]: l for l in v.execute(
        "SELECT p.id, o.nome AS orgao, o.cidade, o.uf, e.nome AS empresa, e.cnpj FROM preco_de_compra_concluida p JOIN orgao_do_preco o ON o.id = p.orgao_id "
        "LEFT JOIN empresa_do_preco e ON e.id = p.empresa_id WHERE p.id = ANY(%s)", (ids,)).fetchall()} if ids else {}
    return [{"id": l["id"], "preco": l["preco"], "vale": l["vale"], "usa": l["usa"], "motivo": l["motivo"], "antigo": l["antigo"], "conta": l["conta"],
             "dia": l["dia"].isoformat(), "unidade": l["unidade"], "quantidade": l["quantidade"], "compra": l["compra"], "descricao": sem_cpf(l["descricao"]),
             "conversao": {"cabem": l["cabem"], "conta": l["porque"]} if l.get("veredito") == "outra_unidade" else None,
             "fonte": TRIBUNAL if l["id"] > 0 else PORTAL, "semelhanca": round(l["nota"], 2),
             **{k: nomes[l["id"]][k] for k in ("orgao", "cidade", "uf", "empresa", "cnpj")}} for l in achados]


def procurar(v: db.Conexao, itens: Sequence[dict], hoje: dt.date) -> list[dict]:
    """Os itens dados, cada um com os preços achados em "achados", até PROCURA_POR_VEZ_S. O que sobra fica para a chamada seguinte. Só lê: toda gravação do sistema espera a mesma trava (db.escrever), e a
    procura que rodava dentro dela parava as gravações de todas as pessoas (02/01/2027)."""
    comeco, achados = time.monotonic(), []
    for i in itens:
        if achados and time.monotonic() - comeco >= PROCURA_POR_VEZ_S:
            break
        achados.append({**i, "achados": busca_de_precos.achar(v, _texto(i), i["unidade"] or "unidade", hoje, float(i["quantidade"]))})
    return achados


def pesquisar(a: db.Conexao, usuario_id: int, processo_id: int, itens: Sequence[dict], hoje: dt.date) -> None:
    """Guarda o que `procurar` achou. O site de teste troca esta função por uma com preços inventados (contato/redator_de_exemplo.py)."""
    for i in itens:
        _gravar(a, usuario_id, processo_id, i, i["achados"])


def _gravar(a: db.Conexao, usuario_id: int, processo_id: int, item: dict, achados: Sequence[dict] = (), conferido: bool = False, sem_comparacao: str | None = None) -> None:
    """Uma linha nova na história do item (_historia). Nenhuma linha muda nem se apaga."""
    a.execute("INSERT INTO precos_achados_do_item (processo_id, item_id, item_como_estava, precos, conferido, sem_comparacao, pesquisados_em, usuario_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
              (processo_id, item["id"], _como_esta(item), json.dumps(_com_nomes(a, achados), ensure_ascii=False), conferido, sem_comparacao, db.agora_iso(), usuario_id))


def _historia(v: db.Conexao, processo_id: int, itens: Sequence[dict]) -> dict[int, dict[str, Any]]:
    """Em que pé está a pesquisa de cada item, tirado da ordem das linhas dele, porque nenhuma muda nem se apaga:
    1- A primeira linha é o que a pesquisa achou. Se o modelo não respondeu, ela não é conferida, e o preço é provisório.
    2- A linha não conferida que vem depois de outra é o pedido de pesquisa nova. Ela não traz preço: vale o de antes até o resultado chegar.
    3- A linha conferida é o resultado, e o preço de um item só troca nela.
    Volta {vale, antes, pedido, a_pedido, espera}. `espera` diz se o preparo passa pelo item: o nunca pesquisado, o provisório e o pedido de novo. O que a pessoa faz no item e o envio confirmam o
    preço que ela via, e ele deixa de esperar: só um pedido dela o muda. `a_pedido` diz se o que vale agora veio de um pedido, ou se completou sozinho o provisório."""
    como, linhas = {i["id"]: _como_esta(i) for i in itens}, {i["id"]: [] for i in itens}
    for l in v.execute("SELECT id, item_id, item_como_estava, conferido, pesquisados_em FROM precos_achados_do_item WHERE processo_id = %s ORDER BY id", (processo_id,)).fetchall():
        if como.get(l["item_id"]) == l["item_como_estava"]:
            linhas[l["item_id"]].append(l)
    mexeu = {l["item_id"]: l["quando"] for l in v.execute("SELECT item_id, max(feita_em) AS quando FROM acao_na_pesquisa_de_precos WHERE processo_id = %s GROUP BY item_id", (processo_id,)).fetchall()}
    enviou = v.execute("SELECT max(feito_em) AS quando FROM andamento_da_compra WHERE processo_id = %s AND etapa = 'pesquisa-de-precos' AND acao = 'enviou'", (processo_id,)).fetchone()["quando"]
    saida = {}
    for item_id, todas in linhas.items():
        vistas = [l for n, l in enumerate(todas) if l["conferido"] or n == 0]
        vale, antes = (vistas[-1:] or [None])[0], (vistas[-2:-1] or [None])[0]
        pedido, confirmou = todas[-1] if todas and todas[-1] is not vale else None, max(mexeu.get(item_id) or "", enviou or "")
        # o relógio marca o segundo. No mesmo segundo, a ação vem depois do preço provisório, que ela viu, e antes do pedido, que é a última coisa que ela fez
        confirmado = bool(todas) and (confirmou > pedido["pesquisados_em"] if pedido else confirmou >= vale["pesquisados_em"])
        saida[item_id] = {"vale": vale, "antes": antes, "pedido": pedido, "a_pedido": bool(antes) and any(antes["id"] < l["id"] < vale["id"] for l in todas),
                          "espera": not todas or (bool(pedido or not vale["conferido"]) and not confirmado)}
    return saida


def _ainda_pesquisa(con: db.Conexao, usuario_id: int, processo_id: int) -> Any:
    """A pergunta que se faz dentro da gravação: a compra ainda não passou da etapa dos preços? Abrir a página de uma compra que já passou não muda o valor dela.
    O cadastro é lido antes, porque o papel que grava não o lê."""
    cadastro = _andamento().do_cadastro(con, usuario_id, processo_id)

    def pergunta(a: db.Conexao) -> bool:
        return etapas_da_compra.ainda_procura_precos(etapas_da_compra.situar(_andamento().ler_para_gravar(a, processo_id, cadastro)))
    return pergunta


def _como_esta(item: dict) -> str:
    """O item como ele está agora. A pesquisa guarda isto, e quando o texto, a unidade ou a quantidade muda, só a daquele item deixa de valer e é refeita."""
    return hashlib.md5("|".join((_texto(item), item["unidade"] or "", f"{float(item['quantidade']):g}")).encode("utf-8"), usedforsecurity=False).hexdigest()


def _texto(item: dict) -> str:
    return " ".join(t for t in (item["texto"], item["descricao"]) if t)


def a_preparar(con: db.Conexao, usuario_id: int, processo_id: int, quem: str | None = None) -> dict[str, Any] | None:
    """Os itens que esperam a conferência do modelo (_historia), ou None quando a compra não existe ou é de outra secretaria. A compra que já passou da etapa não tem nenhum.
    Com `quem`, só vêm os que esta chamada pode perguntar ao modelo, e `esperando` diz quantos outra chamada está conferindo agora."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        itens = _itens(v, processo_id)
        if not itens:
            return None
        historia = _historia(v, processo_id, itens)
    novos = [i for i in itens if historia[i["id"]]["espera"]]
    if novos:
        pergunta = _ainda_pesquisa(con, usuario_id, processo_id)
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            novos = novos if pergunta(a) else []
    itens, prefeitura = [{"item_id": i["id"], "como_estava": _como_esta(i), **_para_o_juiz(i)} for i in novos], acesso_do_piloto.numero_da_prefeitura(con, usuario_id)
    for i in itens:
        i["chave"] = juiz_dos_precos.chave_do_item(i)
        i["vez"] = respostas_guardadas.da_vez("tipo_do_item", i["chave"], prefeitura, None)
    if quem:
        minhas = respostas_guardadas.pegar_a_vez(con, sorted({i["vez"] for i in itens}), quem, VEZ_S)
        meus = [i for i in itens if i["vez"] in minhas]
        ja = _ja_ditas(con, "tipo_do_item", [i["chave"] for i in meus], prefeitura)
        return {"itens": [{**i, "tipo": ja.get(i["chave"])} for i in meus], "esperando": len(itens) - len(meus)}
    return {"itens": itens}


def _ja_ditas(con: db.Conexao, assunto: str, chaves: Sequence[str], prefeitura: int, conta: bool = True) -> dict[str, dict]:
    """O que o modelo já disse, pela porta única das respostas (contato/respostas_guardadas.py), em quantos pedidos forem precisos. `conta` é falso quando a leitura não evita pergunta nenhuma."""
    por_vez, unicas = respostas_guardadas.regra(assunto).por_vez, list(dict.fromkeys(chaves))
    return {c: r for n in range(0, len(unicas), por_vez) for c, r in respostas_guardadas.ler(con, assunto, unicas[n:n + por_vez], prefeitura=prefeitura, conta=conta).items()}


def soltar(con: db.Conexao, quem: str, chaves: Any) -> dict[str, int]:
    return {"soltas": respostas_guardadas.soltar_a_vez(con, quem, chaves)}


def _o_item(a: db.Conexao, processo_id: int, item_id: int) -> dict[str, Any]:
    item = next((i for i in _itens(a, processo_id) if i["id"] == item_id), None)
    if item is None:
        raise PesquisaInvalida("Este item não é desta compra.")
    return item


def candidatos(con: db.Conexao, usuario_id: int, processo_id: int, *, item_id: int, nomes: Any = (), tipo: dict | None = None, conta: bool = True) -> dict[str, Any]:
    """As compras que o modelo vai conferir para um item, sem o preço delas. `tipo` é a resposta de juiz_dos_precos.do_item: vale a primeira já dada para este item, e os nomes saem dela.
    `dito` e `pensado` são as respostas que o modelo já deu sobre cada compra, e ele não é perguntado de novo.
    A busca só roda com uma vaga dos preços, que são as mesmas para todas as pessoas, e sem ela volta vez_da_busca.SEM_VEZ (contato/vez_da_busca.py)."""
    if not vez_da_busca.ha_vaga(con, vez_da_busca.DOS_PRECOS):
        return vez_da_busca.SEM_VEZ
    if tipo is not None:
        nomes = _guardar_o_tipo(con, usuario_id, processo_id, item_id, tipo)["nomes"]
    if not isinstance(nomes, (list, tuple)) or len(nomes) > 3 or not all(isinstance(n, str) and len(n) <= 80 for n in nomes):
        raise PesquisaInvalida("A procura aceita até 3 outros nomes, de até 80 letras.")
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:      # só lê, e por isso não pega a trava das gravações (db.escrever)
        item = _o_item(v, processo_id, item_id)
        if not vez_da_busca.pegar(v, vez_da_busca.DOS_PRECOS):
            return vez_da_busca.SEM_VEZ
        achados = busca_de_precos.para_conferir(v, _texto(item), _hoje(), nomes)
    lista = [{"id": l["id"], "nota": round(l["nota"], 3), "unidade": l["unidade"], "descricao": l["descricao"]} for l in achados]
    para_o_juiz, prefeitura = _para_o_juiz(item), acesso_do_piloto.numero_da_prefeitura(con, usuario_id)
    for c in lista:
        c["chaves"] = [juiz_dos_precos.chave_da_compra(para_o_juiz, c, pensando) for pensando in (False, True)]
    ditas, pensadas = (_ja_ditas(con, assunto, [c["chaves"][n] for c in lista], prefeitura, conta) for n, assunto in enumerate(juiz_dos_precos.DO_PAR))
    return {"candidatos": [{**c, "dito": ditas.get(c["chaves"][0]), "pensado": pensadas.get(c["chaves"][1])} for c in lista]}


def pedir_de_novo(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, int]:
    """A pessoa pediu uma pesquisa nova dos preços desta compra. Cada item ganha uma linha de pedido (_historia), com quem pediu e quando, e o preço de antes vale até o resultado chegar.
    O item que já espera não ganha outra. O que a pessoa tirou, pôs, justificou ou anotou continua valendo sobre o resultado."""
    with na_vez(con, usuario_id, processo_id) as a:
        itens = _itens(a, processo_id)
        historia = _historia(a, processo_id, itens)
        pedidos = [i for i in itens if not historia[i["id"]]["espera"]]
        for i in pedidos:
            _gravar(a, usuario_id, processo_id, i)
    return {"pedidos": len(pedidos)}


def _para_o_juiz(item: dict) -> dict[str, Any]:
    return {"texto": _texto(item), "unidade": item["unidade"] or "unidade", "quantidade": float(item["quantidade"])}


def _guardar_o_tipo(con: db.Conexao, usuario_id: int, processo_id: int, item_id: int, tipo: dict) -> dict[str, Any]:
    """O tipo do item que vale: o da primeira vez em que as três respostas do modelo chegaram. A resposta com menos votos serve agora e não se guarda."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        item = _o_item(v, processo_id, item_id)
    chave, tipo = juiz_dos_precos.chave_do_item(_para_o_juiz(item)), {**tipo, "depende_de": sem_cpf(tipo["depende_de"]), "nomes": [sem_cpf(n) for n in tipo["nomes"]]}
    if not tipo.get("inteira"):
        return tipo
    return respostas_guardadas.primeiras(con, "tipo_do_item", {chave: tipo}, prefeitura=acesso_do_piloto.numero_da_prefeitura(con, usuario_id))[chave]


def _escolher(a: db.Conexao, item: dict, conferencia: Sequence[dict]) -> list[dict]:
    """Os preços do item a partir do que o modelo disse de cada compra."""
    linhas = busca_de_precos.pelos_numeros(a, [int(c["id"]) for c in conferencia])
    return busca_de_precos.escolher_conferidos([{**linhas[c["id"]], **c} for c in conferencia if c["id"] in linhas], _hoje(), float(item["quantidade"]))


def _o_que_ja_foi_dito(con: db.Conexao, usuario_id: int, processo_id: int, itens: Sequence[dict]) -> tuple[dict[int, list[dict]], set[int]]:
    """Quando o modelo caiu no meio, o que ele já disse vale mais do que a busca sozinha: {item: conferência}, só do item em que ele respondeu sobre todas as compras achadas.
    Com ele vão os itens que não acharam vaga para essa busca. Eles ficam para a chamada seguinte, e a busca sozinha não passa na frente do que o modelo disse."""
    prefeitura = acesso_do_piloto.numero_da_prefeitura(con, usuario_id)
    chaves = {i["id"]: juiz_dos_precos.chave_do_item(_para_o_juiz(i)) for i in itens}
    tipos, saida, sem_vaga = _ja_ditas(con, "tipo_do_item", list(chaves.values()), prefeitura, conta=False), {}, set()
    for i in itens:
        if (tipo := tipos.get(chaves[i["id"]])) and not tipo["so_deste_contrato"]:
            r = candidatos(con, usuario_id, processo_id, item_id=i["id"], tipo=tipo, conta=False)
            if r.get("sem_vez"):
                sem_vaga.add(i["id"])
                continue
            compras = r["candidatos"]
            if compras and all(c["dito"] for c in compras):
                saida[i["id"]] = [{"id": c["id"], "nota": c["nota"], **(c["pensado"] or c["dito"])} for c in compras]
    return saida, sem_vaga


def guardar(con: db.Conexao, usuario_id: int, processo_id: int, *, item_id: int, conferencia: Any = (), sem_comparacao: str | None = None, final: bool = True, como_estava: str | None = None,
            tipo: dict | None = None, so_as_respostas: bool = False) -> dict[str, Any]:
    """Grava a pesquisa de um item já conferida. `conferencia` é uma lista de {id, nota, veredito, cabem, porque, chave, pensada}, e `sem_comparacao` é por que o serviço feito para um contrato só não
    tem preço comparável. A compra que passou da etapa enquanto o modelo respondia não muda: guardou volta falso.
    `final` falso é a primeira vez: com menos de três preços, e alguma compra recusada, nada muda no preço, e o item continua na lista do preparo, que tenta de novo. `pronto` diz se ele saiu dela.
    Com `so_as_respostas`, o modelo caiu no meio: fica o que ele já respondeu, para não ser pago de novo, e o preço não muda."""
    if not isinstance(conferencia, (list, tuple)) or len(conferencia) > CONFERENCIA_MAXIMA:
        raise PesquisaInvalida("A conferência não chegou inteira.")
    # vale a primeira resposta que o modelo deu sobre cada compra, e o preço sai dela: a mesma compra, com a mesma base, dá sempre o mesmo valor
    novas: tuple[dict[str, dict], dict[str, dict]] = ({}, {})       # as da primeira vez e as da segunda, em que o modelo pensa antes
    for c in conferencia:
        if c.get("chave"):
            novas[bool(c.get("pensada"))][c["chave"]] = {k: sem_cpf(c[k]) if k == "porque" else c[k] for k in ("veredito", "cabem", "porque")}
    dela = {"prefeitura": acesso_do_piloto.numero_da_prefeitura(con, usuario_id)}
    valendo = {**respostas_guardadas.primeiras(con, "par_de_precos", novas[False], **dela), **respostas_guardadas.primeiras(con, "par_de_precos_pensando", novas[True], **dela)}
    conferencia = [{**{k: v for k, v in c.items() if k not in ("chave", "pensada")}, **valendo.get(c.get("chave"), {})} for c in conferencia]
    if tipo:
        _guardar_o_tipo(con, usuario_id, processo_id, item_id, tipo)
    if so_as_respostas:
        return {"guardou": True, "valem": None, "pronto": False}
    pergunta = _ainda_pesquisa(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        item = _o_item(a, processo_id, item_id)
        # o item que mudou enquanto o modelo respondia não recebe a resposta do texto antigo: ele continua na lista do preparo
        if not pergunta(a) or como_estava not in (None, _como_esta(item)):
            return {"guardou": False}
        # duas chamadas do preparo podem andar juntas, e vale a primeira que terminou. O item que a pessoa confirmou enquanto o modelo respondia também não muda
        if not _historia(a, processo_id, [item])[item_id]["espera"]:
            return {"guardou": True, "valem": None, "pronto": True}
        achados = [] if sem_comparacao else _escolher(a, item, conferencia)
        valem = sum(l["usa"] for l in achados)
        pronto = bool(final or sem_comparacao or valem >= busca_de_precos.MINIMO or all(c["veredito"] != "outro" for c in conferencia))
        if pronto:
            _gravar(a, usuario_id, processo_id, item, achados, True, sem_cpf(sem_comparacao)[:600] if sem_comparacao else None)
    return {"guardou": True, "valem": valem, "pronto": pronto}


def _do_item(item: dict, achado: dict | None, acoes: Sequence[dict], hoje: dt.date) -> dict[str, Any]:
    """O item como a tela mostra: o que o sistema achou, com o que a pessoa mudou por cima, e a conta do valor."""
    precos = {p["id"]: {**p, "mexido": False} for p in (achado or {}).get("precos", [])}
    cotacoes: dict[int, dict] = {}
    justificativa = ""
    for x in acoes:
        if x["acao"] in ("tirou", "pos") and x["preco_id"] in precos:
            p = precos[x["preco_id"]]
            p.update(usa=x["acao"] == "pos", mexido=True, motivo=x["texto"] or "")
            if p["usa"] and p["vale"] is None:      # o antigo que a pessoa põe entra corrigido, como manda o art. 5º, § 3º
                conta = busca_de_precos.correcao(dt.date.fromisoformat(p["dia"]), dt.date.fromisoformat(x["feita_em"][:10])) if p["antigo"] else None
                p.update(conta=conta, vale=float(x["valor"]) if x["valor"] else busca_de_precos.da_moeda(p["preco"] * (conta["vezes"] if conta else 1)))
        elif x["acao"] == "justificou":
            justificativa = x["texto"] or ""
        elif x["acao"] == "cotou":
            velha = (hoje - x["dia"]).days > VALE_A_COTACAO
            cotacoes[x["id"]] = {"id": x["id"], "empresa": x["empresa"], "preco": float(x["valor"]), "vale": float(x["valor"]), "dia": x["dia"].isoformat(), "usa": not velha, "velha": velha,
                                 "motivo": "A resposta tem mais de seis meses, que é o prazo do art. 5º, IV, do decreto 826/2023." if velha else "", "anexo": x["anexo"], "fonte": "Resposta da empresa"}
        elif x["acao"] == "desfez_a_cotacao":
            cotacoes.pop(x["preco_id"], None)
    # a empresa que respondeu de novo conta uma vez só, com a proposta mais nova. A outra continua na lista e no processo, com o motivo
    vigente = {chave_da_empresa(c["empresa"]): c for c in sorted(cotacoes.values(), key=lambda c: (c["dia"], c["id"]))}
    for c in cotacoes.values():
        if (nova := vigente[chave_da_empresa(c["empresa"])]) is not c:
            c.update(usa=False, velha=False, motivo=f"A mesma empresa tem outra resposta, de {dt.date.fromisoformat(nova['dia']):%d/%m/%Y}, e cada empresa conta uma vez.")
    valem = [p["vale"] for p in (*precos.values(), *cotacoes.values()) if p["usa"]]
    centro = busca_de_precos.meio(valem)
    unitario = None if centro is None else Decimal(str(busca_de_precos.da_moeda(centro))) if centro < 1 else _centavos(centro)
    falta = ("sem_preco" if unitario is None else "justificativa" if len(valem) < busca_de_precos.MINIMO and not justificativa.strip() else None) if achado else "sem_pesquisa"
    # quem já vendeu, para a pessoa saber a quem pedir: uma vez cada empresa, a mais recente primeiro
    vendeu = {p["cnpj"]: {"empresa": p["empresa"], "cnpj": p["cnpj"], "cidade": p["cidade"], "dia": p["dia"], "preco": p["preco"]}
              for p in sorted(precos.values(), key=lambda p: p["dia"]) if p.get("cnpj")}
    sem_comparacao, poucos = (achado or {}).get("sem_comparacao"), len(valem) < busca_de_precos.MINIMO
    o_que_fazer = PECA_DE_NOVO if poucos and any(c["velha"] for c in cotacoes.values()) else PECA_AS_EMPRESAS if achado and (not valem or (poucos and sem_comparacao)) else ""
    return {"item_id": item["id"], "texto": item["texto"], "descricao": item["descricao"], "quantidade": item["quantidade"], "unidade": item["unidade"] or "unidade",
            "precos": list(precos.values()), "cotacoes": list(cotacoes.values()), "valem": len(valem), "unitario": unitario,
            "total": None if unitario is None else _centavos(unitario * item["quantidade"]), "falta": falta, "justificativa": justificativa,
            "conferido": bool((achado or {}).get("conferido")), "sem_comparacao": sem_comparacao, "o_que_fazer": o_que_fazer,
            "justificativa_do_sistema": _sem_comparar(sem_comparacao, bool(valem)) if sem_comparacao else _explica([p for p in precos.values() if p["usa"]], sum(1 for c in cotacoes.values() if c["usa"])), "quem_vendeu": list(vendeu.values())[::-1][:8], "pesquisado_em": (achado or {}).get("pesquisados_em")}


def _sem_comparar(motivo: str, empresa_respondeu: bool) -> str:
    """A justificativa do serviço feito para um contrato só. O pedido às empresas só aparece como fato, depois que uma delas respondeu."""
    return f"{motivo} Por isso o valor vem do preço pedido direto a empresas, pelo art. 5º, IV, do decreto 826/2023." if empresa_respondeu else motivo


def _juntos(partes: Sequence[str]) -> str:
    return " e ".join(p for p in (", ".join(partes[:-1]), partes[-1]) if p)


def _de_onde(precos: Sequence[dict]) -> str:
    """Quantos preços usados vieram de cada fonte. A que não é o Tribunal traz compras do país inteiro, e por isso vem com o estado de quem comprou:
    "1 do Tribunal de Contas de Minas Gerais e 1 do Portal Nacional de Contratações Públicas (SP)"."""
    estados: dict[str, list[str]] = {}
    for p in sorted(precos, key=lambda p: p["fonte"] != TRIBUNAL):
        estados.setdefault(p["fonte"], []).append(p.get("uf") or "")
    partes = []
    for fonte, ufs in estados.items():
        onde = sorted({uf for uf in ufs if uf}) if fonte != TRIBUNAL else []
        partes.append((len(ufs), FONTE_NA_JUSTIFICATIVA.get(fonte, f"da fonte {fonte}") + (f" ({_juntos(onde)})" if onde else "")))
    if len(partes) == 1:
        return partes[0][1] if partes[0][0] == 1 else f"os {partes[0][0]} {partes[0][1]}"
    return _juntos([f"{n} {nome}" for n, nome in partes])


def _explica(publicos: Sequence[dict], respostas: int = 0) -> str:
    """A justificativa que o decreto pede, já escrita, com a fonte de cada preço usado: a do preço antigo entra sozinha, e a de menos de três preços a pessoa confirma.
    `publicos` são os preços de compras públicas que entraram na conta, e `respostas` quantas empresas responderam ao pedido."""
    n, antigos = len(publicos), sum(1 for p in publicos if p["antigo"])
    if 0 < n + respostas < busca_de_precos.MINIMO:
        achou = f"achou só {n} {'preço' if n == 1 else 'preços'} do mesmo produto na mesma unidade, {_de_onde(publicos)}." if n else "não achou preço do mesmo produto na mesma unidade."
        empresas = f" {respostas} {'empresa respondeu' if respostas == 1 else 'empresas responderam'} ao pedido de preço da prefeitura." if respostas else ""
        return (f"A pesquisa nas compras públicas, do último ano e dos anteriores, {achou}{empresas} "
                "O valor segue com o que foi achado, pelo art. 6º, § 6º, do decreto 826/2023.")
    if antigos:
        entraram = "Entrou na conta 1 preço de compra pública" if n == 1 else f"Entraram na conta {n} preços de compras públicas"
        return (f"O último ano não tem três compras do mesmo produto na base. Por isso {'entrou uma compra mais antiga' if antigos == 1 else f'entraram {antigos} compras mais antigas'}, com o valor "
                f"corrigido pelo IPCA, pelo art. 5º, § 3º, do decreto 826/2023. {entraram}, {_de_onde(publicos)}.")
    return ""


def _montar(v: db.Conexao, processo_id: int, itens: Sequence[dict], mais: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """`mais` é a ação que ainda não foi gravada, para saber o valor que ela deixa."""
    historia = _historia(v, processo_id, itens)
    achados = {l["id"]: dict(l) for l in v.execute("SELECT id, precos, conferido, sem_comparacao, pesquisados_em FROM precos_achados_do_item WHERE id = ANY(%s)", (
        [h[k]["id"] for h in historia.values() for k in ("vale", "antes") if h[k]],)).fetchall()}
    acoes: dict[int, list[dict]] = {}
    for l in v.execute("SELECT a.*, (SELECT x.nome FROM anexo_da_cotacao x WHERE x.acao_id = a.id) AS anexo FROM acao_na_pesquisa_de_precos a "
                       "WHERE a.processo_id = %s ORDER BY a.id", (processo_id,)).fetchall():
        acoes.setdefault(l["item_id"], []).append(dict(l))
    # o valor que saiu da mão da secretaria fica como estava no dia do envio: a resposta de empresa não vence depois dele
    enviou = v.execute("SELECT acao, feito_em FROM andamento_da_compra WHERE processo_id = %s AND etapa = 'pesquisa-de-precos' AND acao <> 'aprovou' ORDER BY id DESC LIMIT 1", (processo_id,)).fetchone()
    hoje = dt.date.fromisoformat(enviou["feito_em"][:10]) if enviou and enviou["acao"] == "enviou" else _hoje()

    def um(i: dict) -> dict[str, Any]:
        h, dele = historia[i["id"]], [*acoes.get(i["id"], ()), *([mais] if mais else [])]
        vale, antes = (achados[h[k]["id"]] if h[k] else None for k in ("vale", "antes"))
        return {**_do_item(i, vale, dele, hoje), "espera": h["espera"], "pedida": h["espera"] and bool(h["pedido"]), "mudou": None, "mudancas": None,
                **(_o_que_mudou(i, antes, vale, dele, hoje, h["a_pedido"]) if vale and antes else {})}
    return [um(i) for i in itens]


def _o_que_mudou(item: dict, antes: dict, depois: dict, acoes: Sequence[dict], hoje: dt.date, a_pedido: bool) -> dict[str, Any]:
    """O que o último resultado trocou neste item, com o que a pessoa já tinha feito nele naquela hora: o valor antes e depois, o preço que entrou e o que saiu, com o porquê."""
    de_entao = [x for x in acoes if x["feita_em"] <= depois["pesquisados_em"]]
    era, ficou = (_do_item(item, x, de_entao, hoje) for x in (antes, depois))
    usava, usa = ({p["id"]: p for p in x["precos"] if p["usa"]} for x in (era, ficou))
    porque = {p["id"]: p["motivo"] for p in ficou["precos"]}
    entrou = [p for n, p in usa.items() if n not in usava]
    saiu = [{**p, "motivo": porque.get(n) or "A pesquisa nova ficou com outras compras no lugar desta."} for n, p in usava.items() if n not in usa]
    return {"mudou": {"em": depois["pesquisados_em"], "a_pedido": a_pedido, "antes": era["unitario"], "agora": ficou["unitario"], "total_antes": era["total"], "total_agora": ficou["total"],
                      "entraram": len(entrou), "sairam": len(saiu)}, "mudancas": {"entrou": entrou, "saiu": saiu}}


def ler(con: db.Conexao, usuario_id: int, processo_id: int, procura: bool = True) -> dict[str, Any] | None:
    """A pesquisa inteira para a tela, ou None quando a compra não existe ou é de outra secretaria. O item sem pesquisa é pesquisado aqui mesmo.
    Com `procura` falso nada é pesquisado nem gravado, e o item sem pesquisa vem com falta "sem_pesquisa": é a leitura de quem acompanha os preços chegando.
    A pesquisa daqui usa as mesmas vagas do preparo. Sem vaga para item nenhum volta vez_da_busca.SEM_VEZ, e quem espera e pergunta de novo é a tela (Fonte.precos, em contato/tela_do_piloto.py)."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        itens = _itens(v, processo_id)
        if not itens:
            return None
        historia = _historia(v, processo_id, itens)
    if procura and (novos := [i for i in itens if not historia[i["id"]]["vale"]]):
        if not vez_da_busca.ha_vaga(con, vez_da_busca.DOS_PRECOS):      # antes de qualquer outro trabalho
            return vez_da_busca.SEM_VEZ
        pergunta, (ditas, sem_vaga) = _ainda_pesquisa(con, usuario_id, processo_id), _o_que_ja_foi_dito(con, usuario_id, processo_id, novos)
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            segue = pergunta(a)
        if segue:
            achados, sozinhos = [], [i for i in novos if i["id"] not in ditas and i["id"] not in sem_vaga]
            if sozinhos:
                with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
                    if vez_da_busca.pegar(v, vez_da_busca.DOS_PRECOS):
                        achados = procurar(v, sozinhos, _hoje())
            if not ditas and not achados:
                return vez_da_busca.SEM_VEZ
            with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
                if pergunta(a):      # a compra pode ter andado durante a procura
                    # e o preço de um item pode ter chegado, do preparo ou de outra página. Fica o que chegou: a linha gravada depois dele seria lida como um pedido de pesquisa nova (_historia), que ninguém fez
                    agora = _historia(a, processo_id, novos)
                    sem_preco = {i["id"] for i in novos if not agora[i["id"]]["vale"]}
                    for i in (i for i in novos if i["id"] in ditas and i["id"] in sem_preco):
                        _gravar(a, usuario_id, processo_id, i, _escolher(a, i, ditas[i["id"]]))
                    pesquisar(a, usuario_id, processo_id, [i for i in achados if i["id"] in sem_preco], _hoje())
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        lista = _montar(v, processo_id, itens)
    return {"itens": lista, "total": sum((i["total"] for i in lista if i["total"] is not None), Decimal("0.00")), "faltam": sum(1 for i in lista if i["falta"])}


def resumo(v: db.Conexao, processo_id: int) -> dict[str, Any] | None:
    """O que os documentos usam: o total e, de cada item, o valor de um, o total e quantos preços valem. None enquanto ninguém pesquisou."""
    itens = _itens(v, processo_id)
    lista = _montar(v, processo_id, itens) if itens else []
    if not any(i["pesquisado_em"] for i in lista):
        return None
    return {"total": sum((i["total"] for i in lista if i["total"] is not None), Decimal("0.00")),
            "itens": [{"item_id": i["item_id"], "unitario": i["unitario"], "total": i["total"], "precos": i["valem"], "falta": i["falta"], "provisorio": i["espera"], "em": i["pesquisado_em"],
                       "justificativa": i["justificativa"] or (i["justificativa_do_sistema"] if i["valem"] >= busca_de_precos.MINIMO else "")} for i in lista]}


def o_que_impede(v: db.Conexao, processo_id: int, acao: str) -> str | None:
    lista = _montar(v, processo_id, _itens(v, processo_id))
    if any(i["falta"] == "sem_pesquisa" for i in lista) or not lista:
        return "Os preços desta compra ainda não foram pesquisados. Abra a pesquisa de preços."
    faltam = [i for i in lista if i["falta"]]
    if not faltam:
        return None
    nomes = ", ".join(i["texto"][:60] for i in faltam[:3]) + (f" e mais {len(faltam) - 3}" if len(faltam) > 3 else "")
    return f"{'Falta 1 item' if len(faltam) == 1 else f'Faltam {len(faltam)} itens'} na pesquisa de preços: {nomes}. Anote o preço de uma empresa ou escreva a justificativa."


def _anexo(anexo: Any) -> tuple[str, str, bytes] | None:
    if not anexo:
        return None
    try:
        nome, dados = str(anexo["nome"]).strip()[-160:], base64.b64decode(anexo["base64"], validate=True)
    except (KeyError, TypeError, ValueError) as erro:
        raise PesquisaInvalida("O arquivo não chegou inteiro, e nada foi gravado. Aperte Anotar a resposta de novo.") from erro
    tipo = next((t for comeco, t in TIPOS_DO_ANEXO.items() if dados.startswith(comeco)), None)
    if not nome or tipo is None:
        raise PesquisaInvalida("O anexo precisa ser um PDF ou uma foto em PNG ou JPG.")
    if len(dados) > ANEXO_MAXIMO:
        raise PesquisaInvalida("O arquivo passa de 4 MB. Mande um menor.")
    return nome, tipo, dados


@contextmanager
def na_vez(con: db.Conexao, usuario_id: int, processo_id: int) -> Iterator[db.Conexao]:
    """A transação que muda a pesquisa. Só abre para quem está com a vez, e confere isso com a trava já segura: o envio que entrou um instante antes já vale."""
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    cadastro = _andamento().do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        if not etapas_da_compra.pode_mexer_nos_precos(_andamento()._quem(usuario), _andamento().ler_para_gravar(a, processo_id, cadastro)):
            raise PesquisaInvalida(FORA_DA_HORA)
        yield a


def justificar_todas(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    """Grava de uma vez a justificativa que o sistema já escreveu em cada item com um ou dois preços. O item sem preço nenhum continua esperando a resposta de uma empresa."""
    with na_vez(con, usuario_id, processo_id) as a:
        prontas = [i for i in _montar(a, processo_id, _itens(a, processo_id)) if i["falta"] == "justificativa" and i["justificativa_do_sistema"]]
        for i in prontas:
            a.execute("INSERT INTO acao_na_pesquisa_de_precos (processo_id, item_id, acao, texto, usuario_id, feita_em) VALUES (%s, %s, 'justificou', %s, %s, %s)",
                      (processo_id, i["item_id"], i["justificativa_do_sistema"], usuario_id, db.agora_iso()))
    return {"feitas": len(prontas)}


def _ja_anotada(a: db.Conexao, processo_id: int, item_id: int, empresa: str, valor: Decimal, dia: dt.date, arquivo: tuple[str, str, bytes]) -> bool:
    """A mesma resposta, com o mesmo arquivo, já está neste item e ninguém a desfez."""
    return a.execute(
        "SELECT 1 FROM acao_na_pesquisa_de_precos c JOIN anexo_da_cotacao x ON x.acao_id = c.id WHERE c.processo_id = %s AND c.item_id = %s AND c.acao = 'cotou' AND c.empresa = %s "
        "AND c.valor = round(%s, 4) AND c.dia = %s AND x.nome = %s AND sha256(x.arquivo) = %s AND NOT EXISTS (SELECT 1 FROM acao_na_pesquisa_de_precos d "
        "WHERE d.processo_id = c.processo_id AND d.acao = 'desfez_a_cotacao' AND d.preco_id = c.id)",
        (processo_id, item_id, empresa, valor, dia, arquivo[0], hashlib.sha256(arquivo[2]).digest())).fetchone() is not None


def anotar(con: db.Conexao, usuario_id: int, processo_id: int, *, item_id: int, acao: str, preco_id: int | None = None, texto: str | None = None, empresa: str | None = None,
           valor: Any = None, dia: str | None = None, anexo: Any = None, devolve: bool = True) -> dict[str, Any]:
    """Grava o que a pessoa fez num item e devolve a pesquisa inteira de novo, com a conta refeita. A tela abre a página em seguida e lê tudo de novo: com `devolve` falso volta só que gravou."""
    if acao not in ("tirou", "pos", "justificou", "cotou", "desfez_a_cotacao"):
        raise PesquisaInvalida("Ação que a pesquisa de preços não conhece.")
    texto = sem_cpf((texto or "").strip())[:2000] or None
    if acao == "tirou" and not texto:
        raise PesquisaInvalida("Escreva por que esse preço saiu.")
    arquivo = _anexo(anexo) if acao == "cotou" else None
    if acao == "cotou":
        try:
            valor, quando = Decimal(str(valor)), dt.date.fromisoformat(str(dia))
        except (ArithmeticError, ValueError) as erro:
            raise PesquisaInvalida("Confira o preço e a data da resposta.") from erro
        if not (empresa or "").strip() or not valor.is_finite() or valor <= 0 or quando > _hoje():
            raise PesquisaInvalida("Diga a empresa, o preço de uma unidade e a data da resposta, que não pode ser depois de hoje.")
        if valor >= MAIOR_PRECO or not MENOR_PRECO <= valor.quantize(MENOR_PRECO, ROUND_HALF_UP) < MAIOR_PRECO:
            raise PesquisaInvalida("Confira o preço de uma unidade: ele vai de R$ 0,0001 até menos de R$ 10 bilhões.")
        empresa = sem_cpf(empresa.strip())[:160]
    else:
        empresa = valor = quando = None
    with na_vez(con, usuario_id, processo_id) as a:
        if a.execute("SELECT 1 FROM item_do_pedido WHERE id = %s AND processo_id = %s", (item_id, processo_id)).fetchone() is None:
            raise PesquisaInvalida("Este item não é desta compra.")
        if acao == "pos":      # guarda o valor do dia em que o preço voltou: o IPCA de um mês publicado depois não mexe nele
            posto = {"acao": "pos", "preco_id": preco_id, "texto": None, "valor": None, "feita_em": db.agora_iso()}
            valor = next((p["vale"] for p in _montar(a, processo_id, [_o_item(a, processo_id, item_id)], posto)[0]["precos"] if p["id"] == preco_id), None)
        # a resposta que se perdeu no caminho faz a página mandar o mesmo envio de novo: ele já está gravado, e não entra duas vezes
        if not (arquivo and _ja_anotada(a, processo_id, item_id, empresa, valor, quando, arquivo)):
            acao_id = a.execute(
                "INSERT INTO acao_na_pesquisa_de_precos (processo_id, item_id, acao, preco_id, texto, empresa, valor, dia, usuario_id, feita_em) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (processo_id, item_id, acao, preco_id if acao in ("tirou", "pos", "desfez_a_cotacao") else None, texto, empresa, valor, quando, usuario_id, db.agora_iso())).fetchone()["id"]
            if arquivo:
                a.execute("INSERT INTO anexo_da_cotacao (acao_id, processo_id, nome, tipo, arquivo) VALUES (%s, %s, %s, %s, %s)", (acao_id, processo_id, *arquivo))
    return (ler(con, usuario_id, processo_id) or {}) if devolve else {"feito": True}


def anexo(con: db.Conexao, usuario_id: int, processo_id: int, *, acao_id: int) -> dict[str, Any] | None:
    """O arquivo da resposta da empresa, para baixar."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        l = v.execute("SELECT nome, tipo, arquivo FROM anexo_da_cotacao WHERE acao_id = %s AND processo_id = %s", (acao_id, processo_id)).fetchone()
    return None if l is None else {"nome": l["nome"], "tipo": l["tipo"], "base64": base64.b64encode(bytes(l["arquivo"])).decode("ascii")}
