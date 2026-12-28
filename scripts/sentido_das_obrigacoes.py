"""Calcula no Mac os sinais de sentido das obrigações que ainda não têm, para a procura direta (contato/leis_procura.py, migração 0071, 28/12/2026).

Para que serve: a obrigação lida só é achada pelo sentido depois que tem os 768 sinais. Quem roda é a mesma pessoa que roda a leitura nova da lei, e antes de refazer o pacote.
Entrada: o banco do Mac e o modelo intfloat/multilingual-e5-base, o mesmo da função do sentido no ar. Precisa de torch e transformers. Não gasta nada na nuvem.
O que acontece: o vetor de cada obrigação menos a média de todas vira um sinal por número. A média sai de todas as obrigações, e por isso as que já têm sinais são refeitas junto.
Saída: a coluna sentido preenchida. Depois: python -m contato.leis_do_pacote --banco URL
    python scripts/sentido_das_obrigacoes.py --banco URL
"""
import argparse

import psycopg
import torch
from transformers import AutoModel, AutoTokenizer

MODELO = "intfloat/multilingual-e5-base"


def main() -> None:
    pai = argparse.ArgumentParser()
    pai.add_argument("--banco", required=True)
    pai.add_argument("--modelo", default=MODELO, help="o nome ou a pasta do modelo")
    a = pai.parse_args()
    onde = "mps" if torch.backends.mps.is_available() else "cpu"
    corta, modelo = AutoTokenizer.from_pretrained(a.modelo), AutoModel.from_pretrained(a.modelo).eval().to(onde)
    with psycopg.connect(a.banco) as con:
        linhas = con.execute("SELECT o.id, 'passage: ' || l.nome || '. ' || o.obriga || ' Vale: ' || o.quando FROM obrigacao_da_lei o JOIN lei_guardada l ON l.chave = o.lei ORDER BY length(o.obriga)").fetchall()
        partes = []
        for i in range(0, len(linhas), 64):
            e = corta([x[1] for x in linhas[i:i + 64]], padding=True, truncation=True, max_length=512, return_tensors="pt").to(onde)
            with torch.no_grad():
                saida = modelo(**e).last_hidden_state
            mascara = e["attention_mask"][..., None]
            partes.append(torch.nn.functional.normalize((saida * mascara).sum(1) / mascara.sum(1), dim=-1).float().cpu())
        vetores = torch.cat(partes)
        sinais = (vetores > vetores.mean(0)).int().tolist()
        with con.cursor() as cur:
            cur.executemany("UPDATE obrigacao_da_lei SET sentido = %s::text::bit(768) WHERE id = %s", [("".join(map(str, s)), x[0]) for s, x in zip(sinais, linhas, strict=True)])
    print(len(linhas), "obrigações com sinais")


if __name__ == "__main__":
    main()
