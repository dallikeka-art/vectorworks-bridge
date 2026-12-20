# Vectorworks-Bridge

Verbindet Claude Desktop mit der geöffneten Vectorworks-Zeichnung. Claude kann den Plan lesen, 2D-Elemente, Schraffuren und Pflanzen zeichnen und Mengen auswerten. Läuft unter macOS und Windows.

Alles läuft lokal über einen Ordner auf dem Rechner. Vectorworks wird nur aktiv, wenn du ein Tastenkürzel drückst.

## Aufbau

| Ordner | Inhalt |
| --- | --- |
| `extension/` | Erweiterung für Claude Desktop (MCP-Server, Node) |
| `vectorworks/` | Skript für Vectorworks und Liste der freigegebenen Funktionen |
| `docs/` | [Projektvorlage](docs/projektvorlage.md), [Pflanzsymbole](docs/pflanzsymbole.md) und [technische Hinweise](docs/technische-hinweise.md) |

## Installation

Voraussetzungen: Vectorworks 2026 und Claude Desktop.

Die drei benötigten Dateien liegen fertig unter [Releases](https://github.com/dallikeka-art/vectorworks-bridge/releases): `vectorworks-bridge.mcpb`, `claude_ausfuehren.py` und `vs_erlaubt.txt`.

### 1. Bridge-Ordner anlegen

- **macOS:** `~/Library/Application Support/VW-Claude-Bridge`
- **Windows:** `%LOCALAPPDATA%\VW-Claude-Bridge`

`claude_ausfuehren.py` und `vs_erlaubt.txt` dorthin kopieren.

### 2. Erweiterung installieren

`vectorworks-bridge.mcpb` in Claude Desktop unter Einstellungen > Erweiterungen > Erweiterte Einstellungen installieren. Das Feld „Bridge-Ordner“ leer lassen.

### 3. Menübefehl in Vectorworks anlegen

1. Im Plug-in-Manager unter „Eigene Plug-ins“ einen neuen Menübefehl „Claude ausführen“ anlegen.
2. Als Sprache **Python Script** wählen und diesen Lader einfügen:

   ```python
   import os, sys
   if sys.platform == 'darwin':
       basis = os.path.expanduser('~/Library/Application Support')
   else:
       basis = os.environ.get('LOCALAPPDATA', '')
   pfad = os.path.join(basis, 'VW-Claude-Bridge', 'claude_ausfuehren.py')
   with open(pfad, 'r', encoding='utf-8') as f:
       exec(compile(f.read(), pfad, 'exec'), {'__name__': '__main__'})
   ```

3. In der Arbeitsumgebung den Befehl in ein Menü ziehen und ein freies Tastenkürzel vergeben.

### 4. Testen

Einen Plan öffnen, in Claude „Lies die Plan-Info“ schreiben und das Tastenkürzel drücken.

## Benutzung

1. Claude legt einen Auftrag ab. Er ist standardmäßig 120 Sekunden gültig.
2. Du drückst in Vectorworks das Tastenkürzel.
3. Lesen und Neuzeichnen laufen sofort. Änderungen an Bestehendem erscheinen mit vollständigem Code in einem Freigabe-Dialog.
4. Einmal Rückgängig nimmt einen Bridge-Lauf zurück.

## Sicherheit

- Werkzeuge in Claude nur **einmal erlauben**, nicht „immer erlauben“.
- Den Code im Freigabe-Dialog lesen, bevor du ihn ausführst.
- Code wird vor der Ausführung geprüft: keine Importe, keine Dateizugriffe, nur Funktionen aus `vs_erlaubt.txt`. Das erhöht die Hürde, ist aber **keine lückenlose Sandbox**.
- Automatische Sicherung in Vectorworks einschalten.
- `protokoll.jsonl`, `queue/` und `ergebnisse/` enthalten Projektdaten und gehören nicht ins Repo.

## Fehlerbehebung

| Meldung | Abhilfe |
| --- | --- |
| „Identifier not declared“ | Sprache des Menübefehls auf Python Script stellen |
| Auftrag abgelaufen | Auftrag neu stellen und das Tastenkürzel rechtzeitig drücken |
| Falscher Plan geöffnet | Den genannten Plan nach vorne holen. Nach „Speichern unter“ die Plan-Info neu lesen |
| Funktion nicht freigegeben | Funktion prüfen und bei Bedarf in `vs_erlaubt.txt` ergänzen |
| Pflanze oder Stil nicht gefunden | Eine Pflanze dieser Art einmal von Hand setzen |

## Selbst bauen

Dafür wird Node.js ab Version 18 benötigt.

```bash
cd extension
npm ci --omit=dev
npx @anthropic-ai/mcpb pack . ../vectorworks-bridge.mcpb
```

## Lizenz

[MIT](LICENSE)
