# Pflanzsymbole

Für schematische Pflanzpläne liefert Vectorworks 2026 (deutsche Version) schwarz-weiße Staudensymbole mit. Sie heißen „Staude sw“ plus Nummer, zum Beispiel `Staude sw 1.4.5`. Es gibt rund 150 davon.

Die Symboldatei ist nicht in diesem Repo, weil sie zu Vectorworks gehört und nicht unter der MIT-Lizenz weitergegeben werden darf.

## Wo sie liegen

Im Programmordner von Vectorworks:

`Bibliotheken/Pflanzen/2D-Symbole/Schematisch/Schematisch.vwx`

Unter macOS ist der Programmordner normalerweise `/Applications/Vectorworks 2026`. Fehlt die Datei dort, erscheinen die Symbole im Online-Teil des Zubehör-Managers.

## Symbole in den Plan holen

1. In Vectorworks den Zubehör-Manager öffnen.
2. In den Vectorworks-Bibliotheken zu Pflanzen > 2D-Symbole > Schematisch gehen.
3. Die gewünschten Symbole in den geöffneten Plan importieren.

**Dieser Schritt geht nur von Hand.** Im Test fand die Bridge die „Staude sw“-Symbole in keiner der durchsuchten Bibliotheken. Am besten gleich ein paar mehr importieren, als du Stauden hast.

Schraffuren aus der lokalen Bibliothek kann die Bridge dagegen nach Freigabe selbst importieren (`vs.BuildResourceList2`, `vs.ImportResourceToCurrentFile`).

## Symbole mit Claude setzen

**1. Legende anlegen.** Ist das Symbol im Plan vorhanden, setzt freier Code (`vw_python_ausfuehren`) die erste Pflanze:

```python
alt = vs.ActiveClass()
vs.NameClass('Legende')
try:
    vs.Symbol('Staude sw 1.4.5', (m(0), m(0)), 0)
    h = vs.LNewObj()
finally:
    vs.NameClass(alt)
result = uuid(h)
```

Dabei entsteht ein Pflanzenobjekt (Typ 86). Den botanischen Namen danach im Objekt eintragen.

**2. Weitere Pflanzen setzen.** `vw_pflanzen_setzen` kopiert die Pflanze aus der Legende. Ohne Vorlage im Plan meldet das Werkzeug „Keine Pflanze und kein Pflanzenstil … gefunden“.

## Empfehlungen

- Je Art ein Symbol, im ganzen Plan gleich.
- Zwei Größen genügen meist, zum Beispiel 0,45 m für Leitstauden und 0,30 m für Begleitstauden.
- Die Legende auf eine Ebene oder Klasse mit „Legende“ im Namen legen. Diese Pflanzen zählen dann nicht in Pflanzliste und Mengen.
