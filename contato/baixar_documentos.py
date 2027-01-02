"""Baixar os documentos da compra: um em PDF, ou todos os prontos num arquivo só, para a pessoa pôr no SEI (27/12/2026).

Entrada: GET /documento/baixar?processo=N&tipo=T, com T de um documento, mapa_de_precos ou todos.
Processamento: o banco devolve a compra e as partes, três documentos por vez, e contato/documento_em_pdf.py escreve cada PDF na hora. Nada fica guardado, e por isso o PDF é sempre
o texto de agora. "Todos" leva só o que já foi enviado ou aprovado, porque o rascunho não vai para o processo oficial. O rascunho se baixa na página dele.
Saída: o PDF, ou um .zip com os PDFs numerados na ordem do processo. O documento que ainda não existe leva a pessoa à página dele, que diz o que falta. O mapa que ainda não existe, e "todos" sem
nenhum pronto, são recusados com uma frase.
"""
from __future__ import annotations

import base64
import io
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from contato import documento_em_pdf as papel
from contato import estudo_dispensado, forma_da_compra, tela_do_documento, tela_dos_precos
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


def incompletos(compra: dict) -> list[str]:
    """Os papéis prontos com campo que alguém ainda pode preencher: a página deles diz o que falta, e nenhum sai em PDF assim."""
    faltam = {"pedido": bool(papel.o_que_segura(compra, "pedido", tela_do_documento._do_pedido(compra))),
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
        if _barrado(compra, tipo):
            return False
        if tipo == papel.MAPA:
            return bool(compra["precos"]) and not papel.e_rascunho(compra, tipo)
        if tipo == "estudo_tecnico" and estudo_dispensado.no_lugar_do_estudo(compra):          # a justificativa sai em papel depois de aprovada
            return estudo_dispensado.sem_estudo_novo(compra)
        return tipo == "pedido" or (tipo in compra["documentos"] and not papel.e_rascunho(compra, tipo))
    da_obra = [obra.FOLHA] if compra.get("de_obra") else []
    return ["pedido", *da_obra, *(tipo for tipo in papel.NA_ORDEM if tipo != "pedido" and vai(tipo))]


def _um(fonte: Any, usuario_id: int, compra: dict, cascata: dict, tipo: str) -> bytes | None:
    numero, prefeitura = compra["processo"]["id"], prefeitura_no_papel(cascata)
    try:
        return _o_papel(fonte, usuario_id, compra, cascata, tipo, numero, prefeitura)
    except papel.FaltaPreencher:          # a página do documento diz o que falta e quem preenche
        return None


def _o_papel(fonte: Any, usuario_id: int, compra: dict, cascata: dict, tipo: str, numero: int, prefeitura: str) -> bytes | None:
    if _barrado(compra, tipo):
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
    referencia = compra["processo"]["referencia"].replace("/", "-")
    if tipo in (TODOS, papel.MAPA) and not any(feitos):          # o que ainda não existe não sai por endereço nenhum
        return tela._resposta(404, visual.pagina_de_erro("Ainda não há o que baixar", SEM_NENHUM if tipo == TODOS else SEM_MAPA, base, cascata))
    if tipo == TODOS:
        return arquivo(tela, f"Documentos - {referencia}.zip", "application/zip", juntos([(papel.nome_no_papel(compra, t), d) for t, d in zip(quais, feitos, strict=True) if d]))
    if feitos[0] is None and tipo == obra.FOLHA:
        return tela._redireciona(base, f"{tc.COMPRA}?processo={numero}")
    if feitos[0] is None:
        return tela._redireciona(base, f"{tc.DOCUMENTO}?processo={numero}&tipo={tipo}" + ("#falta-no-papel" if tipo in papel.SO_COMPLETO else ""))
    rascunho = " (rascunho)" if papel.e_rascunho(compra, tipo) else ""
    return arquivo(tela, f"{papel.nome_no_papel(compra, tipo)} - {referencia}{rascunho}.pdf", "application/pdf", feitos[0])


def bloco_de_baixar(base: str, compra: dict, de: str = "") -> str:
    """O pé da lista de documentos da compra: o botão que baixa todos os prontos, e quais são."""
    fora = [f'<a href="{tc.endereco(base, tc.DOCUMENTO, compra["processo"]["id"], tipo=t, de=de)}#falta-no-papel">{tc._e(etapas.nome_do_documento(compra, t))}</a>' for t in incompletos(compra)]
    falta = f'<p>Ainda não {"saem" if len(fora) > 1 else "sai"} em PDF, porque falta preencher: {" e ".join(fora)}.</p>' if fora else ""
    vao = ["Mapa de preços" if t == papel.MAPA else "Folha dos papéis da engenharia" if t == obra.FOLHA else "Justificativa da compra sem estudo novo" if papel.nome_no_papel(compra, t) == papel.JUSTIFICATIVA else etapas.nome_do_documento(compra, t) for t in prontos(compra)]
    if not vao:
        return f'<div class="baixar-todos">{falta}</div>'
    quais = f'{", ".join(vao[:-1])} e {vao[-1]}' if len(vao) > 1 else vao[0]
    dito = f'{"Vão" if len(vao) > 1 else "Vai"} em PDF, para pôr no SEI: {quais}. O que ainda não foi enviado fica de fora.'
    return f'<div class="baixar-todos"><p>{tc._e(dito)}</p>{falta}{tc.botao_de_baixar(base, compra, TODOS, "Baixar todos os prontos", "Documentos baixados.")}</div>'
