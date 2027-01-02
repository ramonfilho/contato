"""Baixar os documentos da compra: um em PDF, ou todos os prontos num arquivo só, para a pessoa pôr no SEI (27/12/2026).

Entrada: GET /documento/baixar?processo=N&tipo=T, com T de um documento, mapa_de_precos ou todos.
Processamento: o banco devolve a compra e as partes, três documentos por vez, e contato/documento_em_pdf.py escreve cada PDF na hora. Nada fica guardado, e por isso o PDF é sempre
o texto de agora. "Todos" leva só o que já foi enviado ou aprovado, porque o rascunho não vai para o processo oficial. O rascunho se baixa na página dele.
Saída: o PDF, ou um .zip com os PDFs numerados na ordem do processo. O documento que ainda não existe leva a pessoa à página dele, que diz o que falta. O mapa que ainda não existe, e "todos" sem
nenhum pronto, são recusados com uma frase. Com na_tela=1, que é o clique no botão, a resposta é a frase do que falta e o caminho, em JSON, e a página aberta mostra os dois no lugar de
"PDF baixado." (contato/tela_estatica/interface.js).
"""
from __future__ import annotations

import base64
import html
import io
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from contato import documento_em_pdf as papel
from contato import estudo_dispensado, falta_no_pedido, forma_da_compra, tela_do_documento, tela_dos_precos
from contato import etapas_da_compra as etapas
from contato import obra
from contato import tela_da_compra as tc
from contato import tela_visual as visual

TODOS = "todos"
SEM_MAPA = "O mapa de preços desta compra ainda não existe. Ele começa na etapa da pesquisa de preços."
SEM_NENHUM = "Esta compra ainda não tem documento pronto para baixar."


def prefeitura_no_papel(cascata: dict) -> str:
    nome = cascata.get("prefeitura", {}).get("nome") or "Contagem"
    return f'Prefeitura Municipal de {re.sub(r"^(prefeitura (municipal )?(de|do|da) )", "", nome, flags=re.IGNORECASE)}'


def falta_no_papel_do_pedido(compra: dict) -> list[str]:
    """O que ainda segura o PDF do pedido, com os nomes da página dele. Vazio quando ele sai. A compra que serve de modelo não conta (Ramon, 02/01/2027)."""
    seguram = [dito for _, dito in papel.o_que_segura(compra, "pedido", tela_do_documento._do_pedido(compra))]
    vazios = [falta_no_pedido.NOMES[c] for c in falta_no_pedido.falta(compra)] if seguram and papel.ainda_se_preenche(compra, "pedido") else []
    return vazios or seguram


def incompletos(compra: dict) -> list[str]:
    """Os papéis prontos com campo que alguém ainda pode preencher: a página deles diz o que falta, e nenhum sai em PDF assim."""
    faltam = {"pedido": bool(falta_no_papel_do_pedido(compra)),
              "requisicao": bool((compra["documentos"].get("requisicao") or {}).get("faltas")) and papel.ainda_se_preenche(compra, "requisicao")}
    return [t for t in _enviados(compra) if faltam.get(t)]


def prontos(compra: dict) -> list[str]:
    """O que o botão de baixar todos leva agora, na ordem do processo. Na obra vai também a folha do que a engenharia mandou (contato/obra.py)."""
    fora = incompletos(compra)
    return [t for t in _enviados(compra) if t not in fora]


def _barrado(compra: dict, tipo: str) -> bool:
    """Na dispensa por valor com o total acima do limite, só saem em papel o pedido, o mapa dos preços, a folha da obra e o estudo que foi escrito para ela."""
    return bool(compra.get("dispensa_barrada")) and tipo not in ("pedido", "estudo_tecnico", papel.MAPA, obra.FOLHA)


def tem_mapa(compra: dict) -> bool:
    """Os preços são procurados adiantado, e até a etapa deles o mapa não existe para ninguém. A compra que voltou ao estudo com o valor já fechado, e a dispensa parada pelo limite, continuam com o delas."""
    onde = (compra.get("dispensa_barrada") or compra["processo"]).get("etapa") or "pedido"
    return bool(compra["precos"]) and (onde not in estudo_dispensado.ATE_O_ESTUDO or forma_da_compra.valor_fechado(compra))


def _enviados(compra: dict) -> list[str]:
    def vai(tipo: str) -> bool:
        if _barrado(compra, tipo) or tc.pdf_preso("", compra, tipo):
            return False
        if tipo == papel.MAPA:
            return bool(compra["precos"]) and not papel.e_rascunho(compra, tipo)
        if tipo == "estudo_tecnico" and estudo_dispensado.no_lugar_do_estudo(compra):          # a justificativa sai em papel depois de aprovada
            return estudo_dispensado.sem_estudo_novo(compra)
        return tipo == "pedido" or (tipo in compra["documentos"] and not papel.e_rascunho(compra, tipo))
    da_obra = [obra.FOLHA] if compra.get("de_obra") else []
    return ["pedido", *da_obra, *(tipo for tipo in papel.NA_ORDEM if tipo != "pedido" and vai(tipo))]


def _um(fonte: Any, usuario_id: int, compra: dict, cascata: dict, tipo: str) -> bytes | list[str]:
    """O PDF, ou o que falta para ele sair."""
    numero, prefeitura = compra["processo"]["id"], prefeitura_no_papel(cascata)
    try:
        return _o_papel(fonte, usuario_id, compra, cascata, tipo, numero, prefeitura) or []
    except papel.FaltaPreencher as falta:          # a página do documento diz o que falta e quem preenche
        return falta_no_papel_do_pedido(compra) if tipo == "pedido" else falta.campos


def _o_papel(fonte: Any, usuario_id: int, compra: dict, cascata: dict, tipo: str, numero: int, prefeitura: str) -> bytes | None:
    if _barrado(compra, tipo) or tc.pdf_preso("", compra, tipo):
        return None
    if tipo == papel.MAPA:
        pesquisa = fonte.precos(usuario_id, numero) if tem_mapa(compra) else None
        return papel.mapa(compra, tela_dos_precos.tabela_do_processo(cascata, compra, pesquisa), prefeitura=prefeitura) if pesquisa else None
    if tipo == "pedido":
        return papel.pdf({"compra": compra, "partes": tela_do_documento._do_pedido(compra)}, tipo, prefeitura=prefeitura)
    if tipo == obra.FOLHA:          # a compra comum não tem esta folha
        return papel.pdf({"compra": compra, "partes": obra.folha(compra)}, tipo, prefeitura=prefeitura) if compra["de_obra"] else None
    if tipo == "estudo_tecnico" and estudo_dispensado.no_lugar_do_estudo(compra):
        return papel.justificativa(compra, prefeitura=prefeitura) if estudo_dispensado.sem_estudo_novo(compra) else None
    lido = fonte.documento(usuario_id, numero, tipo)
    if lido is None or lido["documento"] is None or lido["documento"]["estado"] != "pronto":
        return None
    return papel.pdf(lido, tipo, prefeitura=prefeitura)


def arquivo(tela: Any, nome: str, tipo: str, dados: bytes) -> dict:
    return tela_dos_precos.para_baixar(tela, nome, tipo, base64.b64encode(dados).decode("ascii"))


def juntos(pdfs: list[tuple[str, bytes]]) -> bytes:
    """[(o nome do papel, o PDF)], num arquivo só e com o número da ordem na frente."""
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_STORED) as z:      # o PDF já vem comprimido
        for n, (nome, dados) in enumerate(pdfs, 1):
            z.writestr(f"{n} {nome}.pdf", dados)
    return saida.getvalue()


def tem_o_que_completar(cascata: dict | None, compra: dict) -> bool:
    """Se o caminho Completar o pedido leva a algum lugar. Com só a verba vazia, e ela com outra pessoa, não leva. Sem campo vazio nenhum, o que falta é avançar na página do pedido."""
    return cascata is None or not falta_no_pedido.falta(compra) or bool(tc.se_preenchem_no_pedido(cascata, compra))


def _nao_saiu(tela: Any, base: str, cascata: dict, compra: dict, tipo: str, falta: list[str], na_tela: bool) -> dict:
    """O que falta e onde se resolve. O clique no botão recebe a frase, e quem abriu o endereço vai para a página."""
    numero = compra["processo"]["id"]
    texto, destino, aviso = "Ver a compra", f"{tc.COMPRA}?processo={numero}", SEM_NENHUM
    if tipo == "pedido":
        texto, destino = ("Completar o pedido", f"/completar?processo={numero}#primeiro-vazio") if tem_o_que_completar(cascata, compra) else ("Ver o pedido", f"/completar?processo={numero}")
    elif tipo == papel.MAPA:
        texto, destino, aviso = "Ver os preços", f"{tc.PRECOS}?processo={numero}", SEM_MAPA
    elif tipo not in (TODOS, obra.FOLHA):
        texto, destino = "Ver o documento", f"{tc.DOCUMENTO}?processo={numero}&tipo={tipo}" + ("#falta-no-papel" if tipo in papel.SO_COMPLETO else "")
        aviso = "O PDF não sai, porque a dispensa por valor passou do limite." if _barrado(compra, tipo) else "O PDF ainda não sai, porque este documento não está pronto."
    if preso := tc.pdf_preso("", compra, tipo):
        texto, destino, aviso = "Ver os preços", html.unescape(preso[1]), f"O PDF ainda não sai. {preso[0]}."
    if falta:
        aviso = f'O PDF ainda não sai. Falta preencher: {", ".join(falta)}.'
    return tela._em_json(409, {"aviso": aviso, "link": [texto, base + destino]}) if na_tela else tela._redireciona(base, destino)


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    numero, tipo = tc.numero_da_compra(consulta), consulta.get("tipo", "")
    with ThreadPoolExecutor(3) as fila:
        espera_a_casa = fila.submit(ler_cascata)
        compra = fonte.compra(usuario_id, numero) if numero is not None else None
        cascata = espera_a_casa.result()
        if metodo != "GET" or compra is None or tipo not in (TODOS, obra.FOLHA, *papel.NA_ORDEM):
            return tc.nao_achou(tela, base, cascata)
        quais = prontos(compra) if tipo == TODOS else [tipo]
        feitos = list(fila.map(lambda t: _um(fonte, usuario_id, compra, cascata, t), quais))
    referencia, na_tela, saiu = compra["processo"]["referencia"].replace("/", "-"), consulta.get("na_tela") == "1", any(isinstance(f, bytes) for f in feitos)
    if not saiu and (na_tela or tipo not in (TODOS, papel.MAPA) or tc.pdf_preso("", compra, tipo)):
        return _nao_saiu(tela, base, cascata, compra, tipo, feitos[0] if tipo != TODOS else [], na_tela)
    if not saiu:          # o que ainda não existe não sai por endereço nenhum
        return tela._resposta(404, visual.pagina_de_erro("Ainda não há o que baixar", SEM_NENHUM if tipo == TODOS else SEM_MAPA, base, cascata))
    if tipo == TODOS:
        return arquivo(tela, f"Documentos - {referencia}.zip", "application/zip", juntos([(papel.nome_no_papel(compra, t), d) for t, d in zip(quais, feitos, strict=True) if isinstance(d, bytes)]))
    rascunho = " (rascunho)" if papel.e_rascunho(compra, tipo) else ""
    return arquivo(tela, f"{papel.nome_no_papel(compra, tipo)} - {referencia}{rascunho}.pdf", "application/pdf", feitos[0])


def bloco_de_baixar(base: str, compra: dict, de: str = "", cascata: dict | None = None) -> str:
    """O pé da lista de documentos da compra: o botão que baixa todos os prontos, e quais são."""
    completa = tem_o_que_completar(cascata, compra)
    onde = lambda t: f"{tc.pagina_do_documento(base, compra, t, de)}{'#falta-no-papel' if t != 'pedido' else '#primeiro-vazio' if completa else ''}"  # noqa: E731
    fora = [f'<a href="{onde(t)}">{tc._e(etapas.nome_do_documento(compra, t))}</a>' for t in incompletos(compra)]
    falta = f'<p>Ainda não {"saem" if len(fora) > 1 else "sai"} em PDF, porque falta preencher: {" e ".join(fora)}.</p>' if fora else ""
    if tc.pdf_preso(base, compra, "estudo_tecnico"):
        falta += f'<p>A justificativa ainda não sai em PDF. {tc.botao_de_baixar(base, compra, "estudo_tecnico", pequeno=True)}</p>'
    vao = ["Mapa de preços" if t == papel.MAPA else "Folha dos papéis da engenharia" if t == obra.FOLHA else "Justificativa da compra sem estudo novo" if papel.nome_no_papel(compra, t) == papel.JUSTIFICATIVA else etapas.nome_do_documento(compra, t) for t in prontos(compra)]
    if not vao:
        return f'<div class="baixar-todos">{falta}{tc.completar_o_pedido(base, compra) if completa and "pedido" in incompletos(compra) else ""}</div>'
    quais = f'{", ".join(vao[:-1])} e {vao[-1]}' if len(vao) > 1 else vao[0]
    dito = f'{"Vão" if len(vao) > 1 else "Vai"} em PDF, para pôr no SEI: {quais}. O que ainda não foi enviado fica de fora.'
    return f'<div class="baixar-todos"><p>{tc._e(dito)}</p>{falta}{tc.botao_de_baixar(base, compra, TODOS, "Baixar todos os prontos", "Documentos baixados.")}</div>'
