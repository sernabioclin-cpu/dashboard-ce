#!/usr/bin/env python3
"""Consolida los dashboards semanales de Consulta Externa (repo sernabioclin-cpu/dashboard-ce)
en 4 archivos JSON {rows, meta} para el tablero 'Historial de Consulta Externa · HGR Reynosa'.
Uso: python3 -I actualizar_ce.py <carpeta_del_repo_clonado> <carpeta_salida>
Además de los 4 JSON, escribe historial_ce.json (todo junto) que lee historial.html en GitHub Pages.
Reglas acordadas con el usuario (2 dic 2026):
 - Se leen todos los .html del repo que contengan un bloque DATA en JSON.
 - Semana = fecha del primer día listado. Si hay varios archivos de la misma semana con datos distintos,
   se usa el de commit más reciente en git; si empatan, se reporta como 'EMPATE' (y se usa el de nombre mayor).
   Excepción (decisión del usuario): si la más reciente trae nombres abreviados ('APELLIDOS, Nombre') y otra
   versión tiene los mismos totales con nombres completos, se usa la de nombres completos.
 - Una semana cuyos totales no cuadren (día/especialidad/profesional) se EXCLUYE y se reporta.
 - Uniones de nombres aprobadas por el usuario: ver ALIAS.
"""
import json, re, sys, os, glob, subprocess, datetime, hashlib
repo, out = sys.argv[1], sys.argv[2]
ALIAS = {
    'REUMATOLOGÃ\x8dA': 'REUMATOLOGÍA',
    'CIRUGÍA MÁXILOFACIAL': 'MÁXILO FACIAL',
    'CIRUJANO ONCÓLOGO': 'CIRUGÍA ONCOLÓGICA',
    'PEDRO SEGUNDO MARTINEZ': 'PEDRO SEGUNDO MARTINEZ AMADOR',
}
fx = lambda s: ALIAS.get(s, s)
MES = {'ene':1,'feb':2,'mar':3,'abr':4,'may':5,'jun':6,'jul':7,'ago':8,'sep':9,'oct':10,'nov':11,'dic':12}
WD = {'Lun':'Lunes','Mar':'Martes','Mié':'Miércoles','Jue':'Jueves','Vie':'Viernes','Sáb':'Sábado','Dom':'Domingo'}
dec = json.JSONDecoder()
report = {'leidos': [], 'sin_datos': [], 'excluidos': [], 'duplicados': [], 'empates': []}

def commit_time(f):
    try:
        r = subprocess.run(['git', '-C', repo, 'log', '-1', '--format=%ct', '--', os.path.basename(f)], capture_output=True, text=True)
        return int(r.stdout.strip() or 0)
    except Exception:
        return 0

def fechas(d):
    # mes y año: tomados del texto de la semana (último mes mencionado)
    txt = d['semana'].lower()
    ms = re.findall(r'(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)', txt)
    y = int(re.findall(r'(20\d\d)', txt)[-1])
    m_fin = MES[ms[-1]]
    nums = [int(l.split()[1]) for l in d['dias']]
    # si el primer día es mayor que el último, la semana empieza en el mes anterior
    m_ini, y_ini = (m_fin, y)
    if nums[0] > nums[-1]:
        m_ini, y_ini = (m_fin - 1, y) if m_fin > 1 else (12, y - 1)
    cur = datetime.date(y_ini, m_ini, nums[0]); res = [cur]
    for n in nums[1:]:
        cur += datetime.timedelta(days=1)
        while cur.day != n: cur += datetime.timedelta(days=1)
        res.append(cur)
    return [x.isoformat() for x in res]

def valida(d):
    T = d['totales']; tot = T['TOTAL']
    ok = (sum(e['TOTAL'] for e in d['especialidades']) == tot and sum(p['TOTAL'] for p in d['profesionales']) == tot
          and sum(x['TOTAL'] for x in d['por_dia']) == tot and T['CE'] + T['SB'] + T['SM'] == tot
          and sum(e['DET'] for e in d['especialidades']) == T['DET'] and len(d['por_dia']) == len(d['dias']))
    return ok

cands = {}
for f in sorted(glob.glob(os.path.join(repo, '*.html'))):
    if os.path.basename(f) == 'historial.html':
        continue  # es el propio tablero, no un dashboard semanal
    t = open(f, encoding='utf-8', errors='replace').read()
    m = re.search(r'(var|const|let) DATA *= *', t)
    try:
        d, _ = dec.raw_decode(t[m.end():]) if m else (None, 0)
        assert isinstance(d, dict) and {'semana', 'dias', 'totales', 'por_dia', 'especialidades', 'profesionales'} <= d.keys()
        fs = fechas(d)
    except Exception:
        report['sin_datos'].append(os.path.basename(f)); continue
    if not valida(d):
        report['excluidos'].append(f"{os.path.basename(f)} ({d['semana']}): totales no cuadran"); continue
    h = hashlib.md5(json.dumps(d, sort_keys=True).encode()).hexdigest()
    cands.setdefault(fs[0], []).append(dict(f=os.path.basename(f), d=d, fs=fs, h=h, ct=commit_time(f)))

weeks = []
for ini, cs in sorted(cands.items()):
    cs.sort(key=lambda c: (c['ct'], c['f']))
    pick = cs[-1]; elegida_por_formato = False
    # Decisión del usuario (2 dic 2026, semana 20-24 jul): si la versión más reciente usa nombres abreviados
    # ('APELLIDOS, Nombre') y otra versión tiene los mismos totales con nombres completos, se usa la de nombres completos.
    fp = lambda c: json.dumps(c['d']['totales'], sort_keys=True)
    std = lambda c: not any(',' in q['nombre'] for q in c['d']['profesionales'])
    if not std(pick):
        alt = [c for c in cs if fp(c) == fp(pick) and std(c)]
        if alt:
            report['duplicados'].append(f"{ini}: {pick['f']} (más reciente) tiene los mismos totales que {alt[-1]['f']} pero nombres abreviados -> se usó {alt[-1]['f']}")
            pick = alt[-1]; elegida_por_formato = True
    if len({c['h'] for c in cs}) > 1 and not elegida_por_formato:
        top = [c for c in cs if c['ct'] == pick['ct'] and c['h'] != pick['h']]
        (report['empates'] if top else report['duplicados']).append(
            f"{ini}: versiones distintas {[c['f'] for c in cs]} -> se usó {pick['f']}" + (' (EMPATE de fecha de subida)' if top else ' (la más reciente)'))
    weeks.append(pick); report['leidos'].append(f"{ini} <- {pick['f']} ({pick['d']['semana']}, total {pick['d']['totales']['TOTAL']})")

sem, dias, esp, prof = [], [], [], []
for w in weeks:
    d, fs = w['d'], w['fs']; T = d['totales']
    sem.append(dict(inicio=fs[0], fin=fs[-1], semana=d['semana'], dias_habiles=len(fs), CE=T['CE'], SB=T['SB'], SM=T['SM'], DET=T['DET'], TOTAL=T['TOTAL'], archivo=w['f']))
    for x, f in zip(d['por_dia'], fs):
        dias.append(dict(fecha=f, inicio=fs[0], dia_semana=WD.get(x['fecha'].split()[0], x['fecha'].split()[0]), CE=x['CE'], SB=x['SB'], SM=x['SM'], DET=x['DET'], TOTAL=x['TOTAL']))
    agg = {}
    for e in d['especialidades']:
        k = fx(e['nombre']); o = agg.setdefault(k, dict(inicio=fs[0], especialidad=k, CE=0, SB=0, SM=0, DET=0, TOTAL=0))
        for c in ('CE', 'SB', 'SM', 'DET', 'TOTAL'): o[c] += e[c]
    esp += agg.values()
    aggp = {}
    for p in d['profesionales']:
        k = fx(p['nombre']); o = aggp.setdefault(k, dict(inicio=fs[0], profesional=k, especialidad=fx(p['tipo']), dias=0, CE=0, SB=0, SM=0, DET=0, TOTAL=0))
        for c in ('dias', 'CE', 'SB', 'SM', 'DET', 'TOTAL'): o[c] += p[c]
    prof += aggp.values()

code = open(__file__, encoding='utf-8').read()
meta = [{"label": "actualizar_ce.py", "value": code, "type": "code", "lang": "python"},
        {"label": "Origen", "value": "github.com/sernabioclin-cpu/dashboard-ce — bloque DATA de cada archivo semanal"},
        {"label": "Generado", "value": datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}]
os.makedirs(out, exist_ok=True)
for n, rows in [('semanas', sem), ('dias', dias), ('especialidades', esp), ('profesionales', prof)]:
    json.dump({"rows": rows, "meta": meta}, open(os.path.join(out, f'ce_{n}.json'), 'w'), ensure_ascii=False)
report['resumen'] = dict(semanas=len(sem), total=sum(s['TOTAL'] for s in sem), ultima=sem[-1]['inicio'] if sem else None)
json.dump(report, open(os.path.join(out, 'reporte.json'), 'w'), ensure_ascii=False, indent=1)
json.dump({"generado": meta[2]["value"], "reporte": report, "semanas": sem, "dias": dias, "especialidades": esp, "profesionales": prof},
          open(os.path.join(out, 'historial_ce.json'), 'w'), ensure_ascii=False, separators=(',', ':'))
print(json.dumps(report, ensure_ascii=False, indent=1))
