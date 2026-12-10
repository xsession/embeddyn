# Wiring-harness drawing/design software landscape (state as of Dec 2026)

Research date: 2026-12-10. Vendor pages were read through an automated page summariser; where a vendor page did not state something, that is recorded as a gap, not filled from memory.

## Which tools are listed on the Worldmetrics page, how are they ranked and described, and how reliable is it?

### Takeaway
The page ranks ten tools with AutoCAD (plain 2D drafting) first and Siemens Capital last, gives no pricing at all, and discloses paid placements; its feature text is generic and near-identical across entries, so it is usable only as a list of names. The same site's sister page on "wire harness design software" ranks a different, contradictory top ten.

### Cited Findings

Page metadata
- Title "Top 10 Best Harness Drawing Software of 2026"; published 21 Jun 2026, updated 13 Nov 2026; author Tatiana Kuznetsova, editor Alexander Schmidt, fact-checker Helena Strand; methodology labelled "Desk research, editor scoped"; score weights Features 40 %, Ease of use 30 %, Value 30 %, each 1-10. — [Worldmetrics](https://worldmetrics.org/best/harness-drawing-software/)
- The page states "Includes paid placements · reviews are editorial" and that several vendors shared the cost of the study. — [Worldmetrics](https://worldmetrics.org/best/harness-drawing-software/)
- The page lists no pricing for any tool. — [Worldmetrics](https://worldmetrics.org/best/harness-drawing-software/)

Ranked list (overall / features / ease / value; all from [Worldmetrics](https://worldmetrics.org/best/harness-drawing-software/))
1. Autodesk AutoCAD — "enterprise", 9.2/9.2/9.2/9.2, labelled "Best overall". Best for teams already on DWG drafting needing "dependable 2D harness documentation". Standout: block-based DWG libraries for connector and wire symbols. Pros: layers, reusable pinout blocks, DXF/IGES export, dimensioning. Cons (the page's own): no native harness topology automation; wire lists and MBOM need external tools; schematic validation is manual.
2. EPLAN Harness proD — "enterprise", 8.8/8.8/8.9/8.7, "Best value". Standout: flattening and formboard documentation synchronised with engineering objects. Pros: linked wiring records, pinout propagation, wire table and from-to generation, DXF export. Cons: governance-heavy setup, slow for one-offs, template dependence.
3. RapidHarness — "vertical specialist", 8.6 across the board, "Easiest to use". Standout: flattening algorithm producing nail-board views from the schematic topology. Pros: wire-table traceability, pinout mapping, fabrication exports. Cons: limited standards-compliance visibility, fewer ECAD integrations.
4. See Electrical Expert (IGE+XAO) — "SMB", 8.4/8.4/8.5/8.3. Standout: wiring linked to connector occurrence and terminal definitions. Cons: library discipline, more modelling steps, slow tuning of dense layouts.
5. WSCAD Suite — "enterprise", 8.2. Standout: "connector-aware harness data model". Pros: terminal-focused workflow, flattening outputs, wire tables. Cons: project configuration, 3D routing depth depends on project structure.
6. Arcadia (Cadonix) — "vertical specialist", 7.8/7.8/7.7/7.9. Standout: flattening outputs matching connector occurrence callouts. Pros: documentation packs, variants, formboard/nail-board. Cons: needs external references for spatial validation.
7. E3.series (Zuken) — "vertical specialist", 7.4. Standout: library-based connector occurrence handling. Pros: pinout and part-number referencing, from-to lists, revision-friendly records. Cons: flattening depends on topology setup, PLM/MCAD governance, large datasets slow.
8. CATIA Electrical Wire Harness Design — "enterprise", 7.3. Cons: heavy CATIA data setup, limited round-trip with non-CATIA tools.
9. HarnWare (TE Connectivity/Raychem) — "vertical specialist", 6.8. Pros: formboard visualisation, from-to listings. Cons: MCAD integration "less central".
10. Capital (Siemens) — "enterprise", 6.5. Standout: traceable links from connector and terminal occurrences to deliverables. Cons: workflow discipline, less suited to freeform diagramming.

Reliability signals
- Every tool has four near-identical sub-scores (e.g. 9.2/9.2/9.2/9.2, 8.6/8.6/8.6/8.6), which is not what an independent three-axis weighting would normally produce. — [Worldmetrics](https://worldmetrics.org/best/harness-drawing-software/)
- The #1 "best overall" entry is described by the page itself as having no native harness automation, wire lists or MBOM. — [Worldmetrics](https://worldmetrics.org/best/harness-drawing-software/)
- The FAQ mentions LibreOffice Draw and draw.io, which are not among the reviewed tools; ToC numbering is broken ("14Conclusion"). — [Worldmetrics](https://worldmetrics.org/best/harness-drawing-software/)
- The same site's "wire harness design software" page (published 19 Feb 2026, updated 25 Nov 2026) ranks differently: 1 Altium Designer 9.1, 2 EPLAN Harness proD 8.9, 3 SOLIDWORKS Electrical 8.6, 4 RapidHarness 8.3, 5 E3.series 8.0, 6 "CHS Electrical Harness" 7.7, 7 CATIA Electrical 7.6, 8 Trace Software elecworks 7.2, 9 AutoCAD Electrical 6.9, 10 Capital Harness Designer 6.7; same paid-placement disclosure plus affiliate-commission note. — [Worldmetrics sister page](https://worldmetrics.org/best/wire-harness-design-software/)
- Other aggregator lists disagree again: Zipdo puts Zuken CR-8000 first; Gitnux puts Creo Harness Design first and lists Altium Designer and Rittal iX Cabling. — [Zipdo](https://zipdo.co/best/wire-harness-design-software/); [Gitnux](https://gitnux.org/best/wiring-harness-design-software/) (seen in search-result summaries only, pages not opened)

### Inferences
- The page reads as templated, probably machine-generated copy: the pros/cons recycle the same vocabulary ("traceable", "connector occurrence", "pinout") for every product and contain no product-specific facts (no module names, formats, versions, prices). Nothing in it should be cited as evidence of a feature.
- The ranking order is inverted relative to actual harness capability: Capital and E3.series, the two tools with the deepest verified harness-manufacturing feature sets (below), are placed 10th and 7th, behind generic 2D CAD.
- Tools named in the assignment but absent from this page: SolidWorks Electrical, AutoCAD Electrical, Altium, VeSys (now Capital Essentials), WireViz, harness.design. Three of them appear on the sister page only.
- "elecworks" on the sister page is a legacy product name (Trace Software), which suggests stale source data.

### Gaps
- Which entries are the paid placements is not disclosed.
- See Electrical Expert, WSCAD, CATIA EHI and HarnWare were not verified against vendor sources in this pass (budget); the page's claims about them are unverified.
- No search result surfaced a product at "harness.design"; I could not confirm it exists as a product or what it does.

## For the leading tools, what concrete features exist for real component handling and manufacturing documentation?

### Takeaway
The dedicated tools (Capital, E3.series, RapidHarness, Arcadia) all model the connector as a housing with per-cavity terminals, seals and plugs chosen automatically from wire size, and derive 1:1 formboards, BOM, wire/cut lists and bundle diameters from one data model. The heavy suites add 150 % variant handling, MCAD flattening and machine/tester exports; Altium and WireViz are lighter and stop short of manufacturing engineering.

### Cited Findings

Siemens Capital Harness Designer (enterprise)
- Part selection routines "automatically add wires, multicores, terminals, seals, cavity plugs, tapes, tubes, heat-shrink sleeves" to build a full manufacturing BOM. — [Siemens](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer/)
- Calculates manufacturing wire lengths, bundle diameters, optimised splice positions, taping quantities and harness weight. — [Siemens](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer/)
- Configurable design rule checks; "design merge" brings MCAD/other-tool changes in without overwriting locally mastered detail, governed by "change policies". — [Siemens](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer/)
- Options & Variants: several variants from one 150 % design with a BOM compiled per variant; graphical and tabular difference reports, version management, build lists; styling templates re-render the same design to different customer/supplier drawing standards. — [Siemens](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer/)
- Offered as SaaS through Capital X. A "Modular" edition adds KSK (customer-specific harness) support. — [Siemens](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer/); [Siemens Modular](https://www.siemens.com/en-gb/products/capital/offerings/wiring-harness-designer-modular/) (latter from search summary)
- Capital Harness Designer LD is built on KBL and makes full-scale formboard drawings; Capital Harness Costing LD reads KBL/HCV files and computes assembly labour time, material quantities, cost and price. — [Siemens LD](https://plm.sw.siemens.com/en-US/capital/products/capital-wiring-harness-designer-ld/); [Siemens Costing LD](https://plm.sw.siemens.com/en-US/capital/products/capital-wiring-harness-costing-ld) (from search summaries)

Siemens Capital Harness Designer Essentials (the entry tier; the VeSys line)
- "Automated parts selector that automatically configures and selects terminals, seals and wires", with allowances for add-ons and knock-offs. — [Siemens Essentials](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer-essentials)
- Harness and formboard drawn non-scaled or full-size; automatic connector, wire and splice tables; wire length calculation includes terminal/connector add-on and knock-off values and can be back-annotated. — [Siemens Essentials](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer-essentials)
- Generates manufacturing reports "including bills of materials (BOMs) and cutting lists" from the drawing; imports wires, connectors and splices from the wiring-design tool; MCAD integration; built-in component and symbol libraries. — [Siemens Essentials](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer-essentials)

Zuken E3.series (E3.cable, E3.formboard, Harness Builder)
- Mating connectors added automatically; pin terminals chosen by wire size ("wire-size-driven selection"); seals, caps, boots, backshells and other accessories selected from the chosen components; MIL-spec connector add-on. — [Zuken E3.cable](https://www.zuken.com/us/product/e3series/electrical-cable-design/)
- Shields, twisted pairs and overbraids are managed objects. — [Zuken E3.cable](https://www.zuken.com/us/product/e3series/electrical-cable-design/)
- E3.formboard: 1:1 or scaled drawings, automatic bundle and segment diameter calculation, tables that update automatically. — [Zuken E3.cable](https://www.zuken.com/us/product/e3series/electrical-cable-design/)
- Checks: design rule checks in E3.schematic, E3.WiringChecks for wire sizing, E3.eCheck functional circuit analysis. — [Zuken E3.cable](https://www.zuken.com/us/product/e3series/electrical-cable-design/)
- MCAD: E3.3DRoutingBridge to "all major MCAD systems", E3.3DTransformer (3D MCAD to E/E topology), E3.HarnessFlattening (3D harness to manufacturing layout). — [Zuken E3.cable](https://www.zuken.com/us/product/e3series/electrical-cable-design/)
- Variants: DS-E3 produces a 100 % BOM from a 150 % BOM. Library: Zuken Component Cloud of validated parts. — [Zuken E3.cable](https://www.zuken.com/us/product/e3series/electrical-cable-design/)
- Import of connectivity or PCB pinouts from Excel/CSV with column mapping; configurable DWG/DXF import/export; open API; free E3.viewer. — [Zuken E3.cable](https://www.zuken.com/us/product/e3series/electrical-cable-design/); [Zuken FAQ](https://www.zuken.com/us/e3series-faq/)
- Harness Builder 2026: Cost Estimator with live TrustedParts.com data (cost, labour, availability, lifecycle risk); Komax 4Wire CAO CSV export; new Weetech tester export; KM Digitech cut/strip export; connection-line thickness tied to bundle diameter; one-click splice table update; weight estimator per sheet; option to include bundle jacket diameters in segment diameter. — [Zuken blog](https://www.zuken.com/us/blog/harness-builder-2026-new-features-to-accelerate-wire-harness-manufacturing/)

EPLAN Harness proD
- Harness is designed in 3D on the mechanical model, then an automated step turns it into a flat production drawing; documentation for harness production and preconfigured cable assemblies; API; link to Electric P8; on-premises or Azure cloud. — [EPLAN](https://www.eplan.com/de-en/products/eplan-harness-prod)
- The nailboard is a 2D drawing "usually 1:1" produced by flattening the 3D harness; a separate cable drawing environment exists. — [EPLAN help glossary](https://www.eplan.help/en-us/Infoportal/Content/Harness/2024/Content/htm/NLB_Nailboard_Environment.htm) (from search summary)
- DXF export/re-import exists (2026 Update 1 release notes fix a DXF text-alignment issue); wires and cables can be exported as 3D solids since 2.9 SP3 (older). — [EPLAN release notes](https://www.eplan.help/en-US/Infoportal/Content/htm/portal_rel_notes_harness.htm)

RapidHarness
- Connectors carry contacts, wire seals, sealing plugs, backshells, boots and named cavities; pigtail connectors with pre-wired leads; "Design Configurations" attach related contacts, seals, backshells and tools automatically. — [RapidHarness](https://rapidharness.com/)
- Splices as first-class parts: cavities, ferrules, ring/spade/quick-connect terminals, plus inline diodes and resistors. — [RapidHarness](https://rapidharness.com/)
- Cables with shields, drain wires and twisted pairs; AWG or mm² incl. custom sizes. — [RapidHarness](https://rapidharness.com/)
- Bundle diameters computed from contents; coverings (sleeving, braid, tape) checked for fit. — [RapidHarness](https://rapidharness.com/)
- Wire length includes connector insertion depth and backshell entry length; strip lengths, per-connection extra length, loopback length. — [RapidHarness](https://rapidharness.com/)
- Outputs: to-scale 1:1 formboard, BOM (editable, aggregated across systems), wiring/connection tables, cut lists, tools list (crimp tools, fixtures), bundle label lists, revision tables, system-level netlist; export PDF and Excel only. — [RapidHarness](https://rapidharness.com/)
- Library of "95+ million parts"; generic placeholders replaceable later; approved alternates; where-used. Rule Checker; Excel import of from-to lists and ICD pin lists. — [RapidHarness](https://rapidharness.com/)
- Windows desktop app with cloud storage and version history; no CAD/ERP/PLM integrations listed. — [RapidHarness](https://rapidharness.com/)

Cadonix Arcadia
- Automatic selection of terminals, seals and sleeves from an integrated parts database; cavity parts and coverings added automatically, claimed to follow IPC-620; validation against IPC and SAE standards. — [Cadonix](https://www.cadonix.com/arcadia-harness/)
- Harness from a from-to list or directly from the schematic with bidirectional sync and a traffic-light discrepancy display; splice illustration and balancing; design rule checks; variant management, markup/redlining (Professional). — [Cadonix](https://www.cadonix.com/arcadia-harness/)
- Layout from MCAD data with flattening; 3D geometry import (Professional). — [Cadonix](https://www.cadonix.com/arcadia-harness/)
- Outputs PDF and CSV; wire lists, BOM, labour-cost reports; scripts for third-party test equipment; Arcadia Quote; ERP/PLM/shop-floor integration. — [Cadonix](https://www.cadonix.com/arcadia-harness/)
- Browser-based; "Generate 1:1 formboards, manufacturing documentation and output to testing systems"; formboard tool exists since v1.1 (Nov 2014, older). May 2026: "Cadonix AI" and smartBuild digital assembly aids announced. — [Caresoft/Arcadia](https://www.caresoftglobal.com/arcadia/); [Power Systems Design 2014](https://www.powersystemsdesign.com/articles/cadonix-adds-formboard-tool-and-back-annotation-in-arcadia-1-1/95/8181); [press release](https://technode.global/prnasia/cadonix-launches-cadonix-ai-to-transform-wire-harness-design-to-manufacturing-workflows/) (search summaries)

Altium Designer harness design (docs imagery labelled AD25)
- Project documents: wiring diagram (*.WirDoc), layout drawing (*.LdrDoc), ActiveBOM (*.BomDoc), Draftsman manufacturing drawing (*.HarDwf), OutJob. — [Altium docs](https://www.altium.com/documentation/altium-designer/harness-design)
- Objects: connectors, splices, taps, connection points, no-connects, wires, cables, harness bundles, layout labels, coverings. Cavities and crimps are assigned per connector on Cavities/Crimps tabs. — [Altium docs](https://www.altium.com/documentation/altium-designer/harness-design); [Altium wiring diagram docs](https://www.altium.com/documentation/altium-designer/harness-wiring-diagram)
- BOM lists connector sub-parts, splice parts, cavities, labels, coverings, and wires/cables with summed lengths; manufacturing drawing holds BOM table, wiring list, per-connector connection tables, callouts, dimensions with tolerances. — [Altium docs](https://www.altium.com/documentation/altium-designer/harness-design)
- "Validate Harness Project" checks, e.g. "Unspecified connector cavities - no part choice for active pins"; connectivity can be inherited from a multi-board project. — [Altium docs](https://www.altium.com/documentation/altium-designer/harness-design)

SOLIDWORKS Electrical
- Electrical 3D auto-routes harness wires/cables (splines or straight lines); Flatten Route is a separate step; "Manufacture" style unfolds to scale inside a formboard boundary; not available for ribbon cables. — [SOLIDWORKS help 2024](https://help.solidworks.com/2024/English/swelec/r_swelec_route_harness.htm); [SOLIDWORKS flattening help](https://help.solidworks.com/2019/English/SolidWorks/sldpiping/c_flattening_route.htm) (search summaries; 2019-2024 help, older)

WireViz (open source)
- YAML text input; connectors (type, subtype, pin labels), cables (gauge, length, colour code, wire count, shield), connection lists; outputs GraphViz .gv, SVG, PNG, HTML and a TSV BOM; IEC 60757, DIN 47100, 25-pair, TIA/EIA-568 colour codes; AWG/mm² conversion; GPL-3.0; self-described as "very much a work in progress" and not meant for complete system wiring. — [WireViz GitHub](https://github.com/wireviz/WireViz)

Plain AutoCAD
- No native harness topology; wire lists and MBOM need external tools (per the ranking page itself). — [Worldmetrics](https://worldmetrics.org/best/harness-drawing-software/)

### Inferences
- Common data model across the serious tools: connector occurrence = housing part + per-cavity (terminal, wire seal or cavity plug) + accessories (backshell, boot, cap); the terminal/seal choice is a lookup keyed on housing family and wire cross-section/insulation diameter. Siemens, Zuken, Arcadia and RapidHarness all describe this in almost the same words.
- Wire length is not just path length: Siemens ("add-on/knock-off") and RapidHarness (insertion depth, backshell entry, strip length) both add per-end corrections. Any credible tool needs per-terminal/per-connector length offsets.
- Splices are treated as parts with their own BOM line and a position on a bundle; Capital optimises their position, Arcadia "balances" them, Zuken keeps splice tables.
- WireViz produces a logical pin-to-pin diagram and BOM, with no geometry, so it cannot produce a formboard, bundle diameters or cut lists with length corrections.
- Altium's harness editor covers documentation (cavities, crimps, coverings, lengths, BOM) but the docs page shows no automatic terminal/seal selection, bundle-diameter calculation or machine export; it is positioned as an extension of PCB multi-board design.

### Gaps
- KBL/VEC/DSI support: confirmed only for Siemens Capital "LD" products (KBL, HCV). Vendor pages read for E3.series, EPLAN Harness proD, Arcadia, RapidHarness and Altium did not mention KBL, VEC or DSI. These formats are widely believed to be supported by E3.series and EPLAN, but I found no primary page stating it in this pass.
- STEP/JT/native MCAD import lists: no vendor page read gave a format list; EPLAN's performance description PDF returned 404.
- EPLAN Harness proD detail (terminals, seals, cavity plugs, splices, surface protection, cut lists, bend-radius checks) is not on the product page; needs the eplan.help manual.
- Capital's formboard, tester/machine outputs and named MCAD bridges (NX, CATIA, Creo) were not on the page read.
- SOLIDWORKS Electrical and AutoCAD Electrical: no evidence found of automatic terminal/seal selection; AutoCAD Electrical was not researched at vendor level.
- WireViz current version/release date not shown on the repo page as read; splice/ferrule and additional-component syntax not confirmed.
- Arcadia cutting-machine (Komax) and Cirris tester formats not confirmed by name.

## Which features are table stakes and which are differentiators?

### Takeaway
Table stakes: cavity-level connector modelling with terminals/seals, wires and multicore/shielded cables, splices, coverings, automatic BOM, wire list, cut list and a 1:1 formboard, plus a rule checker and Excel/PDF exchange. Differentiators: automatic part selection by wire size, 150 % variants, MCAD flattening, standardised exchange (KBL), machine/tester exports, costing and collaboration model.

### Cited Findings
- Present in every dedicated tool verified: per-cavity terminals and seals/plugs — [Siemens](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer/); [Zuken](https://www.zuken.com/us/product/e3series/electrical-cable-design/); [RapidHarness](https://rapidharness.com/); [Cadonix](https://www.cadonix.com/arcadia-harness/); [Altium](https://www.altium.com/documentation/altium-designer/harness-wiring-diagram)
- 1:1 / full-scale formboard in every dedicated tool — [Siemens Essentials](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer-essentials); [Zuken](https://www.zuken.com/us/product/e3series/electrical-cable-design/); [RapidHarness](https://rapidharness.com/); [Caresoft/Arcadia](https://www.caresoftglobal.com/arcadia/); [EPLAN help](https://www.eplan.help/en-us/Infoportal/Content/Harness/2024/Content/htm/NLB_Nailboard_Environment.htm)
- BOM plus wire/cut lists generated from the design in all of them — [Siemens Essentials](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer-essentials); [RapidHarness](https://rapidharness.com/); [Cadonix](https://www.cadonix.com/arcadia-harness/); [Altium](https://www.altium.com/documentation/altium-designer/harness-design)
- Bundle diameter calculation: Capital, E3.formboard, RapidHarness — [Siemens](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer/); [Zuken](https://www.zuken.com/us/product/e3series/electrical-cable-design/); [RapidHarness](https://rapidharness.com/)
- Design rule checker: Capital, E3, RapidHarness, Arcadia, Altium — same sources as above.
- Differentiator, automatic terminal/seal selection: Capital, E3, Arcadia; RapidHarness does it via saved "Design Configurations". — [Siemens](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer/); [Zuken](https://www.zuken.com/us/product/e3series/electrical-cable-design/); [Cadonix](https://www.cadonix.com/arcadia-harness/); [RapidHarness](https://rapidharness.com/)
- Differentiator, 150 % variant designs: Capital (O&V), E3 (DS-E3), Arcadia Professional. — [Siemens](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer/); [Zuken](https://www.zuken.com/us/product/e3series/electrical-cable-design/); [Cadonix](https://www.cadonix.com/arcadia-harness/)
- Differentiator, 3D/MCAD flattening: EPLAN Harness proD (3D-first), E3 (3DTransformer/HarnessFlattening), Capital (design merge), Arcadia Professional, SOLIDWORKS Electrical 3D; RapidHarness lists none. — [EPLAN](https://www.eplan.com/de-en/products/eplan-harness-prod); [Zuken](https://www.zuken.com/us/product/e3series/electrical-cable-design/); [RapidHarness](https://rapidharness.com/)
- Differentiator, machine and tester exports: Zuken Harness Builder (Komax, KM Digitech, Weetech); Arcadia (test-equipment scripts). — [Zuken blog](https://www.zuken.com/us/blog/harness-builder-2026-new-features-to-accelerate-wire-harness-manufacturing/); [Cadonix](https://www.cadonix.com/arcadia-harness/)
- Differentiator, costing/quoting: Zuken Cost Estimator, Arcadia Quote, Capital Harness Costing LD. — [Zuken blog](https://www.zuken.com/us/blog/harness-builder-2026-new-features-to-accelerate-wire-harness-manufacturing/); [Cadonix](https://www.cadonix.com/arcadia-harness/); [Siemens Costing LD](https://plm.sw.siemens.com/en-US/capital/products/capital-wiring-harness-costing-ld)
- Differentiator, optimisation calculations: splice position, taping quantity, harness weight (Capital); weight estimator (Zuken); covering fit check (RapidHarness). — [Siemens](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer/); [Zuken blog](https://www.zuken.com/us/blog/harness-builder-2026-new-features-to-accelerate-wire-harness-manufacturing/); [RapidHarness](https://rapidharness.com/)

### Inferences
- The low-end tools exchange data through Excel/CSV/PDF only (RapidHarness explicitly; WireViz TSV); standard harness formats (KBL and successors) appear only in the automotive-oriented enterprise tier. An open tool that reads/writes KBL or VEC and also Excel would sit between the two tiers.
- Things no verified low-cost tool offers: machine/tester exports, 150 % variants, MCAD flattening. Things even the cheapest dedicated tool offers: seals, cavity plugs, backshells, length corrections, covering fit, tools list.
- Part-library scale is a selling point (RapidHarness "95+ million parts", Zuken Component Cloud); library content, not drawing, is a large share of the practical value.

### Gaps
- No independent, hands-on comparative review was found; the comparison above is assembled from vendor claims.
- User-reported weaknesses (performance, library quality, learning curve) were not researched; forum threads on HP Academy exist but were not opened.

## What are typical price points and licence models?

### Takeaway
Only RapidHarness and Siemens' Essentials tier publish prices: about USD 2,200-3,000 per user-year and about EUR 7,650 per floating seat-year respectively; everything else is quote-only subscription or module-based licensing. WireViz is free (GPL-3.0).

### Cited Findings
- RapidHarness individual: Free (5 designs, 30 connections per harness); Standard USD 219/month or 2,199/year (500 connections per harness); Professional USD 299/month or 2,999/year (5,000 connections). Team (5 users, annual only): Standard USD 6,599/year, Professional USD 8,999/year. Per-user, not shareable; cancelled plans keep read-only access. — [RapidHarness pricing](https://rapidharness.com/pricing)
- Capital Harness Designer Essentials: EUR 7,646.68 for 1 year, EUR 22,940.05 for 3 years, per floating licence, subscription, sold online (quantity limit 50). — [Siemens Essentials](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer-essentials)
- Full Capital Harness Designer: "Contact us for sales and pricing information"; SaaS option via Capital X. — [Siemens](https://www.siemens.com/en-us/products/capital/offerings/wiring-harness-designer/)
- E3.series: no published price; depends on modules and licence duration, geography and access model; quotes on request. — [Zuken FAQ](https://www.zuken.com/us/e3series-faq/)
- EPLAN Harness proD: subscription with 12- to 36-month terms, single-user or concurrent-user, packaged with expansion modules; no price published. — [EPLAN](https://www.eplan.com/de-en/products/eplan-harness-prod)
- Arcadia: Essentials tier is a named-user licence sold monthly or annually, limited to 50 harnesses, 1,000 connections, 75 sheets, no collaboration; Professional is floating, unlimited, custom-priced. — [Cadonix](https://www.cadonix.com/arcadia-harness/)
- Anecdotal: a forum user reported Arcadia Harness Express at about USD 3,000/year (undated, older) and another called it similar to RapidHarness. — [HP Academy forum](https://www.hpacademy.com/forum/efi-wiring-fundamentals/show/anyone-use-cadonix-arcadia-harness-express/) (search summary)
- Altium harness design is a capability inside an Altium Designer subscription tier (Develop, Agile Teams, Agile Enterprise, or active term licence), not a separate product. — [Altium docs](https://www.altium.com/documentation/altium-designer/harness-design)
- WireViz: GPL-3.0, free. — [WireViz GitHub](https://github.com/wireviz/WireViz)

### Inferences
- Three price bands: free/open (WireViz, RapidHarness free tier with hard size caps); about USD 2-3k per named user-year for self-serve cloud tools; roughly EUR 7-8k per floating seat-year at the entry of the enterprise tier, with the full enterprise suites above that and quote-only.
- Subscription has displaced perpetual licensing at every vendor checked; low-end tools limit by design size (connections, harness count, sheets), enterprise tools limit by module.

### Gaps
- No list prices for full Capital, E3.series, EPLAN Harness proD, Arcadia (either tier), SOLIDWORKS Electrical, AutoCAD Electrical, See Electrical, WSCAD, CATIA or HarnWare. Third-party listings (Capterra "from EUR 90/month" for E3.series, AWS Marketplace "USD 1") are unreliable and were not used.
- Whether the Siemens Essentials price includes the wiring-design (schematic) companion product is not stated.
