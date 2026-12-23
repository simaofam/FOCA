#!/usr/bin/env python3
"""Publica a mensagem do assistente no cartão «🤖 Assistente · Kika» do Dashboard da FOCA.

Grava SÓ no documento 'seasons/<época>__assist_kika' (nunca nos dados da época).
Com --alvo gc grava em 'seasons/<época>__assist_gc' (cartão «🤖 Assistente · Grupo de Controlo», equipa Absolutos):
  {data, ts, texto, hist:[{data, ts, texto}] (últimas 30), memoria?}

Uso:
  python3 -I publicar.py mensagem.md [AAAA-MM-DD] [--tipo diario|semanal|competicao] [--ref ID] [--alvo kika|gc]
                                                           publica a mensagem (por omissão: do dia)
  python3 -I publicar.py --ler                             mostra o documento (inclui a memória)
  python3 -I publicar.py --memoria memoria.md              substitui a memória do assistente
"""
import datetime as dt, json, re, sys, time, urllib.request
from zoneinfo import ZoneInfo

PROJ = 'foca-natacao'
KEY_URL = 'https://raw.githubusercontent.com/simaofam/FOCA/main/index.html'


def api_key():
    html = urllib.request.urlopen(KEY_URL, timeout=60).read().decode('utf-8', 'replace')
    return re.search(r'apiKey:\s*"([^"]+)"', html).group(1)


def ep_de(dia):
    a = dia.year if dia.month >= 9 else dia.year - 1
    return f'{a}-{a + 1}'


ALVO = '__assist_gc' if ('--alvo' in sys.argv and sys.argv[sys.argv.index('--alvo') + 1] == 'gc') else '__assist_kika'


def url(dia, key, extra=''):
    return f'https://firestore.googleapis.com/v1/projects/{PROJ}/databases/(default)/documents/seasons/{ep_de(dia)}{ALVO}?key={key}{extra}'


def val(v):
    if v is None: return None
    t, x = next(iter(v.items()))
    if t == 'mapValue': return {k: val(w) for k, w in (x.get('fields') or {}).items()}
    if t == 'arrayValue': return [val(w) for w in (x.get('values') or [])]
    if t == 'integerValue': return int(x)
    if t == 'doubleValue': return float(x)
    if t == 'nullValue': return None
    return x


def fs(v):
    if v is None: return {'nullValue': None}
    if isinstance(v, bool): return {'booleanValue': v}
    if isinstance(v, int): return {'integerValue': str(v)}
    if isinstance(v, float): return {'doubleValue': v}
    if isinstance(v, str): return {'stringValue': v}
    if isinstance(v, list): return {'arrayValue': {'values': [fs(x) for x in v]}}
    if isinstance(v, dict): return {'mapValue': {'fields': {k: fs(x) for k, x in v.items()}}}
    raise TypeError(type(v))


def ler(dia, key):
    try:
        j = json.load(urllib.request.urlopen(url(dia, key), timeout=60))
        return {k: val(v) for k, v in (j.get('fields') or {}).items()}
    except urllib.error.HTTPError as e:
        if e.code == 404: return {}
        raise


def gravar(dia, key, campos):
    mask = ''.join(f'&updateMask.fieldPaths={k}' for k in campos)
    body = json.dumps({'fields': {k: fs(v) for k, v in campos.items()}}).encode()
    req = urllib.request.Request(url(dia, key, mask), data=body, method='PATCH', headers={'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(req, timeout=60))


def main():
    lx = ZoneInfo('Europe/Lisbon')
    hoje = dt.datetime.now(lx).date()
    key = api_key()
    a = sys.argv[1:]
    if '--alvo' in a: i = a.index('--alvo'); a = a[:i] + a[i + 2:]
    if not a or a[0] == '--ler':
        print(json.dumps(ler(hoje, key), ensure_ascii=False, indent=1)); return
    if a[0] == '--memoria':
        texto = open(a[1], encoding='utf-8').read()
        gravar(hoje, key, {'memoria': texto, 'memoriaTs': int(time.time() * 1000)})
        print('memória gravada (%d caracteres)' % len(texto)); return
    tipo = a[a.index('--tipo') + 1] if '--tipo' in a else 'diario'
    ref = a[a.index('--ref') + 1] if '--ref' in a else ''
    pos = [x for i, x in enumerate(a) if not x.startswith('--') and (i == 0 or a[i - 1] not in ('--tipo', '--ref'))]
    texto = open(pos[0], encoding='utf-8').read().strip()
    dia = dt.date.fromisoformat(pos[1]) if len(pos) > 1 else hoje
    atual = ler(dia, key)
    ts = int(time.time() * 1000)
    hist = [h for h in (atual.get('hist') or []) if h and not (h.get('data') == dia.isoformat() and (h.get('tipo') or 'diario') == tipo)]
    novo = {'data': dia.isoformat(), 'ts': ts, 'texto': texto, 'tipo': tipo}
    if ref: novo['ref'] = ref
    hist.append(novo)
    hist = sorted(hist, key=lambda h: (h.get('data') or '', h.get('ts') or 0))[-40:]
    gravar(dia, key, {'data': dia.isoformat(), 'ts': ts, 'texto': texto, 'tipo': tipo, 'ref': ref, 'hist': hist})
    print('publicado no Dashboard da FOCA (%s): %s · %s (%d caracteres, %d no histórico)' % ('Grupo de Controlo' if ALVO == '__assist_gc' else 'Kika', dia.isoformat(), tipo, len(texto), len(hist)))


if __name__ == '__main__':
    main()
