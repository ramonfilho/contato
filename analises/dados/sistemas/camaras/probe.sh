#!/bin/sh
s="$1"
code=$(curl -s -o /dev/null -A "Mozilla/5.0" --connect-timeout 6 --max-time 12 -w "%{http_code}" "https://sapl.$s.mg.leg.br/api/parlamentares/parlamentar/?page_size=1")
echo "$s $code"
