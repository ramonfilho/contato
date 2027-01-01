"""A pesquisa de preços de uma compra: o que o sistema achou, o que a pessoa mudou e o valor que sai (27/12/2026, migração 0058).

Entrada: o id do usuário e o do processo. Quem não vê o processo não vê nem mexe em nada, e quem diz isso é o banco.
O que acontece:
1- Antes de a pessoa abrir a página, contato/preparo_dos_precos.py passa por `a_preparar`, `candidatos` e `guardar`: a busca acha as compras, um programa diz quais são o mesmo item, um modelo decide as que
   ele deixou em dúvida, e só as aceitas dão o valor. O serviço feito para um contrato só fica sem preço, com o motivo, e vai direto ao pedido de preço a três empresas.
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
import collections
import datetime as dt
import functools
import hashlib
import json
import re
import time
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from contato import (
    acesso_do_piloto,
    bom_senso_dos_precos,
    busca_de_precos,
    db,
    etapas_da_compra,
    juiz_dos_precos,
    leitura_das_compras,
    respostas_guardadas,
    trava_das_unidades,
)
from contato.cpf_no_texto import sem_cpf

VALE_A_COTACAO = 180        # dias: o preço pedido à empresa vale por seis meses (decreto 826/2023, art. 5º, IV)
ANEXO_MAXIMO = 4_000_000    # bytes
TIPOS_DO_ANEXO = {b"%PDF": "application/pdf", b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg"}
# o que a página manda a pessoa fazer. Não entra na justificativa nem no motivo de um preço, porque os dois vão para o processo
PECA_AS_EMPRESAS = "Peça o preço a pelo menos três empresas."
SEM_MEDIDA_QUE_SIRVA = "O pedido não diz a medida, e as compras achadas não concordam no preço de nenhuma delas."
FORA_POR_LONGE = "Ficou fora porque o valor do item saía longe demais do que já se pagou."
PECA_DE_NOVO = "Uma resposta de empresa passou de seis meses e saiu da conta. Peça o preço de novo."
CONTA = 3                   # a conta de hoje, que o envio da etapa grava com a compra. A 1 é a de antes de o envio gravar a conta, e a compra enviada com ela fica com o valor com que passou.
#                             Na 2, o item com duas medidas possíveis não tinha valor até a pessoa escolher uma
#                             Quem mudar a conta do valor (o arredondamento, a trava, que empresa é a mesma) soma um aqui e deixa a de antes valendo para as compras já enviadas (_do_item)
PROCURA_POR_VEZ_S = 2.0      # a página abre em até 3 segundos: depois disto nenhum item novo começa, e ela pede o resto em seguida
MOSTRA_POR_VEZ_S = 0.5       # o mesmo para o preço que aparece enquanto o modelo confere: o primeiro item não espera o décimo, e a página pede o resto em seguida
VEZ_S = 35                  # segundos: a função da tela para em 30, e depois disso a pergunta que ela deixou no meio pode ser feita por outra
DO_MODELO = ("veredito", "cabem", "por", "porque", "falta", "a_mais")      # o que fica guardado da resposta sobre cada compra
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


def mesma_empresa(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Com o CNPJ das duas, é ele que diz, e a filial é a mesma empresa (os 8 primeiros). Sem o de uma delas, vale o nome. "Silva ME" e "Silva Ltda" podem ser duas empresas."""
    if a.get("cnpj") and b.get("cnpj"):
        return a["cnpj"][:8] == b["cnpj"][:8]
    return mesmo_nome(a, b)


def mesmo_nome(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    return chave_da_empresa(a["empresa"] or "") == chave_da_empresa(b["empresa"] or "")


def so_o_cnpj(escrito: str | None) -> str | None:
    """As letras e os números do CNPJ que a pessoa escreveu, ou None quando o campo ficou vazio."""
    return re.sub(r"[^0-9A-Z]", "", (escrito or "").upper()).removeprefix("CNPJ") or None


def cnpj_fecha(cnpj: str) -> bool:
    """Os dois últimos números fecham a conta dos outros doze. A letra do CNPJ novo vale o código dela menos 48, como manda a Receita."""
    if not re.fullmatch(r"[0-9A-Z]{12}[0-9]{2}", cnpj) or cnpj == "0" * 14:
        return False
    conta = cnpj[:12]
    for _ in range(2):
        resto = sum((ord(c) - 48) * (2 + n % 8) for n, c in enumerate(reversed(conta))) % 11
        conta += str(0 if resto < 2 else 11 - resto)
    return conta == cnpj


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
             "falta": l.get("falta") or "", "extremo": bool(l.get("extremo")), "faixa": l.get("faixa"), "sugerida": bool(l.get("sugerida")), "o_pedido_nao_diz": l.get("o_pedido_nao_diz"),
             "referencia": l.get("referencia"), "lida": l.get("veredito", "mesmo") in ("mesmo", "outra_unidade") and not l.get("por") and (not l.get("leituras") or l["sugerida"]), **({"leituras": l["leituras"]} if l.get("leituras") else {}),
             "fonte": TRIBUNAL if l["id"] > 0 else PORTAL, "semelhanca": round(l["nota"], 2),
             **{k: nomes[l["id"]][k] for k in ("orgao", "cidade", "uf", "empresa", "cnpj")}} for l in achados]


def pesquisar(a: db.Conexao, usuario_id: int, processo_id: int, itens: Sequence[dict], hoje: dt.date) -> int:
    """Procura e guarda o preço dos itens dados, até PROCURA_POR_VEZ_S. O que sobra fica para a chamada seguinte. Devolve quantos itens foram pesquisados."""
    comeco = time.monotonic()
    for feitos, i in enumerate(itens):
        if feitos and time.monotonic() - comeco >= PROCURA_POR_VEZ_S:
            return feitos
        _gravar(a, usuario_id, processo_id, i, _sozinho(a, i, hoje))
    return len(itens)


def _sozinho(v: db.Conexao, item: dict, hoje: dt.date, depressa: bool = False) -> list[dict]:
    """O que o banco acha para um item sem o modelo, com a leitura do preço já acertada. Primeiro valem as compras que o programa leu e achou claras (contato/leitura_das_compras.py), que são as mesmas que vão
    ficar depois da conferência. Sem três delas, valem também as em dúvida que começam pelo nome do item e, por fim, a semelhança do texto. O texto do catálogo diz mais do que as compras dizem ("detergente saneante, aspecto físico líquido"), e às vezes a
    busca com ele junta coisas diferentes, que não dão valor. Aí vale a busca só com o que a pessoa escreveu.
    `depressa` é para o preço que só aparece enquanto o modelo confere: com três compras do último ano que dizem tudo o que o pedido diz, que são as que valem primeiro, as antigas
    não se procuram."""
    do_item = _para_o_juiz(item)

    def precos(respostas: Sequence[dict] | None, compras: Sequence[dict]) -> list[dict]:
        return _pela_medida(item, _escolher(v, item, [{**r, "nota": c["nota"]} for r, c in zip(respostas or (), compras, strict=bool(respostas))]))

    do_ano: list[dict] = []

    def bastam(compras: list[dict]) -> bool:
        for ler_as in (juiz_dos_precos.sem_perguntar, juiz_dos_precos.com_as_duvidas) if depressa else ():
            achados = precos(ler_as(do_item, compras), compras)
            if _da_valor(achados) and sum(l["usa"] and not l["falta"] for l in achados) >= busca_de_precos.MINIMO:
                do_ano.extend(achados)
                return True
        return False
    compras = busca_de_precos.para_conferir(v, _texto(item), hoje, (), item["texto"] or "", juiz_dos_precos.nao_tira(do_item), bastam)
    if do_ano:
        return do_ano
    for respostas in (juiz_dos_precos.sem_perguntar(do_item, compras), juiz_dos_precos.com_as_duvidas(do_item, compras)):
        achados = precos(respostas, compras)
        if _da_valor(achados):
            return achados

    def com(texto: str) -> list[dict]:
        do_item = {**_para_o_juiz(item), "texto": texto}
        return busca_de_precos.achar(v, texto, item["unidade"] or "unidade", hoje, float(item["quantidade"]), lambda linhas: bom_senso_dos_precos.sem_modelo(do_item, juiz_dos_precos.que_podem_servir(do_item, linhas), _orgaos_daqui(v, linhas)),
                                     functools.partial(bom_senso_dos_precos.falta_ver_as_antigas, do_item))
    achados = com(_texto(item))
    if item["texto"] and item["descricao"] and not _da_valor(achados) and _da_valor(so_do_pedido := com(item["texto"])):
        return so_do_pedido
    return achados


def _pela_medida(item: dict, achados: list[dict]) -> list[dict]:
    """Os preços com a medida que a pessoa escolhe, quando o pedido não a diz: a diária ou o mês da van, o pacote de 1 ou de 5 quilos. Sem o que escolher, eles voltam como vieram."""
    quantidade, falta = float(item["quantidade"]), ""
    if busca_de_precos.em_duvida(achados):
        return achados      # cada compra já veio com as duas leituras, e a página pergunta qual vale
    if de_cada := bom_senso_dos_precos.pelo_tamanho(_para_o_juiz(item), achados):      # a conta sabe qual pacote é qual, e o modelo não precisa ser perguntado
        achados, falta = busca_de_precos.dar_faixas(achados, de_cada, quantidade), "o tamanho do pacote"
    elif busca_de_precos.pergunta_a_medida(achados, quantidade):
        achados, falta = busca_de_precos.dar_faixas(achados, {}, quantidade, por_medida=True), "por qual medida o preço é pago"
        achados = _a_que_da_valor(achados)
    return [{**l, "o_pedido_nao_diz": l.get("o_pedido_nao_diz") or falta} for l in achados] if any(l.get("faixa") for l in achados) else achados


def _a_que_da_valor(achados: list[dict]) -> list[dict]:
    """A medida sugerida é a da maioria das compras. Quando os preços dela vão longe demais um do outro e não dão valor, vale a seguinte: o freezer por diária ia de R$ 22 a R$ 277, e por mês saía a R$ 649."""
    if _da_valor(achados):
        return achados
    contadas = collections.Counter(l["faixa"] for l in achados if l.get("faixa"))
    for nome, _ in contadas.most_common():
        outra = [{**l, "sugerida": l.get("faixa") == nome} for l in busca_de_precos.da_faixa(achados, nome)]
        if _da_valor(outra):
            return outra
    return achados


def _da_valor(achados: Sequence[dict]) -> bool:
    """As compras achadas dão um preço. Com a medida já escolhida, ele vale também quando elas não concordam, e sai escrito como incerto."""
    return any(l["usa"] for l in achados) and (busca_de_precos.em_duvida(achados) or not bom_senso_dos_precos.a_cotar(achados))


def _enquanto_confere(con: db.Conexao, usuario_id: int, processo_id: int, itens: Sequence[dict]) -> dict[int, dict[str, Any]]:
    """{item_id: a linha que `pesquisar` gravaria}, para a página ter um preço antes de o modelo responder. Nada se grava aqui: o envio, a tabela e a história do item não veem este preço, e a conferência é
    que dá o valor. Para em MOSTRA_POR_VEZ_S, com pelo menos um item, e nada se procura para o item que não cabe nesta chamada: a página pede um item por vez, com seis pedidos ao mesmo tempo (compra.js). O item a que o banco
    sozinho não dá valor, e em que o modelo já leu todas as compras uma vez, mostra o preço dessa leitura."""
    comeco, achados = time.monotonic(), {}
    for i in itens:
        if achados and time.monotonic() - comeco >= MOSTRA_POR_VEZ_S:
            break
        with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
            linhas = _sozinho(v, i, _hoje(), depressa=True)
        ditas = {} if _da_valor(linhas) else _o_que_ja_foi_dito(con, usuario_id, processo_id, [i])
        with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
            linhas = _escolher(v, i, ditas[i["id"]]) if ditas else linhas
            achados[i["id"]] = {"precos": json.loads(json.dumps(_com_nomes(v, linhas), ensure_ascii=False)), "conferido": False, "sem_comparacao": None, "pesquisados_em": db.agora_iso()}
    return achados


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
    # dizer a medida responde sobre o pedido, e não sobre a lista de compras: o provisório continua esperando a conferência, e a resposta vale sobre o resultado
    mexeu = {(l["item_id"], conferido): l["quando"] if conferido else l["sem_a_medida"] for l in v.execute(
        "SELECT item_id, max(feita_em) AS quando, max(feita_em) FILTER (WHERE acao <> 'escolheu') AS sem_a_medida FROM acao_na_pesquisa_de_precos WHERE processo_id = %s GROUP BY item_id",
        (processo_id,)).fetchall() for conferido in (True, False)}
    enviou = v.execute("SELECT max(feito_em) AS quando FROM andamento_da_compra WHERE processo_id = %s AND etapa = 'pesquisa-de-precos' AND acao = 'enviou'", (processo_id,)).fetchone()["quando"]
    saida = {}
    for item_id, todas in linhas.items():
        vistas = [l for n, l in enumerate(todas) if l["conferido"] or n == 0]
        vale, antes = (vistas[-1:] or [None])[0], (vistas[-2:-1] or [None])[0]
        pedido, confirmou = todas[-1] if todas and todas[-1] is not vale else None, max(mexeu.get((item_id, bool(vale and vale["conferido"]))) or "", enviou or "")
        # o relógio marca o segundo. No mesmo segundo, a ação vem depois do preço provisório, que ela viu, e antes do pedido, que é a última coisa que ela fez
        confirmado = bool(todas) and (confirmou > pedido["pesquisados_em"] if pedido else confirmou >= vale["pesquisados_em"])
        saida[item_id] = {"vale": vale, "antes": antes, "pedido": pedido, "ultima": (todas[-1:] or [None])[0], "a_pedido": bool(antes) and any(antes["id"] < l["id"] < vale["id"] for l in todas),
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
    `dito` é a resposta que o modelo já deu sobre cada compra, e ele não é perguntado de novo. `nomes` são os nomes que valem."""
    if tipo is not None:
        nomes = _guardar_o_tipo(con, usuario_id, processo_id, item_id, tipo)["nomes"]
    if not isinstance(nomes, (list, tuple)) or len(nomes) > 3 or not all(isinstance(n, str) and len(n) <= 80 for n in nomes):
        raise PesquisaInvalida("A procura aceita até 3 outros nomes, de até 80 letras.")
    # a busca é só leitura. Dentro da gravação ela segurava a trava única do banco: os dez itens de uma compra iam em fila, e a gravação de qualquer outra pessoa esperava por eles
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        item = _o_item(v, processo_id, item_id)
        achados = busca_de_precos.para_conferir(v, _texto(item), _hoje(), nomes, item["texto"] or "", juiz_dos_precos.nao_tira(_para_o_juiz(item), nomes))
    ha_um_ano = _hoje() - dt.timedelta(days=365)
    lista = [{"id": l["id"], "nota": round(l["nota"], 3), "unidade": l["unidade"], "descricao": l["descricao"], "nova": l["dia"] > ha_um_ano} for l in achados]
    para_o_juiz, prefeitura = _para_o_juiz(item), acesso_do_piloto.numero_da_prefeitura(con, usuario_id)
    for c in lista:
        c["chave"] = juiz_dos_precos.chave_da_compra(para_o_juiz, c)
    ditas = _ja_ditas(con, juiz_dos_precos.DO_PAR, [c["chave"] for c in lista], prefeitura, conta)
    lista = [{**c, "dito": ditas.get(c["chave"])} for c in lista]
    # os preços das compras claras concordam? O modelo não vê preço, e a resposta é só sim ou não
    respostas = juiz_dos_precos.sem_perguntar(para_o_juiz, lista, nomes, {c["id"]: c["dito"] for c in lista if c["dito"]})
    if respostas:
        with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
            bastam = _da_valor(_escolher(v, item, [{**r, "nota": c["nota"]} for r, c in zip(respostas, lista, strict=True)]))
    return {"candidatos": lista, "nomes": list(nomes), "bastam": bool(respostas and bastam)}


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
    return {"texto": _texto(item), "escrito": item["texto"] or "", "unidade": item["unidade"] or "unidade", "quantidade": float(item["quantidade"])}


def _guardar_o_tipo(con: db.Conexao, usuario_id: int, processo_id: int, item_id: int, tipo: dict) -> dict[str, Any]:
    """O tipo do item que vale: o da primeira vez em que as três respostas do modelo chegaram. A resposta com menos votos serve agora e não se guarda."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        item = _o_item(v, processo_id, item_id)
    chave, tipo = juiz_dos_precos.chave_do_item(_para_o_juiz(item)), {**tipo, "depende_de": sem_cpf(tipo["depende_de"]), "nomes": [sem_cpf(n) for n in tipo["nomes"]]}
    if not tipo.get("inteira"):
        return tipo
    return respostas_guardadas.primeiras(con, "tipo_do_item", {chave: tipo}, prefeitura=acesso_do_piloto.numero_da_prefeitura(con, usuario_id))[chave]


def _orgaos_daqui(v: db.Conexao, linhas: Sequence[dict]) -> frozenset[int]:
    """Os órgãos da cidade desta prefeitura, entre os que fizeram as compras achadas: a prefeitura, as autarquias, os fundos e a câmara."""
    cidade = v.execute("SELECT slug FROM prefeitura").fetchone()
    orgaos = v.execute("SELECT id, cidade FROM orgao_do_preco WHERE id = ANY(%s) AND cidade IS NOT NULL", (sorted({l["orgao_id"] for l in linhas}),)).fetchall() if cidade else []
    return frozenset(o["id"] for o in orgaos if busca_de_precos.sem_acento(o["cidade"]).strip().replace(" ", "-") == cidade["slug"])


def _escolher(a: db.Conexao, item: dict, conferencia: Sequence[dict]) -> list[dict]:
    """Os preços do item a partir do que o modelo disse de cada compra. A leitura do preço (do quilo ou do saco, da unidade ou do contrato inteiro) é da conta, em bom_senso_dos_precos."""
    linhas = busca_de_precos.pelos_numeros(a, [int(c["id"]) for c in conferencia])
    todas, do_item = [{**linhas[c["id"]], **c} for c in conferencia if c["id"] in linhas], _para_o_juiz(item)
    daqui = _orgaos_daqui(a, todas)
    ref = bom_senso_dos_precos.referencia(do_item, todas, daqui)
    achados = busca_de_precos.escolher_conferidos(bom_senso_dos_precos.reler(do_item, todas, ref, daqui), _hoje(), float(item["quantidade"]))
    return [{**l, "referencia": ref} for l in achados]


def _o_que_ja_foi_dito(con: db.Conexao, usuario_id: int, processo_id: int, itens: Sequence[dict]) -> dict[int, list[dict]]:
    """{item: conferência}, só do item em que o programa e o que o modelo já respondeu bastam para o preço, com os nomes que ele já deu."""
    prefeitura = acesso_do_piloto.numero_da_prefeitura(con, usuario_id)
    chaves = {i["id"]: juiz_dos_precos.chave_do_item(_para_o_juiz(i)) for i in itens}
    tipos, saida = _ja_ditas(con, "tipo_do_item", list(chaves.values()), prefeitura, conta=False), {}
    for i in itens:
        if (tipo := tipos.get(chaves[i["id"]])) and not tipo["so_deste_contrato"]:
            achado = candidatos(con, usuario_id, processo_id, item_id=i["id"], tipo=tipo, conta=False)
            compras = achado["candidatos"]
            if respostas := juiz_dos_precos.sem_perguntar(_para_o_juiz(i), compras, achado["nomes"], {c["id"]: c["dito"] for c in compras if c["dito"]}):
                saida[i["id"]] = [{**r, "nota": c["nota"]} for r, c in zip(respostas, compras, strict=True)]
    return saida


def guardar(con: db.Conexao, usuario_id: int, processo_id: int, *, item_id: int, conferencia: Any = (), sem_comparacao: str | None = None, como_estava: str | None = None,
            tipo: dict | None = None, tipos: dict | None = None, so_respostas: bool = False) -> dict[str, Any]:
    """Grava a pesquisa de um item já conferida. `conferencia` é uma lista de {id, nota, veredito, cabem, por, porque, falta, a_mais, chave}, e `sem_comparacao` é por que o serviço feito para um contrato só não
    tem preço comparável. A compra que passou da etapa enquanto o modelo respondia não muda: guardou volta falso.
    `espalhados` são as compras que o preparo ainda separa em tipos, porque os preços se espalharam. A resposta dele volta em `tipos`: {"chave", "nao_diz", "de_cada": [[lugar na lista, nome]]}.
    `so_respostas` guarda o que o modelo já leu e não fecha o item, porque o tempo acabou antes do resto."""
    if not isinstance(conferencia, (list, tuple)) or len(conferencia) > CONFERENCIA_MAXIMA:
        raise PesquisaInvalida("A conferência não chegou inteira.")
    # vale a primeira resposta que o modelo deu sobre cada compra, e o preço sai dela: a mesma compra, com a mesma base, dá sempre o mesmo valor
    novas = {c["chave"]: {k: sem_cpf(c[k]) if k == "porque" else c[k] for k in DO_MODELO} for c in conferencia if c.get("chave")}
    dela = {"prefeitura": acesso_do_piloto.numero_da_prefeitura(con, usuario_id)}
    valendo = respostas_guardadas.primeiras(con, "par_de_precos", novas, **dela)
    if so_respostas:
        return {"guardou": False}
    conferencia = [{**{k: v for k, v in c.items() if k != "chave"}, **valendo.get(c.get("chave"), {})} for c in conferencia]
    if tipo:
        _guardar_o_tipo(con, usuario_id, processo_id, item_id, tipo)
    if tipos and (chave := tipos.get("chave")):
        tipos = {"nao_diz": sem_cpf(str(tipos["nao_diz"]))[:200], "de_cada": [[int(k), sem_cpf(str(nome))[:60]] for k, nome in tipos["de_cada"]]}
        tipos = respostas_guardadas.primeiras(con, "tipos_do_item", {chave: tipos}, **dela)[chave]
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
        espalhados, achados, vago = [], _pela_medida(item, achados), leitura_das_compras.so_o_nome(_para_o_juiz(item))
        # os preços das compras que o programa achou claras são da mesma coisa, por mais longe que estejam um do outro
        if not busca_de_precos.em_duvida(achados) and not any(l.get("faixa") for l in achados) and busca_de_precos.espalhou(achados, busca_de_precos.ESPALHADO_SEM_DETALHE if vago else busca_de_precos.ESPALHADO) and (vago or not (busca_de_precos.sao_claras(achados) and _da_valor(achados))):
            espalhados = [l for l in achados if l["vale"] is not None and l["veredito"] != "reserva"]
            if tipos is not None:
                achados = busca_de_precos.dar_faixas(achados, {espalhados[k - 1]["id"]: nome for k, nome in tipos["de_cada"] if 0 < k <= len(espalhados)}, float(item["quantidade"]))
                if any(l.get("faixa") for l in achados):
                    achados = [{**l, "o_pedido_nao_diz": (tipos.get("nao_diz") or "de que tipo o item é").strip(" .")} for l in achados]
        if tipos is not None or not espalhados:
            _gravar(a, usuario_id, processo_id, item, achados, True, sem_cpf(sem_comparacao)[:600] if sem_comparacao else None)
            return {"guardou": True, "valem": sum(l["usa"] for l in achados), "pronto": True}
    chave = juiz_dos_precos.chave_dos_tipos(_para_o_juiz(item), espalhados)
    if ja := respostas_guardadas.ler(con, "tipos_do_item", [chave], **dela).get(chave):        # a mesma pergunta já foi paga
        return guardar(con, usuario_id, processo_id, item_id=item_id, conferencia=conferencia, como_estava=como_estava, tipos=ja)
    return {"guardou": True, "valem": None, "pronto": False, "espalhados": [l["id"] for l in espalhados], "chave_dos_tipos": chave}


def _do_item(item: dict, achado: dict | None, acoes: Sequence[dict], hoje: dt.date, conta_usada: int = CONTA) -> dict[str, Any]:
    """O item como a tela mostra: o que o sistema achou, com o que a pessoa mudou por cima, e a conta do valor. `conta_usada` é a conta com que a compra passou da etapa. Na 1, a de antes, a trava do
    valor absurdo não existia, a metade do centavo ia para qualquer lado e a mesma empresa era a do mesmo nome. Até a 2, o item com duas medidas esperava a pessoa."""
    de_antes, esperava = conta_usada < 2, conta_usada < 3
    o_meio, da_moeda = (busca_de_precos.meio_de_antes, busca_de_precos.da_moeda_de_antes) if de_antes else (busca_de_precos.meio, busca_de_precos.da_moeda)
    precos = {p["id"]: {**p, "mexido": False} for p in (achado or {}).get("precos", [])}
    cotacoes: dict[int, dict] = {}
    justificativa, nao_diz = "", next((p["o_pedido_nao_diz"] for p in precos.values() if p.get("o_pedido_nao_diz")), None)
    # a medida já vem escolhida, com a conta feita, e quem não mexe em nada segue com ela. A que a pessoa escolheu entra antes do resto: o preço que ela tirou ou pôs continua valendo por cima
    sugerida, medidas = next((p["faixa"] for p in precos.values() if p.get("sugerida")), None), {n for p in precos.values() for n in (p.get("faixa"), *(p.get("leituras") or ()))}
    escolheu = next((x["texto"] for x in reversed(acoes) if x["acao"] == "escolheu" and x["texto"] in medidas), None)
    escolhida = escolheu or sugerida
    duvida = busca_de_precos.em_duvida(list(precos.values()))
    if escolhida and (escolheu or not esperava if duvida else escolhida != sugerida):
        precos = {p["id"]: p for p in busca_de_precos.da_faixa(list(precos.values()), escolhida)}
    if duvida and not esperava:         # a pesquisa guardada na conta 2 ainda diz que falta a resposta
        precos = {k: {**p, "motivo": "Já há preços bastantes do mesmo produto."} if p["motivo"] == busca_de_precos.FALTA_A_MEDIDA else p for k, p in precos.items()}
    faixas = _faixas(list(precos.values()), None if esperava else escolhida) if nao_diz or duvida else []
    # até a conta 2, sem a resposta da pessoa nenhum preço valia, nem o que ela pôs de volta. Quando nenhuma das medidas tinha preços que concordam, o item ficava a cotar
    sem_resposta = duvida and not escolheu and esperava
    # o valor absurdo não vira preço: as compras saem da conta antes das escolhas da pessoa, e a que ela põe de volta, ou a resposta de uma empresa, vale
    # entre a caixa e a unidade e entre o rolo e o metro, a distância do que já se pagou é o tamanho da embalagem. Ela vira aviso (_longe), e o valor fica
    if a_cotar := "" if de_antes else SEM_MEDIDA_QUE_SIRVA if sem_resposta and not faixas else bom_senso_dos_precos.a_cotar(
            list(precos.values()), escolheu is not None or (duvida and not esperava), escolhida is not None and not esperava):
        precos = {k: {**p, "usa": False, "motivo": FORA_POR_LONGE} if p["usa"] else p for k, p in precos.items()}
    for x in acoes:
        if x["acao"] in ("tirou", "pos") and x["preco_id"] in precos:
            p = precos[x["preco_id"]]
            if sem_resposta and faixas and p.get("leituras") and x["acao"] == "pos":
                continue
            p.update(usa=x["acao"] == "pos", mexido=True, motivo=x["texto"] or "")
            if p["usa"] and p["vale"] is None:      # o antigo que a pessoa põe entra corrigido, como manda o art. 5º, § 3º
                conta = busca_de_precos.correcao(dt.date.fromisoformat(p["dia"]), dt.date.fromisoformat(x["feita_em"][:10])) if p["antigo"] else None
                p.update(conta=conta, vale=float(x["valor"]) if x["valor"] else da_moeda(p["preco"] * (conta["vezes"] if conta else 1)))
        elif x["acao"] == "justificou":
            justificativa = x["texto"] or ""
        elif x["acao"] == "cotou":
            velha = (hoje - x["dia"]).days > VALE_A_COTACAO
            cotacoes[x["id"]] = {"id": x["id"], "empresa": x["empresa"], "cnpj": x.get("cnpj"), "preco": float(x["valor"]), "vale": float(x["valor"]), "dia": x["dia"].isoformat(), "usa": not velha, "velha": velha,
                                 "motivo": "A resposta tem mais de seis meses, que é o prazo do art. 5º, IV, do decreto 826/2023." if velha else "", "anexo": x["anexo"], "fonte": "Resposta da empresa"}
        elif x["acao"] == "desfez_a_cotacao":
            cotacoes.pop(x["preco_id"], None)
    # a empresa que respondeu de novo conta uma vez só, com a proposta mais nova. A outra continua na lista e no processo, com o motivo
    ordem = sorted(cotacoes.values(), key=lambda c: (c["dia"], c["id"]))
    for n, c in enumerate(ordem):
        if nova := next((d for d in reversed(ordem[n + 1:]) if (mesmo_nome if de_antes else mesma_empresa)(c, d)), None):
            c.update(usa=False, velha=False, motivo=f"A mesma empresa tem outra resposta, de {dt.date.fromisoformat(nova['dia']):%d/%m/%Y}, e cada empresa conta uma vez.")
    valem = [p["vale"] for p in (*precos.values(), *cotacoes.values()) if p["usa"]]
    centro = o_meio(valem)
    unitario = None if centro is None else Decimal(str(da_moeda(centro))) if centro < 1 else _centavos(centro)
    if de_antes:        # o preço de cada compra e de cada resposta também sai escrito como saía: a metade ia para o par, e R$ 2,665 era R$ 2,66. O valor do item já está feito, e não muda
        for p in (*precos.values(), *cotacoes.values()):
            p.update({k: float(round(Decimal(str(p[k])), 2)) for k in ("preco", "vale") if p[k] is not None and p[k] >= 1})
    falta = ("medida" if unitario is None and sem_resposta and faixas else "sem_preco" if unitario is None else "justificativa" if len(valem) < busca_de_precos.MINIMO and not justificativa.strip() else None) if achado else "sem_pesquisa"
    # o provisório já sai escrito como provisório, e a tabela da compra enviada com a conta de antes continua com as frases com que foi aprovada
    incerto = _incerto(list(precos.values()), float(item["quantidade"])) if (achado or {}).get("conferido") and not de_antes else None
    incerto = (None if esperava or unitario is None else _longe(float(unitario), list(precos.values()), duvida) or (None if duvida else _por_outra_medida(item, list(precos.values()), escolhida))) or incerto
    # quem já vendeu, para a pessoa saber a quem pedir: uma vez cada empresa, a mais recente primeiro
    vendeu = {p["cnpj"]: {"empresa": p["empresa"], "cnpj": p["cnpj"], "cidade": p["cidade"], "dia": p["dia"], "preco": p["preco"]}
              for p in sorted(precos.values(), key=lambda p: p["dia"]) if p.get("cnpj")}
    sem_comparacao, poucos = (achado or {}).get("sem_comparacao"), len(valem) < busca_de_precos.MINIMO
    if publicos := [p for p in precos.values() if p["usa"]]:       # a pessoa pôs de volta uma compra que a trava tirou, e a decisão é dela
        a_cotar = ""
    motivo = sem_comparacao or a_cotar
    # na dúvida de medida basta um clique, e a pergunta já diz o que fazer quando nenhuma serve
    o_que_fazer = "" if falta == "medida" else PECA_DE_NOVO if poucos and any(c["velha"] for c in cotacoes.values()) else PECA_AS_EMPRESAS if achado and (not valem or incerto or (poucos and sem_comparacao)) else ""
    return {"item_id": item["id"], "texto": item["texto"], "descricao": item["descricao"], "quantidade": item["quantidade"], "unidade": item["unidade"] or "unidade",
            "precos": list(precos.values()), "cotacoes": list(cotacoes.values()), "valem": len(valem), "unitario": unitario,
            "total": None if unitario is None else _centavos(unitario * item["quantidade"]), "falta": falta, "justificativa": justificativa,
            "conferido": bool((achado or {}).get("conferido")), "sem_comparacao": sem_comparacao, "o_que_fazer": o_que_fazer, "incerto": incerto or (_o_pedido_diz_pouco(item, [p for p in precos.values() if p["usa"]], bool(nao_diz)) if (achado or {}).get("conferido") and not de_antes else None),
            "a_cotar": a_cotar,
            "escolha": {"frase": f"O pedido não diz {nao_diz}." if nao_diz else "O pedido é por unidade.", "faixas": faixas, "escolhida": escolhida, "da_pessoa": escolheu is not None, "pendente": bool(sem_resposta and faixas),
                        "o_pedido_diz": not nao_diz, "provavel": duvida} if nao_diz or len(faixas) > 1 else None,
            "justificativa_do_sistema": _sem_comparar(motivo, bool(valem)) if motivo else _explica(publicos, sum(1 for c in cotacoes.values() if c["usa"])), "quem_vendeu": list(vendeu.values())[::-1][:8], "pesquisado_em": (achado or {}).get("pesquisados_em")}


def _faixas(precos: Sequence[dict], no_valor: str | None) -> list[dict[str, Any]]:
    """As faixas que a pessoa escolhe com um clique, da mais barata à mais cara, com o menor, o maior e o preço do meio de cada uma. A de compras que não concordam entre si não aparece, a não ser a que já
    está no valor: sem ela a caneta só oferecia a caixa com 50, e quem clicava saía com R$ 25,00 cada."""
    nomes = dict.fromkeys(n for p in precos if p["vale"] is not None for n in (p.get("leituras") or (p.get("faixa"),)) if n)
    contas = {n: busca_de_precos.da_faixa(precos, n) for n in nomes}
    lidas = [(n, sorted(p["vale"] for p in c if p["usa"])) for n, c in contas.items() if n == no_valor or not bom_senso_dos_precos.a_cotar(c, True)]
    return sorted(({"nome": n, "quantos": len(v), "menor": v[0], "maior": v[-1], "meio": busca_de_precos.meio(v)} for n, v in lidas if v), key=lambda f: f["meio"])


def _longe(valor: float, precos: Sequence[dict], com_medida: bool) -> dict[str, Any] | None:
    """O valor dez vezes acima ou abaixo da maioria das compras lidas nunca sai como resolvido, venha ele de onde vier. Com `com_medida`, também o que fica longe do que a prefeitura já pagou."""
    lidas = [p["vale"] for p in precos if p["vale"] is not None and p.get("lida", True)]
    frase = ""
    if meio := bom_senso_dos_precos.da_maioria(valor, lidas):
        vezes = f"{max(valor / meio, meio / valor):.0f} vezes {'maior' if valor > meio else 'menor'}"
        frase = f"{busca_de_precos.reais(valor)} é {vezes} que o preço do meio das {len(lidas)} compras lidas, {busca_de_precos.reais(meio)}."
    elif com_medida:
        daqui = next((p["referencia"] for p in precos if p.get("referencia")), {}).get("daqui")
        frase = bom_senso_dos_precos.longe(valor, {"daqui": daqui} if daqui else {}, "")
    return {"menor": min(lidas), "maior": max(lidas), "frase": f"O valor é incerto: {frase[0].lower() + frase[1:] if frase[:2] == 'O ' else frase}"} if frase else None


def _por_outra_medida(item: Mapping[str, Any], precos: Sequence[dict], escolhida: str | None) -> dict[str, Any] | None:
    """O prego pedido em 2.000 unidades, com o preço do quilo: o programa não sabe quantos vêm em um quilo. No serviço, a "unidade" do pedido é mesmo a diária ou o mês."""
    usados, medida = [p["vale"] for p in precos if p["usa"]], (escolhida or "").removeprefix("por ")
    if not usados or not trava_das_unidades.medida_de(medida)[0] or trava_das_unidades.nome(item["unidade"]) not in trava_das_unidades.SEM_MEDIDA or juiz_dos_precos.e_servico(_para_o_juiz(item)):
        return None
    return {"menor": min(usados), "maior": max(usados), "frase": f"O valor é incerto: o pedido é por unidade, e o preço é por {medida}. As compras não dizem quantas unidades vêm em um {medida}."}


def _incerto(precos: Sequence[dict], quantidade: float = 0) -> dict[str, Any] | None:
    """Por que o valor é incerto, com o menor e o maior preço achado, ou None. A compra que não diz a medida que o pedido pede pode ser de uma coisa menor."""
    usados = [p for p in precos if p["usa"]]
    largo = busca_de_precos.espalhou(precos)
    if largo or bom_senso_dos_precos.discordam([p["vale"] for p in usados]):
        largo = largo or {"menor": min(p["vale"] for p in usados), "maior": max(p["vale"] for p in usados)}
        return {**largo, "frase": f"O valor é incerto: os preços deste item vão de {busca_de_precos.reais(largo['menor'])} a {busca_de_precos.reais(largo['maior'])}."}
    if usados and quantidade >= busca_de_precos.MIL and not any(p.get("quantidade", quantidade) and p.get("quantidade", quantidade) >= busca_de_precos.COMPRA_CONTADA for p in usados):
        return {"menor": min(p["vale"] for p in usados), "maior": max(p["vale"] for p in usados),
                "frase": f"O valor é incerto: o pedido é de {quantidade:,.0f} unidades, e as compras achadas são de poucas. O preço delas pode ser o do contrato inteiro.".replace(",", ".", 1)}
    dizem = sum(not p.get("falta") for p in usados)
    if usados and dizem < len(usados) and dizem < busca_de_precos.MINIMO:
        medida = next(p["falta"] for p in usados if p.get("falta")).removeprefix("não diz ")
        quantas = "nenhuma compra achada diz" if not dizem else f"só {dizem} das {len(usados)} compras {'diz' if dizem == 1 else 'dizem'}"
        return {"menor": min(p["vale"] for p in usados), "maior": max(p["vale"] for p in usados), "frase": f"O valor é incerto: {quantas} {medida}, que o pedido pede."}
    return None


def _so_de_um_tamanho(item: Mapping[str, Any], usados: Sequence[dict]) -> dict[str, Any] | None:
    """O pedido do pacote que não diz quanto vem nele, quando os preços são todos do mesmo tamanho: a pessoa precisa saber qual é."""
    ditos = {trava_das_unidades.do_pacote(p) for p in usados} - {None}
    if trava_das_unidades.embalagem(item["unidade"]) not in trava_das_unidades.DE_UMA_COISA_SO or trava_das_unidades.quantas_vem(item) or trava_das_unidades.do_pacote(item) or len(ditos) != 1:
        return None
    grupo, tamanho = ditos.pop()
    return {"menor": min(p["vale"] for p in usados), "maior": max(p["vale"] for p in usados), "frase": f"O pedido não diz quanto vem em cada pacote. Estes preços são de pacotes de {trava_das_unidades.da_medida(tamanho, grupo)}."}


def _o_pedido_diz_pouco(item: Mapping[str, Any], usados: Sequence[dict], perguntou: bool) -> dict[str, Any] | None:
    """O aviso do pedido que não diz o que muda o preço: o tamanho do pacote, ou nada além do nome da coisa ("tablet"). A página que já pergunta não avisa de novo."""
    if not usados or perguntou:
        return None
    if leitura_das_compras.so_o_nome(_para_o_juiz(item)):
        return {"menor": min(p["vale"] for p in usados), "maior": max(p["vale"] for p in usados),
                "frase": f'O pedido só diz "{(item["texto"] or "").strip().lower()}", sem medida nem tipo. As compras achadas podem ser de tipos diferentes, e o preço muda com isso.'}
    return _so_de_um_tamanho(_para_o_juiz(item), usados)      # com o que a pessoa escreveu, e não só a descrição do Catálogo Federal, que não diz o "pacote de 5 kg"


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
    if antigos and n - antigos >= busca_de_precos.MINIMO:      # com a antiga na conta, a do último ano que ficava longe das outras voltou a valer
        return (f"Entraram na conta {n} preços de compras públicas, {_de_onde(publicos)}: {n - antigos} do último ano e {antigos} {'mais antiga' if antigos == 1 else 'mais antigas'}, com o valor "
                "corrigido pelo IPCA, pelo art. 5º, § 3º, do decreto 826/2023.")
    if antigos:
        entraram = "Entrou na conta 1 preço de compra pública" if n == 1 else f"Entraram na conta {n} preços de compras públicas"
        return (f"O último ano não tem três compras do mesmo produto que valham na conta. Por isso {'entrou uma compra mais antiga' if antigos == 1 else f'entraram {antigos} compras mais antigas'}, com o valor "
                f"corrigido pelo IPCA, pelo art. 5º, § 3º, do decreto 826/2023. {entraram}, {_de_onde(publicos)}.")
    return ""


def _montar(v: db.Conexao, processo_id: int, itens: Sequence[dict], mais: dict[str, Any] | None = None, mostra: Mapping[int, dict] | None = None) -> list[dict[str, Any]]:
    """`mais` é a ação que ainda não foi gravada, para saber o valor que ela deixa. `mostra` é o preço de _enquanto_confere, e só vale para o item sem nenhuma pesquisa guardada."""
    historia = _historia(v, processo_id, itens)
    # o valor que saiu da mão da secretaria fica como estava no dia do envio: a resposta de empresa não vence depois dele, e a conta é a daquele dia
    enviou = v.execute("SELECT acao, feito_em, conta_dos_precos FROM andamento_da_compra WHERE processo_id = %s AND etapa = 'pesquisa-de-precos' AND acao <> 'aprovou' ORDER BY id DESC LIMIT 1",
                       (processo_id,)).fetchone()
    passou = bool(enviou and enviou["acao"] == "enviou")
    hoje, conta_usada = (dt.date.fromisoformat(enviou["feito_em"][:10]), enviou["conta_dos_precos"] or 1) if passou else (_hoje(), CONTA)
    if conta_usada < 2:         # na conta de antes valia a última linha da pesquisa, conferida ou não, e não havia pedido de pesquisa nova
        historia = {k: {**h, "vale": h["ultima"], "antes": None, "pedido": None} for k, h in historia.items()}
    achados = {l["id"]: dict(l) for l in v.execute("SELECT id, precos, conferido, sem_comparacao, pesquisados_em FROM precos_achados_do_item WHERE id = ANY(%s)", (
        [h[k]["id"] for h in historia.values() for k in ("vale", "antes") if h[k]],)).fetchall()}
    # a resposta de quem recebeu o pedido se escolhe na lista, com o mesmo nome escrito, e o CNPJ dela é o que está lá
    # (menos o da empresa tirada da lista, e o do nome que duas empresas da lista têm)
    cnpjs = {(l["item_id"], l["empresa"]): l["cnpj"] for l in v.execute(
        "SELECT item_id, empresa, min(cnpj) AS cnpj FROM consulta_a_empresa c WHERE processo_id = %s AND cnpj IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM consulta_a_empresa d WHERE d.consulta_id = c.id) GROUP BY item_id, empresa HAVING count(DISTINCT cnpj) = 1", (processo_id,)).fetchall()}
    acoes: dict[int, list[dict]] = {}
    for l in v.execute("SELECT a.*, (SELECT x.nome FROM anexo_da_cotacao x WHERE x.acao_id = a.id) AS anexo FROM acao_na_pesquisa_de_precos a "
                       "WHERE a.processo_id = %s ORDER BY a.id", (processo_id,)).fetchall():
        acoes.setdefault(l["item_id"], []).append({**l, "cnpj": l["cnpj"] or cnpjs.get((l["item_id"], l["empresa"]))})
    def um(i: dict) -> dict[str, Any]:
        h, dele = historia[i["id"]], [*acoes.get(i["id"], ()), *([mais] if mais else [])]
        vale, antes = (achados[h[k]["id"]] if h[k] else None for k in ("vale", "antes"))
        vale = vale or (mostra or {}).get(i["id"])
        return {**_do_item(i, vale, dele, hoje, conta_usada), "espera": h["espera"], "pedida": h["espera"] and bool(h["pedido"]), "mudou": None, "mudancas": None,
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


def ler(con: db.Conexao, usuario_id: int, processo_id: int, procura: bool = True, mostra: Any = ()) -> dict[str, Any] | None:
    """A pesquisa inteira para a tela, ou None quando a compra não existe ou é de outra secretaria. O item sem pesquisa é pesquisado aqui mesmo.
    Com `procura` falso nada é pesquisado nem gravado, e o item sem pesquisa vem com falta "sem_pesquisa": é a leitura de quem acompanha os preços chegando.
    `mostra` são os itens que essa pessoa ainda vê sem preço nenhum: eles voltam com o que o banco acha sozinho, sem gravar (_enquanto_confere), e `mostrados` diz quais couberam nesta chamada."""
    if not isinstance(mostra, (list, tuple)) or not all(isinstance(n, int) for n in mostra):
        raise PesquisaInvalida("A lista dos itens não chegou inteira.")
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        itens = _itens(v, processo_id)
        if not itens:
            return None
        historia = _historia(v, processo_id, itens)
    if procura and (novos := [i for i in itens if not historia[i["id"]]["vale"]]):
        pergunta, ditas, comeco, vistos = _ainda_pesquisa(con, usuario_id, processo_id), {}, time.monotonic(), 0
        # cada item faz a busca dele, e a compra de 20 itens passava dos 30 segundos da função. O item que não cabe nesta chamada vem na seguinte
        for vistos, i in enumerate(novos, 1):
            ditas |= _o_que_ja_foi_dito(con, usuario_id, processo_id, [i])
            if time.monotonic() - comeco >= PROCURA_POR_VEZ_S:
                break
        novos = novos[:vistos]
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            if pergunta(a):
                for i in (i for i in novos if i["id"] in ditas):
                    _gravar(a, usuario_id, processo_id, i, _escolher(a, i, ditas[i["id"]]))
                pesquisar(a, usuario_id, processo_id, [i for i in novos if i["id"] not in ditas], _hoje())
    mostrados = _enquanto_confere(con, usuario_id, processo_id, [i for i in itens if i["id"] in mostra and not historia[i["id"]]["vale"]]) if mostra and not procura else {}
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        lista = _montar(v, processo_id, itens, mostra=mostrados)
    return {"itens": lista, "total": sum((i["total"] for i in lista if i["total"] is not None), Decimal("0.00")), "faltam": sum(1 for i in lista if i["falta"]),
            **({"mostrados": sorted(mostrados)} if mostra else {})}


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


def _ja_anotada(a: db.Conexao, processo_id: int, item_id: int, empresa: str, cnpj: str | None, valor: Decimal, dia: dt.date, arquivo: tuple[str, str, bytes]) -> bool:
    """A mesma resposta, com o mesmo arquivo, já está neste item e ninguém a desfez."""
    return a.execute(
        "SELECT 1 FROM acao_na_pesquisa_de_precos c JOIN anexo_da_cotacao x ON x.acao_id = c.id WHERE c.processo_id = %s AND c.item_id = %s AND c.acao = 'cotou' AND c.empresa = %s AND c.cnpj IS NOT DISTINCT FROM %s "
        "AND c.valor = round(%s, 4) AND c.dia = %s AND x.nome = %s AND sha256(x.arquivo) = %s AND NOT EXISTS (SELECT 1 FROM acao_na_pesquisa_de_precos d "
        "WHERE d.processo_id = c.processo_id AND d.acao = 'desfez_a_cotacao' AND d.preco_id = c.id)",
        (processo_id, item_id, empresa, cnpj, valor, dia, arquivo[0], hashlib.sha256(arquivo[2]).digest())).fetchone() is not None


def anotar(con: db.Conexao, usuario_id: int, processo_id: int, *, item_id: int, acao: str, preco_id: int | None = None, texto: str | None = None, empresa: str | None = None,
           valor: Any = None, dia: str | None = None, anexo: Any = None, devolve: bool = True, cnpj: str | None = None) -> dict[str, Any]:
    """Grava o que a pessoa fez num item e devolve a pesquisa inteira de novo, com a conta refeita. A tela abre a página em seguida e lê tudo de novo: com `devolve` falso volta só que gravou."""
    if acao not in ("tirou", "pos", "justificou", "cotou", "desfez_a_cotacao", "escolheu"):
        raise PesquisaInvalida("Ação que a pesquisa de preços não conhece.")
    texto = sem_cpf((texto or "").strip())[:2000] or None
    if acao == "escolheu" and not texto:
        raise PesquisaInvalida("Escolha uma das medidas da lista.")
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
        empresa, cnpj = sem_cpf(empresa.strip())[:160], so_o_cnpj(cnpj)
        if cnpj and not cnpj_fecha(cnpj):
            raise PesquisaInvalida("Confira o CNPJ: os números dele não fecham. Se quem mandou o preço é pessoa física, deixe esse campo vazio.")
    else:
        empresa = cnpj = valor = quando = None
    with na_vez(con, usuario_id, processo_id) as a:
        if a.execute("SELECT 1 FROM item_do_pedido WHERE id = %s AND processo_id = %s", (item_id, processo_id)).fetchone() is None:
            raise PesquisaInvalida("Este item não é desta compra.")
        if acao == "escolheu" and texto not in {f["nome"] for f in (_montar(a, processo_id, [_o_item(a, processo_id, item_id)])[0]["escolha"] or {}).get("faixas", ())}:
            raise PesquisaInvalida("Esta medida não está mais na lista deste item. Abra o item de novo.")
        if acao == "pos":      # guarda o valor do dia em que o preço voltou: o IPCA de um mês publicado depois não mexe nele
            posto = {"acao": "pos", "preco_id": preco_id, "texto": None, "valor": None, "feita_em": db.agora_iso()}
            valor = next((p["vale"] for p in _montar(a, processo_id, [_o_item(a, processo_id, item_id)], posto)[0]["precos"] if p["id"] == preco_id), None)
        # a resposta que se perdeu no caminho faz a página mandar o mesmo envio de novo: ele já está gravado, e não entra duas vezes
        if not (arquivo and _ja_anotada(a, processo_id, item_id, empresa, cnpj, valor, quando, arquivo)):
            acao_id = a.execute(
                "INSERT INTO acao_na_pesquisa_de_precos (processo_id, item_id, acao, preco_id, texto, empresa, cnpj, valor, dia, usuario_id, feita_em) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (processo_id, item_id, acao, preco_id if acao in ("tirou", "pos", "desfez_a_cotacao") else None, texto, empresa, cnpj, valor, quando, usuario_id, db.agora_iso())).fetchone()["id"]
            if arquivo:
                a.execute("INSERT INTO anexo_da_cotacao (acao_id, processo_id, nome, tipo, arquivo) VALUES (%s, %s, %s, %s, %s)", (acao_id, processo_id, *arquivo))
    return (ler(con, usuario_id, processo_id) or {}) if devolve else {"feito": True}


def anexo(con: db.Conexao, usuario_id: int, processo_id: int, *, acao_id: int) -> dict[str, Any] | None:
    """O arquivo da resposta da empresa, para baixar."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        l = v.execute("SELECT nome, tipo, arquivo FROM anexo_da_cotacao WHERE acao_id = %s AND processo_id = %s", (acao_id, processo_id)).fetchone()
    return None if l is None else {"nome": l["nome"], "tipo": l["tipo"], "base64": base64.b64encode(bytes(l["arquivo"])).decode("ascii")}
