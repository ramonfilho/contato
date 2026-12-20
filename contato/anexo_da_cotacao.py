"""O anexo da cotação na tela do piloto: o servidor anexa ao processo de uma compra o arquivo que o fornecedor mandou (item 4.4, pacote anexo-da-cotacao).

Entrada: o pedido HTTP da tela (formulário multipart com o arquivo, a data da cotação e o token do envio, ou a leitura de um anexo) e a
sessão do login por secretaria.
Processamento: a ordem do envio é sempre a mesma. 1) O token do envio tem de conferir com o da sessão (HMAC do cookie), senão a resposta é 403
e nada foi lido do banco nem gravado em lugar nenhum. 2) O arquivo passa pelo limite de tamanho (4 MB) e de tipo (pdf, png, jpg, docx,
xlsx, conferidos pelo nome e pelos primeiros bytes). 3) O banco diz se o usuário vê o processo (anexo_da_cotacao.autorizar). 4) Só então o
arquivo vai ao S3, na pasta anexos-da-cotacao/<processo>/, com nome sorteado. 5) O banco registra a chave, o SHA-256, o tamanho e a data da
cotação (anexo_da_cotacao.registrar), e se o registro falhar o arquivo sai do S3. A leitura pergunta ao banco (anexo_da_cotacao.ler) e só
então busca no S3, e confere o SHA-256 antes de devolver: o arquivo volta igual ao que foi enviado, ou não volta.
Saída: uma página com os anexos do processo e o formulário (GET /anexos?processo=N), o envio (POST /anexos?processo=N, 303 de volta) e o
download (GET /anexos/<n>, sempre como arquivo para baixar, nunca para abrir na página).

Por que o S3 e não o banco: o arquivo tem até 4 MB, e o banco do piloto (um RDS pequeno) guarda só texto e números. No banco ficam a chave,
o nome, o tamanho, o SHA-256 e a data da cotação (migração 0037). O S3 não é público: só a função da tela lê e grava, e só depois de o banco
confirmar que o usuário vê o processo, porque quem vê o processo é quem lê o anexo (a regra de acesso por linha do Postgres).

Este módulo não importa o psycopg (a partida a frio da tela não o paga). As operações do banco ficam em contato/anexo_da_cotacao_no_banco.py.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import io
import os
import re
import uuid
import zipfile
from email import policy
from email.parser import BytesParser
from typing import Any
from urllib.parse import parse_qs, quote

PASTA_NO_S3 = "anexos-da-cotacao"
VARIAVEL_BALDE = "CONTATO_TELA_ANEXOS_BALDE"
TAMANHO_MAXIMO = 4_000_000  # bytes de arquivo. O endereço da função aceita corpo de até 6 MB, e o multipart em base64 cresce um terço
TAMANHO_MAXIMO_DO_CORPO = 5_700_000  # bytes de corpo já em base64, antes de decodificar
FUSO = dt.timezone(dt.timedelta(hours=-3), "BRT")
TIPOS = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg",
         "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
EXTENSOES = {"pdf": "pdf", "png": "png", "jpg": "jpg", "jpeg": "jpg", "docx": "docx", "xlsx": "xlsx"}
PARTE_DO_ZIP = {"docx": "word/", "xlsx": "xl/"}  # o miolo que prova que o zip é mesmo um docx ou um xlsx
PADRAO_ID = re.compile(r"^[0-9]{1,9}$")


class AnexoInvalido(ValueError):
    """Arquivo ou pedido que a regra do anexo recusa. `codigo` é o status HTTP que a tela devolve."""

    def __init__(self, texto: str, codigo: int = 400):
        super().__init__(texto)
        self.codigo = codigo


# ---------------------------------------------------------------------------------------------------------
# O token do envio e a conferência do arquivo.

def token_do_envio(segredo: str, sessao: str | None) -> str:
    """O token que o formulário carrega: HMAC-SHA256 do cookie da sessão com o segredo da tela. Outro usuário, outra sessão ou um site
    de fora não têm como calcular o token, porque o cookie não sai do navegador e o segredo não sai da AWS."""
    return hmac.new(segredo.encode(), b"anexo-da-cotacao|" + (sessao or "").encode(), hashlib.sha256).hexdigest()


def token_confere(segredo: str, sessao: str | None, recebido: str | None) -> bool:
    return bool(sessao) and bool(recebido) and hmac.compare_digest(token_do_envio(segredo, sessao), str(recebido))


def nome_limpo(nome: str) -> str:
    """O nome que o servidor mandou, sem pasta, sem caractere de controle e com no máximo 200 caracteres."""
    nome = re.split(r"[\\/]", nome or "")[-1]
    nome = re.sub(r"[\x00-\x1f\x7f]", "", nome).strip()
    return nome[:200]


def conferir_arquivo(nome: str, conteudo: bytes) -> str:
    """O tipo do arquivo (pdf, png, jpg, docx ou xlsx), ou AnexoInvalido. Confere o tamanho, a extensão e os primeiros bytes, e não confia no
    tipo que o navegador disse."""
    if not conteudo:
        raise AnexoInvalido("O arquivo está vazio.")
    if len(conteudo) > TAMANHO_MAXIMO:
        raise AnexoInvalido(f"O arquivo passa de {TAMANHO_MAXIMO // 1_000_000} MB.", 413)
    extensao = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    tipo = EXTENSOES.get(extensao)
    if tipo is None:
        raise AnexoInvalido("Tipo de arquivo não aceito. Envie PDF, PNG, JPG, DOCX ou XLSX.", 415)
    abre_como = {"pdf": conteudo.startswith(b"%PDF-"), "png": conteudo.startswith(b"\x89PNG\r\n\x1a\n"), "jpg": conteudo.startswith(b"\xff\xd8\xff")}
    if tipo in abre_como:
        if not abre_como[tipo]:
            raise AnexoInvalido("O conteúdo do arquivo não é do tipo que o nome diz.", 415)
        return tipo
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
            if not any(n.startswith(PARTE_DO_ZIP[tipo]) for n in z.namelist()):
                raise AnexoInvalido("O conteúdo do arquivo não é do tipo que o nome diz.", 415)
    except zipfile.BadZipFile:
        raise AnexoInvalido("O conteúdo do arquivo não é do tipo que o nome diz.", 415) from None
    return tipo


def conferir_data(texto: str, hoje: dt.date | None = None) -> dt.date:
    try:
        data = dt.date.fromisoformat((texto or "").strip())
    except ValueError:
        raise AnexoInvalido("Informe a data da cotação.") from None
    if data > (hoje or dt.datetime.now(FUSO).date()):
        raise AnexoInvalido("A data da cotação não pode estar no futuro.")
    if data < dt.date(2000, 1, 1):
        raise AnexoInvalido("A data da cotação está fora do que o sistema aceita.")
    return data


# ---------------------------------------------------------------------------------------------------------
# O S3.

class ArmazemS3:
    """A pasta anexos-da-cotacao/ de um bucket. O cliente pode vir pronto (teste) ou nasce do boto3 na primeira chamada."""

    def __init__(self, balde: str, cliente: Any = None) -> None:
        self.balde = balde
        self._cliente = cliente

    def _s3(self) -> Any:
        if self._cliente is None:
            import boto3  # só existe na nuvem, e só é importado quando há anexo para gravar ou ler

            self._cliente = boto3.client("s3")
        return self._cliente

    def gravar(self, chave: str, conteudo: bytes, tipo_de_conteudo: str) -> None:
        if not chave.startswith(PASTA_NO_S3 + "/"):
            raise ValueError("chave fora da pasta dos anexos")
        self._s3().put_object(Bucket=self.balde, Key=chave, Body=conteudo, ContentType=tipo_de_conteudo)

    def ler(self, chave: str) -> bytes | None:
        if not chave.startswith(PASTA_NO_S3 + "/"):
            raise ValueError("chave fora da pasta dos anexos")
        s3 = self._s3()
        try:
            return s3.get_object(Bucket=self.balde, Key=chave)["Body"].read()
        except s3.exceptions.NoSuchKey:
            return None

    def apagar(self, chave: str) -> None:
        self._s3().delete_object(Bucket=self.balde, Key=chave)


def _armazem() -> ArmazemS3 | None:
    balde = os.environ.get(VARIAVEL_BALDE, "")
    return ArmazemS3(balde) if balde else None


# ---------------------------------------------------------------------------------------------------------
# O formulário multipart.

def ler_formulario(evento: dict) -> tuple[dict[str, str], tuple[str, bytes] | None]:
    """Os campos de texto e o arquivo (nome, bytes) do formulário multipart. Corpo grande demais ou fora do formato é AnexoInvalido."""
    cabecalhos = {str(k).lower(): str(v) for k, v in (evento.get("headers") or {}).items()}
    tipo = cabecalhos.get("content-type", "")
    corpo = evento.get("body") or ""
    if not tipo.lower().startswith("multipart/form-data") or "boundary=" not in tipo.lower():
        raise AnexoInvalido("O envio tem de ser um formulário com arquivo.", 415)
    if len(corpo) > TAMANHO_MAXIMO_DO_CORPO:
        raise AnexoInvalido(f"O arquivo passa de {TAMANHO_MAXIMO // 1_000_000} MB.", 413)
    try:
        bruto = base64.b64decode(corpo, validate=True) if evento.get("isBase64Encoded") else corpo.encode("utf-8")
    except ValueError:
        raise AnexoInvalido("O envio veio malformado.") from None
    mensagem = BytesParser(policy=policy.default).parsebytes(b"MIME-Version: 1.0\r\nContent-Type: " + tipo.encode("latin-1", "replace") + b"\r\n\r\n" + bruto)
    campos: dict[str, str] = {}
    arquivo: tuple[str, bytes] | None = None
    for parte in mensagem.iter_parts():
        nome = parte.get_param("name", header="content-disposition")
        dados = parte.get_payload(decode=True) or b""
        if parte.get_filename() is not None:
            if nome == "arquivo" and arquivo is None:
                arquivo = (nome_limpo(parte.get_filename()), dados)
        elif isinstance(nome, str) and len(dados) <= 2000:
            campos[nome] = dados.decode("utf-8", errors="replace")
    return campos, arquivo


# ---------------------------------------------------------------------------------------------------------
# A tela.

def _chamar(fonte: Any, op: str, argumentos: dict) -> Any:
    return fonte._chamar(op, argumentos)  # a Fonte da tela (tela_do_piloto.Fonte) não tem método para cada operação nova, e esta só chama o banco


def _pagina_html(base: str, cascata: dict, processo: dict, anexos: list[dict], token: str, erro: str = "", enviado: bool = False,
                 valores: dict | None = None) -> str:
    from contato import tela_visual as v

    e, ic = v._e, v.icone
    aviso = ""
    if erro:
        aviso = (f'<div class="br-message danger" role="alert"><div class="icon">{ic("x")}</div><div class="content">'
                 f'<span class="message-title">{e(erro)}</span></div></div>')
    elif enviado:
        aviso = (f'<div class="br-message success" role="status"><div class="icon">{ic("check")}</div><div class="content">'
                 '<span class="message-title">Anexo guardado no processo.</span></div></div>')
    hoje = dt.datetime.now(FUSO).date().isoformat()
    valores = valores or {}
    form = (f'<form class="filtros" method="post" action="{e(base)}/anexos?processo={int(processo["id"])}" enctype="multipart/form-data" '
            'aria-label="Anexar cotação" autocomplete="off">'
            f'<input type="hidden" name="token" value="{e(token)}">'
            '<div class="br-input"><label for="a-arquivo">Arquivo da cotação (PDF, PNG, JPG, DOCX ou XLSX, até 4 MB)</label>'
            '<input id="a-arquivo" name="arquivo" type="file" accept=".pdf,.png,.jpg,.jpeg,.docx,.xlsx" required></div>'
            '<div class="br-input"><label for="a-data">Data da cotação</label>'
            f'<input id="a-data" name="data_da_cotacao" type="date" max="{hoje}" value="{e(valores.get("data_da_cotacao", ""))}" required></div>'
            '<div class="acoes"><button class="br-button primary" type="submit">Anexar</button></div></form>')
    if anexos:
        linhas = "".join(
            f'<tr><td><a href="{e(base)}/anexos/{int(a["id"])}">{e(a["nome_do_arquivo"])}</a></td>'
            f'<td>{v.data_br(dt.date.fromisoformat(a["data_da_cotacao"]))}</td><td>{e(a["tipo"]).upper()}</td>'
            f'<td>{v.numero_br(-(-int(a["tamanho_em_bytes"]) // 1000))} KB</td><td>{v.data_br(dt.datetime.fromisoformat(a["enviado_em"]))}</td></tr>' for a in anexos)
        area = ('<div class="tabela-rolavel"><table class="br-table"><thead><tr><th scope="col">Arquivo</th><th scope="col">Data da cotação</th>'
                f'<th scope="col">Tipo</th><th scope="col">Tamanho</th><th scope="col">Enviado em</th></tr></thead><tbody>{linhas}</tbody></table></div>')
    else:
        area = v.estado_vazio("Nenhum anexo neste processo.", "Use o formulário acima para anexar a primeira cotação.")
    corpo = (f'<div class="titulo-pagina"><h1>Anexos da cotação</h1></div>\n<p class="sub">{e(processo["referencia"])}: {e(processo["titulo"])}</p>\n{aviso}\n'
             f'<section aria-labelledby="h-anexar"><h2 id="h-anexar" class="h-mini">Anexar cotação</h2>{form}</section>\n'
             f'<section class="area-tabela" aria-labelledby="h-lista"><div class="barra-tabela"><h2 id="h-lista">Anexados ({v.numero_br(len(anexos))})</h2></div>{area}</section>')
    return v.pagina_com_casca("Anexos da cotação", corpo, base=base, cascata=cascata, ativo="processos",
                              migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Processos de compra", f"{base}/processos"), ("Anexos da cotação", None)])


def _nao_achou(tela: Any, base: str) -> dict:
    return tela._resposta(404, tela.visual.pagina_de_erro("Página não encontrada", "O endereço não leva a nenhuma página.", base))


def tratar(evento: dict, fonte: Any, segredo: str, base: str, rota: str, metodo: str, usuario_id: int | None, sessao: str | None,
           armazem: Any = None) -> dict:
    """As rotas /anexos da tela. `rota` já vem sem o caminho base. `armazem` só é passado pelo teste."""
    from contato import tela_do_piloto as tela

    consulta = {k: v[0] for k, v in parse_qs(str(evento.get("rawQueryString") or "")[:200]).items() if v}
    partes = rota.strip("/").split("/")
    if rota.rstrip("/") == "/anexos" and metodo in ("GET", "POST"):
        pass
    elif len(partes) == 2 and partes[0] == "anexos" and PADRAO_ID.match(partes[1]) and metodo == "GET":
        return _baixar(tela, fonte, base, int(partes[1]), usuario_id, sessao, armazem)
    else:
        return _nao_achou(tela, base)

    if metodo == "POST":
        return _enviar(tela, evento, fonte, segredo, base, consulta, usuario_id, sessao, armazem)
    if usuario_id is None:
        return tela._redireciona(base, "/entrar", [tela._cookie("", base, 0)] if sessao else None)
    if not PADRAO_ID.match(consulta.get("processo", "")):
        return _nao_achou(tela, base)
    lido = _chamar(fonte, "anexo_da_cotacao.listar", {"usuario_id": usuario_id, "processo_id": int(consulta["processo"])})
    if not lido["visivel"]:
        return _nao_achou(tela, base)
    return tela._resposta(200, _pagina_html(base, fonte.cascata(usuario_id), lido["processo"], lido["anexos"], token_do_envio(segredo, sessao),
                                            enviado=consulta.get("enviado") == "1"))


def _enviar(tela: Any, evento: dict, fonte: Any, segredo: str, base: str, consulta: dict, usuario_id: int | None, sessao: str | None,
            armazem: Any) -> dict:
    negado = tela._resposta(403, tela.visual.pagina_de_erro("Envio recusado", "O envio não trouxe o código da sua sessão. Abra a página do processo e envie de novo.", base))
    # 1) O token vem antes de qualquer outra coisa: sem ele nada é lido do banco e nada é gravado.
    try:
        campos, arquivo = ler_formulario(evento)
    except AnexoInvalido as erro:
        if usuario_id is None:  # sem sessão válida nem o erro de formato aparece: 403 igual
            return negado
        return tela._resposta(erro.codigo, tela.visual.pagina_de_erro("Envio recusado", str(erro), base))
    if usuario_id is None or not token_confere(segredo, sessao, campos.get("token")):
        return negado
    processo = consulta.get("processo", "")
    if not PADRAO_ID.match(processo):
        return _nao_achou(tela, base)
    processo_id = int(processo)

    def de_novo(codigo: int, texto: str) -> dict:
        lido = _chamar(fonte, "anexo_da_cotacao.listar", {"usuario_id": usuario_id, "processo_id": processo_id})
        return tela._resposta(codigo, _pagina_html(base, fonte.cascata(usuario_id), lido["processo"], lido["anexos"], token_do_envio(segredo, sessao),
                                                   erro=texto, valores=campos))

    # 2) O banco diz se o usuário vê o processo. Quem não vê recebe a mesma resposta de quem pede um processo que não existe.
    if not _chamar(fonte, "anexo_da_cotacao.autorizar", {"usuario_id": usuario_id, "processo_id": processo_id})["pode"]:
        return _nao_achou(tela, base)
    # 3) O limite de tamanho e de tipo, e a data da cotação.
    try:
        if arquivo is None:
            raise AnexoInvalido("Escolha o arquivo da cotação.")
        tipo = conferir_arquivo(*arquivo)
        data = conferir_data(campos.get("data_da_cotacao", ""))
    except AnexoInvalido as erro:
        return de_novo(erro.codigo, str(erro))
    armazem = armazem or _armazem()
    if armazem is None:
        return tela._resposta(503, tela.visual.pagina_de_erro("Anexo indisponível", "O lugar dos anexos ainda não foi ligado. Tente mais tarde.", base))
    nome, conteudo = arquivo
    chave = f"{PASTA_NO_S3}/{processo_id}/{uuid.uuid4().hex}.{tipo}"
    # 4) O arquivo vai ao S3, e 5) o banco registra. Se o registro falhar, o arquivo sai do S3.
    armazem.gravar(chave, conteudo, TIPOS[tipo])
    try:
        registro = _chamar(fonte, "anexo_da_cotacao.registrar", {"usuario_id": usuario_id, "processo_id": processo_id, "dados": {
            "chave_do_arquivo": chave, "nome_do_arquivo": nome or f"cotacao.{tipo}", "tipo": tipo, "tamanho_em_bytes": len(conteudo),
            "sha256": hashlib.sha256(conteudo).hexdigest(), "data_da_cotacao": data.isoformat()}})
    except Exception:
        _apagar_sem_falhar(armazem, chave)
        raise
    if registro.get("registrado") is not True:
        _apagar_sem_falhar(armazem, chave)
        return de_novo(400, "Não foi possível anexar: " + str(registro.get("texto") or "confira os campos") + ".")
    return tela._redireciona(base, f"/anexos?processo={processo_id}&enviado=1")


def _apagar_sem_falhar(armazem: Any, chave: str) -> None:
    try:
        armazem.apagar(chave)
    except Exception:  # noqa: BLE001  o aviso do erro original é o que importa, e um objeto sem linha no banco não é lido por ninguém
        pass


def _baixar(tela: Any, fonte: Any, base: str, anexo_id: int, usuario_id: int | None, sessao: str | None, armazem: Any) -> dict:
    if usuario_id is None:
        return tela._redireciona(base, "/entrar", [tela._cookie("", base, 0)] if sessao else None)
    lido = _chamar(fonte, "anexo_da_cotacao.ler", {"usuario_id": usuario_id, "anexo_id": anexo_id})
    if not lido["achou"]:
        return _nao_achou(tela, base)  # o anexo de outra secretaria responde igual ao que não existe, e o S3 nem é tocado
    anexo = lido["anexo"]
    armazem = armazem or _armazem()
    if armazem is None:
        return tela._resposta(503, tela.visual.pagina_de_erro("Anexo indisponível", "O lugar dos anexos ainda não foi ligado. Tente mais tarde.", base))
    conteudo = armazem.ler(anexo["chave_do_arquivo"])
    if conteudo is None or hashlib.sha256(conteudo).hexdigest() != anexo["sha256"] or len(conteudo) != anexo["tamanho_em_bytes"]:
        return tela._resposta(502, tela.visual.pagina_de_erro("Anexo indisponível", "O arquivo guardado não confere com o que foi enviado. Avise a Bring Data.", base))
    nome = anexo["nome_do_arquivo"]
    ascii_ = re.sub(r"[^A-Za-z0-9._-]", "_", nome.encode("ascii", "ignore").decode()) or f"cotacao.{anexo['tipo']}"
    resposta = tela._resposta(200, base64.b64encode(conteudo).decode(), extra={
        "content-type": TIPOS[anexo["tipo"]], "content-disposition": f"attachment; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nome)}"})
    resposta["isBase64Encoded"] = True
    return resposta
