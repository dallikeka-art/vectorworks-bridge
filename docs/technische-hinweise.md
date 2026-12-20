# Technische Hinweise

## Weg eines Auftrags

1. Die Erweiterung schreibt `job_<id>.json` in den Ordner `queue`.
2. Das Skript übernimmt den Auftrag auf Tastendruck und prüft Plan, Ablaufzeit und Code.
3. Nach der Ausführung schreibt es `result_<id>.json`. Die Erweiterung gibt das Ergebnis an Claude zurück.
4. Nicht übernommene Aufträge werden zurückgezogen und laufen nie mehr.

## Befunde zu Vectorworks 2026

| Befund | Folge |
| --- | --- |
| `vs.HArea` liefert keinen Wert | Fläche mit `vs.ObjAreaN` bestimmen |
| `vs.ArcByCenter` mit 360° erzeugt einen Bogen | Kreise mit `vs.Oval` zeichnen |
| `vs.GetLS` und `vs.SetLS` sind veraltet | `vs.GetLSN` und `vs.SetLSN` verwenden |
| `vs.HCenter` kann bei Pflanzen neben dem Einfügepunkt liegen | `vs.GetSymLoc` verwenden |
| `vs.AddHole` liefert ein neues Handle, die Vorlage bleibt stehen | Mit dem neuen Handle arbeiten, Vorlage löschen |
| `vs.GetName` liefert bei unbenannten Objekten „none“ | Als leer behandeln |
| macOS liefert Umlaute in Dateinamen oft zerlegt | Namen vor dem Vergleich nach NFC normalisieren |

## Grenzen

- Vectorworks muss geöffnet sein, jeder Auftrag braucht einen Tastendruck.
- Im freien Code sind unter anderem `import`, `while`, Potenzen (`**`), `global` und Namen mit `_` am Anfang gesperrt.
- 3D und Rendering stehen nicht im Fokus.
