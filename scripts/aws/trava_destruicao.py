#!/usr/bin/env python3
"""Trava da publicação: reprova o plano do Terraform que destrói recurso sem declaração.

O workflow .github/workflows/publica.yml chama este programa entre o `terraform plan` e o `terraform apply`. Com a
saída diferente de 0 o passo falha, e o apply não roda.

Entrada: o plano em JSON, feito por `terraform show -json plano.tfplan`, e o arquivo de apagamentos declarados da
mesma pasta do plano (apagamentos_declarados.toml, ao lado dos .tf). O workflow grava o plano dentro da pasta do
Terraform (carga_mapa/terraform/plano.json e infra/github/plano.json), e por isso a declaração de cada pasta fica ao
lado dela. Pasta sem o arquivo não tem nada declarado.
O que acontece: o programa lê as ações de cada recurso do plano. Toda ação com "delete" conta como destruição: o
recurso apagado de vez e o recurso substituído, que é apagado e criado de novo e perde o que tinha dentro. Cada
destruição cai numa de quatro situações:
  1. Substituição da definição de tarefa do ECS: passa, como sempre passou. Ela é imutável na AWS, toda mudança
     registra uma revisão nova e aposenta a anterior, e o Terraform mostra isso como substituição.
  2. Recurso que guarda dado (TIPOS_DE_DADO: banco, cópia de banco, balde, segredo, chave, tabela, sistema de
     arquivos, repositório de imagem): para sempre, declarado ou não.
  3. Apagamento de endereço declarado no arquivo da pasta, de tipo que o papel da publicação consegue apagar
     (APAGAVEIS_PELO_PAPEL): passa sozinho, sem ninguém de fora. A ordem do dono, de 21/12/2026: "não pode pedir minha
     aprovação esse tipo de coisa. Faz ficar automático independente da minha autorização." Declarado de outro tipo
     para, com a mensagem dizendo onde pôr a permissão, porque o apply sairia pela metade com acesso negado.
  4. O resto (apagamento sem declaração e substituição de outros tipos): para, com a mensagem para o agente que
     publica dizendo qual endereço faltou e em que arquivo declarar.
Saída: 0 quando nada para, 1 quando alguma destruição para (uma linha por recurso), 2 quando o arquivo não é um plano
e 3 quando o arquivo de apagamentos declarados está fora da forma.

O tests/test_trava_destruicao.py reprova a declaração cujo endereço ainda tem bloco `resource` nos .tf da pasta, para a
declaração adiantada (o bloco ainda está lá) e a velha (o bloco voltou com o mesmo nome) não liberarem nada.

Uso: python3 scripts/aws/trava_destruicao.py carga_mapa/terraform/plano.json
"""
import json
import re
import sys
import tomllib
from datetime import date, datetime
from pathlib import Path

PASSA, DESTROI, NAO_E_PLANO, DECLARACAO_INVALIDA = 0, 1, 2, 3

# O arquivo de apagamentos declarados, procurado na pasta do plano.
ARQUIVO_DECLARADOS = "apagamentos_declarados.toml"

# Tipos de recurso em que substituir é o jeito normal de mudar, sem perda de dado.
SUBSTITUICAO_LIBERADA = frozenset({"aws_ecs_task_definition"})

# Recurso que guarda dado nunca passa sozinho, declarado ou não. Quatro destes tipos o repositório usa em 21/12/2026:
# aws_db_instance (o banco do piloto), aws_s3_bucket (os baldes de dados e do estado), aws_ecr_repository (o repositório
# das imagens) e random_password (as senhas do banco, guardadas no estado). O resto cobre as mesmas famílias, para o
# tipo que nascer depois já entrar travado.
TIPOS_DE_DADO = frozenset({
    # banco e cópia de banco
    "aws_db_instance", "aws_rds_cluster", "aws_rds_cluster_instance", "aws_db_snapshot", "aws_db_cluster_snapshot",
    "aws_db_snapshot_copy", "aws_rds_global_cluster", "aws_neptune_cluster", "aws_docdb_cluster",
    "aws_redshift_cluster", "aws_elasticache_cluster", "aws_elasticache_replication_group",
    # balde de arquivos
    "aws_s3_bucket", "aws_s3_directory_bucket",
    # segredo
    "random_password", "aws_secretsmanager_secret", "aws_secretsmanager_secret_version", "aws_ssm_parameter",
    # chave de criptografia
    "aws_kms_key", "aws_kms_external_key", "aws_kms_replica_key",
    # tabela
    "aws_dynamodb_table", "aws_glue_catalog_table", "aws_glue_catalog_database", "aws_timestreamwrite_table",
    # sistema de arquivos
    "aws_efs_file_system", "aws_ebs_volume", "aws_fsx_lustre_file_system", "aws_fsx_ontap_file_system",
    "aws_fsx_openzfs_file_system", "aws_fsx_windows_file_system",
    # repositório de imagem
    "aws_ecr_repository",
    # o que guarda histórico, o que protege o balde, a porta pública da função, a identidade e o barramento (ajuste de 21/12/2026)
    "aws_cloudwatch_log_group", "aws_s3_bucket_policy", "aws_s3_bucket_public_access_block", "aws_s3_bucket_versioning",
    "aws_s3_bucket_server_side_encryption_configuration", "aws_lambda_function_url", "aws_iam_user",
    "aws_iam_openid_connect_provider", "aws_cloudwatch_event_bus",
})

# Os tipos que o papel da publicação consegue apagar, com a ação da AWS que o apply chama (as quatro estão na política
# de infra/github/main.tf, e o teste confere). Apagamento declarado de outro tipo para antes do apply: sem a ação, o
# apply sairia pela metade, com acesso negado no meio. Tipo novo entra aqui na mesma PR que põe a ação na política,
# porque a publicação aplica a infra/github antes da carga_mapa/terraform.
APAGAVEIS_PELO_PAPEL = {
    "aws_scheduler_schedule": "scheduler:DeleteSchedule",
    "aws_ecs_task_definition": "ecs:DeregisterTaskDefinition",
    "aws_lambda_permission": "lambda:RemovePermission",
}

# O endereço que se declara é o da raiz da pasta, sem índice: tipo.nome. O índice de count ou for_each cai antes da
# comparação, então declarar aws_x.y libera aws_x.y[0] e aws_x.y["a"].
_ENDERECO_DA_RAIZ = re.compile(r"^[a-z][a-z0-9_]*\.[A-Za-z_][A-Za-z0-9_-]*$")
_INDICE = re.compile(r"\[[^\]]*\]$")
_BLOCO_RESOURCE = re.compile(r'^\s*resource\s+"([^"]+)"\s+"([^"]+)"', re.MULTILINE)
_CAMPOS = ("endereco", "pr", "data", "motivo")


class DeclaracaoInvalida(ValueError):
    """O arquivo de apagamentos declarados existe e está fora da forma."""


def _acoes(mudanca: dict) -> list:
    return list((mudanca.get("change") or {}).get("actions") or [])


def sem_indice(endereco: str) -> str:
    """O endereço sem o índice de count ou for_each: aws_x.y[0] vira aws_x.y."""
    return _INDICE.sub("", endereco or "")


def le_declarados(pasta) -> dict[str, dict]:
    """Os apagamentos declarados da pasta, pelo endereço. Pasta sem o arquivo devolve {}.

    Cada linha do arquivo tem os quatro campos: o endereço (tipo.nome, da raiz da pasta, sem índice), o número da PR,
    a data (AAAA-MM-DD) e o motivo em uma frase. Levanta DeclaracaoInvalida com o problema escrito."""
    arquivo = Path(pasta) / ARQUIVO_DECLARADOS
    if not arquivo.exists():
        return {}
    try:
        dados = tomllib.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise DeclaracaoInvalida(f"não consegui ler {arquivo}: {e}") from e
    linhas = dados.get("apagamentos", [])
    if set(dados) - {"apagamentos"} or not isinstance(linhas, list):
        raise DeclaracaoInvalida(f"{arquivo} só pode ter a lista apagamentos = [ ... ]")
    declarados = {}
    for n, linha in enumerate(linhas, start=1):
        if not isinstance(linha, dict) or set(linha) != set(_CAMPOS):
            raise DeclaracaoInvalida(f"{arquivo}, linha {n} da lista: os campos são exatamente {', '.join(_CAMPOS)}")
        endereco, pr, quando, motivo = (linha[c] for c in _CAMPOS)
        if not isinstance(endereco, str) or not _ENDERECO_DA_RAIZ.match(endereco):
            raise DeclaracaoInvalida(f"{arquivo}, linha {n}: o endereço {endereco!r} tem de ser tipo.nome, da raiz da "
                                     "pasta, sem módulo, sem data. e sem índice")
        if isinstance(pr, bool) or not isinstance(pr, int) or pr <= 0:
            raise DeclaracaoInvalida(f"{arquivo}, linha {n}: o pr de {endereco} tem de ser o número da PR")
        if isinstance(quando, str):
            try:
                quando = date.fromisoformat(quando)
            except ValueError:
                pass
        if not isinstance(quando, date) or isinstance(quando, datetime):
            raise DeclaracaoInvalida(f"{arquivo}, linha {n}: a data de {endereco} tem de ser AAAA-MM-DD")
        if not isinstance(motivo, str) or not motivo.strip():
            raise DeclaracaoInvalida(f"{arquivo}, linha {n}: o motivo de {endereco} está vazio")
        if endereco in declarados:
            raise DeclaracaoInvalida(f"{arquivo}: {endereco} está declarado duas vezes")
        declarados[endereco] = {"endereco": endereco, "pr": pr, "data": quando.isoformat(), "motivo": motivo.strip()}
    return declarados


def blocos_resource(pasta) -> set[str]:
    """Os endereços tipo.nome de todo bloco resource dos .tf da pasta (sem descer nas subpastas, como o Terraform)."""
    achados = set()
    for tf in sorted(Path(pasta).glob("*.tf")):
        for tipo, nome in _BLOCO_RESOURCE.findall(tf.read_text(encoding="utf-8")):
            achados.add(f"{tipo}.{nome}")
    return achados


def declarados_com_bloco(pasta) -> list[str]:
    """Os endereços declarados que ainda têm bloco resource na pasta. Lista vazia é a declaração em ordem."""
    return sorted(set(le_declarados(pasta)) & blocos_resource(pasta))


def classifica(plano: dict, declarados: dict | None = None) -> tuple[list[dict], list[dict]]:
    """As destruições do plano em duas listas: (liberadas, paradas). A substituição da definição de tarefa fica fora
    das duas, como antes. Cada item traz endereco, tipo, acao ("apaga" ou "substitui") e motivo."""
    declarados = declarados or {}
    liberadas, paradas = [], []
    for mudanca in plano.get("resource_changes") or []:
        acoes = _acoes(mudanca)
        if "delete" not in acoes:
            continue
        tipo = mudanca.get("type", "?")
        substitui = "create" in acoes
        if substitui and tipo in SUBSTITUICAO_LIBERADA:
            continue
        endereco = mudanca.get("address", "?")
        item = {"endereco": endereco, "tipo": tipo, "acao": "substitui" if substitui else "apaga"}
        declaracao = declarados.get(sem_indice(endereco))
        if tipo in TIPOS_DE_DADO:
            paradas.append({**item, "motivo": "dado"})
        elif substitui:
            paradas.append({**item, "motivo": "substituicao"})
        elif declaracao and not mudanca.get("module_address") and tipo not in APAGAVEIS_PELO_PAPEL:
            paradas.append({**item, "motivo": "sem_permissao"})
        elif declaracao and not mudanca.get("module_address"):
            liberadas.append({**item, "motivo": "declarado", "declaracao": declaracao})
        else:
            paradas.append({**item, "motivo": "sem_declaracao"})
    return liberadas, paradas


def destruicoes(plano: dict, declarados: dict | None = None) -> list[dict]:
    """Os recursos que o plano apaga ou substitui e que param a publicação, com os declarados de fora."""
    return [{c: d[c] for c in ("endereco", "tipo", "acao")} for d in classifica(plano, declarados)[1]]


def resumo(plano: dict) -> dict:
    """Quantos recursos o plano cria, muda, substitui e apaga, para a linha do log."""
    conta = {"cria": 0, "muda": 0, "substitui": 0, "apaga": 0}
    for mudanca in plano.get("resource_changes") or []:
        acoes = _acoes(mudanca)
        if "delete" in acoes and "create" in acoes:
            conta["substitui"] += 1
        elif "delete" in acoes:
            conta["apaga"] += 1
        elif "create" in acoes:
            conta["cria"] += 1
        elif "update" in acoes:
            conta["muda"] += 1
    return conta


def le_plano(caminho: str) -> dict:
    """O plano em JSON. Levanta ValueError quando o arquivo não é um plano do Terraform."""
    try:
        with open(caminho, encoding="utf-8") as f:
            plano = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError(f"não consegui ler {caminho}: {e}") from e
    if not isinstance(plano, dict) or "format_version" not in plano:
        raise ValueError(f"{caminho} não é a saída de terraform show -json de um plano")
    if not isinstance(plano.get("resource_changes") or [], list):
        raise ValueError(f"{caminho} tem resource_changes fora do formato de lista")
    return plano


def _linha_parada(d: dict, arquivo: Path) -> str:
    """A frase para o agente que publica. Nenhuma pede nada ao dono."""
    base = f"trava: {d['acao']} {d['endereco']} ({d['tipo']})."
    if d["motivo"] == "dado":
        return (f"{base} É recurso que guarda dado, e a trava para sempre, declarado ou não. Devolva o bloco a esta "
                "PR, ou tire o recurso do Terraform sem apagar, com um bloco removed { lifecycle { destroy = false } }.")
    if d["motivo"] == "sem_permissao":
        return (f"{base} O endereço está declarado, mas o papel da publicação não apaga {d['tipo']}, e o apply sairia "
                "pela metade. Ponha a ação de apagar na política escrita de infra/github/main.tf, só nos recursos "
                "carga-mapa-*, e o tipo em APAGAVEIS_PELO_PAPEL de scripts/aws/trava_destruicao.py, na mesma PR.")
    if d["motivo"] == "substituicao":
        return (f"{base} Substituição só passa na definição de tarefa do ECS. Tire do pacote a mudança que força a "
                f"troca, ou dê nome novo ao bloco e declare o endereço antigo, {sem_indice(d['endereco'])}, em "
                f"{arquivo} (endereço, número da PR, data e motivo).")
    return (f"{base} O endereço não está declarado. Se o apagamento é o que a PR quer, declare "
            f"{sem_indice(d['endereco'])} em {arquivo}, com o número da PR, a data e o motivo em uma frase, e publique "
            "de novo.")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("uso: python3 scripts/aws/trava_destruicao.py <plano.json>", file=sys.stderr)
        return NAO_E_PLANO
    try:
        plano = le_plano(argv[0])
    except ValueError as e:
        print(f"trava: {e}", file=sys.stderr)
        return NAO_E_PLANO
    pasta = Path(argv[0]).parent
    arquivo = pasta / ARQUIVO_DECLARADOS
    try:
        declarados = le_declarados(pasta)
    except DeclaracaoInvalida as e:
        print(f"trava: {e}. Conserte o arquivo e publique de novo.", file=sys.stderr)
        return DECLARACAO_INVALIDA

    conta = resumo(plano)
    print(f"trava: o plano cria {conta['cria']}, muda {conta['muda']}, substitui {conta['substitui']} "
          f"e apaga {conta['apaga']}.")
    liberadas, paradas = classifica(plano, declarados)
    for d in liberadas:
        dec = d["declaracao"]
        print(f"trava: apaga {d['endereco']} ({d['tipo']}), declarado em {arquivo} pela PR {dec['pr']} em "
              f"{dec['data']}: {dec['motivo']}")
    if not paradas:
        print("trava: nenhum recurso destruído sem declaração, o apply pode rodar.")
        return PASSA
    print(f"trava: o plano destrói {len(paradas)} recurso(s) que não passam, e o apply não roda.", file=sys.stderr)
    for d in paradas:
        print(_linha_parada(d, arquivo), file=sys.stderr)
    return DESTROI


if __name__ == "__main__":
    sys.exit(main())
