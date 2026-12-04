# Attenix for QGIS: user guide

*Nederlands: [gebruikershandleiding](user-guide.nl.md).*

Attenix for QGIS opens an Attenix study in QGIS, calculates it with the Attenix engine, shows its results and lists
the problems of the study check. The plugin never calculates itself: it runs the `attenix` command-line tool that
comes with Attenix Studio. Everything it does is under the menu **Attenix**, and the most used commands are on the
Attenix toolbar.

## Installing

- **With Attenix Studio:** the setup installs the plugin and switches it on in every QGIS profile. Start QGIS and the
  menu Attenix is there.
- **From a zip:** *Plugins ▸ Manage and Install Plugins ▸ Install from ZIP*, choose `attenix-<version>.zip`. The plugin
  then needs the Attenix command-line tool: it finds it on `PATH` or in Attenix Studio's installation. Install Attenix
  Studio from [attenix.eu/download.html](https://attenix.eu/download.html), or give the tool's path under
  *Attenix ▸ Settings…*.

The plugin works with QGIS 3.40 and later, including QGIS 4. It follows the language of QGIS: Dutch or English.

## Opening a study

*Attenix ▸ Open study…* and choose the study's GeoPackage (`.gpkg`). Its layers are added in one group, named after
the study, with the groups **Sources**, **Buildings and screens**, **Ground and terrain**, **Receivers** and
**Results**. Each layer has the style the study carries (the styles Attenix writes into the GeoPackage), with edit
forms whose value lists keep the values the engine accepts.

When you add a layer of a study GeoPackage in another way (drag and drop, the Browser), the plugin offers to open it
as a study instead.

A variant of a study (`<study>.variants/<name>.gpkg`) opens the same way, in a group of its own.

## Calculating

*Attenix ▸ Calculate…* calculates the study of the selected layer, or the only open study. Choose the study itself or
one of its variants. The calculation runs in the background: QGIS's task manager (bottom right) shows its progress,
and you keep working. Cancel stops it the way Ctrl+C stops the command-line tool: what was finished is kept.

The calculation uses the study as it is saved. When layers have edits that are not saved, the plugin asks first.

When the calculation is finished, its receiver results are added to **Results**, showing L<sub>den</sub> (or the first
indicator the run has) in the colour scale of the study's style, or otherwise the general scale of DIN 45682.
Calculations are kept in the study's runs folder (`<study>.runs`), where Attenix Studio shows them too.

## Results and contours

*Attenix ▸ Show results…* lists the calculations of the study, newest first, with their state, start and end, methods
and licence. Choose a calculation and an indicator (L<sub>den</sub>, L<sub>night</sub>, L<sub>day</sub>, …) and
*Show*.

*Attenix ▸ Contours…* draws contours of a calculation's grid results: choose the calculation, the calculation grid,
the height (or the highest of all heights), the indicator and the contour levels (`end` for the classes of strategic
noise maps, or levels in dB separated by commas). The contours are written into the calculation's folder
(`contours/`) and added to **Results**.

## Checking

*Attenix ▸ Check study* checks the study with the rules of Attenix Studio's *Check study* and lists the problems in the
panel *Attenix: study check*: severity, layer, object, attribute and message. Click a problem to zoom to its object and
select it. *Check again* checks the study once more after you fixed something.

## About and licence

*Attenix ▸ About Attenix* shows the plugin's version, the command-line tool it uses (its path and version) and the
licence the tool reports.

The plugin is free software under the GPL-2.0-or-later. The Attenix engine and command-line tool are separate programs
under their own licence.

## When something does not work

- *The Attenix command-line tool was not found*: install Attenix Studio, or give the path of `attenix.exe` (in
  Studio's installation folder under `cli`) under *Attenix ▸ Settings…*.
- *The installed Attenix is too old for this plugin*: the plugin needs a version of Attenix that reports its progress
  and its check in the formats the plugin reads. Install the newest Attenix Studio.
- The messages of the command-line tool are in QGIS's *Log Messages* panel, tab *Attenix*.
