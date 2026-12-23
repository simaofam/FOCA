#!/usr/bin/env python3
"""Assistente do Grupo de Controlo (equipa Absolutos) — dossier de texto, só LEITURA da cloud (Firestore REST).

Os nadadores do grupo são os escolhidos na FOCA (⚙️ Grupo de controlo → D.grupoControlo.ids).
O treino, o Planeamento e a Dinâmica Semanal são os dos Absolutos.

Uso:
  python3 -I gc_dia.py [AAAA-MM-DD]            dossier do dia (por omissão: hoje, hora de Lisboa)
  python3 -I gc_dia.py semana [AAAA-MM-DD]     dossier da semana (segunda até ao dia indicado)
Usa as funções de kika_dia.py (tem de estar na mesma pasta).
"""
import datetime as dt, importlib.util, os, statistics, sys
from zoneinfo import ZoneInfo

_spec = importlib.util.spec_from_file_location('kd', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kika_dia.py'))
kd = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(kd)

EQUIPA = 'Absolutos'
ITENS = [('sono', 'sono'), ('fadiga', 'fadiga'), ('dor', 'dores'), ('stress', 'stress'), ('humor', 'humor')]
DIAS = kd.DIAS
num, fmt, seg, d = kd.num, kd.fmt, kd.seg, kd.d


def media(x):
    x = [v for v in x if v is not None]
    return statistics.mean(x) if x else None


def f1(x, suf=''):
    return '—' if x is None else (f'{x:.1f}'.replace('.', ',') + suf)


def norm(e):
    """Resposta de bem-estar na escala 0–10 (as antigas, 1–5, são convertidas)."""
    c = dict(e)
    if c.get('esc') != 10:
        for k, _ in ITENS:
            if c.get(k) is not None: c[k] = max(0.0, (num(c[k]) - 1) * 2.5)
    return c


def tot(e):
    v = [num(e.get(k)) for k, _ in ITENS if e.get(k) is not None]
    return sum(v) if len(v) == len(ITENS) else None


class Ctx:
    def __init__(self, hoje):
        self.hoje = hoje
        self.ano = hoje.year if hoje.month >= 9 else hoje.year - 1
        self.ep = f'{self.ano}/{self.ano + 1}'
        self.key = kd.api_key()
        self.D, self.meta = kd.carregar(self.ep, self.key)
        D = self.D
        ids = ((D.get('grupoControlo') or {}).get('ids') or [])
        self.nads = sorted([n for n in D.get('nadadores', []) if n.get('id') in ids and not n.get('arquivado')], key=lambda n: n.get('nome', ''))
        self.S = [s for s in D.get('sessoes', []) if s.get('data') and self.da_equipa(s)]
        self.S.sort(key=lambda s: (s['data'], s.get('hora') or ''))
        self.BE = {}
        for n in self.nads:
            tok = (D.get('bemEstarLinks') or {}).get(n['id'])
            ext = []
            if tok:
                b = kd.doc(self.ep.replace('/', '-') + '__bem_' + tok, self.key)
                if b: ext = kd.val(b['fields'].get('entradas')) or []
            m = {}
            for e in [dict(x, por='nadador') for x in ext] + [x for x in D.get('bemEstar', []) if x.get('nadadorId') == n['id']]:
                if not e.get('data'): continue
                e = norm(e)
                if tot(e) is None: continue
                k = (e['data'], e.get('per') or '')
                if k not in m or str(e.get('ts') or '') > str(m[k].get('ts') or ''): m[k] = e
            self.BE[n['id']] = [m[k] for k in sorted(m)]

    @staticmethod
    def eq_tokens(s):
        return [x.strip() for x in str(s.get('equipa') or '').split(',') if x.strip()]

    def da_equipa(self, s, nid=None):
        t = self.eq_tokens(s)
        return EQUIPA in t or (nid and 'ind:' + nid in t) or (nid is None and any(x.startswith('ind:') for x in t) and False)

    def sess_do(self, dia, nid=None):
        out = [s for s in self.D.get('sessoes', []) if s.get('data') == dia.isoformat() and (EQUIPA in self.eq_tokens(s) or (nid and 'ind:' + nid in self.eq_tokens(s)))]
        return sorted(out, key=lambda s: s.get('hora') or '')

    @staticmethod
    def estado(s, nid):
        for p in s.get('presencas') or []:
            if p and p.get('id') == nid: return p.get('estado') or ''
        return ''

    def faltou(self, s, nid):
        return self.estado(s, nid) in ('falta', 'doenca', 'estudo', 'ausente', 'faltou')

    def din(self, dia):
        D = self.D
        for p in D.get('dinamicasPont') or []:
            if p.get('escalao') == EQUIPA and p.get('dataIni', '') <= dia.isoformat() <= p.get('dataFim', ''):
                dd = (p.get('dias') or [None] * 7)[dia.weekday()]
                if dd: return dd, 'pontual'
        wk = (((D.get('dinamicasHabit') or {}).get(EQUIPA) or {}).get('weeks') or {}).get(str(kd.semana_din(dia, self.ano))) or {}
        dd = wk.get('dias') or [None] * 7
        return (dd[dia.weekday()] if dia.weekday() < len(dd) else None), 'habitual'

    def dur(self, dia, per):
        dd, _ = self.din(dia); x = (dd or {}).get(per) or {}
        return x.get('duracao') or 90

    def carga_dia(self, nid, dia):
        """(sessões, volume, [(PSE, origem)], sRPE) de um nadador num dia. PSE: questionário > exceção > grupo."""
        ss = [s for s in self.sess_do(dia, nid) if not self.faltou(s, nid)]
        vol = sum(kd.vol_secoes(s.get('series')) for s in ss)
        pse, srpe, usados = [], 0, set()
        for e in self.BE.get(nid, []):
            if e['data'] != dia.isoformat() or e.get('pse') is None: continue
            p = num(e['pse']); m = self.dur(dia, e.get('per') or 'm')
            pse.append((p, 'questionário')); srpe += p * m; usados.add(e.get('per') or '')
        ids = {s['id'] for s in ss}
        for a in self.D.get('avaliacoesSerie', []):
            if a.get('data') != dia.isoformat() or a.get('sessaoId') not in ids: continue
            s = next(x for x in ss if x['id'] == a['sessaoId'])
            per = 'm' if (s.get('hora') or '12:00') < '14:00' else 't'
            if per in usados or '' in usados: continue
            ex = next((x for x in a.get('excecoes') or [] if x.get('nadadorId') == nid), {})
            if ex.get('estado') == 'ausente': continue
            r = num(ex.get('rpe')) or num(a.get('rpe'))
            if not r: continue
            pse.append((r, 'exceção' if ex.get('rpe') else 'grupo')); srpe += r * (num(a.get('duracaoMin')) or 90); usados.add(per)
        return len(ss), vol, pse, srpe

    def semana(self, nid, ini, fim):
        dias = [ini + dt.timedelta(days=k) for k in range((fim - ini).days + 1)]
        c = [self.carga_dia(nid, x) for x in dias]
        sr = [x[3] for x in c]
        sd = statistics.pstdev(sr) if len(sr) >= 4 else 0
        return {'sess': sum(x[0] for x in c), 'vol': sum(x[1] for x in c), 'srpe': sum(sr),
                'pse': media([p for x in c for p, _ in x[2]]), 'mono': (statistics.mean(sr) / sd) if sd else None}

    def registos(self, nid):
        R = [r for r in self.D.get('registosTreino', []) if any(n.get('id') == nid for n in r.get('nadadores') or [])]
        return sorted(R, key=lambda r: (r.get('data') or '', r.get('createdAt') or ''))


def partes_reg(r, nid):
    n = next(x for x in r['nadadores'] if x.get('id') == nid)
    res = []
    for pi, pt in enumerate(r.get('partes') or []):
        voltas = []
        for vt in (n.get('tempos') or []):
            tt = vt[pi] if pi < len(vt) else []
            voltas.append([seg(x) for x in (tt or []) if seg(x)])
        todos = [x for v in voltas for x in v]
        res.append({'reps': pt.get('reps'), 'dist': str(pt.get('dist')), 'estilo': pt.get('estilo') or '', 'saida': (pt.get('saida') or '').strip(), 'voltas': voltas, 'todos': todos})
    return res, n


def bloco_sessao(w, s):
    linhas, pi = kd.principal(s)
    w(f'### {s.get("nome", "")} · {s.get("hora", "")} · objetivo/tipo: {s.get("tipo") or "—"} · macro {s.get("macro") or "—"} · micro {s.get("micro") or "—"}')
    w(f'- Volume prescrito: {kd.vol_secoes(s.get("series"))} m; série principal: ' + (', '.join(f'{k} {int(v)} m' for k, v in pi.items()) or '—'))
    for t in linhas: w(f'  - {t}')
    if (s.get('notas') or '').strip(): w(f'- Notas: {s["notas"].strip()}')


def cabecalho(C, w, titulo):
    lx = ZoneInfo('Europe/Lisbon')
    w(f'# {titulo}')
    w(f'Equipa {EQUIPA} · época {C.ep} · dados da FOCA (revisão {C.meta.get("rev")}, gravada '
      f'{dt.datetime.fromtimestamp((C.meta.get("ts") or 0) / 1000, lx).strftime("%d/%m %H:%M")} por {C.meta.get("disp", "?")})')
    if not C.nads:
        w('\n**O grupo de controlo ainda não tem nadadores** (FOCA → Análise → equipa Absolutos → ⚙️ Grupo de controlo).')
        return False
    links = C.D.get('bemEstarLinks') or {}
    w('Nadadores do grupo (' + str(len(C.nads)) + '): ' + ', '.join(n['nome'] + ('' if links.get(n['id']) else ' (sem link do questionário)') for n in C.nads))
    return True


def planeamento(C, w, dia):
    wi, ini = kd.semana_plano(dia, C.ano)
    PW = ((C.D.get('planeamentos') or {}).get(EQUIPA) or {}).get('weeks') or {}
    sem = PW.get(str(wi)) or {}
    w('\n## Planeamento Absolutos (semana de %s a %s)' % ((ini + dt.timedelta(weeks=wi)).strftime('%d/%m'), (ini + dt.timedelta(weeks=wi, days=6)).strftime('%d/%m')))
    for k, lbl in [('periodo', 'Período'), ('fase', 'Fase'), ('microciclo', 'Microciclo'), ('tipoMc', 'Tipo de microciclo'), ('volumeKm', 'Volume previsto (km)'),
                   ('nSess', 'Sessões previstas'), ('compCA', 'CA'), ('compCI', 'CI'), ('compCP', 'CP'), ('notas', 'Notas')]:
        if sem.get(k) not in (None, '', 0, []): w(f'- {lbl}: {sem[k]}')
    if sem.get('intensidades'): w('- Intensidades: ' + ', '.join(sem['intensidades']))
    prox = []
    for i in range(wi, wi + 10):
        q = PW.get(str(i)) or {}
        for k, t in (('compCA', 'CA'), ('compCI', 'CI'), ('compCP', 'CP')):
            if q.get(k): prox.append(f'{t} {q[k]} (semana de {(ini + dt.timedelta(weeks=i)).strftime("%d/%m")}, daqui a {i - wi} sem.)')
    if prox: w('- Próximas competições do Planeamento: ' + '; '.join(prox))
    q = PW.get(str(wi + 1)) or {}
    if q: w(f'- Semana seguinte: micro {q.get("microciclo", "?")} · {q.get("tipoMc", "")} · {q.get("volumeKm", "?")} km · {", ".join(q.get("intensidades") or [])}')
    return sem


def dinamica(C, w, dias):
    w('\n## Dinâmica Semanal Absolutos')
    for dia in dias:
        dd, fonte = C.din(dia)
        partes = []
        for p, nome in (('m', 'manhã'), ('t', 'tarde')):
            x = (dd or {}).get(p) or {}
            if x.get('vol') or x.get('ints'):
                partes.append(f'{nome}: {x.get("vol", 0)} m, {", ".join(x.get("ints") or []) or "sem intensidade"}, {x.get("duracao") or "?"} min{", ginásio" if x.get("gym") else ""}')
            elif x.get('gym'): partes.append(f'{nome}: ginásio')
        w(f'- {DIAS[dia.weekday()]} {dia.strftime("%d/%m")} ({fonte}): ' + ('; '.join(partes) if partes else 'sem nada planeado'))


def bem_estar_linhas(C, w, nid, desde, ate):
    L = C.BE.get(nid, [])
    rec = [e for e in L if desde.isoformat() <= e['data'] <= ate.isoformat()]
    base = [tot(e) for e in L if 3 <= (ate - d(e['data'])).days <= 30]
    mb = media(base) if len(base) >= 5 else None
    for e in rec:
        t = tot(e)
        flag = ' 🔴' if (t <= 24 or any(num(e.get(k)) <= 2 for k, _ in ITENS)) else (' 🟡' if (t <= 30 or any(num(e.get(k)) <= 4 for k, _ in ITENS) or (mb and t <= mb * 0.8)) else '')
        w(f'  - {d(e["data"]).strftime("%d/%m")} {"AM" if e.get("per") == "m" else "PM" if e.get("per") == "t" else ""}: total {f1(t)}{flag} ('
          + ', '.join(f'{lbl} {f1(num(e.get(k)))}' for k, lbl in ITENS) + ')' + (f', PSE {f1(num(e["pse"]))}' if e.get('pse') is not None else '')
          + (f', {e.get("horasSono")} h sono' if e.get('horasSono') else '') + (f', nota: «{e["nota"].strip()}»' if (e.get('nota') or '').strip() else '')
          + (' [pelo treinador]' if e.get('por') == 'treinador' else ''))
    if not rec: w('  - Sem respostas neste período.')
    w(f'  - Habitual (dias 3–30 antes): {f1(mb) if mb else "ainda sem base (precisa de ≥5 respostas)"}' + (f' em {len(base)} respostas' if mb else ''))
    return rec, mb


def tempos(C, w, nid, desde, ate):
    R = C.registos(nid)
    sel = [r for r in R if desde.isoformat() <= (r.get('data') or '') <= ate.isoformat()]
    for r in sel:
        ps, n = partes_reg(r, nid)
        if not any(p['todos'] for p in ps): continue
        w(f'  - {d(r["data"]).strftime("%d/%m")} {r.get("nome", "")} ({", ".join(r.get("intensidades") or [])}):')
        ints = set(r.get('intensidades') or [])
        for p in ps:
            if not p['todos']: continue
            ant = []
            for r2 in R:
                if r2 is r or (ints and not ints & set(r2.get('intensidades') or [])): continue
                if not (d(r['data']) - dt.timedelta(days=90)).isoformat() <= (r2.get('data') or '') < r['data']: continue
                for p2 in partes_reg(r2, nid)[0]:
                    if p2['dist'] == p['dist'] and p2['estilo'] == p['estilo'] and p2['todos']:
                        ant.append((r2['data'], statistics.mean(p2['todos'])))
            w(f'    - {p["reps"]}×{p["dist"]} {p["estilo"]} (saída {p["saida"] or "—"}): média {fmt(statistics.mean(p["todos"]))}, melhor {fmt(min(p["todos"]))}, pior {fmt(max(p["todos"]))}'
              + (' · antes: ' + '; '.join(f'{d(a[0]).strftime("%d/%m")} {fmt(a[1])}' for a in ant[-3:]) if ant else ''))
        if (n.get('notas') or '').strip(): w(f'    - Nota do treinador: {n["notas"].strip()}')
    if not sel: w('  - Sem tempos registados.')


def dia_main(C):
    hoje = C.hoje; L = []; w = L.append
    if not cabecalho(C, w, f'Dossier GRUPO DE CONTROLO — {DIAS[hoje.weekday()]}, {hoje.strftime("%d/%m/%Y")}'):
        print('\n'.join(L)); return
    planeamento(C, w, hoje)
    amanha = hoje + dt.timedelta(days=1)
    dinamica(C, w, (hoje, amanha))
    w('\n## Treino de hoje (prescrito, Absolutos)')
    if not C.sess_do(hoje): w('- Sem sessões dos Absolutos hoje.')
    for s in C.sess_do(hoje): bloco_sessao(w, s)
    w('\n## Treino de amanhã (prescrito)')
    if not C.sess_do(amanha): w('- Ainda sem sessões criadas para amanhã.')
    for s in C.sess_do(amanha): bloco_sessao(w, s)
    ids_hoje = {s['id'] for s in C.sess_do(hoje)}
    av = [a for a in C.D.get('avaliacoesSerie', []) if a.get('data') == hoje.isoformat() and a.get('sessaoId') in ids_hoje]
    w('\n## Avaliação do treinador (grupo)')
    for a in av:
        w(f'- PSE do grupo {a.get("rpe") or "—"}, cumprimento {a.get("cumprimento") or "—"}, técnica {a.get("tecnica") or "—"}, {a.get("duracaoMin") or "?"} min' + (f', notas: {a["notas"]}' if a.get('notas') else ''))
    if not av: w('- Sem avaliação registada hoje.')

    resp, alertas = 0, []
    w('\n## Por nadador')
    for n in C.nads:
        nid = n['id']
        w(f'\n### {n["nome"]}')
        est = [f'{s.get("nome", "")}: {C.estado(s, nid) or "sem marcação"}' for s in C.sess_do(hoje, nid)]
        if est: w('- Presença hoje: ' + '; '.join(est))
        w('- Bem-estar (últimos 3 dias):')
        rec, mb = bem_estar_linhas(C, w, nid, hoje - dt.timedelta(days=2), hoje)
        hj = [e for e in rec if e['data'] == hoje.isoformat()]
        if hj: resp += 1
        if hj and (tot(hj[-1]) <= 30 or (mb and tot(hj[-1]) <= mb * 0.8)): alertas.append(n['nome'])
        w('- Tempos registados hoje:')
        tempos(C, w, nid, hoje, hoje)
        # carga: 7 dias vs média das 4 semanas anteriores
        a7 = [C.carga_dia(nid, hoje - dt.timedelta(days=k)) for k in range(7)]
        base = []
        for k in range(1, 5):
            dd = [C.carga_dia(nid, hoje - dt.timedelta(days=7 * k + j)) for j in range(7)]
            base.append((sum(x[1] for x in dd), sum(x[3] for x in dd)))
        v7, s7 = sum(x[1] for x in a7), sum(x[3] for x in a7)
        bv = media([b[0] for b in base if b[0]]); bs = media([b[1] for b in base if b[1]])
        pse_hj = C.carga_dia(nid, hoje)[2]
        w(f'- Carga: 7 dias {v7 / 1000:.1f} km e sRPE {int(s7)} · média das 4 semanas anteriores {f1(bv / 1000 if bv else None, " km")} e sRPE {int(bs) if bs else "—"}'
          + (f' · rácio volume {v7 / bv:.2f}' if bv else '') + (f' · rácio carga {s7 / bs:.2f}' if bs and s7 else '')
          + (' · PSE de hoje: ' + ', '.join(f'{f1(p)} ({o})' for p, o in pse_hj) if pse_hj else ''))
    w('\n## Resumo do grupo')
    w(f'- Responderam hoje ao questionário: {resp}/{len(C.nads)}.' + (f' Bem-estar baixo ou abaixo do habitual: {", ".join(alertas)}.' if alertas else ''))
    print('\n'.join(L))


def semana_main(C):
    fim = C.hoje; ini = fim - dt.timedelta(days=fim.weekday()); L = []; w = L.append
    if not cabecalho(C, w, f'Dossier SEMANAL GRUPO DE CONTROLO — {ini.strftime("%d/%m")} a {fim.strftime("%d/%m/%Y")}'):
        print('\n'.join(L)); return
    sem = planeamento(C, w, fim)
    dias = [ini + dt.timedelta(days=k) for k in range((fim - ini).days + 1)]
    ss = [s for x in dias for s in C.sess_do(x)]
    vol = sum(kd.vol_secoes(s.get('series')) for s in ss)
    por_int = {}
    for s in ss:
        for k, v in kd.principal(s)[1].items(): por_int[k] = por_int.get(k, 0) + v
    w('\n## Prescrito aos Absolutos nesta semana')
    w(f'- {len(ss)} sessões, {vol / 1000:.1f} km' + (f' (planeado {sem.get("volumeKm")} km, {sem.get("nSess", "?")} sessões)' if sem.get('volumeKm') else '')
      + '; série principal por intensidade: ' + (', '.join(f'{k} {int(v)} m' for k, v in sorted(por_int.items(), key=lambda x: -x[1])) or '—'))
    for s in ss: w(f'  - {DIAS[d(s["data"]).weekday()][:3]} {d(s["data"]).strftime("%d/%m")} {s.get("hora", "")} {s.get("nome", "")}: ' + ' | '.join(kd.principal(s)[0])[:220])
    nx = [s for k in range(1, 8) for s in C.sess_do(fim + dt.timedelta(days=k))]
    w(f'- Já criado para os próximos 7 dias: {len(nx)} sessões' + (': ' + '; '.join(f'{d(s["data"]).strftime("%d/%m")} {s.get("tipo") or s.get("nome", "")}' for s in nx[:10]) if nx else ''))
    w('\n## Por nadador')
    for n in C.nads:
        nid = n['id']
        w(f'\n### {n["nome"]}')
        a = C.semana(nid, ini, fim)
        ant = [C.semana(nid, ini - dt.timedelta(days=7 * k), ini - dt.timedelta(days=7 * k - 6)) for k in range(1, 5)]
        faltas = [f'{d(s["data"]).strftime("%d/%m")} {C.estado(s, nid)}' for x in dias for s in C.sess_do(x, nid) if C.faltou(s, nid)]
        w(f'- Cumprimento: {a["sess"]} sessões, {a["vol"] / 1000:.1f} km' + (f' · faltas: {", ".join(faltas)}' if faltas else ''))
        w(f'- Carga: sRPE {int(a["srpe"])} (média das 4 anteriores {int(media([x["srpe"] for x in ant if x["srpe"]]) or 0)}), PSE médio {f1(a["pse"])}, monotonia {f1(a["mono"])}')
        be = [tot(e) for e in C.BE.get(nid, []) if ini.isoformat() <= e['data'] <= fim.isoformat()]
        be4 = [tot(e) for e in C.BE.get(nid, []) if (ini - dt.timedelta(days=28)).isoformat() <= e['data'] < ini.isoformat()]
        w(f'- Bem-estar: média da semana {f1(media(be))} em {len(be)} respostas · 4 semanas anteriores {f1(media(be4))} em {len(be4)}')
        notas = [f'{d(e["data"]).strftime("%d/%m")}: «{e["nota"].strip()}»' for e in C.BE.get(nid, []) if ini.isoformat() <= e['data'] <= fim.isoformat() and (e.get('nota') or '').strip()]
        if notas: w('- Notas: ' + '; '.join(notas))
        w('- Tempos registados na semana:')
        tempos(C, w, nid, ini, fim)
    print('\n'.join(L))


def main():
    lx = ZoneInfo('Europe/Lisbon')
    a = sys.argv[1:]
    modo = 'semana' if a and a[0] == 'semana' else 'dia'
    if modo == 'semana': a = a[1:]
    hoje = d(a[0]) if a else dt.datetime.now(lx).date()
    C = Ctx(hoje)
    (semana_main if modo == 'semana' else dia_main)(C)


if __name__ == '__main__':
    main()
