"""O mapa dos bancos (contato/bancos.toml) acompanha o código (Decisão 162, 23/12/2026).

Para que serve: a PR que cria banco ou tabela sem a linha do mapa reprova, para ninguém criar banco repetido nem tabela
desnecessária, e para ficar escrito quais bancos são compartilhados entre sistemas.

Entrada: o mapa, as duas pastas de migração aplicadas num banco novo, os recursos do Terraform e as instâncias.
O que acontece: cada tabela que as migrações deixam no banco precisa de um bloco [[tabela]], cada recurso de banco do
Terraform e cada instância com banco_url precisam de um bloco [[banco]], e a linha nova diz por que nada do que existia servia.
Saída: a lista do que falta, com o que escrever. O CRM mora em outro repositório, e a lista dele não é conferida aqui.
"""
import copy
import re
import tomllib
from pathlib import Path

import pytest

from contato import db
from contato.lambdas import compras_banco
from tests import migracoes_reservadas

RAIZ = Path(__file__).resolve().parents[1]
MAPA = RAIZ / "contato" / "bancos.toml"
SISTEMAS = {"captacao", "sisc", "crm", "testes", "pesquisa", "partido"}
# A última migração de cada banco no dia em que o mapa nasceu. Só tabela criada até ela leva antes_do_mapa = true.
ULTIMA_ANTES_DO_MAPA = {"contato-venda": 32, "compras-piloto": 42}
BANCOS_ANTES_DO_MAPA = {
    "contato-venda", "compras-piloto", "crm", "partido", "contato_teste", "copia_local_de_contratos", "crm_local", "venda_antigo"}
CRIADAS_PELO_DB = {"schema_version", "meta", "identidade_do_banco_e_ponto_de_parada_de_cada_fonte"}
RECURSOS_DE_BANCO = re.compile(
    r'^\s*resource\s+"(aws_(?:db_instance|rds_cluster|dynamodb_table|redshift\w*_(?:cluster|namespace)|docdb_cluster|neptune_cluster'
    r'|opensearch_domain|opensearchserverless_collection|elasticache_\w+|memorydb_cluster|timestreamwrite_database|s3tables_table_bucket'
    r'|keyspaces_table|lightsail_database))"\s+"([^"]+)"', re.MULTILINE)
TAMANHO_MINIMO_DO_MOTIVO = 30


def ler_mapa() -> dict:
    return tomllib.loads(MAPA.read_text(encoding="utf-8"))


def faltas_das_tabelas(mapa: dict, banco: str, no_banco: list[str]) -> list[str]:
    """O que separa as tabelas que as migrações criam das que o mapa lista para aquele banco."""
    no_mapa = {t["nome"] for t in mapa["tabela"] if t["banco"] == banco}
    return ([f"a tabela {n} do banco {banco} não tem linha em contato/bancos.toml. Leia o mapa, veja se uma tabela existente "
             "serve e, se nenhuma servir, acrescente o bloco [[tabela]] com por_que_nova e tabelas_conferidas" for n in sorted(set(no_banco) - no_mapa)]
            + [f"o mapa lista {n} no banco {banco}, e as migrações não a criam: tire a linha" for n in sorted(no_mapa - set(no_banco))])


def faltas_dos_bancos(mapa: dict, terraform: str, instancias: dict[str, dict]) -> list[str]:
    """Os bancos do Terraform e das instâncias que não têm ficha, e as fichas que apontam recurso que não existe."""
    recursos = {f"{tipo}.{nome}" for tipo, nome in RECURSOS_DE_BANCO.findall(terraform)}
    fichados = {b["recurso_terraform"] for b in mapa["banco"] if "recurso_terraform" in b}
    com_banco = {nome for nome, dados in instancias.items() if "banco_url" in dados.get("segredos", {})}
    das_instancias = {b["instancia"] for b in mapa["banco"] if "instancia" in b}
    return ([f"o banco {r} do Terraform não tem ficha em contato/bancos.toml" for r in sorted(recursos - fichados)]
            + [f"o mapa aponta {r}, que não está no Terraform" for r in sorted(fichados - recursos)]
            + [f"a instância {i} tem banco_url e nenhum [[banco]] com instancia = \"{i}\"" for i in sorted(com_banco - das_instancias)])


def faltas_da_forma(mapa: dict, criadas_antes=lambda banco, nome: True) -> list[str]:
    """As linhas incompletas: campo que falta, motivo vazio, tabela conferida que não existe e compartilhado que não bate."""
    faltas = []
    bancos = {b["nome"]: b for b in mapa["banco"]}
    todas = [f"{t['banco']}.{t['nome']}" for t in mapa["tabela"]]
    if len(bancos) != len(mapa["banco"]):
        faltas.append("há banco repetido no mapa")
    faltas += [f"{n} aparece {todas.count(n)} vezes" for n in sorted(set(todas)) if todas.count(n) > 1]

    def texto(ficha, quem, *campos):
        faltas.extend(f"{quem} sem {c}" for c in campos if not str(ficha.get(c, "")).strip())

    def novidade(ficha, quem, motivo, lista, existentes, pode_ser_antiga):
        if ficha.get("antes_do_mapa"):
            if not pode_ser_antiga:
                faltas.append(f"{quem} nasceu depois do mapa e não pode levar antes_do_mapa: escreva {motivo} e {lista}")
            return
        if len(str(ficha.get(motivo, "")).strip()) < TAMANHO_MINIMO_DO_MOTIVO:
            faltas.append(f"{quem} sem {motivo}: diga por que nada do que já existe servia (pelo menos {TAMANHO_MINIMO_DO_MOTIVO} letras)")
        if not ficha.get(lista):
            faltas.append(f"{quem} sem {lista}: diga o que você olhou antes de criar")
        faltas.extend(f"{quem} diz que conferiu {c}, que não é outro item do mapa" for c in ficha.get(lista, []) if c not in existentes)

    def sistemas(ficha, quem):
        for campo in ("grava", "le"):
            if not isinstance(ficha.get(campo), list):
                faltas.append(f"{quem} sem {campo}")
            else:
                faltas.extend(f"{quem} cita o sistema {s}, que não é conhecido" for s in ficha[campo] if s not in SISTEMAS)

    for b in mapa["banco"]:
        quem = f"o banco {b['nome']}"
        texto(b, quem, "sistema", "para_que", "onde", "criado_por")
        sistemas(b, quem)
        novidade(b, quem, "por_que_novo", "bancos_conferidos", set(bancos) - {b["nome"]}, b["nome"] in BANCOS_ANTES_DO_MAPA)
        usam = {s for t in mapa["tabela"] if t["banco"] == b["nome"] for s in t.get("grava", []) + t.get("le", [])}
        usam |= set(b.get("grava", [])) | set(b.get("le", []))
        if b.get("compartilhado") is not (len(usam) > 1):
            faltas.append(f"{quem} é usado por {sorted(usam)}, e compartilhado está {b.get('compartilhado')}")
    for t in mapa["tabela"]:
        quem = f"a tabela {t['banco']}.{t['nome']}"
        if t["banco"] not in bancos:
            faltas.append(f"{quem} está num banco sem ficha")
        texto(t, quem, "para_que", "por_que_nova")
        sistemas(t, quem)
        nome = f"{t['banco']}.{t['nome']}"
        novidade(t, quem, "por_que_nova", "tabelas_conferidas", set(todas) - {nome}, criadas_antes(t["banco"], t["nome"]))
        if "copia_de" in t and t["copia_de"] not in todas:
            faltas.append(f"{quem} diz ser cópia de {t['copia_de']}, que não está no mapa")
    return faltas


def criada_antes_do_mapa(banco: str, nome: str) -> bool:
    """Se a tabela já aparecia nas migrações até a do dia do mapa. O banco sem migração daqui (o CRM) não é conferido."""
    ultima = ULTIMA_ANTES_DO_MAPA.get(banco)
    if ultima is None or nome in CRIADAS_PELO_DB:
        return True
    pasta = db.PASTA_MIGRACOES if banco == "contato-venda" else compras_banco.PASTA
    criacao = re.compile(rf"(?:CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?|RENAME\s+TO\s+){re.escape(nome)}\b", re.IGNORECASE)
    return any(int(a.name[:4]) <= ultima and criacao.search(a.read_text(encoding="utf-8")) for a in pasta.glob("*.sql"))


@pytest.mark.parametrize("banco, instancia, pasta", [
    ("contato-venda", "venda", db.PASTA_MIGRACOES), ("compras-piloto", "compras", compras_banco.PASTA)])
def test_toda_tabela_das_migracoes_esta_no_mapa(banco, instancia, pasta, novo_banco_url):
    con = db.conectar(instancia, novo_banco_url(), pasta_migracoes=pasta)
    try:
        faltas = faltas_das_tabelas(ler_mapa(), banco, db.tabelas(con))
    finally:
        con.close()
    assert not faltas, "\n".join(faltas)


def test_todo_banco_do_terraform_e_das_instancias_esta_no_mapa():
    terraform = "\n".join(a.read_text(encoding="utf-8") for a in sorted(RAIZ.rglob("*.tf")) if ".terraform" not in a.parts)
    instancias = {}
    for arquivo in (RAIZ / "instancias").glob("*.toml"):
        instancias[arquivo.stem] = tomllib.loads(arquivo.read_text(encoding="utf-8"))
    faltas = faltas_dos_bancos(ler_mapa(), terraform, instancias)
    assert not faltas, "\n".join(faltas)


# As tabelas que subiram antes dos pacotes que as usam (migrações 0059 a 0068, 27/12/2026). A linha de cada uma já diz o arquivo que vem com o pacote. Quem traz o arquivo não mexe aqui.
ESPERA_O_PACOTE = {"troca_do_item", "intencao_de_registro_de_precos", "consulta_as_intencoes", "registro_de_acesso", "codigo_da_senha", "fim_do_teste", "ficha_da_compra", "arquivo_da_liberacao", "consulta_a_empresa", "dotacao_do_orcamento", "passado_da_compra",
                   "complemento_do_pedido", "lote_das_compras_por_item", "compra_do_item", "palavra_das_compras"}


def test_toda_linha_do_mapa_esta_completa():
    mapa = ler_mapa()
    faltas = faltas_da_forma(mapa, criada_antes_do_mapa)
    faltas += [f"{t['nome']} aponta {c}, que não existe" for t in mapa["tabela"] for c in t.get("codigo", []) if not (RAIZ / c).is_file() and t["nome"] not in ESPERA_O_PACOTE]
    faltas += [f"{b['nome']} aponta {b['migracoes']}, que não existe" for b in mapa["banco"] if "migracoes" in b and not (RAIZ / b["migracoes"]).is_dir()]
    assert not faltas, "\n".join(faltas)


# As provas de que o teste barra. Cada uma muda uma cópia do mapa e confere a falta que aparece.

NOVA = {"banco": "compras-piloto", "nome": "anexo_de_prova", "para_que": "Prova.", "grava": ["sisc"], "le": ["sisc"]}


def test_a_migracao_que_cria_tabela_sem_linha_reprova(novo_banco_url, tmp_path):
    import shutil

    pasta = tmp_path / "migracoes"
    shutil.copytree(compras_banco.PASTA, pasta)
    migracoes_reservadas.completar(pasta)
    ultima = max(int(a.name[:4]) for a in pasta.glob("*.sql"))
    (pasta / f"{ultima + 1:04d}_anexo_de_prova.sql").write_text("CREATE TABLE anexo_de_prova (id INTEGER PRIMARY KEY);\n", encoding="utf-8")
    con = db.conectar("compras", novo_banco_url(), pasta_migracoes=pasta)
    try:
        tabelas = db.tabelas(con)
    finally:
        con.close()
    faltas = faltas_das_tabelas(ler_mapa(), "compras-piloto", tabelas)
    assert len(faltas) == 1 and "a tabela anexo_de_prova do banco compras-piloto não tem linha" in faltas[0]


def test_a_linha_nova_sem_o_motivo_ou_com_a_marca_de_antiga_reprova():
    mapa = ler_mapa()
    mapa["tabela"].append(copy.deepcopy(NOVA))
    faltas = "\n".join(faltas_da_forma(mapa, criada_antes_do_mapa))
    assert "anexo_de_prova sem por_que_nova" in faltas and "sem tabelas_conferidas" in faltas
    mapa["tabela"][-1].update(por_que_nova="Já existia.", antes_do_mapa=True)
    assert "não pode levar antes_do_mapa" in "\n".join(faltas_da_forma(mapa, criada_antes_do_mapa))


def test_a_linha_nova_completa_passa_e_a_conferida_inventada_reprova():
    mapa = ler_mapa()
    mapa["tabela"].append({**NOVA, "por_que_nova": "A documento_da_compra guarda só arquivo publicado no portal.",
                           "tabelas_conferidas": ["compras-piloto.documento_da_compra"]})
    assert faltas_da_forma(mapa, criada_antes_do_mapa) == []
    mapa["tabela"][-1]["tabelas_conferidas"] = ["compras-piloto.tabela_inventada"]
    assert "que não é outro item do mapa" in "\n".join(faltas_da_forma(mapa, criada_antes_do_mapa))


def test_o_banco_novo_sem_ficha_reprova():
    terraform = 'resource "aws_db_instance" "compras_piloto" {\n}\nresource "aws_dynamodb_table" "novo" {\n}\n'
    faltas = faltas_dos_bancos(ler_mapa(), terraform, {"nova": {"segredos": {"banco_url": "X"}}})
    assert len(faltas) == 2 and "aws_dynamodb_table.novo" in faltas[0] and "a instância nova" in faltas[1]


def test_o_banco_que_outro_sistema_passa_a_ler_precisa_dizer_que_e_compartilhado():
    mapa = ler_mapa()
    next(t for t in mapa["tabela"] if t["banco"] == "compras-piloto" and t["nome"] == "norma")["le"].append("captacao")
    assert "o banco compras-piloto é usado por ['captacao', 'sisc'], e compartilhado está False" in faltas_da_forma(mapa, criada_antes_do_mapa)
