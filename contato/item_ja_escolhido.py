"""O item já escolhido para um texto de pedido, guardado para todas as secretarias da mesma prefeitura (item 2.1, 27/12/2026).

Para que serve: o mesmo texto nunca paga duas vezes. Ramon, 27/12/2026, sobre o preço da busca: "Não tem como isso fichar cacheado?"
O que consome: a tabela resposta_guardada_do_modelo (migração 0055), a mesma das compras parecidas.
Quem usa: o Novo pedido, que já mostra o item guardado na primeira consulta da linha (pedido.encaixar), a escolha ao vivo (contato/escolha_do_item.py), que guarda o que pensou, e o
programa que pensa antes (scripts/pensa_os_itens.py). Como se prova: tests/test_item_ja_escolhido.py.

Entrada: o texto da linha. Processamento: o_mesmo_texto junta as escritas que dizem a mesma coisa, e a chave é o resumo dele com a instrução, o modelo e o esforço. Mudou um deles, a pergunta é
outra. Os finalistas ficam fora da chave, porque a contagem deles muda toda noite. Na tabela, a chave leva também o número da prefeitura no banco (o cadastro não tem o CNPJ dela), e quem o põe é a
função do banco, pelo cadastro de quem pede: duas prefeituras no mesmo banco nunca dividem a resposta de um texto digitado. Saída: os itens em ordem e os que ficam à vista, se o primeiro ainda está ativo no Catálogo.
Só se guarda a resposta de quem terminou de pensar: em 27/12/2026 a inteira acertou 47 de 50, e a cortada, 4 de 10. A cortada deixa só o texto, sem CPF, na lista do que falta pensar.
O grau diz o que a linha é: 0 falta pensar, 1 o modelo terminou de pensar na hora, 2 foi pensado antes, sem prazo. O maior troca o menor. O item que uma pessoa troca vale só na compra dela."""
from __future__ import annotations

import json
import re
from typing import Any

from contato import db, escolha_do_item, palavra_inteira, respostas_guardadas
from contato.mesmas_palavras import chave_da_resposta, para_o_modelo
from contato.porta_do_cpf import texto_sem_cpf

FALTA_PENSAR, PENSADO_NA_HORA, PENSADO_ANTES = range(3)
VALE_POR_DIAS = 180
ITENS_GUARDADOS = 10
A_VISTA = 3
MEDIDAS = 8
ITEM = re.compile(r"(material|servico):[1-9]\d{0,8}")

# as escritas da mesma unidade. Só valem logo depois de um número, porque "m" e "g" sozinhos são outra coisa
UNIDADES = {forma: unidade for unidade, formas in {
    "m2": "m2 mt2 mts2", "m3": "m3 mt3 mts3", "cm2": "cm2", "cm3": "cm3", "mm2": "mm2", "m": "m mt mts mtr metro metros", "cm": "cm cms centímetro centímetros",
    "mm": "mm mms milímetro milímetros", "km": "km kms quilômetro quilômetros", "kg": "kg kgs quilo quilos kilo kilos quilograma quilogramas", "g": "g gr grs grama gramas",
    "mg": "mg mgs miligrama miligramas", "l": "l lt lts litro litros", "ml": "ml mls mililitro mililitros", "w": "w watt watts", "v": "v volt volts", "a": "a amp amps ampere amperes ampère ampères",
    "pol": "pol polegada polegadas \" '' ”", "un": "un und unid unidade unidades", "fl": "fl fls folha folhas", "h": "h hs hr hrs hora horas"}.items() for forma in formas.split()}
_UNIDADE = re.compile(r"(\d) ?(metros?|mts?|cent[ií]metros?|cm) (quadrad|c[uú]bic)os?(?!\w)")
_NUMERO_E_UNIDADE = re.compile(r"(\d) ?(" + "|".join(sorted(map(re.escape, UNIDADES), key=len, reverse=True)) + r")(?!\w)")
# o plural que as regras do fim da palavra errariam
SINGULAR = {"gases": "gás", "meses": "mês", "gazes": "gaze", "árvores": "árvore", "softwares": "software", "hardwares": "hardware", "hectares": "hectare", "cobres": "cobre"}


def _singular(palavra: str) -> str:
    """Uma forma só para a palavra e o plural dela. A palavra que o acento marca antes do fim ("lápis", "tênis") não tem plural."""
    if palavra in SINGULAR:
        return SINGULAR[palavra]
    formas = palavra_inteira.singulares(palavra) - {palavra}
    if not formas or (palavra.endswith("is") and palavra[:-1] in formas and re.search(r"[áéíóúâêô]", palavra)):
        return palavra
    if palavra.endswith("eis"):
        return palavra[:-3] + "el"
    if re.search(r"[aeiouáéíóúâêô][rz]es$", palavra):
        return palavra[:-2]
    if palavra.endswith("is") and palavra[:-1] + "l" in formas:
        return palavra[:-1] + "l"
    return palavra[:-1] if palavra[:-1] in formas else min(formas)


def o_mesmo_texto(texto: str) -> str:
    """O texto como ele conta para dizer se dois pedidos são o mesmo: maiúscula, acento que falta, plural, espaço, pontuação solta e unidade escrita de outro jeito não mudam a coisa.
    O número, a medida, a ordem das palavras e o acento que a pessoa pôs mudam: 9 m não é 11 m, e maca não é maçã."""
    t = para_o_modelo(texto_sem_cpf(texto)).replace("½", " 1/2").replace("¼", " 1/4").replace("¾", " 3/4").replace("m²", "m2").replace("m³", "m3")
    t = re.sub(r"(?<![\d.,])[1-9]\d{0,2}(?:\.\d{3})+(?![\d.])", lambda m: m[0].replace(".", ""), t)      # 1.000 é mil
    t = re.sub(r"(?<![\d.,])(\d+),(\d+)(?![\d.,]*\d)", lambda m: f"{m[1]}.{m[2]}".rstrip("0").rstrip("."), t)      # 3,40 é 3,4
    t = _UNIDADE.sub(lambda m: f"{m[1]} {'cm' if m[2][0] == 'c' else 'm'}{'2' if m[3][0] == 'q' else '3'}", t)
    t = _NUMERO_E_UNIDADE.sub(lambda m: f"{m[1]} {UNIDADES[m[2]]}", t)
    t = re.sub(r"(\d) ?[x×] ?(?=\d)", r"\1 x ", re.sub(r"(\d) ?[x×] ?(?=\d)", r"\1 x ", t))
    t = re.sub(r"(?<!\d)[.,]|[.,](?!\d)|[;:!?()\[\]{}\"'“”‘’*•|]|(?<!\S)[-–](?!\S)", " ", t)
    # o acento de novo no fim, porque a lista dos acentos tem algumas palavras só no singular
    return " ".join(para_o_modelo(re.sub(r"[^\W\d_]+", lambda m: _singular(m[0]), t)).split())


def chave(texto: str) -> str:
    return chave_da_resposta("item do pedido", escolha_do_item.ESCOLHA, escolha_do_item.MODELO_QUE_ESCOLHE, escolha_do_item.ESFORCOS, o_mesmo_texto(texto))


def _na_tabela(chave: str, prefeitura: int) -> str:
    """A chave da linha: a da pergunta com a prefeitura dona da resposta."""
    return chave_da_resposta(chave, "prefeitura", prefeitura)


def _nome(item: dict[str, Any]) -> str:
    return f"{item['tipo']}:{item['codigo']}"


def resposta(texto: str, escolha: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{chave: o que fica guardado} da escolha ao vivo ("por") ou da pensada antes ("duvida"). A que foi cortada não guarda item nenhum, só o texto que falta pensar."""
    grau = PENSADO_ANTES if "duvida" in escolha else PENSADO_NA_HORA if escolha["por"] == "escolha" else FALTA_PENSAR
    if grau == FALTA_PENSAR:
        return {chave(texto): {"grau": grau, "texto": " ".join(texto_sem_cpf(texto).split())[:500]}}
    medida = escolha.get("medida")
    return {chave(texto): {"grau": grau, "itens": [_nome(i) for i in escolha["itens"][:ITENS_GUARDADOS]], "a_vista": [_nome(i) for i in escolha["a_vista"][:A_VISTA]],
                           **({"medida": {"rotulo": medida["rotulo"], "itens": [_nome(i) for i in medida["itens"][:MEDIDAS]]}} if medida else {})}}


def _confere(respostas: Any) -> None:
    if not isinstance(respostas, dict):
        raise respostas_guardadas.EntradaInvalida("respostas tem de ser {chave: resposta}")
    respostas_guardadas._chaves(list(respostas))
    if not all(isinstance(r, dict) and (_e_texto(r) if r.get("grau") == FALTA_PENSAR else _e_escolha(r)) for r in respostas.values()):
        raise respostas_guardadas.EntradaInvalida("cada resposta tem grau e itens (1 a 10) e a_vista (até 3), com a medida que falta ou sem ela, ou, quando falta pensar, só grau 0 e o texto sem CPF")


def _e_texto(r: dict[str, Any]) -> bool:
    return set(r) == {"grau", "texto"} and isinstance(r["texto"], str) and 1 <= len(r["texto"]) <= 500 and texto_sem_cpf(r["texto"]) == r["texto"]


def _e_escolha(r: dict[str, Any]) -> bool:
    medida = r.get("medida", {"rotulo": "x", "itens": []})
    return (set(r) - {"medida"} == {"grau", "itens", "a_vista"} and r["grau"] in (PENSADO_NA_HORA, PENSADO_ANTES) and bool(r["itens"])
            and isinstance(medida, dict) and set(medida) == {"rotulo", "itens"} and isinstance(medida["rotulo"], str) and 1 <= len(medida["rotulo"]) <= 80
            and all(isinstance(lista, list) and len(lista) <= n and all(isinstance(i, str) and ITEM.fullmatch(i) for i in lista)
                    for lista, n in ((r["itens"], ITENS_GUARDADOS), (r["a_vista"], A_VISTA), (medida["itens"], MEDIDAS))))


def _existe(con: db.Conexao, tabela: str) -> bool:
    return con.execute("SELECT to_regclass(%s) IS NOT NULL AS tem", (tabela,)).fetchone()["tem"]


def ler(con: db.Conexao, textos: list[str], prefeitura: int) -> dict[str, dict[str, Any]]:
    """{texto: {"itens": do primeiro ao último, "a_vista": os que ficam à vista, "medida": a pergunta da medida que falta, ou None}} dos textos que já têm escolha nesta prefeitura. O item que saiu do Catálogo some, e sem o primeiro a escolha não vale."""
    nomes = {t: _na_tabela(chave(t), prefeitura) for t in textos if not t.strip().isdigit()}      # só dígitos é o código do item, e a busca já o acha
    if not nomes or not _existe(con, "resposta_guardada_do_modelo"):
        return {}
    linhas = con.execute("SELECT chave, resposta FROM resposta_guardada_do_modelo WHERE chave = ANY(%s) AND guardada_em > now() - make_interval(days => %s)",
                         (sorted(set(nomes.values())), VALE_POR_DIAS)).fetchall()
    guardadas = {l["chave"]: l["resposta"] for l in linhas if l["resposta"].get("grau", FALTA_PENSAR) > FALTA_PENSAR}
    pedidos = sorted({i for r in guardadas.values() for i in [*r["itens"], *r["a_vista"], *r.get("medida", {}).get("itens", [])]})
    if not pedidos:
        return {}
    ativos = {_nome(i): dict(i) for i in con.execute(
        "SELECT c.tipo, c.codigo, c.descricao FROM unnest(%s::text[], %s::int[]) AS p(tipo, codigo) JOIN item_do_catalogo_federal c USING (tipo, codigo) "
        "WHERE c.situacao = 'ativo'", ([i.partition(":")[0] for i in pedidos], [int(i.partition(":")[2]) for i in pedidos])).fetchall()}
    achados = {}
    for texto, nome in nomes.items():
        r = guardadas.get(nome)
        if r and r["itens"][0] in ativos:
            a_vista, medida = [ativos[i] for i in r["a_vista"] if i in ativos], r.get("medida", {})
            medidas = [ativos[i] for i in medida.get("itens", []) if i in ativos]
            achados[texto] = {"itens": [ativos[i] for i in r["itens"] if i in ativos], "a_vista": a_vista if len(a_vista) > 1 else [],
                              "medida": {"rotulo": medida["rotulo"], "itens": medidas} if len(medidas) > 1 else None}
    return achados


def guardar(con: db.Conexao, respostas: Any, prefeitura: int) -> dict[str, int]:
    """Guarda as novas para a prefeitura. A que já existe dá lugar à de grau maior e à pensada antes de novo. A vencida e a de item que saiu do Catálogo dão lugar a qualquer escolha."""
    _confere(respostas)
    guardadas = 0
    with con.transaction():
        for nome, r in sorted(respostas.items()):
            guardadas += con.execute(
                "INSERT INTO resposta_guardada_do_modelo AS velha (chave, resposta) VALUES (%s, %s) ON CONFLICT (chave) DO UPDATE SET resposta = EXCLUDED.resposta, guardada_em = now() "
                "WHERE (EXCLUDED.resposta->>'grau')::int > 0 AND ((velha.resposta->>'grau')::int < (EXCLUDED.resposta->>'grau')::int OR (EXCLUDED.resposta->>'grau')::int = 2 "
                "OR velha.guardada_em <= now() - make_interval(days => %s) OR NOT EXISTS (SELECT 1 FROM item_do_catalogo_federal c "
                "WHERE c.situacao = 'ativo' AND c.tipo = split_part(velha.resposta->'itens'->>0, ':', 1) AND c.codigo = split_part(velha.resposta->'itens'->>0, ':', 2)::int))",
                (_na_tabela(nome, prefeitura), json.dumps(r if r["grau"] else {**r, "prefeitura": prefeitura}), VALE_POR_DIAS)).rowcount      # a lista do que falta pensar também é de cada uma
    return {"guardadas": guardadas}


def por_pensar(con: db.Conexao, quantos: int, prefeitura: int) -> list[str]:
    """Os textos da prefeitura em que o modelo não terminou de pensar, do mais antigo para o mais novo. Quem é pensado sai da lista, porque a escolha toma o lugar do texto."""
    return [l["texto"] for l in con.execute("SELECT resposta->>'texto' AS texto FROM resposta_guardada_do_modelo WHERE resposta->>'grau' = '0' "
                                            "AND (resposta->>'prefeitura')::int = %s ORDER BY guardada_em, chave LIMIT %s", (prefeitura, quantos)).fetchall()]
