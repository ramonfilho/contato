"""A página Registro de acesso (27/12/2026): quem entrou, quando, de que endereço e o que fez, para quem administra os acessos ver, filtrar e baixar.

O setor de compras vê a prefeitura inteira, e quem cria os acessos de uma secretaria vê só a dela. Os outros recebem a mesma página de endereço que não existe.
Quem grava cada linha é a própria tela (contato/registro_de_acesso.py), e quem confere o que cada um pode ver é o banco."""
from __future__ import annotations

import calendar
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
PORQUES = {"pediu-o-codigo": "pediu o código para trocar a senha", "trocou-a-senha-com-o-codigo": "trocou a própria senha com o código do e-mail",
           "codigo-que-nao-vale": "digitou um código que não vale", "codigo-errado-cinco-vezes": "errou o código cinco vezes", "muitos-pedidos-de-codigo": "pediu códigos demais",
           "email-nao-saiu": "o e-mail com o código não saiu", "email-fora-do-formato": "e-mail incompleto",
           "senha-ou-email-errado": "senha ou e-mail errado", "senha-errada-cinco-vezes": "bloqueio de 15 minutos depois de cinco senhas erradas",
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
        ", porque a compra já tinha andado" if linha["o_que"] == "recusado" and linha.get("resposta") == 303 and detalhe != "acesso-fechado" else "")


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
        baixar = (f'<a class="br-button secondary" href="{alvo(baixar="meses")}">{visual.icone("download")} Baixar em planilha</a>'
                  + (f'<p class="ajuda">São mais de {visual.numero_br(registro.MAXIMO_DE_LINHAS)} linhas, e aparecem as mais novas. Escolha um período menor para ver as outras. A planilha sai por mês, com todas.</p>' if muitas else ""))
    corpo = (f'<div class="cabeca"><div><h1>Registro de acesso</h1><p class="sub">Quem entrou no sistema, quando, de onde e o que fez. Cada linha fica guardada por 6 meses.</p></div>{baixar}</div>\n{filtros}\n{area}')
    return visual.pagina_com_casca("Registro de acesso", corpo, base=base, cascata=cascata, ativo="acessos", migalhas=[("Início", f"{base}/"), ("Registro de acesso", None)])


MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")


def pagina_dos_meses(*, base: str, cascata: dict, meses: list[dict[str, Any]], p: dict[str, str], inteiro: bool = False) -> str:
    """Um arquivo por mês, e o mês grande em partes, porque um arquivo com tudo não cabe na resposta da nuvem. `inteiro` diz que os filtros não acharam nada e que as
    planilhas são do registro inteiro."""
    endereco = lambda **mais: f"{_e(base)}{ROTA}" + _e("?" + urlencode({k: v for k, v in {**p, **mais}.items() if v}))  # noqa: E731
    itens = ""
    for m in meses:
        ano, mes = m["mes"].split("-")
        nome, partes = f"{MESES[int(mes) - 1]} de {ano}", -(-m["linhas"] // registro.LINHAS_POR_ARQUIVO)
        itens += f'<li>{nome.capitalize()}, {visual.numero_br(m["linhas"])} {"linha" if m["linhas"] == 1 else "linhas"} ' + " ".join(
            f'<a class="br-button secondary" href="{endereco(baixar="1", mes=m["mes"], parte=str(n))}" data-ui-baixa data-aviso="Planilha gerada.">{visual.icone("download")} '
            f'Baixar {nome}{f", parte {n} de {partes}" if partes > 1 else ""}</a>' for n in range(1, partes + 1)) + "</li>"
    corpo = ('<div class="cabeca"><div><h1>Baixar o registro de acesso</h1><p class="sub">'
             + ("Com os filtros que você escolheu não há nenhuma linha. Estas são as planilhas do registro inteiro." if inteiro else "Cada mês é uma planilha. Os filtros que você escolheu continuam valendo.") + '</p></div>'
             f'<a class="br-button secondary" href="{endereco()}">Voltar ao registro</a></div>' + (f"<ul>{itens}</ul>" if itens else visual.estado_vazio("O registro ainda não tem nenhuma linha.", "Cada acesso ao sistema entra aqui sozinho.")))
    return visual.pagina_com_casca("Baixar o registro de acesso", corpo, base=base, cascata=cascata, ativo="acessos",
                                   migalhas=[("Início", f"{base}/"), ("Registro de acesso", f"{base}{ROTA}"), ("Baixar", None)])


def _do_mes(p: dict[str, str], mes: str) -> dict[str, str]:
    """Os filtros da página dentro daquele mês."""
    ultimo = f"{mes}-{calendar.monthrange(int(mes[:4]), int(mes[5:]))[1]:02d}"
    return {**p, "de": max(p["de"], f"{mes}-01"), "ate": min(p["ate"] or ultimo, ultimo)}


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    """Só leitura: GET mostra a página de 50 linhas, com baixar=meses os meses que há, e com baixar=1 o arquivo de um mês (ou de uma parte dele)."""
    cascata = ler_cascata()
    nao_ha = tela._resposta(404, visual.pagina_de_erro("Página não encontrada", "O endereço não leva a nenhuma página.", base, cascata))
    if metodo != "GET" or not (cascata["usuario"]["papel"] == "central" or cascata["usuario"].get("cria_acessos") is True):
        return nao_ha
    dia = lambda campo: d.isoformat() if (d := tela._data(consulta.get(campo, ""))) else ""  # noqa: E731
    p = {"pessoa": consulta.get("pessoa", "") if re.fullmatch(r"[1-9]\d{0,8}", consulta.get("pessoa", "")) else "", "de": dia("de"), "ate": dia("ate"),
         "o_que": consulta.get("o_que", "") if consulta.get("o_que") in registro.O_QUE else "", "compra": consulta.get("compra", "")[:80]}
    mes = consulta.get("mes", "") if re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", consulta.get("mes", "")) else ""
    tudo, meses = consulta.get("baixar") == "1" and bool(mes), consulta.get("baixar") in ("1", "meses") and not (consulta.get("baixar") == "1" and mes)
    parte = tela._inteiro(consulta.get("parte" if tudo else "pagina", ""), 1)
    lido = fonte.registro_de_acesso(usuario_id, {**(_do_mes(p, mes) if tudo else p), "pessoa": int(p["pessoa"]) if p["pessoa"] else None, "pagina": parte, "tudo": tudo,
                                                 **({"meses": True} if meses else {})})
    if lido.get("leu") is not True:      # o poder foi tirado agora há pouco, e a cascata guardada ainda não sabe
        fonte.esquecer_cascata(usuario_id)
        return nao_ha
    if meses and "meses" in lido:
        if inteiro := not lido["meses"] and any(p.values()):      # os filtros não acham nada: a página mostra sozinha o registro inteiro
            p = dict.fromkeys(p, "")
            lido = fonte.registro_de_acesso(usuario_id, {"meses": True})
        return tela._resposta(200, pagina_dos_meses(base=base, cascata=cascata, meses=lido.get("meses", []), p=p, inteiro=inteiro))
    if tudo:
        return tela._resposta(200, planilha(lido["linhas"], {x["id"]: x["nome"] for x in lido["pessoas"]}, tela._csv_seguro), extra={
            "content-type": "text/csv; charset=utf-8", "content-disposition": f'attachment; filename="registro-de-acesso-{mes}{f"-parte-{parte}" if parte > 1 else ""}.csv"'})
    return tela._resposta(200, pagina(base=base, cascata=cascata, lido=lido, p=p))
