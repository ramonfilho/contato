"""Ponto 6, a folha de uma página: para cada etapa da compra, passou ou não passou, com a prova, e a regra que decide se o sistema é liberado (partes 5 e 6 do plano).

Entrada: os arquivos <ponto>.jsonl da pasta da saída. As frentes que gente faz (3, 5, 7, 8 e 11) entram por <pasta>/frentes_a_mao.txt, uma por linha: número | VERDE ou VERMELHO | a prova.
O que acontece: vale a última vez que cada conferência rodou em cada lugar e motor. Frente que não rodou sai vermelha.
Saída: folha_de_liberacao.txt, com SIM ou NÃO e o motivo, as nove etapas, as onze frentes, os defeitos com aviso e o que não foi testado, e lista_para_depois.txt."""
from __future__ import annotations

import json
from datetime import datetime

from comum import AVISO, FALHOU, IMPEDE, LISTA, NAO_EXISTE, NAO_RODOU, PASSOU
from percurso import COMPRAS, ETAPAS

FRENTES = ((1, "Percurso inteiro", "percurso"), (2, "Teste sem roteiro", ""), (3, "Documentos lidos", ""), (4, "Quem vê e pode o quê", "quem_ve"), (5, "Segurança e dados pessoais", ""), (6, "Muita gente e falhas", "falhas tempo"),
           (7, "Computador da prefeitura", ""), (8, "Acessibilidade", ""), (9, "Dados", ""), (10, "O que você já apontou", ""), (11, "Publicação e volta atrás", ""), (12, "Varredura das páginas (acréscimo do ponto 2)", "paginas"))
ADIA = ("quem_ve",)          # se alguém vê o que não podia, desligar uma parte não resolve
MAXIMO_COM_AVISO = 5


def _linhas(pasta) -> list[dict]:
    ultima: dict[tuple, dict] = {}
    for arquivo in sorted(pasta.glob("*.jsonl")):
        for texto in arquivo.read_text(encoding="utf-8").splitlines():
            x = json.loads(texto)
            ultima[(x["ponto"], x["onde"], x["motor"], x["nome"])] = x
    return list(ultima.values())


def _da_etapa(linhas: list[dict], etapa: str) -> str:
    partes = []
    for compra in (c["nome"] for c in COMPRAS):
        x = next((x for onde in ("ar", "copia") for x in linhas if x["ponto"] == "percurso" and x["onde"] == onde and x.get("numero_da_etapa") and x["etapa"] == etapa and x["compra"] == compra), None)
        partes.append(f"{compra}: {(x['situacao'] + (' no ar' if x['onde'] == 'ar' else ' na cópia')) if x else 'não rodou'}")
    return ", ".join(partes)


def roda(a) -> int:
    linhas = _linhas(a.saida)
    arquivo = a.saida / "frentes_a_mao.txt"
    a_mao = {int(p[0]): p[1:] for p in ([x.strip() for x in linha.split("|")] for linha in (arquivo.read_text(encoding="utf-8").splitlines() if arquivo.exists() else [])) if len(p) >= 3 and p[0].isdigit()}
    impede = [x for x in linhas if x["situacao"] == FALHOU and x["gravidade"] == IMPEDE]
    avisos = list({x["viu"].split("; ")[0][:90] if x["ponto"] == "paginas" else x["nome"]: x for x in linhas if x["situacao"] == FALHOU and x["gravidade"] == AVISO}.values())      # o mesmo defeito em dez telas é um
    lista = [x for x in linhas if x["situacao"] == FALHOU and x["gravidade"] == LISTA]
    faltam = [x for x in linhas if x["situacao"] in (NAO_EXISTE, NAO_RODOU)]
    frentes = []
    for numero, nome, pontos in FRENTES:
        delas = [x for x in linhas if x["ponto"] in pontos.split()]
        if numero in a_mao:
            verde, prova = a_mao[numero][0].upper() == "VERDE", a_mao[numero][1]
        else:
            certas = sum(x["situacao"] == PASSOU for x in delas)
            # a parte que não subiu só tira o verde do percurso. A que não rodou tira de todas, menos quando ela só se testa no outro lugar (gravidade aviso)
            segura = [x for x in delas if x["gravidade"] == IMPEDE and (x["situacao"] in (FALHOU, NAO_RODOU) or x["situacao"] == NAO_EXISTE and numero == 1)]
            verde = bool(delas) and not segura and all(any(x["ponto"] == p for x in delas) for p in pontos.split())
            if numero == 6 and not {20, 60, 120} <= {x.get("pessoas") for x in delas}:
                verde = False      # a frente pede muita gente junta, e 1 pessoa não responde por ela
            prova = f"{certas} de {len(delas)} conferências, em {', '.join(p + '.jsonl' for p in pontos.split())}" if delas else "não rodou"
        frentes.append((numero, nome, verde, prova))
    vermelhas = [f for f in frentes if not f[2]]
    if any(x["ponto"] in ADIA for x in impede):
        decisao = "NÃO. Alguém vê ou faz o que não podia, e desligar uma parte não resolve. A recomendação é adiar."
    elif impede or len(avisos) > MAXIMO_COM_AVISO:
        decisao = f"NÃO. {len(impede)} defeito(s) impedem liberar" + (f", e os {len(avisos)} com aviso passam do máximo de {MAXIMO_COM_AVISO}." if len(avisos) > MAXIMO_COM_AVISO else ".")
    elif vermelhas:
        decisao = f"SÓ A PARTE VERDE. Há {len(vermelhas)} frente(s) vermelha(s): a etapa com defeito fica desligada, a tela diz por quê, e a compra vai até a etapa anterior (decisão 310)."
    else:
        decisao = "SIM. As frentes estão verdes, e falta só o sim do Ramon."
    texto = [f"FOLHA DE LIBERAÇÃO DO SISTEMA DE COMPRAS, {datetime.now().astimezone():%d/%m/%Y às %H:%M}", f"Pode liberar? {decisao}", "", "AS 9 ETAPAS DA COMPRA (a prova é percurso.jsonl, com a imagem de cada uma)",
             *(f"  {n}. {etapa}: {_da_etapa(linhas, etapa)}" for n, etapa in enumerate(ETAPAS, 1)), "", "AS FRENTES",
             *(f"  {n}. {nome} {'.' * max(2, 46 - len(nome) - len(str(n)))} {'VERDE' if verde else 'VERMELHO'}, {prova}" for n, nome, verde, prova in frentes), "",
             f"O QUE IMPEDE LIBERAR ({len(impede)})", *(f"  {x['nome']}: {x['viu'][:150]}" for x in impede[:8]), f"ENTRA COM AVISO ({len(avisos)}, e o sexto vira impedimento)", *(f"  {x['nome']}: {x['viu'][:110]}" for x in avisos[:6]),
             f"O QUE NÃO FOI TESTADO ({len(faltam)})", *(f"  {x['nome']}: {x['viu'][:110]}" for x in faltam[:8]), "",
             "A REGRA: um defeito que impede já segura. Até 5 defeitos com contorno entram com aviso. Aparência vai para a lista. Frente que não rodou é vermelha. O sistema só é liberado com o sim do Ramon."]
    (a.saida / "folha_de_liberacao.txt").write_text("\n".join(texto) + "\n", encoding="utf-8")
    (a.saida / "lista_para_depois.txt").write_text("\n".join(f"{x['nome']}: {x['viu']}" for x in lista) + "\n", encoding="utf-8")
    print("\n".join(texto[:2]) + f"\nfolha em {a.saida / 'folha_de_liberacao.txt'}")
    return 0
