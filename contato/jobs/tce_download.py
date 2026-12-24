"""A visita diária ao portal do Tribunal de Contas de Minas pela aba do Safari, no Mac (sem modelo de linguagem).

    python -m contato.jobs.tce_download --instancia venda            a rodada do launchd (scripts/rodada.sh)
    python -m contato.jobs.tce_download --instancia venda --situacao só mostra o estado local

O portal de dados abertos (https://dadosabertos.tce.mg.gov.br/) só entrega o arquivo depois do teste de robô da
entrada, que no Safari passou sozinho nas entradas medidas em 10/12 e 11/12/2026. O programa abre a aba na janela de
trabalho minimizada (o id vem do janelas.json do empregabilidade), espera o quadro "AUTENTICANDO" sumir e chega à tela
do pacote "Todos Municípios" pelo caminho de uma pessoa.

A visita é diária. Palavras do Ramon em 16/12/2026: "download diário. Contrato que entrou num dia tem que aparecer no
outro, no máximo." O portal entrega um pacote por ano, e o programa olha os cinco anos e baixa só o que mudou:
1- em cada ano, do corrente até 2022, ele clica em Baixar na linha de Contratos com o salvamento segurado, e o clique só
   gera o endereço do pacote. A página não mostra a data do pacote. Ela mostra a quantidade de arquivos e o tamanho, e
   o endereço termina no número do pacote.
2- quando os três são os do último pacote baixado, o pacote é o mesmo, e nada é baixado.
3- quando um deles mudou, a própria página busca o pacote, e o de Órgão do mesmo ano vem junto, porque é dele que saem o
   nome e o tipo do órgão de cada contrato. O pacote gerado de novo com o mesmo conteúdo não vai para a nuvem.
Os anos antigos entram na visita porque também mudam: em 11/12/2026 os pacotes de 2022 a 2024 tinham sido gerados de
novo em novembro, com até 11 cidades atualizadas naquele mês em cada um.

O Safari minimizado não grava na pasta Downloads, então a própria página busca o arquivo com o token dela, e o programa
lê o arquivo da memória da página em pedaços. O token nunca sai da página: o programa só guarda o endereço sem os
parâmetros.

Regra dura do teste de robô. O programa só espera, até 60 segundos, o quadro sumir sozinho. Ele nunca clica no quadro,
nunca lê o que há dentro dele e nunca tenta de novo no mesmo dia. Se o quadro fica, ou volta no meio da rodada, a aba
fica parada nesse ponto, a situação vira "parou_no_teste_de_robo" e o aviso é gravado. A rodada de outro dia só lê a
aba: com o quadro na tela ela sai sem tocar em nada, e sem o quadro a visita começa dali.

A exceção é a caixa vazia (Ramon, 23/12/2026, Decisão 154: "154, sim."). Em 23/12/2026 a página do teste, que fica em
outro servidor do Tribunal, não carregou, e a caixa "AUTENTICANDO" ficou sem teste nenhum para alguém resolver. Nesse
caso a situação vira "caixa_do_teste_vazia", e a primeira rodada do dia seguinte abre o portal de novo, uma vez, se a
caixa continuar vazia por mais 60 segundos. Essa abertura é a entrada do dia, e nunca há duas. Para saber que a caixa
está vazia o programa só confere se o quadro ainda está na página em branco em que ele nasce. Quando o teste carrega,
o navegador não deixa esta página ver nada dele, e a caixa conta como teste na tela.
Recusa do site (403, 429 ou a página "Request Rejected") para a rodada na hora, e nenhuma rodada tenta de novo até
alguém liberar com --libera.

Ritmo de gente: um pedido por vez, pausa de 5 a 7 segundos entre os passos, uma entrada no portal por dia. Os outros
horários do dia só entram quando a entrada ainda não aconteceu, e só continuam a rodada que o limite de tempo cortou.

Foco: todo comando que toca a janela guarda se ela estava minimizada e a devolve assim no mesmo comando, e nenhum
comando traz janela ou aba para a frente (a guarda de foco do Claude não enxerga tarefa do launchd, e a regra depende deste código).

O que sai. Os arquivos ficam em ~/sistemas/<instancia>/tce_mg/dt=AAAA-MM-DD/ (fora de repositório), cada um conferido
no tamanho e no fim do zip (em 11/12/2026 um download veio cortado, sem o índice do fim), com o manifesto.json ao lado.
A pasta só nasce quando há arquivo novo. O estado fica em ~/sistemas/<instancia>/tce_mg/estado.json, com duas datas que
são coisas diferentes: ultima_visita, o último dia em que o Mac olhou todos os anos, e gerado_no_tribunal_em, a data
que o zip de cada pacote traz dentro. A visita atrasada é problema do Mac e vira aviso, em ~/.claude/avisos/ativos.json,
que o lembrete do chat lê. O pacote velho é o ritmo do tribunal, e não vira aviso.

O envio. Depois da visita, a mesma rodada manda para o S3, pela peça comum das fontes fechadas
(contato/envio_de_fonte_fechada.py), a pasta com o que mudou, com o manifesto.json por último, e depois o visita.json,
com a data da visita. O envio que falha fica pendente no estado, e cada rodada seguinte tenta de novo, sem entrar no
portal e sem baixar nada outra vez. A carga é da nuvem, toda noite às 21:00 (contato/jobs/carga_fonte_fechada.py), e é
ela que manda o e-mail quando o Mac passa dias sem visitar o site.

A conferência da carga (17/12/2026, contato/aviso_do_arquivo_novo.py). Quando a visita baixa um pacote que mudou, a pasta
dt= abre uma pendência de conferência, sem linha no chat. No fim de cada rodada, o programa lê o carga.json que a nuvem
grava no S3. Se a carga gravou, a pendência sai em silêncio. Só quando a carga falhou ou não rodou nasce a linha no chat,
que diz o que falhou e o dia, e só sai pelo comando --fecha daquele programa.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import datetime
import hashlib
import io
import json
import os
import random
import re
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from contato import aviso_do_arquivo_novo, envio_de_fonte_fechada, fonte_fechada
from contato.envio_de_fonte_fechada import PENDENTE
from contato.fonte_fechada import DIAS_SEM_VISITA_NO_CHAT, DIAS_SEM_VISITA_NO_EMAIL, MANIFESTO, VISITA

NOME = "tce_download"
FONTE = "tce_mg"       # o nome da fonte no registro das fontes fechadas (contato/fonte_fechada.py)
ENTRADA = "https://dadosabertos.tce.mg.gov.br/"
HOST = "dadosabertos.tce.mg.gov.br"
MARCA = "captacao:tcemg"
TODOS = "Todos Municípios"
JANELAS = Path(os.environ.get("TCE_JANELAS") or Path.home() / "Desktop/empregabilidade/estrategia/janelas.json")
AVISOS = Path(os.environ.get("TCE_AVISOS") or Path.home() / ".claude/avisos/ativos.json")
CHAVE_AVISO = "tce_mg_download"
ESPERA_QUADRO_S = 60   # espera do teste de robô sumir sozinho
PAUSA_S = 5.0
TENTATIVAS_ARQUIVO = 3
ESPERA_ARQUIVO_S = 600
PEDACO = 2 * 1024 * 1024
PISO_TAMANHO = 0.90
PRIMEIRO_ANO = 2022    # o ano mais antigo que entra na tabela comum de contratos
LINHA_DA_CATEGORIA = {"contrato": "^contratos?$", "orgao": "^[oó]rg[aã]os?$"}
# A linha do pacote na tela é "Contratos 853 BAIXAR - 60.55 MB", e o endereço dele termina em baixarArquivoPct/109887.
QUANTIDADE_E_TAMANHO = re.compile(r"(\d+)\s+BAIXAR\s*-\s*([\d.,]+\s*[KMG]B)", re.IGNORECASE)
NUMERO_DO_PACOTE = re.compile(r"/(\d+)$")
# A fase em que o pacote não pede mais nada nesta rodada: ok (baixado), mesmo (a tela diz que é o da última vez), igual
# (baixado, com o mesmo conteúdo), dispensado (Órgão de um ano sem Contratos novos), sem_pacote (o ano novo ainda não
# saiu no portal) e sem_linha (a tela não tem o que já teve).
FECHADO = ("ok", "mesmo", "igual", "dispensado", "sem_pacote", "sem_linha")
TESTE_NA_TELA = "parou_no_teste_de_robo"
CAIXA_VAZIA = "caixa_do_teste_vazia"
MOTIVO_DA_CAIXA_VAZIA = ("a caixa AUTENTICANDO abriu vazia, porque a página do teste de robô, que fica em outro servidor "
                         "do Tribunal, não carregou")
SEM_PARADA = ("carga_boa", "sem_arquivo_novo", "em_andamento", "nunca_rodou", "liberado")
NO_MANIFESTO = ("bytes", "sha256", "membros", "linhas_contratos", "linhas_csv", "gerado_no_tribunal_em")
PARA_COMPARAR = ("sinais", "bytes", "membros", "conteudo", "gerado_no_tribunal_em")
MAX_LINHAS_AVISO = 3

APPLESCRIPT = '''
on run argv
	set w to (item 1 of argv) as integer
	set modo to item 2 of argv
	set alvo to item 3 of argv
	tell application "Safari"
		if not (exists window id w) then return "min=sem|@@SEM_JANELA@@"
		set eraMin to miniaturized of window id w
		set r to "@@SEM_ABA@@"
		try
			set aba to 0
			repeat with i from 1 to (count of tabs of window id w)
				set u to URL of tab i of window id w
				if u is not missing value then
					if (u contains alvo) or (u contains "TCEMG-proxy-web") then
						set aba to i
						exit repeat
					end if
				end if
			end repeat
			if modo is "abre" then
				if aba is 0 then
					make new tab at end of tabs of window id w with properties {URL:(item 4 of argv)}
					set r to "nova"
				else
					set URL of tab aba of window id w to (item 4 of argv)
					set r to "navegada"
				end if
			else if modo is "js" then
				if aba is not 0 then
					set codigo to read POSIX file (item 4 of argv) as «class utf8»
					set x to do JavaScript codigo in tab aba of window id w
					if x is missing value then
						set r to "@@SEM@@"
					else
						set r to x as text
					end if
				end if
			else if modo is "acha" then
				if aba is not 0 then set r to "tem"
			else if modo is "minimiza" then
				set r to "ok"
			end if
		on error e
			set r to "@@ERRO@@" & e
		end try
		set m to "aberta"
		if eraMin or (modo is "minimiza") then
			if not (miniaturized of window id w) then set miniaturized of window id w to true
			set m to (miniaturized of window id w) as text
		end if
		return "min=" & m & "|" & r
	end tell
end run
'''

# Janela de trabalho nova, só quando a do janelas.json não existe mais (regra de 24/09/2026): nasce minimizada no
# mesmo comando, e o id vem da diferença com os ids que já existiam.
APPLESCRIPT_JANELA = '''
on run argv
	tell application "Safari"
		set antes to id of windows
		make new document with properties {URL:(item 1 of argv)}
		set novo to 0
		repeat with j in windows
			if antes does not contain (id of j) then set novo to id of j
		end repeat
		if novo is not 0 then set miniaturized of window id novo to true
		return novo
	end tell
end run
'''

JS_TELA = r'''/*TELA*/
var q=function(s){ return !!document.querySelector(s); };
var corpo=document.body?document.body.innerText:'';
var ap=document.querySelector('app-public'); var t=ap?ap.innerText:'';
var l=document.querySelector('p-dropdown[formcontrolname=descExercicio] .p-dropdown-label');
var c=window.__tce||null;
var quadros=Array.from(document.querySelectorAll('iframe')).filter(function(f){ return String(f.src).indexOf('captcha')>-1; });
var branco=function(f){ try{ var d=f.contentDocument; return !!d && d.URL==='about:blank'; }catch(e){ return false; } };
JSON.stringify({host:location.host, hash:location.hash.slice(0,120), titulo:document.title.slice(0,60), carregando:(!document.body||location.host===''),
 capt:quadros.length, vazios:quadros.filter(branco).length,
 aut:(corpo.indexOf('AUTENTICANDO')>-1), rej:(corpo.indexOf('Request Rejected')>-1),
 cartao:q('#cliqueJurisdicionado'), contratos:q('#cliqueContratos'), municipio:q('p-dropdown[formcontrolname=municipio]'),
 pacote:(t.indexOf('TODOS OS MUNIC')>-1), ano:(l?l.textContent.trim():null),
 linhas:Array.from(document.querySelectorAll('tr')).map(function(r){ return r.innerText.replace(/\s+/g,' ').trim().slice(0,70); }).filter(function(x){ return x; }).slice(0,30),
 ganchos:!!c, xhr:(c?c.xhr.slice(-20):[]), agora:Date.now()})
'''

JS_GANCHOS = r'''/*GANCHOS*/
(function(){
  if(window.__tce){ return 'ja'; }
  var c={full:null,xhr:[],pac:null,fst:null,ferr:null,fct:null,ch:null,ab:null}; window.__tce=c;
  try{ window.name='MARCA'; sessionStorage.setItem('marca','MARCA'); }catch(e){}
  var pega=function(u){ u=String(u||''); if(u.indexOf('baixarArquivoPct')>-1){ c.full=u; return true; } return false; };
  window.open=function(u){ pega(u); return null; };
  var k=HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click=function(){ var h=String(this.href||''); if(pega(h)){ return; }
    if(h.indexOf('blob:')===0 || (h && h.indexOf('#')<0)){ return; } return k.apply(this,arguments); };
  var od=HTMLAnchorElement.prototype.dispatchEvent;
  HTMLAnchorElement.prototype.dispatchEvent=function(ev){ var h=String(this.href||'');
    if(ev && ev.type==='click' && (pega(h) || (h.indexOf('blob:')===0 && this.download))){ return true; } return od.apply(this,arguments); };
  var limpa=function(u){ return String(u).split('?')[0].replace(/^https?:\/\/[^\/]+/,'').slice(-90); };
  var xo=XMLHttpRequest.prototype.open, xs=XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open=function(m,u){ try{ this.__u=String(u); }catch(e){} return xo.apply(this,arguments); };
  XMLHttpRequest.prototype.send=function(){ var x=this; try{ x.addEventListener('loadend',function(){ try{ c.xhr.push({u:limpa(x.__u||''),st:x.status,t:Date.now()}); if(c.xhr.length>60){ c.xhr.shift(); } }catch(e){} }); }catch(e){} return xs.apply(this,arguments); };
  return 'ok';
})();
'''.replace("MARCA", MARCA)

JS_CARTAO = r'''/*CARTAO*/
var e=document.querySelector(SELETOR);
var r='SEM'; if(e){ e.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true,view:window})); r='ok'; } r
'''

JS_ABRE_CAIXA = r'''/*CAIXA*/
Array.from(document.querySelectorAll('.p-dropdown-panel')).forEach(function(e){ e.textContent=''; });
var d=document.querySelector('p-dropdown[formcontrolname=CONTROLE] .p-dropdown');
var r='SEM_CAIXA'; if(d){ d.click(); r='ok'; } r
'''

JS_ESCOLHE = r'''/*ESCOLHE*/
var alvo=ALVO;
var norm=function(s){ return String(s).normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim(); };
var its=Array.from(document.querySelectorAll('p-dropdown[formcontrolname=CONTROLE] .p-dropdown-item'));
if(!its.length){ its=Array.from(document.querySelectorAll('.p-dropdown-panel .p-dropdown-item')); }
var m=its.filter(function(e){ return e.textContent.trim()===alvo; });
if(!m.length){ m=its.filter(function(e){ return norm(e.textContent)===norm(alvo); }); }
var r='NAO_ACHOU '+its.length;
if(m.length){ var e=m[m.length-1]; e.click(); r='ok '+e.textContent.trim(); }
r
'''

JS_PROSSEGUIR = r'''/*PROSSEGUIR*/
var b=Array.from(document.querySelectorAll('button')).filter(function(e){ return e.textContent.trim()==='PROSSEGUIR'; });
var r='SEM'; if(b.length){ b[0].click(); r='ok'; } r
'''

JS_BAIXAR = r'''/*BAIXAR*/
var c=window.__tce; c.full=null; var re=new RegExp(PADRAO,'i');
var linhas=Array.from(document.querySelectorAll('tr')).filter(function(r){ var k=r.querySelector('td'); return k && re.test(k.textContent.trim()); });
var r='SEM_LINHA';
if(linhas.length){ var L=linhas[linhas.length-1];
  var bs=Array.from(L.querySelectorAll('button, a, [role=button], span, div, i')).filter(function(e){ return /^baixar/i.test(e.textContent.trim()); });
  var b=bs.filter(function(e){ return e.tagName==='BUTTON'||e.tagName==='A'; })[0]||bs[bs.length-1];
  if(!b){ r='SEM_BOTAO'; } else { b.click(); r='ok '+L.innerText.replace(/\s+/g,' ').slice(0,70); } }
r
'''

JS_ENDERECO = "/*ENDERECO*/ var c=window.__tce; var r=(c.full?String(c.full).split('?')[0]:''); r"

JS_BUSCA = r'''/*BUSCA*/
var c=window.__tce; c.fst=null; c.ferr=null; c.fct=null; c.pac=null; c.ch=null; var u=c.full; c.full=null;
c.ab=new AbortController();
fetch(u,{signal:c.ab.signal}).then(function(r){ c.fst=r.status; c.fct=String(r.headers.get('content-type'))+' | '+String(r.headers.get('content-length')); return r.blob(); }).then(function(b){ c.pac=b; }).catch(function(e){ c.ferr=String(e).slice(0,200); });
'ok'
'''

JS_ANDAMENTO = ("/*ANDAMENTO*/ var c=window.__tce||null; JSON.stringify(c?{g:true,fst:c.fst,ferr:c.ferr,fct:c.fct,"
                "tam:(c.pac?c.pac.size:null)}:{g:false})")
JS_DESISTE = "/*DESISTE*/ var c=window.__tce; try{ if(c.ab){ c.ab.abort(); } }catch(e){} c.pac=null; c.ch=null; 'ok'"
JS_PEDACO = ("/*PEDACO*/ var c=window.__tce; c.ch=null; var fr=new FileReader(); "
             "fr.onload=function(){ c.ch=String(fr.result).split(',')[1]||''; }; fr.onerror=function(){ c.ch='@@ERRO@@'; }; "
             "fr.readAsDataURL(c.pac.slice(%d,%d)); 'ok'")
JS_LE_PEDACO = "/*LE_PEDACO*/ var c=window.__tce; var r=(c.ch===null?'@@ESPERA@@':c.ch); r"
JS_SOLTA = "/*SOLTA*/ var c=window.__tce; c.pac=null; c.ch=null; 'ok'"


class Parada(Exception):
    """A rodada para aqui. situacao é a chave gravada no estado, e motivo é a frase do aviso."""

    def __init__(self, situacao: str, motivo: str):
        super().__init__(f"{situacao}: {motivo}")
        self.situacao, self.motivo = situacao, motivo


class AbaMorta(Parada):
    def __init__(self, motivo: str):
        super().__init__("aba_perdida", motivo)


class SemPacote(Parada):
    """O portal abriu e não oferece o pacote pedido: o ano não está na caixa, ou a linha não tem o que baixar."""

    def __init__(self, motivo: str):
        super().__init__("tela_mudada", motivo)


class Relogio:
    """O tempo e a espera num lugar só, para o teste trocar por um relógio de mentira."""

    def agora(self) -> float:
        return time.time()

    def dorme(self, segundos: float) -> None:
        time.sleep(segundos)

    def pausa(self, base: float = PAUSA_S) -> None:
        self.dorme(base + random.uniform(0, 2))


class Aba:
    """A aba do portal na janela de trabalho do Safari, achada pelo endereço e nunca pela posição."""

    def __init__(self, janela: int):
        self.janela = int(janela)
        fd, self.tmp = tempfile.mkstemp(suffix=".js")
        os.close(fd)
        self.ultimo_min = ""

    def _roda(self, modo: str, extra: str = "", limite: int = 90) -> str:
        p = subprocess.run(["osascript", "-", str(self.janela), modo, HOST, extra], input=APPLESCRIPT,
                           capture_output=True, text=True, encoding="utf-8", timeout=limite)
        if p.returncode != 0:
            raise AbaMorta("osascript falhou: " + p.stderr.strip()[:300])
        saida = p.stdout[:-1] if p.stdout.endswith("\n") else p.stdout
        cabeca, _, resto = saida.partition("|")
        self.ultimo_min = cabeca
        if cabeca == "min=false" and modo != "minimiza":  # a janela saiu do Dock e não voltou: um minimize de reserva
            time.sleep(1)
            self._roda("minimiza")
        if resto == "@@SEM_JANELA@@":
            raise AbaMorta(f"a janela de trabalho {self.janela} não existe no Safari")
        return resto

    def tem(self) -> bool:
        return self._roda("acha") == "tem"

    def abre(self, url: str) -> str:
        r = self._roda("abre", url)
        if r not in ("nova", "navegada"):
            raise AbaMorta("não deu para abrir o portal na janela de trabalho: " + r[:200])
        return r

    def js(self, codigo: str, limite: int = 90) -> str:
        with open(self.tmp, "w", encoding="utf-8") as f:
            f.write(codigo)
        r = self._roda("js", self.tmp, limite)
        if r.startswith("@@ERRO@@") or r in ("@@SEM@@", "@@SEM_ABA@@"):
            raise AbaMorta("JavaScript sem resposta na aba do portal: " + r[:200])
        return r


def agora_txt() -> str:
    return time.strftime("%d/%m/%Y %H:%M:%S")


def hoje() -> datetime.date:
    return datetime.date.today()


def diz(texto: str) -> None:
    print(f"{agora_txt()} [{NOME}] {texto}", flush=True)


# ---------------------------------------------------------------- estado e aviso

def pasta_base(instancia: str) -> Path:
    return Path(os.environ.get("TCE_PASTA") or Path.home() / "sistemas" / instancia / FONTE)


def carrega_estado(base: Path) -> dict:
    try:
        return json.loads((base / "estado.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"situacao": "nunca_rodou"}


def grava_json(caminho: Path, dados: dict) -> None:
    """Grava num arquivo ao lado e troca de uma vez, para ninguém ler um arquivo pela metade."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_name(caminho.name + ".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, caminho)


def grava_estado(base: Path, st: dict) -> None:
    grava_json(base / "estado.json", st)


def linhas_da_parada(situacao: str, motivo: str, janela: int | None, quando: str) -> list[str]:
    """As linhas do aviso de parada, no formato do pedido de ação: o que foi tentado, onde travou, navegador, janela,
    aba e link. Nunca passam de 3."""
    abre = ("Aviso do Escritório (outra sessão ignora, e a do Escritório repete em uma linha no bloco de estado de "
            "toda resposta, até o aviso sumir): a visita diária ao site do Tribunal de Contas de Minas parou em " + quando)
    if situacao == CAIXA_VAZIA:
        return [
            f"{abre}: {motivo}.",
            "Não há teste para resolver nem passo do Ramon. A tarefa abre o portal de novo sozinha, uma vez, na primeira "
            "rodada do dia seguinte. Se a caixa vier vazia outra vez, ela para de novo e espera mais um dia.",
        ]
    if situacao == TESTE_NA_TELA:
        return [
            f"{abre} no teste de robô do portal ({motivo}), e nada foi clicado nem recarregado.",
            f"O passo é do Ramon: no Safari, na janela de trabalho minimizada no Dock (id {janela}), aba \"DADOS "
            f"ABERTOS\", resolver o quadro do teste que aparece debaixo de AUTENTICANDO, em {ENTRADA} .",
            "Depois disso a tarefa continua sozinha na rodada do dia seguinte, sem recarregar a página.",
        ]
    if situacao == "recusa_do_site":
        return [
            f"{abre} por recusa do site ({motivo}).",
            "Nenhuma rodada tenta de novo sozinha. Uma sessão lê o log em ~/sistemas/venda/logs/ e só libera com "
            "python -m contato.jobs.tce_download --instancia venda --libera depois de entender a recusa.",
        ]
    return [
        f"{abre} ({situacao}: {motivo}).",
        "A tarefa tenta de novo na rodada do dia seguinte. Se parar de novo, uma sessão conserta o programa "
        "contato/jobs/tce_download.py pelo log em ~/sistemas/venda/logs/.",
    ]


def linhas_do_atraso() -> list[str]:
    """O texto do atraso leva {dias} e {data}, que o lembrete do chat preenche na hora de cada mensagem."""
    return [
        "Aviso do Escritório (outra sessão ignora, e a do Escritório repete em uma linha no bloco de estado de toda "
        "resposta, até o aviso sumir): a última visita completa do Mac ao site do Tribunal de Contas de Minas foi em "
        "{data}, há {dias} dias. A tarefa do Mac entra uma vez por dia, e a nuvem manda um e-mail aos "
        f"{DIAS_SEM_VISITA_NO_EMAIL} dias sem visita.",
        "Conferir se a tarefa com.bringdata.venda-tce-download está carregada, se o Mac ficou ligado com o Safari "
        "aberto, e o log em ~/sistemas/venda/logs/.",
    ]


def grava_aviso(st: dict, janela: int | None = None, caminho: Path | None = None) -> dict:
    """Escreve a entrada do Tribunal no arquivo de avisos que o lembrete do chat lê. A parada da visita sai na hora, e
    sem ela sai o envio que falhou. O atraso é calculado pelo lembrete a cada mensagem, pela data da última visita
    completa, e não pela data do pacote, que é o ritmo do tribunal."""
    caminho = caminho or AVISOS
    try:
        tudo = json.loads(caminho.read_text(encoding="utf-8"))
        if not isinstance(tudo.get("avisos"), dict):
            raise ValueError
    except (OSError, ValueError, AttributeError):
        tudo = {"versao": 1, "avisos": {}}
    parada = None
    if st.get("situacao") not in SEM_PARADA:
        parada = {"quando": st.get("quando"),
                  "linhas": linhas_da_parada(st.get("situacao", ""), st.get("motivo", ""), janela,
                                             st.get("quando") or agora_txt())[:MAX_LINHAS_AVISO]}
    elif envio_parado(st):
        parada = {"quando": st["envio"].get("quando"),
                  "linhas": envio_de_fonte_fechada.linhas_do_envio_parado(FONTE, st["envio"])[:MAX_LINHAS_AVISO]}
    entrada = {"data_base": st.get("ultima_visita"), "avisa_aos_dias": DIAS_SEM_VISITA_NO_CHAT,
               "linhas_atraso": linhas_do_atraso()[:MAX_LINHAS_AVISO], "parada": parada,
               "gravado_em": agora_txt(), "origem": "contato/jobs/tce_download.py"}
    tudo["avisos"][CHAVE_AVISO] = entrada
    grava_json(caminho, tudo)
    return entrada


# ---------------------------------------------------------------- conferência do arquivo

def confere_zip(caminho: Path, ano: int, cat: str, tamanho_pagina: int, esperados: int | None = None,
                ultimo_bytes: int | None = None) -> dict:
    """Confere o arquivo em disco e devolve o inventário. Levanta ValueError com o motivo quando o arquivo não serve:
    tamanho diferente do que a página recebeu, zip sem o índice do fim, membro corrompido, quantidade de arquivos
    diferente da que a tela mostra (um zip por município), arquivo de outro ano ou de outra categoria, que é o clique
    dado antes de a tabela do ano escolhido aparecer, ou tamanho abaixo de 90% do último pacote bom do mesmo ano.

    No inventário, gerado_no_tribunal_em é a data mais nova que o zip traz dentro, e conteudo é o hash dos CSVs em
    ordem de nome, que fica igual quando o tribunal empacota de novo o mesmo conteúdo."""
    tam = caminho.stat().st_size
    if tam != tamanho_pagina:
        raise ValueError(f"tamanho em disco {tam} diferente do que a página recebeu {tamanho_pagina}")
    try:
        z = zipfile.ZipFile(caminho)
    except zipfile.BadZipFile as e:
        raise ValueError(f"zip sem o índice do fim (arquivo cortado): {e}") from e
    ruim = z.testzip()
    if ruim:
        raise ValueError(f"membro corrompido no zip: {ruim}")
    nomes = sorted(z.namelist())
    if not nomes or (esperados is not None and len(nomes) != esperados):
        raise ValueError(f"o pacote traz {len(nomes)} arquivos, e a tela do portal diz {esperados}")
    for n in nomes:
        if not (n.startswith(f"SICOM.{ano}.") and n.endswith(f".{cat}.zip")):
            raise ValueError(f"o pacote traz {n}, que não é de {cat} de {ano}")
    gerado = max(i.date_time for i in z.infolist())
    conteudo = hashlib.sha256()
    inv = {"bytes": tam, "membros": len(nomes), "zips_internos": 0, "linhas_contratos": 0, "linhas_csv": 0,
           "gerado_no_tribunal_em": "{:04d}-{:02d}-{:02d} {:02d}:{:02d}:{:02d}".format(*gerado)}
    for n in nomes:
        if n.lower().endswith(".zip"):
            inv["zips_internos"] += 1
            try:
                zi = zipfile.ZipFile(io.BytesIO(z.read(n)))
                internos = [(m, zi.read(m)) for m in sorted(zi.namelist()) if m.lower().endswith(".csv")]
            except zipfile.BadZipFile as e:
                raise ValueError(f"zip interno ilegível: {n}: {e}") from e
        elif n.lower().endswith(".csv"):
            internos = [(n, z.read(n))]
        else:
            internos = []
        for m, bruto in internos:
            conteudo.update(f"{m}:{len(bruto)}:".encode())
            conteudo.update(bruto)
            k = max(0, bruto.count(b"\n") - (0 if bruto.endswith(b"\n") or not bruto else -1) - 1)
            inv["linhas_csv"] += k
            if m.endswith(".contratos.csv"):
                inv["linhas_contratos"] += k
    if ultimo_bytes and tam < PISO_TAMANHO * ultimo_bytes:
        raise ValueError(f"tamanho {tam} abaixo de 90% do último pacote bom do mesmo ano ({ultimo_bytes})")
    return {**inv, "conteudo": conteudo.hexdigest(), "sha256": envio_de_fonte_fechada.sha256_do_arquivo(caminho)}


# ---------------------------------------------------------------- a tela do portal

def le_tela(aba) -> dict:
    try:
        return json.loads(aba.js(JS_TELA))
    except ValueError as e:
        raise Parada("tela_mudada", "a aba do portal devolveu uma leitura que não é a esperada") from e


def quadro_na_tela(t: dict) -> bool:
    return bool(t.get("capt") or t.get("aut") or t.get("host") != HOST)


def caixa_vazia(t: dict) -> bool:
    """O quadro do teste está na tela do portal, e a página do teste não carregou dentro dele."""
    return bool(t.get("host") == HOST and t.get("capt") and t.get("vazios") == t.get("capt"))


def checa(t: dict, desde_ms: int) -> None:
    """Recusa do site: a rodada para na hora, sem tocar em nada."""
    if t.get("rej"):
        raise Parada("recusa_do_site", "a página Request Rejected apareceu")
    for x in t.get("xhr") or []:
        if x.get("t", 0) >= desde_ms and x.get("st") in (403, 429):
            raise Parada("recusa_do_site", f"HTTP {x.get('st')} em {x.get('u', '')}")


def tela_livre(aba, rel: Relogio, rodada: dict) -> dict:
    """Lê a tela no meio da rodada. Com o quadro do teste de volta (o portal refez a entrada sozinho depois de um 401
    em 10/12/2026), a rodada para na hora, com a aba parada, como manda o item 2 da seção 2.3 do desenho aprovado em
    11/12/2026 ("se ele volta no meio [...] a tarefa para"). O programa não espera o quadro sumir de novo."""
    t = None
    for _ in range(10):
        try:
            t = le_tela(aba)
            break
        except AbaMorta:
            rel.dorme(2)
    if t is None:
        raise AbaMorta("a aba do portal não respondeu em 10 leituras")
    checa(t, rodada.get("desde_ms", 0))
    if quadro_na_tela(t) and not t.get("carregando"):
        rodada["quadro_voltou"] = rodada.get("quadro_voltou", 0) + 1
        raise Parada(TESTE_NA_TELA, "o quadro do teste voltou no meio da rodada")
    return t


def espera_quadro(aba, rel: Relogio, limite: float = ESPERA_QUADRO_S) -> dict:
    """Só lê a tela, até o quadro do teste sumir sozinho e a entrada do portal aparecer. Nunca clica, nunca recarrega.
    Devolve os segundos em que o quadro foi visto e em que sumiu."""
    inicio, visto, t, livres, livre_em = rel.agora(), None, None, 0, 0.0
    while True:
        try:
            t = le_tela(aba)
        except AbaMorta:
            t = None  # a página ainda está carregando
        passou = rel.agora() - inicio
        if t is not None and not t.get("carregando"):
            if t.get("rej"):
                raise Parada("recusa_do_site", "a página Request Rejected apareceu na entrada")
            if quadro_na_tela(t):
                livres = 0
                if visto is None:
                    visto = round(passou, 1)
            elif t.get("cartao") or t.get("contratos") or t.get("municipio") or t.get("pacote"):
                if livres == 0:
                    livre_em = passou
                livres += 1
                if livres >= 2:  # duas leituras seguidas sem o quadro, para não contar o instante antes de ele surgir
                    return {"visto_s": visto, "sumiu_s": round(livre_em, 1)}
        if passou >= limite:
            if t is not None and caixa_vazia(t):
                raise Parada(CAIXA_VAZIA, f"{MOTIVO_DA_CAIXA_VAZIA} em {int(limite)} segundos")
            if t is not None and quadro_na_tela(t):
                raise Parada(TESTE_NA_TELA, f"o quadro não sumiu sozinho em {int(limite)} segundos")
            raise Parada("tela_mudada", f"a entrada do portal não apareceu em {int(limite)} segundos")
        rel.dorme(2)


def seleciona(aba, rel: Relogio, controle: str, alvo: str) -> str:
    abre = JS_ABRE_CAIXA.replace("CONTROLE", controle)
    if aba.js(abre) != "ok":
        return "SEM_CAIXA"
    rel.dorme(0.9)
    cod = JS_ESCOLHE.replace("CONTROLE", controle).replace("ALVO", json.dumps(alvo, ensure_ascii=False))
    r = aba.js(cod)
    if r.startswith("NAO_ACHOU 0"):
        rel.dorme(2)
        r = aba.js(cod)
    if r.startswith("NAO_ACHOU") and r != "NAO_ACHOU 0":
        aba.js(abre)  # a caixa ficou aberta, e o segundo clique a fecha para a escolha seguinte
        rel.dorme(0.9)
    return r


def escolhe_ano(aba, rel: Relogio, controle: str, ano: int) -> None:
    r = seleciona(aba, rel, controle, str(ano))
    if r.startswith("NAO_ACHOU") and r != "NAO_ACHOU 0":
        raise SemPacote(f"o ano {ano} não está na caixa do portal ({r[:60]})")
    if not r.startswith("ok"):
        raise Parada("tela_mudada", f"a caixa do ano não respondeu para {ano} ({r[:60]})")


def chega_ao_pacote(aba, rel: Relogio, ano: int, rodada: dict) -> dict:
    """Leva a aba à tela do pacote "Todos Municípios" no ano pedido, pelo caminho de uma pessoa, decidindo cada passo
    pelo que a tela mostra: JURISDICIONADO, CONTRATOS, município, ano e PROSSEGUIR."""
    for _ in range(10):
        t = tela_livre(aba, rel, rodada)
        if not t.get("ganchos") and not t.get("carregando"):
            aba.js(JS_GANCHOS)
        if "jurisdicionado/download" in (t.get("hash") or "") and t.get("pacote"):
            if t.get("ano") == str(ano):
                return t
            escolhe_ano(aba, rel, "descExercicio", ano)
            rel.pausa(6)
        elif t.get("municipio"):
            r = seleciona(aba, rel, "municipio", TODOS)
            if not r.startswith("ok"):
                raise Parada("tela_mudada", f"a opção {TODOS} não está na caixa de município ({r[:60]})")
            rel.dorme(0.9)
            escolhe_ano(aba, rel, "dscExercicio", ano)
            rel.dorme(0.9)
            if aba.js(JS_PROSSEGUIR) != "ok":
                raise Parada("tela_mudada", "o botão PROSSEGUIR não está na tela")
            rel.pausa(6)
        elif t.get("contratos"):
            aba.js(JS_CARTAO.replace("SELETOR", json.dumps("#cliqueContratos")))
            rel.pausa()
        elif t.get("cartao"):
            aba.js(JS_CARTAO.replace("SELETOR", json.dumps("#cliqueJurisdicionado")))
            rel.pausa(6)
        else:
            rel.pausa()
    raise Parada("tela_mudada", "a aba não chegou à tela do pacote Todos Municípios em 10 passos")


# ---------------------------------------------------------------- um arquivo

def nome_do_arquivo(item: dict) -> str:
    return f"SICOM.{item['ano']}.todos_municipios.{item['cat']}.zip"


def parte_de(destino: Path) -> Path:
    """O arquivo que ainda está descendo."""
    return destino.with_suffix(destino.suffix + ".part")


def sinais_do_pacote(linha: str, endereco: str) -> dict:
    """O que o portal mostra de um pacote sem baixar: a quantidade de arquivos, o tamanho e o número dele."""
    tela, numero = QUANTIDADE_E_TAMANHO.search(linha), NUMERO_DO_PACOTE.search(endereco)
    return {"quantidade": int(tela.group(1)) if tela else None, "tamanho": tela.group(2) if tela else None,
            "numero": numero.group(1) if numero else None}


def pede_arquivo(aba, rel: Relogio, item: dict, rodada: dict, ultimos_sinais: dict | None) -> None:
    """Clica em Baixar na linha da categoria, segura o salvamento e compara o que o portal mostra com o último pacote
    baixado. O pacote de Contratos igual fica na fase mesmo. Nos outros casos, a própria página busca o arquivo."""
    t = chega_ao_pacote(aba, rel, item["ano"], rodada)
    item["linhas_da_tela"] = t.get("linhas")
    rel.pausa()
    r = aba.js(JS_BAIXAR.replace("PADRAO", json.dumps(LINHA_DA_CATEGORIA[item["cat"]])))
    item["clique"] = r[:120]
    if not r.startswith("ok"):
        raise SemPacote(f"a linha de {item['cat']} de {item['ano']} não tem botão de baixar ({r[:40]})")
    endereco = ""
    for _ in range(15):
        rel.dorme(1)
        endereco = aba.js(JS_ENDERECO)
        if endereco:
            break
    if not endereco:
        raise Parada("tela_mudada", "o clique em Baixar não gerou o endereço do pacote")
    item["endereco"] = endereco.replace("https://", "").split("/", 1)[-1][-80:]
    item["sinais"] = sinais_do_pacote(r, endereco)
    if not any(item["sinais"].values()):
        raise Parada("tela_mudada", f"o portal não mostra a quantidade, o tamanho nem o número do pacote ({r[:60]})")
    if item["cat"] == "contrato" and item["sinais"] == ultimos_sinais:
        item["fase"] = "mesmo"
        return
    aba.js(JS_BUSCA)
    item.update({"fase": "buscando", "busca_em": rel.agora(), "busca_hora": agora_txt()})


def espera_arquivo(aba, rel: Relogio, item: dict, rodada: dict, fim: float) -> str:
    """Espera a página receber o arquivo. Devolve "chegou", "limite" (a rodada acabou antes) ou "falhou"."""
    while True:
        rel.dorme(3)
        a = json.loads(aba.js(JS_ANDAMENTO))
        if not a.get("g"):
            item["falha"] = "a página perdeu o pedido (recarregada)"
            return "falhou"
        if a.get("fst") in (403, 429):
            raise Parada("recusa_do_site", f"HTTP {a['fst']} no pedido do pacote {item['ano']} {item['cat']}")
        if a.get("fst") == 401:
            item["falha"] = "401"
            return "falhou"
        if a.get("ferr"):
            item["falha"] = "a busca caiu: " + str(a["ferr"])[:120]
            return "falhou"
        if a.get("fst") is not None and a.get("fst") != 200:
            item["falha"] = f"resposta {a['fst']}"
            return "falhou"
        if a.get("tam") is not None:
            item.update({"fase": "na_pagina", "tamanho_pagina": a["tam"], "resposta": a.get("fct"),
                         "chegou_s": round(rel.agora() - item["busca_em"], 1)})
            return "chegou"
        tela_livre(aba, rel, rodada)
        if rel.agora() - item["busca_em"] > ESPERA_ARQUIVO_S:
            aba.js(JS_DESISTE)
            item["falha"] = f"o arquivo não chegou em {ESPERA_ARQUIVO_S} segundos"
            return "falhou"
        if rel.agora() > fim:
            return "limite"


def puxa_arquivo(aba, rel: Relogio, item: dict, destino: Path, fim: float) -> str:
    """Traz o arquivo da memória da página para o disco, em pedaços, retomando do tamanho que já está em disco."""
    parte = parte_de(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)  # a pasta do dia só nasce quando há arquivo para guardar
    tam = item["tamanho_pagina"]
    if destino.exists() and destino.stat().st_size == tam and not parte.exists():
        return "em_disco"  # a rodada anterior parou depois de fechar o arquivo e antes de conferir
    while True:
        off = parte.stat().st_size if parte.exists() else 0
        if off >= tam:
            break
        if rel.agora() > fim:
            return "limite"
        aba.js(JS_PEDACO % (off, min(tam, off + PEDACO)))
        ch = "@@ESPERA@@"
        for _ in range(120):
            ch = aba.js(JS_LE_PEDACO)
            if ch != "@@ESPERA@@":
                break
            rel.dorme(0.25)
        if ch.startswith("@@"):
            item["falha"] = f"pedaço não lido na posição {off}"
            return "falhou"
        with open(parte, "ab") as f:
            f.write(base64.b64decode(ch))
    os.replace(parte, destino)
    aba.js(JS_SOLTA)
    return "em_disco"


def baixa_item(aba, rel: Relogio, item: dict, st: dict, fim: float, salva) -> str:
    """Um pacote, do clique ao disco, com até 3 tentativas quando ele vem cortado. Devolve "limite" quando o tempo da
    rodada acabou, e senão a fase em que o pacote fechou: ok, mesmo ou igual."""
    destino = Path(st["rodada"]["pasta"]) / nome_do_arquivo(item)
    chave = f"{item['ano']}.{item['cat']}"
    ultimo = st.get("pacotes", {}).get(chave, {})
    while True:
        if item["fase"] == "nada":
            if rel.agora() > fim - 30:
                return "limite"
            pede_arquivo(aba, rel, item, st["rodada"], ultimo.get("sinais"))
            salva()
            if item["fase"] == "mesmo":
                return "mesmo"
        if item["fase"] == "buscando":
            r = espera_arquivo(aba, rel, item, st["rodada"], fim)
            salva()
            if r == "limite":
                return "limite"
        if item["fase"] == "na_pagina":
            r = puxa_arquivo(aba, rel, item, destino, fim)
            if r == "limite":
                salva()
                return "limite"
            if r == "em_disco":
                try:
                    inv = confere_zip(destino, item["ano"], item["cat"], item["tamanho_pagina"],
                                      item["sinais"]["quantidade"], ultimo.get("bytes"))
                except ValueError as e:
                    item["falha"] = str(e)[:200]
                else:
                    item.update({"fase": "ok", "arquivo": str(destino), "fim_hora": agora_txt(), **inv})
                    item.pop("falha", None)
                    if item["cat"] == "contrato" and inv["conteudo"] == ultimo.get("conteudo"):
                        destino.unlink()
                        item["fase"] = "igual"
                        ultimo.update(sinais=item["sinais"], gerado_no_tribunal_em=inv["gerado_no_tribunal_em"])
                    salva()
                    return item["fase"]
        # daqui para baixo, a tentativa falhou
        item["tentativas"] = item.get("tentativas", 0) + 1
        item.setdefault("falhas", []).append(item.get("falha", "?"))
        for sobra in (destino, parte_de(destino)):
            sobra.unlink(missing_ok=True)
        item["fase"] = "nada"
        salva()
        diz(f"{chave}: tentativa {item['tentativas']} falhou ({item.get('falha')})")
        if item.get("falha") == "401":
            st["rodada"]["n401"] = st["rodada"].get("n401", 0) + 1
            if st["rodada"]["n401"] >= 2:
                raise Parada("sem_autorizacao", "o portal respondeu 401 duas vezes seguidas")
        else:
            st["rodada"]["n401"] = 0
        if item["tentativas"] >= TENTATIVAS_ARQUIVO:
            raise Parada("arquivo_cortado", f"{chave} falhou {TENTATIVAS_ARQUIVO} vezes: {item.get('falha')}")
        rel.pausa(8)


# ---------------------------------------------------------------- a rodada

def plano(ano: int) -> list[dict]:
    """Os pacotes que a visita olha: Contratos e Órgão de cada ano, do corrente até o primeiro."""
    return [{"ano": a, "cat": cat, "fase": "nada", "tentativas": 0}
            for a in range(ano, PRIMEIRO_ANO - 1, -1) for cat in LINHA_DA_CATEGORIA]


def maquina_pronta() -> bool:
    """Acordada de verdade e com rede. A conferência de rede não toca o Tribunal."""
    try:
        s = subprocess.run(["/usr/bin/pmset", "-g", "systemstate"], capture_output=True, text=True, timeout=10).stdout
        if "Graphics" not in s:
            return False
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        socket.create_connection(("www.apple.com", 443), timeout=8).close()
        return True
    except OSError:
        return False


def janela_de_trabalho(cria: bool = True) -> tuple[int, bool]:
    """O id da janela de trabalho do Safari. Quando o id do janelas.json não existe mais, cria uma janela já
    minimizada e grava o id novo lá. Devolve (id, criada_agora)."""
    dados = json.loads(JANELAS.read_text(encoding="utf-8"))
    atual = int(dados["safari"]["id"])
    aba = Aba(atual)
    try:
        aba._roda("acha")
        return atual, False
    except AbaMorta:
        if not cria:
            raise
    p = subprocess.run(["osascript", "-", ENTRADA], input=APPLESCRIPT_JANELA, capture_output=True, text=True,
                       encoding="utf-8", timeout=90)
    novo = int(p.stdout.strip() or 0) if p.returncode == 0 else 0
    if not novo:
        raise AbaMorta("não deu para criar a janela de trabalho do Safari: " + p.stderr.strip()[:200])
    k = 1
    while f"id_anterior_{k}" in dados["safari"] or (k == 1 and "id_anterior" in dados["safari"]):
        k += 1
    dados["safari"][f"id_anterior_{k}"] = atual
    dados["safari"]["id"] = novo
    dados["safari"]["criada_" + time.strftime("%Y_%m_%d") + "_tce_download"] = (
        f"{agora_txt()} pela tarefa agendada contato/jobs/tce_download.py (visita diária ao Tribunal de Contas de "
        f"Minas): a janela {atual} não existia mais. Janela nova com o portal, minimizada no mesmo comando, com a aba "
        f"marcada {MARCA}")
    JANELAS.write_text(json.dumps(dados, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return novo, True


def envio_parado(st: dict) -> bool:
    """True quando a última tentativa de envio falhou. Até 15/12/2026 o campo envio era um texto, e não uma tentativa."""
    envio = st.get("envio")
    return isinstance(envio, dict) and envio.get("situacao") == PENDENTE


def visita_a_contar(st: dict) -> dict | None:
    """O conteúdo do visita.json, ou None quando a nuvem já sabe da última visita. A parada também vai, com a data da
    última visita completa e o motivo, que é o que o e-mail de atraso conta. A visita que terminou bem vai sem motivo."""
    if st.get("situacao") in ("em_andamento", "nunca_rodou", "liberado"):
        return None
    gerados = [p["gerado_no_tribunal_em"] for p in st.get("pacotes", {}).values()]
    visita = {"fonte": FONTE, "ultima_visita": st.get("ultima_visita"), "situacao": st.get("situacao"),
              "motivo": "" if st.get("situacao") in SEM_PARADA else st.get("motivo", ""), "quando": st.get("quando"),
              "pacote_mais_novo": max(gerados, default=None)}
    return None if visita == st.get("visita_enviada") else visita


def manda_pendente(base: Path) -> bool:
    """Manda para a nuvem cada pasta que ainda não subiu, na ordem, e depois a data da visita, e grava o resultado no
    estado e no aviso. A visita só vai depois das pastas, para a nuvem nunca contar como visto o que ainda não chegou.
    Devolve False só quando a tentativa falhou. Com a máquina dormindo ou sem rede, fica para a próxima rodada."""
    st = carrega_estado(base)
    pastas, visita = list(st.get("a_enviar", [])), visita_a_contar(st)
    if not pastas and not visita:
        return True
    if not maquina_pronta():
        diz("máquina dormindo ou sem rede: o envio fica para a próxima rodada")
        return True
    for pasta in pastas:
        st["envio"] = envio_de_fonte_fechada.tenta(FONTE, Path(pasta), diz=diz)
        if envio_parado(st):
            break
        st["a_enviar"].remove(pasta)
        grava_estado(base, st)
        diz(f"envio à nuvem: inteiro em {st['envio']['destino']}, {st['envio']['enviados']} arquivos subiram agora e "
            f"{st['envio']['ja_estavam']} já estavam lá")
    if visita and not st.get("a_enviar"):
        grava_json(base / VISITA, visita)
        st["envio"] = envio_de_fonte_fechada.tenta_visita(FONTE, base / VISITA)
        if not envio_parado(st):
            st["visita_enviada"] = visita
            diz(f"envio à nuvem: a data da visita está em {st['envio']['destino']}")
    grava_estado(base, st)
    grava_aviso(st, (st.get("rodada") or {}).get("janela"))
    if envio_parado(st):
        diz(f"envio à nuvem: parou ({st['envio']['motivo']}), e a próxima rodada continua do que falta")
    return not envio_parado(st)


def guarda_o_que_veio(st: dict) -> None:
    """Fecha a pasta da rodada com os anos que vieram inteiros, Contratos e Órgão: grava o manifesto, guarda o que o
    portal mostra de cada pacote, para a visita seguinte comparar, e põe a pasta na fila do envio. O ano que ficou pela
    metade sai da pasta, e a visita seguinte o baixa de novo. A rodada fechada não fecha outra vez."""
    rodada = st.get("rodada") or {}
    if not rodada.pop("aberta", False):
        return
    vieram = [i for i in rodada["itens"] if i["fase"] == "ok"]
    inteiros = [i for i in vieram if sum(j["ano"] == i["ano"] for j in vieram) == len(LINHA_DA_CATEGORIA)]
    pasta = Path(rodada["pasta"])
    for item in rodada["itens"]:
        if item not in inteiros:
            for sobra in (pasta / nome_do_arquivo(item), parte_de(pasta / nome_do_arquivo(item))):
                sobra.unlink(missing_ok=True)
    if not inteiros:
        with contextlib.suppress(OSError):  # a pasta só existe quando algum pacote chegou a descer
            pasta.rmdir()
        return
    grava_json(pasta / MANIFESTO, {
        "gerado_em": agora_txt(), "fonte": ENTRADA, "completo": True, "falta": [],
        "arquivos": [{"nome": nome_do_arquivo(i), "ano": i["ano"], "categoria": i["cat"],
                      **{campo: i[campo] for campo in NO_MANIFESTO}} for i in inteiros]})
    for i in inteiros:
        st.setdefault("pacotes", {})[f"{i['ano']}.{i['cat']}"] = {
            "baixado_em": i["fim_hora"], **{campo: i[campo] for campo in PARA_COMPARAR}}
    st.setdefault("a_enviar", []).append(str(pasta))
    st["ultimo_bom"] = pasta.name.removeprefix("dt=")
    aviso_do_arquivo_novo.abre(FONTE, st["ultimo_bom"], AVISOS)  # o pacote mudou: a carga da noite pede conferência


def fecha_rodada(st: dict) -> None:
    """Todos os pacotes olhados: fecha a pasta do que veio e grava a data da visita. Com um pacote que a tela já teve e
    não tem mais, a visita não conta como completa, e a situação vira tela_mudada com o que faltou."""
    guarda_o_que_veio(st)
    itens = st["rodada"]["itens"]
    falta = [f"{i['ano']} {i['cat']} ({i.get('falha')})" for i in itens if i["fase"] == "sem_linha"]
    if falta:
        st.update({"situacao": "tela_mudada", "motivo": ("faltou " + ", ".join(falta))[:400], "quando": agora_txt()})
        return
    sem_pacote = [i["falha"] for i in itens if i["fase"] == "sem_pacote"]
    st.update({"situacao": "carga_boa" if any(i["fase"] == "ok" for i in itens) else "sem_arquivo_novo",
               "motivo": ", ".join(sem_pacote)[:400], "quando": agora_txt(), "ultima_visita": st["rodada"]["dia"]})


def confere_a_carga(base: Path) -> dict | None:
    """O aviso do arquivo novo troca para o resultado da carga da nuvem, que o carga.json do S3 conta. Sem rede, fica
    para a próxima rodada."""
    try:
        pendentes = [fonte_fechada.dia_da_pasta(pasta) for pasta in carrega_estado(base).get("a_enviar", [])]
        s3 = envio_de_fonte_fechada.S3PeloAws() if maquina_pronta() else None
        entrada = aviso_do_arquivo_novo.confere(FONTE, hoje(), s3, pendentes, AVISOS)
    except Exception as erro:  # noqa: BLE001  (o aviso nunca para a rodada do Mac)
        diz(f"aviso do arquivo novo: a conferência falhou ({erro})")
        return None
    if entrada:
        diz(f"aviso do arquivo novo: a pasta de {entrada['dia']} está em {entrada['estado']}")
    return entrada


def rodar(instancia: str, limite_s: float, rel: Relogio | None = None, aba=None) -> int:
    """A rodada da tarefa: a visita ao portal, uma por dia, depois o envio do que está no Mac e ainda não subiu, e por
    fim a conferência do aviso do arquivo novo. O envio e a conferência rodam mesmo quando a visita parou, porque não
    tocam o portal. O código 1 sai quando a visita ou o envio falhou."""
    try:
        codigo = baixa(instancia, limite_s, rel, aba)
    finally:
        enviou = manda_pendente(pasta_base(instancia))
        confere_a_carga(pasta_base(instancia))
    return codigo or int(not enviou)


def o_que_aconteceu(item: dict) -> str:
    """A linha do log de um pacote que fechou."""
    nome = f"{item['ano']} {item['cat']}"
    mostra = ", ".join(f"{k} {v}" for k, v in item["sinais"].items())
    if item["fase"] == "mesmo":
        return f"{nome}: o pacote é o da última vez ({mostra}), e nada foi baixado"
    veio = (f"{item['bytes']} bytes, {item['membros']} arquivos, {item['linhas_contratos']} linhas de contrato, gerado "
            f"no tribunal em {item['gerado_no_tribunal_em']}, chegou em {item.get('chegou_s')} s ({mostra})")
    return f"{nome}: {veio}" + (", com o mesmo conteúdo da última vez, e não vai para a nuvem" if item["fase"] == "igual" else "")


def o_quadro_no_outro_dia(aba, rel: Relogio, base: Path, st: dict, dia: str) -> str:
    """A primeira coisa que a rodada faz no dia seguinte ao de uma parada no quadro do teste: ler a aba. Devolve "saiu"
    (a visita começa dali, sem recarregar), "reabre" (a caixa está vazia, e o portal pode ser aberto uma vez) ou "fica".
    Só a primeira leitura do dia pode reabrir, e só depois de a caixa seguir vazia por ESPERA_QUADRO_S, porque a página
    que uma pessoa acabou de abrir também começa com a caixa vazia."""
    primeira = st["rodada"].get("lida_em") != dia
    t = le_tela(aba)
    if primeira and caixa_vazia(t):
        rel.dorme(ESPERA_QUADRO_S)
        t = le_tela(aba)
    if not quadro_na_tela(t):
        return "saiu"
    if primeira and caixa_vazia(t):
        return "reabre"
    st["rodada"]["lida_em"] = dia
    agora = CAIXA_VAZIA if caixa_vazia(t) else TESTE_NA_TELA
    if agora != st["situacao"] and not t.get("carregando"):  # o aviso diz o que está na tela hoje
        st.update({"situacao": agora, "quando": agora_txt(),
                   "motivo": MOTIVO_DA_CAIXA_VAZIA if agora == CAIXA_VAZIA else "há um teste de robô na tela"})
        grava_aviso(st, st["rodada"].get("janela"))
    grava_estado(base, st)
    return "fica"


def baixa(instancia: str, limite_s: float, rel: Relogio | None = None, aba=None) -> int:
    """A visita ao portal. Devolve 1 quando ela parou ou quando já houve uma entrada hoje que não terminou bem."""
    rel = rel or Relogio()
    fim = rel.agora() + limite_s
    base = pasta_base(instancia)
    st = carrega_estado(base)
    data = hoje()
    dia = data.isoformat()
    rodada = st.get("rodada") or {}
    continua = st.get("situacao") == "em_andamento" and rodada.get("dia") == dia
    so_le = st.get("situacao") in (TESTE_NA_TELA, CAIXA_VAZIA)
    if st.get("situacao") == "recusa_do_site":
        diz("o site recusou em " + str(st.get("quando")) + ", e nenhuma rodada tenta de novo sem --libera")
        return 1
    if so_le and rodada.get("dia") == dia:
        diz("parou hoje no teste de robô, e não tenta de novo no mesmo dia")
        return 1
    if not continua and not so_le and st.get("ultima_visita") == dia:
        diz(f"a visita de hoje já foi feita ({st.get('situacao')}), e a próxima é amanhã")
        return 0
    if not continua and not so_le and rodada.get("entrada_dia") == dia:
        diz(f"já houve uma entrada no portal hoje ({st.get('situacao')}), e a regra é uma por dia: fica para amanhã")
        return 1
    janela = rodada.get("janela")
    try:
        if not maquina_pronta():
            diz("máquina dormindo ou sem rede: fica para a próxima rodada")
            return 0
        if aba is None:
            janela, criada = janela_de_trabalho()
            aba = Aba(janela)
        else:
            janela, criada = getattr(aba, "janela", 0), False
        if so_le and criada:
            so_le = False  # a janela parada não existe mais, e a que acabou de nascer já é a entrada de hoje
        if so_le:
            quadro = o_quadro_no_outro_dia(aba, rel, base, st, dia)
            if quadro == "fica":
                diz("o quadro do teste de robô continua na tela: nada foi tocado")
                return 1
            if quadro == "reabre":
                so_le = False
                diz("a caixa do teste de robô continua vazia: o portal vai ser aberto de novo, uma vez hoje")
            else:
                diz("o quadro do teste de robô saiu da tela: a visita de hoje começa dali, sem recarregar")
        if continua:
            tela_livre(aba, rel, rodada)
        else:
            guarda_o_que_veio(st)  # a rodada de outro dia que o limite de tempo ou o Mac desligado cortou no meio
            rodada = {"dia": dia, "aberta": True, "pasta": str(base / f"dt={dia}"), "janela": janela,
                      "entrada_dia": dia, "entrada_em": agora_txt(), "desde_ms": int(rel.agora() * 1000), "n401": 0,
                      "itens": plano(data.year)}
            st.update({"situacao": "em_andamento", "motivo": "", "quando": agora_txt(), "rodada": rodada})
            grava_estado(base, st)  # a entrada fica gravada antes de navegar, para nunca haver duas no mesmo dia
            if not so_le:
                como = "janela nova" if criada else aba.abre(ENTRADA)
                diz(f"entrada no portal ({como}), janela {janela}, "
                    f"{aba.ultimo_min if hasattr(aba, 'ultimo_min') else ''}")
                rel.dorme(3)
                rodada["quadro"] = espera_quadro(aba, rel)
                diz(f"quadro do teste: visto aos {rodada['quadro']['visto_s']} s, entrada livre aos "
                    f"{rodada['quadro']['sumiu_s']} s")
        st.update({"situacao": "em_andamento", "motivo": "", "rodada": rodada})
        rodada["janela"] = janela
        grava_estado(base, st)

        def salva() -> None:
            grava_estado(base, st)

        for item in rodada["itens"]:
            if item["fase"] in FECHADO:
                continue
            if item["cat"] == "orgao" and not any(i["ano"] == item["ano"] and i["fase"] == "ok" for i in rodada["itens"]):
                item["fase"] = "dispensado"  # sem Contratos novos do ano, a lista de órgãos dele não é pedida
                continue
            if item["fase"] in ("buscando", "na_pagina") and not json.loads(aba.js(JS_ANDAMENTO)).get("g"):
                item["fase"] = "nada"  # a página foi recarregada e o pedido se perdeu
            try:
                r = baixa_item(aba, rel, item, st, fim, salva)
            except Parada as e:
                if e.situacao != "tela_mudada":
                    raise
                # a tela não tem este pacote, e os outros continuam. No ano corrente que nunca foi baixado, é o portal que
                # ainda não publicou o primeiro pacote do ano, e a visita conta como completa
                ano_novo = (isinstance(e, SemPacote) and item["cat"] == "contrato" and item["ano"] == data.year
                            and f"{data.year}.contrato" not in st.get("pacotes", {}))
                item.update({"fase": "sem_pacote" if ano_novo else "sem_linha", "falha": e.motivo})
                salva()
                diz(f"{item['ano']} {item['cat']}: fora desta rodada ({e.motivo})")
                rel.pausa()
                continue
            if r == "limite":
                diz("limite de tempo desta chamada: a rodada continua na próxima, da mesma aba")
                salva()
                return 0
            diz(o_que_aconteceu(item))
            rel.pausa()
        fecha_rodada(st)
        grava_estado(base, st)
        grava_aviso(st, janela)
        diz(f"visita fechada ({st['situacao']} {st['motivo']}), pastas à espera do envio: {st.get('a_enviar', [])}")
        return int(st["situacao"] not in SEM_PARADA)
    except Parada as e:
        st.update({"situacao": e.situacao, "motivo": e.motivo, "quando": agora_txt()})
        if rodada:
            st["rodada"] = rodada
        guarda_o_que_veio(st)  # o ano que já veio inteiro vai para a nuvem hoje, mesmo com a visita parada
        grava_estado(base, st)
        grava_aviso(st, janela)
        diz(f"PARADA ({e.situacao}): {e.motivo}. A aba ficou como estava.")
        return 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog=f"python -m contato.jobs.{NOME}", description=__doc__.splitlines()[0])
    p.add_argument("--instancia", required=True, choices=("venda", "partido"))
    p.add_argument("--limite-s", type=float, default=2400, help="segundos desta chamada, e a rodada continua depois")
    p.add_argument("--situacao", action="store_true", help="mostra o estado local e sai")
    p.add_argument("--libera", action="store_true", help="tira a trava de recusa do site, depois de lido o log")
    a = p.parse_args(argv)
    base = pasta_base(a.instancia)
    if a.situacao:
        st = carrega_estado(base)
        print(json.dumps({k: v for k, v in st.items() if k != "rodada"}, ensure_ascii=False, indent=1))
        return 0
    if a.libera:
        st = carrega_estado(base)
        st.update({"situacao": "liberado", "motivo": "liberado à mão", "quando": agora_txt()})
        grava_estado(base, st)
        grava_aviso(st)
        return 0
    return rodar(a.instancia, a.limite_s)


if __name__ == "__main__":
    sys.exit(main())
