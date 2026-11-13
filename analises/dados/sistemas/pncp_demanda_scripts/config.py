BASE='/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/downloads_sistemas/pncp_demanda'
# group -> list of (label, query sent to API, strict regex on normalized text)
GROUPS={
 'transito':[
  ('educacao para o transito','"educacao para o transito"',r'educa\w*\W+(?:\w+\W+){0,2}transito'),
  ('educacao no transito','"educacao no transito"',r'educa\w*\W+(?:\w+\W+){0,2}transito'),
  ('cidade mirim','cidade mirim',r'cidade\W+mirim'),
  ('minicidade','minicidade',r'mini\W?cidade'),
  ('transito mirim','"transito mirim"',r'transito\W+mirim'),
  ('transitolandia','transitolandia',r'transito\W?landia'),
  ('escolinha de transito (extra)','"escolinha de transito"',r'escolinha\W+(?:\w+\W+){0,2}transito'),
 ],
 'oftalmologia':[
  ('catarata','catarata',r'catarata'),
  ('facoemulsificacao','facoemulsificacao',r'faco\w*emulsifica|facoemulsifica'),
  ('oftalmolog','oftalmologia',r'oftalmolog'),
  ('oculos','oculos',r'\boculos\b'),
  ('armacoes','armacoes',r'arma[cç][aoõ]\w*'),
 ],
 'satisfacao':[
  ('pesquisa de satisfacao','"pesquisa de satisfacao"',r'pesquisa\W+(?:\w+\W+){0,1}satisfacao'),
  ('ouvidoria','ouvidoria',r'ouvidoria'),
  ('ouvidoria digital','"ouvidoria digital"',r'ouvidoria\W+digital'),
 ],
 'atendimento':[
  ('chatbot','chatbot',r'chat\W?bot'),
  ('whatsapp','whatsapp',r'whats\W?app'),
  ('atendimento virtual','"atendimento virtual"',r'atendimento\W+virtual'),
  ('assistente virtual','"assistente virtual"',r'assistente\W+virtual'),
 ],
 'sistemas':[
  ('licenciamento de software','"licenciamento de software"',r'licenciamento\W+(?:\w+\W+){0,1}software'),
  ('sistema de gestao','"sistema de gestao"',r'sistemas?\W+(?:\w+\W+){0,1}gestao'),
  ('software de gestao','"software de gestao"',r'software\W+(?:\w+\W+){0,1}gestao'),
  ('locacao de software','"locacao de software"',r'locacao\W+(?:\w+\W+){0,1}software'),
  ('plataforma digital','"plataforma digital"',r'plataformas?\W+digita'),
 ],
}
TIPOS=['edital','contrato','ata']
import re,unicodedata
def norm(s):
    s=unicodedata.normalize('NFKD',s or '')
    return ''.join(c for c in s if not unicodedata.combining(c)).lower()
def slug(s): return re.sub(r'[^a-z0-9]+','_',norm(s)).strip('_')
