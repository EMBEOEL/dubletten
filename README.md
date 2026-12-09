# dubletten

Duplikat-Finder für den **gesamten Rechner oder einzelne Ordner** – zusammen mit
**Google Drive** und **pCloud** in einem einzigen Vergleich.

Erkennt:

- exakt identische Dateien (Bilder, Musik, Dokumente und alle anderen Typen)
  über Prüfsummen,
- **gedrehte, gespiegelte oder verkleinerte Bilder** (auch **Thumbnails**) über
  einen visuellen Vergleich (Perceptual Hash), bei dem Rotation und Skalierung
  keine Rolle spielen.

Vor dem Löschen sehen Sie jede Duplikat-Gruppe mit Pfad, Ort (Lokal / Drive /
pCloud), Größe und Datum und entscheiden per Klick, was bleibt. Eine Regel
markiert automatisch vor: **neueste oder älteste Datei behalten** und optional
**Dateien in einem bevorzugten Ordner**. Standardmäßig wird **nur in den
Papierkorb bzw. Cloud-Trash** verschoben – nichts geht unwiderruflich verloren,
es sei denn, Sie wählen ausdrücklich „endgültig löschen“.

## Installation (Linux)

```bash
sudo apt install python3-tk        # Tkinter, falls noch nicht vorhanden
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Start

Grafische Oberfläche (empfohlen):

```bash
python -m dubletten
```

Kommandozeile (Trockenlauf, zeigt nur an, was gelöscht würde):

```bash
python -m dubletten --scan ~/Bilder --scan ~/Dokumente --drive --pcloud --keep newest
```

Tatsächlich löschen (erst nach zusätzlicher Bestätigung):

```bash
python -m dubletten --scan ~/Bilder --drive --keep newest --delete
```

Wichtige Optionen:

| Option | Bedeutung |
| --- | --- |
| `--scan ORDNER` | Lokaler Ordner, mehrfach angebbar |
| `--drive` / `--pcloud` | Cloud einbeziehen |
| `--keep newest\|oldest\|largest` | Welche Datei behalten wird |
| `--prefer-folder TEXT` | Dateien mit diesem Text im Pfad bevorzugt behalten |
| `--all-types` | Alle Dateitypen (Standard: Bilder, Musik, Dokumente) |
| `--permanent` | Endgültig löschen statt Papierkorb/Trash |
| `--delete` | Ohne dieses Flag wird nichts gelöscht (Trockenlauf) |
| `--report bericht.json` | Ergebnis als JSON speichern |

## Cloud-Anmeldung (einmalig einrichten)

Die App öffnet beim ersten Cloud-Scan Ihren Browser zur Anmeldung. Damit das
funktioniert, müssen Sie einmalig **eigene API-Zugangsdaten** erstellen und in
die Datei `~/.config/dubletten/config.json` eintragen (Vorlage:
[`config.example.json`](config.example.json)). Alternativ funktionieren die
Umgebungsvariablen `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
`PCLOUD_CLIENT_ID`, `PCLOUD_CLIENT_SECRET`.

### Google Drive

1. <https://console.cloud.google.com> öffnen und ein Projekt anlegen.
2. „APIs & Services → Library“: **Google Drive API** aktivieren.
3. „APIs & Services → OAuth consent screen“: Typ **External**, App-Namen
   eintragen, Ihre eigene Adresse als Testnutzer hinzufügen.
4. „Credentials → Create Credentials → **OAuth client ID** → Typ
   **Desktop app**“.
5. Client-ID und Client-Secret in `config.json` eintragen
   (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`).

### pCloud

1. <https://www.pcloud.com> → Konto → „API“ bzw. direkt
   <https://docs.pcloud.com/> folgen und eine **App** registrieren.
2. Als Redirect-URI genau Folgendes eintragen:
   `http://localhost:53718`
3. Client-ID und Client-Secret in `config.json` eintragen
   (`PCLOUD_CLIENT_ID`, `PCLOUD_CLIENT_SECRET`).

Anmelde-Tokens werden lokal unter `~/.config/dubletten/tokens.json` gespeichert
(Rechte 0600, verlassen Ihren Rechner nicht).

## Wie Duplikate erkannt werden

1. **Prüfsummen:** Alle Dateien derselben Größe werden gruppiert; innerhalb der
   Gruppen entscheidet der Inhalt (SHA-256 lokal, MD5 bei Drive,
   Content-Hash bei pCloud). Dateien verschiedener Quellen werden durch
   tatsächlichen Inhaltsvergleich bestätigt – es wird nie allein nach Name oder
   Größe gelöscht.
2. **Visueller Bildvergleich:** Jedes Bild wird auf 8×8 Graustufen verkleinert
   und als 64-Bit-Hash gespeichert – in vier Rotationen und gespiegelt. So
   finden sich Original und gedrehte Kopie sowie verkleinerte Kopien und
   Thumbnails derselben Aufnahme wieder. Die Gruppe wird im Fenster zur
   Kontrolle angezeigt; Sie behalten die Kontrolle über jede einzelne Datei.

## Hinweise

- pCloud verschiebt gelöschte Dateien in den pCloud-Papierkorb (dort
  wiederaufladbar); eine per-API „endgültige“ Einzel-Löschung bietet pCloud
  nicht an.
- HEIC/HEIF-Bilder (iPhone) werden nur erkannt, wenn Pillow sie lesen kann
  (`pip install pillow-heif` und in Python `pillow_heif.register_heif_opener()`
  ausführen – optional).
- Große Cloud-Konten brauchen beim ersten Scan etwas Zeit; danach ist der
  Abgleich rein lokal.

## Entwicklung

```bash
pip install -r requirements.txt
python -m pytest tests -q
```
