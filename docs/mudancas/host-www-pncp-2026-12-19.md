## Sem tag, 19/12/2026 (branch host-www-pncp-2026-12-19)

- As chamadas de API ao PNCP passam a usar `https://www.pncp.gov.br`. O host sem `www` devolve um certificado só do
  `www.pncp.gov.br` (medido em 19/12/2026: subject CN=www.pncp.gov.br, SAN só www.pncp.gov.br), e a conferência do
  certificado, que fica sempre ligada, recusava com "Hostname mismatch". Os links de página para pessoa (`/app/...`)
  ficam como estão. O teste `tests/test_host_do_pncp.py` reprova qualquer rota de API sem o `www`.
