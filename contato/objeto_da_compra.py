"""O objeto da compra sem o texto que o portal e o edital repetem em quase toda compra (24/12/2026).

Para que serve: o objeto publicado traz a etiqueta do portal, o preâmbulo do edital e fórmulas como "REGISTRO DE PREÇOS PARA FUTURA E EVENTUAL
AQUISIÇÃO DE" e "conforme condições, quantidades e exigências estabelecidas no edital". Esse texto não diz o que foi comprado, e deixa compras de
assuntos diferentes com vetores de sentido parecidos.
Quem usa: contato/base_de_leitura.py (o objeto que o modelo lê começa depois do preâmbulo) e contato/vetor_de_sentido.py (o segundo vetor de cada compra).
Como se prova: tests/test_juiz_da_base_de_leitura.py (sem_preambulo) e tests/test_segundo_vetor.py (sem_texto_padrao).

Entrada: o objeto, como o portal publicou.
O que acontece: cada regra só tira texto quando sobra do outro lado o que a compra comprou.
Saída: o texto que ficou. Nada aqui conhece a cidade nem lê o banco.
"""
from __future__ import annotations

import re

ETIQUETA_DO_OBJETO = re.compile(r"^\[[^\]]*\]\s*-\s*")  # "[Portal de Compras Públicas] - ", que a republicação às vezes perde

# O preâmbulo do edital que o órgão publica no lugar do objeto: "A Prefeitura torna pública a abertura do Processo número 061/2024 [...]. O objeto da
# presente licitação é: Contratação de [...]", ou "CONCORRÊNCIA ELETRÔNICA N. 008/2026 PROCESSO N. 054/2026 OBJETO IMPLANTAÇÃO DA PISTA [...]".
_SINAL_DE_PREAMBULO = re.compile(r"\btorna(?:-se)? p[úu]blic|\bpre[âa]mbulo\b|\b(?:processo|edital|preg[ãa]o|concorr[êe]ncia|dispensa|chamada p[úu]blica)\b[^.;:]{0,40}?"
                                 r"\bn(?:[º°.o]|[úu]mero)", re.IGNORECASE)
_MARCADOR_DO_OBJETO = re.compile(
    r"\bobjeto\s*:\s*"
    r"|(?<!cujo )(?<!cujo o )(?-i:\bOBJETO\s+(?=[A-ZÀ-Ú]{4}))"
    r"|\bobjeto\s+d[aoe]\w*\s+[^.;:]{0,60}?\b(?:é|s[ãa]o)\b\s*:?\s*"
    r"|\b(?:constitui|tem|tendo)\s+(?:por\s+|como\s+)?objeto\s+(?:d[aoe]\w*\s+(?:presente\s+)?\w+\s+)?", re.IGNORECASE)
MINIMO_DEPOIS_DO_PREAMBULO = 20          # com menos caracteres que isso depois do marcador, o texto fica inteiro

# As fórmulas de abertura, uma atrás da outra: registro de preços, futura e eventual, contratação de empresa especializada, prestação de serviços de,
# fornecimento de, aquisição de.
_ABERTURA = re.compile(
    r"^(?:\W*(?:"
    r"assunto\s*:"
    r"|registro\s+de\s+pre[çc]os?(?:\s*,?\s*(?:para|visando))?(?:\s+[aà]\b)?"
    r"|(?:futuras?|eventua(?:l|is))(?:\s*(?:,|e|e/ou|ou)\s*(?:futuras?|eventua(?:l|is)))*"
    r"|contrata[çc][ãa]o(?:\s+(?:direta|emergencial))?(?:\s*,?\s*(?:por|mediante)\s+(?:inexigibilidade|dispensa)(?:\s+de\s+licita[çc][ãa]o)?)?(?:\s*,)?(?:\s+d[aeo]s?\b)?"
    r"|(?:pessoas?\s+jur[íi]dicas?|empresas?(?:\(s\))?)(?:\s+especializadas?(?:\(s\))?)?(?:\s+(?:n[ao]s?|em|para|de)\b)?"
    r"|presta[çc][ãa]o\s+d[eo]s?\s+servi[çc]os?(?:\s+(?:de|para)\b)?"
    r"|(?:fornecimento|aquisi[çc][ãa]o)\s+d[aeo]s?\b"
    r")\s*)+", re.IGNORECASE)
# A fórmula de fecho: "conforme condições, quantidades e exigências estabelecidas no edital e seus anexos". Só no fim do texto, porque no meio dele a
# mesma palavra apresenta os itens.
_FECHO = re.compile(
    r"[\s,;.]*\b(?:conforme|de\s+acordo\s+com|nos\s+termos|segundo)\s+(?:d?[aeo]s?\s+)?(?:demais\s+)?"
    r"(?:condi[çc][õo]es|quantidades|quantitativos|especifica[çc](?:[ãa]o|[õo]es)|exig[êe]ncias|descri[çc](?:[ãa]o|[õo]es)|termos?|edital|aviso|anexos?|artigo|art\.|lei)"
    r"\b.{0,250}$", re.IGNORECASE)
_PALAVRA = re.compile(r"[^\W\d_]{3,}")
MINIMO_DE_PALAVRAS = 2                   # a regra que deixaria menos palavras que isso não vale


def sem_preambulo(texto: str) -> str:
    """O texto a partir do que a compra comprou. Só corta quando há marcador do objeto e o que vem antes dele é nada, a etiqueta do portal ou um
    preâmbulo (torna público, número do processo ou do edital). O texto que fala em objeto no meio da descrição fica inteiro."""
    achado = _MARCADOR_DO_OBJETO.search(texto)
    if achado is None or len(texto) - achado.end() < MINIMO_DEPOIS_DO_PREAMBULO:
        return texto
    antes = ETIQUETA_DO_OBJETO.sub("", texto[:achado.start()]).strip()
    return texto[achado.end():] if not antes or _SINAL_DE_PREAMBULO.search(antes) else texto


def sem_texto_padrao(objeto: str | None) -> str:
    """Só o que a compra comprou, em minúsculas: sem a etiqueta do portal, o preâmbulo, as fórmulas de abertura e a de fecho. Metade dos objetos vem em
    MAIÚSCULAS, que o modelo de vetores lê como palavras diferentes das que o servidor escreve."""
    texto = " ".join((objeto or "").split())
    fica = ETIQUETA_DO_OBJETO.sub("", sem_preambulo(texto))
    for regra in (_FECHO, _ABERTURA):
        sem = regra.sub("", fica)
        if len(_PALAVRA.findall(sem)) >= MINIMO_DE_PALAVRAS:
            fica = sem
    return (fica.strip(" .,;:-–") or texto).lower()
