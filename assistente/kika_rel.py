#!/usr/bin/env python3
"""Assistente da Kika — dossiers do BALANÇO SEMANAL e do RELATÓRIO PRÉ-COMPETIÇÃO (só leitura).

  python3 -I kika_rel.py semana [AAAA-MM-DD]        semana de segunda até ao dia indicado (por omissão: hoje)
  python3 -I kika_rel.py competicao [AAAA-MM-DD]    próxima competição da Kika (convocatória) nos 7 dias seguintes
  python3 -I kika_rel.py site [AAAA-MM-DD]          dados do site Controlo de Treino (últimos 7 dias)
  python3 -I kika_rel.py competicao-auto            só se faltarem 1–3 dias e ainda não houver relatório publicado;
                                                    senão escreve SEM_RELATORIO
"""
import datetime as dt, os, re, statistics, sys, urllib.request, csv, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kika_dia import (api_key, carregar, doc, val, num, seg, fmt, d, semana_plano, semana_din, vol_secoes,
                      principal, faltou, EQUIPA, NAD, DIAS, SLOTS)
from zoneinfo import ZoneInfo

LX = ZoneInfo('Europe/Lisbon')
ITENS = [('sono', 'sono'), ('fadiga', 'fadiga'), ('dor', 'dores'), ('stress', 'stress'), ('humor', 'humor')]
# Site «Controlo de Treino KIKA» (Google Sheets publicadas): carga/ACWR/prontidão, ciclo, peso
SHEETS = 'https://docs.google.com/spreadsheets/d/e/2PACX-1vSvtuvPhiPYCRlCraEiXsEfkYGJCTSCyg6Go6D22Jmf7vz3feVa1kqFx4E2Ex2FdttqeqYcjXaXHslT/pub?single=true&output=csv&gid='
GID = {'treino': '0', 'analises': '18532615', 'ciclo': '1335334485', 'peso': '850634991'}


class Ctx:
    def __init__(self, hoje):
        self.hoje = hoje
        self.ano = hoje.year if hoje.month >= 9 else hoje.year - 1
        self.ep = f'{self.ano}/{self.ano + 1}'
        self.key = api_key()
        self.D, self.meta = carregar(self.ep, self.key)
        D = self.D
        self.PW = ((D.get('planeamentos') or {}).get(EQUIPA) or {}).get('weeks') or {}
        self.DH = (((D.get('dinamicasHabit') or {}).get(EQUIPA) or {}).get('weeks') or {})
        self.S = sorted([s for s in D.get('sessoes', []) if s.get('equipa') in (EQUIPA, 'ind:' + NAD) and s.get('data')], key=lambda s: (s['data'], s.get('hora') or ''))
        self.R = sorted([r for r in D.get('registosTreino', []) if any(n.get('id') == NAD for n in r.get('nadadores') or [])], key=lambda r: (r.get('data') or '', r.get('createdAt') or ''))
        tok = (D.get('bemEstarLinks') or {}).get(NAD)
        ext = []
        if tok:
            b = doc(self.ep.replace('/', '-') + '__bem_' + tok, self.key)
            if b: ext = val(b['fields'].get('entradas')) or []
        self.BE = sorted([e for e in ext + [e for e in D.get('bemEstar', []) if e.get('nadadorId') == NAD] if e.get('data')], key=lambda e: (e['data'], e.get('per') or ''))
        _, self.ini_plano = semana_plano(hoje, self.ano)

    def pw(self, dia):
        wi, _ = semana_plano(dia, self.ano); return self.PW.get(str(wi)) or {}, wi

    def din(self, dia):
        for p in self.D.get('dinamicasPont') or []:
            if p.get('escalao') == EQUIPA and p.get('dataIni', '') <= dia.isoformat() <= p.get('dataFim', ''):
                dd = (p.get('dias') or [None] * 7)[dia.weekday()]
                if dd: return dd
        wk = self.DH.get(str(semana_din(dia, self.ano))) or {}
        dd = wk.get('dias') or []
        return dd[dia.weekday()] if dia.weekday() < len(dd) else None

    def sess(self, dia): return [s for s in self.S if s['data'] == dia.isoformat()]

    def srpe(self, dia):
        tot = 0; pses = []
        for e in self.BE:
            if e.get('data') == dia.isoformat() and e.get('pse') is not None:
                x = (self.din(dia) or {}).get(e.get('per') or 'm') or {}
                tot += num(e['pse']) * (x.get('duracao') or 90); pses.append(int(num(e['pse'])))
        return tot, pses

    def be_tot(self, e):
        v = [num(e.get(k)) for k, _ in ITENS if e.get(k) is not None]
        return sum(v) if len(v) == len(ITENS) else None

    def partes(self, r):
        n = next(x for x in r['nadadores'] if x.get('id') == NAD); res = []
        for pi, pt in enumerate(r.get('partes') or []):
            voltas = [[seg(x) for x in ((vt[pi] if pi < len(vt) else []) or []) if seg(x)] for vt in (n.get('tempos') or [])]
            todos = [x for v in voltas for x in v]
            res.append({'reps': pt.get('reps'), 'dist': str(pt.get('dist')), 'estilo': pt.get('estilo') or '', 'saida': (pt.get('saida') or '').strip(), 'voltas': voltas, 'todos': todos})
        return res, n

    def bloco_registo(self, w, r, antes_dias=90):
        ps, n = self.partes(r)
        w(f'### {d(r["data"]).strftime("%d/%m")} · {r.get("nome", "")} · {", ".join(r.get("intensidades") or [])}')
        ints = set(r.get('intensidades') or [])
        for p in ps:
            if not p['todos']: continue
            vv = ' | '.join(f'v{k + 1}: ' + ' '.join(fmt(x) for x in v) for k, v in enumerate(p['voltas']) if v)
            w(f'- {p["reps"]}×{p["dist"]} {p["estilo"]} (saída {p["saida"] or "—"}): {vv} → média {fmt(statistics.mean(p["todos"]))}, melhor {fmt(min(p["todos"]))}')
            ant = []
            for r2 in self.R:
                if r2 is r or (ints and not ints & set(r2.get('intensidades') or [])): continue
                if not (d(r['data']) - dt.timedelta(days=antes_dias)).isoformat() <= (r2.get('data') or '') < r['data']: continue
                for p2 in self.partes(r2)[0]:
                    if p2['dist'] == p['dist'] and p2['estilo'] == p['estilo'] and p2['todos']:
                        ant.append(f'{d(r2["data"]).strftime("%d/%m")} {fmt(statistics.mean(p2["todos"]))}')
            if ant: w('  - mesma série antes (média): ' + ', '.join(ant[-4:]))
        if (n.get('notas') or '').strip(): w(f'- Nota do treinador: {n["notas"].strip()}')

    def forma(self, ate, dias=60):
        """CTL (42 d), ATL (7 d) e frescura = (CTL − ATL)/CTL a partir do sRPE do questionário."""
        ini = ate - dt.timedelta(days=dias - 1); c = a = None; out = []
        kc, ka = 2 / (42 + 1), 2 / (7 + 1)
        for i in range(dias):
            dia = ini + dt.timedelta(days=i); L, _ = self.srpe(dia)
            if c is None: c = a = L
            prev = (c, a)
            c = c + kc * (L - c); a = a + ka * (L - a)
            out.append((dia, L, c, a, (prev[0] - prev[1]) / prev[0] * 100 if prev[0] > 20 and i >= 14 else None))
        return out


def sheet(nome):
    try:
        raw = urllib.request.urlopen(SHEETS + GID[nome], timeout=40).read().decode('utf-8', 'replace')
        return list(csv.DictReader(io.StringIO(raw)))
    except Exception as e:
        return 'ERRO: ' + str(e)[:120]


def _n(x):
    try: return float(str(x).replace(',', '.'))
    except Exception: return None


def _dmy(x):
    x = (x or '').strip()
    for f in ('%Y/%m/%d', '%d/%m/%Y', '%Y-%m-%d'):
        try: return dt.datetime.strptime(x, f).date()
        except Exception: pass
    return None


def fase_ciclo(dia, pausa):
    """Regra do site: 6 dias de pausa + 21 de pílula = 27 dias; menstruação do 3.º ao 6.º dia da pausa."""
    k = (dia - pausa).days % 27 + 1
    if k <= 6: return f'dia {k} do ciclo · pausa' + (' (menstruação)' if 3 <= k <= 6 else '')
    return f'dia {k} do ciclo · pílula, {(k - 7) // 7 + 1}.ª semana'


def controlo_site(w, de, ate, dias_comp=()):
    """Dados do site Controlo de Treino KIKA (Google Sheets publicadas)."""
    w('\n## Site «Controlo de Treino KIKA»')
    T = sheet('treino')
    if isinstance(T, str):
        w(f'- Sem acesso às folhas do site ({T}).')
        return
    linhas = [r for r in T if _dmy(r.get('DATA')) and de <= _dmy(r['DATA']) <= ate and (r.get('FC_BASAL') or r.get('CARGA DIA'))]
    if not linhas:
        w('- Sem registos neste período.')
    else:
        w('| Dia | FC basal | Sono/recup. | PSE AM / PM (min) | Carga | Aguda | Crónica | ACWR | Monotonia | Prontidão | Alerta · conselho · pico |\n|---|---|---|---|---|---|---|---|---|---|---|')
        for r in linhas:
            am = f'{r.get("PSE COMBINADA T1") or "—"} ({r.get("DURAÇÃO MIN_T1 AM") or "—"})'; pm = f'{r.get("PSE COMBINADA T2") or "—"} ({r.get("DURAÇÃO MIN_T2 PM") or "—"})'
            w(f'| {_dmy(r["DATA"]).strftime("%d/%m")} | {r.get("FC_BASAL") or "—"} | {r.get("RECUPERAÇÃO/SONO") or "—"} | {am} / {pm} | {r.get("CARGA DIA") or "—"} | {r.get("CARGA AGUDA") or "—"} | {r.get("CARGA CRONICA") or "—"} | {r.get("RACIO ACWR") or "—"} | {r.get("MONOTONIA INDICE") or "—"} | {r.get("SCORE PRONTIDÃO") or "—"} | {(r.get("ALERTAS") or "").strip()} · {(r.get("CONSELHO TECNICO") or "").strip()} · {(r.get("PREVISÃO PICO") or "").strip()} |')
        fcs = [_n(r.get('FC_BASAL')) for r in T if _dmy(r.get('DATA')) and ate - dt.timedelta(days=35) <= _dmy(r['DATA']) < de and _n(r.get('FC_BASAL'))]
        if fcs: w(f'- FC basal habitual (5 semanas antes): {statistics.mean(fcs):.1f} bpm')
    P = sheet('peso')
    if isinstance(P, list):
        P = [r for r in P if _dmy(r.get('Data'))]
        if P: w('- Peso (últimos registos): ' + '; '.join(f'{_dmy(r["Data"]).strftime("%d/%m/%Y")} {r.get("Peso")} kg' + (f' ({r["Observações"]})' if r.get('Observações') else '') for r in sorted(P, key=lambda r: _dmy(r['Data']))[-3:]))
    A = sheet('analises')
    if isinstance(A, list):
        A = [r for r in A if _dmy(r.get('Data'))]
        if A:
            ult = max(_dmy(r['Data']) for r in A); R = [r for r in A if _dmy(r['Data']) == ult]
            fora = [r for r in R if _n(r.get('Valor')) is not None and ((_n(r.get('Ref Min')) is not None and _n(r['Valor']) < _n(r['Ref Min'])) or (_n(r.get('Ref Max')) is not None and _n(r['Valor']) > _n(r['Ref Max'])))]
            w(f'- Últimas análises: {ult.strftime("%d/%m/%Y")} ({len(R)} parâmetros' + (f', {R[0]["Nota"]}' if R[0].get('Nota') else '') + ')' + ('; fora da referência: ' + ', '.join(f'{r["Parametro"]} {r["Valor"]} ({r.get("Ref Texto") or ""})' for r in fora) if fora else '; todos dentro da referência'))
    C = sheet('ciclo')
    if isinstance(C, list) and dias_comp:
        pausas = sorted(_dmy(r['Data']) for r in C if (r.get('Tipo') or '').upper().startswith('PAUSA') and _dmy(r.get('Data')))
        if pausas:
            p0 = pausas[-1]
            w('- Ciclo (1.º dia da última pausa ' + p0.strftime('%d/%m/%Y') + '): ' + '; '.join(f'{x.strftime("%d/%m")} {fase_ciclo(x, p0)}' for x in dias_comp))


def semana(hoje):
    X = Ctx(hoje); L = []; w = L.append
    seg_ = hoje - dt.timedelta(days=hoje.weekday())
    sem, wi = X.pw(hoje); prox, _ = X.pw(seg_ + dt.timedelta(days=7))
    w(f'# Balanço semanal KIKA — semana de {seg_.strftime("%d/%m")} a {(seg_ + dt.timedelta(days=6)).strftime("%d/%m/%Y")} (dados até {DIAS[hoje.weekday()]} {hoje.strftime("%d/%m")})')
    w('\n## Planeamento')
    w(f'- Esta semana: {sem.get("periodo", "")} · {sem.get("fase", "")} · micro {sem.get("microciclo", "?")} · {sem.get("tipoMc", "")} · {sem.get("volumeKm", "?")} km · {sem.get("nSess", "?")} sessões · intensidades {", ".join(sem.get("intensidades") or [])}')
    c = sem.get('carga') or []
    if c: w('- Carga planeada (1–10): ' + ', '.join(f'{DIAS[dd][:3]} {"AM" if p == "m" else "PM"} {c[j]}' for j, (dd, p) in enumerate(SLOTS) if j < len(c) and str(c[j]) not in ('', '0')))
    w(f'- Semana seguinte: {prox.get("fase", "")} · micro {prox.get("microciclo", "?")} · {prox.get("tipoMc", "")} · {prox.get("volumeKm", "?")} km · {prox.get("nSess", "?")} sessões · {", ".join(prox.get("intensidades") or [])}' + (f' · CA {prox["compCA"]}' if prox.get('compCA') else '') + (f' · CI {prox["compCI"]}' if prox.get('compCI') else ''))
    w('\n## Dia a dia (prescrito vs Dinâmica, PSE e bem-estar)')
    w('| Dia | Sessões (tipo) | Volume prescrito | Dinâmica (vol · int.) | PSE | sRPE | Bem-estar (total/50) |\n|---|---|---|---|---|---|---|')
    tvol = tsr = 0; pi_tot = {}
    for k in range(7):
        dia = seg_ + dt.timedelta(days=k)
        if dia > hoje: break
        ss = [s for s in X.sess(dia) if not faltou(s)]
        vol = sum(vol_secoes(s.get('series')) for s in ss); tvol += vol
        for s in ss:
            for i, m in principal(s)[1].items(): pi_tot[i] = pi_tot.get(i, 0) + m
        dd = X.din(dia) or {}
        dn = ' / '.join(f'{(dd.get(p) or {}).get("vol", 0)} {",".join((dd.get(p) or {}).get("ints") or [])}' for p in ('m', 't') if (dd.get(p) or {}).get('vol'))
        sr, pses = X.srpe(dia); tsr += sr
        bes = [X.be_tot(e) for e in X.BE if e['data'] == dia.isoformat() and X.be_tot(e) is not None]
        w(f'| {DIAS[dia.weekday()][:3]} {dia.strftime("%d/%m")} | {", ".join(f"{s.get("nome")} ({s.get("tipo") or "—"})" for s in ss) or "—"} | {vol} | {dn or "—"} | {", ".join(map(str, pses)) or "—"} | {int(sr) or "—"} | {", ".join(f"{b:g}" for b in bes) or "—"} |')
    w(f'- Total: {tvol / 1000:.1f} km prescritos (planeado {sem.get("volumeKm", "?")} km); série principal por intensidade: ' + ', '.join(f'{k} {int(v)} m' for k, v in sorted(pi_tot.items(), key=lambda x: -x[1])))
    # carga semanal vs 4 semanas anteriores
    sems = []
    for j in range(5):
        a = seg_ - dt.timedelta(weeks=j); tot = 0; diasl = []
        for k in range(7):
            dia = a + dt.timedelta(days=k)
            if dia > hoje: break
            L_, _ = X.srpe(dia); tot += L_; diasl.append(L_)
        mono = (statistics.mean(diasl) / statistics.pstdev(diasl)) if len(diasl) > 2 and statistics.pstdev(diasl) > 0 else None
        sems.append((a, tot, mono))
    w('\n## Carga (sRPE = PSE do questionário × minutos da Dinâmica)')
    for a, tot, mono in sems:
        w(f'- semana de {a.strftime("%d/%m")}: sRPE {int(tot)}' + (f', monotonia {mono:.2f}' if mono else '') + (' ← esta semana (até hoje)' if a == seg_ else ''))
    ant = [t for _, t, _ in sems[1:] if t]
    if ant and sems[0][1]: w(f'- Esta semana vs média das 4 anteriores: {sems[0][1] / statistics.mean(ant) * 100:.0f}% (semana ainda incompleta se for antes de domingo)')
    F = X.forma(hoje)
    if F and F[-1][4] is not None: w(f'- Frescura estimada hoje: {F[-1][4]:+.0f}% (CTL {F[-1][2]:.0f}, ATL {F[-1][3]:.0f}); há 7 dias: {F[-8][4]:+.0f}%' if F[-8][4] is not None else f'- Frescura estimada hoje: {F[-1][4]:+.0f}%')
    w('\n## Bem-estar (0–10, 10 = melhor)')
    def media(de, ate):
        E = [e for e in X.BE if de <= d(e['data']) <= ate]
        if not E: return None
        return len(E), {k: statistics.mean([num(e.get(k)) for e in E if e.get(k) is not None] or [0]) for k, _ in ITENS}, statistics.mean([X.be_tot(e) for e in E if X.be_tot(e) is not None] or [0]), [e.get('nota') for e in E if (e.get('nota') or '').strip()]
    a = media(seg_, hoje); b = media(seg_ - dt.timedelta(days=28), seg_ - dt.timedelta(days=1))
    if a: w(f'- Esta semana ({a[0]} respostas): total {a[2]:.1f}; ' + ', '.join(f'{l} {a[1][k]:.1f}' for k, l in ITENS))
    if b: w(f'- 4 semanas anteriores ({b[0]} respostas): total {b[2]:.1f}; ' + ', '.join(f'{l} {b[1][k]:.1f}' for k, l in ITENS))
    if a and a[3]: w('- Notas da Kika: ' + ' | '.join(a[3]))
    w('\n## Tempos registados na semana')
    RS = [r for r in X.R if seg_.isoformat() <= (r.get('data') or '') <= hoje.isoformat()]
    if not RS: w('- Sem registos de tempos esta semana.')
    for r in RS: X.bloco_registo(w, r)
    av = [a for a in X.D.get('avaliacoesSerie', []) if seg_.isoformat() <= (a.get('data') or '') <= hoje.isoformat() and any(a.get('sessaoId') == s['id'] for s in X.S)]
    if av:
        w('\n## Avaliações do treinador')
        for a_ in av: w(f'- {d(a_["data"]).strftime("%d/%m")}: PSE {a_.get("rpe")}, cumprimento {a_.get("cumprimento") or "—"}, técnica {a_.get("tecnica") or "—"}' + (f', {a_["notas"]}' if a_.get('notas') else ''))
    w('\n## Próxima semana (já criado)')
    ns = [s for s in X.S if (seg_ + dt.timedelta(days=7)).isoformat() <= s['data'] <= (seg_ + dt.timedelta(days=13)).isoformat()]
    if not ns: w('- Ainda sem sessões criadas para a próxima semana.')
    for s in ns:
        l, pi = principal(s)
        w(f'- {DIAS[d(s["data"]).weekday()][:3]} {d(s["data"]).strftime("%d/%m")} {s.get("nome")} ({s.get("tipo") or "—"}): {vol_secoes(s.get("series"))} m; principal ' + ', '.join(f'{k} {int(v)} m' for k, v in pi.items()))
    controlo_site(w, seg_, hoje)
    print('\n'.join(L))


def convocatorias(X):
    out = []
    for c in X.D.get('convocatoriasComp') or []:
        if not any(a.get('id') == NAD for a in c.get('atletas') or []): continue
        datas = sorted(s['data'] for s in c.get('sessoes') or [] if s.get('data'))
        if datas: out.append((d(datas[0]), d(datas[-1]), c))
    return sorted(out, key=lambda x: x[0])


def competicao(hoje, auto=False):
    X = Ctx(hoje)
    cand = [(a, b, c) for a, b, c in convocatorias(X) if 0 < (a - hoje).days <= (3 if auto else 7)]
    if not cand: print('SEM_RELATORIO (nenhuma competição da Kika nos próximos %d dias)' % (3 if auto else 7)); return
    ini, fim, c = cand[0]
    if auto:
        A = doc(X.ep.replace('/', '-') + '__assist_kika', X.key)
        hist = (val(A['fields'].get('hist')) or []) if A else []
        if any(h and h.get('tipo') == 'competicao' and h.get('ref') == c['id'] for h in hist):
            print('SEM_RELATORIO (relatório de «%s» já publicado)' % c.get('nome')); return
    L = []; w = L.append
    w(f'# Relatório pré-competição KIKA — {c.get("nome")}')
    w(f'REF: {c["id"]}')
    w(f'- {c.get("data")} · {c.get("local") or ""} · piscina {c.get("piscina") or "—"} · começa daqui a {(ini - hoje).days} dia(s)')
    sem, _ = X.pw(ini)
    w(f'- Planeamento dessa semana: {sem.get("fase", "")} · micro {sem.get("microciclo", "?")} · {sem.get("tipoMc", "")}' + (f' · CA {sem["compCA"]}' if sem.get('compCA') else '') + (f' · CI {sem["compCI"]}' if sem.get('compCI') else ''))
    # provas da Kika por sessão
    w('\n## Programa da Kika')
    M = c.get('marcas') or {}; provas_k = []
    minhas = {}
    for k, v in M.items():
        if not v or not k.startswith(NAD + '|') or '~' not in k: continue
        sid, pk = k.split('|', 1)[1].split('~', 1)
        m = re.match(r'([A-Z])(\d+)(.*)', pk)
        if m: minhas.setdefault(sid, []).append((m.group(1), int(m.group(2)), m.group(3)))
    for s in sorted(c.get('sessoes') or [], key=lambda s: (s.get('data') or '', s.get('num') or 0)):
        ps = []
        for tipo, dist, est in minhas.get(s.get('id'), []):
            ps.append((f'4×{dist} {est} (estafeta)' if tipo != 'I' else f'{dist} {est}'))
            if tipo == 'I': provas_k.append((dist, est, s))
        if ps:
            w(f'- {s.get("jornada")}ª jornada · {s.get("num")}ª sessão · {d(s["data"]).strftime("%d/%m")} · início {s.get("inicio") or "—"}' + (f' · aquecimento {s["aquecReg"]}' if s.get('aquecReg') else '') + ': ' + ', '.join(ps))
    if not provas_k: w('- (sem provas individuais marcadas para a Kika na convocatória)')
    # objetivos, RP e parciais
    pis = (c.get('piscina') or '').replace(' ', '')
    TO = [t for t in X.D.get('temposObjetivo') or [] if t.get('nadadorId') == NAD]
    res = [(comp, r) for comp in X.D.get('competicoes') or [] for r in comp.get('resultados') or [] if r.get('nadadorId') == NAD and seg(r.get('tempo'))]
    w('\n## Objetivos e referências por prova')
    for dist, est, s in provas_k:
        alvo = next((t for t in TO if str(t.get('dist')) == str(dist) and (t.get('estilo') or '').lower() == (est or '').lower() and (not pis or (t.get('piscina') or '').replace(' ', '') == pis)), None)
        def mesma(r): return re.sub(r'\D', '', r.get('prova') or '')[:4] == str(dist) and (est or '').lower()[:4] in (r.get('prova') or '').lower()
        rp = [(seg(r['tempo']), comp, r) for comp, r in res if mesma(r) and (not pis or (r.get('piscina') or comp.get('piscina') or '').replace(' ', '') == pis)]
        rp_out = [(seg(r['tempo']), comp, r) for comp, r in res if mesma(r) and (r.get('piscina') or comp.get('piscina') or '').replace(' ', '') != pis]
        partes = []
        if alvo: partes.append(f'objetivo {fmt(num(alvo.get("tempo")))}' + (f' ({alvo["notas"]})' if alvo.get('notas') else ''))
        if rp: b = min(rp, key=lambda x: x[0]); partes.append(f'RP {pis} {fmt(b[0])} ({b[1].get("nome")}, {b[1].get("data")})')
        else: partes.append(f'sem RP em {pis or "esta piscina"} na FOCA')
        if rp_out: b = min(rp_out, key=lambda x: x[0]); partes.append(f'melhor na outra piscina {fmt(b[0])} ({b[1].get("nome")})')
        recentes = sorted([(comp.get('data') or '', seg(r['tempo']), comp.get('nome')) for comp, r in res if mesma(r)], reverse=True)[:3]
        if recentes: partes.append('últimas: ' + ', '.join(f'{fmt(t)} {n} {x}' for x, t, n in recentes))
        w(f'- **{dist} {est}** ({d(s["data"]).strftime("%d/%m")}): ' + '; '.join(partes))
    PP = X.D.get('perfilProva') or {}
    if PP.get('nadId') == NAD:
        for dist, est, _ in provas_k:
            pr = (PP.get('provas') or {}).get(str(dist))
            if pr and pr.get('pl'): w(f'- Parciais de referência {dist} (perfil de prova, {PP.get("piscina")}): ' + ' / '.join(f'{x:.2f}' for x in pr['pl']) + (f' (ajuste PC {pr.get("ajPC")})' if pr.get('ajPC') else ''))
    # taper
    w('\n## Taper e estado')
    F = X.forma(hoje, 70)
    for dia, Ld, ctl, atl, tsb in F[-21:]:
        if Ld or dia >= hoje - dt.timedelta(days=6):
            w(f'- {dia.strftime("%d/%m")}: sRPE {int(Ld)}, CTL {ctl:.0f}, ATL {atl:.0f}' + (f', frescura {tsb:+.0f}%' if tsb is not None else ''))
    w('- (frescura: −30% ou menos = muito cansado; −10 a +5 neutro; +5 a +25 fresco = faixa ideal para competir)')
    E = [e for e in X.BE if (hoje - d(e['data'])).days <= 6]; B = [e for e in X.BE if 7 <= (hoje - d(e['data'])).days <= 35]
    if E: w(f'- Bem-estar últimos 7 dias: total {statistics.mean([X.be_tot(e) for e in E if X.be_tot(e) is not None] or [0]):.1f} (habitual {statistics.mean([X.be_tot(e) for e in B if X.be_tot(e) is not None] or [0]):.1f}); ' + ', '.join(f'{l} {statistics.mean([num(e.get(k)) for e in E if e.get(k) is not None] or [0]):.1f}' for k, l in ITENS))
    for e in E:
        if (e.get('nota') or '').strip(): w(f'  - nota {d(e["data"]).strftime("%d/%m")}: {e["nota"].strip()}')
    w('\n## Melhores séries do taper (últimos 21 dias)')
    RS = [r for r in X.R if (hoje - dt.timedelta(days=21)).isoformat() <= (r.get('data') or '') <= hoje.isoformat() and set(r.get('intensidades') or []) & {'PL', 'RITMO', 'VEL', 'MPL', 'TL'}]
    if not RS: w('- Sem registos de séries de intensidade nos últimos 21 dias.')
    for r in RS: X.bloco_registo(w, r)
    w('\n## Treinos até à competição (prescritos)')
    for k in range(0, (ini - hoje).days):
        dia = hoje + dt.timedelta(days=k)
        for s in X.sess(dia):
            l, pi = principal(s)
            w(f'- {dia.strftime("%a %d/%m")} {s.get("nome")} ({s.get("tipo") or "—"}): {vol_secoes(s.get("series"))} m; ' + ' ; '.join(l))
    controlo_site(w, hoje - dt.timedelta(days=13), hoje, [ini + dt.timedelta(days=i) for i in range((fim - ini).days + 1)])
    print('\n'.join(L))


if __name__ == '__main__':
    a = sys.argv[1:] or ['semana']
    dia = d(a[1]) if len(a) > 1 else dt.datetime.now(LX).date()
    if a[0] == 'semana': semana(dia)
    elif a[0] == 'competicao': competicao(dia)
    elif a[0] == 'competicao-auto': competicao(dia, auto=True)
    elif a[0] == 'site':
        L = []; controlo_site(L.append, dia - dt.timedelta(days=6), dia); print('\n'.join(L))
    else: print(__doc__)
