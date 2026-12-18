#!/usr/bin/env python3
"""Weboberfläche für gerber2lmd – läuft z.B. auf einem Raspberry Pi im Schulnetz.

Start:  python3 web/app.py            (Port 8093, alle Schnittstellen)
Umgebungsvariablen: LPKF_PORT, LPKF_HOST, LPKF_DATA (Ablage der Aufträge), LPKF_KEEP (Anzahl Aufträge),
LPKF_CONTROL (Adresse der Plotter-Steuerung: ':8094' = gleicher Rechner Port 8094, oder volle URL, leer = kein Knopf),
LPKF_SAVE_DIR (fertige LMD zusätzlich dort ablegen, Standard ~/LMD, leer = nicht ablegen)
"""
import io, json, os, re, shutil, sys, threading, time, uuid, zipfile
from dataclasses import asdict

from flask import Flask, abort, jsonify, render_template, request, send_file

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from lpkf93s import core, check, detect, preview, dxf  # noqa: E402

DATA = os.path.abspath(os.environ.get('LPKF_DATA', os.path.join(os.path.dirname(__file__), '..', 'data')))
KEEP = int(os.environ.get('LPKF_KEEP', '60'))
SAVE_DIR = os.path.expanduser(os.environ.get('LPKF_SAVE_DIR', '~/LMD').strip())
CONTROL = os.environ.get('LPKF_CONTROL', ':8094').strip()


def _save_copy(lmd, name):
    """Fertige LMD unter ihrem Namen im Ablageordner speichern (gleicher Name wird überschrieben)."""
    if not SAVE_DIR:
        return None, None
    try:
        os.makedirs(SAVE_DIR, exist_ok=True)
        p = os.path.join(SAVE_DIR, os.path.basename(name))
        with open(p + '.part', 'wb') as f:
            f.write(lmd)
        os.replace(p + '.part', p)
        return p, None
    except OSError as e:
        return None, 'LMD konnte nicht in %s gespeichert werden: %s' % (SAVE_DIR, e.strerror or e)


def _control_base():
    if not CONTROL:
        return None
    return ('http://127.0.0.1' + CONTROL) if CONTROL.startswith(':') else CONTROL.rstrip('/')
JOBS = os.path.join(DATA, 'jobs')
os.makedirs(JOBS, exist_ok=True)

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 40 * 1024 * 1024
work_lock = threading.Lock()          # der Pi rechnet immer nur einen Auftrag gleichzeitig
progress_lock = threading.Lock()
PROGRESS = {}                         # jid -> dict(state, frac, text, started)
MAX_FILE = 15 * 1024 * 1024


# ---------------------------------------------------------------- Ablage
def job_dir(jid):
    if not re.fullmatch(r'[0-9a-f]{12}', jid or ''):
        abort(404)
    d = os.path.join(JOBS, jid)
    if not os.path.isdir(d):
        abort(404)
    return d


def load_meta(jid):
    with open(os.path.join(job_dir(jid), 'meta.json'), encoding='utf-8') as f:
        return json.load(f)


def save_meta(jid, meta):
    p = os.path.join(JOBS, jid, 'meta.json')
    with open(p + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.replace(p + '.tmp', p)


def prune():
    js = sorted(os.listdir(JOBS), key=lambda j: os.path.getmtime(os.path.join(JOBS, j)), reverse=True)
    for j in js[KEEP:]:
        shutil.rmtree(os.path.join(JOBS, j), ignore_errors=True)


def safe_rel(name):
    parts = [p for p in re.split(r'[\\/]+', name) if p not in ('', '.', '..')]
    parts = [re.sub(r'[^\w.\- ]', '_', p) for p in parts]
    return '/'.join(parts)


def short_name(s, maxlen=24):
    s = re.sub(r'\.(zip|lmd)$', '', s, flags=re.I)
    s = re.sub(r'[^A-Za-z0-9_\-]+', '_', s).strip('_')
    return (s or 'platine')[:maxlen]


# ---------------------------------------------------------------- Seiten
@app.get('/')
def index():
    return render_template('index.html', tools=core.tool_choices(), tool_dia=core.tool_diameters(),
                           defaults=asdict(core.Options()),
                           roles=detect.ROLES, control=os.environ.get('LPKF_CONTROL', ':8094'))


@app.get('/api/jobs')
def jobs():
    out = []
    for j in sorted(os.listdir(JOBS), key=lambda j: os.path.getmtime(os.path.join(JOBS, j)), reverse=True):
        try:
            m = load_meta(j)
        except Exception:
            continue
        out.append(dict(id=j, name=m.get('name'), created=m.get('created'), status=m.get('status'),
                        ok=m.get('verify_ok'), lmd=m.get('lmd_name')))
    return jsonify(out)


@app.post('/api/upload')
def upload():
    files = request.files.getlist('files')
    if not files:
        return jsonify(error='Keine Datei empfangen.'), 400
    jid = uuid.uuid4().hex[:12]
    d = os.path.join(JOBS, jid, 'files'); os.makedirs(d)
    stored = {}
    project = None

    def keep(rel, data):
        if len(data) > MAX_FILE: return
        rel = safe_rel(rel)
        if not rel: return
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f: f.write(data)
        stored[rel] = data.decode('latin1')

    for f in files:
        raw = f.read()
        if f.filename.lower().endswith('.zip') or raw[:4] == b'PK\x03\x04':
            project = project or os.path.splitext(os.path.basename(f.filename))[0]
            try:
                z = zipfile.ZipFile(io.BytesIO(raw))
            except zipfile.BadZipFile:
                shutil.rmtree(os.path.join(JOBS, jid)); return jsonify(error='%s ist kein gültiges ZIP.' % f.filename), 400
            for zi in z.infolist():
                if zi.is_dir() or zi.file_size > MAX_FILE: continue
                keep(zi.filename, z.read(zi))
        else:
            keep(f.filename, raw)
    if not stored:
        shutil.rmtree(os.path.join(JOBS, jid)); return jsonify(error='Keine verwertbaren Dateien gefunden.'), 400

    # Projektname: Gerber-Jobdatei (Fusion/EAGLE) > ZIP-Name > Kupferdatei
    for n, t in stored.items():
        if n.lower().endswith('.gbrjob'):
            try:
                pid = json.loads(t)['Overall']['Name']['ProjectId']
                project = project or pid
                break
            except Exception:
                pass
    det = detect.detect_all(stored)
    if not project:
        cu = [n for n, (r, _) in det.items() if r in ('dxf', 'top', 'bottom', 'outline')]
        project = os.path.basename(cu[0]).rsplit('.', 1)[0] if cu else 'platine'
    meta = dict(id=jid, name=project, created=time.strftime('%Y-%m-%d %H:%M'), status='hochgeladen',
                files=[dict(name=n, role=r, reason=w, size=len(stored[n])) for n, (r, w) in sorted(det.items())],
                lmd_name=short_name(project) + '.LMD')
    save_meta(jid, meta)
    prune()
    return jsonify(meta)


@app.get('/api/job/<jid>')
def job(jid):
    return jsonify(load_meta(jid))


class InputError(Exception):
    pass


def _build(jid, body):
    """Eingaben und Optionen aus der Anfrage zusammenbauen (gemeinsam für Vorprüfung und Berechnung)."""
    meta = load_meta(jid)
    roles = body.get('roles', {})
    o = body.get('options', {})
    d = os.path.join(job_dir(jid), 'files')
    rd = lambda n: open(os.path.join(d, safe_rel(n)), encoding='latin1').read()

    pick = {r: [n for n, rr in roles.items() if rr == r] for r in detect.ROLES}
    lmd_name = short_name(body.get('lmd_name') or meta['lmd_name']) + '.LMD'

    def num(k, typ, lo, hi, default):
        try: v = typ(o.get(k, default))
        except (TypeError, ValueError): v = default
        return max(lo, min(hi, v))
    dflt = core.Options()

    if pick['dxf']:
        # Frontplatte o.ä. aus einer DXF-Zeichnung – Kupferlagen werden dann nicht verwendet
        if len(pick['dxf']) > 1:
            raise InputError('Bitte nur eine DXF-Zeichnung zuordnen.')
        if any(pick[r] for r in ('top', 'bottom', 'outline', 'drill', 'drill_npth')):
            raise InputError('DXF-Zeichnung und Gerber-Dateien bitte nicht mischen – die anderen Dateien auf „nicht verwenden“ stellen.')
        opt = core.Options(
            cut_tool=o.get('cut_tool') or dflt.cut_tool,
            cut_in_tool=o.get('cut_in_tool') or dflt.cut_in_tool,
            engrave_tool=o.get('engrave_tool') or dflt.engrave_tool,
            tabs=num('tabs', int, 0, 12, dflt.tabs),
            tab_width=num('tab_width', float, 0.2, 5.0, dflt.tab_width),
            marking=bool(o.get('marking', True)),
            mark_tool=o.get('mark_tool') or dflt.mark_tool)
        ops = {str(k): v for k, v in (o.get('dxf_layers') or {}).items() if v in dxf.OPS}
        unit = o.get('dxf_unit') if o.get('dxf_unit') in dxf.UNIT_CHOICES else 'auto'
        inp = dict(dxf=os.path.join(d, safe_rel(pick['dxf'][0])), layer_ops=ops, unit=unit)
        return meta, inp, opt, roles, lmd_name

    for r in ('top', 'bottom', 'outline', 'mask_top', 'mask_bottom'):
        if len(pick[r]) > 1:
            raise InputError('%s ist mehrfach zugeordnet.' % detect.ROLES[r])
    if not pick['outline']:
        raise InputError('Bitte eine Datei als Platinenumriss zuordnen.')
    if not pick['top'] and not pick['bottom']:
        raise InputError('Bitte mindestens eine Kupferlage zuordnen.')
    opt = core.Options(
        iso_tool=o.get('iso_tool') or dflt.iso_tool,
        iso_width=num('iso_width', float, 0.0, 5.0, dflt.iso_width),
        pad_width=num('pad_width', float, 0.0, 5.0, 0.0) if o.get('pads') else 0.0,
        sliver_width=num('sliver_width', float, 0.0, 3.0, 0.5) if o.get('slivers', False) else 0.0,
        passes=num('passes', int, 1, 20, dflt.passes),
        overlap=num('overlap', float, 0.0, 0.9, dflt.overlap),
        rubout_tool=o.get('rubout_tool', dflt.rubout_tool) if o.get('rubout', True) else '',
        rubout_into_iso=num('rubout_into_iso', float, 0.0, 1.0, dflt.rubout_into_iso),
        cut_tool=o.get('cut_tool') or dflt.cut_tool,
        tabs=num('tabs', int, 0, 12, dflt.tabs),
        tab_width=num('tab_width', float, 0.2, 5.0, dflt.tab_width),
        marking=bool(o.get('marking', True)),
        mark_tool=o.get('mark_tool') or dflt.mark_tool,
        drill_map={str(k): str(v) for k, v in (o.get('drill_map') or {}).items() if v and v != 'auto'})
    inp = core.Inputs(top=rd(pick['top'][0]) if pick['top'] else None,
                      bottom=rd(pick['bottom'][0]) if pick['bottom'] else None,
                      outline=rd(pick['outline'][0]),
                      drills=[(rd(n), True) for n in pick['drill']] + [(rd(n), False) for n in pick['drill_npth']],
                      mask_top=rd(pick['mask_top'][0]) if pick['mask_top'] else None,
                      mask_bottom=rd(pick['mask_bottom'][0]) if pick['mask_bottom'] else None)
    return meta, inp, opt, roles, lmd_name


def _copper_json(copper):
    """Kupfer je Seite für die Vektoransicht (vereinfacht, je Polygon: Außenring + Löcher als flache Koordinatenlisten)."""
    out = {}
    for side, geom in copper.items():
        out[side] = [[[round(v, 3) for xy in r.coords for v in xy] for r in [pg.exterior] + list(pg.interiors)]
                     for pg in core.polys(geom.simplify(0.003))]
    return out


@app.post('/api/job/<jid>/precheck')
def job_precheck(jid):
    """Vorprüfung ohne Fräsweg-Berechnung: Engstellen, Bohrungen, Restring. Dauert nur Sekunden."""
    try:
        meta, inp, opt, roles, lmd_name = _build(jid, request.get_json(force=True))
        pc = dxf.precheck(inp['dxf'], opt, inp['layer_ops'], inp['unit']) if isinstance(inp, dict) else core.precheck(inp, opt)
    except InputError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:
        return jsonify(error='Vorprüfung fehlgeschlagen: %s' % e), 422
    b = pc['board']
    x0, y0, x1, y1 = b.bounds
    view = dict(bounds=[x0, y0, x1, y1], board=[[round(x, 3), round(y, 3)] for x, y in b.exterior.coords],
                copper=_copper_json(pc['copper']),
                phases=[dict(phase='Milling' + s, layer='Insulate' + s, label='Kupfer %s (Vorprüfung)' % s, tools={}, items=[])
                        for s in ('Top', 'Bottom') if s in pc['copper']],
                kind='dxf' if isinstance(inp, dict) else 'pcb')
    return jsonify(items=pc['items'], suggestion=pc['suggestion'], view=view)


@app.post('/api/job/<jid>/generate')
def generate(jid):
    try:
        meta, inp, opt, roles, lmd_name = _build(jid, request.get_json(force=True))
    except InputError as e:
        return jsonify(error=str(e)), 400

    with progress_lock:
        st = PROGRESS.get(jid)
        if st and st['state'] in ('wartet', 'rechnet'):
            return jsonify(error='Dieser Auftrag wird bereits berechnet.'), 409
        PROGRESS[jid] = dict(state='wartet', frac=0.0, text='wartet auf freien Rechner …', started=time.time())
    meta.update(status='rechnet'); save_meta(jid, meta)
    threading.Thread(target=_run_job, args=(jid, inp, opt, roles, lmd_name), daemon=True).start()
    return jsonify(started=True), 202


def _set_progress(jid, **kw):
    with progress_lock:
        PROGRESS.setdefault(jid, {}).update(kw)


def _run_job(jid, inp, opt, roles, lmd_name):
    """Berechnung im Hintergrund; der Fortschritt wird über /api/job/<id>/progress abgefragt."""
    with work_lock:                      # der Pi rechnet immer nur einen Auftrag gleichzeitig
        t0 = time.time()
        _set_progress(jid, state='rechnet', started=t0, frac=0.0, text='Start')
        rep = lambda a, b: (lambda f, t: _set_progress(jid, frac=round(a + (b - a) * f, 4), text=t))
        meta = load_meta(jid)
        try:
            if isinstance(inp, dict):   # DXF
                res, lines = dxf.generate(inp['dxf'], opt, inp['layer_ops'], progress=rep(0.0, 0.99), unit=inp['unit'])
                ok = all(g for g, _, _ in lines)
            else:
                res = core.generate(inp, opt, progress=rep(0.0, 0.75))
                ok, lines = check.verify(res.lmd, inp.top, inp.bottom, inp.outline, [t for t, _ in inp.drills],
                                         progress=rep(0.75, 0.99))
            # Ansicht im Browser ist vektorbasiert (Ablaufdaten) – keine PNG-Vorschau mehr nötig
            sides = preview.sides_present(res.lmd)
        except Exception as e:  # Fehler in Eingabedaten verständlich zurückgeben
            meta.update(status='Fehler', error=str(e)); save_meta(jid, meta)
            _set_progress(jid, state='fehler', text='Verarbeitung fehlgeschlagen: %s' % e)
            return

        jd = os.path.join(JOBS, jid)
        with open(os.path.join(jd, 'result.LMD'), 'wb') as f: f.write(res.lmd)
        saved_path, save_error = _save_copy(res.lmd, lmd_name)
        cu_json = _copper_json(res.copper)
        with open(os.path.join(jd, 'copper.json'), 'w') as f:
            json.dump(cu_json, f, separators=(',', ':'))
        with open(os.path.join(jd, 'board.json'), 'w') as f:
            json.dump([[round(x, 3), round(y, 3)] for x, y in res.board.exterior.coords], f)
        seqp = os.path.join(jd, 'sequence.json')
        if os.path.exists(seqp): os.remove(seqp)
        for fm in meta['files']:
            fm['role'] = roles.get(fm['name'], fm['role'])
        meta.update(status='fertig', lmd_name=lmd_name, sides=sides, kind='dxf' if isinstance(inp, dict) else 'pcb', options=dict(asdict(opt), **({'dxf_layers': inp['layer_ops'], 'dxf_unit': inp['unit']} if isinstance(inp, dict) else {})), log=res.log, warnings=res.warnings,
                    verify=[dict(ok=g, text=t, loc=l) for g, t, l in lines], verify_ok=ok, stats=res.stats,
                    marks=res.marks, seconds=round(time.time() - t0, 1), error=None,
                    saved_path=saved_path, save_error=save_error)
        save_meta(jid, meta)
        _set_progress(jid, state='fertig', frac=1.0, text='fertig')


@app.get('/api/job/<jid>/progress')
def job_progress(jid):
    job_dir(jid)
    with progress_lock:
        st = dict(PROGRESS.get(jid) or {})
    if not st:
        m = load_meta(jid)
        st = dict(state={'fertig': 'fertig', 'Fehler': 'fehler'}.get(m.get('status'), 'unbekannt'),
                  frac=1.0 if m.get('status') == 'fertig' else 0.0, text=m.get('error') or m.get('status', ''))
    if 'started' in st:
        st['elapsed'] = round(time.time() - st.pop('started'), 1)
    return jsonify(st)


@app.get('/job/<jid>/preview/<side>.png')
def job_preview(jid, side):
    if side not in ('MillingTop', 'MillingBottom'): abort(404)
    p = os.path.join(job_dir(jid), 'preview_%s.png' % side)
    if not os.path.exists(p): abort(404)
    return send_file(p, mimetype='image/png', max_age=0)


@app.post('/api/job/<jid>/drillinfo')
def job_drillinfo(jid):
    """Bohrübersicht je Durchmesser für die aktuelle Lagenzuordnung (Via-Hinweis, Restring, Standardbohrer)."""
    d = os.path.join(job_dir(jid), 'files')
    roles = (request.get_json(force=True) or {}).get('roles', {})
    rd = lambda n: open(os.path.join(d, safe_rel(n)), encoding='latin1').read()
    pick = lambda r: [n for n, rr in roles.items() if rr == r]
    drills = [(rd(n), True) for n in pick('drill')] + [(rd(n), False) for n in pick('drill_npth')]
    top = rd(pick('top')[0]) if pick('top') else None
    bottom = rd(pick('bottom')[0]) if pick('bottom') else None
    try:
        return jsonify(core.drill_summary(drills, top, bottom))
    except Exception as e:
        return jsonify(error=str(e)), 422


@app.post('/api/job/<jid>/dxfinfo')
def job_dxfinfo(jid):
    """Layer der DXF-Zeichnung mit Inhalt – für die Zuordnung Layer → Bearbeitung."""
    d = os.path.join(job_dir(jid), 'files')
    body = request.get_json(force=True) or {}
    roles = body.get('roles', {})
    unit = body.get('unit') if body.get('unit') in dxf.UNIT_CHOICES else 'auto'
    names = [n for n, r in roles.items() if r == 'dxf']
    if not names:
        return jsonify(error='keine DXF-Zeichnung zugeordnet'), 400
    try:
        return jsonify(dict(dxf.summary(os.path.join(d, safe_rel(names[0])), unit=unit), ops=list(dxf.OPS.items()),
                            units=list(dxf.UNIT_CHOICES.items()), unit=unit))
    except Exception as e:
        return jsonify(error='DXF kann nicht gelesen werden: %s' % e), 422


@app.get('/api/job/<jid>/sequence')
def job_sequence(jid):
    """Ablauf (Reihenfolge der Bahnen/Bohrungen) für den Player – einmal berechnet, dann zwischengespeichert."""
    jd = job_dir(jid)
    p = os.path.join(jd, 'sequence.json')
    if not os.path.exists(p):
        lmd = os.path.join(jd, 'result.LMD')
        if not os.path.exists(lmd): abort(404)
        seq = preview.sequence(open(lmd, 'rb').read())
        bp = os.path.join(jd, 'board.json')
        seq['board'] = json.load(open(bp)) if os.path.exists(bp) else None
        cp = os.path.join(jd, 'copper.json')
        seq['copper'] = json.load(open(cp)) if os.path.exists(cp) else {}
        seq['kind'] = load_meta(jid).get('kind', 'pcb')
        with open(p + '.tmp', 'w') as f: json.dump(seq, f, separators=(',', ':'))
        os.replace(p + '.tmp', p)
    return send_file(p, mimetype='application/json', max_age=0)


@app.get('/job/<jid>/download')
def job_download(jid):
    meta = load_meta(jid)
    p = os.path.join(job_dir(jid), 'result.LMD')
    if not os.path.exists(p): abort(404)
    return send_file(p, mimetype='application/octet-stream', as_attachment=True, download_name=meta['lmd_name'])


@app.post('/api/job/<jid>/send')
def job_send(jid):
    """Fertige LMD an die Plotter-Steuerung (LPKF-93s-control) übergeben – sie erscheint dort als Auftrag."""
    import urllib.request, urllib.error
    meta = load_meta(jid)
    p = os.path.join(job_dir(jid), 'result.LMD')
    base = _control_base()
    if not base:
        return jsonify(error='Keine Plotter-Steuerung eingestellt (LPKF_CONTROL)'), 400
    if not os.path.exists(p):
        return jsonify(error='Noch keine LMD erzeugt'), 404
    name = meta.get('lmd_name') or 'auftrag.LMD'
    bnd = uuid.uuid4().hex
    body = (('--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\n'
             'Content-Type: application/octet-stream\r\n\r\n' % (bnd, name)).encode()
            + open(p, 'rb').read() + ('\r\n--%s--\r\n' % bnd).encode())
    req = urllib.request.Request(base + '/api/job', data=body, method='POST',
                                 headers={'Content-Type': 'multipart/form-data; boundary=' + bnd})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            ans = json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as e:
        try: msg = json.loads(e.read()).get('error')
        except Exception: msg = None
        return jsonify(error='Plotter-Steuerung lehnt ab: %s' % (msg or e)), 502
    except (urllib.error.URLError, OSError, ValueError) as e:
        return jsonify(error='Plotter-Steuerung unter %s nicht erreichbar (%s)' % (base, getattr(e, 'reason', e))), 502
    if not ans.get('ok'):
        return jsonify(error='Plotter-Steuerung: %s' % (ans.get('error') or 'unbekannte Antwort')), 502
    return jsonify(ok=True, name=name)


@app.post('/api/job/<jid>/delete')
def job_delete(jid):
    shutil.rmtree(job_dir(jid), ignore_errors=True)
    return jsonify(ok=True)


if __name__ == '__main__':
    host = os.environ.get('LPKF_HOST', '0.0.0.0'); port = int(os.environ.get('LPKF_PORT', '8093'))
    try:
        from waitress import serve          # apt install python3-waitress (empfohlen auf dem Pi)
        print('gerber2lmd-Web auf http://%s:%d (waitress)' % (host, port), flush=True)
        serve(app, host=host, port=port, threads=4)
    except ImportError:
        app.run(host=host, port=port, threaded=True)
