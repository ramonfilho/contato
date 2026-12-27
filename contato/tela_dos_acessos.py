"""A página Registro de acesso (27/12/2026): quem entrou, quando, de que endereço e o que fez, para quem administra os acessos ver, filtrar e baixar.

O setor de compras vê a prefeitura inteira, e quem cria os acessos de uma secretaria vê só a dela. Os outros recebem a mesma página de endereço que não existe.
Quem grava cada linha é a própria tela (contato/registro_de_acesso.py), e quem confere o que cada um pode ver é o banco."""
from __future__ import annotations

import csv
import io
import re
from typing import Any
from urllib.parse import urlencode

from contato import registro_de_acesso as registro
from contato import tela_visual as visual

ROTA = "/acessos"
_e = visual._e
MUDOU_NA_CONTA = {"criado": "Criou a conta de {}", "senha": "Trocou a senha de {}", "bloquear": "Bloqueou o acesso de {}", "desbloquear": "Desbloqueou o acesso de {}",
                  "dar": "Deixou {} criar acessos", "tirar": "Tirou de {} o poder de criar acessos", "aprova": "Mudou o que {} aprova", "apagar": "Apagou a conta de {}",
                  "tirou": "Tirou dos documentos o nome que tinha ficado de {}", "deixou": "Deixou nos documentos o nome que tinha ficado de {}"}
PORQUES = {"senha-ou-email-errado": "senha ou e-mail errado", "senha-errada-cinco-vezes": "bloqueio de 15 minutos depois de cinco senhas erradas",
           "senha-atual-errada": "errou a senha atual", "senha-fora-da-regra": "a senha nova não servia",
           "acesso-bloqueado": "o acesso está bloqueado", "acesso-fechado": "o acesso foi bloqueado ou a senha foi trocada"}


def _da_acao(pagina: str, detalhe: str) -> str:
    """O que a pessoa fez numa página da compra, com o documento de que se trata, ou vazio quando o detalhe não diz."""
    for acao, nome in registro.ACOES.get(pagina, {}).items():
        sobre = registro.DETALHES.get(detalhe.removeprefix(acao + "-"), "") if detalhe.startswith(acao + "-") else ""
        if detalhe == acao or sobre:
            return nome + (f" ({sobre})" if sobre else "")
    return ""


def frase(linha: dict[str, Any], nomes: dict[int, str]) -> str:
    """O que a pessoa fez, numa frase que se lê sozinha."""
    o_que, detalhe = registro.O_QUE.get(linha["o_que"], linha["o_que"]), linha["detalhe"] or ""
    na_conta = re.fullmatch(r"([a-z]+)-(\d+)", detalhe)
    if linha["pagina"] == "usuarios" and na_conta and na_conta[1] in MUDOU_NA_CONTA:
        return MUDOU_NA_CONTA[na_conta[1]].format(nomes.get(int(na_conta[2]), "uma conta que não existe mais"))
    if linha["pagina"] == "minha-senha" and linha["o_que"] == "mudou":
        return "Trocou a própria senha"
    if linha["o_que"] in ("entrou", "saiu", "nao-entrou"):
        return o_que + (f": {PORQUES[detalhe]}" if detalhe in PORQUES else "")
    if linha["o_que"] == "mudou" and (feito := _da_acao(linha["pagina"], detalhe)):
        return feito
    dela = registro.DETALHES.get(detalhe) or registro.DE_FORA_DO_SETOR.get(detalhe) or PORQUES.get(detalhe, "")
    return f'{o_que}: {registro.PAGINAS.get(linha["pagina"], linha["pagina"].replace("-", " "))}' + (f" ({dela})" if dela else "") + (
        ", porque a compra já tinha andado" if linha["o_que"] == "recusado" and linha.get("resposta") == 303 else "")


def _quem(linha: dict[str, Any]) -> str:
    return linha["nome"] or ("Conta que não existe mais" if linha["usuario_id"] else "E-mail fora do cadastro")


def planilha(linhas: list[dict[str, Any]], nomes: dict[int, str], seguro: Any) -> str:
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(["Data e hora", "Quem", "Secretaria", "O que fez", "Compra", "Endereço de rede"])
    for l in linhas:
        escritor.writerow([l["quando"], seguro(_quem(l)), seguro(l["secretaria"] or "Setor de compras"), seguro(frase(l, nomes)), seguro(l["compra"] or l["processo_id"] or ""),
                           l["endereco"] or "não informado"])
    return "\ufeff" + saida.getvalue()


def pagina(*, base: str, cascata: dict, lido: dict[str, Any], p: dict[str, str]) -> str:
    nomes = {x["id"]: x["nome"] for x in lido["pessoas"]}
    alvo = lambda **troca: f"{_e(base)}{ROTA}?" + _e(urlencode({k: v for k, v in {**p, **troca}.items() if v}))  # noqa: E731
    filtros = (f'<form class="filtros" method="get" action="{_e(base)}{ROTA}" aria-label="Filtros">'
               + visual._campo_select("a-pessoa", "pessoa", "Pessoa", [("", "Todas")] + [(str(x["id"]), x["nome"] + (f' ({x["secretaria"]})' if x["secretaria"] else "")) for x in lido["pessoas"]], p["pessoa"])
               + visual._campo_select("a-oque", "o_que", "O que fez", [("", "Tudo"), *registro.O_QUE.items()], p["o_que"])
               + visual._campo_data("a-de", "de", "De", p["de"]) + visual._campo_data("a-ate", "ate", "Até", p["ate"])
               + f'<div class="br-input"><label for="a-compra">Número da compra</label><input id="a-compra" name="compra" type="text" maxlength="80" value="{_e(p["compra"])}"></div>'
               '<div class="acoes"><button class="br-button primary" type="submit">Filtrar</button>'
               f'<a class="br-button secondary" href="{_e(base)}{ROTA}">Limpar filtros</a></div></form>')
    if not lido["linhas"]:
        area = visual.estado_vazio("Nada encontrado com esses filtros.", "Mude um filtro ou volte a ver tudo.", f'<a class="br-button secondary" href="{_e(base)}{ROTA}">Limpar filtros</a>')
        baixar = ""
    else:
        linhas = "".join(
            f'<tr><td>{_e(l["quando"])}</td><td>{_e(_quem(l))}</td><td>{_e(l["secretaria"] or "Setor de compras")}</td><td>{_e(frase(l, nomes))}</td>'
            f'<td>{_e(l["compra"] or l["processo_id"] or "")}</td><td>{_e(l["endereco"] or "não informado")}</td></tr>' for l in lido["linhas"])
        area = ('<div class="br-table tabela-plano"><div class="responsive" tabindex="0" role="region" aria-label="Registro de acesso"><table><caption>Registro de acesso</caption><thead><tr>'
                + "".join(f'<th scope="col">{t}</th>' for t in ("Data e hora", "Quem", "Secretaria", "O que fez", "Compra", "Endereço de rede")) + f"</tr></thead><tbody>{linhas}</tbody></table></div></div>"
                + visual.paginas_numeradas(min(lido["total"], registro.MAXIMO_DE_LINHAS), lido["pagina"], registro.POR_PAGINA, lambda n: alvo(pagina=str(n))))
        muitas = lido["total"] > registro.MAXIMO_DE_LINHAS
        baixar = (f'<a class="br-button secondary" href="{alvo(baixar="1")}" data-ui-baixa data-aviso="Planilha gerada.">{visual.icone("download")} Baixar em planilha</a>'
                  + (f'<p class="ajuda">São mais de {visual.numero_br(registro.MAXIMO_DE_LINHAS)} linhas, e aparecem as mais novas. Escolha um período menor para ver e baixar as outras.</p>' if muitas else ""))
    corpo = (f'<div class="cabeca"><div><h1>Registro de acesso</h1><p class="sub">Quem entrou no sistema, quando, de onde e o que fez. Cada linha fica guardada por 6 meses.</p></div>{baixar}</div>\n{filtros}\n{area}')
    return visual.pagina_com_casca("Registro de acesso", corpo, base=base, cascata=cascata, ativo="acessos", migalhas=[("Início", f"{base}/"), ("Registro de acesso", None)])


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    """Só leitura: GET mostra a página de 50 linhas, e com baixar=1 o arquivo com todas as linhas do filtro."""
    cascata = ler_cascata()
    nao_ha = tela._resposta(404, visual.pagina_de_erro("Página não encontrada", "O endereço não leva a nenhuma página.", base, cascata))
    if metodo != "GET" or not (cascata["usuario"]["papel"] == "central" or cascata["usuario"].get("cria_acessos") is True):
        return nao_ha
    dia = lambda campo: d.isoformat() if (d := tela._data(consulta.get(campo, ""))) else ""  # noqa: E731
    p = {"pessoa": consulta.get("pessoa", "") if re.fullmatch(r"[1-9]\d{0,8}", consulta.get("pessoa", "")) else "", "de": dia("de"), "ate": dia("ate"),
         "o_que": consulta.get("o_que", "") if consulta.get("o_que") in registro.O_QUE else "", "compra": consulta.get("compra", "")[:80]}
    tudo = consulta.get("baixar") == "1"
    lido = fonte.registro_de_acesso(usuario_id, {**p, "pessoa": int(p["pessoa"]) if p["pessoa"] else None, "pagina": tela._inteiro(consulta.get("pagina", ""), 1), "tudo": tudo})
    if lido.get("leu") is not True:      # o poder foi tirado agora há pouco, e a cascata guardada ainda não sabe
        fonte.esquecer_cascata(usuario_id)
        return nao_ha
    if tudo:
        return tela._resposta(200, planilha(lido["linhas"], {x["id"]: x["nome"] for x in lido["pessoas"]}, tela._csv_seguro), extra={
            "content-type": "text/csv; charset=utf-8", "content-disposition": 'attachment; filename="registro-de-acesso.csv"'})
    return tela._resposta(200, pagina(base=base, cascata=cascata, lido=lido, p=p))
