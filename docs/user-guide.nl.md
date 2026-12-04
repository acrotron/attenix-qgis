# Attenix voor QGIS: gebruikershandleiding

*English: [user guide](user-guide.md).*

Met Attenix voor QGIS open je een Attenix-onderzoek in QGIS, bereken je het met de rekenkern van Attenix, bekijk je de
resultaten en zie je de problemen uit de controle van het onderzoek. De plugin rekent nooit zelf: hij laat de
opdrachtregel `attenix` het werk doen, die met Attenix Studio wordt meegeleverd. Alles staat in het menu **Attenix**;
de meest gebruikte opdrachten staan ook op de werkbalk van Attenix.

## Installeren

- **Met Attenix Studio:** de installatie zet de plugin klaar en schakelt hem in elk QGIS-profiel in. Start QGIS en het
  menu Attenix staat er.
- **Vanuit een zip:** *Plug-ins ▸ Plug-ins beheren en installeren ▸ Installeren vanuit ZIP*, kies
  `attenix-<versie>.zip`. De plugin heeft dan de opdrachtregel van Attenix nodig: hij zoekt die via `PATH` of in de
  installatie van Attenix Studio. Installeer Attenix Studio via
  [attenix.eu/download.html](https://attenix.eu/download.html), of geef het pad op onder *Attenix ▸ Instellingen…*.

De plugin werkt met QGIS 3.40 en nieuwer, ook met QGIS 4, en volgt de taal van QGIS: Nederlands of Engels.

## Een onderzoek openen

*Attenix ▸ Onderzoek openen…* en kies het GeoPackage van het onderzoek (`.gpkg`). De lagen komen in één groep met de
naam van het onderzoek, verdeeld over **Bronnen**, **Gebouwen en schermen**, **Bodem en terrein**,
**Waarneempunten** en **Resultaten**. Elke laag krijgt de opmaak die in het onderzoek is opgeslagen, met
invoerformulieren waarvan de keuzelijsten alleen waarden bevatten die de rekenkern accepteert.

Voeg je een laag van een onderzoek op een andere manier toe (slepen, de Browser), dan biedt de plugin aan om het als
onderzoek te openen.

Een variant van een onderzoek (`<onderzoek>.variants/<naam>.gpkg`) open je op dezelfde manier; die krijgt een eigen
groep.

## Berekenen

*Attenix ▸ Berekenen…* berekent het onderzoek van de geselecteerde laag, of het enige open onderzoek. Kies het
onderzoek zelf of een van de varianten. De berekening loopt op de achtergrond: het takenoverzicht van QGIS (rechtsonder)
toont de voortgang en je kunt gewoon doorwerken. Met Annuleren stop je de berekening zoals Ctrl+C de opdrachtregel
stopt: wat al klaar was, blijft bewaard.

De berekening gebruikt het onderzoek zoals het is opgeslagen. Hebben lagen nog niet-opgeslagen wijzigingen, dan vraagt
de plugin eerst of je toch wilt berekenen.

Is de berekening klaar, dan komen de resultaten per waarneempunt in **Resultaten**, met L<sub>den</sub> (of de eerste
dosismaat van de berekening) in de kleurenschaal van de opmaak van het onderzoek, of anders in de algemene schaal van
DIN 45682. Berekeningen worden bewaard in de map met berekeningen van het onderzoek (`<onderzoek>.runs`), waar Attenix
Studio ze ook toont.

## Resultaten en contouren

*Attenix ▸ Resultaten tonen…* toont de berekeningen van het onderzoek, de nieuwste eerst, met status, begin en eind,
rekenmethoden en licentie. Kies een berekening en een dosismaat (L<sub>den</sub>, L<sub>night</sub>, L<sub>day</sub>,
…) en klik op *Tonen*.

*Attenix ▸ Contouren…* tekent contouren van de rasterresultaten van een berekening: kies de berekening, het
rekenraster, de rekenhoogte (of de hoogste van alle hoogten), de dosismaat en de contourwaarden (`end` voor de klassen
van geluidbelastingkaarten, of waarden in dB gescheiden door komma's). De contouren komen in de map van de berekening
(`contours/`) en in **Resultaten**.

## Controleren

*Attenix ▸ Onderzoek controleren* controleert het onderzoek met de regels van *Onderzoek controleren* in Attenix
Studio en zet de problemen in het paneel *Attenix: onderzoek controleren*: ernst, laag, object, attribuut en melding.
Klik op een probleem om naar het object te zoomen en het te selecteren. Met *Opnieuw controleren* controleer je het
onderzoek nog eens nadat je iets hebt verbeterd.

## Over Attenix en licentie

*Attenix ▸ Over Attenix* toont de versie van de plugin, de opdrachtregel die hij gebruikt (pad en versie) en de
licentie die de opdrachtregel meldt.

De plugin is vrije software onder de GPL-2.0-or-later. De rekenkern en de opdrachtregel van Attenix zijn aparte
programma's met een eigen licentie.

## Als iets niet werkt

- *De opdrachtregel van Attenix is niet gevonden*: installeer Attenix Studio, of geef het pad van `attenix.exe` op (in
  de installatiemap van Studio, onder `cli`) via *Attenix ▸ Instellingen…*.
- *De geïnstalleerde Attenix is te oud voor deze plugin*: de plugin heeft een versie van Attenix nodig die de
  voortgang en de controle meldt in de vormen die de plugin leest. Installeer de nieuwste Attenix Studio.
- De meldingen van de opdrachtregel staan in het paneel *Logberichten* van QGIS, tabblad *Attenix*.
