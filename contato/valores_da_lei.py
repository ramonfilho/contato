"""O aviso do ato anual, decreto ou portaria, que atualiza os valores da Lei 14.133 (Decisão 152, 23/12/2026).

Para que serve: o art. 182 da Lei 14.133 manda o Poder Executivo federal atualizar os valores dela a cada 1º de janeiro, e isso tem saído
por decreto no fim de dezembro. O de 2027 saiu por portaria do Ministério da Gestão (Portaria MGI 10.379, de 30/12/2026), porque o art. 3º do Decreto 12.807/2025
passou a tarefa a ele, e por isso o programa procura os dois. O texto dos artigos não muda. A página da lei na Câmara dos Deputados só troca a nota "(Vide Decreto nº 12.807, de 29/12/2025)", que a releitura mensal ignora.
O que consome: a página da Lei 14.133 na Câmara (contato/normas_da_camara.py), um pedido por leitura.
Quem usa o que produz: a leitura das 00:30 (contato/atualizacao_da_noite.py) junta o aviso aos outros, e o alarme que já existe manda o
e-mail. O aviso só diz que o decreto chegou. O texto dele não é guardado.
Como se prova: com uma nota de decreto ou de portaria que não estava na página conferida em 23/12/2026, sai um aviso com o número e os artigos, uma vez só.

Quando lê: de 29 de dezembro a 31 de janeiro, a cada 7 dias (cinco leituras). Fora dessas datas a função devolve sem pedir nada. Quando o
decreto novo aparece no art. 75 (os limites da dispensa), a leitura para até o próximo 29 de dezembro. Não há agendamento próprio.
Estado: valores_da_lei_14133.json, na pasta dos decretos do estado no S3. A lista dos decretos já vistos nasce da página de referência
que vai na semente, e não da página que a releitura mensal troca, para a releitura não esconder o decreto novo.
Falha: a leitura que cai é tentada na noite seguinte e sai na nota do relatório. Na terceira noite seguida vira aviso.
"""
from __future__ import annotations

import datetime as dt
import http.client
import json
import re
from pathlib import Path

from contato import normas_atualizacao as na
from contato import normas_corte, normas_da_camara

LEI = ("lei", 14133, 2021)
ARQUIVO = "valores_da_lei_14133.json"
DIAS = 7
FALHAS_ATE_O_AVISO = 3
ARTIGO_DA_DISPENSA = "75"
_VIDE = re.compile(r"\(Vide ([^()]*)\)")
# o nome do órgão pode vir entre a palavra Portaria e o número, e a mesma nota pode citar mais de um ato
_ATO = re.compile(r"\b(Decreto|Portaria\b[^()\d]{0,60}?) n[º°]\s*([\d.]+), de \d{1,2}[º°]?/\d{1,2}/(\d{4})")


def na_janela(hoje: dt.date) -> bool:
    return hoje.month == 1 or (hoje.month == 12 and hoje.day >= 29)


def comeco_da_janela(hoje: dt.date) -> dt.date:
    """O 29 de dezembro da janela em que `hoje` está."""
    return dt.date(hoje.year if hoje.month == 12 else hoje.year - 1, 12, 29)


def decretos_citados(linhas: list[str]) -> dict[str, list[str]]:
    """"12.807/2025" -> os artigos em que a página põe a nota "(Vide Decreto nº 12.807, de 29/12/2025)". A portaria leva o nome: "Portaria MGI nº 10.379/2026"."""
    achados: dict[str, list[str]] = {}
    for r in normas_corte.cortar(linhas)[0]:
        for nome, numero, ano in (ato for nota in _VIDE.findall("\n".join(r["linhas"])) for ato in _ATO.findall(nota)):
            artigos = achados.setdefault(f"{numero}/{ano}" if nome == "Decreto" else f"{' '.join(nome.split())} nº {numero}/{ano}", [])
            if r["artigo"] not in artigos:
                artigos.append(r["artigo"])
    return achados


def _le_estado(raiz: Path) -> dict:
    caminho = raiz / ARQUIVO
    if caminho.exists():
        return json.loads(caminho.read_text(encoding="utf-8"))
    referencia = (raiz / normas_corte.LEI_NA_CAMARA_REFERENCIA).read_text(encoding="utf-8")
    return {"vistos": sorted(decretos_citados(normas_corte.linhas_do_md(referencia)[0])), "lida_em": "", "chegou_em": "", "falhas": 0}


def confere(raiz: Path, cliente: na.Cliente, hoje: dt.date) -> dict:
    """Uma noite. Devolve rodou, motivo, aviso e nota, e grava o estado só quando pediu a página."""
    saida: dict = {"rodou": False, "aviso": [], "nota": []}
    if not na_janela(hoje):
        return {**saida, "motivo": "fora das datas (29/12 a 31/01)"}
    if not (raiz / normas_corte.LEI_NA_CAMARA_REFERENCIA).exists():
        return {**saida, "motivo": "a pasta não tem a página de referência da Lei 14.133"}
    estado = _le_estado(raiz)
    comeco = comeco_da_janela(hoje).isoformat()
    if estado["chegou_em"] >= comeco:
        return {**saida, "motivo": f"o ato do ano já chegou ({estado['chegou_em']})"}
    if estado["lida_em"] >= comeco and (hoje - dt.date.fromisoformat(estado["lida_em"])).days < DIAS:
        return {**saida, "motivo": f"lida em {estado['lida_em']}"}
    saida.update(rodou=True, motivo="a semana da leitura")
    try:
        pagina = cliente.pagina_da_camara(normas_da_camara.PAGINAS[LEI][0])
        citados = decretos_citados(normas_da_camara.le_texto(pagina, LEI)["texto"])
        if not citados:
            raise ValueError("a página não traz nenhuma nota de decreto nem de portaria")
    except (na.Bloqueio, na.PedeLogin, OSError, http.client.HTTPException, ValueError) as erro:
        estado["falhas"] += 1
        frase = f"a leitura semanal da Lei 14.133 na Câmara falhou ({estado['falhas']} noites seguidas): {type(erro).__name__}: {str(erro)[:150]}"
        saida["aviso" if estado["falhas"] == FALHAS_ATE_O_AVISO else "nota"].append(frase)
    else:
        novos = {d: artigos for d, artigos in citados.items() if d not in estado["vistos"]}
        for ato, artigos in novos.items():
            novo, do_ano = ("uma portaria nova, a", "a portaria") if ato.startswith("Portaria") else ("um decreto novo, o Decreto Federal", "o decreto")
            saida["aviso"].append(f"a página da Lei 14.133 na Câmara cita {novo} {ato}, nos arts. {', '.join(artigos)}"
                                  + (f": é {do_ano} do ano que atualiza os valores, conferir os limites da dispensa" if ARTIGO_DA_DISPENSA in artigos
                                     else ""))
            if ARTIGO_DA_DISPENSA in artigos:
                estado["chegou_em"] = hoje.isoformat()
        estado.update(vistos=sorted({*estado["vistos"], *novos}), lida_em=hoje.isoformat(), falhas=0)
        saida["novos"] = sorted(novos)
    na._grava_texto(raiz / ARQUIVO, json.dumps(estado, ensure_ascii=False, indent=1) + "\n")
    return saida
