## Sem tag, 18/12/2026 (branch interface-da-tela-do-piloto-2026-12-18)

**A tela do piloto de compras ganha a aparência e a experiência de uso da Bring Data.** Parte da branch `tela-do-piloto-2026-12-18` (PR 158). A tela continua servida pelo Python, sem banco nesta etapa: o plano anual vem de 580 itens de exemplo, inventados (`contato/tela_exemplo.py`), e a faixa "Dados de exemplo" aparece em toda página de dados.

- Aparência: componentes do `@govbr-ds/core` 3.7.0 (MIT, só o CSS dos componentes usados, 92 KB, sem o JavaScript do pacote), tema da Bring Data em `tema-bring.css` (só variáveis), fonte Sora e logos do site das prefeituras. Tudo servido em `/static/` pela própria tela, com política de conteúdo que só aceita arquivos do próprio site.
- Páginas: login, início (cascata), painel do plano anual (quatro números, filtros na URL, tabela com 25 linhas por página, ordenação, situação em etiqueta de ícone e palavra), detalhe da compra, busca geral, relatório de custo de IA (só o perfil central) e planilha (CSV) do painel e do custo.
- Estados: carregando (linhas-esqueleto), vazio por filtro, vazio sem dados e erro com "Tentar de novo". No celular a tabela vira cartões.
- Movimento só em transform e opacity, e desligado com a preferência de movimento reduzido.
- Acesso: quem é de secretaria tem o filtro de secretaria travado pelo acesso (a URL não muda), e item de outra secretaria dá o mesmo 404 do item que não existe. Sistema que não está pronto não aparece no menu. Gráficos ficam fora.
- Prova: `tests/test_tela_do_piloto.py` (18 casos), axe-core 4.10.2 sem violação A e AA em 11 telas, sem rolagem lateral em 320 px (`scripts/imagens_da_tela.py`).

**O que não muda:** Terraform, permissão da AWS, o site no ar, DNS e Cloudflare.
