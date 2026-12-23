"""A gravação do dado de teste no banco do piloto (22/12/2026, Decisão 84): a compra com chave TESTE-.

Entrada: a chave (tem de começar com TESTE-) e, se quiser, o objeto.
Processamento: grava uma compra de teste em compra_publicada_do_orgao, de origem busca_fora (nunca entra na lista de Contagem),
sem tocar o estado de leitura do portal nem a lista de órgãos. O documento e o texto dela saem pelas operações de sempre
(documentos_da_compra.gravar e gravar_texto), que aceitam qualquer compra que exista.
A chave TESTE-<cnpj>-1-<sequencial>-<ano> aponta uma compra real do portal: a leitura de imagem (contato/leitura_de_imagem.py) baixa de lá
o arquivo que estiver na fila com essa chave (23/12/2026).
Saída: a chave e se gravou. Quem apaga é apagar_dado_de_teste (migração 0037), pelo marcador TESTE- da chave."""
from __future__ import annotations

from contato import db

PREFIXO = "TESTE-"
CNPJ_DE_TESTE = "00000000000000"


class EntradaInvalida(ValueError):
    pass


def gravar_compra(con: db.Conexao, chave: str, objeto: str = "Compra de teste da prova no ar (pode apagar)") -> dict:
    if not isinstance(chave, str) or not chave.startswith(PREFIXO) or not 8 <= len(chave) <= 60 or not chave.replace("-", "").isalnum():
        raise EntradaInvalida(f"a chave de teste começa com {PREFIXO}, tem de 8 a 60 caracteres e só letras, números e hífen")
    if not isinstance(objeto, str) or not 1 <= len(objeto) <= 300:
        raise EntradaInvalida("objeto tem de ser um texto de 1 a 300 caracteres")
    agora = db.agora_iso()
    with db.escrever(con):
        if con.execute("SELECT 1 FROM compra_publicada_do_orgao WHERE chave_origem = %s", (chave,)).fetchone():
            return {"chave_compra": chave, "gravada": False}
        con.execute(
            "INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, unidade, ano_da_compra, numero_da_compra, objeto, situacao, "
            "publicada_em, link_do_portal, lido_em, atualizado_em, origem, esfera, uf) "
            "VALUES (%s, %s, 'Unidade de teste', 2026, '0', %s, 'Divulgada', '2026-12-22', 'https://portal.invalid/teste', %s, %s, "
            "'busca_fora', 'estadual', 'MG')", (chave, CNPJ_DE_TESTE, objeto, agora, agora))
    return {"chave_compra": chave, "gravada": True}
