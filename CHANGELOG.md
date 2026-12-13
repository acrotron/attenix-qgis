# Changelog

All user-visible changes of Attenix for QGIS.

## Unreleased

## 2026.12.51.1 (14 December 2026)

The first release, in the setup of Attenix Studio 2026.12.51.1b, which builds the plugin from commit `e20cc2b` and
stamps it with the studio's version.

### Added

- Version 1 of the plugin (design: docs/design.md): menu and toolbar *Attenix*; *Open study…* adds a study's layers
  in the groups Sources, Buildings and screens, Ground and terrain, Receivers and Results, with the styles the study
  carries, and opening a study GeoPackage in another way offers it; *Calculate…* calculates the study or one of its
  variants in the background with progress and Cancel, then shows the receiver results; *Show results…* chooses a
  calculation (newest first) and an indicator; *Contours…* draws contours of grid results with `attenix contours`;
  *Check study* lists the problems of the study check in a panel, where a click zooms to the object; *About* shows the
  command-line tool found and its licence; *Settings…* sets the tool's path. English and Dutch.
