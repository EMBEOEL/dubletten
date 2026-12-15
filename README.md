# dubletten

Duplikat-Finder für den **gesamten Rechner oder einzelne Ordner** – inklusive
Ihrer Cloud, sobald diese als Ordner in das System eingebunden ist (z. B.
pCloud Drive oder ein `rclone mount` von Google Drive).

Erkennt:

- exakt identische Dateien (Bilder, Musik, Dokumente und alle anderen Typen)
  über Prüfsummen,
- **gedrehte, gespiegelte oder verkleinerte Bilder** (auch **Thumbnails**) über
  einen visuellen Vergleich (Perceptual Hash), bei dem Rotation und Skalierung
  keine Rolle spielen.

Vor dem Löschen sehen Sie jede Duplikat-Gruppe mit Pfad, Größe und Datum und
entscheiden per Klick, was bleibt. **Die Vorschau zeigt links das ausgewählte
Bild** (Bilder als Thumbnail, Textdateien als Auszug, alle anderen mit
Dateiinfos) und **rechts alle weiteren Bilder derselben Gruppe** als
Thumbnail-Leiste mit Mausrad-Scrollen: ein Klick zeigt ein Bild links an, ein
Doppelklick schaltet es zwischen „behalten" und „löschen" um – ideal für
Gruppen mit vielen Bildern. Vorschau und Vergleich berücksichtigen die
**EXIF-Ausrichtung**: Hochkant fotografierte Bilder werden automatisch
aufrecht gedreht – auch beim visuellen Vergleich.

**Manuelle Korrektur:** Einstufungen lassen sich jederzeit übersteuern:

- **Doppelklick** auf eine zum Löschen markierte Datei: *diese Datei behalten*.
- **Doppelklick** auf die behaltene Datei: die Regel wählt unter dem Rest neu
  – die andere Datei rückt zum Behalten nach, die gewählte wird zum Löschen
  markiert (Tausch).
- **Rechtsklick** auf eine Datei: *Manuell behalten (kein Duplikat)*, *Manuell
  löschen* oder zurück auf die *Automatik*.
- **Rechtsklick auf den Gruppenkopf**: *Ganze Gruppe behalten (auflösen)*,
  *Ganze Gruppe löschen (alle Dateien)* oder Automatik zurücksetzen.
  Manuelle Entscheidungen haben immer Vorrang vor der Automatik.

Manuell behaltene Dateien erscheinen blau („behalten (manuell)") und werden
niemals gelöscht, auch nicht beim Neuanwenden der Regel. „Markierungen
aufheben" setzt alle manuellen Korrekturen zurück.

**Geprüft-Freigabe (teilweises Löschen):** Wer die Fundliste in Etappen
durchgeht, markiert jede bearbeitete Gruppe als geprüft – **Doppelklick auf den
Gruppenkopf** oder Rechtsklick → *Als geprüft freigeben* (im Kopf steht dann
„✓ geprüft"). Der Button **„Nur geprüfte löschen"** entfernt ausschließlich
die Löschen-Markierungen in freigegebenen Gruppen; alles andere bleibt
unberührt.

**Gruppenkopf-Info:** Jeder Gruppenkopf verrät, wie die Gruppe entstand:
Ohne Zusatz = **exakt** (byte-identischer Inhalt), mit „visuell erkannt" =
ähnliche Kopien über den Bildvergleich. Wer nur exakte Duplikate will,
aktiviert „Schnellsuche (nur exakte Duplikate)". Eine Regel markiert automatisch vor:
**neueste oder älteste Datei behalten** und optional **Dateien in einem
bevorzugten Ordner**. Standardmäßig wird **nur in den Papierkorb** verschoben –
nichts geht unwiderruflich verloren, es sei denn, Sie wählen ausdrücklich
„endgültig löschen“. Längere Scans lassen sich mit **„Scan stoppen“**
unterbrechen; die bereits gefundenen Duplikate werden angezeigt.

## Installation (Linux)

Am einfachsten mit dem beiliegenden Skript (installiert Systempakete, weicht
automatisch auf pip in einer venv aus und richtet einen **Eintrag im
Anwendungsmenü** ein):

```bash
./install.sh
```

Danach erscheint die App als **„Dubletten-Finder"** im Anwendungsmenü (ggf.
erst nach Ab- und Wiederanmelden). Wichtig: Das geklonte Verzeichnis nicht
verschieben oder löschen – der Menü-Eintrag zeigt dorthin. Entfernen lässt
sich der Eintrag mit `rm ~/.local/share/applications/dubletten.desktop`.

Manuell (ohne Skript):

```bash
sudo apt install python3-tk python3-pil python3-requests python3-send2trash
python3 -m dubletten
```

Manuell:

```bash
sudo apt install python3-tk python3-pil python3-requests python3-send2trash
python3 -m dubletten
```

Oder klassisch mit venv:

```bash
sudo apt install python3-tk        # Tkinter, falls noch nicht vorhanden
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Cloud einbinden (ohne API-Zugangsdaten in dieser App)

Die App selbst braucht **keine Zugangsdaten**. Ihre Cloud erscheint als
ordinärer Ordner, den Sie einfach wie jeden anderen Ordner hinzufügen. Zwei
bewährte Wege:

**pCloud – offizieller Client**

1. Den pCloud-Desktop-Client von <https://www.pcloud.com/download.html>
   installieren und anmelden.
2. Der Cloud-Speicher erscheint als Ordner (Standard: `~/pCloudDrive`).

**Google Drive (und auch pCloud) – mit rclone**

1. `sudo apt install rclone`
2. Einmalig einrichten (Anmeldung im Browser):
   ```bash
   rclone config
   # n → Name: gdrive → Typ: drive → Default-Werte → Browser-Login
   # (für pCloud: Typ: pcloud)
   ```
3. Laufwerk einbinden:
   ```bash
   mkdir -p ~/Drive
   rclone mount gdrive: ~/Drive --vfs-cache-mode writes --daemon
   ```

Der erste Scan eines eingebundenen Cloud-Ordners lädt die Dateien zum
Vergleich herunter und kann daher etwas dauern; lokale Ordner sind davon nicht
betroffen.

## Start

Grafische Oberfläche (empfohlen):

```bash
python -m dubletten
```

Dann oben die gewünschten Ordner hinzufügen – z. B. `/home/NAME` für den
gesamten Rechner plus `~/pCloudDrive` oder `~/Drive` für die Cloud.

Kommandozeile (Trockenlauf, zeigt nur an, was gelöscht würde):

```bash
python -m dubletten --scan ~/Bilder --scan ~/pCloudDrive --keep newest
```

Tatsächlich löschen (erst nach zusätzlicher Bestätigung):

```bash
python -m dubletten --scan ~/Bilder --keep newest --delete
```

Wichtige Optionen:

| Option | Bedeutung |
| --- | --- |
| `--scan ORDNER` | Ordner zum Scannen, mehrfach angebbar (auch Cloud-Mounts) |
| `--types LISTE` | Wonach gesucht wird, kommagetrennt: `bilder`, `musik`, `dokumente`, `videos` oder `alle` (Standard: `bilder,musik,dokumente,videos`) |
| `--quick` | Schnellsuche: nur exakte Duplikate, ohne visuellen Bildvergleich |
| `--keep newest\|oldest\|largest` | Welche Datei behalten wird |
| `--prefer-folder TEXT` | Dateien mit diesem Text im Pfad bevorzugt behalten |
| `--include-hidden` | Versteckte Ordner einbeziehen |
| `--min-size N` | Dateien unter N Bytes überspringen |
| `--permanent` | Endgültig löschen statt Papierkorb |
| `--delete` | Ohne dieses Flag wird nichts gelöscht (Trockenlauf) |
| `--report bericht.json` | Ergebnis als JSON speichern |

## Aktualisierung

Die App zeigt ihre **Versionsnummer** in der Titelleiste und Statuszeile
(`Version N` – eine automatisch hochzählende Nummer). Beim Start prüft sie
selbst auf Updates: Ist eine neue Version verfügbar, erscheint der Button
**„⬇ Update verfügbar – installieren"**; ein Klick installiert sie, danach
startet die App **automatisch neu** – die Versionsnummer ist dann höher. Der
Button „Nach Updates suchen" prüft jederzeit von Hand und meldet auch
„alles aktuell".

Voraussetzung ist, dass die App per `git clone` (oder `install.sh` auf einem
geklonten Verzeichnis) installiert wurde und `git` installiert ist. Bei lokalen
uncommitteten Änderungen im App-Ordner wird das Update sicherheitshalber
abgelehnt.

## Wie Duplikate erkannt werden

1. **Prüfsummen:** Alle Dateien derselben Größe werden gruppiert; innerhalb
   der Gruppen entscheidet der Inhalt (SHA-256). Es wird nie allein nach Name
   oder Größe gelöscht.
2. **Visueller Bildvergleich:** Jedes Bild wird erst per Grob-Hash (64 Bit,
   rotations- und spiegelungsinvariant, Abstand ≤ 3) vorgeprüft; ein
   Kandidatenpaar gilt nur dann als Duplikat, wenn zusätzlich ein 24×24-
   Helligkeits-Fingerprint (mittelere Abweichung ≤ 8/255) **und** die
   Farbverteilung (64 Farbbins, Ähnlichkeit ≥ 0,9) übereinstimmen. Die
   Schwellen sind bewusst streng: Nur praktisch identische Bilder gelten als
   visuelle Duplikate – neu kodierte, verkleinerte, gedrehte und gespiegelte
   Kopien sowie Thumbnails werden erkannt, aber verschiedene Aufnahmen
   desselben Motivs (anderer Ausschnitt, anderer Zoom) nicht mehr. Rest-
   risiken lassen sich manuell korrigieren (siehe oben). Die Gruppe wird im Fenster zur
   Kontrolle angezeigt; Sie behalten die Kontrolle über jede einzelne Datei.

**Schnellsuche:** Der Haken „Schnellsuche" (CLI: `--quick`) überspringt den
visuellen Vergleich und findet nur exakte Duplikate über Prüfsummen – deutlich
schneller, sieht aber gedrehte oder verkleinerte Kopien nicht als Duplikate.

**Tempo:** Die Suche wird auf drei Wegen beschleunigt: Dateien mit
**eindeutiger Dateigröße** werden übersprungen (sie können keine exakten
Duplikate sein), Prüfsummen und Bild-Hashes werden **parallel** berechnet, und
Ergebnisse landen in einem **Cache** (`~/.cache/dubletten-cache.json`) – beim
nächsten Scan werden unveränderte Dateien sofort wiedererkannt statt neu
gehash't. Der erste Scan liest jede Datei einmal, Wiederholungen gehen
deutlich schneller.

**Dateitypen:** In der GUI wählen Sie per Häkchen, wonach gesucht wird
(Bilder, Musik, Dokumente, Videos, übrige Typen). In der CLI regelt das
`--types`, z. B. `--types bilder,videos` oder `--types alle`.

## Hinweise

- In Cloud-Ordnern wird das Löschen über die eingebundene Anwendung ausgeführt
  (Papierkorb des Dateisystems bzw. – je nach Client – Papierkorb der Cloud).
- HEIC/HEIF-Bilder (iPhone) werden nur erkannt, wenn Pillow sie lesen kann
  (`pip install pillow-heif` und in Python `pillow_heif.register_heif_opener()`
  ausführen – optional).
- Ein `rclone mount` sollte beim Scannen verbunden bleiben; bricht die
  Verbindung ab, überspringt die App nicht erreichbare Dateien mit einer
  Meldung im Verlauf.

## Entwicklung

```bash
pip install -r requirements.txt
python -m pytest tests -q
```
