"""O leitor dos documentos das compras no portal federal (PNCP), que roda FORA da rede privada (pacote 1 da ligação do plano, 18/12/2026).

Entrada: a lista de CNPJs do cliente e a função que chama o banco do piloto. Quem chama é o leitor único das 00:30
(contato/leitor_da_noite.py), compra por compra. A operação `compras.documentos` da função carga-mapa-compras-leitor saiu em
23/12/2026 (item 0.1.15), e `ler_documentos`, a leitura de um lote inteiro que ela chamava, ficou só com os testes desta leitura.
O que acontece:
0- A lista vazia (HTTP 204, compra sem arquivo publicado) vira sem_arquivo, e a compra só volta quando o portal atualiza a compra.
   A lista que dá erro que não é recusa (404, resposta que não é JSON) é gravada com a situação 'erro' e o motivo, e a compra só volta
   depois de [leitor].espera_da_lista_com_erro_dias (7) de instancias/compras.toml. Não trava as compras seguintes do lote. A lista
   que nem respondeu (rede, nome do host, TLS ou tempo esgotado) é gravada do mesmo jeito, com o motivo "o pedido falhou (tipo:
   razão)", e volta na rodada seguinte, sem a espera (documentos_da_compra.MOTIVO_SEM_RESPOSTA, 19/12/2026).
1- Pergunta ao banco do piloto (documentos_da_compra.pendentes) quais compras ainda precisam de leitura. A compra que já foi lida e
   o portal não atualizou não volta, e o arquivo que já tem situação final nunca é baixado de novo (o portal não troca o conteúdo
   de um sequencial: a troca vira sequencial novo). Por isso a segunda rodada seguida não faz pedido nenhum ao portal.
2- Para cada compra: 1 pedido da lista de arquivos e 1 por arquivo de edital, termo de referência, projeto básico ou estudo técnico
   (sem nenhum desses, vale o aviso ou o ato de contratação direta). Desde 24/12/2026 baixa também o arquivo de qualquer outro tipo cujo
   título diz que ele é o termo, o projeto básico ou o estudo (contato/nome_do_arquivo_da_compra.py), porque há órgão que o publica como
   "Outros Documentos". Cada arquivo vira texto (contato/referencia_ao_plano.py), ganha uma das seis situações e as citações da linha do
   plano. O ZIP que tem mais documentos do que a leitura abre leva o aviso no motivo, e o texto dele vai marcado como cortado. A compra é
   gravada de uma vez, pela função do banco.
3- A leitura retoma entre chamadas: cada chamada faz o que cabe nos 900 s da função, grava a compra inteira que terminou e devolve
   `completo` = false com as compras que faltam. Arquivo maior que 20 MiB vira "grande_demais" sem ser lido (a função tem 256 MB).
Robô honesto: identifica-se com o User-Agent do restante da carga (carga-mapa/1.0, sem e-mail nem contato), espera 3 s depois da
resposta anterior antes de cada pedido, e PARA no primeiro HTTP 401, 403, 429, 451 ou 5xx e na primeira página de verificação
(captcha), sem tentar de novo e deixando a invocação marcada como falha. O item recusado ganha a marca da regra comum (25/12/2026,
carga_mapa/recusa_do_portal.py): na noite seguinte ele é o último, e na segunda recusa ele vai para a lista visível, e a leitura segue. O item é a lista de arquivos da compra, com o nome
da chave dela, ou um arquivo, com a chave, "#" e o número dele. O arquivo recusado duas vezes fica anotado na compra como falha, e os outros arquivos dela são lidos: antes disso o
arquivo 1 recusado escondia o 2 e o 3. Do edital ficam as citações e, desde a migração 0013, o texto (um pedido por arquivo, depois da compra), para a busca da tela.
4- O texto vai ao banco com o método (pdfminer), e o banco só guarda o texto bom (contato/qualidade_do_texto.py, 19/12/2026). O texto
   de fonte quebrada, ilegível ou de arquivo escaneado fica de fora e o arquivo entra na fila da leitura de imagem, que lê pelo OCR
   (contato/leitura_de_imagem.py). O arquivo misto (23/12/2026: páginas de texto e páginas escaneadas) guarda o texto que tem, e o pedido
   leva os números das páginas sem texto, com que o banco o põe na mesma fila. O texto guardado passa por contato/depois_do_texto_novo.py. No fim da chamada, com o tempo que
   sobra, o leitor pede ao banco a medida dos textos antigos (documentos_da_compra.medir_textos), um lote por pedido.
5- Quando a regra da separação em partes muda, `refazer_partes` pede ao banco que separe de novo os textos que ele já guarda
   (partes_do_documento_da_compra.refazer, 24/12/2026), um lote por pedido, até não faltar nenhum. A leitura das 00:30 faz isso antes da fila.
Saída: um dicionário com `completo`, `pendentes`, a quantidade de pedidos, de arquivos e de bytes baixados, os textos gravados e
recusados, os textos medidos e as compras por situação.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

from carga_mapa import pncp
from contato import depois_do_texto_novo, recusas_no_banco
from contato import referencia_ao_plano as regra
from contato.fontes.pncp_assinatura import URL_COMPRA, url_arquivo
from contato.nome_do_arquivo_da_compra import documento_do_titulo
from contato.porta_do_cpf import para_o_log

OP_PENDENTES = "documentos_da_compra.pendentes"
OP_GRAVAR = "documentos_da_compra.gravar"
OP_GRAVAR_TEXTO = "documentos_da_compra.gravar_texto"
OP_MEDIR_TEXTOS = "documentos_da_compra.medir_textos"
OP_REFAZER_PARTES = "partes_do_documento_da_compra.refazer"
METODO = "pdfminer"
MARGEM_DA_MEDIDA_S = 60.0    # um pedido de medida leva uns 6 s no banco (hipótese, em documentos_da_compra.CARACTERES_POR_MEDIDA)
MAXIMO_DE_MEDIDAS = 20       # pedidos de medida por chamada: 20 lotes de 50 textos passam dos 376 textos de hoje
MAXIMO_DE_REFAZIMENTOS = 300 # pedidos de `refazer_partes` numa rodada: os 871 textos de 24/12/2026 couberam em 76 lotes de 2 milhões de letras
LIMITE_PADRAO_DE_COMPRAS = 50
LIMITE_MAXIMO_DE_COMPRAS = 500
MAXIMO_DO_ARQUIVO_BYTES = 20 * 1024 * 1024
MAXIMO_DA_LISTA_BYTES = 2 * 1024 * 1024
ESPERA_ENTRE_PEDIDOS_S = pncp.ESPERA_ENTRE_PEDIDOS_S
USER_AGENT = pncp.USER_AGENT
LIMITE_DO_PEDIDO_S = 40.0
MARGEM_DA_COMPRA_S = 200.0   # a lista, mais um arquivo, mais a gravação, de olho nos 900 s da função
MARGEM_DO_ARQUIVO_S = 120.0  # baixar até 20 MiB, tirar o texto (uns 6 s por 3 MB) e esperar os 3 s
PEDIDOS_DEMAIS = 429
CODIGOS_DE_RECUSA = (401, 403, PEDIDOS_DEMAIS, 451)
TIPOS_PRINCIPAIS = (2, 4, 6, 7)   # edital, termo de referência, projeto básico, estudo técnico preliminar
TIPOS_DE_RESERVA = (1, 20)        # aviso de contratação direta, ato que autoriza a contratação direta
SINAIS_DE_VERIFICACAO = (b"g-recaptcha", b"h-captcha", b"cf-challenge", b"challenge-platform", b"verify you are human")
HTTP_SEM_CONTEUDO = 204   # a lista de arquivos de uma compra sem arquivo publicado
CHAVE_DA_ESPERA = "espera_da_lista_com_erro_dias"   # a chave de [leitor] em instancias/compras.toml
ESPERA_PADRAO_DA_LISTA_DIAS = 7                     # só vale quando a configuração não traz a chave
CHAVE_DA_COMPRA = re.compile(r"^(\d{14})-1-(\d+)/(\d{4})$")
MOTIVO_SEM_RESPOSTA = "o pedido falhou"   # o mesmo começo de documentos_da_compra.MOTIVO_SEM_RESPOSTA (o teste confere)
MAXIMO_DA_RAZAO = 160

Pedir = Callable[[str, dict], Any]
Buscar = Callable[[str, int], tuple[int, bytes, bool]]   # (url, maximo_de_bytes) -> (codigo, corpo, maior_que_o_maximo)


class FonteRecusou(RuntimeError):
    """O portal recusou o robô ou pediu verificação. A leitura para, sem tentar de novo. `motivo` é a recusa em poucas palavras. `do_robo` diz que o portal falou do
    robô (429 ou página de verificação), e aí a rodada para sempre. Quem decide se a rodada segue é carga_mapa/recusa_do_portal.py."""

    def __init__(self, mensagem: str, *, motivo: str = "", do_robo: bool = False) -> None:
        super().__init__(mensagem)
        self.motivo, self.do_robo = motivo or mensagem, do_robo


def endereco_seguro(url: str) -> str:
    """O endereço com o caminho e a consulta em ASCII (letra com acento vira %C3%A7): o http.client recusa acento cru."""
    partes = urllib.parse.urlsplit(url)
    seguro = "/%:@!$&'()*+,;=-._~"
    return urllib.parse.urlunsplit((partes.scheme, partes.netloc, urllib.parse.quote(partes.path, safe=seguro),
                                    urllib.parse.quote(partes.query, safe=seguro + "?"), ""))


def buscar_do_portal(url: str, maximo: int, espera: float = LIMITE_DO_PEDIDO_S) -> tuple[int, bytes, bool]:
    """Um GET com o robô identificado. Erro HTTP vira código. Arquivo maior que o máximo volta sem corpo e com o aviso. `espera` é quanto se aguarda o
    portal responder."""
    pedido = urllib.request.Request(endereco_seguro(url), headers={"User-Agent": USER_AGENT, "Accept": "application/json, application/pdf, */*"})
    try:
        with urllib.request.urlopen(pedido, timeout=espera) as resposta:
            declarado = resposta.headers.get("Content-Length")
            if declarado and declarado.isdigit() and int(declarado) > maximo:
                return resposta.status, b"", True
            corpo = resposta.read(maximo + 1)
            return resposta.status, corpo[:maximo], len(corpo) > maximo
    except urllib.error.HTTPError as erro:
        return erro.code, b"", False


def motivo_sem_resposta(erro: BaseException) -> str:
    """O motivo do pedido que não teve resposta, com o tipo do erro e a razão (nome do host, TLS, tempo esgotado).

    Em 19/12/2026 o motivo trazia só "URLError", e as 39 falhas da noite ficaram sem a causa: o urllib embrulha no URLError o erro
    de nome do host, de conexão e de TLS, e a razão de cada um só existe dentro dele. Exemplo:
    "o pedido falhou (URLError/gaierror: [Errno -3] Temporary failure in name resolution)"."""
    razao = getattr(erro, "reason", None)
    tipos = type(erro).__name__
    if isinstance(razao, BaseException):
        tipos += "/" + type(razao).__name__
    texto = para_o_log(" ".join(str(razao if razao is not None else erro).split()))[:MAXIMO_DA_RAZAO]
    return f"{MOTIVO_SEM_RESPOSTA} ({tipos}: {texto})" if texto else f"{MOTIVO_SEM_RESPOSTA} ({tipos})"


class Ritmo:
    """Espera, antes de cada pedido, o que falta para fechar 3 s desde a resposta do pedido anterior."""

    def __init__(self, dormir: Callable[[float], None], relogio: Callable[[], float]) -> None:
        self._dormir, self._relogio, self._ultima = dormir, relogio, None

    def esperar(self) -> None:
        if self._ultima is not None:
            falta = ESPERA_ENTRE_PEDIDOS_S - (self._relogio() - self._ultima)
            if falta > 0:
                self._dormir(falta)

    def respondeu(self) -> None:
        self._ultima = self._relogio()


def _conferir(rotulo: str, codigo: int, corpo: bytes) -> None:
    if codigo in CODIGOS_DE_RECUSA or codigo >= 500:
        raise FonteRecusou(f"o portal respondeu HTTP {codigo} em {rotulo}: a leitura parou, sem tentar de novo", motivo=f"HTTP {codigo} ao pedir {rotulo}",
                           do_robo=codigo == PEDIDOS_DEMAIS)
    if codigo == 200 and corpo[:4000].lower().lstrip().startswith((b"<!doctype html", b"<html")) \
            and any(sinal in corpo[:20000].lower() for sinal in SINAIS_DE_VERIFICACAO):
        raise FonteRecusou(f"o portal pediu verificacao de robo (captcha) em {rotulo}: a leitura parou, sem tentar de novo",
                           motivo=f"verificacao de robo ao pedir {rotulo}", do_robo=True)


def item_do_arquivo(chave: str, numero: int) -> str:
    """O nome de um arquivo entre os recusados, o mesmo na leitura das compras e na de imagem."""
    return f"{chave}#{numero}"


def arquivos_da_lista(lista: Any) -> list[dict]:
    """Os arquivos ativos de edital, termo, projeto básico e estudo (ou, sem nenhum, os de contratação direta), mais os de qualquer outro tipo cujo
    título diz que são o termo ou o estudo, na ordem do sequencial."""
    if not isinstance(lista, list):
        return []
    ativos = [a for a in lista if isinstance(a, dict) and a.get("statusAtivo", True) is not False
              and isinstance(a.get("sequencialDocumento"), int) and not isinstance(a.get("sequencialDocumento"), bool)]
    escolhidos = [a for a in ativos if a.get("tipoDocumentoId") in TIPOS_PRINCIPAIS] or \
                 [a for a in ativos if a.get("tipoDocumentoId") in TIPOS_DE_RESERVA]
    escolhidos += [a for a in ativos if a not in escolhidos and documento_do_titulo(a.get("titulo"))]
    return sorted(escolhidos, key=lambda a: a["sequencialDocumento"])


def _ler_arquivo(corpo: bytes) -> tuple[str, list[dict], str | None, regra.TextoLido]:
    try:
        situacao, achadas, lido = regra.situacao_referencias_e_texto(corpo)
    except regra.ArquivoIlegivel as erro:
        return regra.FORMATO_NAO_LIDO, [], para_o_log(f"arquivo que a biblioteca nao abre ({erro})")[:300], regra.TextoLido(regra.FORMATO_NAO_LIDO, "")
    return situacao, [a.como_dicionario() for a in achadas], regra.aviso_dos_de_fora(lido.documentos_de_fora), lido


def _ler_compra(chave: str, compra: Mapping[str, Any], pedir: Pedir, buscar: Buscar, ritmo: Ritmo, prazo, r: dict,
                recusas: recusas_no_banco.Fila) -> bool:
    """Lê uma compra e grava. Devolve False quando o portal recusou a lista de arquivos dela e a rodada segue. A recusa que para a rodada sobe como FonteRecusou, já anotada."""
    achou = CHAVE_DA_COMPRA.match(chave)
    if not achou:
        r["chaves_fora_do_formato"] += 1
        return True
    cnpj, sequencial, ano = achou.group(1), int(achou.group(2)), int(achou.group(3))
    ritmo.esperar()
    r["pedidos"] += 1
    motivo_da_lista = None
    try:
        codigo, corpo, _ = buscar(URL_COMPRA.format(cnpj=cnpj, ano=ano, seq=sequencial) + "/arquivos", MAXIMO_DA_LISTA_BYTES)
    except (urllib.error.URLError, TimeoutError, OSError) as erro:   # sem resposta: volta na rodada seguinte, sem a espera
        codigo, corpo, motivo_da_lista = 0, b"", motivo_sem_resposta(erro)
    ritmo.respondeu()
    recusada: FonteRecusou | None = None
    try:
        _conferir("a lista de arquivos", codigo, corpo)
        if motivo_da_lista is None:
            recusas.entregou(chave)
    except FonteRecusou as erro:
        recusada, motivo_da_lista = erro, erro.motivo
    # HTTP 204 é a lista vazia: a compra ainda não tem arquivo publicado. Vira sem_arquivo, como a lista [] com 200, e não erro com espera de 7 dias.
    lista_vazia = codigo == HTTP_SEM_CONTEUDO and motivo_da_lista is None
    if motivo_da_lista is None and codigo not in (200, HTTP_SEM_CONTEUDO):
        motivo_da_lista = f"HTTP {codigo}"
    lista = [] if lista_vazia else None
    if motivo_da_lista is None and not lista_vazia:
        try:
            lista = json.loads(corpo.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            motivo_da_lista = "a lista nao e um JSON"
    if motivo_da_lista is not None:   # grava a falha: a compra só volta depois da espera da configuração, e não trava as seguintes
        segue = recusada is None or recusas.recusou(chave, recusada.motivo, recusada.do_robo)
        try:
            pedir(OP_GRAVAR, {"chave_compra": chave, "atualizada_no_portal_em": compra.get("atualizada_no_portal_em"),
                              "arquivos_na_lista": 0, "completa": True, "arquivos": [], "lista_falhou": motivo_da_lista})
            r["listas_que_falharam"] += 1
            r["por_situacao"]["erro"] = r["por_situacao"].get("erro", 0) + 1
        finally:   # a falha do banco não esconde a recusa: a rodada para do mesmo jeito
            if not segue:
                raise recusada
        return recusada is None
    escolhidos = arquivos_da_lista(lista)
    ja_lidos = {a["sequencial_documento"] for a in compra["arquivos_lidos"]}
    gravados: list[dict] = []
    textos: dict[int, regra.TextoLido] = {}   # o texto de cada arquivo lido, para a busca da tela (vai depois da compra, um pedido por arquivo)
    completa = True
    faltam = {item_do_arquivo(chave, a["sequencialDocumento"]): a for a in escolhidos if a["sequencialDocumento"] not in ja_lidos}
    for item in [i for i in recusas.marcas if i.startswith(chave + "#") and i not in faltam]:   # o órgão tirou da lista o arquivo que o portal recusava
        recusas.entregou(item)
    for item in recusas.na_ordem(faltam):
        arquivo = faltam[item]
        numero = arquivo["sequencialDocumento"]
        if not prazo.cabe(MARGEM_DO_ARQUIVO_S):
            completa = False
            break
        base = {"sequencial_documento": numero, "tipo_id": arquivo.get("tipoDocumentoId"), "tipo_nome": arquivo.get("tipoDocumentoNome"),
                "titulo": arquivo.get("titulo")}
        ritmo.esperar()
        r["pedidos"] += 1
        try:
            codigo, corpo, grande = buscar(url_arquivo(cnpj, ano, sequencial, numero), MAXIMO_DO_ARQUIVO_BYTES)
        except (urllib.error.URLError, TimeoutError, OSError) as erro:
            ritmo.respondeu()
            gravados.append({**base, "situacao": regra.FALHOU, "motivo": motivo_sem_resposta(erro)})
            continue
        ritmo.respondeu()
        try:
            _conferir(f"o arquivo {numero} da compra", codigo, corpo)
        except FonteRecusou as erro:
            if recusas.recusou(item, erro.motivo, erro.do_robo):
                gravados.append({**base, "situacao": regra.FALHOU, "motivo": f"o portal recusou: {erro.motivo}"[:300]})
                continue
            recusada, completa = erro, False
            break
        recusas.entregou(item)
        if codigo != 200:
            gravados.append({**base, "situacao": regra.FALHOU, "motivo": f"HTTP {codigo}"})
        elif grande:
            gravados.append({**base, "situacao": regra.GRANDE_DEMAIS, "motivo": f"passa de {MAXIMO_DO_ARQUIVO_BYTES // (1024 * 1024)} MiB"})
        else:
            r["arquivos_baixados"] += 1
            r["bytes_baixados"] += len(corpo)
            situacao, referencias, motivo, lido = _ler_arquivo(corpo)
            gravados.append({**base, "situacao": situacao, "motivo": motivo, "tamanho_bytes": len(corpo),
                             "impressao_digital": hashlib.sha256(corpo).hexdigest(), "referencias": referencias})
            if lido.texto.strip():
                textos[numero] = lido
    try:
        _gravar_lidos(chave, {"chave_compra": chave, "atualizada_no_portal_em": compra.get("atualizada_no_portal_em"),
                              "arquivos_na_lista": len(escolhidos), "na_lista": [a["sequencialDocumento"] for a in escolhidos], "completa": completa,
                              "arquivos": gravados}, textos, pedir, r)
    finally:   # a falha do banco não esconde a recusa: a rodada para do mesmo jeito
        if recusada is not None:
            raise recusada
    return True


def _gravar_lidos(chave: str, pedido: dict, textos: Mapping[int, regra.TextoLido], pedir: Pedir, r: dict) -> None:
    """Grava a compra e, depois dela, o texto de cada arquivo lido."""
    g = pedir(OP_GRAVAR, pedido)
    for numero, lido in textos.items():
        sem_texto = [p.pagina for p in lido.paginas_sem_texto]   # só o arquivo misto manda o campo
        t = pedir(OP_GRAVAR_TEXTO, {"chave_compra": chave, "sequencial_documento": numero, "texto": lido.texto, "metodo": METODO,
                                    **({"paginas_sem_texto": sem_texto} if sem_texto else {}),
                                    **({"cortado_na_leitura": True} if lido.documentos_de_fora else {})})
        r["para_a_leitura_de_imagem"] += bool(t.get("na_fila"))
        if not t.get("gravado"):
            r["textos_recusados"] += 1
            continue
        r["textos_gravados"] += 1
        r["falhas_depois_do_texto"] += len(depois_do_texto_novo.rodar(pedir, chave, numero, lido.texto)["falhas"])
    r["compras_gravadas"] += 1
    r["por_situacao"][g["situacao"]] = r["por_situacao"].get(g["situacao"], 0) + 1
    if not pedido["completa"]:
        r["completo"] = False
        r["pendentes"].append(chave)


def ler_documentos(pedir: Pedir, cliente: Mapping[str, Any], prazo, *, cnpj: str | None = None,
                   limite_de_compras: int = LIMITE_PADRAO_DE_COMPRAS, espera_da_lista_dias: int | None = None, buscar: Buscar | None = None,
                   dormir: Callable[[float], None] = time.sleep, relogio: Callable[[], float] = time.monotonic) -> dict:
    buscar = buscar or buscar_do_portal
    ritmo = Ritmo(dormir, relogio)
    r: dict[str, Any] = {"completo": True, "pendentes": [], "total_pendentes_no_inicio": 0, "compras_gravadas": 0, "pedidos": 0,
                         "arquivos_baixados": 0, "bytes_baixados": 0, "textos_gravados": 0, "textos_recusados": 0,
                         "para_a_leitura_de_imagem": 0, "falhas_depois_do_texto": 0, "textos_medidos": 0, "textos_ruins": 0,
                         "textos_sem_medida": None, "por_situacao": {}, "listas_que_falharam": 0, "chaves_fora_do_formato": 0}
    espera = espera_da_lista_dias if espera_da_lista_dias is not None else cliente.get(CHAVE_DA_ESPERA, ESPERA_PADRAO_DA_LISTA_DIAS)
    lote = pedir(OP_PENDENTES, {"limite": limite_de_compras, "espera_dias": espera, **({"cnpj": cnpj} if cnpj else {})})
    r["total_pendentes_no_inicio"] = lote["total_pendentes"]
    r["puladas_fora_da_lista"] = lote.get("puladas_fora_da_lista", {})  # compra de órgão em exceção ou dúvida: não é lida
    compras = lote["compras"]
    recusas = recusas_no_banco.NoBanco(pedir, recusas_no_banco.DOCUMENTOS)
    for posicao, compra in enumerate(compras):
        if not prazo.cabe(MARGEM_DA_COMPRA_S):
            r["completo"] = False
            r["pendentes"].extend(c["chave_compra"] for c in compras[posicao:])
            break
        _ler_compra(compra["chave_compra"], compra, pedir, buscar, ritmo, prazo, r, recusas)
    if lote["total_pendentes"] > len(compras):
        r["completo"] = False   # o lote pediu menos do que falta: a chamada seguinte continua
    medir_textos_antigos(pedir, prazo, r)
    return r


def refazer_partes(pedir: Pedir, prazo, r: dict, continua: Callable[[], bool] = lambda: True) -> None:
    """Leva a regra nova da separação ao que já está separado, um lote por pedido, até o banco dizer que não falta nenhum. Sem nada a refazer é um
    pedido só. Para quando o tempo acaba, quando `continua` diz que não (a trava) ou quando um pedido não avança (documento que o banco recusa)."""
    for _ in range(MAXIMO_DE_REFAZIMENTOS):
        if not prazo.cabe(MARGEM_DA_MEDIDA_S) or not continua():
            return
        m = pedir(OP_REFAZER_PARTES, {})
        r["partes_conferidas"] += m["documentos"]
        r["partes_refeitas"] += m["mudaram"]
        r["partes_por_refazer"] = m["faltam"]
        if not m["faltam"] or not m["documentos"]:
            return


def medir_textos_antigos(pedir: Pedir, prazo, r: dict) -> None:
    """A medida dos textos gravados antes da guarda, com o tempo que sobra. O banco põe na fila o texto que não é bom."""
    for _ in range(MAXIMO_DE_MEDIDAS):
        if not prazo.cabe(MARGEM_DA_MEDIDA_S):
            return
        m = pedir(OP_MEDIR_TEXTOS, {})
        r["textos_medidos"] += m["medidos"]
        r["textos_ruins"] += m["ruins"]
        r["textos_sem_medida"] = m["faltam"]
        if not m["faltam"] or not m["medidos"]:
            return
