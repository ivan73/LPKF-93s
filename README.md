# LPKF-93s – Fräsdaten für den ProtoMat 93S ohne CircuitCAM

Erzeugt aus Gerber- und Excellon-Dateien (Fusion Electronics, EAGLE, KiCad …) direkt eine
`.LMD`-Datei für **LPKF BoardMaster 5.x**. Der Umweg über CircuitCAM entfällt.

Zwei Wege, gleiche Rechenlogik:

* **Weboberfläche** auf einem Raspberry Pi im Werkstattnetz: CAM-ZIP hochladen, Lagen prüfen,
  Werkzeuge wählen, Vorschau ansehen, LMD herunterladen.
* **Kommandozeile** `gerber2lmd.py` für Skripte und den eigenen Rechner.

Außerdem: **DXF-Zeichnungen** (AutoCAD & Co.) für Frontplatten, Gehäusedeckel und Ähnliches –
Außenkontur, Ausschnitte, Bohrungen und Gravur, siehe [Frontplatten aus DXF](#frontplatten-aus-dxf).

## Raspberry Pi einrichten

    git clone https://github.com/ivan73/LPKF-93s.git
    cd LPKF-93s
    sudo ./deploy/install.sh

Getestet mit Shapely 1.8 (Raspberry Pi OS Bookworm) und 2.x.

Danach läuft die Seite unter `http://<IP-des-Pi>:8093` und startet beim Booten automatisch.
Aufträge liegen in `data/` (die letzten 60 werden behalten, `LPKF_KEEP` ändert das).

Oben rechts erscheint der Knopf **Plotter-Steuerung**, sobald die Seite der Plotter-Steuerung
([LPKF-93s-control](https://github.com/ivan73/LPKF-93s-control)) erreichbar ist – standardmäßig auf demselben
Rechner unter Port 8094. Andere Adresse: `LPKF_CONTROL=http://192.168.1.50:8094` in `deploy/lpkf-93s.service`,
leer lassen blendet den Knopf ganz aus. Die Erreichbarkeit wird alle 20 s neu geprüft.

**LMD auf dem Server:** Jede fertige LMD wird zusätzlich unter ihrem Namen in `~/LMD` des Dienstbenutzers
gespeichert (gleicher Name wird überschrieben). Anderer Ordner: `LPKF_SAVE_DIR=/pfad` in
`deploy/lpkf-93s.service`, leer = nicht speichern. Läuft die Plotter-Steuerung auf demselben Rechner, diesen Ordner
dort unter *Einstellungen → Ordner mit LMD-Dateien* eintragen – dann stehen die Dateien direkt in ihrer Auswahlliste.

**An Plotter-Steuerung senden:** Ist die Steuerung erreichbar, übergibt dieser Knopf die LMD direkt an sie
(sie erscheint dort als Auftrag). Das geht auch, wenn beide Programme auf verschiedenen Rechnern laufen
(`LPKF_CONTROL` mit voller Adresse).

Aktualisieren: `git pull && sudo systemctl restart lpkf-93s`

### Ablauf auf der Seite

1. In Fusion *CAM-Daten erzeugen* und das ZIP auf die Seite ziehen (oder einzelne Gerber/Excellon-Dateien).
2. Die Zuordnung prüfen. Kupfer Top/Bottom, Umriss, Bohrungen und Lötstoppmasken werden automatisch erkannt,
   und zwar über Gerber-X2-Attribute, EAGLE-Ebenennamen und Dateinamen. Werkzeuge wählen.
3. **LMD erzeugen**. Die Seite rechnet, prüft das Ergebnis selbst und zeigt die Fräsbahnen.
   Nur bei „Prüfung bestanden“ herunterladen und in BoardMaster über *Datei → Import → LMD/LPR* laden.

### Bohrer je Durchmesser (z. B. Vias für Drahtbrücken)

In Schritt 2 listet die Seite jeden Bohrdurchmesser aus der Excellon-Datei mit Anzahl, Art und vorgeschlagenem Bohrer.
Vias erkennt sie an Excellon-Attributen (`ViaDrill`, z. B. KiCad), sonst geschätzt am Durchmesser (≤ 0,7 mm, „Via?“).
Für jeden Durchmesser lässt sich ein anderer Bohrer wählen, z. B. 0,61-mm-Vias mit 0,8 mm bohren, wenn sie mit
Drahtbrücken statt Nieten durchkontaktiert werden. Der **Restring** wird dabei live angezeigt, also der Abstand
zwischen Bohrung und Außenrand des Pads:

* grün: ab 0,15 mm, ausreichend
* gelb: unter 0,15 mm, das Lötauge kann abreißen
* rot: unter 0,05 mm, das Pad ist praktisch weggebohrt

Wer Vias regelmäßig mit Draht lötet, stellt am besten gleich im Layout einen größeren Via-Durchmesser ein.
Die Auswahl wird je Durchmesser gemerkt. Kommandozeile: `--drill-map "0.61=Spiral Drill 0.8 mm"`.

### Ankörnen

Standardwerkzeug ist `Universal Cutter 0.2 mm (8 mil)`, also derselbe Fräser wie beim Isolieren.
Alternativ ist `Universal Cutter 0.2 mm marking` wählbar. Kommandozeile: `--mark-tool`.

### Reihenfolge prüfen (Ablauf)

Unter der Vorschau gibt es neben „Bestückungsseite“ und „Lötseite“ den Reiter **Ablauf**. Er zeigt die Bahnen
und Bohrungen einer Phase genau in der Reihenfolge, in der sie in der LMD stehen:

* **Abspielen:** abspielen, schrittweise vor und zurück (Pfeiltasten, Leertaste), Schieberegler zum Springen
* **Darstellung:** gefräst grün, aktueller Schritt kupferfarben mit Absenkpunkt, Leerwege gestrichelt, Offenes grau
* **Anzeige:** Werkzeug, Werkzeugwechsel, Koordinaten der Bohrung und Leerweg bis hier bzw. gesamt
* **Ansicht:** Mausrad zoomt, Ziehen verschiebt, Doppelklick setzt zurück

### Geschätzte Fräszeit

Im Ergebnis steht je Phase eine Zeitschätzung mit Schnittweg, Absenkungen, Bohrungen und Werkzeugwechseln.
Der Ablauf-Player zeigt zusätzlich die Zeit bis zum aktuellen Schritt. Grundlage sind die **Maschinenwerte**
im aufklappbaren Bereich darunter:

| Wert | Richtwert | Herkunft |
|---|---|---|
| Je Bohrung / Ankörnpunkt, Absenken + Heben | 1 s | 93s-Handbuch: max. 60 Hübe/min |
| Vorschub Konturfräser | 2 mm/s | 93s-Handbuch, Konturfräsen |
| Vorschub Isolier- / Ausräumfräser | 10 / 8 mm/s | Annahme |
| Leerfahrt | 30 mm/s | Annahme |
| Werkzeugwechsel | 60 s | Annahme (manueller Wechsel) |

Nach dem ersten echten Lauf am besten die Vorschübe aus der BoardMaster-Werkzeugbibliothek eintragen.
Die Werte merkt sich der Browser.

## Kommandozeile

    sudo apt install python3-shapely python3-matplotlib      # oder: pip install -r requirements.txt

    python3 gerber2lmd.py --top copper_top.gbr --bottom copper_bottom.gbr --outline profile.gbr \
        --drill drill_1_16.xln -o platine.LMD --preview platine.png --verify

    python3 verify.py platine.LMD --top … --bottom … --outline … --drill …   # Prüfung einzeln
    python3 lmdinfo.py platine.LMD                                         # Inhalt anzeigen

Einseitig: nur `--bottom` (oder nur `--top`). Nicht durchkontaktierte Bohrungen: `--drill-npth`.

| Option | Standard | Bedeutung |
|---|---|---|
| `--iso-tool` | `Universal Cutter 0.2 mm (8 mil)` | Isolierfräser (Name wie in der BoardMaster-Bibliothek) |
| `--iso-width` | 0 (= Fräserbreite) | Isolationsbreite in mm; daraus wird die Kanalzahl berechnet |
| `--overlap` | 0.3 | Mindestüberlappung benachbarter Kanäle (30 %) |
| `--passes` | 1 | feste Kanalzahl, nur ohne `--iso-width` |
| `--pad-width` | 0 (aus) | Pad-Freistellung: um Lötpads so breit freifräsen (mm) |
| `--mask-top` / `--mask-bottom` | – | Lötstoppmaske, daraus werden die Pads erkannt |
| `--rubout-tool` | `End Mill 1.0 mm (39 mil)` | Freie Flächen ausräumen, `""` = aus |
| `--rubout-into-iso` | `0.1` | mm, so weit fährt das Ausräumen in den äußeren Isolationskanal hinein |
| `--cut-tool` | `End Mill 2.0 mm (79 mil) long` | Außenkontur |
| `--tabs` / `--tab-width` | 0 / 1.0 mm | Haltestege mittig auf den längsten Kanten |
| `--hole-router` | `Contour Router 2.0 mm (79 mil)` | Bohrungen > 2,4 mm werden kreisförmig gefräst |
| `--no-marking` | – | Bohrungen nicht vorher ankörnen |

### Isolationsbreite und Überlappung

Aus Breite *W*, Fräser *d* und Mindestüberlappung *ü* ergibt sich die Kanalzahl
*n* = 1 + ⌈(W − d) / (d · (1 − ü))⌉. Die Kanäle werden gleichmäßig verteilt, sodass die Breite genau stimmt.
Die tatsächliche Überlappung kann daher größer sein als eingestellt. Beispiele mit 0,2-mm-Fräser und 30 %:

| Breite | Kanäle | Versatz | tatsächliche Überlappung |
|---|---|---|---|
| 0,2 mm | 1 | – | – |
| 0,34 mm | 2 | 0,14 mm | 30 % |
| 0,4 mm | 3 | 0,10 mm | 50 % |
| 1,0 mm | 7 | 0,133 mm | 33 % |

Wo zwischen zwei Kupferflächen weniger Platz ist, entfallen die äußeren Kanäle dort automatisch.
Die Weboberfläche zeigt die Rechnung beim Eintippen live an.

### Pad-Freistellung

Gefräste Platinen haben meist keinen Lötstopplack. Damit beim Löten kein Zinn überzieht, kann um die Lötpads
breiter freigefräst werden als an den Leiterbahnen, z. B. Isolation 0,4 mm und Pads 0,8 mm.
Die Pads werden aus der **Lötstoppmaske** erkannt (bedrahtet und SMD; Fusion/EAGLE exportieren sie mit,
z. B. `.stc`/`.sts` oder `soldermask_top.gbr`). Fehlt sie, dienen die Bohrungen als Ersatz (nur bedrahtete Pads).
Die zusätzlichen Ringe werden überall gekappt, wo sie Kupfer berühren würden, also auch die Leiterbahn am Pad
und benachbarte Masseflächen. Breiter als der Abstand im Layout (z. B. Polygon-*Isolate* in EAGLE) wird es daher nicht.

## Was in der LMD landet

| BoardMaster-Phase | Inhalt |
|---|---|
| MillingTop / MillingBottom | Isolation + Ausräumen, Bottom **ungespiegelt** (wie CircuitCAM, BoardMaster spiegelt) |
| DrillingPlated / DrillingUnplated | Jede Bohrung bekommt den nächstliegenden Spiralbohrer 0,2–2,4 mm, größere Löcher werden gefräst |
| MarkingDrills | Ankörnen aller Bohrungen mit 0,2 mm |
| CuttingOutside | Außenkontur, Fräsermitte um den Radius nach außen versetzt, gegen den Uhrzeigersinn |

Phasen- und Werkzeugtabelle stammen aus einer CircuitCAM-4.0-Datei der LBS Meran
(`lpkf93s/template.json`), damit die Namen zur BoardMaster-Werkzeugbibliothek passen.

### Vorprüfung

„LMD erzeugen“ prüft zuerst in wenigen Sekunden, ohne Fräsbahnen zu rechnen:

* Abstände zwischen Kupferflächen, die enger sind als der Isolierfräser (dort würde nicht getrennt)
* Bohrungen außerhalb der Platine
* Bohrungen, die größer als der größte Bohrer und zu klein für den Fräser sind
* zu dünner Restring durch eine gewählte Bohrerzuordnung
* Kupfer außerhalb des Platinenumrisses
* sehr große kupferfreie Flächen (über 60 % der Platine), die mit dem End Mill ausgeräumt würden – meist fehlt dann
  die Massefläche im Gerber-Export (siehe unten)

Ist alles sauber, startet die Berechnung sofort. Sonst zeigt die Seite die Befunde (anklickbar auf der Platine) und schlägt
bei Engstellen den größten Isolierfräser vor, der überall durchpasst („übernehmen und neu prüfen“).
Gerechnet wird dann erst nach **Trotzdem berechnen**.

### Massefläche fehlt im Gerber

Das Programm kennt nur, was in den Gerber-Dateien steht: Alles, was dort kein Kupfer ist, wird isoliert und
(mit „Ausräumen“) weggefräst. Fehlt die Massefläche im Export, wird sie also ausgeräumt. In Fusion/EAGLE passiert
das, wenn das Polygon keinem Signal zugeordnet ist (Polygon ohne Name bzw. „N$…“, mit *Orphans* aus wird es beim
Berechnen ganz entfernt). Abhilfe:

1. Polygon mit **NAME** dem Signal **GND** zuordnen (oder mit der Masseleitung verbinden).
2. **Ratsnest** ausführen – das Polygon muss gefüllt dargestellt werden, nicht nur als gestrichelter Rand.
3. CAM neu exportieren. Prüfen: Die Kupferdatei (`.cmp`/`.sol`) ist dann deutlich größer.

Soll das freie Kupfer nur stehen bleiben (ohne Verbindung zu GND), genügt es, „Ausräumen“ abzuschalten.

### Fortschritt

Die Berechnung läuft im Hintergrund. Die Seite zeigt einen Balken mit dem aktuellen Arbeitsschritt (z. B. „Bottom: Isolation
Kanal 2/4, Kupferfläche 56/104“), der bisherigen Dauer und einer geschätzten Restzeit. Rechnet der Pi gerade einen anderen
Auftrag, steht dort „Wartet auf einen anderen Auftrag“.

### Ansicht und Zoom

„Bestückungsseite“ und „Lötseite“ zeigen alle Bahnen als Vektorgrafik **in echter Fräserbreite** über dem Kupfer:
Isolation rot, Ausräumen blau, gefräste Bohrungen lila, Außenkontur grün, Bohrungen als Kreise.
Zoomen geht mit dem Mausrad, den Knöpfen **+ / − / Einpassen** oder mit zwei Fingern am Touchscreen, Verschieben durch Ziehen.
Ein Maßstabsbalken zeigt die Größe an. Weiße Stellen zwischen den Kanälen sind Kupfer, das stehen bleibt,
aber nicht zum Layout gehört.

### Reststreifen

Zwischen zwei Isolationskanälen bleiben oft schmale Kupferstreifen stehen, die nicht zum Layout gehören. Mit
„Reststreifen schmaler als … mm wegfräsen“ (Standard 0,5 mm) wird alles verbleibende Kupfer unter dieser Breite
zusätzlich mit dem Isolierfräser abgefahren. Leiterbahnen und Pads werden nie berührt, die Prüfung kontrolliert das.
Kommandozeile: `--sliver-width 0.5`.

### Übergang Isolation – Ausräumen

Der Ausräumfräser fährt standardmäßig 0,1 mm in den äußersten Isolationskanal hinein (Weboberfläche:
„überlappt Isolation um … mm“). Würden sich die Bahnen nur berühren, bliebe dort ein Haarstreifen Kupfer stehen,
sobald der Isolierfräser etwas schmaler fräst als nominal. Das passiert beim V-förmigen Universal Cutter schon,
wenn er ein paar Hundertstel zu wenig tief eintaucht. Näher als bis zur Mitte des äußersten Isolationskanals
kommt der Ausräumfräser dem Kupfer nie.

### Problemstellen anzeigen

Warnungen (z. B. „Abstand 0,152 mm < Fräser 0,20 mm“) und Prüffehler (Kurzschluss, Kupfer angefräst, fehlende Bohrung)
sind im Ergebnis anklickbar. Ein Klick öffnet die Vektoransicht der richtigen Seite mit allen Bahnen und dem Kupfer,
zoomt auf einen Ausschnitt von etwa 15 mm und markiert die Stelle; weitere Problemstellen derselben Seite erscheinen blass, die angeklickte Meldung ist in der Liste hervorgehoben. Bei Kurzschlüssen wird die engste Stelle zwischen den verbundenen
Kupferflächen gezeigt, also genau dort, wo der Fräser nicht durchkommt.

Abhilfe bei zu engen Abständen: einen feineren Isolierfräser wählen (z. B. `End Mill (RF) 0.15 mm`,
`Micro Cutter 0.13 mm` oder `0.1 mm`) oder im Layout den Mindestabstand vergrößern.

## Frontplatten aus DXF

Eine DXF-Datei (AutoCAD: *Speichern unter → DXF*, jede Version ab R12) einfach wie ein CAM-ZIP hochladen.
DWG kann nicht gelesen werden, das Format ist nicht offen.

Die Seite zeigt die **Layer der Zeichnung** mit ihrem Inhalt; je Layer wird die Bearbeitung gewählt:

| Bearbeitung | was passiert | Phase in BoardMaster |
|---|---|---|
| automatisch | Kreise bis 2,4 mm bohren, größte geschlossene Kontur = Außenkontur, geschlossene Konturen darin und größere Kreise = Ausschnitte, offene Linien und Texte gravieren | je nach Teil |
| Außenkontur | Fräser **außen** an der Linie, mit Haltestegen | CuttingOutside |
| Ausschnitt | Fräser **innen** an der Linie (Display, Schalter, Poti-Löcher …) | CuttingInside |
| Gravieren | Fräsermitte genau auf der Linie (Beschriftung, Skalen, Rahmen) | MillingTop / TextTop |
| Bohren | Kreise mit dem nächstgelegenen Spiralbohrer, größere als 2,4 mm werden als Ausschnitt gefräst | DrillingUnplated |
| nicht verwenden | Bemaßung, Hilfslinien … | – |

* Außenkontur und Ausschnitte werden mit **Radiuskorrektur** gefräst, das Maß der Zeichnung bleibt also erhalten.
  Innenecken eines Ausschnitts werden dabei mit dem Fräserradius gerundet (beim 1-mm-Fräser r = 0,5 mm).
* Unterstützt: Linien, Bögen, Kreise, Polylinien (auch mit Bögen), Ellipsen, Splines, Blöcke (werden aufgelöst,
  Elemente auf Layer 0 erben den Layer der Blockreferenz) sowie TEXT/MTEXT. Texte werden als Umriss graviert;
  klappt das nicht, in AutoCAD vorher `EXPLODE` bzw. `TXTEXP` anwenden.
* Einzelne Linien, die sich berühren (z. B. ein Rechteck aus vier LINEs), werden automatisch zu einer Kontur verbunden.
* **Einheit:** wird aus der Datei gelesen (`$INSUNITS`). Fehlt sie (z. B. bei R12), wird mm angenommen; die Seite
  zeigt die resultierende Größe an und die Einheit lässt sich auf mm, Zoll oder cm umstellen.
* Nullpunkt ist die linke untere Ecke der Zeichnung.
* Die Vorprüfung meldet offene Linien auf einem Ausschnitt-Layer (werden dann nur graviert) und Ausschnitte,
  die für den gewählten Fräser zu klein sind. Die Stellen sind anklickbar.
* **Reihenfolge in BoardMaster:** Gravur, Bohren, dann zuerst *CuttingInside* (Ausschnitte), zuletzt *CuttingOutside* –
  sonst liegt das Teil beim Ausschneiden der Öffnungen schon lose.
* Frästiefen stellt BoardMaster je Werkzeug ein. Für Aluminium oder Kunststoff die Werkzeugbibliothek anpassen;
  dickes Material ggf. in mehreren Durchgängen (Phase mehrmals mit wachsender Tiefe starten).

Kommandozeile:

    python3 dxf2lmd.py frontplatte.dxf --list          # Layer und Inhalt anzeigen
    python3 dxf2lmd.py frontplatte.dxf -o FRONT.LMD --layer Kontur=outer --layer Ausbrueche=cutout \
        --layer Gravur=engrave --layer Bohrungen=drill --tabs 2 --preview front.png

Weitere Optionen: `--unit mm|inch|cm`, `--cut-tool`, `--cut-in-tool`, `--engrave-tool`, `--tab-width`, `--no-marking`.

## Wegoptimierung

* **Reihenfolge:** Erst wird jeweils die nächstgelegene Bahn bzw. Bohrung gewählt. Danach optimiert ein 2-opt-Verfahren
  nach, das Teilfolgen umdreht und offene Bahnen wendet. Gestartet wird an der linken unteren Platinenecke.
* **Einstieg:** Geschlossene Ringe beginnen an dem Punkt, der zwischen Vorgänger und Nachfolger am günstigsten liegt.
* **Weniger Absenkungen:** Liegt das Ende einer Bahn höchstens 1 mm vom Anfang der nächsten entfernt und berührt
  die Verbindungsstrecke kein Kupfer, bleibt der Fräser unten. Heben und Senken kostet an der 93S mehr Zeit
  als ein kurzer Vorschubweg.
* **Rechenzeit:** Die Nachoptimierung ist je Arbeitsschritt auf 2 s begrenzt. Auf langsamen Rechnern wird sie
  dadurch etwas weniger gründlich, aber nie langsamer.

Bei der ldatemMAP-Platine (Isolation 0,4 mm, Pad-Freistellung 0,8 mm) ergibt das rund 40 % weniger Absenkungen und
gut 15 % weniger Leerweg als die einfache Reihenfolge.

## Sicherheitsprüfungen

* Warnung, wenn zwei Kupferflächen enger liegen als der Isolierfräser breit ist. Dort ist keine Trennung möglich.
* Isolationsbahnen werden je Kupferfläche berechnet. Bei Abstand = Fräserdurchmesser (z. B. 0,2 mm / 8 mil)
  bleibt die Trennbahn deshalb erhalten.
* Die Prüfung (`verify.py`, in der Weboberfläche automatisch) rechnet unabhängig nach:
  * Kein Fräser schneidet ins Kupfer.
  * Keine Restkupferfläche verbindet zwei Kupferflächen, es gibt also keinen Kurzschluss.
  * Alle Bohrungen sind vorhanden.

## Aufbau

    lpkf93s/core.py      Fräsbahnen berechnen, LMD zusammenstellen
    lpkf93s/gerber.py    Gerber-RS-274X- und Excellon-Leser
    lpkf93s/lmdio.py     LMD lesen/schreiben
    lpkf93s/detect.py    Lagenerkennung für Uploads
    lpkf93s/check.py     unabhängige Prüfung
    lpkf93s/dxf.py       DXF-Import (Frontplatten): Layer → Kontur, Ausschnitt, Gravur, Bohren
    lpkf93s/preview.py   PNG-Vorschau
    web/                 Flask-Weboberfläche
    deploy/              Installationsskript und systemd-Dienst
    docs/LMD-Format.md   Beschreibung des LMD-Formats

## Vor dem ersten echten Fräsen

Die erzeugten Dateien entsprechen formal den CircuitCAM-Ausgaben: Der Writer reproduziert eine CircuitCAM-LMD
byte-genau. Auf der Maschine sind sie aber noch nicht erprobt. Deshalb zuerst in BoardMaster importieren,
alle Phasen ansehen und einen Luftlauf (Z oben) oder ein Reststück fräsen.
