# GeoModel3D

3-D geological models from borehole logs and CPTs, in the browser.

[![Open the app](https://img.shields.io/badge/app-open-1f6fd1)](https://kilickursat.github.io/GeoModel3D/)
[![Build](https://github.com/kilickursat/GeoModel3D/actions/workflows/build.yml/badge.svg)](https://github.com/kilickursat/GeoModel3D/actions/workflows/build.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![XERJ Corpus Hub contributor](https://hub.xerj.org/contributors/kilickursat/badge.svg)](https://hub.xerj.org/contributors/kilickursat)
[![Mentioned in Awesome Mining](https://awesome.re/mentioned-badge.svg)](https://github.com/XploraHub/awesome-mining)

GeoModel3D builds a layered ground model from borehole logs and cone penetration tests and puts it on a map in the site's own coordinate system. You can cut sections through it at any angle or along a tunnel or road alignment. It runs in the browser on a computer, tablet or phone. Imported files stay in your browser. Adding private CPTs or an alignment to a mapped site turns the map off. Turning it back on requests tiles for the updated site from the selected provider.

**Watch the 38-second introduction** ([docs/promo.mp4](docs/promo.mp4)): a scanned borehole log read on the device, checked against its page, built into a model, then the whole Maasvlakte 2 site cut and coloured by effective stress. Every screen is the app itself; the data are public BRO records.

[![Play the GeoModel3D introduction video (38 s)](docs/promo-poster.jpg)](docs/promo.mp4)

![Maasvlakte 2, Rotterdam: the model from 100 boreholes and 26 CPTs, turned, cut at the section, the section moved through it, then coloured by the CPTs' soil behaviour type index](docs/demo.gif)

**Open it:** [kilickursat.github.io/GeoModel3D](https://kilickursat.github.io/GeoModel3D/). Where hosted pages or local servers are not allowed, download [geomodel3d-offline.html](https://kilickursat.github.io/GeoModel3D/geomodel3d-offline.html): one file that opens from disk.

## What it does

- Builds the model from boreholes, CPTs or both: horizons between the boreholes and a closed volume for each unit. One borehole is enough to start. If a single log contradicts the chosen stratigraphic order, the viewer and report show its measured intervals and withhold the continuous model. For multiple boreholes the summary counts intervals assigned a different unit in the model.
- Reads borehole logs from PDF reports and images on your device, logs drawn with a depth scale, set out as tables or described sample by sample, over all their sheets, scanned pages included. You check each value beside the page it was read from before it is used. Logs with recognized depth headings in feet are held for manual conversion to metres.
- Uses column headings and units to distinguish layer depths from permeability measurements, test intervals and water levels. On ruled logs with paired depth rulers, it reads the contacts printed beside the material descriptions and flags depths estimated from dividing lines. For unfamiliar layouts it can use a depth ruler or a column of increasing depths beside the descriptions. If the reader misses a log, use **Map columns** to point out a depth and a description on the page.
- Correlate repeated materials across boreholes using explicit, source-linked bed assignments in a local CSV worksheet. [Bed review and worksheet preparation](docs/guide.md#reviewing-a-bed-correlation)
- For mixed reports, choose the pages to extract. Optional local Qwen3.5 can find pages with collar locations or measured layers. In the import review, **Check columns with Qwen** uses headings, units and sample cells to identify the layer depths and material descriptions. Inspect the suggested columns beside the source page before applying them. [Reading borehole logs](docs/guide.md#reading-borehole-logs-from-pdfs)
- Registers core-box photographs to depth, assists piece and lithology logging, and calculates reviewed photo-derived RQD. Accepted intervals link back to their highlighted photographs in the model; drafts and review history travel with the workspace ([workflow](docs/guide.md#core-photographs-to-a-ground-model)). Works locally and in the standalone HTML.
- Compares registered core pieces and gaps with the current borehole log on a shared depth axis. Select an interval to highlight its exact photograph region, inspect differing unit labels, and export a source-linked interval CSV. Works locally and offline.
- Has an opt-in lab (`?labs=core-ai`) that describes a registered row or core piece with local Hugging Face SmolVLM models. It is hidden by default: no model has passed a geologist's review, and in the pilot below SmolVLM 500M gave no useful answer on eight images ([lab](docs/guide.md#local-ai-for-core-intervals)).
- Cuts sections at any direction and position, or along an alignment from LandXML, CSV, GeoJSON or DXF, or drawn on the model. Along a line it gives a table by chainage with the cover and the units at the crown and invert.
- Shows repeated materials in their logged order in the 2-D section. Choose **Colour → Logged materials** to see which material nearby boreholes indicate at the same elevation. Colours are paler where the logs disagree.
- Screens an alignment in a corridor dashboard: sampled cover, groundwater head, design-level units and distance to the logs used by the model, with explicit unknowns and a CSV.
- Proposes additional investigation locations along an alignment from sampled coverage gaps, a location-count budget and physical spacing. Export the plan without changing measured boreholes.
- Can prioritize investigation candidates by complete model disagreement at their exact coordinates, preserving spacing and recorded-collar exclusions across the selected interpretations.
- Shows groundwater, σv, u, σ′v and σ′h on sections, and interpolates laboratory and in-situ results within each unit.
- Classifies CPTs by Robertson's soil behaviour type (2009). Their layers can build the model alongside the boreholes.
- Gives active, at-rest and passive earth pressures (Rankine) down a borehole of your own case.
- Checks the model by withholding all logs at one collar and predicting its contacts from the other locations. The resulting errors are shown in metres.
- Maps contact disagreement between selected saved interpretations and shows their min–max section ranges. Held-out location checks report observed range coverage and errors; ranges are not calibrated confidence intervals.
- Separately calibrates training-only contact envelopes with split conformal prediction, recording independent training/calibration/audit groups and the finite-sample correction. Requested coverage assumes exchangeable locations and fixed interpretations; spatial geology can violate that assumption.
- Plans contact-reaching investigations under a monetary budget using expected scenario discrimination per estimated cost. Prior weights and contact-observation resolution define this finite-case calculation; it does not model measurement noise or promise geological accuracy.
- Reviews new boreholes against an earlier saved model: mapped forecast errors, signed model shifts, unit agreement, changed inputs and a revision-linked CSV.
- Keeps source text, highlighted page previews and correction history with PDF-derived values. Inspect them from the input tables or a source-backed borehole in the model; changed values require a new acceptance.
- Branches named scenarios with independent drafts and compares fixed revisions along the same section or alignment, with overlaid contacts, groundwater/stress differences and CSV output. Groundwater can follow observations, an assumed depth, or readings available as of a date.
- Keeps complete editing workspaces in the browser, with restorable project revisions and workspace JSON for transferring drafts and history.
- Exports a PDF report, sections as SVG or CSV, the project as JSON, and the model as GLB or USDZ for augmented reality.

![Sakae, Yokohama: 75 KuniJiban borehole logs modelled over GSI terrain, with the 2-D section below](docs/screenshot.png)

## Core-image AI: an open pilot

We compared two pinned local models on eight reproducibly selected real image patches from the Alzubaidi lithology dataset, including two non-core controls. Model names were hidden during assistant review against a rubric frozen before inference.

| Result on these eight images | SmolVLM 500M | Qwen3.5 0.8B |
|---|---:|---:|
| Met the minimum usefulness rule | 0/8 | 6/8 |
| Nonresponsive answers | 6/8 | 0/8 |
| Reached the 128-token limit | 2/8 | 0/8 |

Qwen made substantive visual errors on two images and 14 claims the crops could not verify. Its use for core-photo descriptions remains experimental. The PDF reader has a separate, text-only use for Qwen to help locate evidence. CPU quality runs do not measure iPhone or browser speed.

[Read all 16 answers, images, scores, source credits and reproduction steps](docs/benchmarks/0.25.0-core-ai/README.md). The study is exploratory: eight public patches, unverified borehole independence and unknown pretraining overlap. The app's default remains unchanged pending a larger expert-reviewed and real-device evaluation.

**Next milestone: desktop hardware-GPU evaluation.** The [Qwen evaluation page](https://kilickursat.github.io/GeoModel3D/core-ai-benchmark.html) uses forty fixed images, source-only review, explicit local model downloads and exportable results. Chrome on a documented desktop/laptop GPU is the preferred target; Edge is another candidate to validate per configuration. **iPhone and other mobile AI testing are optional**, while existing mobile modelling and manual core-photo workflows continue independently.

The [desktop plan and instructions](docs/benchmarks/0.27.0-desktop-ai/README.md) reference the unchanged inference protocol and visual rubric. New runs record their evaluation target and plan identity; technical summaries keep individual runs, modes and cold/warm timings separate. Earlier CPU/software-GPU results remain historical evidence. The expanded set still has no qualified-human quality score or desktop hardware-GPU performance result; the current managed test environment exposes no usable hardware adapter. A technical summary is not overall approval or geological accuracy.

## Your data

Use **Import…** or drop the files on the page:

| Data | Formats |
|---|---|
| Boreholes | CSV tables ([templates](docs/templates)), AGS4, Japanese electronic-delivery XML (KuniJiban), Dutch BRO and Flemish DOV XML, project JSON |
| Borehole logs in PDFs | PDFs, with text or scanned, and images of logs, read in the browser and reviewed before use ([how](docs/guide.md#reading-borehole-logs-from-pdfs)) |
| CPTs | GEF, BRO and DOV CPT XML, AGS4 (`SCPG`, `SCPT`), CSV |
| Terrain | ESRI ASCII grid (`.asc`), gridded `x y z` |
| Alignments | LandXML and J-LandXML, CSV, GeoJSON, DXF |

Or type your case into the **Input data** tab, or paste it from a spreadsheet. [Data formats](docs/data-formats.md) lists the columns and fields each format may have.

## Sample sites

The app opens with four real sites, each in its country's coordinate system and height datum, and three synthetic ones.

| Site | Data | Source and terms |
|---|---|---|
| Sakae, Yokohama, Japan | 75 borehole logs from road surveys | KuniJiban (MLIT, PWRI, PARI); free to reuse with the source shown |
| Antwerp, Belgium | 170 boreholes with formal stratigraphy | DOV, Flemish Government; model licence for free reuse |
| Maasvlakte 2, Rotterdam, Netherlands | 100 boreholes, 26 CPTs, 3,188 laboratory results | BRO; public domain (CC0) |
| Creswick, Victoria, Australia | 150 groundwater bores over buried river gravels | NGIS, Bureau of Meteorology; CC BY 3.0 AU |

How each site was prepared, and the full credits, are in [sites](docs/sites.md).

## How the model is built

The logs give the elevation of each contact at each borehole. The horizons are triangulated between the boreholes, kept in stratigraphic order, and closed into unit volumes. A unit missing from a log pinches out at that borehole. Erosive units cut the units below them. With a terrain grid, the ground follows the terrain and the collars keep their surveyed levels. [Methods](docs/methods.md) has the details, and [the guide](docs/guide.md) covers every part of the app.

## Run it yourself

```sh
npm ci
npm test        # unit tests
npm run build   # dist/ and dist/geomodel3d-offline.html
npm run test:ui # browser tests on the build (Playwright)
```

The build is static: `dist/` can be served from any web host, and the offline file needs none.

## Contributing

Bug reports, ideas, code and openly licensed data are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md), and please open an [issue](https://github.com/kilickursat/GeoModel3D/issues) before starting a larger change. [CHANGELOG.md](CHANGELOG.md) lists what changed in each version.

You can support the project on [Patreon](https://www.patreon.com/geotechCLI). To sponsor its development, contact Kursat Kilic at [kilic_kursat@hotmail.com](mailto:kilic_kursat@hotmail.com).

## Citing

GitHub's **Cite this repository** gives the reference from [CITATION.cff](CITATION.cff):

```bibtex
@software{kilic_geomodel3d,
  author  = {Kilic, Kursat},
  title   = {GeoModel3D: 3D geological models from borehole logs and CPTs, in the browser},
  url     = {https://github.com/kilickursat/GeoModel3D},
  version = {0.33.0},
  year    = {2026},
  license = {Apache-2.0}
}
```

## XERJ Corpus Hub

GeoModel3D's source code is in the [XERJ Corpus Hub](https://hub.xerj.org/corpus/kilickursat--geomodel3d), a shared library that AI agents search on their own machine. Their answers name the repository, the commit, and the file and line they come from.

## License

Apache-2.0: see [LICENSE](LICENSE). The data of the sample sites keep their own terms, listed in [sites](docs/sites.md#data-sources). The real-core benchmark images and manifests retain separate CC BY-SA 4.0 notices and attribution for the [eight-image pilot](docs/benchmarks/0.25.0-core-ai/NOTICE.md) and [forty-image device study](docs/benchmarks/0.26.0-core-ai/NOTICE.md). PDFs are read with [PDF.js](https://mozilla.github.io/pdf.js/) (Apache-2.0); the fonts and image decoders served with it keep their own licences, which are served beside them. Scanned pages are read with [PP-OCRv6 small](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_det_onnx) by PaddlePaddle (Apache-2.0) and [ONNX Runtime Web](https://onnxruntime.ai/) (MIT).
