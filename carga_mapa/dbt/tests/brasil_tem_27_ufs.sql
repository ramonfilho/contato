-- O teste falha (devolve uma linha) enquanto a carga não tiver as 27 UFs.
select count(*) as ufs
from {{ ref('cobertura_uf') }}
having count(*) <> 27
