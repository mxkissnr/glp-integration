# Gaggiuino Local Profiler — Home Assistant Integration

Bindet den [Gaggiuino Local Profiler](https://github.com/mxkissnr/gaggiuino-local-profiler) als native HA-Entities ein — Maschinenstatus, Shotdaten und Live-Brühstatus direkt in Home Assistant, ohne Cloud.

## Voraussetzungen

- [Gaggiuino Local Profiler App](https://github.com/mxkissnr/gaggiuino-local-profiler) installiert und gestartet
- Home Assistant 2026.8.0 oder neuer

## Installation

### Home Assistant 2026.11 oder neuer (empfohlen)

Home Assistant 2026.11 hat HACS durch den eingebauten Marketplace ersetzt, und diese Integration steht in dessen Standardkatalog — ein eigenes Repository ist nicht nötig.

1. **Einstellungen → Marketplace** öffnen
2. Nach *Gaggiuino Local Profiler* suchen und installieren
3. Home Assistant neu starten

Eine bestehende HACS-Installation wird beim ersten Start von Home Assistant 2026.11 automatisch übernommen; HACS selbst lässt sich auf 2026.11 oder neuer nicht mehr installieren. Die `hacs.json` bleibt im Repository und bleibt erforderlich, an Installationen mit HACS ändert sich also nichts.

### Älteres Home Assistant (vor 2026.11): HACS

1. In HACS nach *Gaggiuino Local Profiler* suchen und installieren
2. Home Assistant neu starten

### Manuell

1. Den Ordner `custom_components/gaggiuino_profiler/` in `config/custom_components/` kopieren
2. Home Assistant neu starten

### Aktualisierungen

Auf Home Assistant 2026.11 oder neuer kommen Aktualisierungen für die Integration und beide mitgelieferten Karten über die Marketplace-Update-Entity dieser Integration — dort installieren und Home Assistant neu starten, wenn es dazu auffordert. Vor 2026.11 zeigt HACS dieselbe Aktualisierung in seiner eigenen Update-Entity.

### Beta-Versionen

Vorabversionen sind pro Repository opt-in. Auf Home Assistant 2026.11 oder neuer die Marketplace-Geräteseite der Integration öffnen, dort die Entity *Pre-release* aktivieren (sie ist standardmäßig deaktiviert) und einschalten. Der Marketplace bietet dann die Beta-Versionen an (Tags wie `v1.33.2b1`), du erhältst also den Entwicklungsstand der Integration und beider Karten. Er ist nur zum Testen gedacht und kann Fehler enthalten; zum Zurückwechseln die Entity wieder ausschalten, dann werden wie voreingestellt nur stabile Versionen angeboten.

Ein zweiter Weg ist der Dialog *Erneut installieren* im Marketplace: Er listet die Beta-Versionen mit der Kennzeichnung *Vorabversion*, eine davon lässt sich direkt installieren.

Auf älteren Home Assistant-Versionen bietet HACS die Beta-Versionen weiterhin über *Beta-Versionen anzeigen* an.

## Einrichtung

1. **Einstellungen → Geräte & Dienste → Integration hinzufügen**
2. Nach *Gaggiuino Local Profiler* suchen
3. Bei Supervisor-Installationen versucht die Einrichtung zuerst, die App automatisch zu erkennen — auch über das interne Container-Netzwerk, ein gemapter Host-Port ist dafür also nicht mehr erforderlich. Gelingt die automatische Erkennung, wird die Integration ohne weitere Eingabe hinzugefügt.
4. Findet die automatische Erkennung nichts, die URL des GLP-Apps manuell eingeben: `http://localhost:8099`
   > **`localhost` verwenden, nicht `homeassistant.local`** — mDNS-Auflösung schlägt innerhalb von HA OS intermittierend fehl und macht alle Sensoren unavailable. `localhost:8099` funktioniert immer zuverlässig.

Die Integration testet die Verbindung direkt beim Einrichten.

Auf Home Assistant OS mit installierter GLP-App bietet Home Assistant die Integration außerdem von selbst an: Sobald die App das unterstützt, erscheint ihre Meldung unter *Entdeckt*, und eine Bestätigung fügt die Integration mit der von der App gemeldeten Adresse hinzu. Die manuelle Einrichtung bleibt unverändert und funktioniert wie bisher. Eine bereits eingerichtete App wird an ihrer Installations-ID erkannt, egal unter welcher Adresse der Eintrag sie anspricht, und nicht erneut angeboten. Eine zweite App mit eigener Datenbank wird separat angeboten. Die Karte und der neue Eintrag tragen den Namen der App, die Bestätigung zeigt zusätzlich ihre Adresse.

## Shot Card

Die GLP Shot Card ist Teil dieser Integration und wird beim Einrichten automatisch als Dashboard-Ressource registriert — keine separate Karten-Installation oder manuelle Ressourcenkonfiguration nötig. Einfach eine Karte mit `type: custom:glp-card` zum Dashboard hinzufügen, nachdem diese Integration installiert ist. Der Quellcode liegt in [`cards/shot/`](cards/shot/).

<img src="cards/shot/docs/screenshots/card.png" width="420" alt="GLP Shot Card mit vorgeheizter Maschine, aktuellem Profil, Live-Kacheln und dem letzten Shot samt Druck-, Flow-, Temperatur- und Gewichtskurve"/>

Minimale Konfiguration — das Entity-Präfix wird aus dem `*_machine_status`-Entity erkannt, das die Integration anlegt:

```yaml
type: custom:glp-card
```

Vollständige Konfiguration:

```yaml
type: custom:glp-card
title: Gaggiuino
entity_prefix: sensor.gaggiuino_local_profiler_
switch_entity: switch.espresso_plug
glp_url: http://homeassistant.local:8099
machine: Kitchen GaggiMate
theme: ember-espresso
```

### Optionen der Shot Card

| Option | Beschreibung | Standard |
|---|---|---|
| `title` | Titel im Kartenkopf | `Gaggiuino` |
| `entity_prefix` | Präfix der Entities dieser Integration. Hat Vorrang vor `machine`, wenn beides gesetzt ist. | *(automatisch — aus dem `*_machine_status`-Entity)* |
| `switch_entity` | Switch-Entity der smarten Steckdose der Maschine. Der Power-Knopf im Kopf schaltet sie, und solange sie `off` oder `unavailable` meldet, zeigt die Karte die Ansicht "Maschine aus". | *(automatisch — aus dem Attribut `switch_entity` des `machine_status`-Sensors)* |
| `glp_url` | URL der Weboberfläche des GLP-Apps. Ergänzt einen "GLP ↗"-Link in der Fußzeile. | *(keine)* |
| `machine` | Name oder ID einer Maschine aus der Multi-Machine-Registry des Apps. Trifft das `*_machine_status`-Entity, dessen Name oder Entity-ID darauf verweist, und hält die gemerkte Switch-Entity pro Maschine getrennt, damit sich zwei Karten nicht überschreiben. Shots, Live-Werte und eine Switch-Entity liefert die Integration nur für die Standardmaschine: Für jede andere Maschine bleibt die Karte leer, statt die Standardmaschine zu zeigen, und hat nur dann einen Einschaltknopf, wenn du `switch_entity` setzt. | *(automatisch — erste Maschine mit "Gaggiuino" im Namen, sonst die erste gefundene)* |
| `theme` | Eines der acht Farb-Presets weiter unten. Färbt die Akzent-Tokens der Karte und das Maschinen-Icon. | *(keine — `--primary-color` des Home-Assistant-Themes)* |
| `accent_color` | Eigene, einfarbige Akzentfarbe als `#rrggbb` statt eines Presets. Überschreibt `theme`. Werte, die keine sechsstellige Hex-Farbe sind, werden ignoriert. | *(keine)* |
| `accent_gradient` | Eigener Verlauf mit zwei Stopps als `["#rrggbb", "#rrggbb"]`. Überschreibt `theme` und `accent_color`. Werte, die keine sechsstelligen Hex-Farben sind, werden ignoriert. | *(keine)* |

Jede der obigen Optionen lässt sich auch im visuellen Karten-Editor von Home Assistant statt in YAML einstellen.

### Farbthema pro Maschine

Die Akzentfarbe der Karte lässt sich pro Maschine thematisieren, damit sich mehrere Maschinen auf einem Dashboard gut unterscheiden lassen:

```yaml
type: custom:glp-card
theme: twilight-turkish
```

```yaml
type: custom:glp-card
accent_gradient: ["#dc4a1f", "#f5a623"]
```

Die acht Preset-Schlüssel: `amber-americano`, `ruby-ristretto`, `copper-cortado`, `twilight-turkish`, `marbled-macchiato`, `ember-espresso`, `mulberry-mocha`, `frosty-flat-white`.

Ein im App gesetztes Thema (Einstellungen → Maschinen) wird live aus dem Attribut `machines` des `*_machine_status`-Sensors gelesen und ohne YAML angewendet — es wählt außerdem das Maschinen-Icon für Gaggiuino und GaggiMate. Dieses synchronisierte Thema hat Vorrang vor den YAML-Optionen oben; die Optionen sind der manuelle Override und der Fallback für Installationen ohne App-seitiges Thema. Innerhalb der YAML-Optionen gewinnt `accent_gradient` vor `accent_color`, das wiederum vor `theme` gewinnt.

### Was die Shot Card zeigt

- Status-Punkt der Maschine (online / error / brüht) und die Zeit seit dem letzten Sync
- Fortschrittsbalken für das Vorheizen mit Countdown und einem "Brühbereit"-Badge, sobald die Maschine warm ist; bei einer GaggiMate wird Standby als aus angezeigt
- "Brühbereit bis"-Planer, solange die Maschine aus ist — nativer Zeit-Picker mit Setzen und Abbrechen, ein Live-Countdown bis zum automatischen Einschalten und die geplante Zielzeit; eine bereits verstrichene Uhrzeit wird für morgen geplant. Ruft den Service `gaggiuino_profiler.set_ready_by` auf. Eine Karte für eine weitere Maschine zeigt ihn nicht, weil die App nur ihre Standardmaschine plant
- Shot-Navigation — Pfeile und bis zu zehn Punkt-Indikatoren für die letzten Shots aus dem Attribut `recent_shots` des `machine_status`-Sensors, dazu Wischen nach links/rechts auf Touch-Geräten; springt bei einem neuen Shot zurück auf den neuesten
- Shot-Chart — Druck und Flow auf der linken Achse, Kesseltemperatur und Gewicht auf der rechten Achse, mit Legende der Spitzen- und Endwerte, sowohl für den angezeigten Shot als auch für den laufenden
- Live-Kacheln, solange die Maschine an ist — Kesseltemperatur mit Zielwert (hervorgehoben beim Aufheizen), Live-Druck und Live-Gewicht der Waage; während eines Shots dieselben Werte als Mini-Stats
- Profil-Auswahl für `select.*_profile` — öffnet sich in einem Sheet vom unteren Bildschirmrand, bleibt über State-Updates hinweg offen und wird ausgeblendet, wenn das Entity fehlt
- Tab "Bestellungen", wenn in der App offene Barista-Bestellungen liegen, mit Zähler-Badge; ein Tipp auf eine Bestellung öffnet ihre Details in einem Sheet mit Annehmen, Erledigt und Ablehnen
- Tab "Wartung", wenn die Wartungssensoren existieren — die fünf Wartungsaufgaben plus eine Zeile pro Mühle, jeweils mit Status-Pill, Tagen/Shots seit der letzten Wartung und Fortschrittsbalken; eine in der App pausierte Aufgabe zeigt die Pill „Pausiert“, eine dort abgeschaltete Aufgabe wird ausgeblendet; ein Tipp auf eine Aufgabe und die Bestätigung in einem Sheet markiert sie über `gaggiuino_profiler.maintenance_done` als erledigt; die Zeile lässt sich auch per Tastatur erreichen und bestätigen
- Dampf-Banner, solange der Dampfschalter an ist, Entkalkungs-Banner, solange die Maschine ihr Entkalkungsprogramm fährt
- Wasserstand in der Fußzeile mit Warnbanner unter 20 %
- Letzter Shot: Profil, Getränkeart, Kaffee mit Sorte und Röstdatum-Alter aus der Kaffeebibliothek, Mühle und Mahlgrad, Sterne-Bewertung, Score-Verdict, Brühverhältnis, Dauer, Ausbeute, durchschnittlicher Druck und Brühtemperatur
- Anzahl der heute gezogenen Shots
- Kurzbefehle — ein Tipp auf einen Live-Wert (Temperatur, Druck, Gewicht) öffnet dessen Home-Assistant-Verlauf, ein langer Druck auf die Kopfzeile öffnet die Maschine
- Rückmeldung — jede Aktion bestätigt sich mit einer kurzen Home-Assistant-Meldung, Handys vibrieren dazu. Beides nutzt die dokumentierten Karten-Events von Home Assistant und erscheint daher dort, wo Home Assistant seine eigenen Meldungen zeigt

### Sprachen der Shot Card

Die Karte folgt der Sprache des angemeldeten Home-Assistant-Benutzers und fällt auf einen sinnvollen Standard zurück, solange Home Assistant noch nicht verfügbar ist. Unterstützt: 🇩🇪 DE, 🇬🇧 EN, 🇮🇹 IT, 🇫🇷 FR, 🇪🇸 ES, 🇳🇱 NL. Jede andere Sprache fällt auf Englisch zurück.

## Order Card

Die GLP Order Card ist auf dieselbe Weise Teil dieser Integration und wird beim Einrichten automatisch als Dashboard-Ressource registriert. Einfach eine Karte mit `type: custom:glp-order-card` zum Dashboard hinzufügen, nachdem diese Integration installiert ist. Der Quellcode liegt in [`cards/order/`](cards/order/).

<img src="cards/order/docs/screenshots/card.png" width="360" alt="GLP Order Card mit Getränkemenü, einer gewählten Bohnen-Variante samt Geschmacksnoten, Herkunft und Aufbereitung und dem Bestell-Button"/>

Minimale Konfiguration — in einem Standard-Home-Assistant-Setup sind keine Optionen nötig:

```yaml
type: custom:glp-order-card
```

Ohne `glp_url` nutzt die Karte den Proxy der Integration, den Home Assistant mit der eigenen Sitzung authentifiziert — dabei wird nirgends ein Token gespeichert. Das ist die empfohlene Einrichtung. `glp_url` (und damit `glp_token`) nur setzen, wenn die Karte das GLP-App direkt erreichen muss, etwa auf einem Dashboard außerhalb von Home Assistant.

Vollständige Konfiguration (nur für den direkten Zugriff außerhalb von Home Assistant nötig):

```yaml
type: custom:glp-order-card
title: Bestellen
glp_url: http://homeassistant.local:8099
switch_entity: switch.espresso_plug
machine: Kitchen GaggiMate
theme: ember-espresso
```

### Optionen der Order Card

| Option | Beschreibung | Standard |
|---|---|---|
| `title` | Titel im Kartenkopf | *(lokalisiert — `Bestellen`, `Order`, …)* |
| `glp_url` | URL des GLP-Apps auf Port 8099. Nur nötig, wenn die Karte außerhalb von Home Assistant verwendet wird oder die Ingress-Erkennung nicht greift. | *(automatisch — HA-Ingress)* |
| `glp_token` | API-Token des GLP-Apps, nur für den Direkt-URL-Modus. Achtung: Jeder Home-Assistant-Benutzer, der das Dashboard öffnen kann, kann ihn im YAML lesen. | *(keiner)* |
| `switch_entity` | Switch-Entity der Maschine. Solange sie `off` oder `unavailable` meldet, zeigt die Karte die Ansicht "Maschine aus". | *(automatisch — aus dem Attribut `switch_entity` des `machine_status`-Sensors)* |
| `machine` | Name oder ID einer Maschine aus der Multi-Machine-Registry des Apps. Legt fest, welches `*_machine_status`-Entity die `switch_entity` liefert, versieht jede Bestellung mit dem Maschinennamen und begrenzt das Maschinen-Thema darauf. Für eine andere Maschine als die Standardmaschine setzt du `switch_entity` selbst; die Switch-Entity der Standardmaschine wird nicht verwendet. | *(automatisch — erste Maschine mit "Gaggiuino" im Namen, sonst die erste gefundene)* |
| `new_badge_days` | Wie viele Tage ein neu hinzugefügtes Menü-Item sein NEW-Badge behält. | `7` |
| `theme` | Eines der acht Farb-Presets weiter unten. Färbt den Bestell-Button, die Auswahl-Hervorhebungen und das Maschinen-Icon. | *(keine — `--primary-color` des Home-Assistant-Themes)* |
| `accent_color` | Eigene, einfarbige Akzentfarbe als `#rrggbb` statt eines Presets. Überschreibt `theme`. Werte, die keine sechsstellige Hex-Farbe sind, werden ignoriert. | *(keine)* |
| `accent_gradient` | Eigener Verlauf mit zwei Stopps als `["#rrggbb", "#rrggbb"]`. Überschreibt `theme` und `accent_color`. Werte, die keine sechsstelligen Hex-Farben sind, werden ignoriert. | *(keine)* |

Jede der obigen Optionen lässt sich auch im visuellen Karten-Editor von Home Assistant einstellen; er zeigt dieselben Bezeichnungen und unter jedem Feld einen kurzen Hilfetext. Die beiden Optionen für die direkte URL stehen im Abschnitt "Erweitert / direkte URL".

### Farbthema pro Maschine

Die Order Card nutzt dieselben acht Presets und dieselbe Rangfolge wie die Shot Card:

```yaml
type: custom:glp-order-card
theme: twilight-turkish
```

```yaml
type: custom:glp-order-card
accent_color: "#7f1d1d"
```

Die Preset-Schlüssel: `amber-americano`, `ruby-ristretto`, `copper-cortado`, `twilight-turkish`, `marbled-macchiato`, `ember-espresso`, `mulberry-mocha`, `frosty-flat-white`.

Ein im App gesetztes Thema (Einstellungen → Maschinen) wird live aus dem Attribut `machines` des `*_machine_status`-Sensors gelesen und gewinnt gegen die YAML-Optionen; die Optionen sind der manuelle Override und der Fallback, wenn das App kein Thema für die Maschine hat. Innerhalb der YAML-Optionen gewinnt `accent_gradient` vor `accent_color`, das wiederum vor `theme` gewinnt.

### Was die Order Card zeigt

- Getränkemenü aus dem Tab **Bestellungen** des Apps — ein Abschnitt "Beliebt" für markierte Getränke, ein NEW-Badge auf Items, die innerhalb von `new_badge_days` hinzugekommen sind, und der Rest unter "Alle Getränke"
- Bohnen-Varianten aus der Kaffeebibliothek für Getränke, die Bohnen nutzen — nur tatsächlich vorrätige Bohnen, gruppiert in Spezialität und Normal; eine Bohne mit Geschmacksnoten, Herkunft (bei Blends die einzelnen Länder), Sorte oder Aufbereitung bekommt einen kleinen Info-Knopf, der ihre Details in einem Bottom Sheet öffnet
- Ein optionales Notizfeld und ein Bestell-Button, der mit dem gewählten Getränk und der Variante beschriftet ist
- Eine kurze Home-Assistant-Benachrichtigung und ein Vibrieren auf dem Handy, wenn die Bestellung gesendet wurde oder fehlgeschlagen ist — beides nutzt die dokumentierten Karten-Events von Home Assistant und erscheint daher dort, wo Home Assistant seine eigenen Meldungen zeigt
- Bestellstatus: wartet auf Bestätigung mit Position in der Warteschlange und geschätzter Zeit, angenommen mit Live-Countdown bis zur Fertigstellung, fertig mit Bestätigung plus dem fertigen Shot samt Kurve, wenn die Bestellung eine Shot-ID trägt, abgelehnt mit Begründung
- Statt des Menüs die Ansicht "Maschine aus" oder "Bestellungen pausiert", wenn der Barista oder die Maschine das so meldet

### So funktioniert es

1. Die Karte lädt Menü, Bestell-Einstellungen und Warteschlangen-Schätzung aus dem App (`api/orders/menu`, `api/orders/settings`, `api/orders/queue-eta`), innerhalb von Home Assistant über den REST-Proxy der Integration
2. Bei Getränken, die die Kaffeebibliothek nutzen, kommen die Bohnen-Varianten aus `api/orders/active-beans` — nur tatsächlich vorrätige Bohnen werden angeboten
3. Der Kunde wählt ein Getränk, optional eine Variante und eine Notiz, und drückt den Bestell-Button
4. Die Bestellung wird mit dem Namen des angemeldeten Home-Assistant-Benutzers als Kunde abgeschickt
5. Die Karte fragt den Status der eigenen Bestellung ab — alle 3 Sekunden, solange eine Bestellung wartet oder angenommen ist, sonst alle 10 Sekunden — und aktualisiert sich selbst
6. Nimmt der Barista die Bestellung an, zeigt die Karte den Countdown bis zur Fertigstellung; ist sie fertig, folgen Bestätigung und Shot-Zusammenfassung
7. Danach kann der Kunde eine neue Bestellung aufgeben

Der Barista nimmt Bestellungen im Tab **Bestellungen** des Apps an und schließt sie dort ab.

### Sprachen der Order Card

Erkannt aus der Sprache des angemeldeten Home-Assistant-Benutzers, mit der Browser-Locale als Fallback, solange Home Assistant noch nicht verfügbar ist. Es werden nur die ersten zwei Buchstaben des Codes gelesen, regionale Varianten wie `de-CH` und `en-GB` funktionieren also. Unterstützt: 🇩🇪 DE, 🇬🇧 EN, 🇮🇹 IT, 🇫🇷 FR, 🇪🇸 ES, 🇳🇱 NL. Jede andere Sprache fällt auf Englisch zurück.

## Optionen nach der Einrichtung

**Einstellungen → Geräte & Dienste → Gaggiuino Local Profiler → Konfigurieren**

| Option | Standard | Beschreibung |
|---|---|---|
| URL | *(eingegebene URL)* | URL des GLP-Apps |

## Entities

Alle Sensoren/Entities aktualisieren sich mit dem Poll-Intervall des jeweiligen Coordinators: der Haupt-Coordinator (`coordinator.py`) alle 60 Sekunden (fest, wie Home Assistant es für Integrationen verlangt), und der Machine-Coordinator (`machine_coordinator.py`) alle 5 Sekunden für Live-Maschinenwerte. Der Live-Coordinator (`live_coordinator.py`, treibt den `Brewing`-Sensor) wird seit v1.30.0 per SSE-Stream der App in Echtzeit gepusht (nahezu verzögerungsfrei) und fällt nur auf einen 2-Sekunden-Poll zurück, solange dieser Stream nicht verfügbar ist.

### Namen und Sprachen

Entity- und Gerätenamen folgen der Home-Assistant-Sprache: Englisch, Deutsch, Spanisch, Französisch, Italienisch und Niederländisch. Andere Sprachen zeigen die englischen Namen. Entity-IDs hängen nicht von der Sprache ab und ändern sich beim Sprachwechsel nie.

### Haupt-Entität (Home Assistant 2026.11+)

Der Sensor *Machine Status* lässt sich als Haupt-Entität des GLP-Geräts markieren: **Einstellungen → Geräte & Dienste → Gaggiuino Local Profiler → Gerät öffnen → Machine Status → Zahnrad-Symbol → oberster Schalter „Haupt-Entität des Geräts (<Gerätename>)"**. Der Sensor zeigt dann den Gerätenamen und nutzt immer den Bereich des Geräts, und beide mitgelieferten Karten finden die Maschine weiterhin. Das Gerät selbst bleibt unverändert.

### Verhältnis zu Gaggiuinos eigenen MQTT-Entities

Neuere Gaggiuino-Firmware (ab Build 7889b7d) kann eigene MQTT/Home-Assistant-Autodiscovery-Entities direkt veröffentlichen — Boiler-Temperatur/-Druck/-Flow/-Gewicht, Brüh-/Dampf-/Heißwasser-Status, ein Betriebsmodus-Select, aktives Profil, ein Tara-Button sowie Live-Sensoren während eines laufenden Shots. Diese Integration spricht nie direkt mit der Maschine — sie fragt ausschließlich die REST-API der App ab —, daher hat das Aktivieren von Firmware-MQTT keinerlei Auswirkung auf diese Integration.

Wer beides aktiviert, sieht scheinbar doppelte Entities (`Machine Live Pressure`/`Machine Live Weight`/`Machine Water Level`/`Machine Temperature`/`Machine Active Profile`/`Operation Mode`/`Tare Scale` überschneiden sich mit den nativen Firmware-Pendants) — das ist erwartet, kein Bug, und beide Sätze können nach Belieben ignoriert/deaktiviert werden. Diese Integration liefert zusätzlich Dinge, die natives Firmware-MQTT nicht bietet: persistente Shot-Historie samt Scoring, Preheat-Scheduling, ein breiteres (5-Aufgaben-) Wartungs-Tracking mit konfigurierbaren Schwellenwerten sowie (seit v1.26.0) die Steuerung von Kessel-/Display-/Waagen-/LED-Einstellungen (Number/Switch/Light) und eine Release-Channel-Auswahl.

### Sensoren

| Entity | Beschreibung | Einheit |
|---|---|---|
| Machine Status | `online` / `error` | — |
| Shot Count | Gesamtzahl der gespeicherten Shots | shots |
| Shots Today | Anzahl der heutigen Bezüge | shots |
| Last Shot Profile | Name des Extraktionsprofils | — |
| Last Shot Rating | Manuelle Sterne-Bewertung des letzten Shots (Annotation, kein automatischer Score) | ★ |
| Last Shot Date | Zeitstempel des letzten Shots | — |
| Last Shot Duration | Bezugsdauer | s |
| Last Shot Avg Pressure | Durchschnittlicher Extraktionsdruck | bar |
| Last Shot Yield | Ausbeute (Output-Gewicht) | g |
| Last Shot Brew Ratio | Yield ÷ Dose | — |
| Last Shot Dose | Einwaage (Input-Gewicht) | g |
| Last Shot Coffee | Kaffee-Annotation | — |
| Last Shot Grinder | Grinder-Annotation | — |
| Last Sync | Zeitstempel der letzten Synchronisation | — |
| Machine Hostname | Hostname des Gaggiuino-Controllers | — |
| Machine Temperature¹ | Aktuelle Kesseltemperatur | °C |
| Machine Target Temperature¹ | Ziel-Kesseltemperatur | °C |
| Preheat Elapsed | Verstrichene Aufwärmzeit (`unknown`, während die Maschine im Standby ist) | s |
| Preheat Remaining | Verbleibende Zeit bis Aufwärmbereitschaft (`unknown`, während die Maschine im Standby ist) | s |
| Preheat Ready By | Geplanter Zielzeitpunkt für Aufwärmbereitschaft (`set_ready_by`-Dienst) | — |
| Preheat Planned Switch On | Geplanter Einschaltzeitpunkt, um das Ready-By-Ziel zu erreichen | — |
| Maintenance Descaling / Backflush / Group Head / Gaskets / Water Filter | Status (`status`-Attribut) der jeweiligen Wartungsaufgabe (`ok`, `soon`, `due` oder `never`; `paused`, solange die Aufgabe in der App pausiert ist, `disabled`, wenn sie dort abgeschaltet ist), inkl. Attributen `days_since`, `shots_since`, `last_date`, `pct` | — |
| Maintenance Grinders | Wartungsstatus je konfigurierte Mühle (`grinder_maintenance_details`-Attribut); der Zustand ist der dringendste Status über alle Mühlen, pausierte und abgeschaltete Mühlen zählen nicht mit, und er zeigt `paused`, wenn alle übrigen Mühlen pausiert sind | — |
| Machine Live Pressure | Live-Druck direkt von der Maschine (Machine-Coordinator) | bar |
| Machine Water Level | Live-Wasserstand | % |
| Machine Live Weight | Live-Gewicht auf der Waage | g |
| Machine Uptime | Betriebszeit des Controllers seit letztem Neustart | s |
| Machine Active Profile | Aktuell auf der Maschine aktives Profil | — |
| Pump Flow | Live-Durchflussrate der Pumpe | mL/s |
| Weight Flow | Live-Durchflussrate an der Waage | g/s |
| Water Temperature | Live-Wassertemperatur (Kessel-Zulauf) | °C |

Bei aktiviertem Multi-Machine-Modus (App v2.0.0+) kommt pro zusätzlicher (nicht-Standard-)Maschine automatisch ein `Reachable`-Binary-Sensor auf einem eigenen Gerät hinzu — reachable/on sind aktuell die einzigen Felder, die die App-API (`machines[]`-Registry) pro Zusatzmaschine liefert.

Unter Home Assistant 2026.9 und neuer ist dieses Gerät ein untergeordnetes Gerät (Child Device) des Geräts „Gaggiuino Local Profiler", die Zusatzmaschine erscheint also unter dem Hauptgerät statt daneben. Geräte- und Entity-IDs bleiben unverändert, bestehende Zusatzmaschinen-Geräte werden direkt umgewandelt. Ein Zurückgehen auf v1.34.0 oder älter kann danach die Entities der Zusatzmaschinen nicht mehr anlegen (Home Assistant protokolliert Identifier, die mit denen des Child Devices überlappen), bis diese Geräte gelöscht werden; ein erneutes Upgrade stellt sie wieder her. Ein Zurückgehen auf v1.34.x lässt außerdem die leeren Child Devices „Shots", „Maintenance" und „Preheat" des GLP-Geräts zurück; sie können gelöscht werden. Auf älteren Home-Assistant-Versionen bleibt die Zusatzmaschine ein eigenes, mit dem Hauptgerät verknüpftes Gerät.

Wird eine Maschine in der App gelöscht, verschwinden ihr Gerät und ihre Entities beim nächsten Update aus Home Assistant — innerhalb des festen Update-Intervalls von 60 s. Eine Maschine, die die App nicht mehr aufführt, lässt sich zusätzlich von Hand auf ihrer Geräteseite löschen; das Gerät „Gaggiuino Local Profiler" und seine Geräte „Shots", „Maintenance" und „Preheat" nicht.

Das `machines`-Attribut des `Machine Status`-Sensors der Standardmaschine sowie der `Status`-Sensor jeder Zusatzmaschine (seit v1.29.0) liefern zusätzlich ein `theme`-Attribut — das für die jeweilige Maschine in den App-Einstellungen → Maschinen konfigurierte Farbthema, das die mitgelieferten Lovelace-/Order-Karten lesen, um ihren Kartenkopf passend zur Maschine einzufärben.

¹ Wird `unavailable`, sobald die Gaggiuino-Maschine selbst ausgeschaltet oder nicht erreichbar ist — nicht erst, wenn die GLP-App selbst nicht erreichbar ist. Damit lässt sich in Automatisierungen erkennen, ob die Maschine tatsächlich eingeschaltet ist. `Machine Status` bleibt verfügbar, zeigt aber `error`, wenn die Maschine nicht erreichbar ist oder der letzte Sync fehlgeschlagen ist.

### Binary Sensor

| Entity | Beschreibung | Coordinator |
|---|---|---|
| Brewing | `true` während eines aktiven Bezugs (Attribute `is_flushing`/`is_descaling` spiegeln einen gleichzeitigen Spül-/Entkalkungs-Betriebsmodus) | Live (SSE-Push, 2 s Poll-Fallback) |
| Preheat Ready | `true` sobald die Aufwärmzeit abgelaufen ist | Haupt (60 s) |
| Machine Standby | `true`, während eine GaggiMate Standby meldet (eine Gaggiuino meldet immer `false`) | Haupt (60 s) |
| Steam Switch | Physischer Dampf-Schalterzustand der Maschine | Machine (5 s) |
| Thermocouple Faulted² | `true`, wenn der Kessel-Thermofühler einen Fehler meldet (`fault_reason`-Attribut) | Machine (5 s) |
| Pressure Sensor Faulted² | `true`, wenn der Drucksensor einen Fehler meldet (`fault_reason`-Attribut) | Machine (5 s) |
| Boiler Relay² | Rohzustand des Kessel-Heizrelais | Machine (5 s) |
| Valve² | Rohzustand des Brühventils | Machine (5 s) |
| Steam Valve² | Rohzustand des Dampfventils | Machine (5 s) |
| Valve B² | Rohzustand des zweiten Ventils (bei Maschinen mit zweitem Ventil) | Machine (5 s) |
| Steam Boiler Relay² | Rohzustand des Dampfkessel-Relais | Machine (5 s) |
| Reachable *(pro Zusatzmaschine)* | Erreichbarkeit einer nicht-Standard-Maschine (Multi-Machine-Modus) | Haupt (60 s) |

² Diagnose-Entity (Kategorie `diagnostic`, separat gruppiert in der Entity-Liste des Geräts) — Low-Level-Rohzustand, hauptsächlich für die Fehlersuche relevant.

### Select

| Entity | Beschreibung |
|---|---|
| Profile | Profilauswahl. Optionsliste kommt vom Haupt-Coordinator (60 s, Profile ändern sich selten), der aktuell gewählte Wert wird vom Machine-Coordinator (5 s) gelesen, damit ein direkt an der Maschine gewechseltes Profil zügig in HA ankommt. Eine Auswahl in HA ruft `/api/machine/profile/set` an der App auf. |
| Operation Mode | `BREW_AUTO` / `FLUSH` / `DESCALE` / `STEAM` / `FLUSH_AUTO` / `HOT_WATER` / `HOME`. Eine GaggiMate bietet die Modi an, die die App für sie meldet: `STANDBY` / `BREW_AUTO` / `STEAM` / `HOT_WATER` / `GRIND`; zum Umschalten braucht sie Firmware v1.9.0 oder neuer und die eingeschaltete Maschinensteuerung in der App. `BREW_MANUAL` wird bewusst nicht angeboten — die App lehnt es über `/api/machine/opmode` im Leerlauf ab. Aktueller Wert kommt vom Machine-Coordinator (5 s, via `GET /api/machine/live`). |
| Release Channel³ | Firmware-Update-Kanal `stable` / `test` / `debug`. |

### Light

| Entity | Beschreibung |
|---|---|
| LED | Status-LED der Maschine. RGB-Farbe plus Effekt `Disco`/`None`. |

### Number³

| Entity | Beschreibung | Einheit | Bereich |
|---|---|---|---|
| Steam Set Point | Ziel-Dampftemperatur des Kessels | °C | 100–160 |
| Offset Temperature⁴ | Kalibrierungs-Offset der Kesseltemperatur | °C | -10–10 |
| Heating Power⁴ | Heizleistung des Kessels | — | 100–1500 |
| Main Divider⁴ | PID-Divider des Hauptkessels | — | 1–5 |
| Brew Divider⁴ | PID-Divider des Brühkessels | — | 1–5 |
| Startup Heat Delta | Zusätzliche Aufheizreserve beim Start | °C | 0–10 |
| LCD Brightness | Helligkeit des Touchscreens | % | 0–100 |
| LCD Sleep Timeout | Leerlaufzeit bis der Screen schläft | min | 0–120 |
| LCD Go Home Timeout | Leerlaufzeit bis zur Rückkehr zum Startbildschirm | s | 0–60 |
| LED Time-of-Flight Min/Max⁴ | Abstandssensor-Schwellenwerte für den Näherungstrigger der LED | — | 0–200 |

### Switch³

| Entity | Beschreibung |
|---|---|
| Brew Delta | Brüh-Temperatur-Delta-Kompensation des Kessels |
| Dream Steam | Dream-Steam-Kesselmodus |
| LCD Dark Mode | Dunkles Touchscreen-Theme |
| LCD Close On Brew Off | Schließt den Brüh-Bildschirm automatisch nach Bezugsende |
| Simple UI | Vereinfachte Touchscreen-Oberfläche |
| Force Predictive Scales | Erzwingt prädiktive Gewichtswerte |
| Hardware Scales Enabled | Fest verbaute (kabelgebundene) Waage |
| Bluetooth Scales Enabled | Bluetooth-Waage |

³ `entity_category: config` — in der UI unter "Konfiguration" des Geräts gruppiert, nicht standardmäßig neben den Alltagssteuerungen sichtbar.

⁴ Bei Neuinstallationen standardmäßig deaktiviert; in den Einstellungen der Entity aktivierbar. Bestehende Installationen behalten die Entity aktiviert.

### Button

| Entity | Beschreibung |
|---|---|
| Tare Scale | Fordert eine Waagen-Tarierung an |
| Save Settings | Persistiert alles, was aktuell im RAM angewendet ist, auf den Flash-Speicher. Über die Number-/Switch-/Light-Entities oben geänderte Einstellungen werden bereits über den jeweiligen REST-Aufruf automatisch persistiert — dieser Button ist speziell für Änderungen am Touchscreen/Web-UI der Maschine selbst gedacht, die GLP dauerhaft speichern soll. |
| Save Active Profile | Persistiert das aktuell aktive Profil (samt ID) auf den Flash-Speicher |

Komponenten-Testbuttons (Pumpe/Ventil/Ventil B/LED) sind bewusst nicht enthalten — sie steuern kurzzeitig echte Hardware an und sind gegen den Proxy der App noch nicht live-verifiziert (`gaggiuino-local-profiler`#600).

Alle Light-/Number-/Switch-/Button-/Select-Entities (Operation Mode, Release Channel) stammen vom `GlpSettingsCoordinator` (30 s) bzw. vom Machine-Coordinator (5 s, nur Operation Mode) und sind vorerst nur für die Standardmaschine verfügbar — gleicher Multi-Machine-Hinweis wie bei den Sensoren oben.

### Update

| Entity | Beschreibung |
|---|---|
| Update (Gaggiuino Local Profiler) | Reine Versionsanzeige für die App selbst. HAs eigene Supervisor-gestützte `update.<slug>_glp_update`-Entity ist diejenige, die App-Updates tatsächlich installiert — diese hier existiert für Installationen ohne Supervisor (reines Docker), wo es diese native Entity nicht gibt. |
| Firmware (Machine Firmware) | Zeigt, ob eine neuere Firmware-Version für die Espressomaschine selbst verfügbar ist — Vergleich der installierten Version gegen das neueste passende Release im eigenen GitHub-Projekt der Firmware. Unterstützt Installation: Auslösen startet den eigenen OTA-Update-Ablauf der Maschine. Es gibt keine Live-Fortschrittsanzeige während des OTA — `installed_version` zieht nach, sobald die Maschine ihre neue Version beim nächsten Poll meldet. Nur für Gaggiuino-Maschinen; bei GaggiMate liefert der Firmware-Endpunkt der App 501, daher hat die Entity keine Versionen und Home Assistant zeigt sie als „Unbekannt“ an. Kann die App das neueste Release aktuell nicht ermitteln (Maschine nicht erreichbar, GitHub-Rate-Limit), zeigt die Entity die installierte Version als aktuell an statt „Unbekannt“, und der zuletzt bekannte Firmware-Stand bleibt über kurze Maschinen-Ausfälle erhalten; sobald die Prüfung wieder greift, springt sie von selbst auf „Update verfügbar“. |

Der **Besuchen**-Link auf der GLP-Geräteseite öffnet das Webinterface der Espressomaschine selbst (`http://<Maschinen-Hostname>`), und das Gerät zeigt die installierte Firmware-Version der Maschine als Software-Version — beides wird gesetzt, sobald die Maschine mindestens einmal erreichbar war.

### Bild

| Entity | Beschreibung |
|---|---|
| Last shot curve | Ein Bild der Druck-, Pumpendurchfluss-, Gewichts- und Temperaturkurven des letzten Shots, gezeichnet von der GLP-App (PNG, 960 × 480, heller Hintergrund) mit der Legende in der Sprache von Home Assistant. |

Der Zustand der Entity ist die Uhrzeit des letzten Shots, ändert sich also nur, wenn sich der letzte Shot ändert. Die Integration hält das aktuelle Bild im Speicher: sonst würden Dashboards die App dieselbe Kurve immer wieder neu zeichnen lassen, und die App rendert bei jeder Anfrage und erlaubt 30 Renderings pro Minute und IP.

Die Entity braucht GLP-App 3.7.0 oder neuer. Bei einer älteren App wird die Entity beim ersten Abruf des Bildes nicht verfügbar und versucht es mit dem nächsten Shot erneut. Solange es noch keinen Shot gibt, ist sie ebenfalls nicht verfügbar.

Für ein Dashboard eignet sich eine Picture-Entity-Karte mit dieser Entity.

### Umstieg von ALERTua/hass-gaggiuino

Diese Integration deckt inzwischen die Steuerfläche ab, die die Community-Integration bietet: Profilauswahl, Operation Mode, Kessel-/Display-/Waagen-Einstellungen (Number/Switch), die Status-LED (Light), Tare/Save-Settings/Save-Profile (Button), sowie Live-Sensoren/Binary-Sensoren für Durchfluss, Wassertemperatur, Relaiszustände und Sensorfehler (seit v1.25.0). Bei einem Umstieg kann `hass-gaggiuino` entfernt werden, sobald Automatisierungen auf die entsprechenden Entities dieser Integration umgestellt sind — keine Datenmigration nötig, alles hier wird frisch von Maschine/App gelesen.

## Dienste

Neben den Entities registriert die Integration drei HA-Dienste (`gaggiuino_profiler.<name>`):

| Dienst | Beschreibung |
|---|---|
| `backup` | Exportiert ein vollständiges GLP-Backup (Shots, Annotationen, Kaffeebibliothek, Blockliste, Papierkorb) über `/api/backup` und schreibt es nach `<config>/glp_backups/`. Feuert danach `gaggiuino_profiler_backup_created` mit dem Dateipfad. Nur für Administratoren: Ein Aufruf durch andere Benutzer wird abgelehnt. |
| `maintenance_done` | Markiert eine Wartungsaufgabe (`task`: `descaling`, `backflush`, `grouphead`, `gaskets`, `waterfilter` oder `grinder_<id>`) als erledigt und setzt ihren Timer zurück. Wird von der GLP Lovelace-Karte genutzt. |
| `set_ready_by` | Plant, dass die Maschine bis zu einer Zielzeit (`target_time`) vorgeheizt und bereit ist, über `/api/preheat/ready-by`. Ohne `target_time` wird eine geplante Aufwärmung storniert. Schlägt fehl, wenn das Preheat-Switch-Entity oder der App-Token der App nicht konfiguriert ist. |

Alle drei Dienste akzeptieren optional ein `machine`-Feld (Maschinen-ID aus der Multi-Machine-Registry) — dieses wird als `?machineId=<id>`-Query-Parameter mitgeschickt. `maintenance_done` wertet ihn aus: Die Aufgabe wird auf dieser Maschine als erledigt markiert. `backup` und `set_ready_by` reichen ihn ebenfalls weiter, aber die Endpunkte `/api/backup` und `/api/preheat/ready-by` der App lesen ihn Stand App v2.0.0 noch nicht aus, daher wirken diese beiden vorerst immer auf die Standardmaschine. Ohne `machine` wirken die Dienste auf die Standardmaschine.

Schlägt ein Dienst fehl (kein geladener GLP-Eintrag, App nicht erreichbar, App lehnt die Anfrage ab oder die Backup-Datei lässt sich nicht schreiben), meldet er einen Fehler in deiner Home-Assistant-Sprache, statt still nichts zu tun.

## HA-Event: `gaggiuino_profiler_shot_completed`

Nach jedem abgeschlossenen Bezug wird dieses Event gefeuert. Es enthält alle relevanten Shotdaten:

```yaml
event_type: gaggiuino_profiler_shot_completed
data:
  shot_id: 54
  profile: "Adaptive"
  duration_s: 28.4
  yield_g: 42.1
  dose_g: 18.0
  ratio: 2.34
  avg_pressure: 8.72
  rating: 4
  coffee: "Ethiopia Yirgacheffe"
  grinder: "DF64"
```

`rating` ist die manuelle Sterne-Bewertung aus der Shot-Annotation (`null`, falls (noch) nicht gesetzt) — kein automatisch berechneter Score.

### Event-Entity: `event.gaggiuino_local_profiler_shot`

Derselbe abgeschlossene Shot steht zusätzlich als Event-Entity auf dem Kindgerät **Shots** bereit. Sie feuert den Event-Typ `shot_finished` einmal pro neuem Shot, und ihre Attribute tragen dieselben Felder wie das Bus-Event oben: `shot_id`, `profile`, `duration_s`, `yield_g`, `dose_g`, `ratio`, `avg_pressure`, `rating`, `coffee` und `grinder`. Das Bus-Event oben funktioniert unverändert weiter, bestehende Automatisierungen müssen also nicht angepasst werden; die Entity ist die bequemere Variante, wenn du die Automatisierung in der UI zusammenklickst.

Beim ersten Poll nach dem Einrichten und nach einem Neustart von Home Assistant feuert die Entity nichts für einen Shot, der bereits bekannt war.

**Benachrichtigung nach jedem Shot, über die Event-Entity:**
```yaml
automation:
  trigger:
    platform: state
    entity_id: event.gaggiuino_local_profiler_shot
  condition:
    - condition: template
      value_template: "{{ trigger.to_state.attributes.event_type == 'shot_finished' }}"
  action:
    service: notify.mobile_app
    data:
      title: "☕ Shot abgeschlossen"
      message: >
        {{ trigger.to_state.attributes.profile }} –
        {{ trigger.to_state.attributes.duration_s }}s,
        Ratio 1:{{ trigger.to_state.attributes.ratio }}
```

### Automationsbeispiele

**Benachrichtigung mit der Kurve des letzten Shots:**
```yaml
automation:
  trigger:
    platform: state
    entity_id: event.gaggiuino_local_profiler_shot
  condition:
    - condition: template
      value_template: "{{ trigger.to_state.attributes.event_type == 'shot_finished' }}"
  action:
    service: notify.mobile_app_<dein_telefon>
    data:
      title: "Shot fertig"
      message: >
        {{ trigger.to_state.attributes.profile }} –
        {{ trigger.to_state.attributes.duration_s }}s
      data:
        image: /api/image_proxy/image.gaggiuino_local_profiler_last_shot_chart
```

Die Companion-App lädt das Bild über Home Assistant, es funktioniert also auch unterwegs, solange die App Home Assistant erreicht.

**Benachrichtigung nach jedem Shot:**
```yaml
automation:
  trigger:
    platform: event
    event_type: gaggiuino_profiler_shot_completed
  action:
    service: notify.mobile_app
    data:
      title: "☕ Shot abgeschlossen"
      message: >
        {{ trigger.event.data.profile }} –
        {{ trigger.event.data.duration_s }}s,
        Ratio 1:{{ trigger.event.data.ratio }}
```

**Licht nach Bezug dimmen:**
```yaml
automation:
  trigger:
    platform: state
    entity_id: binary_sensor.gaggiuino_local_profiler_brewing
    from: "on"
    to: "off"
  action:
    service: light.turn_on
    target:
      entity_id: light.kueche
    data:
      brightness_pct: 30
```

## Assist und KI-Agenten

Die Integration stellt ihre Daten jedem KI-Konversationsagenten zur Verfügung, der Tools unterstützt, zum Beispiel OpenAI, Anthropic, Google Gemini oder ein lokales Ollama-Modell. Der Agent beantwortet dann Fragen zu deinen Espressoshots, den Wartungsaufgaben und der Maschine, in Assist oder in jedem anderen Chat, der den Agenten nutzt.

**So schaltest du es ein:** Öffne die Optionen des Konversationsagenten (Einstellungen > Geräte & Dienste > die KI-Integration > Konfigurieren-Button des Agenten, auch erreichbar über Einstellungen > Sprachassistenten > dein Assistent > der Einstellungs-Button neben dem Konversationsagenten) und setze das Häkchen bei „Gaggiuino Local Profiler (<App-Name>)“ unter „Home Assistant steuern“ (englisch „Control Home Assistant“). Die Option steht neben „Assist“. Pro GLP-App erscheint ein Eintrag, bei einer stabilen und einer DEV-App wählst du also, welche der Agent lesen darf.

| Tool | Beantwortet Fragen wie |
|---|---|
| `glp_last_shot` | „Wie war mein letzter Shot?“ — Profil, Dauer, Ausbeute, Dosis, Ratio, Druck, Score und Bewertung |
| `glp_shots_today` | „Wie viele Shots heute?“ — Anzahl heute, Gesamtzahl und Zeitpunkt des letzten Shots |
| `glp_maintenance_due` | „Ist Entkalken fällig?“ — welche Aufgaben fällig, bald fällig oder nie erledigt sind, inklusive der Mühlen |
| `glp_machine_status` | „Ist die Maschine bereit?“ — Erreichbarkeit, Vorheizstatus, Temperatur, Bezug, Wasserstand und aktives Profil |

Die Tools lesen nur Daten, die die Integration bereits hat; auf diesem Weg lässt sich nichts ändern. Dafür dienen die Dienste oder die Karten. Antworten zu Shots und Wartung beziehen sich immer auf die Standardmaschine. Das eingebaute Assist ohne KI-Agent kann diese Tools nicht nutzen.

## Diagnose

**Einstellungen → Geräte & Dienste → Gaggiuino Local Profiler → Gerät → Diagnose herunterladen**

Die Diagnosedatei enthält die aktuellen Coordinator-Daten (ohne sensible Informationen) und erleichtert das Melden von Issues.
