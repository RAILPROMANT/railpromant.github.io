"""Baja de ARCA la escala salarial y los aportes de casas particulares
y actualiza escala.json. Si algo no cierra, no toca nada."""
import json, re, subprocess, sys, urllib.request, datetime, os

MESES = ['Enero','Febrero','Marzo','Abril','Mayo','Junio','Julio','Agosto','Septiembre','Octubre','Noviembre','Diciembre']
REM = 'https://www.afip.gob.ar/casasparticulares/categorias-y-remuneraciones/documentos/{y}/Casas-particulares-remuneraciones-{m:02d}-{yy:02d}.pdf'
APO = 'https://www.afip.gob.ar/casasparticulares/aportes-contribuciones-ART/documentos/{y}/Casas-particulares-aportes-y-contribuciones-{m:02d}-{yy:02d}.pdf'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'escala.json')
MONEY = re.compile(r'\$\s*(-|[\d.]+,\d{2})')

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
    return None if s == '-' else float(s.replace('.', '').replace(',', '.'))

def parse_rem(txt):
    filas = [[num(x) for x in MONEY.findall(l)] for l in txt.splitlines()]
    filas = [f for f in filas if len(f) == 4]
    if len(filas) != 5:
        raise ValueError('esperaba 5 filas, hay %d' % len(filas))
    sup, esp, cas, cui, gen = filas
    # controles: caseros solo sin retiro; caseros sin = generales sin; cuidado con = generales sin
    if not (cas[0] is None and cas[1] is None):
        raise ValueError('caseros con retiro deberia estar vacio')
    if abs(cas[2] - gen[2]) > .01 or abs(cui[0] - gen[2]) > .01:
        raise ValueError('las categorias no cierran')
    for f in (sup, esp, cui, gen):
        if not all(x and x > 1000 for x in f) or not (f[0] < f[1] and f[2] < f[3]):
            raise ValueError('montos raros')
    par = lambda f: {'con': [f[0], f[1]], 'sin': [f[2], f[3]]}
    return {'supervisor': par(sup), 'especificas': par(esp), 'caseros': {'con': [cas[2], cas[3]], 'sin': [cas[2], cas[3]]},
            'cuidado': par(cui), 'generales': par(gen)}

def parse_apo(txt):
    lines = txt.splitlines()
    filas = []
    for l in lines:
        v = [num(x) for x in MONEY.findall(l)]
        if len(v) >= 3 and re.search(r'menos de 12|12 a menos|16 o m', l, re.I):
            filas.append([x or 0.0 for x in v])
    if len(filas) < 9:
        raise ValueError('esperaba 9 filas de aportes, hay %d' % len(filas))
    act, jub = filas[0:3], filas[6:9]
    ap = []
    for a, j in zip(act, jub):
        a = a + [0.0] * (4 - len(a)); total, partes = a[0], a[1:4]
        if abs(sum(partes) - total) > .05:
            raise ValueError('las partes no suman el total')
        os_ = round(total - j[0], 2)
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
            nuevo['cat'] = parse_rem(t); nuevo['desde'] = '%d-%02d' % (y, m)
            nuevo['vigencia'] = '%s %d' % (MESES[m - 1], y); nuevo['zona'] = 31
            print('Escala', nuevo['vigencia']); break
    for y, m in meses_a_probar():
        t = bajar_texto(APO.format(y=y, m=m, yy=y % 100))
        if t:
            nuevo['ap'] = parse_apo(t); nuevo['apDesde'] = '%d-%02d' % (y, m)
            sig = MESES[m % 12]
            nuevo['apVig'] = '%s %d (vencen en %s)' % (MESES[m - 1], y, sig.lower())
            print('Aportes', nuevo['apVig']); break
    if nuevo.get('desde'):
        nuevo.setdefault('historial', {})[nuevo['desde']] = {'vigencia': nuevo['vigencia'], 'zona': nuevo.get('zona', 31), 'cat': nuevo['cat']}
    if nuevo.get('apDesde'):
        nuevo.setdefault('apHistorial', {})[nuevo['apDesde']] = {'apVig': nuevo['apVig'].split(' (')[0], 'ap': nuevo['ap']}
    if nuevo == actual:
        print('Sin cambios'); return
    json.dump(nuevo, open(OUT, 'w'), ensure_ascii=False, indent=1)
    print('escala.json actualizado')

if __name__ == '__main__':
    main()
