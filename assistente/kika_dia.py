#!/usr/bin/env python3
"""Assistente da Kika — junta num dossier de texto tudo o que a FOCA sabe sobre um dia de treino
da equipa KIKA (Francisca Martins): Planeamento, Dinâmica Semanal, treino prescrito, tempos
registados, PSE, bem-estar e carga. Só LÊ a cloud (Firestore REST); não grava nada.

Uso:  python3 -I kika_dia.py [AAAA-MM-DD]      (por omissão: hoje, hora de Lisboa)
Sai em stdout um dossier em Markdown para o Claude analisar e escrever a mensagem ao treinador.
"""
import base64, datetime as dt, gzip, json, re, statistics, sys, urllib.request
from zoneinfo import ZoneInfo

PROJ = 'foca-natacao'
KEY_URL = 'https://raw.githubusercontent.com/simaofam/FOCA/main/index.html'
EQUIPA = 'custom:ec_1780398270049_p1mpsb'      # equipa KIKA
NAD = 'mpn74ae9neamp'                           # Francisca Martins
DIAS = ['segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado', 'domingo']
SLOTS = [(d, p) for d in range(7) for p in ('m', 't')]   # ordem das 14 células de carga do Planeamento


def api_key():
    html = urllib.request.urlopen(KEY_URL, timeout=60).read().decode('utf-8', 'replace')
    return re.search(r'apiKey:\s*"([^"]+)"', html).group(1)


def doc(nome, key):
    url = f'https://firestore.googleapis.com/v1/projects/{PROJ}/databases/(default)/documents/seasons/{nome}?key={key}'
    try:
        return json.load(urllib.request.urlopen(url, timeout=90))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def val(v):
    """Firestore REST → valor Python."""
    if v is None: return None
    t, x = next(iter(v.items()))
    if t == 'mapValue': return {k: val(w) for k, w in (x.get('fields') or {}).items()}
    if t == 'arrayValue': return [val(w) for w in (x.get('values') or [])]
    if t == 'integerValue': return int(x)
    if t == 'doubleValue': return float(x)
    if t == 'nullValue': return None
    return x


def carregar(ep, key):
    z = doc(ep.replace('/', '-') + '__z', key)
    f = {k: val(v) for k, v in z['fields'].items()}
    raw = gzip.decompress(base64.b64decode(f['z'])) if f.get('alg') == 'gzip' else None
    if raw is None:
        raise SystemExit('Formato da cloud não suportado (alg=%s)' % f.get('alg'))
    return json.loads(raw), f


def num(x):
    try: return float(str(x).replace(',', '.').strip() or 0)
    except Exception: return 0.0


def seg(t):
    """'4:27' / '1:02.9' / '29.5' / '29,5' → segundos."""
    t = str(t or '').strip().replace(',', '.')
    if not t: return None
    try:
        if ':' in t:
            m, s = t.split(':', 1); return int(m) * 60 + float(s)
        return float(t)
    except Exception:
        return None


def fmt(s):
    if s is None: return '—'
    m, r = divmod(s, 60)
    return f'{int(m)}:{r:05.2f}' if m else f'{r:.2f}'


def d(iso): return dt.date.fromisoformat(iso)


def semana_plano(dia, ano):
    ini = dt.date(ano, 9, 1); ini -= dt.timedelta(days=ini.weekday())
    return (dia - ini).days // 7, ini


def semana_din(dia, ano):
    ini = dt.date(ano, 9, 1); ini += dt.timedelta(days=(7 - ini.weekday()) % 7)
    return (dia - ini).days // 7


def vol_secoes(series):
    tot = 0
    for sec in ('aq', 'at', 'pr', 'rx'):
        for b in (series or {}).get(sec) or []:
            if not b: continue
            v = num(b.get('voltas')) or 1
            for e in b.get('exercises') or []:
                tot += v * (num(e.get('reps')) or 1) * num(e.get('dist'))
    return int(tot)


def ex_txt(e):
    r = num(e.get('reps')) or 1; dd = num(e.get('dist'))
    p = [(f'{r:g}×' if r != 1 else '') + (f'{dd:g}' if dd else ''), e.get('estilo') or '']
    tn = (e.get('tipoNado') or '').strip()
    if tn and tn.lower() != 'normal': p.append(tn)
    if e.get('intensidade'): p.append('[' + e['intensidade'] + ']')
    mat = (e.get('material') or '').strip()
    if mat and mat.lower() != 'sem material': p.append('(' + mat + ')')
    if (e.get('saidas') or '').strip(): p.append('saída ' + e['saidas'].strip())
    if (e.get('alvoManual') or '').strip(): p.append('ALVO ' + e['alvoManual'].strip())
    if (e.get('obs') or '').strip(): p.append('obs: ' + e['obs'].strip())
    return ' '.join(x for x in p if x)


def principal(s):
    out, por_int = [], {}
    for b in (s.get('series') or {}).get('pr') or []:
        if not b: continue
        v = int(num(b.get('voltas')) or 1)
        es = [e for e in b.get('exercises') or [] if num(e.get('dist')) or e.get('estilo')]
        if not es: continue
        for e in es:
            m = v * (num(e.get('reps')) or 1) * num(e.get('dist'))
            i = (e.get('intensidade') or '—').strip() or '—'
            por_int[i] = por_int.get(i, 0) + m
        t = ' + '.join(ex_txt(e) for e in es)
        out.append(f'{v}× [ {t} ]' if v > 1 else t)
    return out, por_int


def faltou(s):
    for p in s.get('presencas') or []:
        if p and p.get('id') == NAD and p.get('estado') in ('ausente', 'falta', 'faltou'):
            return True
    return False


def main():
    lx = ZoneInfo('Europe/Lisbon')
    hoje = d(sys.argv[1]) if len(sys.argv) > 1 else dt.datetime.now(lx).date()
    ano = hoje.year if hoje.month >= 9 else hoje.year - 1
    ep = f'{ano}/{ano + 1}'
    key = api_key()
    D, meta = carregar(ep, key)
    nad = next((n for n in D.get('nadadores', []) if n.get('id') == NAD), {})
    L = []; w = L.append
    w(f'# Dossier KIKA — {DIAS[hoje.weekday()]}, {hoje.strftime("%d/%m/%Y")}')
    w(f'Nadadora: {nad.get("nome", "Francisca Martins")} · época {ep} · dados lidos da FOCA (revisão {meta.get("rev")}, '
      f'gravada {dt.datetime.fromtimestamp((meta.get("ts") or 0) / 1000, lx).strftime("%d/%m %H:%M")} por {meta.get("disp", "?")})')

    # ── Planeamento ──
    wi, ini_plano = semana_plano(hoje, ano)
    PW = ((D.get('planeamentos') or {}).get(EQUIPA) or {}).get('weeks') or {}
    def pw(i): return PW.get(str(i)) or {}
    sem = pw(wi)
    w('\n## Planeamento (semana de %s a %s)' % ((ini_plano + dt.timedelta(weeks=wi)).strftime('%d/%m'), (ini_plano + dt.timedelta(weeks=wi, days=6)).strftime('%d/%m')))
    campos = [('periodo', 'Período'), ('fase', 'Fase'), ('microciclo', 'Microciclo'), ('tipoMc', 'Tipo de microciclo'),
              ('volumeKm', 'Volume previsto (km)'), ('nSess', 'Sessões previstas'), ('horas', 'Horas'), ('mins', 'Minutos'),
              ('compCA', 'Competição alvo (CA)'), ('compCI', 'Competição intermédia (CI)'), ('compCP', 'Competição de preparação (CP)'), ('notas', 'Notas')]
    for k, lbl in campos:
        if sem.get(k) not in (None, '', 0, []): w(f'- {lbl}: {sem[k]}')
    if sem.get('intensidades'): w('- Intensidades da semana: ' + ', '.join(sem['intensidades']))
    c = sem.get('carga') or []
    if c:
        w('- Carga planeada por treino (1–10): ' + ', '.join(f'{DIAS[dd][:3]} {"AM" if p == "m" else "PM"} {c[j]}' for j, (dd, p) in enumerate(SLOTS) if j < len(c) and str(c[j]) not in ('', '0')))
    prox = []
    for i in range(wi, wi + 10):
        q = pw(i)
        for k, t in (('compCA', 'CA'), ('compCI', 'CI'), ('compCP', 'CP')):
            if q.get(k): prox.append(f'{t} {q[k]} (semana de {(ini_plano + dt.timedelta(weeks=i)).strftime("%d/%m")}, daqui a {i - wi} semana(s))')
    for comp in D.get('competicoes', []):
        if comp.get('isRPImport') or not comp.get('data'): continue
        if hoje.isoformat() <= comp['data'] <= (hoje + dt.timedelta(days=70)).isoformat():
            prox.append(f'{comp.get("nome")} em {d(comp["data"]).strftime("%d/%m")} (daqui a {(d(comp["data"]) - hoje).days} dias, calendário)')
    if prox: w('- Próximas competições: ' + '; '.join(prox))
    for i in (wi + 1,):
        q = pw(i)
        if q: w(f'- Semana seguinte: micro {q.get("microciclo", "?")} · {q.get("tipoMc", "")} · {q.get("volumeKm", "?")} km · {q.get("nSess", "?")} sessões · {", ".join(q.get("intensidades") or [])}')

    # ── Dinâmica ──
    di = semana_din(hoje, ano)
    DH = (((D.get('dinamicasHabit') or {}).get(EQUIPA) or {}).get('weeks') or {})
    def din(dia):
        for p in D.get('dinamicasPont') or []:
            if p.get('escalao') == EQUIPA and p.get('dataIni', '') <= dia.isoformat() <= p.get('dataFim', ''):
                dd = (p.get('dias') or [None] * 7)[dia.weekday()]
                if dd: return dd, 'pontual'
        wk = DH.get(str(semana_din(dia, ano))) or {}
        dd = (wk.get('dias') or [None] * 7)
        return (dd[dia.weekday()] if dia.weekday() < len(dd) else None), 'habitual'
    w('\n## Dinâmica Semanal')
    for dia in (hoje, hoje + dt.timedelta(days=1)):
        dd, fonte = din(dia)
        partes = []
        for p, nome in (('m', 'manhã'), ('t', 'tarde')):
            x = (dd or {}).get(p) or {}
            if x.get('vol') or x.get('ints'):
                pct = x.get('intsPct') or []
                ints = ', '.join(f'{i}{" " + str(pct[k]) + "%" if k < len(pct) and pct[k] else ""}' for k, i in enumerate(x.get('ints') or []))
                partes.append(f'{nome}: {x.get("vol", 0)} m, {ints or "sem intensidade"}, {x.get("duracao") or "?"} min{", ginásio" if x.get("gym") else ""}')
            elif x.get('gym'):
                partes.append(f'{nome}: ginásio')
        w(f'- {DIAS[dia.weekday()]} {dia.strftime("%d/%m")} ({fonte}): ' + ('; '.join(partes) if partes else 'sem nada planeado'))

    # ── Sessões ──
    S = [s for s in D.get('sessoes', []) if s.get('equipa') in (EQUIPA, 'ind:' + NAD) and s.get('data')]
    S.sort(key=lambda s: (s['data'], s.get('hora') or ''))
    def sess_do(dia): return [s for s in S if s['data'] == dia.isoformat()]
    def bloco_sessao(s):
        linhas, pi = principal(s)
        w(f'### {s.get("nome", "")} · {s.get("hora", "")} · objetivo/tipo: {s.get("tipo") or "—"} · macro {s.get("macro") or "—"} · micro {s.get("micro") or "—"} · piscina {s.get("piscina") or "—"}')
        w(f'- Volume total prescrito: {vol_secoes(s.get("series"))} m; série principal: ' + (', '.join(f'{k} {int(v)} m' for k, v in pi.items()) or '—'))
        for t in linhas: w(f'  - {t}')
        if (s.get('notas') or '').strip(): w(f'- Notas: {s["notas"].strip()}')
        if faltou(s): w('- ⚠️ Kika marcada como AUSENTE')
    w('\n## Treino de hoje (prescrito)')
    if not sess_do(hoje): w('- Sem sessões da KIKA hoje.')
    for s in sess_do(hoje): bloco_sessao(s)
    w('\n## Treino de amanhã (prescrito)')
    amanha = hoje + dt.timedelta(days=1)
    if not sess_do(amanha): w('- Ainda sem sessões criadas para amanhã.')
    for s in sess_do(amanha): bloco_sessao(s)

    # ── Tempos registados ──
    R = [r for r in D.get('registosTreino', []) if any(n.get('id') == NAD for n in r.get('nadadores') or [])]
    R.sort(key=lambda r: (r.get('data') or '', r.get('createdAt') or ''))
    def partes_reg(r):
        n = next(x for x in r['nadadores'] if x.get('id') == NAD)
        res = []
        for pi, pt in enumerate(r.get('partes') or []):
            voltas = []
            for vt in (n.get('tempos') or []):
                tt = vt[pi] if pi < len(vt) else []
                voltas.append([seg(x) for x in (tt or []) if seg(x)])
            todos = [x for v in voltas for x in v]
            res.append({'reps': pt.get('reps'), 'dist': str(pt.get('dist')), 'estilo': pt.get('estilo') or '', 'saida': (pt.get('saida') or '').strip(), 'voltas': voltas, 'todos': todos})
        return res, n
    w('\n## Tempos registados hoje (Registo de Treinos)')
    hoje_R = [r for r in R if r.get('data') == hoje.isoformat()]
    if not hoje_R: w('- Ainda não há registo de tempos de hoje.')
    for r in hoje_R:
        ps, n = partes_reg(r)
        w(f'### {r.get("nome", "")} · intensidades {", ".join(r.get("intensidades") or [])} · {r.get("voltas", 1)} volta(s)')
        for p in ps:
            if not p['todos']: continue
            vv = ' | '.join(f'volta {k + 1}: ' + ' '.join(fmt(x) for x in v) for k, v in enumerate(p['voltas']) if v)
            w(f'- {p["reps"]}×{p["dist"]} {p["estilo"]} (saída {p["saida"] or "—"}): {vv} → média {fmt(statistics.mean(p["todos"]))}, melhor {fmt(min(p["todos"]))}, pior {fmt(max(p["todos"]))}')
            # mesma parte em registos anteriores (últimos 90 dias)
            ant = []
            ints = set(r.get('intensidades') or [])
            for r2 in R:
                if ints and not ints & set(r2.get('intensidades') or []): continue
                if r2 is r or not (hoje - dt.timedelta(days=90)).isoformat() <= (r2.get('data') or '') < hoje.isoformat(): continue
                for p2 in partes_reg(r2)[0]:
                    if p2['dist'] == p['dist'] and p2['estilo'] == p['estilo'] and p2['todos']:
                        ant.append((r2['data'], r2.get('nome', ''), statistics.mean(p2['todos']), len(p2['todos'])))
            for a in ant[-4:]:
                w(f'  - antes, {d(a[0]).strftime("%d/%m")} ({a[1]}): média {fmt(a[2])} em {a[3]} reps')
        if (n.get('notas') or '').strip(): w(f'- Nota do treinador: {n["notas"].strip()}')
        if (r.get('notas') or '').strip(): w(f'- Notas do registo: {r["notas"].strip()}')

    # ── PSE e avaliação do treinador ──
    w('\n## PSE e avaliação')
    ids_hoje = {s['id'] for s in sess_do(hoje)} | {r['id'] for r in hoje_R}
    av = [a for a in D.get('avaliacoesSerie', []) if a.get('data') == hoje.isoformat() and (a.get('sessaoId') in ids_hoje or a.get('registoId') in ids_hoje)]
    for a in av:
        ex = next((x for x in a.get('excecoes') or [] if x.get('nadadorId') == NAD), {})
        w(f'- Avaliação do treinador: PSE {ex.get("rpe") or a.get("rpe")}, cumprimento {a.get("cumprimento") or "—"}, técnica {a.get("tecnica") or "—"}, {a.get("duracaoMin") or "?"} min' + (f', notas: {a["notas"]}' if a.get('notas') else '') + (f' (exceção Kika: {ex})' if ex else ''))
    if not av: w('- Sem avaliação do treinador registada hoje.')

    # ── Bem-estar (questionário da Kika + registos do treinador) ──
    tok = (D.get('bemEstarLinks') or {}).get(NAD)
    ext = []
    if tok:
        b = doc(ep.replace('/', '-') + '__bem_' + tok, key)
        if b: ext = val(b['fields'].get('entradas')) or []
    BE = ext + [e for e in D.get('bemEstar', []) if e.get('nadadorId') == NAD]
    BE = [e for e in BE if e.get('data')]
    BE.sort(key=lambda e: (e['data'], e.get('per') or '', e.get('ts') or ''))
    ITENS = [('sono', 'sono'), ('fadiga', 'fadiga'), ('dor', 'dores musculares'), ('stress', 'stress'), ('humor', 'humor')]
    def tot(e):
        v = [num(e.get(k)) for k, _ in ITENS if e.get(k) is not None]
        return sum(v) if len(v) == len(ITENS) else None
    w('\n## Bem-estar (0–10 por item; 10 = melhor; total 0–50)')
    rec = [e for e in BE if (hoje - d(e['data'])).days in (0, 1, 2)]
    base = [e for e in BE if 3 <= (hoje - d(e['data'])).days <= 30]
    for e in rec:
        w(f'- {d(e["data"]).strftime("%d/%m")} {"manhã" if e.get("per") == "m" else "tarde" if e.get("per") == "t" else ""}: total {tot(e)}, '
          + ', '.join(f'{lbl} {e.get(k)}' for k, lbl in ITENS) + (f', PSE do treino {e.get("pse")}' if e.get('pse') is not None else '')
          + (f', {e.get("horasSono")} h de sono' if e.get('horasSono') else '') + (f', nota: {e["nota"]}' if (e.get('nota') or '').strip() else ''))
    if not rec: w('- Sem respostas nos últimos 3 dias.')
    if base:
        w(f'- Habitual (média dos dias 3–30 anteriores, {len(base)} respostas): total {statistics.mean([tot(e) for e in base if tot(e) is not None]):.1f}, '
          + ', '.join(f'{lbl} {statistics.mean([num(e.get(k)) for e in base if e.get(k) is not None]):.1f}' for k, lbl in ITENS))

    # ── Carga dos últimos 14 dias (sRPE = PSE × minutos) e volume prescrito ──
    w('\n## Carga dos últimos 14 dias')
    def dur(dia, per):
        dd, _ = din(dia); x = (dd or {}).get(per) or {}
        return x.get('duracao') or 90
    linhas = []
    sem_vol = 0; sem_srpe = 0
    seg_semana = hoje - dt.timedelta(days=hoje.weekday())
    for k in range(13, -1, -1):
        dia = hoje - dt.timedelta(days=k)
        ss = [s for s in sess_do(dia) if not faltou(s)]
        vol = sum(vol_secoes(s.get('series')) for s in ss)
        pses = [(e.get('per'), num(e.get('pse'))) for e in BE if e.get('data') == dia.isoformat() and e.get('pse') is not None]
        srpe = sum(p * dur(dia, per or 'm') for per, p in pses)
        if dia >= seg_semana: sem_vol += vol; sem_srpe += srpe
        linhas.append(f'| {DIAS[dia.weekday()][:3]} {dia.strftime("%d/%m")} | {len(ss)} | {vol} | {", ".join(f"{int(p)}" for _, p in pses) or "—"} | {int(srpe) or "—"} |')
    w('| Dia | Sessões | Volume prescrito (m) | PSE (questionário) | sRPE (PSE×min) |\n|---|---|---|---|---|')
    for l in linhas: w(l)
    if sem.get('volumeKm'):
        w(f'- Semana atual até hoje: {sem_vol / 1000:.1f} km prescritos de {sem.get("volumeKm")} km planeados; sRPE acumulado {int(sem_srpe)}.')

    # ── Últimas notas da Kika / reflexões ──
    notas = [e for e in BE if (e.get('nota') or '').strip() and (hoje - d(e['data'])).days <= 7]
    if notas:
        w('\n## Notas escritas pela Kika (últimos 7 dias)')
        for e in notas: w(f'- {d(e["data"]).strftime("%d/%m")}: {e["nota"].strip()}')

    print('\n'.join(L))


if __name__ == '__main__':
    main()
