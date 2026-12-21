"""A leitura de antemão das compras de outros órgãos, na rodada da noite (Decisão 66, a metade da noite, 21/12/2026).

Critério do Ramon, literal: (21/12/2026, 09:47:10) "Servidor não pode esperar 90 segundos, muito menos 30 minutos, para conseguir uma
resposta do nosso sistema, em hipótese alguma." e (21/12/2026, 18:41:47) "3, espera de 30 minutos: dependendo do pedido do servidor,
3 segundos é até aceitável. 1 é o máximo ideal".

Para que serve: a tela de compras parecidas mostra até 15 compras de outros órgãos, e o edital de cada uma só existe no portal federal
(PNCP). Baixar na hora fazia o servidor esperar, e uma recusa do portal parava todo mundo por 30 minutos. Aqui o robô da noite lê antes o
edital das compras que podem aparecer na tela, para o texto sair do banco em 0 s.
O que consome: o banco do piloto, pela função carga-mapa-compras-banco (as operações leitura_de_antemao.* de
contato/fila_da_leitura_de_antemao.py, e texto_de_fora.quais_tem e texto_de_fora.gravar_da_noite, que o PR 234 cria), o banco da
captação, pela função contato-venda-banco (compras_parecidas.buscar, contato/compra_parecida_na_captacao.py), e o portal federal (a lista
de arquivos de cada compra e os arquivos).
Quem usa: contato/leitor_da_noite.py, na etapa 4, depois das compras de Contagem, da fila e da leitura de imagem de Contagem.
Como se prova: tests/test_leitura_de_antemao.py (banco de teste, portal e captação de mentira) e scripts/prova_da_leitura_de_antemao.py
(no Mac, com compras de outros órgãos de verdade e o portal de verdade, até 25 pedidos).

Entrada: a função do banco do piloto, a função que busca na captação, o tempo da etapa e a configuração ([leitura_de_antemao] de
instancias/compras.toml: primeiras = 3, total = 15, o tempo por noite e a hora-limite).
O que acontece:
1- A busca (nenhum pedido ao portal): pede ao banco do piloto os textos de objeto ainda sem busca, nesta ordem: os pedidos do dia dos
   servidores (quando a tabela pedido_sem_compra_parecida existe), as compras de Contagem e as linhas do plano anual. Para cada um
   pergunta à captação as compras parecidas, com `total` dividido pelos três grupos da tela (5 de Minas, 5 do resto do país e 5
   federais), e manda a lista ao banco do piloto, que numera o lugar de cada compra e põe na fila as que têm arquivo no portal.
2- A leitura: pede ao banco as próximas compras da fila, nesta ordem de faixa: as de pedido do dia, as de lugar 1 a `primeiras` (3), as
   de lugar até `total` (15) e, por último, as que já têm texto mandado pelo navegador de um servidor (a noite grava por cima, porque
   aquele texto não é confiável). Para cada compra: 1 pedido da lista de arquivos e 1 por arquivo de edital, termo de referência, estudo
   técnico ou projeto básico, até `arquivos_por_compra` (4). O texto sai pela pdfminer, a mesma do leitor das compras de Contagem, passa
   pela medida de qualidade (contato/qualidade_do_texto.py) e vai ao banco por texto_de_fora.gravar_da_noite, um pedido por arquivo.
   O resultado de cada compra fica anotado na fila (lida, sem_arquivo, so_imagem, sem_texto ou falhou), com os segundos gastos.
3- O PDF escaneado não é lido: nenhum serviço pago é chamado e o OCR local não roda aqui. A compra fica com a situação so_imagem e as
   páginas contadas, que são a medida do custo de uma leitura por OCR. Ele não entra na fila de imagem de Contagem
   (leitura_de_imagem_do_documento), porque aquela fila aponta para a tabela dos documentos de Contagem e é lida por ordem de chegada:
   o que viesse de fora atrasaria o que é de Contagem.
4- Robô honesto, como o leitor das compras de Contagem: User-Agent carga-mapa/1.0, um pedido por vez, 3 s depois da resposta anterior,
   conferência do certificado ligada, e parada no primeiro HTTP 401, 403, 429, 451 ou 5xx e na primeira página de verificação. A parada
   vale só para esta rodada: nada é gravado para a tela ler, o servidor nunca vê a pausa, e a noite seguinte retoma da fila.
5- Sem as operações deste pacote no banco, a etapa sai com "nao_ligada". Sem as do texto de fora (PR 234), ela faz só a busca e sai com
   "sem_onde_gravar", sem nenhum pedido ao portal. Sem a busca na captação, lê o que já está na fila.
Saída: {"situacao", "busca": {...}, "leitura": {...}, "recusa": bool, "segundos"}.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
import urllib.error
from collections.abc import Callable, Mapping
from typing import Any

from contato import documentos_da_compra_leitor as leitor
from contato import nuvem
from contato import qualidade_do_texto as qualidade
from contato import referencia_ao_plano as regra
from contato.compras_leitor import FUSO_DE_BRASILIA, LeitorFalhou, Prazo
from contato.fontes.pncp_assinatura import URL_COMPRA, url_arquivo

CHAVE_LIGADA = "LEITURA_DE_ANTEMAO_LIGADA"
SECAO = "leitura_de_antemao"   # a seção de instancias/compras.toml
PADRAO: dict[str, Any] = {
    "primeiras": 3,                # as primeiras da lista de cada objeto, lidas antes das outras
    "total": 15,                   # as que a tela mostra: 5 de Minas, 5 do resto do país e 5 federais
    "tempo_por_noite_s": 14400,    # 4 horas, o teto da etapa numa noite
    "termina_ate": "04:40",        # hora de Brasília: a etapa nunca passa daqui, para a rodada acabar antes das 05:00
    "refaz_a_busca_dias": 30,      # a captação recebe compra nova todo dia: a lista de cada objeto é pedida de novo depois disso
    "arquivos_por_compra": 4,
    "tempo_da_busca_s": 1800,      # o teto da busca na captação numa noite (nenhum pedido ao portal)
}
LIMITES = {"primeiras": (1, 60), "total": (3, 60), "tempo_por_noite_s": (300, 16200), "refaz_a_busca_dias": (1, 3650),
           "arquivos_por_compra": (1, 20), "tempo_da_busca_s": (60, 7200)}
GRUPOS_DA_TELA = 3
OP_OBJETOS = "leitura_de_antemao.objetos_a_buscar"
OP_GUARDAR = "leitura_de_antemao.guardar_busca"
OP_PROXIMAS = "leitura_de_antemao.proximas"
OP_ANOTAR = "leitura_de_antemao.anotar"
OP_NAVEGADOR = "leitura_de_antemao.com_texto_do_navegador"
OP_QUAIS_TEM = "texto_de_fora.quais_tem"            # as duas do contrato do texto de fora (PR 234, contato/texto_de_fora.py)
OP_GRAVAR_TEXTO = "texto_de_fora.gravar_da_noite"
OP_DA_CAPTACAO = "compras_parecidas.buscar"
METODO = leitor.METODO                              # pdfminer
ORDEM_DOS_TIPOS = (2, 4, 31, 7, 30, 6, 32)          # edital, termo de referência, estudo técnico e projeto básico (os números do portal)
TIPOS_DE_RESERVA = leitor.TIPOS_DE_RESERVA          # aviso e ato de contratação direta, quando não há nenhum dos de cima
CHAVE = re.compile(r"(\d{14})-1-(\d{6})/(\d{4})")
MAXIMO_DO_TEXTO = 1_500_000      # o mesmo teto do texto das compras de Contagem, para o pedido caber na função do banco
MINIMO_DO_TEXTO = 200            # o piso do contrato do texto de fora
MAXIMO_DE_PAGINAS = 5000
MAXIMO_DO_SEQUENCIAL = 9999
CONTROLE = re.compile(r"[\x00-\x08\x0b\x0d-\x1f\x7f]")   # fica \t, \n e \f (a quebra de página)
LOTE_DE_OBJETOS = 100
LOTE_DE_COMPRAS = 50
MAXIMO_DO_LOTE = 500
MARGEM_DA_BUSCA_S = 30.0         # uma busca na captação (até 9 s) e a gravação da lista
FALHAS_SEGUIDAS_PARA_PARAR = 5   # o banco ou a captação fora do ar falham em todas: parar poupa o tempo
MAXIMO_DO_MOTIVO = 300
FALTA_DA_FILA = ("as operacoes leitura_de_antemao.* e a migracao da fila ainda nao estao na funcao do banco do piloto: a etapa roda "
                 "quando a publicacao deste pacote chegar la")
FALTA_DO_TEXTO = ("as operacoes texto_de_fora.quais_tem e texto_de_fora.gravar_da_noite (PR 234, a metade da tela) ainda nao estao na "
                  "funcao do banco do piloto: a busca foi feita e nenhum pedido foi ao portal")
FALTA_DA_CAPTACAO = "a busca de compra parecida nao respondeu na funcao do banco da captacao"

Pedir = Callable[[str, dict], Any]
Parecidas = Callable[[str, int], list]   # (objeto, compras por grupo) -> as compras que a captação devolveu, na ordem da tela


class ConfiguracaoInvalida(ValueError):
    """A seção [leitura_de_antemao] de instancias/compras.toml tem um valor fora da faixa."""


class OperacaoAusente(RuntimeError):
    """A função do banco não tem a operação pedida (o pacote que a cria ainda não foi publicado)."""


class BuscaIndisponivel(RuntimeError):
    """A função do banco da captação não tem a busca de compra parecida, ou o robô não pode chamá-la."""


class ObjetoRecusado(ValueError):
    """A captação recusou este objeto (sem palavra útil, ou comum demais para a consulta terminar no tempo dela)."""


# ---------- a configuração ----------

def ligada(ambiente: Mapping[str, str]) -> bool:
    return ambiente.get(CHAVE_LIGADA) == "1"


def configuracao(secao: Mapping[str, Any] | None) -> dict[str, Any]:
    """Os números da seção [leitura_de_antemao], com o padrão no que faltar. Valor fora da faixa para a rodada antes de qualquer pedido."""
    secao = secao or {}
    if not isinstance(secao, Mapping) or set(secao) - set(PADRAO):
        raise ConfiguracaoInvalida(f"[{SECAO}] aceita so {sorted(PADRAO)}")
    cfg = {**PADRAO, **secao}
    for nome, (minimo, maximo) in LIMITES.items():
        valor = cfg[nome]
        if isinstance(valor, bool) or not isinstance(valor, int) or not minimo <= valor <= maximo:
            raise ConfiguracaoInvalida(f"[{SECAO}].{nome} tem de ser um inteiro de {minimo} a {maximo}")
    if cfg["primeiras"] > cfg["total"]:
        raise ConfiguracaoInvalida(f"[{SECAO}].primeiras nao pode passar de total")
    if not isinstance(cfg["termina_ate"], str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", cfg["termina_ate"]):
        raise ConfiguracaoInvalida(f"[{SECAO}].termina_ate tem de ser uma hora de Brasilia no formato HH:MM")
    return cfg


def segundos_ate(hora: str, agora: dt.datetime | None = None) -> float:
    """Os segundos de agora até a próxima vez que o relógio de Brasília marca `hora` (HH:MM)."""
    agora = (agora or dt.datetime.now(FUSO_DE_BRASILIA)).astimezone(FUSO_DE_BRASILIA)
    alvo = agora.replace(hour=int(hora[:2]), minute=int(hora[3:]), second=0, microsecond=0)
    if alvo <= agora:
        alvo += dt.timedelta(days=1)
    return (alvo - agora).total_seconds()


# ---------- as duas funções de fora ----------

def operacao_ausente(erro: object) -> bool:
    """A resposta da função do banco para a operação que ela não tem (contato/lambdas/__init__.py, operacao)."""
    texto = str(erro)
    return "EventoInvalido: operacao" in texto and "fora de [" in texto


def _pedir(pedir: Pedir, op: str, argumentos: dict) -> Any:
    try:
        return pedir(op, argumentos)
    except LeitorFalhou as erro:
        if operacao_ausente(erro):
            raise OperacaoAusente(op) from None
        raise


def buscar_na_captacao(funcao: str, api: Any = None) -> Parecidas:
    """A busca de compra parecida do banco da captação (operação compras_parecidas.buscar, só leitura)."""
    def parecidas(objeto: str, por_grupo: int) -> list:
        try:
            resposta = nuvem.invocar(funcao, {"op": OP_DA_CAPTACAO, "objeto": objeto, "limite": por_grupo}, api=api)
        except nuvem.NuvemErro as erro:
            raise BuscaIndisponivel(str(erro)[:MAXIMO_DO_MOTIVO]) from None
        if isinstance(resposta, Mapping) and resposta.get("ok"):
            compras = (resposta.get("resultado") or {}).get("compras")
            if not isinstance(compras, list):
                raise RuntimeError("a captacao respondeu sem a lista de compras")
            return compras
        erro = str(resposta.get("erro") if isinstance(resposta, Mapping) else resposta)
        if operacao_ausente(erro):
            raise BuscaIndisponivel(f"a funcao {funcao} ainda nao tem a operacao {OP_DA_CAPTACAO}")
        if erro.startswith("EventoInvalido"):
            raise ObjetoRecusado(erro[:MAXIMO_DO_MOTIVO])
        raise RuntimeError(f"a captacao recusou a busca: {erro[:200]}")
    return parecidas


def _para_o_banco(compra: Any) -> dict[str, Any]:
    """De uma compra da captação, o que o banco do piloto precisa: o CNPJ do órgão e a chave para baixar (nula sem arquivo no portal)."""
    compra = compra if isinstance(compra, Mapping) else {}
    alvo = ((compra.get("baixar") or {}).get("compra") or {}) if isinstance(compra.get("baixar"), Mapping) else {}
    chave = alvo.get("chave") if isinstance(alvo, Mapping) else None
    cnpj = compra.get("cnpj_orgao")
    return {"chave_compra": chave if isinstance(chave, str) and chave else None,
            "cnpj_orgao": cnpj if isinstance(cnpj, str) and re.fullmatch(r"\d{14}", cnpj) else None}


# ---------- 1: a busca das parecidas ----------

def buscar_as_parecidas(pedir: Pedir, parecidas: Parecidas | None, prazo: Prazo, cfg: Mapping[str, Any]) -> dict[str, Any]:
    r: dict[str, Any] = {"parou_por": None, "fila_de_pedidos": None, "objetos_no_inicio": None, "objetos": 0, "por_origem": {},
                         "por_situacao": {}, "compras_novas": 0, "compras_para_ler": 0, "pedidos_marcados": 0}
    por_grupo = -(-cfg["total"] // GRUPOS_DA_TELA)
    vistos: set[str] = set()
    seguidas = 0
    while r["parou_por"] is None:
        lote = _pedir(pedir, OP_OBJETOS, {"limite": LOTE_DE_OBJETOS, "refazer_dias": cfg["refaz_a_busca_dias"]})
        if r["objetos_no_inicio"] is None:
            r["objetos_no_inicio"], r["fila_de_pedidos"] = lote["total"], lote["fila_de_pedidos"]
        novos = [o for o in lote["objetos"] if o["chave"] not in vistos]
        if not novos:
            r["parou_por"] = "sem_objeto"
            break
        if parecidas is None:
            r["parou_por"], r["falta"] = "sem_captacao", "a configuracao nao tem [captacao].funcao_do_banco"
            break
        for o in novos:
            if not prazo.cabe(MARGEM_DA_BUSCA_S):
                r["parou_por"] = "tempo"
                break
            vistos.add(o["chave"])
            compras: list = []
            motivo = None
            try:
                compras = parecidas(o["objeto"], por_grupo)
                situacao = "buscado" if compras else "sem_parecida"
                seguidas = 0
            except BuscaIndisponivel as erro:
                r["parou_por"], r["falta"] = "sem_captacao", f"{FALTA_DA_CAPTACAO} ({str(erro)[:200]})"
                break
            except ObjetoRecusado as erro:
                situacao, motivo = "objeto_invalido", str(erro)
            except Exception as erro:  # noqa: BLE001 - uma busca que falha é anotada e volta na noite seguinte
                situacao, motivo = "falhou", f"{type(erro).__name__}: {str(erro)[:200]}"
                seguidas += 1
            g = _pedir(pedir, OP_GUARDAR, {"chave": o["chave"], "objeto": o["objeto"], "origem": o["origem"], "situacao": situacao,
                                           "motivo": motivo, "compras": [_para_o_banco(c) for c in compras]})
            r["objetos"] += 1
            r["por_origem"][o["origem"]] = r["por_origem"].get(o["origem"], 0) + 1
            r["por_situacao"][g["situacao"]] = r["por_situacao"].get(g["situacao"], 0) + 1
            r["compras_novas"] += g["novas"]
            r["compras_para_ler"] += g["para_ler"]
            r["pedidos_marcados"] += g["pedidos_marcados"]
            if seguidas >= FALHAS_SEGUIDAS_PARA_PARAR:
                r["parou_por"] = "falhas_seguidas"
                break
    return r


# ---------- 2: a leitura no portal ----------

def escolher_arquivos(lista: Any, maximo: int) -> list[dict]:
    """Os arquivos ativos a baixar: o primeiro de cada tipo na ordem edital, termo de referência, estudo técnico e projeto básico, depois
    o segundo de cada, até `maximo`. Sem nenhum desses, os de contratação direta."""
    if not isinstance(lista, list):
        return []
    ativos = sorted((a for a in lista if isinstance(a, dict) and a.get("statusAtivo", True) is not False
                     and isinstance(a.get("sequencialDocumento"), int) and not isinstance(a.get("sequencialDocumento"), bool)
                     and 1 <= a["sequencialDocumento"] <= MAXIMO_DO_SEQUENCIAL), key=lambda a: a["sequencialDocumento"])
    for tipos in (ORDEM_DOS_TIPOS, TIPOS_DE_RESERVA):
        por_tipo = {t: [a for a in ativos if a.get("tipoDocumentoId") == t] for t in tipos}
        escolhidos = [por_tipo[t][volta] for volta in range(max((len(v) for v in por_tipo.values()), default=0))
                      for t in tipos if volta < len(por_tipo[t])]
        if escolhidos:
            return escolhidos[:maximo]
    return []


def texto_do_arquivo_de_fora(corpo: bytes) -> tuple[str, str, int | None, str | None]:
    """(o que o arquivo é, o texto, as páginas, o motivo). O que é: "texto", "imagem" (só um OCR leria) ou "sem_leitor"."""
    try:
        lido = regra.texto_do_arquivo(corpo)
    except regra.ArquivoIlegivel as erro:
        return "sem_leitor", "", None, str(erro)[:200]
    paginas = max(1, min(MAXIMO_DE_PAGINAS, lido.texto.count("\f"))) if lido.texto else None
    if lido.situacao == regra.ESCANEADO:
        return "imagem", "", paginas, "escaneado"
    if lido.situacao is not None:
        return "sem_leitor", "", None, lido.situacao
    texto = CONTROLE.sub("", lido.texto)[:MAXIMO_DO_TEXTO]
    nota = qualidade.nota(texto)
    if not nota.bom:   # fonte quebrada ou texto ilegível: a pdfminer não lê, só um OCR leria
        return "imagem", "", paginas, nota.motivo
    if len(texto) < MINIMO_DO_TEXTO:
        return "sem_leitor", "", paginas, f"texto com menos de {MINIMO_DO_TEXTO} caracteres"
    return "texto", texto, max(1, min(MAXIMO_DE_PAGINAS, texto.count("\f"))), None


def _texto_curto(valor: Any, maximo: int) -> str | None:
    texto = " ".join(str(valor).split())[:maximo] if valor is not None else ""
    return texto or None


def ler_compra(chave: str, ja_lidos: set[int], pedir: Pedir, buscar: leitor.Buscar, ritmo: leitor.Ritmo, prazo: Prazo,
               cfg: Mapping[str, Any], r: dict, relogio: Callable[[], float]) -> dict[str, Any] | None:
    """Lê uma compra de outro órgão e devolve a anotação dela. Devolve None quando o prazo acabou no meio: a compra continua na fila, e a
    noite seguinte baixa só os arquivos que faltam. A recusa do portal sobe como FonteRecusou."""
    achou = CHAVE.fullmatch(chave)
    if not achou:
        return {"situacao": "sem_arquivo", "motivo": "chave fora do formato do portal"}
    cnpj, sequencial, ano = achou.group(1), int(achou.group(2)), int(achou.group(3))
    inicio = relogio()
    a: dict[str, Any] = {"pedidos_ao_portal": 0, "arquivos_na_lista": 0, "arquivos_escolhidos": 0, "arquivos_com_texto": 0,
                         "arquivos_de_imagem": 0, "paginas_de_imagem": 0, "bytes_baixados": 0}

    def fecha(situacao: str, motivo: str | None = None) -> dict[str, Any]:
        return {"situacao": situacao, "motivo": motivo, **a, "segundos": round(relogio() - inicio, 1)}

    def um_pedido(url: str, maximo: int) -> tuple[int, bytes, bool, str | None]:
        ritmo.esperar()
        a["pedidos_ao_portal"] += 1
        r["pedidos"] += 1
        try:
            codigo, corpo, grande = buscar(url, maximo)
        except (urllib.error.URLError, TimeoutError, OSError) as erro:
            ritmo.respondeu()
            return 0, b"", False, leitor.motivo_sem_resposta(erro)
        ritmo.respondeu()
        return codigo, corpo, grande, None

    codigo, corpo, _, sem_resposta = um_pedido(URL_COMPRA.format(cnpj=cnpj, ano=ano, seq=sequencial) + "/arquivos", leitor.MAXIMO_DA_LISTA_BYTES)
    if sem_resposta:
        return fecha("falhou", sem_resposta)
    leitor._conferir("a lista de arquivos", codigo, corpo)
    if codigo == leitor.HTTP_SEM_CONTEUDO:
        return fecha("sem_arquivo", "a compra nao tem arquivo publicado")
    if codigo != 200:
        return fecha("sem_arquivo", f"a lista de arquivos respondeu HTTP {codigo}")
    try:
        lista = json.loads(corpo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return fecha("falhou", "a lista de arquivos nao e um JSON")
    escolhidos = escolher_arquivos(lista, cfg["arquivos_por_compra"])
    a["arquivos_na_lista"], a["arquivos_escolhidos"] = (len(lista) if isinstance(lista, list) else 0), len(escolhidos)
    if not escolhidos:
        return fecha("sem_arquivo", "a lista nao tem edital, termo de referencia, estudo tecnico nem projeto basico")
    motivos: list[str] = []
    sem_rede = 0
    for arquivo in escolhidos:
        numero = arquivo["sequencialDocumento"]
        if numero in ja_lidos:   # gravado numa noite que parou no meio desta compra
            a["arquivos_com_texto"] += 1
            continue
        if not prazo.cabe(leitor.MARGEM_DO_ARQUIVO_S):
            return None
        codigo, corpo, grande, sem_resposta = um_pedido(url_arquivo(cnpj, ano, sequencial, numero), leitor.MAXIMO_DO_ARQUIVO_BYTES)
        if sem_resposta:
            sem_rede += 1
            motivos.append(f"arquivo {numero}: {sem_resposta}")
            continue
        leitor._conferir("um arquivo da compra", codigo, corpo)
        if codigo != 200:
            motivos.append(f"arquivo {numero}: HTTP {codigo}")
            continue
        if grande:
            motivos.append(f"arquivo {numero}: passa de {leitor.MAXIMO_DO_ARQUIVO_BYTES // (1024 * 1024)} MiB")
            continue
        r["arquivos_baixados"] += 1
        r["bytes_baixados"] += len(corpo)
        a["bytes_baixados"] += len(corpo)
        o_que_e, texto, paginas, motivo = texto_do_arquivo_de_fora(corpo)
        if o_que_e == "imagem":
            a["arquivos_de_imagem"] += 1
            a["paginas_de_imagem"] += paginas or 0
            r["arquivos_de_imagem"] += 1
            r["paginas_de_imagem"] += paginas or 0
            motivos.append(f"arquivo {numero}: {motivo}")
            continue
        if o_que_e != "texto":
            motivos.append(f"arquivo {numero}: {motivo}")
            continue
        try:
            g = _pedir(pedir, OP_GRAVAR_TEXTO, {
                "chave_compra": chave, "sequencial_documento": numero, "tipo_documento_id": arquivo.get("tipoDocumentoId")
                if isinstance(arquivo.get("tipoDocumentoId"), int) and not isinstance(arquivo.get("tipoDocumentoId"), bool) else None,
                "tipo_documento_nome": _texto_curto(arquivo.get("tipoDocumentoNome"), 200), "titulo": _texto_curto(arquivo.get("titulo"), 500),
                "texto": texto, "paginas": paginas, "bytes_do_arquivo": len(corpo), "metodo": METODO})
        except LeitorFalhou as erro:   # o banco recusou este texto: os outros arquivos da compra seguem
            motivos.append(f"arquivo {numero}: o banco nao gravou ({str(erro)[-120:]})")
            continue
        if g.get("gravou"):
            a["arquivos_com_texto"] += 1
            r["textos_gravados"] += 1
        elif g.get("motivo") == "igual":
            a["arquivos_com_texto"] += 1
            r["textos_iguais"] += 1
        else:
            motivos.append(f"arquivo {numero}: o banco nao gravou ({g.get('motivo')})")
    motivo = "; ".join(motivos)[:MAXIMO_DO_MOTIVO] or None
    if a["arquivos_com_texto"]:
        return fecha("lida", motivo)
    if a["arquivos_de_imagem"]:
        return fecha("so_imagem", motivo)
    return fecha("falhou" if sem_rede else "sem_texto", motivo)


def ler(pedir: Pedir, prazo: Prazo, cfg: Mapping[str, Any], *, buscar: leitor.Buscar | None = None,
        dormir: Callable[[float], None] = time.sleep, relogio: Callable[[], float] = time.monotonic, trava: Any = None) -> dict[str, Any]:
    """Lê as compras da fila, na ordem das faixas, até acabar a fila ou o prazo. Só a recusa do portal para tudo."""
    buscar = buscar or leitor.buscar_do_portal
    ritmo = leitor.Ritmo(dormir, relogio)
    r: dict[str, Any] = {"parou_por": None, "a_ler_no_inicio": None, "compras_tentadas": 0, "por_situacao": {}, "por_faixa": {},
                         "pedidos": 0, "arquivos_baixados": 0, "bytes_baixados": 0, "textos_gravados": 0, "textos_iguais": 0,
                         "arquivos_de_imagem": 0, "paginas_de_imagem": 0, "ja_com_texto_do_navegador": 0, "falhas": 0,
                         "compras_com_falha": [], "segundos_por_compra": None}
    vistas: set[str] = set()
    seguidas = 0
    gastos = 0.0
    while r["parou_por"] is None:
        lote = _pedir(pedir, OP_PROXIMAS, {"primeiras": cfg["primeiras"], "total": cfg["total"],
                                          "limite": min(MAXIMO_DO_LOTE, LOTE_DE_COMPRAS + len(vistas))})
        if r["a_ler_no_inicio"] is None:
            r["a_ler_no_inicio"] = lote["a_ler"]
        novas = [c for c in lote["compras"] if c["chave_compra"] not in vistas][:LOTE_DE_COMPRAS]
        if not novas:
            r["parou_por"] = "fila_vazia"
            break
        try:
            tem = _pedir(pedir, OP_QUAIS_TEM, {"chaves": [c["chave_compra"] for c in novas]})["tem"]
        except OperacaoAusente:
            r["parou_por"], r["falta"] = "sem_onde_gravar", FALTA_DO_TEXTO
            break
        # o texto que o navegador de um servidor já mandou serve à tela hoje: a compra vai para o fim da fila, e a noite grava por cima depois
        do_navegador = [c["chave_compra"] for c in novas if c["faixa"] != 3 and (tem.get(c["chave_compra"]) or {}).get("origem") == "navegador"]
        if do_navegador:
            _pedir(pedir, OP_NAVEGADOR, {"chaves": do_navegador})
            r["ja_com_texto_do_navegador"] += len(do_navegador)
        for compra in novas:
            chave = compra["chave_compra"]
            if chave in do_navegador:
                continue
            if not prazo.cabe(leitor.MARGEM_DA_COMPRA_S):
                r["parou_por"] = "tempo"
                break
            if trava is not None and not trava.renovar_se_preciso():
                r["parou_por"] = "trava"
                break
            vistas.add(chave)
            guardado = tem.get(chave) or {}
            ja_lidos = {n for n in guardado.get("sequenciais") or [] if isinstance(n, int)} if guardado.get("origem") == "noite" else set()
            try:
                anotacao = ler_compra(chave, ja_lidos, pedir, buscar, ritmo, prazo, cfg, r, relogio)
            except leitor.FonteRecusou as erro:
                r["parou_por"], r["recusa"] = "recusa", str(erro)[:MAXIMO_DO_MOTIVO]
                break
            except OperacaoAusente:
                r["parou_por"], r["falta"] = "sem_onde_gravar", FALTA_DO_TEXTO
                break
            except Exception as erro:  # noqa: BLE001 - uma compra que falha não para a fila: anota e segue na próxima
                anotacao = {"situacao": "falhou", "motivo": f"{type(erro).__name__}: {str(erro)[:200]}"}
            if anotacao is None:
                r["parou_por"] = "tempo"
                break
            r["compras_tentadas"] += 1
            gastos += anotacao.get("segundos") or 0.0
            r["por_situacao"][anotacao["situacao"]] = r["por_situacao"].get(anotacao["situacao"], 0) + 1
            nome = ("de_pedido", "primeiras", "restantes", "com_texto_do_navegador")[compra["faixa"]]
            r["por_faixa"][nome] = r["por_faixa"].get(nome, 0) + 1
            try:
                _pedir(pedir, OP_ANOTAR, {"chave_compra": chave, **{k: v for k, v in anotacao.items() if v is not None}})
                falhou = anotacao["situacao"] == "falhou"
            except OperacaoAusente:
                raise
            except Exception as erro:  # noqa: BLE001 - a anotação que falha deixa a compra na fila: a noite seguinte tenta de novo
                falhou = True
                anotacao = {"situacao": "falhou", "motivo": f"a anotacao falhou ({type(erro).__name__}: {str(erro)[:120]})"}
            if falhou:
                r["falhas"] += 1
                r["compras_com_falha"].append({"chave_compra": chave, "erro": str(anotacao.get("motivo"))[:200]})
                seguidas += 1
                if seguidas >= FALHAS_SEGUIDAS_PARA_PARAR:
                    r["parou_por"] = "falhas_seguidas"
                    break
            else:
                seguidas = 0
    if r["compras_tentadas"]:
        r["segundos_por_compra"] = round(gastos / r["compras_tentadas"], 1)
    return r


# ---------- a etapa ----------

def rodar(pedir: Pedir, tempo_s: float, *, parecidas: Parecidas | None, cfg: Mapping[str, Any], buscar: leitor.Buscar | None = None,
          dormir: Callable[[float], None] = time.sleep, relogio: Callable[[], float] = time.monotonic, trava: Any = None) -> dict[str, Any]:
    """A etapa 4 da noite: a busca das parecidas e a leitura, dentro de `tempo_s`. A falha da busca não impede a leitura do que já está na
    fila. A trava "leitor" do banco (uma rodada por vez no portal) só é pega na leitura, porque a busca não faz pedido ao portal."""
    inicio = relogio()
    r: dict[str, Any] = {"situacao": "rodou", "tempo_s": round(tempo_s, 1), "busca": None, "leitura": None, "recusa": False}

    def nao_ligada() -> dict[str, Any]:
        return {"situacao": "nao_ligada", "falta": FALTA_DA_FILA, "busca": r["busca"], "leitura": None, "recusa": False,
                "segundos": round(relogio() - inicio, 1)}

    try:
        r["busca"] = buscar_as_parecidas(pedir, parecidas, Prazo(min(tempo_s, cfg["tempo_da_busca_s"]), relogio), cfg)
    except OperacaoAusente:
        return nao_ligada()
    except Exception as erro:  # noqa: BLE001 - a busca caiu inteira: a leitura do que já está na fila segue
        r["busca"] = {"parou_por": "erro", "erro": f"{type(erro).__name__}: {str(erro)[:200]}"}
    if trava is not None and not trava.pegar():
        r["leitura"] = {"parou_por": "trava"}
    else:
        try:
            r["leitura"] = ler(pedir, Prazo(max(0.0, tempo_s - (relogio() - inicio)), relogio), cfg, buscar=buscar, dormir=dormir,
                               relogio=relogio, trava=trava)
        except OperacaoAusente:
            return nao_ligada()
        except Exception as erro:  # noqa: BLE001
            r["leitura"] = {"parou_por": "erro", "erro": f"{type(erro).__name__}: {str(erro)[:200]}"}
        finally:
            if trava is not None:
                try:
                    trava.soltar()
                except Exception:  # noqa: BLE001 - a trava vence sozinha em 20 minutos
                    pass
    parou = r["leitura"].get("parou_por")
    r["recusa"] = parou == "recusa"
    if parou == "sem_onde_gravar":
        r["situacao"], r["falta"] = "sem_onde_gravar", r["leitura"].get("falta")
    r["segundos"] = round(relogio() - inicio, 1)
    return r


def etapa_da_noite(dados: Mapping[str, Any], *, api: Any = None, buscar: leitor.Buscar | None = None,
                   dormir: Callable[[float], None] = time.sleep, relogio: Callable[[], float] = time.monotonic,
                   agora: Callable[[], dt.datetime] | None = None) -> Callable[[Pedir, Any], dict[str, Any]]:
    """Monta a etapa 4 a partir de instancias/compras.toml, no começo da noite. O que volta recebe a função do banco do piloto e a trava,
    e roda a etapa com o tempo que cabe naquela hora: o menor entre `tempo_por_noite_s` e o que falta até `termina_ate`. A hora-limite é
    a primeira depois de a rodada começar: se as etapas de Contagem passarem dela, a etapa 4 não roda. Configuração errada não derruba
    a noite: a etapa sai com "configuracao_invalida" e as compras de Contagem já foram lidas."""
    agora = agora or (lambda: dt.datetime.now(FUSO_DE_BRASILIA))
    comecou = agora()

    def etapa(pedir: Pedir, trava: Any = None) -> dict[str, Any]:
        try:
            cfg = configuracao(dados.get(SECAO))
        except ConfiguracaoInvalida as erro:
            return {"situacao": "configuracao_invalida", "erro": str(erro), "recusa": False}
        limite = comecou + dt.timedelta(seconds=segundos_ate(cfg["termina_ate"], comecou))
        tempo_s = min(float(cfg["tempo_por_noite_s"]), (limite - agora()).total_seconds())
        if tempo_s <= leitor.MARGEM_DA_COMPRA_S:
            return {"situacao": "nao_rodou", "motivo": f"a noite passou das {cfg['termina_ate']} antes desta etapa", "recusa": False}
        funcao = (dados.get("captacao") or {}).get("funcao_do_banco")
        parecidas = buscar_na_captacao(funcao, api) if isinstance(funcao, str) and funcao else None
        return rodar(pedir, tempo_s, parecidas=parecidas, cfg=cfg, buscar=buscar, dormir=dormir, relogio=relogio, trava=trava)
    return etapa
