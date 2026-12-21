# beeBook

**Georeferenced field notebook in QGIS** – part of [BeeGis](https://beegis.it), a free suite of QGIS plugins for geological field mapping.

beeBook creates a point layer in which every point is linked to an A4 dotted-paper page: text, JPEG/PNG images and freehand drawing (SVG export, 24 colours, line width and transparency). Each page is saved as a PDF, and all pages can be collected into a single PDF with title, author, index and page numbers.

## Requirements
- QGIS 3.40 or later (tested on QGIS 3.40 and 3.44 LTR)
- Windows, macOS or Linux; a tablet PC with GPS is recommended in the field

## Installation
1. Download `beeBook-1.5.0.zip` from the [Releases](https://github.com/Beegis/beeBook/releases) page (or from [beegis.it](https://beegis.it)).
2. In QGIS: *Plugins > Manage and Install Plugins > Install from ZIP*, choose the file and press *Install Plugin*.
3. Save the QGIS project (.qgz) before using the plugin: the data are written in folders next to the project file.

More details are in [`beeBook/README.md`](beeBook/README.md) where available.

## The BeeGis plugins
[beeRock](https://github.com/Beegis/beeRock) · [beeDip](https://github.com/Beegis/beeDip) · [beePic](https://github.com/Beegis/beePic) · [beeBook](https://github.com/Beegis/beeBook) · [beeHand](https://github.com/Beegis/beeHand)

## How to cite
If you use beeBook in your work, please cite the software archive on Zenodo (see the DOI badge, added with the first release) and the BeeGis article (in preparation). Citation details are in [`CITATION.cff`](CITATION.cff); on GitHub use *Cite this repository*.

## Bug reports and ideas
Please open an [issue](https://github.com/Beegis/beeBook/issues) or write to info@beegis.it.

## Licence
beeBook is free software released under the GNU General Public License v3.0 or later (see [LICENSE](LICENSE)).

Conceived, developed and tested by Mauro De Donatis (Department of Pure and Applied Sciences (DiSPeA), University of Urbino Carlo Bo, Italy).
