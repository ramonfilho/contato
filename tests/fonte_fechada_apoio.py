"""Apoio dos testes das fontes fechadas (16/12/2026): um S3 de mentira, na memória, e uma pasta de download inventada.

O S3 de mentira tem os dois lados que o código usa. O lado do Mac são as quatro chamadas de
contato/envio_de_fonte_fechada.py (tamanhos, tamanho_e_hash, manda e le). O lado da nuvem são as quatro chamadas do boto3
que a carga faz (list_objects_v2, get_object, download_file e put_object, que grava o carga.json). O mesmo objeto serve
os dois, e por isso um teste manda a pasta por um lado e carrega pelo outro.
"""
import hashlib
import io
import json
from pathlib import Path

from contato.envio_de_fonte_fechada import EnvioFalhou

BALDE = "carga-mapa-teste"


class S3Falso:
    def __init__(self, objetos: dict[str, bytes] | None = None, cai_no: str = "", por_pagina: int = 1000):
        self.balde = BALDE
        self.objetos = dict(objetos or {})
        self.hashes: dict[str, str] = {}  # só o que subiu pelo envio tem o hash guardado, como no S3 de verdade
        self.cai_no = cai_no              # o nome do arquivo em que a rede cai
        self.por_pagina = por_pagina
        self.mandados: list[str] = []     # o que o Mac mandou, na ordem
        self.copias: list[str] = []       # o que a nuvem copiou, na ordem
        self.gravados: list[str] = []     # o que a nuvem gravou no balde (o carga.json), na ordem
        self.agora = None                 # a hora que o S3 dá ao que chega (LastModified), quando o teste quer uma
        self.chegadas: dict[str, object] = {}

    # ------------------------------------------------ o lado do Mac

    def tamanhos(self, prefixo: str) -> dict[str, int]:
        return {chave: len(corpo) for chave, corpo in self.objetos.items() if chave.startswith(prefixo)}

    def tamanho_e_hash(self, chave: str) -> tuple[int, str]:
        return len(self.objetos[chave]), self.hashes.get(chave, "")

    def manda(self, chave: str, arquivo: Path, sha256: str) -> None:
        if self.cai_no and chave.endswith("/" + self.cai_no):
            raise EnvioFalhou("o pedido put-object ao S3 falhou: a rede caiu")
        corpo = Path(arquivo).read_bytes()
        assert hashlib.sha256(corpo).hexdigest() == sha256, "o S3 de verdade recusa o arquivo com outro hash"
        self.mandados.append(chave)
        self.objetos[chave], self.hashes[chave] = corpo, sha256
        if self.agora is not None:
            self.chegadas[chave] = self.agora

    def le(self, chave: str) -> bytes | None:
        if self.cai_no == "le":
            raise EnvioFalhou("o pedido get-object ao S3 falhou: a rede caiu")
        return self.objetos.get(chave)

    # ------------------------------------------------ o lado da nuvem (o boto3)

    def list_objects_v2(self, Bucket, Prefix, Delimiter=None, ContinuationToken="0"):
        assert Bucket == self.balde
        itens: dict[str, dict] = {}
        for chave in sorted(c for c in self.objetos if c.startswith(Prefix)):
            resto = chave[len(Prefix):]
            if Delimiter and Delimiter in resto:
                pasta = Prefix + resto.split(Delimiter, 1)[0] + Delimiter
                itens[pasta] = {"Prefix": pasta}
            else:
                itens[chave] = {"Key": chave, "Size": len(self.objetos[chave]),
                                **({"LastModified": self.chegadas[chave]} if chave in self.chegadas else {})}
        inicio = int(ContinuationToken)
        pagina = list(itens.values())[inicio:inicio + self.por_pagina]
        fim = inicio + self.por_pagina
        resposta = {"IsTruncated": fim < len(itens), "KeyCount": len(pagina)}
        if fim < len(itens):
            resposta["NextContinuationToken"] = str(fim)
        for campo, nome in (("Contents", "Key"), ("CommonPrefixes", "Prefix")):  # a página vazia vem sem o campo
            if achados := [item for item in pagina if nome in item]:
                resposta[campo] = achados
        return resposta

    def get_object(self, Bucket, Key):
        assert Bucket == self.balde
        return {"Body": io.BytesIO(self.objetos[Key])}

    def put_object(self, Bucket, Key, Body, ContentType=None):
        assert Bucket == self.balde
        if self.cai_no == "put_object":
            raise RuntimeError("An error occurred (AccessDenied) when calling the PutObject operation")
        self.objetos[Key] = Body if isinstance(Body, bytes) else Body.encode("utf-8")
        self.gravados.append(Key)

    def download_file(self, Bucket, Key, Filename):
        assert Bucket == self.balde
        if Key not in self.objetos:
            raise RuntimeError(f"An error occurred (404) when calling the HeadObject operation: {Key}")
        Path(Filename).write_bytes(self.objetos[Key])
        self.copias.append(Key)


def pasta_de_download(raiz: Path, dia: str, arquivos: dict[str, bytes], **campos) -> Path:
    """Uma pasta dt=AAAA-MM-DD com os arquivos e o manifesto.json, como o programa de download deixa no Mac."""
    pasta = Path(raiz) / f"dt={dia}"
    pasta.mkdir(parents=True)
    for nome, corpo in arquivos.items():
        (pasta / nome).write_bytes(corpo)
    manifesto = {"completo": True, "falta": [], "arquivos": [
        {"nome": nome, "bytes": len(corpo), "sha256": hashlib.sha256(corpo).hexdigest()}
        for nome, corpo in arquivos.items()], **campos}
    (pasta / "manifesto.json").write_text(json.dumps(manifesto, ensure_ascii=False), encoding="utf-8")
    return pasta


def no_balde(fonte: str, pasta: Path, sem: tuple[str, ...] = ()) -> dict[str, bytes]:
    """Os arquivos de uma pasta dt= na forma dos objetos do balde, menos os de sem."""
    return {f"bruto/{fonte}/{pasta.name}/{p.name}": p.read_bytes()
            for p in sorted(pasta.iterdir()) if p.name not in sem}
