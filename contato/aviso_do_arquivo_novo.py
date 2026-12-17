"""O aviso do arquivo novo de uma fonte fechada, no chat do Escritório (17/12/2026).

    python -m contato.aviso_do_arquivo_novo --fonte tce_mg            mostra o aviso aberto
    python -m contato.aviso_do_arquivo_novo --fonte tce_mg --fecha    fecha o aviso, depois de conferir a carga

Palavras do Ramon em 17/12/2026: "garanta que o aviso do mac se a rotina não rodar apareça, de forma que nos lembre de
verificar se a execução foi bem sucedida ou não quando o arquivo deles for atualizado."

Entrada: o nome da fonte (contato/fonte_fechada.py), a data da pasta dt= que o Mac baixou, o arquivo de avisos que o
lembrete do chat lê (~/.claude/avisos/ativos.json) e o carga.json que a carga da nuvem grava em bruto/<fonte>/carga.json.
O que acontece:
1- abre: quando a visita do Mac acha um pacote que mudou e o baixa, o programa de download da fonte chama abre com a data
   da pasta. A entrada <fonte>_arquivo_novo nasce no arquivo de avisos e diz que o arquivo mudou, a data, e que a carga
   das 21:00 precisa de conferência.
2- confere: em cada rodada do Mac, com o aviso aberto e ainda sem a carga gravada, o programa lê o carga.json pelo
   programa aws, com o perfil agentes, que já lê e grava em bruto/<fonte>/ (infra/github/agentes.tf). Nenhuma permissão
   nova entrou. O aviso troca para o resultado da pasta:
   - carga_gravada, com os contratos novos e mudados;
   - carga_falhou, com o erro, e a nuvem também manda o e-mail pela regra do atraso (carga_mapa/terraform/alerta.tf);
   - carga_nao_rodou, quando a noite do envio passou e o carga.json não tem a pasta. É o caso do fluxo desligado, do
     contêiner que não subiu e do carga.json que a nuvem não conseguiu gravar.
   Enquanto a pasta não sobe, o aviso diz isso, e enquanto a noite do envio não passa, ele diz que a carga é desta noite.
3- fecha: o aviso só sai do arquivo pelo comando --fecha. A carga gravada também fica no aviso até alguém fechar, porque
   o aviso é o lembrete de conferir a lista alvo. A pasta nova com o aviso ainda aberto toma o lugar dele e guarda, numa
   frase, o que o aviso anterior dizia.
Saída: a entrada no arquivo de avisos, com uma linha no campo parada, que o lembrete do chat mostra como está (o
lembrete mostra no máximo 3 linhas de todos os avisos juntos, na ordem das chaves, e corta cada uma em 600 caracteres).
Nenhum modelo de linguagem é chamado, e nada aqui escreve na nuvem.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from contato import fonte_fechada

AVISOS = Path(os.environ.get("TCE_AVISOS") or Path.home() / ".claude/avisos/ativos.json")
ESPERANDO_ENVIO, ESPERANDO_CARGA = "esperando_envio", "esperando_carga"
GRAVADA, FALHOU, NAO_RODOU = "carga_gravada", "carga_falhou", "carga_nao_rodou"
ABRE = ("Aviso do Escritório (outra sessão ignora, e a do Escritório repete em uma linha no bloco de estado de toda "
        "resposta, até alguém fechar o aviso): ")
LINHA_MAX = 600  # o lembrete do chat (~/.claude/hooks/lembrete_turno.py) corta cada linha neste tamanho


def chave(fonte: str) -> str:
    return f"{fonte}_arquivo_novo"


def comando_de_fechar(fonte: str) -> str:
    return f"python -m contato.aviso_do_arquivo_novo --fonte {fonte} --fecha"


def agora_txt() -> str:
    return time.strftime("%d/%m/%Y %H:%M:%S")


def _por_extenso(dia: str | None) -> str:
    try:
        return f"{dt.date.fromisoformat(str(dia)[:10]):%d/%m/%Y}"
    except ValueError:
        return str(dia)


def _le(caminho: Path) -> dict:
    try:
        tudo = json.loads(caminho.read_text(encoding="utf-8"))
        if not isinstance(tudo.get("avisos"), dict):
            raise TypeError
        return tudo
    except (OSError, ValueError, AttributeError, TypeError):
        return {"versao": 1, "avisos": {}}


def _grava(caminho: Path, tudo: dict) -> None:
    """Grava num arquivo ao lado e troca de uma vez, para o lembrete nunca ler o arquivo pela metade."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_name(caminho.name + ".tmp")
    tmp.write_text(json.dumps(tudo, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, caminho)


def _contratos(carga: dict) -> str:
    """Os contratos da carga numa frase. A carga que comparou com o banco diz os novos e os mudados, e a carga inteira
    (--de-novo) só diz quantos gravou."""
    novos, mudados, todos = (int(carga.get(campo) or 0) for campo in ("contratos_novos", "contratos_mudados", "contratos"))
    if novos + mudados == todos:
        return f"{novos} contratos novos e {mudados} mudados"
    return f"{todos} contratos gravados"


def linhas(entrada: dict) -> list[str]:
    """O aviso numa linha só, com o estado da pasta e o comando que fecha o aviso. O lembrete do chat mostra no máximo 3
    linhas de todos os avisos juntos, na ordem das chaves, e esta chave vem antes da <fonte>_download: com uma linha
    aqui, o aviso da visita parada ou atrasada continua com as 2 linhas dele (só a terceira linha do teste de robô, a que
    diz que a tarefa continua sozinha, fica de fora). Os trechos que variam (o erro, a leitura e o aviso anterior) entram
    cortados para a linha caber nos 600 caracteres."""
    nome = fonte_fechada.fonte(entrada["fonte"]).descricao
    data, carga = _por_extenso(entrada["dia"]), entrada.get("carga") or {}
    estado = entrada.get("estado")
    if estado == ESPERANDO_ENVIO:
        texto = (f"o arquivo da fonte {nome} mudou no site, e o Mac baixou a pasta de {data}, que ainda não subiu para a "
                 "nuvem.")
    elif estado == GRAVADA:
        texto = (f"o arquivo da fonte {nome} que mudou em {data} entrou na carga da nuvem de "
                 f"{_por_extenso(carga.get('quando'))}, com {_contratos(carga)}. Conferir a lista alvo.")
    elif estado == FALHOU:
        texto = (f"a carga da nuvem de {_por_extenso(carga.get('quando'))} falhou com o arquivo da fonte {nome} que mudou "
                 f"em {data} ({' '.join(str(carga.get('erro') or '').split())[:80]}). O e-mail do alarme também saiu, e o "
                 "log fica na tarefa carga-mapa-fontes.")
    elif estado == NAO_RODOU:
        ultima = carga.get("ultima")
        texto = (f"a carga das 21:00 não gravou o arquivo da fonte {nome} que mudou em {data}, e a última carga da nuvem "
                 f"foi {_por_extenso(ultima) if ultima else 'nenhuma'}. Conferir fluxo_fontes_fechadas_ligado e o log da "
                 "tarefa carga-mapa-fontes.")
    else:
        texto = (f"o arquivo da fonte {nome} mudou no site, e o Mac baixou e enviou a pasta de {data}. A carga das "
                 "21:00 de hoje precisa de conferência, e o resultado aparece aqui na rodada seguinte do Mac.")
    if entrada.get("leitura"):
        texto += f" A leitura do resultado falhou ({entrada['leitura'][:60]})."
    linha = f"{ABRE}{texto} Fecha com: {comando_de_fechar(entrada['fonte'])}."
    anterior = f" Antes deste, {entrada['anterior']}" if entrada.get("anterior") else ""
    return [linha + anterior if len(linha + anterior) <= LINHA_MAX else linha]


def _resumo(entrada: dict) -> str:
    """Uma frase do aviso que sai do lugar, para a pasta nova guardar."""
    return (f"o aviso da pasta de {_por_extenso(entrada.get('dia'))} ficou aberto em {entrada.get('estado')}"
            + (f" ({_contratos(entrada['carga'])})" if entrada.get("estado") == GRAVADA else "") + ".")


def _poe(tudo: dict, entrada: dict) -> dict:
    entrada.update(gravado_em=agora_txt(), parada={"quando": entrada.get("baixado_em"), "linhas": linhas(entrada)})
    tudo["avisos"][chave(entrada["fonte"])] = entrada
    return entrada


def abre(fonte: str, dia: str, caminho: Path | None = None) -> dict:
    """O aviso do arquivo novo, na hora em que o Mac fecha a pasta dt= de um pacote que mudou. O aviso da mesma pasta não
    nasce de novo."""
    caminho = caminho or AVISOS
    fonte_fechada.fonte(fonte)
    tudo = _le(caminho)
    antes = tudo["avisos"].get(chave(fonte))
    if isinstance(antes, dict) and antes.get("dia") == dia:
        return antes
    entrada = {"fonte": fonte, "dia": dia, "pasta": f"dt={dia}", "estado": ESPERANDO_ENVIO, "baixado_em": agora_txt(),
               "enviado_em": None, "carga": None, "anterior": _resumo(antes) if isinstance(antes, dict) else "",
               "fecha_com": comando_de_fechar(fonte), "origem": "contato/aviso_do_arquivo_novo.py"}
    _poe(tudo, entrada)
    _grava(caminho, tudo)
    return entrada


def confere(fonte: str, hoje: dt.date, s3: Any, pendentes: Sequence[str] = (), caminho: Path | None = None) -> dict | None:
    """Troca o aviso aberto pelo resultado da carga, lido do carga.json. Devolve a entrada, ou None sem aviso aberto.
    pendentes são as datas das pastas que ainda não subiram. s3 é o leitor do Mac (S3PeloAws, com o método le), e None
    quando a máquina está sem rede, e aí nada é lido. Nunca levanta erro: a leitura que falha fica escrita no aviso, e a
    rodada seguinte tenta de novo."""
    caminho = caminho or AVISOS
    tudo = _le(caminho)
    entrada = tudo["avisos"].get(chave(fonte))
    if not isinstance(entrada, dict) or entrada.get("estado") == GRAVADA:
        return entrada if isinstance(entrada, dict) else None
    dia = entrada["dia"]
    if dia in pendentes:
        entrada["estado"] = ESPERANDO_ENVIO
    elif s3 is not None:
        entrada["enviado_em"] = entrada.get("enviado_em") or hoje.isoformat()
        try:
            bruto = s3.le(fonte_fechada.fonte(fonte).pasta_no_balde() + fonte_fechada.CARGA)
            carga = json.loads(bruto) if bruto else {}
            if not isinstance(carga, dict):
                raise TypeError("o carga.json não é um JSON com campos")
        except Exception as erro:  # noqa: BLE001  (o aviso guarda a falha, e a rodada do Mac segue)
            entrada["leitura"] = " ".join(str(erro).split())[:200]
        else:
            entrada["leitura"] = ""
            pasta = (carga.get("pastas") or {}).get(dia) if isinstance(carga.get("pastas"), dict) else None
            if isinstance(pasta, dict) and pasta.get("carga") in ("gravada", "falhou"):
                entrada["estado"], entrada["carga"] = (GRAVADA if pasta["carga"] == "gravada" else FALHOU), pasta
            elif hoje > dt.date.fromisoformat(entrada["enviado_em"]):
                entrada["estado"], entrada["carga"] = NAO_RODOU, {"ultima": carga.get("rodou_em")}
            else:
                entrada["estado"] = ESPERANDO_CARGA
    _poe(tudo, entrada)
    _grava(caminho, tudo)
    return entrada


def fecha(fonte: str, caminho: Path | None = None) -> dict | None:
    """Tira o aviso do arquivo de avisos e devolve o que ele dizia, ou None quando não havia aviso aberto."""
    caminho = caminho or AVISOS
    tudo = _le(caminho)
    entrada = tudo["avisos"].pop(chave(fonte), None)
    if entrada is not None:
        _grava(caminho, tudo)
    return entrada


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m contato.aviso_do_arquivo_novo", description=__doc__.splitlines()[0])
    p.add_argument("--fonte", required=True, choices=sorted(fonte_fechada.FONTES))
    p.add_argument("--fecha", action="store_true", help="fecha o aviso, depois de conferir a carga")
    p.add_argument("--avisos", type=Path, default=None, help="o arquivo de avisos (o padrão é ~/.claude/avisos/ativos.json)")
    a = p.parse_args(argv)
    caminho = a.avisos or AVISOS
    if a.fecha:
        entrada = fecha(a.fonte, caminho)
        print(f"aviso fechado: a pasta de {_por_extenso(entrada['dia'])} estava em {entrada.get('estado')}" if entrada
              else "nenhum aviso de arquivo novo aberto para esta fonte")
        return 0
    entrada = _le(caminho)["avisos"].get(chave(a.fonte))
    print(json.dumps(entrada, ensure_ascii=False, indent=1) if entrada else "nenhum aviso de arquivo novo aberto")
    return 0


if __name__ == "__main__":
    sys.exit(main())
