"""O arquivo de cada medida e a linha que o roteiro da publicação lê.

Entrada: o que __main__.py juntou da medida.
O que acontece: texto() escreve as réguas do Ramon com as palavras dele, o resultado contra cada uma, a comparação com a versão do ar e o tempo, com o que foi
medido no Mac separado do que é estimado para o ar. Todo critério que decide sai com a frase dele, a data e a hora ao lado. gravar() guarda o texto e, com o
mesmo nome, o JSON com os números por pedido, e não grava por cima de outra medida. apontar() põe o caminho na linha do pacote em vereditos_do_lote_<N>.txt,
no formato da trava: número | commit | conferência | medida.
Saída: os arquivos. Nenhum tem texto de pedido nem chave de compra, só o número do pedido.
"""
from __future__ import annotations

import json
import re
import statistics
from pathlib import Path
from typing import Any

from scripts.bancada_da_busca import conta

SEM_CONFERENCIA = "falta a conferência"
_NOMES = {"entre_as_3": "certa entre as 3 opções", "em_primeiro": "certa no primeiro cartão", "ja_selecionada": "certa no primeiro cartão, já selecionada"}
_CONTAS = {"aceita": "com as que valem", "certa": "só a que deu origem"}         # a primeira é a que decide, pela Decisão 133


def decimal(numero: float, casas: int = 2) -> str:
    return f"{numero:.{casas}f}".replace(".", ",")


def distribuicao(segundos: list[float]) -> str:
    """Mediana, 9 de cada 10, o pior e quantos passam de 3 segundos."""
    s = sorted(segundos)
    return (f"mediana {decimal(statistics.median(s))} s, 9 de cada 10 até {decimal(s[int(0.9 * (len(s) - 1))])} s, pior {decimal(s[-1])} s, "
            f"acima de 3 s: {sum(x > conta.LIMITE_DO_TEMPO_S for x in s)} de {len(s)}")


def _tabela(linhas: list[list[str]]) -> list[str]:
    larguras = [max(len(linha[i]) for linha in linhas) for i in range(len(linhas[0]))]
    return ["  " + "  ".join(celula.ljust(larguras[i]) if i == 0 else celula.rjust(larguras[i]) for i, celula in enumerate(linha)).rstrip() for linha in linhas]


def _pedidos(n: int) -> str:
    return f"{n} pedido{'s' if n != 1 else ''}"


def _minutos(segundos: float) -> str:
    n = round(segundos / 60)
    return "menos de 1 minuto" if n < 1 else f"{n} minuto{'s' if n != 1 else ''}"


def _palpite(quem: str, n: int) -> str:
    return (f"{quem} tem {n} chamadas ao banco novas ou que mudaram mais de 2 vezes desde a calibração, e o tempo delas no ar é um palpite." if n != 1
            else f"{quem} tem 1 chamada ao banco nova ou que mudou mais de 2 vezes desde a calibração, e o tempo dela no ar é um palpite.")


def _do_limite(v: dict[str, Any], outra: dict[str, Any] | None) -> str:
    """O tempo estimado contra a régua dos 3 segundos e, quando ela não passa, contra a Decisão 238."""
    c = conta.contra_o_limite_do_tempo(v["tempo"]["ar"]["segundos"], outra and outra["tempo"]["ar"]["segundos"])
    if c["resultado"] == conta.PASSA:
        return "PASSA"
    if c["acima_de_20_s"]:
        return f"NÃO PASSA, e fica barrada, com {_pedidos(c['acima_de_20_s'])} acima de 20 segundos"
    anotado = f"{c['acima_de_3_s']} de {c['pedidos']} entre 3 e 20 segundos"
    if c["pode_subir"] is None:
        return f"NÃO PASSA na régua dos 3 segundos. O número a anotar, pela Decisão 238, é {anotado}"
    return (f"NÃO PASSA na régua dos 3 segundos. Pela Decisão 238 pode subir com o número anotado, {anotado}, contra {c['entre_3_e_20_na_outra']} na {outra['nome']}" if c["pode_subir"]
            else f"NÃO PASSA, e pela Decisão 238 fica barrada, porque são {anotado}, contra {c['entre_3_e_20_na_outra']} na {outra['nome']}")


def _resultado(versoes: list[dict[str, Any]], comparacao: dict[str, dict[str, Any]] | None, avisos: list[str]) -> list[str]:
    """A conclusão, em poucas frases, antes dos números."""
    medida, outra, saida = versoes[-1], versoes[0] if len(versoes) > 1 else None, []
    s = medida["soma"]["compra_real"]
    if s["pedidos"]:
        so_a_origem = " e ".join(", ".join(str(s["certa"][leitura]) for leitura in _NOMES).rsplit(", ", 1))
        saida.append(f"- Acerto: {conta.contra_a_regua(medida['soma'])['resultado']}. A certa saiu entre as 3 opções em {s['aceita']['entre_as_3']} de {s['pedidos']}, no primeiro cartão em "
                     f"{s['aceita']['em_primeiro']} e já selecionada em {s['aceita']['ja_selecionada']}. Só com a compra que deu origem ao pedido seriam {so_a_origem}.")
    if medida["tempo"].get("ar"):
        avisos = [*(f"{frase} O tempo acima vale menos por isso." for v in versoes for frase in _ressalvas(v)), *avisos]
    saida.append(f"- Tempo, estimado para o ar: {_do_limite(medida, outra)}. São {distribuicao(medida['tempo']['ar']['segundos'])}." if medida["tempo"].get("ar")
                 else "- Tempo: sem estimativa para o ar, porque a bancada ainda não foi calibrada.")
    if comparacao is not None and s["pedidos"]:
        c = comparacao["aceita_em_primeiro"]
        passa_do_acaso = c["chance_do_acaso"] < 0.05
        saldo = len(c["ganhou"]) - len(c["perdeu"])
        saida.append(f"- Contra a {outra['nome']}, no primeiro cartão: ganhou {len(c['ganhou'])} e perdeu {len(c['perdeu'])}. "
                     + ("É igual." if not c["ganhou"] and not c["perdeu"] else f"A diferença {'passa' if passa_do_acaso else 'não passa'} do que o acaso daria"
                        + (f", e a versão medida é {'melhor' if saldo > 0 else 'pior'}." if passa_do_acaso else ".")))
    return saida + [f"- AVISO: {aviso}" for aviso in avisos]


def _da_regua(versoes: list[dict[str, Any]]) -> list[str]:
    pedidos = versoes[0]["soma"]["compra_real"]["pedidos"]
    if not pedidos:
        return ["Nenhum pedido deste conjunto é de compra real, e por isso a régua do acerto não se aplica a ele."]
    nove = -(-9 * pedidos // 10)
    linhas = [["", *(f"{v['nome']}, {texto}" for v in versoes for texto in _CONTAS.values()), "a régua pede"]]
    for leitura, nome in _NOMES.items():
        linhas.append([nome, *(str(v["soma"]["compra_real"][quem][leitura]) for v in versoes for quem in _CONTAS), f"{pedidos if leitura == 'entre_as_3' else nove} de {pedidos}"])
    linhas.append(["resultado", *(conta.contra_a_regua(v["soma"])["resultado"] if quem == "aceita" else "não decide" for v in versoes for quem in _CONTAS), ""])
    return [f"O que conta como certo: {conta.O_QUE_E_CERTO}",
            f"São {pedidos} pedidos de compra real. A coluna que decide conta a compra que deu origem ao pedido e as outras do mesmo objeto que o gabarito diz que valem. A outra coluna "
            "conta só a compra que deu origem ao pedido. As que o gabarito deixa à parte não contam em nenhuma.", *_tabela(linhas),
            f'Falta o Ramon dizer se "certo", nos 9 de 10, é estar no primeiro cartão ou vir já selecionada. As duas leituras estão na tabela, e {conta.DEPENDE} quer dizer que uma passa e a outra não.',
            "Compra que o gabarito deixa à parte no primeiro cartão: " + ", ".join(f"{_pedidos(v['soma']['compra_real']['a_parte_em_primeiro'])} na {v['nome']}" for v in versoes) + ".",
            "Cartões que juntam publicações que a base do dia separa: " + ", ".join(f"{v['soma']['cartoes_que_juntam_outra']} na {v['nome']}" for v in versoes) + ". Cada cartão vale pela compra "
            "que ele mostra, e quem diz que duas publicações são a mesma compra é a base do dia, igual para todas as versões."]


def _da_comparacao(comparacao: dict[str, dict[str, Any]]) -> list[str]:
    nomes = {**{f"{quem}_{leitura}": f"{nome} ({_CONTAS[quem]})" for quem in _CONTAS for leitura, nome in _NOMES.items()},
             "parecida_entre_as_3": "coisa nunca comprada, com a parecida entre as 3", "sem_parecida_disse_nenhuma": "coisa nunca comprada e sem parecida, com a resposta nenhuma"}
    numeros = lambda lista: f"{len(lista)}{' (' + ', '.join(map(str, lista)) + ')' if lista else ''}"
    mudou = [f"- {nome}: ganhou {numeros(c['ganhou'])} e perdeu {numeros(c['perdeu'])}. Chance do acaso: {decimal(100 * c['chance_do_acaso'], 1)}%."
             for chave, nome in nomes.items() if (c := comparacao.get(chave)) and (c["ganhou"] or c["perdeu"])]
    iguais = [nome for chave, nome in nomes.items() if (c := comparacao.get(chave)) and not c["ganhou"] and not c["perdeu"]]
    return [*mudou, *([f"- Sem nenhuma mudança: {', '.join(iguais)}."] if iguais else [])]


def _das_nunca_compradas(versoes: list[dict[str, Any]]) -> list[str]:
    saida = []
    for tipo, nome in (("com", "com uma parecida na base"), ("sem", "sem parecida")):
        chave = f"nunca_comprada_{tipo}_parecida"
        if versoes[0]["soma"][chave]["pedidos"]:
            saida.append(f"{_pedidos(versoes[0]['soma'][chave]['pedidos'])} {nome}:")
            for v in versoes:
                s = v["soma"][chave]
                saida.append(f"- {v['nome']}: o modelo disse nenhuma em {s['disse_nenhuma']}, parecida em {s['disse_parecida']} e igual em {s['disse_igual']}"
                             + (f". A parecida do gabarito saiu entre as 3 em {s['entre_as_3']}" if tipo == "com" else "") + ".")
    return saida or ["O conjunto não tem pedido de coisa nunca comprada."]


def _ressalvas(v: dict[str, Any]) -> list[str]:
    """Onde a estimativa vale menos: o que mudou desde a calibração e o Mac não vê."""
    ar, quem = v["tempo"]["ar"], f"A {v['nome']}"
    return [*([f"{quem} calcula o vetor do pedido com outra função, e a estimativa não vê essa mudança."] if ar["vetor_mudou"] else []),
            *([_palpite(quem, ar["palpites"])] if ar["palpites"] else []),
            *([f"{quem} faz outra pergunta ao modelo, e a estimativa soma ou tira 4,1 ms por pedaço de resposta de diferença."] if ar["pergunta_mudou"] else [])]


def _do_tempo(versoes: list[dict[str, Any]], calibracao: dict[str, Any] | None) -> list[str]:
    etapas = (("vetor do pedido", "vetor"), ("banco, somando as chamadas", "banco"), ("modelo, até duas respostas iguais", "modelo"), ("a busca inteira", "total"))
    linhas = [["mediana, em ms", *(v["nome"] for v in versoes)]] + [[nome, *(f"{v['tempo']['mac'][campo]:.0f}" for v in versoes)] for nome, campo in etapas]
    saida = ["MEDIDO NO MAC, com a cópia da base. A busca inteira sai do código de cada versão, com o que ele faz em paralelo, e o modelo entra com o tempo da API.",
             *_tabela(linhas),
             "As linhas do modelo e da busca inteira usam o tempo que cada resposta levou na hora em que foi pedida, às vezes em outro dia. Elas não comparam as versões.",
             *(f"Na {v['nome']}, a primeira busca, com a memória da função vazia, levou {v['tempo']['primeira_busca_ms']:.0f} ms só no banco do Mac." for v in versoes), ""]
    if calibracao is None or not versoes[0]["tempo"].get("ar"):
        return [*saida, "ESTIMADO PARA O AR: não há estimativa, porque a bancada ainda não foi calibrada. O comando provar calibra com uma rodada que o ar já respondeu."]
    buscas = len(versoes[0]["tempo"]["ar"]["segundos"])
    saida.append(f"ESTIMADO PARA O AR. Não é medida. A conta repete as {buscas} buscas que o ar fez com o commit {calibracao['commit'][:7]}, da prova de {calibracao['quando']}, cada uma uma vez só, com o "
                 "tempo que cada etapa teve lá, e o código da versão diz o que corre junto. Por isso o resultado não muda com o tamanho do conjunto. O Mac entra só com o quanto cada chamada ao "
                 "banco mudou de uma versão para a outra, medido na mesma hora, e mudança de até 15% é ruído dele e não conta. Vale para uma pessoa por vez.")
    for v in versoes:
        outra = versoes[0] if v is not versoes[0] else None
        saida += [f"- {v['nome']}: {distribuicao(v['tempo']['ar']['segundos'])}. {_do_limite(v, outra)}.", *(f"  {frase}" for frase in _ressalvas(v))]
    return [*saida, f"O que vale para o pacote que não passa nos 3 segundos: {conta.ENTRE_3_E_20}"]


def texto(m: dict[str, Any]) -> str:
    versoes, c, base = m["versoes"], m["conjunto"], m["base"]
    medida = versoes[-1]
    decide = ("É inédito, feito de compras nunca usadas, e esta é a rodada que decide se a versão sobe." if m["decide"]
              else "É fixo: compara versões, e não decide sozinho se uma sobe.")
    comparado = "Commit do ar:  {} ({})" if not m.get("escolhido_a_mao") else "Comparado com: {} ({}). Foi escolhido à mão, e pode não ser o que está no ar."
    partes = [
        "MEDIDA DA BUSCA DAS COMPRAS PARECIDAS, FEITA NO MAC, ANTES DE PUBLICAR",
        f"Feita em {m['feita_em']} pela bancada do repositório contato (scripts/bancada_da_busca, {m.get('bancada', 'versão não anotada')}). A base do ar só foi lida.",
        "A página Compras parecidas mostra ao servidor 3 compras que Contagem já fez, e ele escolhe a que serve de modelo para o documento novo.",
        "", f"Commit medido: {medida['commit']} ({medida['assunto']})",
        *([comparado.format(versoes[0]["commit"], versoes[0]["assunto"])] if len(versoes) > 1 else ["É o commit que está no ar."] if m["e_o_do_ar"] else []),
        f"Base: cópia {base['banco']}, da base do ar, conferida em {base['quando']}, com {base['compras_da_prefeitura']} compras da prefeitura com documento lido.",
        f"Conjunto: {c['nome']}, com {c['pedidos']} pedidos. {decide}",
        "", "RESULTADO", *_resultado(versoes, m["comparacao"], m.get("avisos") or []),
        "", "1. CONTRA A RÉGUA DO ACERTO", conta.REGUA_DO_ACERTO, *_da_regua(versoes),
        "", "2. CONTRA A RÉGUA DO TEMPO", conta.REGUA_DO_TEMPO, *_do_tempo(versoes, m["calibracao"])]
    if len(versoes) > 1:
        partes += ["", f"3. CONTRA A {versoes[0]['nome'].upper()}", "Os números entre parênteses são os dos pedidos. Abaixo de 5% a diferença passa do que o acaso daria.", *_da_comparacao(m["comparacao"])]
    partes += ["", "4. COISA QUE CONTAGEM NUNCA COMPROU", *_das_nunca_compradas(versoes),
               "", "5. COMO FOI MEDIDO",
               f"- Antes de medir, a conta acertou o conjunto inventado de resposta conhecida, e cada versão acertou {m['conhecidos']} pedidos de resposta certa sabida.",
               *(f"- {v['nome'].capitalize()}: banco usado: {v['banco']}. Custo estimado do modelo e do vetor no ar: US$ {decimal(v['custo_por_pedido'], 5)} por pedido." for v in versoes),
               "- As duas versões recebem as mesmas respostas do modelo quando fazem a mesma pergunta, e por isso só a mudança da lista ou da pergunta as separa.",
               *([f"- {versoes[0]['soma']['fora_da_base']} pedidos saíram da conta, porque nenhuma das compras certas está na cópia."] if versoes[0]["soma"]["fora_da_base"] else []),
               *(f"- O modelo falhou em {v['soma']['modelo_falhou']} pedidos na {v['nome']}." for v in versoes if v["soma"]["modelo_falhou"]),
               f"- A medida levou {_minutos(m['duracao_s'])} e fez {m['perguntas']} perguntas novas ao modelo pela assinatura do Claude, sem gasto na conta da API.",
               f"- A carga do Mac no fim da medida era {decimal(m['carga_do_mac'], 1)}. A estimativa para o ar desconta a carga, porque o commit da calibração é medido junto.",
               "- Os números por pedido estão no arquivo de mesmo nome com final .json."]
    return "\n".join(partes) + "\n"


def texto_da_prova(p: dict[str, Any], passou: bool) -> str:
    """A bancada contra o ar, no mesmo commit e nos mesmos pedidos."""
    somas, total = p["somas"], p["conjunto"]["pedidos"]
    reais = somas["bancada"]["compra_real"]["pedidos"]
    acerto = [[f"de {reais} pedidos de compra real", *somas]] + [
        [f"{nome}, {_CONTAS[quem]}", *(str(s["compra_real"][quem][leitura]) for s in somas.values())] for quem in _CONTAS for leitura, nome in _NOMES.items()]
    nunca = [["coisa nunca comprada", *somas]] + [
        [f"disse {nome}, nos {somas['bancada'][chave]['pedidos']} {texto}", *(str(s[chave][campo]) for s in somas.values())]
        for chave, texto in (("nunca_comprada_com_parecida", "com parecida"), ("nunca_comprada_sem_parecida", "sem parecida")) if somas["bancada"][chave]["pedidos"]
        for nome, campo in (("nenhuma", "disse_nenhuma"), ("parecida", "disse_parecida"), ("igual", "disse_igual"))]
    iguais = [[f"em {total} pedidos, deram igual", "primeiro cartão", "as 3 compras", "resposta do modelo"]] + [
        [quem, *(str(c[k]) for k in ("primeiro_cartao", "as_3_compras", "resposta_do_modelo"))] for quem, c in p["concordam"].items()]
    t = p["tempo"]
    partes = [
        "PROVA DA BANCADA DA BUSCA: O QUE O MAC DEU CONTRA O QUE O AR JÁ TINHA RESPONDIDO",
        f"Feita em {p['feita_em']}, com o commit {p['commit'][:7]} ({p['assunto']}).",
        f"O ar respondeu a estes {total} pedidos quando esse commit estava publicado. A bancada rodou o mesmo commit na cópia {p['base']['banco']}, conferida em {p['base']['quando']}.",
        f"A rodada do ar está em {p['saidas']}.",
        "", "1. O ACERTO", *_tabela(acerto), "", *_tabela(nunca),
        "", "2. PEDIDO A PEDIDO", *_tabela(iguais),
        "A última linha é o ar contra ele mesmo, porque o modelo varia de uma vez para a outra. A bancada repete o ar quando as duas primeiras ficam perto dela.",
        "", "3. O TEMPO, EM SEGUNDOS, COMO A PESSOA ESPERA NA PÁGINA",
        f"- Medido no ar: {distribuicao(t['medidos_no_ar'])}.",
        f"- Estimado pela bancada, já calibrada com esta rodada: {distribuicao(t['ar']['segundos'])}.",
        *([f"- Previsto antes, só com a calibração do commit {p['anterior']['commit'][:7]}, de {p['anterior']['quando']}: {distribuicao(t['previsto']['segundos'])}."
           + (" A função que calcula o vetor mudou entre os dois commits, e o Mac não vê essa mudança." if t["previsto"]["vetor_mudou"] else "")
           + (" " + _palpite("A versão da prova", t["previsto"]["palpites"]) if t["previsto"]["palpites"] else "")] if t["previsto"] else []),
        f"- No Mac, sem levar ao ar, a busca inteira teve mediana de {t['mac']['total']:.0f} ms: vetor {t['mac']['vetor']:.0f}, banco {t['mac']['banco']:.0f} e modelo {t['mac']['modelo']:.0f}.",
        "- A estimativa calibrada com a própria rodada repete as buscas dela, e por isso só mostra que a conta fecha. A prova do tempo é a previsão, feita sem ver a rodada.",
        "", "4. A CONCLUSÃO",
        (f"O primeiro cartão bateu com o da página no ar em {p['concordam']['bancada e página no ar']['primeiro_cartao']} de {total}, e "
         + ("a calibração do tempo foi guardada." if p["calibrou"] else "a calibração do tempo ficou como estava, porque a guardada é de uma rodada mais nova do ar.") if passou
         else f"O primeiro cartão bateu com o do ar em só {p['concordam']['bancada e página no ar']['primeiro_cartao']} de {total}. A bancada não repete o ar, e nada foi calibrado."),
        f"A prova levou {_minutos(p['duracao_s'])} e fez {p['perguntas']} perguntas novas ao modelo, pela assinatura do Claude."]
    return "\n".join(partes) + "\n"


def gravar(m: dict[str, Any], pasta: Path, nome: str, escrito: str) -> Path:
    """Os dois arquivos, sempre novos. O nome tem o segundo, e se mesmo assim já existir outro igual este ganha um número no fim."""
    pasta.mkdir(parents=True, exist_ok=True)
    livre = next(n for n in (nome, *(f"{nome}_{i}" for i in range(2, 100))) if not (pasta / f"{n}.txt").exists() and not (pasta / f"{n}.json").exists())
    for final, conteudo in ((".json", json.dumps(m, ensure_ascii=False, indent=1)), (".txt", escrito)):
        with (pasta / f"{livre}{final}").open("x", encoding="utf-8") as arquivo:
            arquivo.write(conteudo)
    return pasta / f"{livre}.txt"


def apontar(vereditos: Path, pacote: str, commit: str, medida: Path) -> str:
    """A linha do pacote com esta medida. As outras linhas e a conferência que já estava escrita ficam como estão."""
    linhas = vereditos.read_text(encoding="utf-8").splitlines() if vereditos.exists() else []
    conferencia, onde = SEM_CONFERENCIA, None
    for i, linha in enumerate(linhas):
        campos = [c.strip() for c in linha.split("|")]
        if len(campos) == 4 and campos[0] == pacote and not linha.lstrip().startswith("#"):
            onde = i
            # a conferência de outro commit não vale para este
            conferencia = campos[2] if commit.startswith(campos[1]) or campos[1].startswith(commit) else SEM_CONFERENCIA
    nova = f"{pacote} | {commit} | {conferencia} | {medida}"
    linhas = [nova if i == onde else linha for i, linha in enumerate(linhas)] if onde is not None else [*linhas, nova]
    vereditos.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return nova


def nome_do_arquivo(prefixo: str, quando: str, commit: str, conjunto: str) -> str:
    dia, hora = quando.split(" ")
    return f"{prefixo}_{'-'.join(reversed(dia.split('/')))}_{re.sub(':', '', hora)}_{commit[:7]}_{conjunto}"
