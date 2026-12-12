"""As fontes públicas da fase 0 (método de 21/10/2026, seção 6): cada módulo lê uma fonte e grava no banco da instância.

    ibge.py     os municípios (código IBGE, nome, população, região imediata, CNPJ da prefeitura)
    receita.py  os órgãos da Receita (CNAE 8411-6/00) com telefone e e-mail, filtrados dos zips de Estabelecimentos
    tse.py      os candidatos de 2024, o papel público de cada um e os links de rede social declarados
    sapl.py     os vereadores da legislatura 2025-2028 que a câmara publica pela API do SAPL

O job que chama os quatro é contato/jobs/carga_fontes.py. Não existe um banco de fontes à parte: cada fonte grava
direto no banco da instância (municipio, orgao, pessoa e porta), com a data de leitura em forma_de_contato.lido_em e pessoa.lido_em
e a marca de onde parou em identidade_do_banco_e_ponto_de_parada_de_cada_fonte (<fonte>.ultima_data). Nenhum módulo lê CPF, título de eleitor, doação ou telefone
pessoal: as colunas nem existem no banco.
"""
