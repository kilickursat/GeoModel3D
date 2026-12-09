# Using GeoModel3D

The parts of the app beyond turning a model and cutting sections: your own data, borehole logs read from PDFs, stresses and properties, earth pressures, sections along a line, CPTs, the check of the model, AR and phones. How the model itself is built is in [methods](methods.md); file formats are in [data formats](data-formats.md).

## Entering your own data

The **Input data** tab, next to **3-D model** at the top of the page, is where you enter your own case and model it. Open it there, with **Enter your own data…** in the site list, or directly at [kilickursat.github.io/GeoModel3D/#input](https://kilickursat.github.io/GeoModel3D/#input).

**Start** offers:
- **New case:** empty tables to fill in;
- **Worked example:** four boreholes with water levels, SPT, laboratory tests and unit parameters, to see the format and change it;
- **Edit the site shown:** the tables of the model on screen, to change or add to;
- **Import files…:** CSV, AGS4, borehole XML or project JSON, opened here for review before building;
- **Read logs from PDFs…:** borehole logs in PDF reports, scanned or not, or in images, checked beside the page before use ([Reading borehole logs from PDFs](#reading-borehole-logs-from-pdfs));
- **Continue the saved case:** the last workspace, with its complete base project, unfinished tables and revisions, if this browser kept it.

Then fill in the steps:

| Step | Holds |
|---|---|
| Project | Name, description, data source, coordinate system (EPSG code, name or PROJ definition; empty or any other name for a local grid), assumed groundwater depth, model base, model extent beyond the boreholes |
| Boreholes | Borehole, easting and northing *or* latitude and longitude, ground level, final depth |
| Logs | Borehole, from, to, unit, description. **Fill units from descriptions** applies the project's unit rules, or the grouping by principal soil |
| Water levels | Borehole, depth to water, date |
| SPT | Borehole, depth, blows, penetration |
| Tests | Borehole, depth, to, property, value: any laboratory or in-situ result |
| Units | Unit, name, colour, erosive, γ, γsat, c′, φ′, su, E, k, K0, source, in stratigraphic order (▲ ▼ to reorder) |
| Correlation review | Agreement between logged intervals and the modelled beds at their collars, with the option to assign an interpreted bed or record a reason for a difference |
| Scenarios | Independent named interpretations, their unfinished drafts, and fixed-revision comparisons |
| Revisions | Complete projects recorded when opened or built; restore an earlier project while retaining later revisions |

While you type, the preview shows:
- **the boreholes in plan**, with the outline of the model; click a borehole to show it;
- **the log of one borehole** as the model has it, with the vertical total stress σv, the pore pressure u, the vertical effective stress σ′v and, where K0 is given, the horizontal effective stress σ′h down it. Hover for the values at any depth; **Values at the contacts** lists them at the top and base of each unit. **Earth pressure: Drained** or **Undrained** shows instead the active, at-rest and passive earth pressures on a wall down it (see [Earth pressures](#earth-pressures));
- **the checks** of the importer and the model: rows that cannot be used, values outside plausible ranges, units out of order.

**Build model** turns the tables into the model through the same importer as CSV files, and shows it in 3-D, where sections can be coloured by stresses or measured properties and a PDF report can be printed.

Good to know:
- **One borehole is enough.** A single borehole needs neither a position nor a ground level (0, 0 and 0 m are used, and said so). One or two boreholes, or boreholes in a line, are modelled over an extent around them; set **Model extent beyond the boreholes** to choose it, or to extend any model beyond its outermost boreholes.
- **Unit weights** give the stresses: γ above the water table and γsat below it. A unit without them takes the mean measured unit weight, or else 18 and 20 kN/m³, which the preview and the report say. **K0** gives σ′h, and **c′, φ′ and su** the earth pressures. E and k are design parameters, kept with the model and listed in the report.
- **Pasting:** cells copied from a spreadsheet paste into any table, starting at the cell pasted into, and add rows as needed. Large tables are shown one borehole at a time.
- **Nothing is uploaded.** The input workspace is saved in this browser, including terrain, CPTs, alignments, rules and parameters from its base project. The status under the editor says when a save has completed, or explains if browser storage is unavailable. Starting another case replaces the browser save.
- **Save workspace** downloads the unfinished tables, complete base project and revision history. Import that file on its own to continue editing, including on another computer. Source evidence, highlighted page previews and correction history are included where available; original PDF/image files are not embedded. **Save case (JSON)** and **Export → Project (JSON)** keep only the current project; **Download table (CSV)** saves one table.
- **Revisions:** opening a project records its baseline. **Build model** records a new revision when its project differs from the selected revision. Under **Revisions**, restore a project, then build it to show it in 3-D. Building changes after a restore creates a revision based on that earlier project; later revisions stay available. Unfinished edits are kept in the workspace draft but are not themselves build revisions. Each revision is a complete project, but boreholes, CPTs, alignments, terrain, evidence and core-photo registrations that did not change are stored once and shared between revisions, so a long history grows with what you changed, not with the number of builds.

### Reviewing a bed correlation

Open **Input data → Correlation review** to check the current draft against the boreholes and contributing CPTs. The totals give the length of log with a matching unit, a different unit, or no model coverage. Select a collar and a logged interval to see each difference, its depth range and thickness. **View source evidence** opens the report extract when available.

If the same material occurs in distinct beds, select **Assign an interpreted bed**, enter a new bed ID and choose its position in the unit order. For example, a sand bed below a clay layer can have a different ID from the sand above it. The new bed inherits the source unit's properties. To correlate it across boreholes, choose **All logged intervals**, select the corresponding interval at the next hole, and choose the existing bed ID. The original material, description, depths and linked evidence remain available after the assignment.

**Review several intervals in a worksheet.** Use a saved case JSON to generate a CSV on your computer. From a checkout of this release with dependencies installed, run the following command. The CSV includes one row per borehole interval, its original material, the current interpreted bed and the available source identifier. It leaves all engineering decisions blank.

```sh
npm run --silent bed-review-template -- site.geomodel3d.json > site-bed-review.csv
```

Fill `reviewed_bed`, `bed_rank` and `review_reason` together for each interval you have interpreted. Give two occurrences the same bed ID only when you have evidence for that correlation. `bed_rank` is the bed's 1-based position in the resulting project Units table, including unused definitions. For example, in a project ordered `Sand, Clay`, a new `Lower sand` can take rank 3 while retaining `Sand` as its original material. Other beds keep their relative order. To defer an interval, leave its three decision fields blank. Keep the source columns intact. A PDF hash lets a review identify the same original through a fresh import. An evidence ID alone ties it to the saved case that supplied it.

Open the source case or its active draft, then import the completed worksheet as a single CSV using the usual file picker. Review the resulting intervals and choose **Build model** in the input workspace. A conflicting rank, stale source or ambiguous interval stops the whole worksheet. An identical replay keeps the existing decisions. Save the case or workspace to retain the interpretations. When testing a withheld borehole, prepare the worksheet and freeze the unit order on the training logs alone.

If a difference represents a deliberate engineering interpretation, enter a **Reason for acceptance** and select **Accept interval differences**. The review records the reason for the modelled subranges shown. Changing their geometry or the source interval requires another review. A gap in model coverage remains open. **Save case (JSON)** preserves decisions for this project, and **Save workspace** preserves them with their scenarios and revisions.

## Scenarios and comparisons

Under **Input data → Scenarios**, give a case a name and choose **Create scenario**. **Current draft** copies unfinished entries exactly; selecting a revision starts from that complete saved project. The previous scenario keeps its draft, including invalid values that still need editing. The active scenario is named under the editor.

Use **Active scenario** to switch and **Rename scenario** to change its name. **Build model** records a revision only in that scenario. Restoring a revision moves the selected scenario back to it; building further changes creates a new branch without changing other scenarios or removing later revisions. The model title names the scenario it was built from. **Save workspace** retains every scenario, including unfinished values and source evidence; project JSON contains only one project. Workspace formats 1 and 2 open as a Baseline scenario in format 3.

**Compare saved revisions** pins two revisions. Unbuilt edits are excluded. The comparison dialog offers:

- a straight section fixed in the before revision's coordinate system, or one alignment from that revision used unchanged for both models;
- sample spacing and an optional readout elevation;
- one shared plot with before/after contacts, a contact-difference table, and introduced or removed units;
- ground and water elevation differences, and available unit/stress values at the chosen level;
- a CSV carrying both revision IDs, dates, engine versions and path settings.

Differences are **after minus before**. Contacts are matched by unit ID, so changing the order of units never pairs unrelated layers. Areas outside either model, absent contacts and unknown water remain unavailable. The models must share a compatible coordinate system; elevations are used as supplied, so use a common height datum. Sampling is limited to 2,001 locations, with gaps kept visible. This comparison does not estimate volume changes or statistical uncertainty.

Choose **Run comparison** after changing settings; earlier results and their CSV are invalidated. **Cancel** or closing the dialog stops its worker. The comparison runs locally and also works in the standalone HTML without downloading another script.

### Model disagreement and held-out checks

Build and save at least two project revisions, then choose **Input data → Scenarios → Model disagreement**. Select a reference and one to five other interpretations. The reference supplies the observed boreholes for validation and the geometry of the section or alignment. Unbuilt edits are excluded. Choose a geological contact by stable unit ID; names and array positions do not pair contacts.

**Run analysis** rebuilds the selected inputs and samples their contact elevations at the same map coordinates and along one fixed reference path. The map shows sampled **maximum − minimum** contact elevation; the section shows the min–max envelope and reference contact. A range requires a finite contact from every selected interpretation at that location. Missing coverage or a unit absent from any interpretation remains unavailable. Use common horizontal and height datums. Map grids are limited to 25 × 25 points and paths to 501 samples, retaining model gaps and important path boundaries. Intermediate extrema can be missed.

These are conditional ranges from the chosen interpretations, not calibrated probabilities or confidence intervals. Zero spread means those cases agree; they may all be wrong. They do not describe all plausible geological alternatives unless the selected cases themselves represent them.

Validation checks the chosen contact at reference borehole locations. Each fold removes the held-out borehole and all equivalent IDs/co-located borehole and CPT records from **every** interpretation before rebuilding the range. **Treat logs within (m) as one location** (5 m by default) also removes every borehole and CPT within that plan distance, so a CPT pushed beside a held-out borehole cannot give its contact away; such links chain from log to log. Set it to 0 to remove only records at the same position. Linked moved collars and records there are removed together. Groundwater-dependent automatic CPT interpretations and terrain collar corrections are recomputed from the remaining inputs. Unit definitions, rules and the external terrain grid remain fixed assumptions; the check is conditional on them. Prediction sampling uses a probe node, as in the existing leave-one-out validation method; no artificial model extent is added to reach the held-out location.

Only directly observed contact tops are eligible. Partial starts, unlogged gaps, repeated/out-of-order ambiguous units and missing training predictions are excluded explicitly. The default 12-location holdout limit can be raised to 24. A deterministic spatial subset is chosen before contact eligibility is checked; rare contacts may therefore have no scored checks. Selected, omitted, eligible, scored and unavailable counts remain visible. The table separates checks inside all training observation hulls from checks extrapolated in at least one interpretation; a model's margin does not count as observation support.

**Observed envelope coverage** is the number of scored logged contacts inside the rebuilt fold range divided by the number scored. Reference error is the held-out reference prediction minus the logged elevation; MAE, RMSE and bias use scored checks. This reports actual performance on these checks, not a fitted coverage guarantee. Fold ranges differ from the full-data map because their observations were removed. Diamonds on the map identify held-out reference errors separately from scenario-spread squares.

CSV and analysis JSON exports retain source revision identities, saved engine versions, the current calculation engine, path settings, counts and exclusions. Historical saved versions are not rewritten. Changing settings invalidates results and exports; cancel or close stops the worker. The analysis stays on the device and works in the standalone file.

With a reference alignment selected, **Plan from disagreement** opens the planner on the same pinned reference project and contact. Its disagreement priority rebuilds every selected interpretation and evaluates complete ranges at each exact candidate coordinate. Wider ranges rank first, with horizontal gaps breaking ties. Missing ranges are excluded from that mode; complete zero-width ranges remain valid. Physical spacing excludes recorded collars from all selected interpretations. The plan exports case IDs and range values without copying source projects into its output. Disagreement priority is a transparent planning criterion, not a prediction of information gain or drilling success.

### Calibrated contact intervals

In **Model disagreement**, enable **Calibrate contact intervals** before running analysis. Choose a target marginal coverage (80%, 90% or 95%) and a split seed. The split assigns whole physical observation groups to training (50%), calibration (30%) and an independent audit (the remainder); logs within the grouping distance above form one group. Integer counts are rounded down for training and calibration. Linked boreholes and CPTs are removed together across every selected interpretation, including moved collars. One unambiguous observed reference top represents each group.

The added map and section use **training-only models**. They are separate from the full-data disagreement map and the existing leave-one-location-out diagnostic. Calibration observations determine a nonnegative envelope expansion; audit observations determine neither the fitted models nor that expansion. The results show the corrected order-statistic rank, finite score count, expansion, record removals and audit counts. Missing calibration predictions retain unbounded scores. Too few calibration observations, or an unbounded selected score, leave the finite interval unavailable. A 90% target needs at least nine finite calibration scores; a 95% target needs at least nineteen.

Audit coverage counts demonstrated coverage against all audit groups, with unavailable intervals visible. Coverage among finite audit intervals is shown separately. Interior and extrapolated checks are descriptive strata. **Download calibration CSV** and **Download analysis JSON** preserve the groups, seed, settings, scores and interval samples; existing disagreement/validation exports retain their original meanings. The first calibration CSV record has `record_type=metadata` and stores the complete partition and method notes once. Following records contain calibration/audit observations and map/path samples, with their numeric settings.

The conformal coverage statement assumes exchangeable physical groups and fixed interpretation assumptions. It is marginal coverage for a future eligible observed contact, not a per-location, simultaneous-map or site reliability guarantee. Spatially dependent and preferentially sampled geology may violate exchangeability. Fixed unit definitions, interpretation choices and terrain can embed prior knowledge of the site. Choose the split and assumptions before inspecting audit results; searching seeds for a good audit score does not provide an untouched audit.

### New-data impact review

Choose the same **Before** and **After** saved revisions under **Scenarios**, then **Review new data**. Choose the earlier interpretation as Before. **Run impact review** lists added, removed, modified and unchanged borehole/CPT IDs. It compares new borehole IDs in After with the model built entirely from Before. Changing an existing borehole ID is reported as a removal and an addition; the app cannot establish their physical identity. Added IDs at a collar already used by the earlier model are flagged and excluded from forecast scoring.

The collar map and ranked borehole table highlight the largest available contact forecast errors. Select a borehole to inspect its actual logged contacts, the before model's predicted elevations and the updated model's elevations at the same coordinates. **Prediction error = before prediction − newly logged elevation**; **model shift = after − before**. These signs answer different questions. An error of +2 m means the earlier model put the contact 2 m above the newly logged contact.

Unit agreement reports matching metres over the logged depth covered by the earlier model, alongside total logged metres. Missing coverage is excluded from the compared length. Contacts are paired by stable unit ID. Gaps, partial starts and inferred contacts are not counted as observed boundaries. Outside the earlier model's footprint, predictions remain unavailable; its extent is not enlarged for the review. Coverage within an explicitly extended footprint may itself be inferred. Added CPTs appear in the change register; this review checks new borehole logs only.

Changes to existing logs, units, rules, terrain, groundwater, extent or other assumptions are listed separately. A before/after shift includes all those changes; it does not isolate the effect of adding a particular borehole. This is a check against newly supplied logs, not a confidence interval or proof of accuracy. The two revisions need a common coordinate system and height datum, as for section comparisons.

**Download impact CSV** includes contact values, availability, error/shift signs and the pinned revision IDs, dates and engine versions. **Compare along section** opens the existing comparison for the same pair, to inspect changes between collars. Cancel or close the review to stop its worker. Drafts and saved revisions are not changed.

### Groundwater policies

Under **Project → Groundwater scenario**:

- **Observed levels** uses the shallowest reading per borehole. The fallback groundwater depth applies only when no borehole records water, preserving existing projects' behavior.
- **Assumed depth override** replaces observed water with a depth below local ground for this scenario. Negative depth represents water above ground.
- **Observations as of a date** selects the most recent eligible reading for each borehole through the end of that UTC day. Future observations are excluded. **Use undated readings** explicitly permits a fallback where that borehole has no eligible dated reading; the legacy fallback depth is not used.

These choices select or assume water levels; they do not simulate groundwater flow. Original observations and their evidence are unchanged. An as-of case with no eligible groundwater leaves water-dependent comparison and preview results unavailable. Automatic CPT classification needs eligible groundwater for such a case and blocks a build when it cannot be determined. Existing reviewed or legacy CPT layer interpretations remain fixed and are identified as such; new automatic classifications refresh when their groundwater/rules change.

## Core photographs to a ground model

Open a case in **Input data**, then choose **Core photos** under **Boreholes** or **Logs**. Add the borehole collar and geological units first. Manual photo registration and review work on the device, including in the standalone HTML, without the PDF reader or an image model. The optional local AI experiment described below downloads its models only when requested.

1. Choose a PNG, JPEG or WebP core-box photograph, the borehole and the full drilled run depths in metres. Keep the original photograph separately. The workspace stores a bounded PNG and the original file metadata/hash where available, not the original file bytes.
2. Register a straight, continuous recovered row or segment: its rectangle in the photograph, start/end depths and direction. Depth increases left-to-right or right-to-left as selected. Check the known lengths against the centerline scale. Use separate segments around missing core or spacers; do not stretch the recovered core to fill the drill run. Perspective distortion, oblique pieces and loose fragments require better photography or independent measurements before registration.
3. Add piece boundaries by depth or photo position. Review each piece's unit, description, soundness and the break after it. Mechanical breaks may be joined only where the pieces physically fit and depths are contiguous. Use **No break · logging boundary** for a lithology change inside intact core; it does not shorten the qualifying intact length. The app does not identify lithology, soundness or fracture type automatically.
4. Check the registration and missing-core accounting, enter the reviewer and accept the run. Unresolved assessments prevent acceptance. If a log already overlaps the run, explicitly choose replacement; existing intervals outside the run are retained. The accepted run writes photo-linked intervals to the current scenario. **Build model** records a revision and displays them in 3-D.

Recovery uses the registered recovered length divided by the full run length. Reviewed RQD uses sound centerline lengths of at least **100 mm**, rejoining explicitly identified mechanical breaks, divided by the full run length. Missing core and unsound pieces do not contribute to RQD. These are photo-derived assessments, stored separately from laboratory and in-situ tests. A zero is a reviewed result; a pending result means some evidence or review is missing.

**Save draft** retains incomplete annotations. Browser storage, **Save workspace** and project JSON retain the registered photographs. Scenario copies and saved revisions retain their own annotations; workspace files share identical image bytes. In the Site panel, **Core photos** opens a read-only run, and **Source evidence** or a short click on a source-backed borehole opens highlighted piece evidence. Later log edits can differ from the accepted photo annotation; compare the current value against its saved evidence.

Only registered recovered intervals are observations; the 3-D model interpolates through unlogged gaps. The model currently assumes vertical holes and units ordered from youngest to oldest, and can extend the deepest unit below the logged depth. A photograph does not supply a surveyed 3-D trajectory or establish properties such as UCS, stiffness, permeability or shear strength. Predictions of those properties require a separately validated model and paired site data.

### Inspect a core run by depth

In **Core photos**, select a registered run and choose **Show depth log** below the photograph. The two tracks align the saved photo annotations and current borehole log on one increasing depth axis. The photo track identifies its draft or accepted state; later log edits can differ from accepted annotations without rewriting their source evidence.

Select a comparison interval to highlight its exact region in the source photograph and its original piece form. Right-to-left rows retain their registered direction. A current-log boundary inside a piece divides the displayed comparison only; it does not create a fracture, edit the piece or change RQD. Use the interval selector for thin intervals and the depth-window controls to inspect dense runs. The complete run remains in the CSV export even when the chart shows a smaller window.

Gaps remain **unrepresented depth** until the run's missing-core review confirms them. Registered rows without piece annotations are distinct from those gaps. Unit comparisons use exact project unit IDs: matching or differing labels are not geological accuracy assessments. Missing units, missing log coverage and overlapping current-log intervals remain unassessed. No rock type or engineering property is inferred from this view.

Download the interval CSV to retain depths, source/run/row/piece identifiers, photograph bounds, registration/review state and current-log comparison. It contains metadata and annotations rather than image bytes. Opening the view, selecting intervals and exporting do not save or change the project. The view also works in the model's read-only **Core photos** entry and in the standalone HTML.

## Local AI for core intervals

This is an opt-in experiment (a "lab"), hidden by default: open the app with `?labs=core-ai` in the address, for example `https://kilickursat.github.io/GeoModel3D/?labs=core-ai`, to show its buttons. No general vision-language model has yet passed a review by a geologist on core photographs, and in the [real-core pilot](benchmarks/0.25.0-core-ai/README.md) SmolVLM 500M gave no useful answer on any of eight public images. Manual core-photo logging, recovery and RQD do not depend on it.

In **Core photos**, select a registered recovered row and choose **Describe this interval · local AI** for the whole row. For a closer view, choose **Describe piece · local AI** on an existing piece card. Both actions are also available when inspecting a saved run from the Site panel. A piece crop follows its registered start/end depths and the row's left-to-right or right-to-left direction; it does not change the piece boundaries or the log. The selected depths and the enclosing row's depths are shown in the AI dialog. The AI does not measure or verify depths, and the image stays in this browser.

The preview is the exact 512 × 512 pixel image sent to the model. The selected crop's longer dimension fills the square while keeping its shape; the remaining area is gray padding, not photographed material. Small crops are enlarged with interpolation. The original crop dimensions and the enlarged dimensions remain visible: enlargement makes the existing pixels bigger but adds no observed detail. The selection stays fixed for that dialog and its results. To examine another piece, export any results you want to keep, close the dialog and select the other piece.

Choose **Describe visible material** or **List visible features and image limitations**, then SmolVLM 256M or 500M. **Download & run** downloads the selected model from Hugging Face and generates locally through WebGPU. **Download & compare both** runs them sequentially on the same crop and task, releasing the first model before loading the second. These are substantial downloads; the displayed weight estimates exclude additional runtime and tokenizer files. Model caches can be evicted by the browser, and a cached model alone does not make the hosted page available offline.

Read each result against the crop and record whether it is useful and whether it invents details. Export the benchmark report before closing: outputs and assessments are temporary and are not part of workspace JSON. Benchmark format **version 2** records whether the selection is a row or a piece, its identifiers and depth limits, the enclosing row's depth limits, and the actual source-pixel crop, scale and padding. It also contains model revisions, task, generated text and timing, but no photograph. Keep the original source separately when sharing or repeating an assessment.

These general-purpose VLMs have not been validated on geological core. Colour and texture descriptions can be wrong; rock type, soundness, fracture origin and engineering properties need independent review. Suggestions never populate log intervals, recovery/RQD or laboratory tests. Stop a run or unload the model to free its worker and GPU resources.

AI is unavailable in the portable standalone HTML and in browsers without a working WebGPU adapter. Device memory and operator support can still prevent a model from loading. iPhone Chromium emulation checks layout only; it does not establish iPhone Safari inference performance.

### Evaluate Qwen on your device

The hosted AI dialog links to a [separate device-evaluation page](https://kilickursat.github.io/GeoModel3D/core-ai-benchmark.html). It uses forty fixed public image patches and does not read or change your project. The primary milestone is a documented desktop/laptop hardware GPU in Chrome; Edge is another candidate to validate per configuration. iPhone and other mobile AI testing are optional. Qwen remains outside the normal model selector while expert and hardware evidence are incomplete.

For a desktop run, enable Chrome's graphics/hardware acceleration and restart Chrome if that setting changed. Inspect `chrome://gpu`, then choose **Desktop/laptop Chrome or Edge (primary)** under **Evaluation target** and fill **Machine / OS / GPU / browser** with the configuration and power/load conditions. The label is self-reported; it does not verify a physical desktop. A software or unknown adapter does not establish hardware performance. New runs record their chosen target and desktop plan ID/hash; legacy runs remain unassigned.

Use **Review source images** and **Download blank review sheet** to prepare and freeze image-only observations with a qualified reviewer before reading model answers. Start with **One case**, **case-01** and **Compatibility check · 32 tokens**; export that attempt and resolve execution failures before proceeding. Then start a separate **All forty cases** run in **Description evaluation · 128 tokens** for later human assessment. Compatibility checks test execution only, and a one-case or first-five quality run remains partial. Model weights require about 1,001 MiB on first use, plus other files and working memory, and download only after the explicit acknowledgement and Run action.

Keep the page visible. Stopping or hiding it unloads the worker; the current and unstarted cases remain recorded. Results are saved to a dedicated local recovery record when storage permits. Reloading restores them without resuming inference. Export JSON for a durable copy before leaving, and retain failed or capped runs. **Forget saved benchmark results** removes only this history; **Clear benchmark downloads** removes only its model cache.

If a run fails, export its report before trying again. New attempts retain the last observed stage, file and progress, plus a separate failure detail when the failing operation is known. A last observed file is not necessarily the file that failed. After an unexpected reload, a saved checkpoint shows how far the page had observed the run; recovery time does not establish when or why it stopped. “Load failed” alone does not prove low memory or an unsupported model. Keep the screen awake and record whether you switched apps, refreshed the page or saw Safari reload itself, along with the network connection used.

Read the technical summary per run. Warm samples require a retained model session (`modelReused=true`), not merely cached downloads. Each warm p95 needs at least thirty valid samples and uses nearest rank; first-token time excludes loading/preprocessing, while full-case time uses the case's recorded `elapsedMs`. Missing measurements remain missing. Do not pool devices, runs, modes or hardware/software backends. GPU/process memory, human quality and source independence cannot be inferred by the page.

Choose **Other devices (exploratory)** for optional mobile or other-device tests. Record the actual device/browser details and retain their outcomes separately; they do not block or establish the desktop milestone. Follow the [desktop plan and review instructions](benchmarks/0.27.0-desktop-ai/README.md), which reference the unchanged earlier inference protocol and rubric. Successful execution alone is not a geological quality score.

## Reading borehole logs from PDFs

The borehole logs in a PDF report, or in an image of a log, can become the boreholes of your case. GeoModel3D reads them in the browser and shows each value beside the page it was read from, and you check them before they are used. Drop the PDF or image (PNG, JPEG or WebP) on the page, choose it with **Import…**, or use **Read logs from PDFs…** at the start of the **Input data** tab. Several documents can be read at once.

**Choose pages to read.** For mixed reports, the reader first indexes the PDF's native text on your device. A sheet that repeats the printed headings of the log before it counts as that log's continuation. Scans that follow a photograph heading start unselected and are counted separately. Preview a page or change its checkbox before detailed extraction and OCR. **Select log and location pages** narrows the selection. Check the count of excluded scans and preview any you need. A scanned appendix can contain the only copy of a log.

**Local Qwen page suggestions** can look for measured layers, completed borehole locations, or both. The initial search covers likely evidence pages. You can also search your checked pages or all indexed text. Qwen evaluates a short source passage for each question. Open the passage and the original page to check the context before including a suggestion. You can stop mid-search and keep the completed suggestions. Pages without readable text still need a preview or OCR.

Starting Qwen for the first time downloads approximately 620 MiB of text weights from Hugging Face. The browser can cache the download. The worker uses hardware WebGPU when available or the CPU using WebAssembly. CPU analysis can take minutes even on a short selection.

**Collar schedule.** A matching printed borehole ID can link a log to a location table elsewhere in the same PDF. Review the row, reference system and original page before using its fields. For conflicting rows or coordinate systems, choose a supported position explicitly or keep the current fields. Combining projected positions from unrelated local grids requires a verified common grid. The workspace retains the compared source evidence and your decision. A printed drilled length can be reviewed separately. Ellipsoidal heights require a verified vertical reference before using them as ground elevations.

The model uses metres. When the reader recognizes a depth heading in feet, the review lists the affected borehole and its sheets under **Pages not read**. Convert the depths and elevations to metres before entering the borehole in **Input data**. Check the source units when a depth heading is missing or illegible. An SPT column labelled `blows/ft` gives the drive length and can occur on a metric depth scale.

**The agreement.** The first time, GeoModel3D asks you to agree to reading documents. A document is read on your device and is not uploaded or sent anywhere. Reading is automatic and can be wrong, so you check every value before you use it. Scanned pages and images need a text-reading model, which is downloaded the first time (see below). If you disagree, the document is not read and everything else works as before. Your answer is kept in this browser: **Help (?)** says when you agreed, and **Withdraw** takes it back, so that you are asked again.

**What is read.** The pages of a PDF with text in them, as made by a program, are read from that text. Scanned pages and images are read by the reading model (below), and so are pages whose text is unusable: some PDFs carry fonts with no map to their characters, so their text looks like text but is not. Each page's text is judged by how much of it reads as words: below 35 % the page is read by the reading model, and between 35 and 50 % the reading model checks it, the page keeping its own text where both read the same words. In both:
- **logs drawn with a depth scale:** the boundaries are the depths written beside the log that fit the scale, and each line of the description column goes to the layer it is in. A log over several pages is joined in the order of its sheets, also where a sheet's header cannot be read, the last sheet holds only the end of the log, or a sheet carries on without a title or headings of its own; several logs on one page are read apart;
- **the lines a log is drawn with,** from the PDF's own drawing or from the image of a scanned page. Words are not joined across them, so a soil name and the colour printed next to it, or a description and the column beside it, stay apart. Where a log draws its boundaries only as lines across the descriptions, with no depth written at them, the boundaries are read from those lines and marked for you to check. Only lines with descriptions above and below them part layers (the frame of the log and the boxes of notes under it do not), an even grid of lines is not taken for boundaries, and the lines are not used where a layer they make would have no description;
- **logs that give their boundaries as reduced levels** ("R.L." beside each boundary, against the header's "SURFACE RL"), as Australian logs do: each boundary is the surface level less the level written at it, where that fits its place on the depth scale;
- **Japanese log forms (柱状図):** the boundaries come from the column of depths, not from the depths of the penetration tests beside it. The soil name (土質区分, "礫混じり粘性土(C-G)") leads each layer's description and names its unit, and the water level is read from its column (孔内水位);
- **penetration tests (SPT):** each test's depth, its blow count and, for a test stopped short, the distance driven ("50/12"). On Japanese forms the count is read beside the test's depths (the total of its 10 cm counts, or the N column); on other logs, from a column of blow counts, or from the counts written over their N value ("4, 6, 8" over "N=14"). They are listed under the borehole's layers in the review, where they can be corrected, and go to the **SPT** table of **Input data**;
- **logs that describe their samples,** each description starting with its sample's depths ("(1.5-1.95 m) Brown clayey SAND…") and a repeated material written "- same materials -": a layer starts at each sample with a new description. Where the change lies in the gap between two samples, it is placed at the top of the new one, or at a depth the log notes ("change of stratum at 4.60 m"), and marked. Recovery notes and runs that brought up nothing are left out, and the log starts at its first sample;
- **logs set out as tables,** with the top and base of each layer under headings such as **From** and **To** (**van** and **tot** in Dutch), beside its description;
- **the sheets of one log,** joined by the borehole's name however it is written ("BOREHOLE LOG 214", "Log 214", "BH-0214" and "214" are one hole), where each sheet goes on deeper than the one before; a log of the same name that starts again from the top is kept apart, and the review asks you to rename one;
- **rock core logs** ("ROCK CORE LOG 214"): each core run's depths, recovery (TCR, SCR), RQD, make-up and fracture notes are kept with the borehole as records, in a table under its layers. Runs are measurements, not strata: they never become layers and are not used in the model. A core log whose borehole has no log of its own is read as a log;
- **the header:** the borehole's name, the ground level, the final depth, the water level, and the position as an easting and northing (or X and Y, or "412345.0 E; 6801234.5 N") or as a latitude and longitude, also in degrees, minutes and seconds (北緯 / 東経). Labels in English, Dutch, French, German and Japanese are read, also where they are spaced out or set one character to a cell ("孔 口 標 高"), and ground levels written with their datum ("GH= 121.17m", "T.P.").

A log can be recognised by a title such as "Log of borehole BH3" or ボーリング柱状図, or by a heading such as "Description" or 土質区分 above the descriptions beside a depth scale. The reader turns sideways pages upright and skips geological sections (断面図, cross section).

When the columns are unclear, open the source page in the review and choose **Check columns with Qwen** → **Check this page**. Qwen reads the available headings, units and example cells on your device. It can also use text obtained by OCR. Compare the suggested layer depths and material descriptions with the page. For a supported table, **Use suggested columns on this page** reads the intervals from those cells. On a ruled log with verified contact labels, the review reports whether Qwen agrees with the printed evidence. You can stop the check or leave a suggestion unapplied.

**Read this page with Kilic-Eye** reads the whole page with Kilic-Eye 0.8B, a small model trained to read borehole logs into one format, on your device. Choose **Read this page**: the first use downloads about 636 MiB of model weights, cached afterwards. It runs on the GPU through WebGPU; where WebGPU is unavailable it runs on the CPU, which can take ten minutes or more for a page. The panel lists the boreholes it read, with their positions, layers and SPT tests. **Use Kilic-Eye's reading for this page** replaces the boreholes read from the page; if you corrected them, the review asks first. Every value it gives is flagged for checking and linked to the page line that prints it, and a number not printed on the page is marked as such. Its answer always follows the format, but a complete answer is not a right one: on real logs it can split layers too finely or put SPT values on the wrong rows, so check every depth and description against the page. A page with no text needs OCR first. [Kilic-Eye's model card](https://huggingface.co/TUSTResearcher/Kilic-Eye-0.8B) gives its benchmark and limits. Kilic-Eye also reads the coordinate system the log prints for its position. Where the name means one of the app's systems, such as Lambert 72 or a UTM zone with its datum, the model uses it, and the review says so. Where it can mean several, such as an MGA zone (GDA2020 or GDA94) or a Japanese plane rectangular zone (JGD2011, JGD2000 or Tokyo), the review lists them and you choose under **Coordinates**, which checks the boreholes against the system's area of use.

For unfamiliar layouts, the reader can also look for descriptions beside a whole-metre ruler or a column of increasing decimal depths. If a log is still missed, choose **Map columns**, tap a printed depth, then tap a line of its description. The reader tries those columns on other selected pages of the same document where it missed a log. If you have corrected the document's boreholes, the review asks before replacing those edits. Each borehole read by layout or mapped columns carries a check to compare its depths and descriptions with the page.

**Scanned pages and images** are read by a text-reading model, [PP-OCRv6 small](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx) by PaddlePaddle (Apache-2.0), run with ONNX Runtime Web. It finds the lines of text on the page and reads each, turning vertical text upright, and the log is then read from those lines as from a PDF's own text. A page whose own text has a log's title or headings but no depth scale (a typed header over a scanned log) is read this way too.
- **The download.** The first time it is needed, the model (about 60 MB) is downloaded from GeoModel3D's own site, checked, and kept in this browser, so that it is not downloaded again. **Help (?)** shows how much is kept, and **Remove** deletes it.
- **Where it runs.** On your device: on the graphics processor through WebGPU where the browser offers it, otherwise on the processor, where a page takes about half a minute. On a computer with a graphics card beside the processor's own graphics, the model asks the browser for the faster one, and the progress line names the maker of the graphics processor it reads on ("WebGPU, nvidia"). The browser has the last word: on Windows, Chrome can be set to **High performance** under Settings → System → Display → Graphics.
- **Check these logs closely.** A log read from a scan says so in the review and in its checks. Reading a clean scan of a printed log is usually right, but a blurred or skewed page, small print or stamps across the log give more mistakes.

The final depth is read where the log states it: in its header, or as the depth written where the log ends ("END OF BOREHOLE"). A log too short for its depth scale to show (a hand-auger hole) is read from the elevations printed over its depths.

Not read yet: handwriting, columns of results other than the penetration tests (an RQD written in the remarks, for example), tables of groundwater readings over time, and the name of the coordinate system.

**The review.** Each borehole read has a tab. Its values and layers are on the left and the page is on the right, with a box around the text each value was read from. Pointing at a value lights its box, and pointing at a box lights its value; clicking in a value turns the page to it. Values that the page does not give as they are used are marked, with the reason: for example a depth whose decimal point was lost ("read as “450”; the decimal point put back"), or thin top layers worked out from the thicknesses in their descriptions. Editing a marked value, or **Looks right**, clears the mark. Where a log describes its samples, each boundary placed between two samples keeps its own mark, with the untested interval it lies in; the checks list them once for the log, and a gap much wider than the log's usual one on its own.

A page read by the reading model says so above it, with the reason (a scanned page, or unusable PDF text and how much of it reads as words); the list of pages read by OCR is at the foot of the side. Any page read from its own text can be read by the reading model instead: **Read by OCR** above the page reads it again, and the document's logs with it (corrections made to its boreholes are lost, so you are asked first).

The list at the top checks the boreholes as you edit them. Nothing is corrected silently:
- **problems to fix** before use: a borehole without a name, two boreholes with one name, layers without usable depths or a unit;
- **values to check:** gaps and overlaps between layers, a final depth above the base of the log, a water level below the hole, a borehole without a position or a ground level (where there are several), and the values marked by the reader.

Edit any value or description, add a layer below another with **+**, delete one with **×**, or leave a borehole out with its tick box.

**Use these boreholes** opens them in the **Input data** tables, named after the document, for the usual checks and **Build model**:
- each layer's unit comes from the grouping of soil and rock names by principal material (Japanese names by their own grouping). The **Units** table lists them in their order down the logs, ready for unit weights and design values;
- positions given as eastings and northings are in a coordinate system the document does not name: give it under **Project**, or in **Coordinates** in the 3-D model (typing the country lists its systems), or the model stays on a local grid. In **Coordinates**, the boreholes are checked against the chosen system's area of use: those outside it are listed, as they would lie elsewhere on the map. Where all lie inside, you are asked whether to show the map. Latitudes and longitudes are converted as for imported files.

**Your documents stay with you.** PDFs, images and their excerpts are processed in the browser. The hosted app serves the PDF reader, OCR model, fonts, character maps and image decoders. Qwen's optional weights come from its pinned Hugging Face revision when you request page suggestions. Document reading is available in the hosted app. [Open GeoModel3D](https://kilickursat.github.io/GeoModel3D/)

## Inspecting source evidence

Logs accepted from the document review keep their original extracted values, the source text and page locations, extraction warnings, and any subsequent corrections. The source file's SHA-256 hash is retained when the browser can compute it. Only the pages used for these observations are kept as bounded PNG previews; the original PDF or image is not embedded.

- In **Input data**, use **Evidence** beside a source-backed borehole, log or water-level row. Choose a value to see its original reading, the value currently in the table, source text, page highlights and history.
- **Accept current value** explicitly records acceptance of the selected value only. Editing it later records a correction and requires checking it again. Clearing a warning by editing in the PDF review is a correction, not an acceptance; **Looks right** records an explicit acceptance of that warning's value.
- In the **3-D model**, open **Source evidence** in the Site panel, or make a short click/tap on a visible source-backed borehole. These model inspectors are read-only. If unit rules, coordinate conversion or other processing changed the value, the inspector shows the actual model value and marks the difference from the recorded evidence.
- **Save workspace** keeps the evidence with the unfinished tables and each project revision. **Save case (JSON)** and **Export → Project (JSON)** keep the current project's evidence. Source pages are shared within workspace files so repeated revisions do not repeat image data. Earlier workspace files remain readable.
- The printable report lists linked source documents, pages, extraction methods, excerpts, originals where changed, current model values and review status. Deleted or unlinked observations are not included in that appendix.

Page previews and source excerpts may contain information from your documents, so they are part of the files you export. They stay in this browser until you export them. When **Save workspace**, **Save case (JSON)** or **Export → Project (JSON)** would write page previews or core photographs, the app says how many first and offers **Leave out page images**: the file then keeps the source text, highlights and review history, but no page pictures. Core photographs always stay, because the photo logs depend on them. Older projects and manually entered rows without evidence remain usable and do not acquire invented source records. Saved previews can be inspected in the standalone app, although that app still cannot read new documents.

## Groundwater, stresses and measured properties

**Colour**, on the section bar, colours the 2-D section, and the section face in 3-D where the model is cut or see-through, by one of:
- **Units** (the default);
- **vertical total stress σv**, **pore water pressure u**, **vertical effective stress σ′v**, or, where the units are given a K0, **horizontal effective stress σ′h**;
- **any measured property**.

Colours are bands of one hue, with a legend that states what the field rests on.

How the fields are computed:
- **Water table:** the selected groundwater policy gives the levels. Observed and as-of measurements are interpolated between boreholes and kept at or below ground; a depth override follows the ground. Sections show the selected readings, while raw logged-water columns are labeled separately. See [Groundwater policies](#groundwater-policies).
- **Stresses:**
  - σv sums unit weight × thickness from the ground down, using γ above the water table and γsat below it.
  - u is hydrostatic below the water table, and σ′v = σv − u.
  - σ′h = K0 · σ′v with each unit's own K0; units without a K0 are left uncoloured, and the legend names them.
  - Unit weights are, in order of preference: the unit's own values; the mean measured bulk unit weight in the unit; or an assumed 18 and 20 kN/m³. Assumed values are reported, because they suit few soils: peat or volcanic ash are much lighter, rock heavier.
  - Where the water table is at the ground, as under open water, stresses are counted from the ground.
- **Measured properties** (SPT N, water content, su…, and the CPT readings qc, fs, Rf and u2):
  - they are interpolated within each unit only, by inverse distance with horizontal distances shortened ten times, since properties vary much more with depth than across a site;
  - CPT readings enter as their means over 0.5 m, in the unit of the model at their elevation;
  - units where a property was not measured stay grey;
  - SPT N-values are coloured up to 50, the usual refusal.
- **Read-outs:** hovering over the section face (3-D) or the 2-D section shows the unit, the depth, σv, u and σ′v (and σ′h where K0 is given), and the field's value.

![Vertical effective stress on a section through the Sakae site](sakae-effective-stress.png)

The report's ground-parameters table lists:
- the unit weights used and where they come from;
- the units' design values;
- the mean, range and number of every measured property per unit.

## Earth pressures

In the **Input data** tab, **Earth pressure: Drained** or **Undrained** turns the profile of the borehole shown into the pressures on a wall down that borehole, by Rankine's theory, for a smooth vertical wall with level ground behind it:

| | Drained (long term) | Undrained (short term) |
|---|---|---|
| Pressures | effective, from c′ and φ′; the water pressure u acts besides them | total, water included |
| Active | σ′a = Ka · σ′v − 2c′√Ka | σa = σv − 2su |
| Passive | σ′p = Kp · σ′v + 2c′√Kp | σp = σv + 2su |
| At rest | σ′h = K0 · σ′v | σh = K0 · σ′v + u |

Here Ka = tan²(45° − φ′/2) and Kp = tan²(45° + φ′/2) = 1/Ka. Undrained, the formulas with su apply to the units given an su; the other units drain, and take their drained pressures plus u.

- **Missing values:** a unit without φ′ (drained), or without su and φ′ (undrained), has no active or passive pressure, and the at-rest pressure needs K0. A c′ that is not given is taken as 0. The notes under the chart name the units concerned.
- **Tension cracks:** where the soil would pull on the wall, the effective active pressure is taken as zero: the drained pressure is 0, and the undrained total pressure equals the water pressure. The notes give the depths.
- **Not included:** wall friction, sloping ground, surcharges and an excavation level. All pressures run from the ground surface down, so the passive pressure in front of an excavation, which starts at its floor, is not shown as such. su is one value per unit.
- **Values:** hover over the chart for the values at any depth; **Values at the contacts** lists them at the top and base of each unit.

![Undrained active, at-rest and passive earth pressures down a borehole of the worked example, with the depths where the clays would pull on the wall](earth-pressure.png)

## Sections along a line

A section can follow a line instead of running straight: a tunnel, a road, a railway, a pipeline or a dike. Choose it in the line menu at the left of the section bar. The 2-D section becomes the longitudinal profile by chainage, and in 3-D the section face follows the line, with the units drawn see-through around it. The buried-channel demo comes with a synthetic tunnel.

![The synthetic tunnel of the buried-channel demo: the section face along it in 3-D, and its profile by chainage with the tunnel from crown to invert passing through the channel gravel](alignment.png)

- **The line** comes from one of:
  - a **LandXML** file (LandXML 1.2, or **J-LandXML**, the Japanese standard for exchanging 3-D design data built on it), as road and rail design software writes it. Each alignment's straights, circular arcs and clothoid spirals are followed to within 2 cm, with chainage from its stations. Its design profile (the points of vertical intersection and their parabolic vertical curves) becomes the design level. Lengths in feet or US survey feet are converted. The coordinate system the file names is used: an EPSG code, or in J-LandXML a zone of the Japanese plane rectangular system with its datum, so that `9(X,Y)` on JGD2011 is EPSG:6677. Positions are converted to the project's system where the two differ. Station equations are not applied: chainage runs on along the line, and the notes say so;
  - a CSV of its points: `x` and `y` (or `lat` and `lon`), and optionally `chainage` and design levels. A column naming the line (`alignment`, `line` or `route`) holds several lines in one file;
  - a GeoJSON LineString, in longitude and latitude, or in the project's system if the file names it;
  - a DXF polyline (LWPOLYLINE or POLYLINE), with its arcs;
  - **Draw a line…**: click on the model, or tap on a phone. Near a borehole the line passes through its collar, so a line through boreholes is a fence section. **From above** looks straight down while you draw.

  Lines belong to the project shown. They are kept while the page is open; **Export → Project (JSON)** saves them with it, and **Export → Alignment (CSV)** saves one line.
- **Chainage** runs from 0 at the first point, or as the file gives it at every point: in metres, or as kilometres and metres, `12+345.6`. A column headed `km` or `KP` holds kilometres.
- **Design levels** are drawn on the profile and in 3-D, one of:
  - a single level, such as a road or rail level (`level`, `z`);
  - a tunnel's crown and invert (`crown`, `invert`);
  - a tunnel's axis level and height (`axis`, `diameter`).

  They come with the points, or by chainage alone in a second CSV (`chainage`, `crown`, `invert`), which goes to the line imported last. Lengths in feet are converted, as for boreholes.
- **Chainage** on the section bar marks a point on the profile and in 3-D. **Cross-section** turns the section into a straight one square to the line there, and turns the camera to it.
- **Straight sections mark the lines that cross them**, with the line's chainage and its design levels at the crossing. A bar runs from invert to crown, or a tick marks a single level, on the section face and in the 2-D section, the SVG and the report. These are levels on the line's centre: the shape of the tunnel is not drawn, since the data do not give it.
- **The table by chainage** has a row every 1 to 100 m where the line is in the model:
  - the ground and the water table, and each unit's thickness;
  - with design levels, the cover above the crown or level, the water above it, and the units at the crown and the invert;
  - between crown and invert, each unit's share of the height: the mixed faces along a tunnel.

  **Export → Chainage table (CSV)** writes it, and the PDF report gets a page of it.

Boreholes and CPTs within the section's reach of the line are projected onto it at their nearest point; those beyond its ends are left out. The profile is exact, as a straight section is: it has a sample wherever the line crosses an edge of the triangulation and at each point of the line, so the horizons are linear between samples. A straight line gives exactly the straight section, and the tests hold it to that. Where a line leaves the model and comes back, the profile has a gap, which the report names.

### Corridor dashboard

With a project that has alignments, choose **Corridor** on the Section bar. It uses the selected alignment, or the first project alignment while the section is Straight. On a phone, open the **Section** sheet first. The dashboard pins the displayed model, alignment and design levels when opened; unfinished input edits are excluded.

Choose the station spacing and optional cover/distance screens, then **Run dashboard**. The cover screen starts at 5 m and the nearest-log distance screen at 100 m, shown in the controls; clear a threshold to disable that screen. These are user settings, not limits from a design standard. Changing settings removes the earlier results and disables their CSV until rerun.

The dashboard shows:

- a shared elevation plot for ground, groundwater, design top and available design bottom;
- sampled cover (**ground − design top**) and water head (**water − design top**), in metres;
- the units at design top and bottom, or explicit above-ground/below-model positions;
- the nearest borehole or CPT layer log actually used by the geological model, with horizontal distance;
- station flags in two groups, counted separately: **screening conditions** (design top above ground or below the model, water above the design top, and the selected cover and log-distance screens) and **missing data** (outside the model, no design level, unknown groundwater, no logs). On a site without groundwater data every station has missing data, but that is not a condition found there.

Select a station to inspect it, or **View at chainage** to move the existing model's alignment marker there. **Download corridor CSV** preserves station values, flags, settings, alignment geometry/design, snapshot time, engine version and scenario label where available. Cancel or close stops the worker. The dashboard runs locally and in the standalone HTML.

The station list retains alignment ends, vertices, design knots and model entry/exit boundaries, with explicit gaps. Work is limited to 2,001 stations and regular spacing may be increased, as reported. Supplied chainages are retained even if their scale differs from the line's physical length. Results and extrema describe the sampled stations; hazards and extrema between them can be missed. Counts are station counts, not percentages of route length. Groundwater head is an elevation difference, not pressure or a flow calculation. A short distance to a used log does not measure confidence, and being inside a model with an extended margin does not establish observation support. Use common horizontal and height datums for the model and design.

### Investigation planner

Open **Corridor → Plan investigation**, choose a location budget, minimum spacing and candidate spacing, then **Generate plan**. A dashboard calculation is not required first. The planner pins the displayed project and alignment; the corridor's current sampling and cover/distance screens are carried into its controls. The location budget counts proposed locations. Defaults are five locations and 20 m minimum spacing; the information mode below adds a separate monetary budget.

The default method picks the eligible sampled station furthest in plan from logs used by the model and earlier proposals, repeating until the budget is filled or spacing rules prevent further choices. Equal distances retain increasing chainage order. This greedy method does not claim to find an optimal investigation programme or predict statistical information gain. The map and location details explain every selection.

Minimum spacing is a horizontal distance in project coordinates, regardless of the chainage scale. It applies to every recorded borehole/CPT collar, including logs excluded from the model, and to earlier proposals. Coincident locations within 1 mm are always excluded. Repeated positions on a looping alignment are considered once. The planner reports excluded candidates and a budget shortfall rather than forcing locations into gaps that cannot meet the settings.

**Prioritize known screening flags** considers stations with cover, water-above-design, design-position or log-distance flags before other eligible stations, then uses the same distance rule. Missing data are not assigned an assumed hazard severity. **Include stations outside the model** explicitly permits extension proposals; their ground, geological predictions and depth stay unavailable. If there are no used baseline logs, the first geometric seed is nearest the chainage midpoint and the baseline distance proxy is unavailable.

Depth is optional. With **Depth below design**, the geometric target is model ground minus design bottom (or top when no bottom is supplied), plus the entered extension. A target at or above ground does not produce a fictitious zero-depth hole. Missing ground or design leaves depth unavailable; termination below the model base is identified. These are geometric targets, not prescribed investigation depths or surveyed proposal elevations.

The two maximum-gap summaries use the same initial eligible station grid. The second treats proposed positions as hypothetical distance points; the geological model has not improved and no drilling has occurred. Candidate spacing is bounded to 2,001 stations through the corridor sampler, and unsampled locations may differ. The planner does not account for field access or construction constraints.

**Download proposal CSV** and **Download plan JSON** preserve selected positions, reasons, settings, exclusions, snapshot time, scenario label, engine version and coordinate-system metadata. JSON is a planning archive, not a measured project or workspace. **View at chainage** moves the original model's alignment marker to a proposal. Generating or exporting a plan does not add boreholes or alter drafts, revisions or measurements. Changing settings invalidates results and exports; cancel or close stops the worker. The planner also works in the standalone HTML.

### Investigation information within a money budget

Open the planner through **Model disagreement → Plan from disagreement**, then enable **Plan expected scenario information within a money budget**. This mode needs the pinned selected cases and contact. Enter the monetary budget, currency label, fixed cost per location, cost per metre and contact-depth buffer. The location budget remains an upper limit. Costs are your estimates; the currency label does not convert units.

Set the assumed contact-observation resolution and elevation origin. Each selected case has equal prior weight in the interface. An observation is assumed to report the exact bin `floor((contact elevation − origin) / resolution)` predicted by the applicable selected case. Measurement noise, field failure and alternatives outside these cases are not modelled. Nearly identical elevations across a bin edge can appear fully distinguishable; review resolution and origin as assumptions rather than sensor-accuracy estimates.

The planner calculates exact expected conditional information about the selected case identity. After each proposed location it conditions on all possible joint observation outcomes, without assuming a particular result occurred. Redundant locations add zero bits. The greedy selection takes the largest additional bits per estimated cost among affordable candidates that satisfy spacing; it can stop before filling the location budget. No globally optimal programme is claimed. Total expected information cannot exceed the selected cases' prior entropy (two equal cases contain at most one bit; four contain two bits).

Depth estimates reach the chosen contact in every selected case, plus the buffer and any deeper requested design target. Unknown ground/contact predictions or an unobservable contact cannot invent a finite investigation cost. Details show each selection's depth, estimated cost, additional/cumulative bits, remaining budget and why selection stopped. CSV and JSON preserve the observation model, weights, bins and cost assumptions. These are hypothetical plans, not new measured boreholes, calibrated case probabilities or a demonstrated reduction in geological uncertainty.

## Cone penetration tests

CPTs come with the boreholes or are added to the site shown, from the files above. The Maasvlakte site has 26 BRO CPTs.

- **In 3-D** each CPT stands as a thin axis from its start to its deepest reading, with its cone resistance drawn out from it, on a panel that turns to face you. **CPTs** in the **View** menu shows or hides them. Like the boreholes, they are seen where the model is cut or see-through.
- **On sections and profiles** every CPT within the section's reach is projected onto it: its cone resistance qc to the right of its axis, its friction ratio Rf to the left, on one scale for all of them, given under the section (qc from 0 to a round value above the largest reading, Rf from 0 to 10 %).
- **Read-outs:** hover over a CPT, or tap it on a phone, for its readings at that depth (qc, fs, Rf, u2) and its log beside the units of the model where it stands. Over a CPT's trace on the 2-D section, the read-out gives its readings at that level.
- **Fields:** qc, fs, Rf and u2 colour the section like the laboratory results: the means of the readings over 0.5 m are interpolated within each unit of the model. A reading on a contact counts in the unit below. CPTs outside the model add nothing, and the notes name them.
- **Along a line**, the table by chainage gives qc at the crown and the invert, or at the design level, and the nearest CPT with its distance.
- **The report** gets a page of the logs of the CPTs on the section, side by side with their soil behaviour type over the units of the model, the readings by unit (mean and range of qc, fs and Rf), and a list of the CPTs.

### Soil behaviour type and CPT layers

Each CPT is classified reading by reading with Robertson's normalised soil behaviour type (SBTn), the method of the CPT guide of Robertson and Cabal and of most CPT software:

- **qt**, the cone resistance corrected for the pore pressure behind the cone: as the file gives it, else qc + u2 (1 − a) where the file gives u2 and the cone's net area ratio a, else qc (the notes say which).
- **Unit weight**, from the CPT itself: γ/γw = 0.27 log Rf + 0.36 log(qt/pa) + 1.236, with Rf = fs/qt in percent (Robertson and Cabal 2010).
- **Stresses:** σv0 sums the unit weights from the start of the CPT; u0 is hydrostatic below the water table of the project (through the boreholes' water levels, else its assumed groundwater depth); σ′v0 = σv0 − u0. Without a water level, u0 is 0, and the notes say so.
- **Ic**, iterated (Robertson 2009): Qtn = ((qt − σv0)/pa)(pa/σ′v0)ⁿ with (pa/σ′v0)ⁿ at most 1.7 (Robertson and Wride 1998), Fr = fs/(qt − σv0) in percent, Ic = √((3.47 − log Qtn)² + (log Fr + 1.22)²) and n = 0.381 Ic + 0.05 σ′v0/pa − 0.15, at most 1, until n changes by less than 10⁻⁶.
- **Zones** of Robertson's chart by Ic: 7 gravelly sand to dense sand (below 1.31), 6 sands (to 2.05), 5 sand mixtures (to 2.6), 4 silt mixtures (to 2.95), 3 clays (to 3.6) and 2 organic soils, peat (above).

On three BRO CPTs, Ic agrees with groundhog, an independent open-source implementation that solves for Ic by root finding, to within 1.2 × 10⁻⁷ at all 5,562 readings that can be classified, with no reading in a different zone. The tests check the method against groundhog's results.

Known limits of the method, which the notes repeat where they matter: zones 1, 8 and 9 (sensitive fine-grained soils, and very stiff soils, overconsolidated or cemented) lie off the Ic bands and are not told apart; the unit weight correlation overestimates peat; and under open water the stresses count from the bed, as on sections, so qt − σv0 is high by the weight of the water above, which matters only in the softest soils. Readings with no sleeve friction, or with qt not above σv0, are not classified.

**Layers:** runs of readings in one zone become layers. A run thinner than 0.5 m joins the neighbour whose mean Ic is nearest its own, as the cone senses the ground some ten diameters around it and cannot resolve thinner layers. Each layer names its soil, such as "Clay: silty clay to clay (SBTn 3)", and takes a unit by the unit rules. Rules on elevation take a layer metre by metre, so that one part of a thick layer can belong to another unit.

**Into the model:** **Use the CPT layers in the model**, in the panel, adds the CPTs whose layers have units to the logs the model is built from. Each CPT then shows its layers in the colours of their units, in 3-D and on sections, and **Check the model** leaves out each CPT's layers in turn, as it does each borehole. A project's own unit rules give the layers their units. A project whose units are given in its logs, such as an AGS4 file with unit codes, gets **Unit rules for the CPT layers** instead, which apply to the CPT layers only.

**CPTs alone:** CPT files that lie far from the site shown make a project of their own, built from the CPT layers. Its units are a first grouping of the layers by principal soil (sand, silt, clay, peat). A soil that most CPTs show above and below other units, as sand over a clay layer over sand, is split into an upper and a lower unit at the median elevation of what separates them. Only occurrences of 2 m or more, at least 1 m apart, count. These are rules like any other, listed under **Unit rules for the CPT layers**, to refine with the stratigraphy of the site.

**Maasvlakte** is built with the layers of its 26 CPTs, interpreted by the same sequence as its boreholes (see [the sites](sites.md)). Left out in turn, the CPTs' layers are predicted in the unit given by 93.8 % of their metres, and with them the boreholes are predicted better: 90.2 % of their logged metres, against 87.5 % from the boreholes alone.

## Checking the model

A model honours every borehole it is built from, so its fit to them says nothing about the ground between them. **Check the model** in the panel says how far to trust it there. It leaves out each borehole in turn, builds the model from the others, and compares the borehole's log with what that model predicts at its collar: leave-one-out cross-validation, the usual check of a spatial interpolation (Isaaks and Srivastava, *An Introduction to Applied Geostatistics*, 1989).

It reports:
- the share of the logged metres predicted in the unit logged;
- for each surface, the ground and the top of each unit: the bias (the mean of predicted minus logged), the mean absolute and RMS errors, and the largest error;
- the boreholes outside the outline of the others apart, since the prediction there is an extrapolation;
- the boreholes furthest from their prediction, as logs to check. Click one to move the section through it.

Markers over the collars show each borehole's mean error, and hovering over a borehole gives its result. **Errors (CSV)** saves the error at every contact, and the PDF report gets a page with the results.

Each model is built as the app builds it, from the same data, with the terrain grid when one is loaded. For speed, the model of the other boreholes gets a node at the collar left out instead of a refined mesh. That gives the same horizons there: within 10⁻¹¹ m without terrain, and with terrain the grid's value at the collar rather than one interpolated between mesh nodes. A site of 170 boreholes takes a few seconds. Units that only one borehole logs cannot be predicted from the others, and are named.

The bundled sites, without the terrain the app downloads:

| Site | Boreholes (inside the others) | Logged metres in the unit logged | Mean absolute error of the unit tops |
|---|---|---|---|
| Maasvlakte 2, with the layers of its 26 CPTs | 100 + 26 CPTs (116) | 91.4 % | 1.2–1.6 m |
| Antwerp | 169 (158) | 71.8 % | 1.8–3.9 m |
| Sakae | 75 (66) | 60.1 % | 4.0–5.8 m |
| Creswick | 150 (136) | 51.7 % | 5.6–23.9 m |

With its 5 m terrain grid, Sakae reaches 62.8 %, and the mean error of the ground falls from 3.8 to 2.0 m. At Maasvlakte the CPT layers are left out in turn as the boreholes are: the boreholes alone are predicted at 90.2 % with the CPT layers in the model, against 87.5 % without them. `scripts/check-sites.ts` prints these results.

## The realistic view

**Realistic** in the **View** menu draws the model as a landscape rather than a diagram. It lights the model from a sky drawn in code, so nothing is downloaded. The sun casts shadows on the units, the terrain and the boreholes. Creases and the feet of slopes are darkened where surfaces meet (ambient occlusion), and edges are smoothed over a few frames (temporal anti-aliasing), so the picture settles a moment after the model moves. Each unit keeps its legend colour, with a texture for the material its name says: grains for sand, stones for gravel, faint layering for clay and silt, joints for rock, mixed fragments for fill, and streaks for peat. A unit whose name names no material gets a soft mottle.

The realistic view asks more of the graphics processor than the engineering view, which stays the default. Turn on **Flat colours** for colours exactly as in the legend, and turn Realistic off on slow devices.

## Map tiles

With a coordinate system set, **Map** in the **View** menu drapes a map over the terrain around the model: OpenStreetMap anywhere, and in Japan the GSI pale map and aerial photographs. The map's provider is asked for the tiles of the site, so it learns where the site is; for your own data the app asks before it shows the map. The credit for the map's data is shown under the model.

**Custom tiles…** in the map menu uses a provider you choose instead: a map service's plan, or tiles you host, for example built from OpenStreetMap data. Give the tile address with `{z}`, `{x}` and `{y}` where the zoom and the tile's column and row go (https only), the attribution the data and the tiles require, and the maximum zoom. The source is kept in this browser; **Remove** in the same form deletes it. The public OpenStreetMap servers allow no offline use or bulk download, and may withdraw access from commercial services, so a product built on the app should use a provider or its own tiles.

## Models for augmented reality

**Export → 3-D model for AR (USDZ)** turns the model, as the viewer shows it, into one about 30 cm across to set on a desk and walk around with a phone or tablet. It keeps the vertical exaggeration, leaves out the hidden units, and puts a pin at each borehole. On an iPhone or iPad it opens straight in AR Quick Look; elsewhere it downloads. **Export → 3-D model (GLB)** gives the same model as binary glTF 2.0, for Android, web viewers and 3-D software such as Blender.

- **Size.** Phones draw a few tens of thousands of triangles smoothly, so the model is built on a coarser mesh and only the outside of the visible units is kept: about 20,000 triangles for Sakae or Antwerp. A hidden unit leaves a gap that stays closed.
- **Credits.** Each file carries the credits of its data: in the copyright field of the glTF, and as the documentation string of the USDZ.
- **The bundled sites** are published as GLB and USDZ at [kilickursat.github.io/GeoModel3D/ar/](https://kilickursat.github.io/GeoModel3D/ar/). That page opens them in AR Quick Look on iPhone and iPad and in Scene Viewer on Android, and its links can be shared. They are built from the bundled data, without the terrain the app downloads, by `scripts/make-ar-models.ts` during the build.

## On phones and tablets

On a phone, held either way, and on a tablet held upright, the model fills the screen:

![GeoModel3D on a phone: the Sakae site, and the Section sheet open below the 2-D section](phone.png)

- **A bar at the bottom** opens the panels one at a time, as sheets:
  - **Site:** the site, its description, the units to show or hide, the unit rules, Check the model and the notes;
  - **Section:** the line, straight or along an alignment, its direction and position or its chainage, the colour, the cut and the 2-D section;
  - **View:** what is drawn, the vertical exaggeration, the map and the terrain;
  - **Files:** import, export and help.

  The model moves into the part of the screen the sheet leaves free. Close a sheet with its ×, with its button in the bar, or by pulling it down. Held sideways, the sheets open from the left.
- **Notes** after an import fold to one line under the title; tap it to read them. Errors open in full. Every model's notes are also under **Notes** in the Site sheet.
- **The 2-D section** opens across the top, or on the right when the phone is on its side.
- **Tap a borehole or a unit** for what a mouse shows on hover: the logged interval, or the unit, its depth and the stresses. A tap within a finger's width of a borehole picks it. Drag a finger along the 2-D section to read it. One finger orbits; two fingers pinch to zoom and pan.

Tablets held sideways, laptops and desktops keep the panels around the model. The [models for augmented reality](#models-for-augmented-reality) set the model on a desk in front of the phone.
