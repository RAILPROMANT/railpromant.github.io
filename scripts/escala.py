"""Baja de ARCA la escala salarial y los aportes de casas particulares
y actualiza escala.json. Si algo no cierra, no toca nada."""
import json, re, subprocess, sys, urllib.request, datetime, os

MESES = ['Enero','Febrero','Marzo','Abril','Mayo','Junio','Julio','Agosto','Septiembre','Octubre','Noviembre','Diciembre']
REM = 'https://www.afip.gob.ar/casasparticulares/categorias-y-remuneraciones/documentos/{y}/Casas-particulares-remuneraciones-{m:02d}-{yy:02d}.pdf'
APO = 'https://www.afip.gob.ar/casasparticulares/aportes-contribuciones-ART/documentos/{y}/Casas-particulares-aportes-y-contribuciones-{m:02d}-{yy:02d}.pdf'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'escala.json')
MONEY = re.compile(r'\$\s*([-–—]|[\d.]+,\d{2})')

def meses_a_probar():
    hoy = datetime.date.today()
    out = []
    for k in (1, 0, -1, -2, -3):
        m = hoy.month + k; y = hoy.year
        while m > 12: m -= 12; y += 1
        while m < 1: m += 12; y -= 1
        out.append((y, m))
    return out

def bajar_texto(url):
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        data = urllib.request.urlopen(req, timeout=30).read()
    except Exception:
        return None
    if not data.startswith(b'%PDF'):
        return None
    open('/tmp/x.pdf', 'wb').write(data)
    return subprocess.run(['pdftotext', '-layout', '/tmp/x.pdf', '-'], capture_output=True, text=True).stdout

def num(s):
    return None if s in ('-', '–', '—') else float(s.replace('.', '').replace(',', '.'))

def mostrar(txt, titulo):
    print('----- ' + titulo + ' (lineas con $) -----')
    for l in txt.splitlines():
        if '$' in l or re.search(r'supervis|espec|caser|cuidado|general|retiro|hora|mes', l, re.I):
            print('|' + l.rstrip())
    print('-----')

CLAVES = [('supervisor', r'supervis'), ('especificas', r'espec[ií]fic'), ('caseros', r'caser'), ('cuidado', r'cuidado'), ('generales', r'general')]

def cat_de(lines, i):
    for k in (0, 1, -1, 2):
        if 0 <= i + k < len(lines):
            l = lines[i + k]
            if k != 0 and MONEY.search(l):
                continue
            for key, rx in CLAVES:
                if re.search(rx, l, re.I):
                    return key
    return None

def parse_rem(txt):
    lines = txt.splitlines()
    cats = {}
    for i, l in enumerate(lines):
        v = [num(x) for x in MONEY.findall(l)]
        if len(v) < 2:
            continue
        key = cat_de(lines, i)
        if not key or key in cats:
            continue
        vals = [x for x in v if x is not None]
        # columnas del PDF: hora con retiro, hora sin retiro, mes con retiro, mes sin retiro
        if key == 'caseros' and len(vals) >= 2:
            cats[key] = {'con': [vals[0], vals[-1]], 'sin': [vals[0], vals[-1]]}
        elif len(vals) >= 4:
            hs = [x for x in vals if x < 100000]; ms = [x for x in vals if x >= 100000]
            if len(hs) == 2 and len(ms) == 2:
                cats[key] = {'con': [hs[0], ms[0]], 'sin': [hs[1], ms[1]]}
    falta = [k for k, _ in CLAVES if k not in cats]
    if falta:
        raise ValueError('no encontre: ' + ', '.join(falta))
    for k, f in cats.items():
        h1, m1 = f['con']; h2, m2 = f['sin']
        if not (1000 < h1 < m1 and 1000 < h2 < m2 and h1 < 100000 and m1 > 50000):
            raise ValueError('montos raros en ' + k)
    if abs(cats['caseros']['sin'][1] - cats['generales']['sin'][1]) > 1 or abs(cats['cuidado']['con'][1] - cats['generales']['sin'][1]) > 1:
        print('Aviso: las categorias no cierran como siempre, reviso igual')
    return cats

def parse_apo(txt):
    lines = txt.splitlines()
    filas = []
    for l in lines:
        v = [num(x) for x in MONEY.findall(l)]
        if len(v) == 4:
            filas.append([x or 0.0 for x in v])
    if len(filas) < 9:
        raise ValueError('esperaba 9 filas de aportes, hay %d' % len(filas))
    act, jub = filas[0:3], filas[6:9]
    ap = []
    for a, j in zip(act, jub):
        a = a + [0.0] * (4 - len(a)); total = max(a); partes = list(a); partes.remove(total)
        if abs(sum(partes) - total) > .05:
            raise ValueError('las partes no suman el total')
        os_ = round(total - max(j), 2)
        if not any(abs(p - os_) < .05 for p in partes):
            raise ValueError('no encuentro el aporte de obra social')
        resto = list(partes); resto.remove(min(resto, key=lambda p: abs(p - os_)))
        resto.sort()
        ap.append({'os': os_, 'art': resto[0], 'sipa': resto[1]})
    return ap

def main():
    actual = json.load(open(OUT)) if os.path.exists(OUT) else {}
    nuevo = dict(actual)
    for y, m in meses_a_probar():
        t = bajar_texto(REM.format(y=y, m=m, yy=y % 100))
        if t:
            print('Escala encontrada:', y, m)
            try:
                nuevo['cat'] = parse_rem(t)
            except Exception:
                mostrar(t, 'escala %d-%02d' % (y, m)); raise; nuevo['desde'] = '%d-%02d' % (y, m)
            nuevo['vigencia'] = '%s %d' % (MESES[m - 1], y); nuevo['zona'] = 31
            print('Escala', nuevo['vigencia']); break
    for y, m in meses_a_probar():
        t = bajar_texto(APO.format(y=y, m=m, yy=y % 100))
        if t:
            print('Aportes encontrados:', y, m)
            try:
                nuevo['ap'] = parse_apo(t)
            except Exception:
                mostrar(t, 'aportes %d-%02d' % (y, m)); raise; nuevo['apDesde'] = '%d-%02d' % (y, m)
            sig = MESES[m % 12]
            nuevo['apVig'] = '%s %d (vencen en %s)' % (MESES[m - 1], y, sig.lower())
            print('Aportes', nuevo['apVig']); break
    if nuevo.get('desde'):
        nuevo.setdefault('historial', {})[nuevo['desde']] = {'vigencia': nuevo['vigencia'], 'zona': nuevo.get('zona', 31), 'cat': nuevo['cat']}
    if nuevo.get('apDesde'):
        nuevo.setdefault('apHistorial', {})[nuevo['apDesde']] = {'apVig': nuevo['apVig'].split(' (')[0], 'ap': nuevo['ap']}
    # completar meses anteriores que falten en el historial (desde enero del año pasado)
    hoy = datetime.date.today()
    for y in (hoy.year - 1, hoy.year):
        for m in range(1, 13):
            if (y, m) > (hoy.year, hoy.month):
                break
            k = '%d-%02d' % (y, m)
            if k not in nuevo.setdefault('historial', {}):
                t = bajar_texto(REM.format(y=y, m=m, yy=y % 100))
                if t:
                    try:
                        nuevo['historial'][k] = {'vigencia': '%s %d' % (MESES[m - 1], y), 'zona': 31, 'cat': parse_rem(t)}
                        print('Historial escala', k)
                    except Exception as e:
                        print('No pude leer la escala', k, e)
            if k not in nuevo.setdefault('apHistorial', {}):
                t = bajar_texto(APO.format(y=y, m=m, yy=y % 100))
                if t:
                    try:
                        nuevo['apHistorial'][k] = {'apVig': '%s %d' % (MESES[m - 1], y), 'ap': parse_apo(t)}
                        print('Historial aportes', k)
                    except Exception as e:
                        print('No pude leer los aportes', k, e)
    if nuevo == actual:
        print('Sin cambios'); return
    json.dump(nuevo, open(OUT, 'w'), ensure_ascii=False, indent=1)
    print('escala.json actualizado')

if __name__ == '__main__':
    main()
