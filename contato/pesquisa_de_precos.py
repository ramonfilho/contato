"""A pesquisa de preços de uma compra: o que o sistema achou, o que a pessoa mudou e o valor que sai (27/12/2026, migração 0058).

Entrada: o id do usuário e o do processo. Quem não vê o processo não vê nem mexe em nada, e quem diz isso é o banco.
O que acontece:
1- Antes de a pessoa abrir a página, contato/preparo_dos_precos.py passa por `a_preparar`, `candidatos` e `guardar`: a busca acha as compras, um modelo pequeno diz quais são o mesmo
   item, e só elas dão o valor. O serviço feito para um contrato só fica sem preço, com o motivo, e vai direto ao pedido de preço a três empresas.
   `ler` procura sozinho, sem o modelo, o item que o preparo não alcançou (contato/busca_de_precos.py), e guarda o que achou como estava naquele dia. Ninguém aperta botão nenhum
   para isso, e a segunda abertura só lê o que ficou guardado. O preparo seguinte confere esse item e põe o resultado no lugar.
2- O que a pessoa faz (tirar um preço, pôr de volta, justificar, anotar o preço de uma empresa) vira linha nova por cima do que o sistema achou. Nada é apagado.
3- O valor do item é o preço do meio dos preços que valem, e o da compra é a soma dos itens vezes a quantidade (Decisão 257, decreto municipal 826/2023, art. 6º).
Saída: `ler` devolve tudo o que a tela mostra, `resumo` devolve o que os documentos usam (contrato C4) e `o_que_impede` devolve a frase que segura o envio.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from contato import acesso_do_piloto, busca_de_precos, db, etapas_da_compra
from contato.cpf_no_texto import sem_cpf

VALE_A_COTACAO = 180        # dias: o preço pedido à empresa vale por seis meses (decreto 826/2023, art. 5º, IV)
ANEXO_MAXIMO = 4_000_000    # bytes
TIPOS_DO_ANEXO = {b"%PDF": "application/pdf", b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg"}
# o que a página manda a pessoa fazer. Não entra na justificativa nem no motivo de um preço, porque os dois vão para o processo
PECA_AS_EMPRESAS = "Peça o preço a pelo menos três empresas."
PECA_DE_NOVO = "Uma resposta de empresa passou de seis meses e saiu da conta. Peça o preço de novo."
RESERVA_S = 35              # quanto um item fica reservado para a chamada que o prepara. Ela acaba em até 30 s
CONFERENCIA_MAXIMA = 100    # preços por item: a busca manda 60
FORA_DA_HORA = "Os preços desta compra não mudam agora: ou a etapa dos preços ainda não chegou, ou a pesquisa já foi enviada ou fechada, ou a vez é de outro setor."


class PesquisaInvalida(ValueError):
    """O pedido foge da regra da pesquisa. A frase vai para a pessoa."""


def _andamento() -> Any:
    """compra_em_andamento já importa este arquivo, então a volta só pode ser na hora do uso."""
    from contato import compra_em_andamento
    return compra_em_andamento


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
             "falta": l.get("falta") or "", "extremo": bool(l.get("extremo")), "faixa": l.get("faixa"), "o_pedido_nao_diz": l.get("o_pedido_nao_diz"),
             "fonte": "Tribunal de Contas de Minas" if l["id"] > 0 else "Portal Nacional", "semelhanca": round(l["nota"], 2),
             **{k: nomes[l["id"]][k] for k in ("orgao", "cidade", "uf", "empresa", "cnpj")}} for l in achados]


def pesquisar(a: db.Conexao, usuario_id: int, processo_id: int, itens: Sequence[dict], hoje: dt.date) -> int:
    """Procura e guarda o preço dos itens dados. Devolve quantos itens foram pesquisados."""
    for i in itens:
        achados = busca_de_precos.achar(a, _texto(i), i["unidade"] or "unidade", hoje, float(i["quantidade"]))
        a.execute("INSERT INTO precos_achados_do_item (processo_id, item_id, item_como_estava, precos, pesquisados_em, usuario_id) VALUES (%s, %s, %s, %s, %s, %s)",
                  (processo_id, i["id"], _como_esta(i), json.dumps(_com_nomes(a, achados), ensure_ascii=False), db.agora_iso(), usuario_id))
    return len(itens)


def _ainda_pesquisa(con: db.Conexao, usuario_id: int, processo_id: int) -> Any:
    """A pergunta que se faz dentro da gravação: a compra ainda não passou da etapa dos preços? Abrir a página de uma compra que já passou não muda o valor dela.
    O cadastro é lido antes, porque o papel que grava não o lê."""
    cadastro = _andamento().do_cadastro(con, usuario_id, processo_id)

    def pergunta(a: db.Conexao) -> bool:
        ponto = etapas_da_compra.situar(_andamento().ler_para_gravar(a, processo_id, cadastro))
        return etapas_da_compra.ORDEM[ponto["etapa"]] <= etapas_da_compra.ORDEM["pesquisa-de-precos"] and ponto["momento"] != "aprovar"
    return pergunta


def _como_esta(item: dict) -> str:
    """O item como ele está agora. A pesquisa guarda isto, e quando o texto, a unidade ou a quantidade muda, só a daquele item deixa de valer e é refeita."""
    return hashlib.md5("|".join((_texto(item), item["unidade"] or "", f"{float(item['quantidade']):g}")).encode("utf-8"), usedforsecurity=False).hexdigest()


def _texto(item: dict) -> str:
    return " ".join(t for t in (item["texto"], item["descricao"]) if t)


def _reservar(a: db.Conexao, usuario_id: int, processo_id: int, item: dict, segundos: float) -> None:
    a.execute("INSERT INTO precos_achados_do_item (processo_id, item_id, item_como_estava, precos, preparando_ate, pesquisados_em, usuario_id) VALUES (%s, %s, %s, '[]', now() + make_interval(secs => %s), %s, %s)",
              (processo_id, item["id"], _como_esta(item), segundos, db.agora_iso(), usuario_id))


def soltar(con: db.Conexao, usuario_id: int, processo_id: int, *, itens: Any) -> dict[str, Any]:
    """Os itens que esta chamada reservou e não terminou voltam para a lista do preparo na hora, sem esperar a reserva vencer."""
    numeros = {int(i) for i in itens} if isinstance(itens, (list, tuple)) else set()
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        meus = [i for i in _itens(a, processo_id) if i["id"] in numeros]
        for i in meus:
            _reservar(a, usuario_id, processo_id, i, 0)
    return {"soltou": len(meus)}


def a_preparar(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any] | None:
    """Os itens que ainda não passaram pela conferência do modelo, ou None quando a compra não existe ou é de outra secretaria. A compra que já passou da etapa não tem nenhum."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        itens = _itens(v, processo_id)
        if not itens:
            return None
        prontos = {(l["item_id"], l["item_como_estava"]) for l in v.execute("SELECT DISTINCT item_id, item_como_estava FROM precos_achados_do_item WHERE processo_id = %s AND conferido",
                                                                           (processo_id,)).fetchall()}
    novos, em_preparo = [i for i in itens if (i["id"], _como_esta(i)) not in prontos], 0
    if novos:
        pergunta = _ainda_pesquisa(con, usuario_id, processo_id)
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            novos = novos if pergunta(a) else []
            if novos:       # uma chamada por vez reserva: a segunda espera aqui, e já vê a reserva da primeira
                a.execute("SELECT pg_advisory_xact_lock(hashtext('preparo dos precos'), %s)", (processo_id,))
                de_outro = {(l["item_id"], l["item_como_estava"]) for l in a.execute(
                    "SELECT item_id, item_como_estava FROM (SELECT DISTINCT ON (item_id, item_como_estava) item_id, item_como_estava, preparando_ate FROM precos_achados_do_item "
                    "WHERE processo_id = %s AND preparando_ate IS NOT NULL ORDER BY item_id, item_como_estava, id DESC) x WHERE preparando_ate > now()", (processo_id,)).fetchall()}
                todos, novos = len(novos), [i for i in novos if (i["id"], _como_esta(i)) not in de_outro]
                em_preparo = todos - len(novos)
                for i in novos:
                    _reservar(a, usuario_id, processo_id, i, RESERVA_S)
    return {"itens": [{"item_id": i["id"], "como_estava": _como_esta(i), "texto": _texto(i), "unidade": i["unidade"] or "unidade", "quantidade": float(i["quantidade"])} for i in novos], "em_preparo": em_preparo}


def _o_item(a: db.Conexao, processo_id: int, item_id: int) -> dict[str, Any]:
    item = next((i for i in _itens(a, processo_id) if i["id"] == item_id), None)
    if item is None:
        raise PesquisaInvalida("Este item não é desta compra.")
    return item


def candidatos(con: db.Conexao, usuario_id: int, processo_id: int, *, item_id: int, nomes: Any = ()) -> dict[str, Any]:
    """As compras que o modelo vai conferir para um item, sem o preço delas."""
    if not isinstance(nomes, (list, tuple)) or len(nomes) > 3 or not all(isinstance(n, str) and len(n) <= 80 for n in nomes):
        raise PesquisaInvalida("A procura aceita até 3 outros nomes, de até 80 letras.")
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        achados = busca_de_precos.para_conferir(a, _texto(_o_item(a, processo_id, item_id)), _hoje(), nomes)
    return {"candidatos": [{"id": l["id"], "nota": round(l["nota"], 3), "unidade": l["unidade"], "descricao": l["descricao"]} for l in achados]}


def guardar(con: db.Conexao, usuario_id: int, processo_id: int, *, item_id: int, conferencia: Any = (), sem_comparacao: str | None = None, final: bool = True, como_estava: str | None = None,
            nao_diz: str | None = None, tipos: Any = ()) -> dict[str, Any]:
    """Grava a pesquisa de um item já conferida. `conferencia` é uma lista de {id, nota, veredito, cabem, porque}, e `sem_comparacao` é por que o serviço feito para um contrato só não
    tem preço comparável. A compra que passou da etapa enquanto o modelo respondia não muda: guardou volta falso.
    `final` falso é a primeira leitura: o item fica guardado e continua na lista do preparo, que lê de novo as compras aceitas. `pronto` diz se ele saiu dela. `espalhados` são as compras que o preparo
    separa em tipos, quando os preços se espalham, e a resposta dele volta aqui em `nao_diz` e `tipos` ([id da compra, tipo])."""
    if not isinstance(conferencia, (list, tuple)) or len(conferencia) > CONFERENCIA_MAXIMA:
        raise PesquisaInvalida("A conferência não chegou inteira.")
    pergunta = _ainda_pesquisa(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        item = _o_item(a, processo_id, item_id)
        # o item que mudou enquanto o modelo respondia não recebe a resposta do texto antigo: ele continua na lista do preparo
        if not pergunta(a) or como_estava not in (None, _como_esta(item)):
            return {"guardou": False}
        achados: list[dict] = []
        if not sem_comparacao:
            linhas = busca_de_precos.pelos_numeros(a, [int(c["id"]) for c in conferencia])
            achados = busca_de_precos.escolher_conferidos([{**linhas[c["id"]], **c} for c in conferencia if c["id"] in linhas], _hoje(), float(item["quantidade"]))
        valem, espalhados = sum(l["usa"] for l in achados), []
        if tipos or busca_de_precos.pergunta_a_medida(achados, float(item["quantidade"])):
            achados = busca_de_precos.dar_faixas(achados, {int(k): sem_cpf(str(nome))[:60] for k, nome in tipos}, por_medida=not tipos)
        elif busca_de_precos.espalhou(achados):
            espalhados = [l["id"] for l in achados if l["vale"] is not None and l["veredito"] != "reserva"]
        if any(l.get("faixa") for l in achados):
            falta = sem_cpf(nao_diz or "por qual medida o preço é pago").strip(" .")[:200]
            achados = [{**l, "o_pedido_nao_diz": falta} for l in achados]
        pronto = bool(final or sem_comparacao or not conferencia)
        a.execute("INSERT INTO precos_achados_do_item (processo_id, item_id, item_como_estava, precos, conferido, sem_comparacao, pesquisados_em, usuario_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                  (processo_id, item_id, _como_esta(item), json.dumps(_com_nomes(a, achados), ensure_ascii=False), pronto, sem_cpf(sem_comparacao)[:600] if sem_comparacao else None, db.agora_iso(), usuario_id))
    return {"guardou": True, "valem": valem, "pronto": pronto, "espalhados": espalhados}


def _do_item(item: dict, achado: dict | None, acoes: Sequence[dict], hoje: dt.date) -> dict[str, Any]:
    """O item como a tela mostra: o que o sistema achou, com o que a pessoa mudou por cima, e a conta do valor."""
    precos = {p["id"]: {**p, "mexido": False} for p in (achado or {}).get("precos", [])}
    cotacoes: dict[int, dict] = {}
    justificativa, escolhida, nao_diz = "", None, next((p["o_pedido_nao_diz"] for p in precos.values() if p.get("o_pedido_nao_diz")), None)
    for x in acoes:
        if x["acao"] in ("tirou", "pos") and x["preco_id"] in precos:
            p = precos[x["preco_id"]]
            p.update(usa=x["acao"] == "pos", mexido=True, motivo=x["texto"] or "")
            if p["usa"] and p["vale"] is None:      # o antigo que a pessoa põe entra corrigido, como manda o art. 5º, § 3º
                conta = busca_de_precos.correcao(dt.date.fromisoformat(p["dia"]), dt.date.fromisoformat(x["feita_em"][:10])) if p["antigo"] else None
                p.update(conta=conta, vale=float(x["valor"]) if x["valor"] else busca_de_precos.da_moeda(p["preco"] * (conta["vezes"] if conta else 1)))
        elif x["acao"] == "escolheu" and any(p.get("faixa") == x["texto"] for p in precos.values()):
            escolhida = x["texto"]
            precos = {p["id"]: {**p, "mexido": False} for p in busca_de_precos.da_faixa(list(precos.values()), escolhida)}
        elif x["acao"] == "justificou":
            justificativa = x["texto"] or ""
        elif x["acao"] == "cotou":
            velha = (hoje - x["dia"]).days > VALE_A_COTACAO
            cotacoes[x["id"]] = {"id": x["id"], "empresa": x["empresa"], "preco": float(x["valor"]), "vale": float(x["valor"]), "dia": x["dia"].isoformat(), "usa": not velha,
                                 "motivo": "A resposta tem mais de seis meses, que é o prazo do art. 5º, IV, do decreto 826/2023." if velha else "", "anexo": x["anexo"], "fonte": "Resposta da empresa"}
        elif x["acao"] == "desfez_a_cotacao":
            cotacoes.pop(x["preco_id"], None)
    falta_escolher = bool(nao_diz) and not escolhida
    if falta_escolher:      # sem a escolha, nenhum preço público dá o valor: ele sairia com cara de certo
        precos = {k: {**p, "usa": False, "motivo": p["motivo"] or "Escolha antes o que o pedido não diz."} for k, p in precos.items()}
    valem = [p["vale"] for p in (*precos.values(), *cotacoes.values()) if p["usa"]]
    centro = busca_de_precos.meio(valem)
    unitario = None if centro is None else Decimal(str(busca_de_precos.da_moeda(centro))) if centro < 1 else _centavos(centro)
    antigos = sum(1 for p in precos.values() if p["usa"] and p["antigo"])
    falta = ("sem_preco" if unitario is None else "justificativa" if len(valem) < busca_de_precos.MINIMO and not justificativa.strip() else None) if achado else "sem_pesquisa"
    falta = "escolha" if falta_escolher and unitario is None else falta
    incerto = None if falta_escolher else _incerto(list(precos.values()))
    # quem já vendeu, para a pessoa saber a quem pedir: uma vez cada empresa, a mais recente primeiro
    vendeu = {p["cnpj"]: {"empresa": p["empresa"], "cnpj": p["cnpj"], "cidade": p["cidade"], "dia": p["dia"], "preco": p["preco"]}
              for p in sorted(precos.values(), key=lambda p: p["dia"]) if p.get("cnpj")}
    sem_comparacao, poucos = (achado or {}).get("sem_comparacao"), len(valem) < busca_de_precos.MINIMO
    o_que_fazer = PECA_DE_NOVO if poucos and any(not c["usa"] for c in cotacoes.values()) else PECA_AS_EMPRESAS if achado and falta != "escolha" and (not valem or incerto or (poucos and sem_comparacao)) else ""
    return {"item_id": item["id"], "texto": item["texto"], "descricao": item["descricao"], "quantidade": item["quantidade"], "unidade": item["unidade"] or "unidade",
            "precos": list(precos.values()), "cotacoes": list(cotacoes.values()), "valem": len(valem), "unitario": unitario,
            "total": None if unitario is None else _centavos(unitario * item["quantidade"]), "falta": falta, "justificativa": justificativa,
            "conferido": bool((achado or {}).get("conferido")), "sem_comparacao": sem_comparacao, "o_que_fazer": o_que_fazer, "incerto": incerto,
            "escolha": {"frase": f"O pedido não diz {nao_diz}.", "faixas": _faixas(list(precos.values())), "escolhida": escolhida} if nao_diz else None,
            "justificativa_do_sistema": _sem_comparar(sem_comparacao, bool(valem)) if sem_comparacao else _explica(len(valem), antigos, sum(1 for c in cotacoes.values() if c["usa"])), "quem_vendeu": list(vendeu.values())[::-1][:8], "pesquisado_em": (achado or {}).get("pesquisados_em")}


def _faixas(precos: Sequence[dict]) -> list[dict[str, Any]]:
    """As faixas que a pessoa escolhe com um clique, da mais barata à mais cara, com o menor, o maior e o preço do meio de cada uma."""
    nomes = dict.fromkeys(p["faixa"] for p in precos if p.get("faixa") and p["vale"] is not None)
    lidas = [(n, sorted(p["vale"] for p in busca_de_precos.da_faixa(precos, n) if p["usa"])) for n in nomes]
    return sorted(({"nome": n, "quantos": len(v), "menor": v[0], "maior": v[-1], "meio": busca_de_precos.meio(v)} for n, v in lidas if v), key=lambda f: f["meio"])


def _incerto(precos: Sequence[dict]) -> dict[str, Any] | None:
    """Por que o valor é incerto, com o menor e o maior preço achado, ou None. A compra que não diz a medida que o pedido pede pode ser de uma coisa menor."""
    usados = [p for p in precos if p["usa"]]
    if largo := busca_de_precos.espalhou(precos):
        return {**largo, "frase": f"O valor é incerto: os preços deste item vão de {busca_de_precos.reais(largo['menor'])} a {busca_de_precos.reais(largo['maior'])}."}
    if usados and all(p.get("falta") for p in usados):
        menor, maior = min(p["vale"] for p in usados), max(p["vale"] for p in usados)
        return {"menor": menor, "maior": maior, "frase": f"O valor é incerto: nenhuma compra achada confirma uma medida do pedido ({usados[0]['falta']}). Os preços vão de {busca_de_precos.reais(menor)} a {busca_de_precos.reais(maior)}."}
    return None


def _sem_comparar(motivo: str, empresa_respondeu: bool) -> str:
    """A justificativa do serviço feito para um contrato só. O pedido às empresas só aparece como fato, depois que uma delas respondeu."""
    return f"{motivo} Por isso o valor vem do preço pedido direto a empresas, pelo art. 5º, IV, do decreto 826/2023." if empresa_respondeu else motivo


def _explica(valem: int, antigos: int, respostas: int = 0) -> str:
    """A justificativa que o decreto pede, já escrita: a do preço antigo entra sozinha, e a de menos de três preços a pessoa confirma."""
    if valem and valem < busca_de_precos.MINIMO:
        publicos = valem - respostas
        achou = f"achou só {publicos} {'preço' if publicos == 1 else 'preços'}" if publicos else "não achou preço"
        empresas = f" {respostas} {'empresa respondeu' if respostas == 1 else 'empresas responderam'} ao pedido de preço da prefeitura." if respostas else ""
        return (f"A pesquisa nas compras públicas de Minas Gerais, do último ano e dos anteriores, {achou} do mesmo produto na mesma unidade.{empresas} "
                "O valor segue com o que foi achado, pelo art. 6º, § 6º, do decreto 826/2023.")
    if antigos:
        return (f"O último ano não tem três compras do mesmo produto na base. Por isso {'entrou uma compra mais antiga' if antigos == 1 else f'entraram {antigos} compras mais antigas'}, com o valor "
                "corrigido pelo IPCA, pelo art. 5º, § 3º, do decreto 826/2023.")
    return ""


def _montar(v: db.Conexao, processo_id: int, itens: Sequence[dict], mais: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """`mais` é a ação que ainda não foi gravada, para saber o valor que ela deixa."""
    achados = {(l["item_id"], l["item_como_estava"]): dict(l) for l in v.execute(
        "SELECT DISTINCT ON (item_id, item_como_estava) item_id, item_como_estava, precos, conferido, sem_comparacao, pesquisados_em FROM precos_achados_do_item WHERE processo_id = %s AND preparando_ate IS NULL "
        "ORDER BY item_id, item_como_estava, id DESC", (processo_id,)).fetchall()}
    acoes: dict[int, list[dict]] = {}
    for l in v.execute("SELECT a.*, (SELECT x.nome FROM anexo_da_cotacao x WHERE x.acao_id = a.id) AS anexo FROM acao_na_pesquisa_de_precos a "
                       "WHERE a.processo_id = %s ORDER BY a.id", (processo_id,)).fetchall():
        acoes.setdefault(l["item_id"], []).append(dict(l))
    # o valor que saiu da mão da secretaria fica como estava no dia do envio: a resposta de empresa não vence depois dele
    enviou = v.execute("SELECT acao, feito_em FROM andamento_da_compra WHERE processo_id = %s AND etapa = 'pesquisa-de-precos' AND acao <> 'aprovou' ORDER BY id DESC LIMIT 1", (processo_id,)).fetchone()
    hoje = dt.date.fromisoformat(enviou["feito_em"][:10]) if enviou and enviou["acao"] == "enviou" else _hoje()
    return [_do_item(i, achados.get((i["id"], _como_esta(i))), [*acoes.get(i["id"], ()), *([mais] if mais else [])], hoje) for i in itens]


def ler(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any] | None:
    """A pesquisa inteira para a tela, ou None quando a compra não existe ou é de outra secretaria. O item sem pesquisa é pesquisado aqui mesmo."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        itens = _itens(v, processo_id)
        if not itens:
            return None
        prontos = {(l["item_id"], l["item_como_estava"]) for l in v.execute("SELECT DISTINCT item_id, item_como_estava FROM precos_achados_do_item WHERE processo_id = %s AND preparando_ate IS NULL", (processo_id,)).fetchall()}
    if novos := [i for i in itens if (i["id"], _como_esta(i)) not in prontos]:
        pergunta = _ainda_pesquisa(con, usuario_id, processo_id)
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            if pergunta(a):
                pesquisar(a, usuario_id, processo_id, novos, _hoje())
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
            "itens": [{"item_id": i["item_id"], "unitario": i["unitario"], "total": i["total"], "precos": i["valem"], "falta": i["falta"],
                       "justificativa": i["justificativa"] or (i["justificativa_do_sistema"] if i["valem"] >= busca_de_precos.MINIMO else "")} for i in lista]}


def o_que_impede(v: db.Conexao, processo_id: int, acao: str) -> str | None:
    lista = _montar(v, processo_id, _itens(v, processo_id))
    if any(i["falta"] == "sem_pesquisa" for i in lista) or not lista:
        return "Os preços desta compra ainda não foram pesquisados. Abra a pesquisa de preços."
    faltam = [i for i in lista if i["falta"]]
    if not faltam:
        return None
    if escolher := [i for i in faltam if i["falta"] == "escolha"]:
        return f"Falta uma escolha na pesquisa de preços: {escolher[0]['texto'][:60]}. {escolher[0]['escolha']['frase']}"
    nomes = ", ".join(i["texto"][:60] for i in faltam[:3]) + (f" e mais {len(faltam) - 3}" if len(faltam) > 3 else "")
    return f"{'Falta 1 item' if len(faltam) == 1 else f'Faltam {len(faltam)} itens'} na pesquisa de preços: {nomes}. Anote o preço de uma empresa ou escreva a justificativa."


def _anexo(anexo: Any) -> tuple[str, str, bytes] | None:
    if not anexo:
        return None
    try:
        nome, dados = str(anexo["nome"]).strip()[-160:], base64.b64decode(anexo["base64"], validate=True)
    except (KeyError, TypeError, ValueError) as erro:
        raise PesquisaInvalida("O arquivo não chegou inteiro. Anexe de novo.") from erro
    tipo = next((t for comeco, t in TIPOS_DO_ANEXO.items() if dados.startswith(comeco)), None)
    if not nome or tipo is None:
        raise PesquisaInvalida("O anexo precisa ser um PDF ou uma foto em PNG ou JPG.")
    if len(dados) > ANEXO_MAXIMO:
        raise PesquisaInvalida("O arquivo passa de 4 MB. Mande um menor.")
    return nome, tipo, dados


def anotar(con: db.Conexao, usuario_id: int, processo_id: int, *, item_id: int, acao: str, preco_id: int | None = None, texto: str | None = None, empresa: str | None = None,
           valor: Any = None, dia: str | None = None, anexo: Any = None) -> dict[str, Any]:
    """Grava o que a pessoa fez num item e devolve a pesquisa inteira de novo, com a conta refeita."""
    if acao not in ("tirou", "pos", "justificou", "cotou", "desfez_a_cotacao", "escolheu"):
        raise PesquisaInvalida("Ação que a pesquisa de preços não conhece.")
    texto = sem_cpf((texto or "").strip())[:2000] or None
    if acao == "escolheu" and not texto:
        raise PesquisaInvalida("Escolha uma das faixas de preço.")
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
        empresa = sem_cpf(empresa.strip())[:160]
    else:
        empresa = valor = quando = None
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if usuario is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    cadastro = _andamento().do_cadastro(con, usuario_id, processo_id)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        if not etapas_da_compra.pode_mexer_nos_precos(_andamento()._quem(usuario), _andamento().ler_para_gravar(a, processo_id, cadastro)):
            raise PesquisaInvalida(FORA_DA_HORA)
        if a.execute("SELECT 1 FROM item_do_pedido WHERE id = %s AND processo_id = %s", (item_id, processo_id)).fetchone() is None:
            raise PesquisaInvalida("Este item não é desta compra.")
        if acao == "pos":      # guarda o valor do dia em que o preço voltou: o IPCA de um mês publicado depois não mexe nele
            posto = {"acao": "pos", "preco_id": preco_id, "texto": None, "valor": None, "feita_em": db.agora_iso()}
            valor = next((p["vale"] for p in _montar(a, processo_id, [_o_item(a, processo_id, item_id)], posto)[0]["precos"] if p["id"] == preco_id), None)
        acao_id = a.execute(
            "INSERT INTO acao_na_pesquisa_de_precos (processo_id, item_id, acao, preco_id, texto, empresa, valor, dia, usuario_id, feita_em) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (processo_id, item_id, acao, preco_id if acao in ("tirou", "pos", "desfez_a_cotacao") else None, texto, empresa, valor, quando, usuario_id, db.agora_iso())).fetchone()["id"]
        if arquivo:
            a.execute("INSERT INTO anexo_da_cotacao (acao_id, processo_id, nome, tipo, arquivo) VALUES (%s, %s, %s, %s, %s)", (acao_id, processo_id, *arquivo))
    return ler(con, usuario_id, processo_id) or {}


def anexo(con: db.Conexao, usuario_id: int, processo_id: int, *, acao_id: int) -> dict[str, Any] | None:
    """O arquivo da resposta da empresa, para baixar."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        l = v.execute("SELECT nome, tipo, arquivo FROM anexo_da_cotacao WHERE acao_id = %s AND processo_id = %s", (acao_id, processo_id)).fetchone()
    return None if l is None else {"nome": l["nome"], "tipo": l["tipo"], "base64": base64.b64encode(bytes(l["arquivo"])).decode("ascii")}
