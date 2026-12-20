# -*- coding: utf-8 -*-
# Claude-Bridge für Vectorworks (v0.11.1-mac) – Knopfdruck-Modus mit Sammelfreigabe
# Mac-Anpassung: Bridge-Ordner unter macOS, Plan-Namensvergleich Unicode-normalisiert.
#
# Ablauf: Claude legt Aufträge im Bridge-Ordner unter queue ab
# (Mac: ~/Library/Application Support/VW-Claude-Bridge, Windows: %LOCALAPPDATA%\VW-Claude-Bridge).
# Wenn du dieses Skript startest (Tastenkürzel), werden
#  - fest in DIESEM Skript hinterlegte Lese-Skripte (z. B. Planübersicht)
#    ohne Dialog ausgeführt; sie ändern nichts und enthalten keinen fremden Code,
#  - Aufträge, die NUR lesen oder NEUE Objekte erzeugen (alle vs-Funktionen in
#    NUR_NEU_FUNKTIONEN), ohne Dialog ausgeführt und protokolliert,
#  - alle übrigen verändernden Aufträge GESAMMELT in einem Dialog mit Beschreibung,
#    vollständigem Code, Plan und Erstellzeit angezeigt. Nur nach „Ausführen“
#    laufen sie, sonst werden alle abgelehnt.
# Danach beendet sich das Skript, Vectorworks bleibt normal bedienbar.

import ast
import datetime
import json
import math
import os
import sys
import traceback
import unicodedata

import vs

def _standard_bridge_dir():
    if sys.platform == 'darwin':
        return os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', 'VW-Claude-Bridge')
    return os.path.join(
        os.environ.get('LOCALAPPDATA', os.path.expanduser(r'~\AppData\Local')), 'VW-Claude-Bridge')


BRIDGE_DIR = os.environ.get('VW_BRIDGE_DIR') or _standard_bridge_dir()
QUEUE_DIR = os.path.join(BRIDGE_DIR, 'queue')
ALLOWLIST_DATEI = os.path.join(BRIDGE_DIR, 'vs_erlaubt.txt')
MAX_RANGE = 100000
MAX_CODE_ZEICHEN = 50000

# ---------------------------------------------------------------- Prüfung

ERLAUBTE_KNOTEN = {
    'Module', 'Expr', 'Assign', 'AugAssign', 'Name', 'Load', 'Store', 'Del', 'Constant',
    'Attribute', 'Call', 'keyword', 'BinOp', 'UnaryOp', 'BoolOp', 'Compare',
    'Add', 'Sub', 'Mult', 'Div', 'FloorDiv', 'Mod', 'USub', 'UAdd', 'Not', 'And', 'Or',
    'Eq', 'NotEq', 'Lt', 'LtE', 'Gt', 'GtE', 'In', 'NotIn', 'Is', 'IsNot',
    'If', 'For', 'Break', 'Continue', 'Pass', 'FunctionDef', 'arguments', 'arg', 'Return',
    'Lambda', 'IfExp', 'List', 'Tuple', 'Dict', 'Set', 'ListComp', 'DictComp', 'SetComp',
    'GeneratorExp', 'comprehension', 'Subscript', 'Slice', 'Index', 'JoinedStr',
    'FormattedValue', 'Try', 'ExceptHandler', 'Delete', 'Starred', 'Raise', 'Assert',
    # ältere Python-Versionen
    'Num', 'Str', 'NameConstant',
}
GESPERRTE_NAMEN = {'getattr', 'setattr', 'delattr', 'hasattr', 'eval', 'exec', 'compile', 'open',
                   'globals', 'locals', 'vars', 'dir', 'type', 'object', 'super', 'input',
                   'breakpoint', 'help', 'memoryview', 'format', 'id', 'classmethod',
                   'staticmethod', 'property', 'iter', 'next'}
GESPERRTE_ATTRIBUTE = {'format', 'format_map', 'mro', 'gi_frame', 'f_globals', 'f_locals'}
# Diese Begriffe sperren vs-Funktionen immer, auch wenn sie in der Allowlist stehen.
GESPERRTE_VS_TEILE = ('file', 'export', 'import', 'save', 'menu', 'open', 'close', 'path',
                      'folder', 'script', 'plugin', 'program', 'url', 'web', 'launch',
                      'quit', 'run', 'exec', 'directory', 'print', 'publish', 'send',
                      'readline', 'write', 'rewrite', 'append', 'clipboard', 'preference')
ERLAUBTE_VS_TROTZ_SPERRBEGRIFF = {'GetPrefReal', 'GetPrefInt', 'GetPrefBoolean', 'GetPrefString',
                                  'GetFName', 'IsPolyClosed', 'OpenPoly', 'ClosePoly',
                                  'SetPolyClosed', 'IsPluginFormat', 'GetPluginName',
                                  'CreateCustomObjectPath',
                                  # Symbol-Import aus dem Zubehör-Manager (läuft nur mit Freigabe-Dialog)
                                  'ImportResourceToCurrentFile'}


# Diese Funktionen lesen nur oder erzeugen NEUE Objekte/Klassen/Ebenen. Aufträge,
# die ausschließlich sie verwenden, laufen ohne Dialog. Alles andere (ändern,
# löschen, verschieben, Attribute, Datensätze, Auswahl) braucht die Freigabe.
NUR_NEU_FUNKTIONEN = set("""
FLayer NextLayer GetLName ActLayer ActiveClass ClassNum ClassList GetClass FActLayer LActLayer
NextObj PrevObj FSActLayer NextSObj FInGroup FInLayer GetType GetTypeN GetName GetBBox HCenter
HWidth HHeight HPerim HLength ObjAreaN GetSegPt1 GetSegPt2 GetPolyPt GetVertNum GetRField NumSObj
NumObj GetUnits GetFName GetLayerByName GetObject GetParent GetSymName GetSymLoc GetSymRot
GetArcInfoN GetLocPt Selected Distance PtInPoly GetText GetTextLength LNewObj NumFields GetFldName
Num2Str Num2StrF Str2Num
MoveTo LineTo Line Rect RectangleN Oval OvalN Arc ArcByCenter Poly ClosePoly OpenPoly BeginPoly
EndPoly AddPoint ArcTo Locus Symbol CreateText TextOrigin BeginText EndText CreateCustomObject
CreateCustomObjectN CreatePolyline LinearDim CreateLinearDim CreateLinearDimN
NameClass Layer ReDraw ReDrawAll Message ClrMessage
GetVectorFill BuildResourceList GetNameFromResourceList ResourceListSize GetResourceFromList
BuildResourceList2 GetActualNameFromResourceList
GetObjectUuid GetObjectByUuid GetCVis GetLVis GetOrigin GetOriginInDocUnits GetFillFore GetFillBack
GetFPat GetPenFore GetPenBack GetLW GetLS GetLSN GetPolylineVertex IsPolyClosed GetBBoxN HAngle GetLScale
GetFillPat GetPenPat GetOpacity GetObjectVariableInt GetObjectVariableReal GetObjectVariableString
""".split())


def lade_allowlist():
    namen = set()
    with open(ALLOWLIST_DATEI, 'r', encoding='utf-8') as f:
        for zeile in f:
            zeile = zeile.split('#', 1)[0]
            namen.update(teil for teil in zeile.split() if teil)
    return namen


def vs_erlaubt(name, allowlist):
    if name not in allowlist:
        return False
    if name in ERLAUBTE_VS_TROTZ_SPERRBEGRIFF:
        return True
    klein = name.lower()
    return not any(teil in klein for teil in GESPERRTE_VS_TEILE)


def pruefe_code(code, allowlist):
    """Gibt (fehlerliste, verwendete_vs_funktionen) zurück."""
    if len(code) > MAX_CODE_ZEICHEN:
        return ['Code ist zu lang.'], set()
    try:
        baum = ast.parse(code)
    except SyntaxError as e:
        return ['Syntaxfehler: %s' % e], set()
    eltern = {}
    for knoten in ast.walk(baum):
        for kind in ast.iter_child_nodes(knoten):
            eltern[kind] = knoten
    fehler = []
    vs_funktionen = set()
    for knoten in ast.walk(baum):
        art = type(knoten).__name__
        if art not in ERLAUBTE_KNOTEN:
            if art == 'While':
                fehler.append('while-Schleifen sind nicht erlaubt (for … in range(...) verwenden).')
            elif art in ('Import', 'ImportFrom'):
                fehler.append('Imports sind nicht erlaubt (vs und math sind schon da).')
            else:
                fehler.append("Sprachelement '%s' ist nicht erlaubt." % art)
            continue
        if isinstance(knoten, ast.Name):
            if knoten.id.startswith('_'):
                fehler.append("Name '%s' ist nicht erlaubt." % knoten.id)
            elif knoten.id in GESPERRTE_NAMEN:
                fehler.append("'%s' ist nicht erlaubt." % knoten.id)
            elif knoten.id == 'vs':
                elter = eltern.get(knoten)
                if not (isinstance(elter, ast.Attribute) and elter.value is knoten):
                    fehler.append("'vs' darf nur direkt als vs.Funktion(...) verwendet werden.")
        elif isinstance(knoten, ast.Attribute):
            if knoten.attr.startswith('_'):
                fehler.append("Attribut '%s' ist nicht erlaubt." % knoten.attr)
            elif knoten.attr in GESPERRTE_ATTRIBUTE:
                fehler.append("'.%s' ist nicht erlaubt (f-Strings verwenden)." % knoten.attr)
            elif isinstance(knoten.value, ast.Name) and knoten.value.id == 'vs':
                if not isinstance(knoten.ctx, ast.Load):
                    fehler.append('vs-Funktionen dürfen nicht überschrieben werden.')
                vs_funktionen.add(knoten.attr)
                if not vs_erlaubt(knoten.attr, allowlist):
                    fehler.append("vs.%s ist nicht freigegeben." % knoten.attr)
        elif isinstance(knoten, ast.FunctionDef) and (knoten.decorator_list or knoten.name.startswith('_')):
            fehler.append("Funktion '%s': Dekoratoren/Unterstrich-Namen sind nicht erlaubt." % knoten.name)
        elif isinstance(knoten, ast.arg) and knoten.arg.startswith('_'):
            fehler.append("Parameter '%s' ist nicht erlaubt." % knoten.arg)
    # Doppelte Meldungen entfernen, Reihenfolge behalten
    eindeutig = list(dict.fromkeys(fehler))
    return eindeutig, vs_funktionen


def begrenztes_range(*args):
    r = range(*args)
    if len(r) > MAX_RANGE:
        raise ValueError('range mit mehr als %d Schritten ist nicht erlaubt.' % MAX_RANGE)
    return r


SICHERE_BUILTINS = {
    'abs': abs, 'all': all, 'any': any, 'bool': bool, 'dict': dict, 'enumerate': enumerate,
    'filter': filter, 'float': float, 'int': int, 'isinstance': isinstance, 'len': len,
    'list': list, 'map': map, 'max': max, 'min': min, 'range': begrenztes_range,
    'reversed': reversed, 'round': round, 'set': set, 'sorted': sorted, 'str': str,
    'sum': sum, 'tuple': tuple, 'zip': zip, 'print': lambda *a, **k: None,
    'Exception': Exception, 'ValueError': ValueError, 'TypeError': TypeError,
    'KeyError': KeyError, 'IndexError': IndexError, 'ZeroDivisionError': ZeroDivisionError,
    'True': True, 'False': False, 'None': None,
}

# ---------------------------------------------------------------- Hilfen


def einheiten_pro_zoll():
    try:
        upi = float(vs.GetUnits()[3])
        if upi > 0:
            return upi
    except Exception:
        pass
    return 25.4  # Rückfall: Millimeter


def mm(wert):
    """Rechnet Millimeter in die Einheit der Zeichnung um."""
    return wert * einheiten_pro_zoll() / 25.4


def in_mm(wert):
    """Rechnet einen Wert in Zeichnungseinheit in Millimeter um."""
    return wert * 25.4 / einheiten_pro_zoll()


def qm(flaeche):
    """Rechnet eine Fläche in Zeichnungseinheit² in Quadratmeter um."""
    m_pro_einheit = 0.0254 / einheiten_pro_zoll()
    return flaeche * m_pro_einheit * m_pro_einheit



def m_zu(wert):
    """Meter -> Zeichnungseinheit."""
    return mm(float(wert) * 1000.0)


def in_meter(wert):
    """Zeichnungseinheit -> Meter."""
    return in_mm(wert) / 1000.0


FLAECHEN_FAKTOR = {'m²': 1.0, 'm2': 1.0, 'cm²': 1e-4, 'cm2': 1e-4, 'mm²': 1e-6, 'mm2': 1e-6,
                   'a': 100.0, 'ha': 10000.0, 'km²': 1e6}


def punkte(h):
    """Eckpunkte eines Polygons/einer Polylinie/eines Rechtecks in Metern (Planmaß).
    Gleicht einen Versatz zwischen GetPolyPt und GetBBox aus."""
    t = vs.GetTypeN(h)
    (bx1, by1), (bx2, by2) = vs.GetBBox(h)
    if t == 3:
        roh = [(bx1, by2), (bx2, by2), (bx2, by1), (bx1, by1)]
    elif t in (5, 21):
        roh = []
        for i in range(1, min(vs.GetVertNum(h), 100000) + 1):
            pt = vs.GetPolyPt(h, i)
            roh.append((float(pt[0]), float(pt[1])))
        if roh:
            xs = [q[0] for q in roh]
            ys = [q[1] for q in roh]
            dx1, dx2 = bx1 - min(xs), bx2 - max(xs)
            dy1, dy2 = by2 - min(ys), by1 - max(ys)
            tol = max(abs(bx2 - bx1), abs(by1 - by2), 1e-9) * 1e-6 + 1e-9
            if (abs(dx1 - dx2) <= tol and abs(dy1 - dy2) <= tol and (abs(dx1) > tol or abs(dy1) > tol)):
                roh = [(x + dx1, y + dy1) for x, y in roh]
    else:
        raise ValueError('punkte(): nur für Rechteck, Polygon und Polylinie.')
    return [(round(in_meter(x), 4), round(in_meter(y), 4)) for x, y in roh]


def flaeche(h):
    """Fläche in m² (zuverlässig, auch wenn HArea None liefert)."""
    a = None
    try:
        a = vs.ObjAreaN(h)
    except Exception:
        a = None
    if a is not None:
        einheit = ''
        try:
            einheit = (vs.GetUnits()[5] or '').strip()
        except Exception:
            pass
        return round(float(a) * FLAECHEN_FAKTOR.get(einheit, 1.0), 4)
    pts = punkte(h)
    s = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        s += x1 * y2 - x2 * y1
    return round(abs(s) / 2.0, 4)


def uuid(h):
    """Feste Objekt-ID (bleibt beim Speichern erhalten)."""
    return vs.GetObjectUuid(h)


def obj(kennung):
    """Handle zu einer Objekt-ID; Fehler, wenn es das Objekt nicht gibt."""
    h = vs.GetObjectByUuid(kennung)
    if not h:
        raise ValueError("Objekt mit ID '%s' nicht gefunden." % kennung)
    return h


def plan_name():
    try:
        return vs.GetFName() or ''
    except Exception:
        return ''


def plan_pfad():
    try:
        return vs.GetFPathName() or ''
    except Exception:
        return ''


def zeit_lesen(text):
    try:
        t = datetime.datetime.strptime(text[:19], '%Y-%m-%dT%H:%M:%S')
        return t.replace(tzinfo=datetime.timezone.utc)
    except Exception:
        return None


def ortszeit(text):
    t = zeit_lesen(text)
    if not t:
        return text or '?'
    return t.astimezone().strftime('%d.%m.%Y %H:%M:%S')


def schreibe_ergebnis(job_id, daten):
    ziel = os.path.join(QUEUE_DIR, 'result_%s.json' % job_id)
    tmp = os.path.join(QUEUE_DIR, 'tmp_result_%s.json' % job_id)
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(daten, f, ensure_ascii=False, default=str)
    os.replace(tmp, ziel)


# ---------------------------------------------------------------- Feste Lese-Skripte
# Nur Code aus DIESER Datei läuft ohne Dialog. Ein Auftrag nennt nur den Namen.

def lese_plan_info():
    info = {}

    def lies(schluessel, fn):
        try:
            info[schluessel] = fn()
        except Exception as e:
            info[schluessel] = 'nicht lesbar: ' + str(e)

    def ebenen():
        out = []
        h = vs.FLayer()
        for _ in range(1000):
            if not h:
                break
            out.append(vs.GetLName(h))
            h = vs.NextLayer(h)
        return out

    def objekttypen():
        anzahl = {}
        h = vs.FActLayer()
        for _ in range(100000):
            if not h:
                break
            t = vs.GetTypeN(h)
            anzahl[t] = anzahl.get(t, 0) + 1
            h = vs.NextObj(h)
        return anzahl

    lies('datei', lambda: vs.GetFName())
    lies('einheit', lambda: vs.GetUnits()[4])
    lies('aktive_ebene', lambda: vs.GetLName(vs.ActLayer()))
    lies('aktive_klasse', lambda: vs.ActiveClass())
    lies('ebenen', ebenen)
    lies('klassen', lambda: [vs.ClassList(i) for i in range(1, vs.ClassNum() + 1)])
    lies('objekttypen_aktive_ebene', objekttypen)
    lies('aktivierte_objekte_aktive_ebene', lambda: vs.NumSObj(vs.ActLayer()))
    sicht = {0: 'sichtbar', -1: 'unsichtbar', 2: 'grau'}

    def ebenen_details():
        out = []
        h = vs.FLayer()
        for nr in range(1, 1001):
            if not h:
                break
            e = {'nr': nr, 'name': vs.GetLName(h)}
            try:
                e['sichtbarkeit'] = sicht.get(vs.GetLVis(h), vs.GetLVis(h))
            except Exception:
                pass
            try:
                e['massstab'] = vs.GetLScale(h)
            except Exception:
                pass
            out.append(e)
            h = vs.NextLayer(h)
        return out

    def klassen_sichtbarkeit():
        aus = {}
        for i in range(1, vs.ClassNum() + 1):
            n = vs.ClassList(i)
            v = vs.GetCVis(n)
            if v != 0:
                aus[n] = sicht.get(v, v)
        return aus

    def nullpunkt():
        o = vs.GetOriginInDocUnits()
        return [round(in_meter(o[0]), 4), round(in_meter(o[1]), 4)]

    def namenswarnungen():
        w = []
        for n in [vs.ClassList(i) for i in range(1, vs.ClassNum() + 1)]:
            if n != n.strip():
                w.append("Klasse '%s' hat Leerzeichen am Anfang/Ende" % n)
        for e in ebenen():
            if e != e.strip():
                w.append("Ebene '%s' hat Leerzeichen am Anfang/Ende" % e)
        return w

    lies('ebenen_reihenfolge', ebenen_details)
    lies('klassen_nicht_sichtbar', klassen_sichtbarkeit)
    lies('nullpunkt_versatz_m', nullpunkt)
    lies('namenswarnungen', namenswarnungen)
    return info


TYPNAMEN = {2: 'Linie', 3: 'Rechteck', 4: 'Oval/Kreis', 5: 'Polygon', 6: 'Bogen', 10: 'Text',
            11: 'Gruppe', 15: 'Symbol', 21: 'Polylinie', 63: 'Bemaßung', 86: 'Plug-in-Objekt'}
MAX_OBJEKTE = 500


def pruefe_name(wert, was):
    if not isinstance(wert, str) or not wert.strip():
        raise ValueError(was + ' fehlt.')
    wert = wert.strip()
    if len(wert) > 63 or any(ord(z) < 32 for z in wert):
        raise ValueError(was + ' ist zu lang oder enthält Steuerzeichen.')
    return wert


def klassen_liste():
    return [vs.ClassList(i) for i in range(1, vs.ClassNum() + 1)]


def ebenen_liste():
    out = []
    h = vs.FLayer()
    for _ in range(1000):
        if not h:
            break
        out.append(vs.GetLName(h))
        h = vs.NextLayer(h)
    return out


def plugin_parameter(h):
    rec = vs.GetParametricRecord(h)
    rname = vs.GetName(rec)
    werte = {}
    for i in range(1, min(vs.NumFields(rec), 80) + 1):
        feld = vs.GetFldName(rec, i)
        try:
            werte[feld] = vs.GetRField(h, rname, feld)
        except Exception:
            werte[feld] = '?'
    return werte


def weitere_datensaetze(h):
    para = vs.GetName(vs.GetParametricRecord(h))
    aus = {}
    for i in range(1, min(vs.NumRecords(h), 20) + 1):
        rec = vs.GetRecord(h, i)
        rname = vs.GetName(rec)
        if rname == para:
            continue
        werte = {}
        for j in range(1, min(vs.NumFields(rec), 80) + 1):
            feld = vs.GetFldName(rec, j)
            try:
                werte[feld] = vs.GetRField(h, rname, feld)
            except Exception:
                werte[feld] = '?'
        aus[rname] = werte
    return aus


def objekt_info(h):
    info = {}

    def lies(schluessel, fn):
        try:
            info[schluessel] = fn()
        except Exception:
            pass

    t = vs.GetTypeN(h)
    info['typ'] = TYPNAMEN.get(t, 'Typ %s' % t)
    lies('klasse', lambda: vs.GetClass(h))
    lies('ebene', lambda: vs.GetLName(vs.GetLayer(h)))
    lies('name', lambda: (vs.GetName(h) or None) if vs.GetName(h) not in ('none', '') else None)
    if t == 86:
        lies('plugin', lambda: vs.GetName(vs.GetParametricRecord(h)))
        lies('parameter', lambda: plugin_parameter(h))
        lies('datensaetze', lambda: [vs.GetName(vs.GetRecord(h, i)) for i in range(1, min(vs.NumRecords(h), 20) + 1)])
        lies('stil', lambda: vs.GetPluginStyle(h))
        lies('weitere_datensaetze', lambda: weitere_datensaetze(h))
    lies('aktiviert', lambda: bool(vs.Selected(h)))
    lies('id', lambda: vs.GetObjectUuid(h))

    def bbox():
        (x1, y1), (x2, y2) = vs.GetBBox(h)
        return [round(in_mm(x1)), round(in_mm(y1)), round(in_mm(x2)), round(in_mm(y2))]
    lies('bbox_mm', bbox)
    if t in (3, 4, 5, 21):
        lies('flaeche', lambda: round(vs.ObjAreaN(h), 3))
        lies('fuellung', lambda: fuellung_lesen(h))
        lies('umfang_m', lambda: round(in_mm(vs.HPerim(h)) / 1000, 3))
    if t in (2, 6):
        lies('laenge_m', lambda: round(in_mm(vs.HLength(h)) / 1000, 3))
    if t == 10:
        lies('text', lambda: vs.GetText(h))
    return info


def wz_objekte_lesen(p):
    klasse = p.get('klasse') or None
    ebene = p.get('ebene') or None
    nur_aktivierte = bool(p.get('nur_aktivierte'))
    ebenen = [ebene] if ebene else [vs.GetLName(vs.ActLayer())]
    if ebene == '*':
        ebenen = ebenen_liste()
    objekte = []
    gekuerzt = False
    for name in ebenen:
        lh = vs.GetLayerByName(name)
        if not lh:
            raise ValueError("Ebene '%s' gibt es nicht." % name)
        h = vs.FInLayer(lh)
        for _ in range(100000):
            if not h:
                break
            passt = True
            if klasse and vs.GetClass(h) != klasse:
                passt = False
            if passt and nur_aktivierte and not vs.Selected(h):
                passt = False
            if passt:
                if len(objekte) >= MAX_OBJEKTE:
                    gekuerzt = True
                    break
                objekte.append(objekt_info(h))
            h = vs.NextObj(h)
    try:
        flaecheneinheit = vs.GetUnits()[5].strip()
    except Exception:
        flaecheneinheit = '?'
    return {'anzahl': len(objekte), 'gekuerzt_auf_%d' % MAX_OBJEKTE: gekuerzt,
            'flaecheneinheit': flaecheneinheit, 'objekte': objekte}


def wz_klasse_anlegen(p):
    name = pruefe_name(p.get('name'), 'Klassenname')
    if name in klassen_liste():
        return "Klasse '%s' gibt es bereits, nichts geändert." % name
    vorher = vs.ActiveClass()
    try:
        vs.NameClass(name)
    finally:
        vs.NameClass(vorher)
    return "Klasse '%s' angelegt. Aktive Klasse bleibt '%s'." % (name, vorher)


def wz_ebene_anlegen(p):
    name = pruefe_name(p.get('name'), 'Ebenenname')
    if name in ebenen_liste():
        return "Ebene '%s' gibt es bereits, nichts geändert." % name
    vorher = vs.GetLName(vs.ActLayer())
    try:
        vs.Layer(name)
    finally:
        vs.Layer(vorher)
    return "Konstruktionsebene '%s' angelegt. Aktive Ebene bleibt '%s'." % (name, vorher)


# ---------------------------------------------------------------- Planschritt 3: Zeichnen und Mengen

MAX_ELEMENTE = 2000
MAX_PUNKTE = 5000


def m(wert):
    """Rechnet Meter in die Einheit der Zeichnung um."""
    return mm(float(wert) * 1000.0)


def in_m(wert):
    return in_mm(wert) / 1000.0


def _zahl(wert, was):
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        raise ValueError(was + ' muss eine Zahl sein.')
    if wert != wert or abs(wert) > 1e7:
        raise ValueError(was + ' liegt außerhalb des zulässigen Bereichs.')
    return float(wert)


def _punkt(p, was):
    if not isinstance(p, (list, tuple)) or len(p) != 2:
        raise ValueError(was + ' muss [x, y] in Metern sein.')
    return (m(_zahl(p[0], was)), m(_zahl(p[1], was)))


def _punkte(liste, mindestens, was):
    if not isinstance(liste, list) or len(liste) < mindestens or len(liste) > MAX_PUNKTE:
        raise ValueError('%s braucht %d bis %d Punkte.' % (was, mindestens, MAX_PUNKTE))
    return [_punkt(p, was) for p in liste]


def _pt_aufruf(fn, x, y):
    try:
        fn(x, y)
    except TypeError:
        fn((x, y))


def _scheitel(liste, mindestens, was):
    """Punkte [x, y] oder [x, y, radius] (m) -> [(x, y, r)] in Zeichnungseinheit; r > 0 = gerundete Ecke."""
    if not isinstance(liste, list) or len(liste) < mindestens or len(liste) > MAX_PUNKTE:
        raise ValueError('%s braucht %d bis %d Punkte.' % (was, mindestens, MAX_PUNKTE))
    aus = []
    for q in liste:
        if not isinstance(q, (list, tuple)) or len(q) not in (2, 3):
            raise ValueError(was + ': Punkte als [x, y] oder [x, y, radius] in Metern.')
        x, y = _punkt(list(q[:2]), was)
        r = 0.0
        if len(q) == 3 and q[2] is not None:
            r = _zahl(q[2], was + ': Radius')
            if r < 0:
                raise ValueError(was + ': Radius darf nicht negativ sein.')
            r = m(r)
        aus.append((x, y, r))
    return aus


def _poly(punkte, geschlossen, glatt=False):
    if geschlossen:
        vs.ClosePoly()
    else:
        vs.OpenPoly()
    vs.BeginPoly()
    letzter = len(punkte) - 1
    for i, q in enumerate(punkte):
        x, y = q[0], q[1]
        r = q[2] if len(q) > 2 else 0.0
        ende = (not geschlossen) and i in (0, letzter)
        if glatt and not ende:
            _pt_aufruf(vs.CurveThrough, x, y)
        elif r > 0 and not ende:
            try:
                vs.ArcTo(x, y, r)
            except TypeError:
                vs.ArcTo((x, y), r)
        else:
            _pt_aufruf(vs.AddPoint, x, y)
    vs.EndPoly()


def _zeichne_element(e):
    if not isinstance(e, dict):
        raise ValueError('Element muss ein Objekt sein.')
    art = e.get('art')
    if art == 'linie':
        (x1, y1, _r1), (x2, y2, _r2) = _scheitel(e.get('punkte'), 2, 'Linie')[:2]
        _pt_aufruf(vs.MoveTo, x1, y1)
        _pt_aufruf(vs.LineTo, x2, y2)
    elif art == 'polylinie':
        _poly(_scheitel(e.get('punkte'), 2, 'Polylinie'), False, bool(e.get('glatt')))
    elif art == 'flaeche':
        _poly(_scheitel(e.get('punkte'), 3, 'Fläche'), True, bool(e.get('glatt')))
    elif art == 'rechteck':
        (x1, y1, _r1), (x2, y2, _r2) = _scheitel(e.get('punkte'), 2, 'Rechteck')[:2]
        try:
            vs.Rect(x1, y1, x2, y2)
        except TypeError:
            vs.Rect((x1, y1), (x2, y2))
    elif art == 'kreis':
        x, y = _punkt(e.get('mitte'), 'Kreismitte')
        if e.get('radius') is None and e.get('durchmesser') is None:
            raise ValueError('Kreis braucht radius oder durchmesser (m).')
        if e.get('radius') is not None:
            r = m(_zahl(e.get('radius'), 'Radius'))
        else:
            r = m(_zahl(e.get('durchmesser'), 'Durchmesser')) / 2.0
        if r <= 0:
            raise ValueError('Radius muss größer als 0 sein.')
        try:
            vs.Oval(x - r, y + r, x + r, y - r)
        except TypeError:
            vs.Oval((x - r, y + r), (x + r, y - r))
    elif art == 'text':
        x, y = _punkt(e.get('position'), 'Textposition')
        text = e.get('text')
        if not isinstance(text, str) or not text or len(text) > 2000:
            raise ValueError('Text fehlt oder ist länger als 2000 Zeichen.')
        _pt_aufruf(vs.TextOrigin, x, y)
        vs.CreateText(text)
        groesse = e.get('groesse')
        if groesse is not None:
            g = _zahl(groesse, 'Schriftgröße')
            if not 1 <= g <= 500:
                raise ValueError('Schriftgröße 1 bis 500 pt.')
            try:
                vs.SetTextSize(vs.LNewObj(), 0, len(text), g)
            except Exception:
                pass
    else:
        raise ValueError("Unbekannte Art '%s' (linie, polylinie, flaeche, rechteck, kreis, text)." % art)
    h = vs.LNewObj()
    info = {'art': art}
    name = e.get('name')
    if name:
        try:
            vs.SetName(h, pruefe_name(name, 'Objektname'))
            info['name'] = name
        except ValueError:
            raise
        except Exception:
            info['name_hinweis'] = 'Name nicht gesetzt (schon vergeben?)'
    try:
        if art in ('flaeche', 'rechteck', 'kreis'):
            info['flaeche'] = round(vs.ObjAreaN(h), 3)
            info['umfang_m'] = round(in_m(vs.HPerim(h)), 3)
        elif art == 'polylinie':
            info['laenge_m'] = round(in_m(vs.HPerim(h)), 3)
        elif art == 'linie':
            info['laenge_m'] = round(in_m(vs.HLength(h)), 3)
    except Exception:
        pass
    return info


def wz_zeichnen(p):
    elemente = p.get('elemente')
    if not isinstance(elemente, list) or not elemente or len(elemente) > MAX_ELEMENTE:
        raise ValueError('elemente: 1 bis %d Elemente.' % MAX_ELEMENTE)
    klasse = p.get('klasse')
    ebene = p.get('ebene')
    if klasse:
        klasse = pruefe_name(klasse, 'Klassenname')
    if ebene:
        ebene = pruefe_name(ebene, 'Ebenenname')
    # Erst alles prüfen, damit nichts halb gezeichnet wird.
    for i, e in enumerate(elemente, 1):
        if not isinstance(e, dict) or e.get('art') not in ('linie', 'polylinie', 'flaeche', 'rechteck', 'kreis', 'text'):
            raise ValueError('Element %d: unbekannte oder fehlende Art.' % i)
        if e.get('punkte') is not None:
            _scheitel(e.get('punkte'), 0, 'Element %d' % i)
    neue_klasse = bool(klasse) and klasse not in klassen_liste()
    neue_ebene = bool(ebene) and ebene not in ebenen_liste()
    klasse_vorher = vs.ActiveClass()
    ebene_vorher = vs.GetLName(vs.ActLayer())
    erzeugt = []
    try:
        if ebene:
            vs.Layer(ebene)
        if klasse:
            vs.NameClass(klasse)
        for i, e in enumerate(elemente, 1):
            try:
                info = _zeichne_element(e)
            except ValueError as fehler:
                raise ValueError('Element %d: %s' % (i, fehler))
            info['nr'] = i
            erzeugt.append(info)
    finally:
        vs.NameClass(klasse_vorher)
        vs.Layer(ebene_vorher)
    try:
        vs.ReDraw()
    except Exception:
        pass
    return {'gezeichnet': len(erzeugt), 'klasse': klasse or klasse_vorher, 'ebene': ebene or ebene_vorher,
            'klasse_neu_angelegt': neue_klasse, 'ebene_neu_angelegt': neue_ebene,
            'flaecheneinheit': _flaecheneinheit(), 'objekte': erzeugt}


def _flaecheneinheit():
    try:
        return vs.GetUnits()[5].strip()
    except Exception:
        return '?'


def _klasse_passt(klasse, muster):
    if not muster:
        return True
    if muster.endswith('*'):
        return klasse.startswith(muster[:-1])
    return klasse == muster


def _objekte_rekursiv(h, tiefe, ausgabe, grenze):
    for _ in range(grenze):
        if not h or len(ausgabe) >= grenze:
            return
        t = vs.GetTypeN(h)
        if t == 11 and tiefe < 10:
            _objekte_rekursiv(vs.FInGroup(h), tiefe + 1, ausgabe, grenze)
        else:
            ausgabe.append(h)
        h = vs.NextObj(h)


def wz_mengen(p):
    muster = p.get('klasse') or None
    ebene = p.get('ebene') or '*'
    nur_aktivierte = bool(p.get('nur_aktivierte'))
    gruppiert = p.get('gruppiert_nach') or 'klasse'
    if gruppiert not in ('klasse', 'ebene', 'klasse_und_ebene'):
        raise ValueError("gruppiert_nach: klasse, ebene oder klasse_und_ebene.")
    ebenen = ebenen_liste() if ebene == '*' else [ebene]
    gruppen = {}
    gezaehlt = 0
    legende_ausgelassen = 0
    grenze = 100000
    for name in ebenen:
        lh = vs.GetLayerByName(name)
        if not lh:
            raise ValueError("Ebene '%s' gibt es nicht." % name)
        objekte = []
        _objekte_rekursiv(vs.FInLayer(lh), 0, objekte, grenze)
        for h in objekte:
            klasse = vs.GetClass(h)
            if not _klasse_passt(klasse, muster):
                continue
            if ist_legende(name, klasse) and not p.get('legende_mitzaehlen'):
                legende_ausgelassen += 1
                continue
            if nur_aktivierte and not vs.Selected(h):
                continue
            gezaehlt += 1
            if gruppiert == 'klasse':
                key = klasse
            elif gruppiert == 'ebene':
                key = name
            else:
                key = name + ' / ' + klasse
            g = gruppen.setdefault(key, {'anzahl': 0, 'flaeche': 0.0, 'umfang_flaechen_m': 0.0,
                                         'laenge_linien_m': 0.0, 'typen': {}})
            g['anzahl'] += 1
            t = vs.GetTypeN(h)
            typname = TYPNAMEN.get(t, 'Typ %s' % t)
            try:
                geschlossen = t in (3, 4) or (t in (5, 21) and bool(vs.IsPolyClosed(h)))
                if t == 6:
                    # Vollkreis als Bogen: Breite = Höhe und Bogenlänge = pi * Durchmesser
                    try:
                        b, hh, lg = float(vs.HWidth(h)), float(vs.HHeight(h)), float(vs.HLength(h))
                        if b > 0 and abs(b - hh) <= 1e-6 * b and abs(lg - math.pi * b) <= 1e-4 * lg:
                            geschlossen = True
                            typname = 'Kreis (Bogen 360°)'
                    except Exception:
                        pass
                if geschlossen:
                    g['flaeche'] += vs.ObjAreaN(h)
                    g['umfang_flaechen_m'] += in_m(vs.HPerim(h))
                elif t in (5, 21):
                    typname = typname + ' (offen)'
                    g['laenge_linien_m'] += in_m(vs.HPerim(h))
                elif t in (2, 6):
                    g['laenge_linien_m'] += in_m(vs.HLength(h))
                elif t == 15:
                    typname = 'Symbol ' + vs.GetSymName(h)
                elif t == 86:
                    typname = 'Plug-in ' + vs.GetName(vs.GetParametricRecord(h))
                    try:
                        stil = vs.GetPluginStyle(h)
                        if stil:
                            typname += ' / Stil ' + stil
                    except Exception:
                        pass
            except Exception:
                pass
            g['typen'][typname] = g['typen'].get(typname, 0) + 1
    for g in gruppen.values():
        g['flaeche'] = round(g['flaeche'], 3)
        g['umfang_flaechen_m'] = round(g['umfang_flaechen_m'], 3)
        g['laenge_linien_m'] = round(g['laenge_linien_m'], 3)
    return {'objekte_gezaehlt': gezaehlt, 'flaecheneinheit': _flaecheneinheit(),
            'legende_ausgelassen': legende_ausgelassen,
            'hinweis': "Gruppen werden aufgelöst gezählt; Symbole und Plug-in-Objekte nur nach Anzahl. "
                       "Objekte auf Ebenen/in Klassen mit 'Legende' im Namen zählen nicht.",
            'gruppen': dict(sorted(gruppen.items()))}


def _neues_plugin(name, x, y):
    try:
        h = vs.CreateCustomObjectN(name, (x, y), 0, False)
    except TypeError:
        h = vs.CreateCustomObjectN(name, x, y, 0, False)
    if not h:
        h = vs.LNewObj()
    if not h:
        raise ValueError("Plug-in-Objekt '%s' konnte nicht erzeugt werden." % name)
    return h


def _zahltext(wert):
    return ('%.4f' % wert).rstrip('0').rstrip('.')


def wz_vermessungspunkte(p):
    punkte = p.get('punkte')
    if not isinstance(punkte, list) or not punkte or len(punkte) > MAX_PUNKTE:
        raise ValueError('punkte: 1 bis %d Punkte.' % MAX_PUNKTE)
    geprueft = []
    for i, q in enumerate(punkte, 1):
        if not isinstance(q, dict):
            raise ValueError('Punkt %d ist kein Objekt.' % i)
        nr = str(q.get('nr', i))[:40]
        x = _zahl(q.get('x'), 'Punkt %d: x' % i)
        y = _zahl(q.get('y'), 'Punkt %d: y' % i)
        z = q.get('z')
        z = None if z is None else _zahl(z, 'Punkt %d: z' % i)
        code = q.get('code')
        code = '' if code is None else str(code)[:60]
        geprueft.append((nr, x, y, z, code))
    klasse = pruefe_name(p['klasse'], 'Klassenname') if p.get('klasse') else None
    ebene = pruefe_name(p['ebene'], 'Ebenenname') if p.get('ebene') else None
    neue_klasse = bool(klasse) and klasse not in klassen_liste()
    neue_ebene = bool(ebene) and ebene not in ebenen_liste()
    klasse_vorher = vs.ActiveClass()
    ebene_vorher = vs.GetLName(vs.ActLayer())
    rec = 'Stake Object'
    ergebnis = []
    try:
        if ebene:
            vs.Layer(ebene)
        if klasse:
            vs.NameClass(klasse)
        for nr, x, y, z, code in geprueft:
            h = _neues_plugin(rec, m(x), m(y))
            vs.SetRField(h, rec, 'ID', nr)
            if code:
                vs.SetRField(h, rec, 'Data', code)
            if z is not None:
                # Höhe als Z-Koordinate des Objekts (so zeigt der Vermessungspunkt sie an)
                vs.Move3DObj(h, 0, 0, m(z))
            vs.ResetObject(h)
            ergebnis.append(h)
    finally:
        vs.NameClass(klasse_vorher)
        vs.Layer(ebene_vorher)
    kontrolle = {}
    try:
        h = ergebnis[0]
        kontrolle = {'ID': vs.GetRField(h, rec, 'ID'), 'z_m': round(in_m(vs.GetSymLoc3D(h)[2]), 4),
                     'Data': vs.GetRField(h, rec, 'Data'), 'bbox_mm': objekt_info(h).get('bbox_mm')}
    except Exception:
        pass
    try:
        vs.ReDraw()
    except Exception:
        pass
    return {'gesetzt': len(ergebnis), 'klasse': klasse or klasse_vorher, 'ebene': ebene or ebene_vorher,
            'klasse_neu_angelegt': neue_klasse, 'ebene_neu_angelegt': neue_ebene,
            'kontrolle_erster_punkt': kontrolle}


def _alle_objekte(nur_ebene=None):
    ebenen = [nur_ebene] if nur_ebene else ebenen_liste()
    for name in ebenen:
        lh = vs.GetLayerByName(name)
        if not lh:
            raise ValueError("Ebene '%s' gibt es nicht." % name)
        objekte = []
        _objekte_rekursiv(vs.FInLayer(lh), 0, objekte, 100000)
        for h in objekte:
            yield name, h


def ist_legende(ebene, klasse):
    """Objekte auf einer Ebene oder in einer Klasse mit 'Legende' im Namen sind Vorlagen und zählen nicht."""
    return 'legende' in (ebene or '').lower() or 'legende' in (klasse or '').lower()


def _ist_pflanze(h):
    try:
        return vs.GetTypeN(h) == 86 and vs.GetName(vs.GetParametricRecord(h)) == 'Plant'
    except Exception:
        return False


def _feld(h, rec, feld):
    try:
        return vs.GetRField(h, rec, feld) or ''
    except Exception:
        return ''


def _pflanzen_kennung(h):
    return {'kuerzel': _feld(h, 'Plant', 'plant ID'),
            'listenname': _feld(h, 'Plant Record', 'Listenname') or _feld(h, 'Plant', 'PlantDescription'),
            'botanisch': _feld(h, 'Plant Record', 'Botanischer Name') or _feld(h, 'Plant', 'latin name'),
            'deutsch': _feld(h, 'Plant Record', 'Deutscher Name') or _feld(h, 'Plant', 'common name')}


def _finde_vorlage(vorlage):
    treffer, rang = None, -1
    for ename, h in _alle_objekte():
        if _ist_pflanze(h):
            k = _pflanzen_kennung(h)
            if vorlage in (k['kuerzel'], k['listenname'], k['botanisch']):
                r = 2 if vs.Selected(h) else (1 if ist_legende(ename, vs.GetClass(h)) else 0)
                if r > rang:
                    treffer, rang = h, r
    return treffer


def wz_pflanzen_setzen(p):
    vorlage = pruefe_name(p.get('vorlage'), 'Vorlage (Kürzel, Listenname oder Stil)')
    positionen = p.get('positionen')
    if not isinstance(positionen, list) or not positionen or len(positionen) > MAX_PUNKTE:
        raise ValueError('positionen: 1 bis %d Punkte.' % MAX_PUNKTE)
    punkte = [_punkt(q, 'Position %d' % i) for i, q in enumerate(positionen, 1)]
    klasse = pruefe_name(p['klasse'], 'Klassenname') if p.get('klasse') else None
    neue_klasse = bool(klasse) and klasse not in klassen_liste()
    h0 = _finde_vorlage(vorlage)
    klasse_vorher = vs.ActiveClass()
    erzeugt = []
    weg = ''
    try:
        if klasse:
            vs.NameClass(klasse)
        if h0:
            weg = 'Kopie einer vorhandenen Pflanze'
            x0, y0 = vs.GetSymLoc(h0)
            for x, y in punkte:
                h = vs.CreateDuplicateObject(h0, None)
                if not h:
                    raise ValueError('Pflanze konnte nicht kopiert werden.')
                vs.HMove(h, x - x0, y - y0)
                if klasse:
                    vs.SetClass(h, klasse)
                vs.ResetObject(h)
                erzeugt.append(h)
        else:
            weg = 'neues Pflanzenobjekt mit Pflanzenstil'
            for x, y in punkte:
                h = _neues_plugin('Plant', x, y)
                try:
                    ok = vs.SetPluginStyle(h, vorlage)
                    stil = vs.GetPluginStyle(h) or ''
                except Exception:
                    ok, stil = False, ''
                if ok is False or stil != vorlage:
                    vs.DelObject(h)
                    raise ValueError("Keine Pflanze und kein Pflanzenstil '%s' im Plan gefunden. "
                                     "Bitte eine Pflanze dieser Art einmal setzen oder den Stil importieren." % vorlage)
                vs.ResetObject(h)
                erzeugt.append(h)
    finally:
        vs.NameClass(klasse_vorher)
    try:
        vs.ReDraw()
    except Exception:
        pass
    k = _pflanzen_kennung(erzeugt[0]) if erzeugt else {}
    return {'gesetzt': len(erzeugt), 'verfahren': weg, 'pflanze': k,
            'klasse': klasse or (vs.GetClass(erzeugt[0]) if erzeugt else ''), 'klasse_neu_angelegt': neue_klasse}


def _zahl_aus_text(t, standard):
    try:
        return float(str(t).replace(',', '.').rstrip('m').strip())
    except Exception:
        return standard


def wz_pflanzliste(p):
    ebene = p.get('ebene') or None
    if ebene == '*':
        ebene = None
    nur_aktivierte = bool(p.get('nur_aktivierte'))
    liste = {}
    legende_ausgelassen = 0
    for ename, h in _alle_objekte(ebene):
        if not _ist_pflanze(h) or (nur_aktivierte and not vs.Selected(h)):
            continue
        if ist_legende(ename, vs.GetClass(h)) and not p.get('legende_mitzaehlen'):
            legende_ausgelassen += 1
            continue
        k = _pflanzen_kennung(h)
        key = k['kuerzel'] + ' | ' + k['listenname']
        e = liste.get(key)
        if e is None:
            e = dict(k)
            e.update({'kategorie': _feld(h, 'Plant Record', 'Kategorie'),
                      'qualitaet': _feld(h, 'Plant Record', 'Qualität'),
                      'groesse': _feld(h, 'Plant Record', 'Größenbeschreibung'),
                      'krone': _feld(h, 'Plant Record', 'Krone ø'),
                      'hoehe': _feld(h, 'Plant Record', 'Höhe'),
                      'pflanzabstand': _feld(h, 'Plant Record', 'Pflanzabstand'),
                      'anzahl': 0, 'objekte': 0, 'klassen': [], 'ebenen': []})
            liste[key] = e
        e['objekte'] += 1
        e['anzahl'] += int(round(_zahl_aus_text(_feld(h, 'Plant Record', 'Anzahl'), 1)))
        kl = vs.GetClass(h)
        if kl not in e['klassen']:
            e['klassen'].append(kl)
        if ename not in e['ebenen']:
            e['ebenen'].append(ename)
    zeilen = sorted(liste.values(), key=lambda e: (e['kategorie'], e['botanisch'] or e['listenname']))
    return {'arten': len(zeilen), 'pflanzen_gesamt': sum(e['anzahl'] for e in zeilen),
            'legende_ausgelassen': legende_ausgelassen,
            'hinweis': "Anzahl aus Feld 'Anzahl' des Plant Record (Flächenpflanzungen), sonst 1 je Objekt. "
                       "Objekte auf Ebenen/in Klassen mit 'Legende' im Namen zählen nicht.",
            'pflanzliste': zeilen}


def wz_code_pruefen(p):
    code = p.get('code')
    if not isinstance(code, str) or not code.strip():
        raise ValueError('code fehlt.')
    fehler, vs_funktionen = pruefe_code(code, lade_allowlist())
    if fehler:
        urteil = 'würde abgelehnt'
    elif vs_funktionen <= NUR_NEU_FUNKTIONEN:
        urteil = 'würde ohne Dialog laufen'
    else:
        urteil = 'würde im Freigabe-Dialog erscheinen'
    return {'urteil': urteil, 'fehler': fehler, 'vs_funktionen': sorted(vs_funktionen),
            'brauchen_dialog': sorted(vs_funktionen - NUR_NEU_FUNKTIONEN),
            'zusammenfassung': zusammenfassung(code)}


def fuellung_lesen(h):
    f = {}
    try:
        r = vs.GetVectorFill(h)
        if isinstance(r, (tuple, list)) and r and r[0]:
            f['schraffur'] = r[1]
    except Exception:
        pass
    for k, fn in (('fpat', vs.GetFPat), ('fuellfarbe_vorn', vs.GetFillFore), ('fuellfarbe_hinten', vs.GetFillBack),
                  ('stiftfarbe', vs.GetPenFore), ('linienstaerke', vs.GetLW), ('linienart', vs.GetLSN)):
        try:
            f[k] = fn(h)
        except Exception:
            pass
    return f


def _kopiere_attribute(quelle, ziel):
    gesetzt, hinweise = [], []
    try:
        r = vs.GetVectorFill(quelle)
        if isinstance(r, (tuple, list)) and r and r[0] and r[1]:
            if vs.SetVectorFill(ziel, r[1]):
                gesetzt.append('Schraffur ' + str(r[1]))
            else:
                hinweise.append('Schraffur %s nicht gesetzt' % r[1])
        else:
            vs.SetFPat(ziel, vs.GetFPat(quelle))
            gesetzt.append('Füllmuster')
    except Exception as e:
        hinweise.append('Füllung: %s' % e)
    for name, get, setf in (('Füllfarbe vorn', vs.GetFillFore, vs.SetFillFore),
                            ('Füllfarbe hinten', vs.GetFillBack, vs.SetFillBack),
                            ('Stiftfarbe vorn', vs.GetPenFore, vs.SetPenFore),
                            ('Stiftfarbe hinten', vs.GetPenBack, vs.SetPenBack),
                            ('Linienstärke', vs.GetLW, vs.SetLW),
                            ('Linienart', vs.GetLSN, vs.SetLSN)):
        try:
            setf(ziel, get(quelle))
            gesetzt.append(name)
        except Exception:
            hinweise.append(name + ' nicht übernommen')
    try:
        vs.SetOpacityN(ziel, *vs.GetOpacityN(quelle))
        gesetzt.append('Deckkraft')
    except Exception:
        pass
    return gesetzt, hinweise


def _nach_klasse(ziel):
    gesetzt = []
    for name, fn in (('Füllung', 'SetFPatByClass'), ('Füllfarbe', 'SetFillColorByClass'),
                     ('Stiftfarbe', 'SetPenColorByClass'), ('Linienstärke', 'SetLWByClass'),
                     ('Linienart', 'SetLSByClass'), ('Deckkraft', 'SetOpacityByClass')):
        try:
            getattr(vs, fn)(ziel)
            gesetzt.append(name)
        except Exception:
            pass
    return gesetzt


def _finde_objekt(kennung):
    h = None
    try:
        h = vs.GetObjectByUuid(kennung)
    except Exception:
        h = None
    if not h:
        try:
            h = vs.GetObject(kennung)
        except Exception:
            h = None
    if not h:
        raise ValueError("Vorlage '%s' nicht gefunden (ID oder Objektname)." % kennung)
    return h


def wz_schraffurflaeche(p):
    aussen = _scheitel(p.get('punkte'), 3, 'Fläche')
    loecher = p.get('loecher') or []
    if not isinstance(loecher, list) or len(loecher) > 500:
        raise ValueError('loecher: höchstens 500.')
    loecher = [_scheitel(l, 3, 'Loch %d' % i) for i, l in enumerate(loecher, 1)]
    vorlage = p.get('vorlage')
    schraffur = p.get('schraffur')
    nach_klasse = bool(p.get('attribute_aus_klasse'))
    if sum(bool(x) for x in (vorlage, schraffur, nach_klasse)) > 1:
        raise ValueError('Nur eines angeben: vorlage, schraffur oder attribute_aus_klasse.')
    quelle = _finde_objekt(str(vorlage)) if vorlage else None
    klasse = pruefe_name(p['klasse'], 'Klassenname') if p.get('klasse') else None
    ebene = pruefe_name(p['ebene'], 'Ebenenname') if p.get('ebene') else None
    neue_klasse = bool(klasse) and klasse not in klassen_liste()
    neue_ebene = bool(ebene) and ebene not in ebenen_liste()
    klasse_vorher = vs.ActiveClass()
    ebene_vorher = vs.GetLName(vs.ActLayer())
    gesetzt, hinweise = [], []
    try:
        if ebene:
            vs.Layer(ebene)
        if klasse:
            vs.NameClass(klasse)
        _poly(aussen, True, bool(p.get('glatt')))
        h = vs.LNewObj()
        for i, loch in enumerate(loecher, 1):
            _poly(loch, True)
            hl = vs.LNewObj()
            try:
                r = vs.AddHole(h, hl)
                ok, neu = (r[0], r[1]) if isinstance(r, (tuple, list)) else (bool(r), h)
                if ok and neu:
                    h = neu
                else:
                    hinweise.append('Loch %d nicht ausgeschnitten (liegt es innerhalb der Fläche?)' % i)
            finally:
                vs.DelObject(hl)
        if quelle:
            g, hw = _kopiere_attribute(quelle, h)
            gesetzt += g
            hinweise += hw
        elif schraffur:
            if vs.SetVectorFill(h, str(schraffur)):
                gesetzt.append('Schraffur ' + str(schraffur))
            else:
                hinweise.append("Schraffur '%s' nicht im Plan gefunden" % schraffur)
        elif nach_klasse:
            gesetzt += _nach_klasse(h)
        vs.ResetObject(h)
    finally:
        vs.NameClass(klasse_vorher)
        vs.Layer(ebene_vorher)
    try:
        vs.ReDraw()
    except Exception:
        pass
    info = {'id': None, 'flaeche_m2': None, 'umfang_m': None}
    try:
        info['id'] = vs.GetObjectUuid(h)
    except Exception:
        pass
    try:
        info['flaeche_m2'] = flaeche(h)
        info['umfang_m'] = round(in_meter(vs.HPerim(h)), 3)
    except Exception:
        pass
    info.update({'typ': TYPNAMEN.get(vs.GetTypeN(h), vs.GetTypeN(h)), 'loecher': len(loecher),
                 'klasse': klasse or klasse_vorher, 'ebene': ebene or ebene_vorher,
                 'klasse_neu_angelegt': neue_klasse, 'ebene_neu_angelegt': neue_ebene,
                 'attribute_gesetzt': gesetzt, 'hinweise': hinweise, 'fuellung': fuellung_lesen(h)})
    return info


def _laenge_m(text):
    """'0,400m' / '4,0e-01m' / '400mm' -> Meter (float) oder None."""
    t = str(text or '').strip().replace(',', '.').replace(' ', '')
    faktor = 1.0
    for endung, f in (('mm', 0.001), ('cm', 0.01), ('m', 1.0)):
        if t.endswith(endung):
            t, faktor = t[:-len(endung)], f
            break
    try:
        w = float(t) * faktor
        return w if w > 0 else None
    except ValueError:
        return None


def _liegt_in(h, x, y):
    for aufruf in (lambda: vs.PtInPoly((x, y), h), lambda: vs.PtInPoly(x, y, h)):
        try:
            return bool(aufruf())
        except Exception:
            continue
    (x1, y1), (x2, y2) = vs.GetBBox(h)
    return min(x1, x2) <= x <= max(x1, x2) and min(y1, y2) <= y <= max(y1, y2)


def _huelle(pts):
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts

    def kreuz(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    unten, oben = [], []
    for q in pts:
        while len(unten) >= 2 and kreuz(unten[-2], unten[-1], q) <= 0:
            unten.pop()
        unten.append(q)
    for q in reversed(pts):
        while len(oben) >= 2 and kreuz(oben[-2], oben[-1], q) <= 0:
            oben.pop()
        oben.append(q)
    return unten[:-1] + oben[:-1]


def _aussparung(mitten, r):
    """Konvexe Hülle der Mitten, um r nach außen versetzt, Ecken mit Radius r gerundet (Zeichnungseinheit)."""
    H = _huelle(mitten)
    if len(H) == 1:
        x, y = H[0]
        return [(x - r, y - r, r), (x + r, y - r, r), (x + r, y + r, r), (x - r, y + r, r)]
    if len(H) == 2:
        (ax, ay), (bx, by) = H
        L = math.hypot(bx - ax, by - ay)
        ux, uy = (bx - ax) / L, (by - ay) / L
        nx, ny = uy, -ux
        return [(ax + (-ux + nx) * r, ay + (-uy + ny) * r, r), (bx + (ux + nx) * r, by + (uy + ny) * r, r),
                (bx + (ux - nx) * r, by + (uy - ny) * r, r), (ax + (-ux - nx) * r, ay + (-uy - ny) * r, r)]
    aus = []
    n = len(H)
    for k in range(n):
        a, b, c = H[k - 1], H[k], H[(k + 1) % n]

        def normale(p, q):
            dx, dy = q[0] - p[0], q[1] - p[1]
            L = math.hypot(dx, dy)
            return dy / L, -dx / L
        n1, n2 = normale(a, b), normale(b, c)
        sx, sy = n1[0] + n2[0], n1[1] + n2[1]
        sl = math.hypot(sx, sy)
        sx, sy = sx / sl, sy / sl
        d = r / max(n1[0] * sx + n1[1] * sy, 1e-6)
        aus.append((b[0] + sx * d, b[1] + sy * d, r))
    return aus


def wz_stauden_aussparen(p):
    ziel = _finde_objekt(pruefe_name(p.get('flaeche'), 'Fläche (ID oder Objektname)'))
    typ = vs.GetTypeN(ziel)
    if typ not in (3, 5, 21):
        raise ValueError('Die Fläche muss ein Rechteck, Polygon oder eine Polylinie sein (gefunden: %s).' % TYPNAMEN.get(typ, typ))
    abstand = _zahl(p.get('abstand', 0.15), 'abstand')
    luecke = _zahl(p.get('gruppen_luecke', 0.5), 'gruppen_luecke')
    if not (0 <= abstand <= 5 and 0 <= luecke <= 20):
        raise ValueError('abstand 0 bis 5 m, gruppen_luecke 0 bis 20 m.')
    nur_klasse = p.get('pflanzen_klasse')
    vorlage, schraffur, nach_klasse = p.get('vorlage'), p.get('schraffur'), bool(p.get('attribute_aus_klasse'))
    if sum(bool(x) for x in (vorlage, schraffur, nach_klasse)) > 1:
        raise ValueError('Nur eines angeben: vorlage, schraffur oder attribute_aus_klasse.')
    quelle = _finde_objekt(str(vorlage)) if vorlage else None
    klasse = pruefe_name(p['klasse'], 'Klassenname') if p.get('klasse') else None
    neue_klasse = bool(klasse) and klasse not in klassen_liste()
    hinweise = []
    # Stauden in der Fläche sammeln
    stauden = []
    for ename, h in _alle_objekte():
        if not _ist_pflanze(h):
            continue
        if nur_klasse and vs.GetClass(h) != nur_klasse:
            continue
        x, y = vs.GetSymLoc(h)
        if not _liegt_in(ziel, x, y):
            continue
        d = _laenge_m(_feld(h, 'Plant Record', 'Krone ø')) or _laenge_m(_feld(h, 'Plant', 'spread'))
        r = m(d / 2.0) if d else vs.HWidth(h) / 2.0
        stauden.append((x, y, r))
    if not stauden:
        raise ValueError('In der Fläche wurden keine Pflanzen gefunden.')
    # Gruppen: Kronenränder höchstens gruppen_luecke auseinander
    n = len(stauden)
    eltern = list(range(n))

    def wurzel(i):
        for schritt in range(n + 1):
            if eltern[i] == i:
                return i
            i = eltern[i]
        return i
    lu = m(luecke)
    for i in range(n):
        for j in range(i + 1, n):
            a, b = stauden[i], stauden[j]
            if math.hypot(a[0] - b[0], a[1] - b[1]) - a[2] - b[2] <= lu:
                eltern[wurzel(i)] = wurzel(j)
    gruppen = {}
    for i in range(n):
        gruppen.setdefault(wurzel(i), []).append(stauden[i])
    gruppen = list(gruppen.values())
    klasse_vorher = vs.ActiveClass()
    neu = None
    try:
        if klasse:
            vs.NameClass(klasse)
            vs.NameClass(klasse_vorher)
        if typ == 3:
            (x1, y1), (x2, y2) = vs.GetBBox(ziel)
            _poly([(x1, y1, 0), (x2, y1, 0), (x2, y2, 0), (x1, y2, 0)], True)
            neu = vs.LNewObj()
            vs.SetClass(neu, vs.GetClass(ziel))
            _kopiere_attribute(ziel, neu)
        else:
            neu = vs.CreateDuplicateObject(ziel, None)
        if not neu:
            raise ValueError('Fläche konnte nicht kopiert werden.')
        if klasse:
            vs.SetClass(neu, klasse)
        ausgespart = 0
        for nr, g in enumerate(gruppen, 1):
            r = max(q[2] for q in g) + m(abstand)
            _poly(_aussparung([(q[0], q[1]) for q in g], r), True)
            hl = vs.LNewObj()
            try:
                res = vs.AddHole(neu, hl)
                ok, h2 = (res[0], res[1]) if isinstance(res, (tuple, list)) else (bool(res), neu)
                if ok and h2:
                    neu = h2
                    ausgespart += 1
                else:
                    hinweise.append('Gruppe %d nicht ausgespart (ragt sie über den Flächenrand?)' % nr)
            finally:
                vs.DelObject(hl)
        if quelle:
            g2, hw = _kopiere_attribute(quelle, neu)
            hinweise += hw
        elif schraffur:
            if not vs.SetVectorFill(neu, str(schraffur)):
                hinweise.append("Schraffur '%s' nicht im Plan gefunden" % schraffur)
        elif nach_klasse:
            _nach_klasse(neu)
        vs.ResetObject(neu)
    finally:
        vs.NameClass(klasse_vorher)
    try:
        vs.ReDraw()
    except Exception:
        pass
    info = {'id': None, 'flaeche_m2': None, 'umfang_m': None}
    try:
        info['id'] = vs.GetObjectUuid(neu)
        info['flaeche_m2'] = flaeche(neu)
        info['umfang_m'] = round(in_meter(vs.HPerim(neu)), 3)
    except Exception:
        pass
    info.update({'pflanzen': n, 'gruppen': [len(g) for g in gruppen], 'ausgespart': ausgespart,
                 'abstand_m': abstand, 'gruppen_luecke_m': luecke,
                 'klasse': vs.GetClass(neu), 'klasse_neu_angelegt': neue_klasse,
                 'fuellung': fuellung_lesen(neu), 'hinweise': hinweise,
                 'hinweis_ursprung': 'Die Ausgangsfläche bleibt unverändert darunter erhalten.'})
    return info


# name -> (Funktion(parameter), Art). Art 'lesen' und 'neu' laufen ohne Dialog.
FESTE_WERKZEUGE = {
    'plan_info': (lambda p: lese_plan_info(), 'lesen'),
    'objekte_lesen': (wz_objekte_lesen, 'lesen'),
    'klasse_anlegen': (wz_klasse_anlegen, 'neu'),
    'ebene_anlegen': (wz_ebene_anlegen, 'neu'),
    'zeichnen': (wz_zeichnen, 'neu'),
    'mengen': (wz_mengen, 'lesen'),
    'vermessungspunkte': (wz_vermessungspunkte, 'neu'),
    'pflanzen_setzen': (wz_pflanzen_setzen, 'neu'),
    'pflanzliste': (wz_pflanzliste, 'lesen'),
    'code_pruefen': (wz_code_pruefen, 'lesen'),
    'schraffurflaeche': (wz_schraffurflaeche, 'neu'),
    'stauden_aussparen': (wz_stauden_aussparen, 'neu'),
}


# ---------------------------------------------------------------- Sammel-Freigabe-Dialog

LOESCH_FUNKTIONEN = {'DelObject', 'HDelete', 'DeleteObjs', 'DelClass', 'DelSelObjs', 'DeleteAllDLComponents'}


def zusammenfassung(code):
    """Zählt die vs-Aufrufstellen im Code, getrennt nach erzeugen/lesen, ändern, löschen."""
    try:
        baum = ast.parse(code)
    except SyntaxError:
        return ['(Zusammenfassung nicht möglich)']
    in_schleife = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, (ast.For, ast.comprehension, ast.ListComp)):
            for k in ast.walk(knoten):
                in_schleife.add(k)
    gruppen = {'LÖSCHT': {}, 'ÄNDERT': {}, 'erzeugt/liest': {}}
    for knoten in ast.walk(baum):
        if (isinstance(knoten, ast.Call) and isinstance(knoten.func, ast.Attribute)
                and isinstance(knoten.func.value, ast.Name) and knoten.func.value.id == 'vs'):
            name = knoten.func.attr
            g = 'LÖSCHT' if name in LOESCH_FUNKTIONEN else ('erzeugt/liest' if name in NUR_NEU_FUNKTIONEN else 'ÄNDERT')
            eintrag = gruppen[g].setdefault(name, [0, False])
            eintrag[0] += 1
            if knoten in in_schleife:
                eintrag[1] = True
    zeilen = ['Zusammenfassung (Aufrufstellen im Code, * = in Schleife, also ggf. mehrfach):']
    for g in ('LÖSCHT', 'ÄNDERT', 'erzeugt/liest'):
        if gruppen[g]:
            teile = ['%s ×%d%s' % (n, a, '*' if sch else '') for n, (a, sch) in sorted(gruppen[g].items())]
            zeilen.append('  %s: %s' % (g, ', '.join(teile)))
    if len(zeilen) == 1:
        zeilen.append('  keine vs-Aufrufe')
    return zeilen


def sammel_dialog(jobs, plan, pfad):
    """True nur bei Klick auf „Ausführen“. Jeder Fehler gilt als Ablehnung."""
    kopf = [
        'Verändernde Aufträge: %d (werden in dieser Reihenfolge ausgeführt)' % len(jobs),
        'Geöffneter Plan: ' + (pfad or plan or '(unbekannt)'),
    ]
    teile = []
    for nr, (job, vs_funktionen) in enumerate(jobs, 1):
        teile.append('===== Auftrag %d: %s' % (nr, job.get('beschreibung') or '(ohne Beschreibung)'))
        teile.append('Plan: %s | erstellt: %s | gültig bis: %s' % (
            job.get('plan_datei') or '?', ortszeit(job.get('erstellt', '')), ortszeit(job.get('gueltig_bis', ''))))
        teile.extend(zusammenfassung(job.get('code') or ''))
        teile.append('')
        teile.append((job.get('code') or '').replace('\r\n', '\n'))
        teile.append('')
    text = '\r'.join('\n'.join(teile).split('\n'))
    try:
        dlg = vs.CreateLayout('Claude-Aufträge freigeben?', False, 'Alle ausführen', 'Alle ablehnen')
        ids = []
        for i, zeile in enumerate(kopf):
            vs.CreateStaticText(dlg, 10 + i, zeile, 90)
            ids.append(10 + i)
        vs.CreateStaticText(dlg, 30, 'Vollständiger Code (Änderungen hier werden nicht übernommen):', 90)
        ids.append(30)
        vs.CreateEditTextBox(dlg, 31, text, 90, 24)
        ids.append(31)
        vs.SetFirstLayoutItem(dlg, ids[0])
        for vorher, nachher in zip(ids, ids[1:]):
            vs.SetBelowItem(dlg, vorher, nachher, 0, 0)

        def handler(item, data):
            return None

        return vs.RunLayoutDialog(dlg, handler) == 1
    except Exception:
        return False


# ---------------------------------------------------------------- Ausführen

def vorpruefung(job, allowlist, plan):
    """Gibt (fehler oder None, vs_funktionen) zurück."""
    erwartet = (job.get('plan_datei') or '').strip()
    werkzeug = job.get('werkzeug') or job.get('lese_skript')
    ist_lesen = bool(werkzeug) and werkzeug in FESTE_WERKZEUGE and FESTE_WERKZEUGE[werkzeug][1] == 'lesen'
    if not ist_lesen and not erwartet:
        return 'Kein Plan-Dateiname angegeben. Nicht ausgeführt.', set()
    # macOS liefert Umlaute in Dateinamen oft zerlegt (NFD), Claude schickt sie zusammengesetzt (NFC).
    if erwartet and unicodedata.normalize('NFC', erwartet).lower() != unicodedata.normalize('NFC', plan).lower():
        return "Falscher Plan geöffnet: erwartet '%s', geöffnet ist '%s'. Nicht ausgeführt." % (erwartet, plan), set()
    bis = zeit_lesen(job.get('gueltig_bis', ''))
    if bis is None or datetime.datetime.now(datetime.timezone.utc) > bis:
        return 'Auftrag ist abgelaufen. Nicht ausgeführt.', set()
    if werkzeug:
        if werkzeug not in FESTE_WERKZEUGE:
            return "Unbekanntes Werkzeug '%s'." % werkzeug, set()
        return None, set()
    fehler, vs_funktionen = pruefe_code(job.get('code', ''), allowlist)
    if fehler:
        return 'Sicherheitsprüfung: ' + ' | '.join(fehler), vs_funktionen
    return None, vs_funktionen


class VsZaehler(object):
    """Reicht vs-Funktionen durch und zählt, welche wie oft aufgerufen wurden."""

    def __init__(self):
        self.zaehler = {}

    def __getattr__(self, name):
        fn = getattr(vs, name)
        zaehler = self.zaehler

        def aufruf(*args, **kwargs):
            zaehler[name] = zaehler.get(name, 0) + 1
            return fn(*args, **kwargs)
        return aufruf


def fuehre_code_aus(job, plan):
    zaehler = VsZaehler()
    umgebung = {'__builtins__': dict(SICHERE_BUILTINS), 'vs': zaehler, 'math': math,
                'mm': mm, 'in_mm': in_mm, 'qm': qm, 'm': m_zu, 'in_m': in_meter,
                'punkte': punkte, 'flaeche': flaeche, 'uuid': uuid, 'obj': obj,
                'result': 'Befehl ausgeführt.'}
    try:
        exec(compile(job.get('code', ''), '<claude>', 'exec'), umgebung)
        return {'ok': True, 'plan': plan, 'ergebnis': umgebung.get('result'),
                'vs_aufrufe': dict(sorted(zaehler.zaehler.items()))}
    except Exception:
        return {'ok': False, 'plan': plan, 'fehler': traceback.format_exc(limit=3),
                'vs_aufrufe_bis_fehler': dict(sorted(zaehler.zaehler.items()))}


def abschliessen(job_id, laeuft, ergebnis):
    try:
        schreibe_ergebnis(job_id, ergebnis)
    finally:
        try:
            os.remove(laeuft)
        except OSError:
            pass


def main():
    if not os.path.isdir(QUEUE_DIR):
        vs.AlrtDialog('Claude-Bridge: Ordner nicht gefunden:\n' + QUEUE_DIR)
        return
    try:
        allowlist = lade_allowlist()
    except Exception:
        vs.AlrtDialog('Claude-Bridge: vs_erlaubt.txt fehlt oder ist unlesbar:\n' + ALLOWLIST_DATEI)
        return
    dateien = sorted(f for f in os.listdir(QUEUE_DIR) if f.startswith('job_') and f.endswith('.json'))
    if not dateien:
        vs.Message('Claude-Bridge: keine offenen Aufträge.')
        return
    plan = plan_name()
    pfad_plan = plan_pfad()
    gelesen = 0
    direkt = 0
    abgelehnt = []
    zur_freigabe = []  # (job_id, laeuft, job, vs_funktionen)

    for name in dateien:
        pfad = os.path.join(QUEUE_DIR, name)
        laeuft = pfad[:-5] + '.running'
        try:
            os.rename(pfad, laeuft)  # atomar übernehmen; scheitert, wenn zurückgezogen
        except OSError:
            continue
        job_id = name[4:-5]
        try:
            with open(laeuft, 'r', encoding='utf-8') as f:
                job = json.load(f)
            if job.get('id') != job_id:
                raise ValueError('ID passt nicht zum Dateinamen')
        except Exception:
            abschliessen(job_id, laeuft, {'ok': False, 'fehler': 'Auftrag unlesbar: ' + traceback.format_exc(limit=1)})
            abgelehnt.append('unlesbar')
            continue
        fehler, vs_funktionen = vorpruefung(job, allowlist, plan)
        if fehler:
            abschliessen(job_id, laeuft, {'ok': False, 'plan': plan, 'fehler': fehler})
            abgelehnt.append(fehler)
            continue
        werkzeug = job.get('werkzeug') or job.get('lese_skript')
        if werkzeug:
            fn, art = FESTE_WERKZEUGE[werkzeug]
            parameter = job.get('parameter') if isinstance(job.get('parameter'), dict) else {}
            try:
                ergebnis = {'ok': True, 'plan': plan, 'ergebnis': fn(parameter)}
            except ValueError as e:
                ergebnis = {'ok': False, 'plan': plan, 'fehler': str(e)}
            except Exception:
                ergebnis = {'ok': False, 'plan': plan, 'fehler': traceback.format_exc(limit=3)}
            abschliessen(job_id, laeuft, ergebnis)
            if art == 'lesen':
                gelesen += 1
            else:
                direkt += 1
            continue
        if vs_funktionen <= NUR_NEU_FUNKTIONEN:
            ergebnis = fuehre_code_aus(job, plan)
            if ergebnis.get('ok'):
                ergebnis['ergebnis'] = ergebnis.get('ergebnis')
                ergebnis['freigabe'] = 'ohne Dialog (nur lesen/neu zeichnen)'
                direkt += 1
            else:
                abgelehnt.append('Fehler bei der Ausführung')
            abschliessen(job_id, laeuft, ergebnis)
            continue
        zur_freigabe.append((job_id, laeuft, job, vs_funktionen))

    ausgefuehrt = 0
    if zur_freigabe:
        freigegeben = sammel_dialog([(j, f) for (_, _, j, f) in zur_freigabe], plan, pfad_plan)
        for job_id, laeuft, job, _ in zur_freigabe:
            if freigegeben:
                ergebnis = fuehre_code_aus(job, plan)
                ergebnis['freigabe'] = 'im Dialog freigegeben'
                if ergebnis.get('ok'):
                    ausgefuehrt += 1
                else:
                    abgelehnt.append('Fehler bei der Ausführung')
            else:
                ergebnis = {'ok': False, 'plan': plan, 'fehler': 'Vom Nutzer in Vectorworks abgelehnt.'}
                abgelehnt.append('abgelehnt')
            abschliessen(job_id, laeuft, ergebnis)
        try:
            vs.ReDrawAll()
        except Exception:
            pass

    if direkt:
        try:
            vs.ReDrawAll()
        except Exception:
            pass
    meldung = 'Claude-Bridge: %d gelesen, %d neu angelegt (ohne Dialog), %d nach Freigabe ausgeführt' % (gelesen, direkt, ausgefuehrt)
    if abgelehnt:
        meldung += ', %d NICHT ausgeführt – %s' % (len(abgelehnt), str(abgelehnt[0])[:150])
    vs.Message(meldung)


main()
