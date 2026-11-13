"""O preço mínimo de cada disputa e a saída para o lance automático da plataforma.

Entrada: o sistema (whatsapp, voz, ouvidoria, ata, redacao ou assistente), a modalidade (dispensa, ou outros para
pregão, ata de registro de preços e contrato de solução inovadora), o número de postos quando é a voz, o valor
estimado do órgão quando o aviso trouxer, e o json dos preços praticados (praticados.py) quando houver.

Processamento:
1- o preço de partida é o da planilha (planilha.py): o menor valor vendável (coluna D) e, na dispensa, nunca acima do
   teto, como a linha "Um sistema só" da planilha;
2- o mínimo nunca fica abaixo do piso de R$ 2 mil de lucro por mês (Ramon, 13/11/2026: "Cada sistema tem que deixar,
   no mínimo do mínimo 2 mil reais de lucro no caixa da empresa (já descontado tudo).");
3- a proposta inicial é o alvo da planilha: o valor por dispensa (coluna E) ou, fora dela, o máximo de mercado
   (Ramon, 13/11/2026: "sempre com alvo do maior valor possível por dispensa, e valor ainda maior por outros meios");
4- as marcas: o mínimo muito abaixo do praticado (leitura da sessão, mudável: abaixo do primeiro quartil do que as
   Câmaras já pagaram, que é o começo da faixa na planilha), o mínimo acima do valor estimado do órgão (a proposta
   acima do orçamento estimado é desclassificada, Lei 14.133, art. 59, III), o piso acima do teto da dispensa e a
   disputa sem espaço para lance (mínimo igual à proposta inicial).

Saída: o valor final mínimo que o fornecedor programa no lance automático da plataforma. Ele é sigiloso para os outros
fornecedores e para o órgão (IN SEGES/ME 67/2021, art. 9º, e IN SEGES/ME 73/2022, art. 19), e por isso não vai em
proposta, e-mail nem mensagem. O `proximo_lance` diz o lance seguinte quando alguém cobre o nosso, sem robô: quem
digita é a pessoa, ou a própria plataforma pelo lance automático.
"""
from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal

from contato.precos import praticados as mod_praticados
from contato.precos.planilha import NOMES, SISTEMAS, Planilha, carregar

MODALIDADES = ("dispensa", "outros")
# Leitura da sessão (13/11/2026), mudável: "muito abaixo do praticado" é abaixo do primeiro quartil.
REFERENCIA_PRATICADO = "p25"
CENTAVO = Decimal("0.01")


def reais(valor: Decimal | None) -> str:
    if valor is None:
        return "sem valor"
    texto = f"{Decimal(valor):,.2f}"
    return "R$ " + texto.replace(",", "_").replace(".", ",").replace("_", ".")


def calcula(sistema: str, modalidade: str, *, planilha: Planilha | None = None, postos: int | None = None,
            valor_estimado: Decimal | None = None, praticados: list[dict] | None = None,
            referencia: str = REFERENCIA_PRATICADO) -> dict:
    if sistema not in SISTEMAS:
        raise ValueError(f"sistema desconhecido: {sistema!r}. Os seis são: {', '.join(SISTEMAS)}")
    if modalidade not in MODALIDADES:
        raise ValueError(f"modalidade desconhecida: {modalidade!r}. Use dispensa ou outros")
    if postos is not None and postos < 1:
        raise ValueError("o número de postos começa em 1")
    planilha = planilha or carregar()
    piso = planilha.piso()
    marcas: list[dict] = []
    postos_uso = None
    if modalidade == "dispensa":
        if sistema == "voz":
            if postos is not None and postos > planilha.voz_postos_dispensa:
                raise ValueError(f"na dispensa a voz vende {planilha.voz_postos_dispensa} posto(s) "
                                 "(Ramon, 13/11/2026: \"um posto só\")")
            postos_uso = planilha.voz_postos_dispensa
        proposta = planilha.valor_dispensa(sistema)
        preco_planilha = min(planilha.menor_vendavel(sistema, postos_uso), planilha.teto_dispensa)
    else:
        if sistema == "voz":
            postos_uso = postos
            if postos is None:
                marcas.append({"marca": "postos_nao_informados",
                               "texto": "Sem o número de postos, vale a faixa da planilha: o mínimo com "
                                        f"{planilha.voz_postos_min} posto e a proposta com {planilha.voz_postos_max}."})
        proposta = planilha.mercado_de(sistema, postos_uso)[1]
        preco_planilha = planilha.menor_vendavel(sistema, postos_uso)
    minimo = max(preco_planilha, piso)
    if modalidade == "dispensa" and piso > planilha.teto_dispensa:
        marcas.append({"marca": "piso_acima_do_teto",
                       "texto": f"O piso ({reais(piso)}) passa do teto da dispensa ({reais(planilha.teto_dispensa)}), "
                                "e este sistema não cabe numa dispensa."})
    if minimo >= proposta:
        proposta = minimo
        marcas.append({"marca": "sem_espaco_para_lance",
                       "texto": "O mínimo é igual à proposta inicial, então o lance automático não baixa nada."})
    if valor_estimado is not None and minimo > Decimal(valor_estimado):
        marcas.append({"marca": "minimo_acima_do_estimado",
                       "texto": f"O mínimo ({reais(minimo)}) passa do valor estimado do órgão "
                                f"({reais(Decimal(valor_estimado))}), e a proposta que fica acima do orçamento "
                                "estimado é desclassificada (Lei 14.133, art. 59, III)."})
    faixa = None
    if praticados is not None:
        faixa = mod_praticados.resumo(praticados, sistema)
        if not faixa["n"]:
            marcas.append({"marca": "sem_praticado",
                           "texto": "A coleta não achou contrato de Câmara deste sistema para comparar."})
        elif sistema == "voz":
            marcas.append({"marca": "praticado_por_contrato",
                           "texto": "Na voz o praticado é o contrato inteiro, de 1 a 10 postos, e o PNCP não diz "
                                    "quantos postos cada um tem, então a comparação com o mínimo não sai."})
        elif minimo < faixa[referencia]:
            abaixo = ((1 - minimo / faixa[referencia]) * 100).quantize(Decimal("0.1"))
            marcas.append({"marca": "abaixo_do_praticado",
                           "texto": f"O mínimo ({reais(minimo)}) fica {abaixo}% abaixo do primeiro quartil do que "
                                    f"as Câmaras já pagaram ({reais(faixa[referencia])}, {faixa['n']} fornecedores). "
                                    "Dá para subir o mínimo sem sair do mercado."})
    return {
        "sistema": sistema,
        "nome": NOMES[sistema],
        "modalidade": modalidade,
        "postos": postos_uso,
        "piso": piso,
        "preco_planilha": preco_planilha,
        "proposta_inicial": proposta,
        "valor_final_minimo": minimo,
        "valor_estimado": Decimal(valor_estimado) if valor_estimado is not None else None,
        "praticado": faixa,
        "marcas": marcas,
        "planilha": f"{planilha.origem}, lida em {planilha.lida_em}",
    }


def proximo_lance(melhor: Decimal, minimo: Decimal, intervalo: Decimal = CENTAVO) -> Decimal | None:
    """O lance que cobre o melhor lance da disputa, respeitando o intervalo mínimo do aviso. None quando ele ficaria
    abaixo do nosso mínimo, e aí não se dá lance."""
    passo = max(Decimal(intervalo), CENTAVO)
    candidato = (Decimal(melhor) - passo).quantize(CENTAVO)
    return candidato if candidato >= minimo else None


def texto(resultado: dict) -> str:
    """O bloco que a pessoa lê antes de cadastrar a proposta na plataforma."""
    linhas = [
        f"{resultado['nome']}, {'dispensa' if resultado['modalidade'] == 'dispensa' else 'pregão, ata ou CPSI'}"
        + (f", {resultado['postos']} posto(s)" if resultado["postos"] else ""),
        f"1- Proposta inicial: {reais(resultado['proposta_inicial'])} por ano.",
        (f"2- Valor final mínimo do lance automático: {reais(resultado['valor_final_minimo'])} por ano. É sigiloso "
         "(IN SEGES/ME 67/2021, art. 9º) e não vai em proposta, e-mail nem mensagem."),
        "3- Intervalo mínimo entre lances: o que o aviso da disputa fixar.",
        (f"4- Piso de R$ 2 mil de lucro por mês: {reais(resultado['piso'])} por ano. Preço da planilha: "
         f"{reais(resultado['preco_planilha'])}."),
    ]
    faixa = resultado.get("praticado")
    if faixa and faixa["n"]:
        linhas.append(f"5- Praticado pelas Câmaras ({faixa['n']} fornecedores): de {reais(faixa['minimo'])} a "
                      f"{reais(faixa['maximo'])}, com primeiro quartil de {reais(faixa['p25'])} e mediana de "
                      f"{reais(faixa['mediana'])}.")
    for marca in resultado["marcas"]:
        linhas.append(f"Marca: {marca['texto']}")
    return "\n".join(linhas)


def _json(valor):
    return str(valor) if isinstance(valor, Decimal) else valor


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contato.precos.lance", description=__doc__.splitlines()[0])
    parser.add_argument("--sistema", choices=SISTEMAS)
    parser.add_argument("--todos", action="store_true", help="os seis sistemas na modalidade escolhida")
    parser.add_argument("--modalidade", choices=MODALIDADES, required=True)
    parser.add_argument("--postos", type=int)
    parser.add_argument("--estimado", type=Decimal, help="valor estimado do órgão, por ano")
    parser.add_argument("--praticados", help="json gravado por python -m contato.precos.praticados coletar")
    parser.add_argument("--melhor", type=Decimal, help="melhor lance que a disputa mostra agora")
    parser.add_argument("--intervalo", type=Decimal, default=CENTAVO, help="intervalo mínimo do aviso")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not args.todos and not args.sistema:
        parser.error("diga --sistema ou --todos")
    linhas = mod_praticados.carregar(args.praticados) if args.praticados else None
    sistemas = SISTEMAS if args.todos else (args.sistema,)
    resultados = [calcula(s, args.modalidade, postos=args.postos if s == "voz" else None,
                          valor_estimado=args.estimado, praticados=linhas) for s in sistemas]
    if args.melhor is not None:
        for resultado in resultados:
            lance = proximo_lance(args.melhor, resultado["valor_final_minimo"], args.intervalo)
            resultado["proximo_lance"] = lance
    if args.json:
        print(json.dumps(resultados, ensure_ascii=False, indent=1, default=_json))
        return 0
    for resultado in resultados:
        print(texto(resultado))
        if "proximo_lance" in resultado:
            lance = resultado["proximo_lance"]
            print(f"Próximo lance: {reais(lance)}." if lance is not None
                  else "Próximo lance: nenhum, porque cobrir o melhor lance passaria do nosso mínimo.")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
