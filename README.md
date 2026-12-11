# **FUCK THE GATEKEEPERS**

---

# EDC17CP09 Master XDF Library

Open TunerPro XDF definition library and standalone generator tooling for BMW Bosch **EDC17CP09** (Infineon TC1796, DDE73 / DDE73a) diesel ECUs.

## Disclaimer and Policy

- **Work in progress:** Definitions are currently at `v2.5` (CORE + full editions) and under active refinement. Every A2L entry includes its confidence tier (`verified`, `bracketed`, `gap-aligned`, or `sibling-matched`); non-A2L legacy tables are separated into their own category.
- **No liability / use at your own risk:** We assume no liability for any damage to your ECU, engine, drivetrain, or vehicle. Use these files strictly at your own risk.
- **Verify before flashing:** Always verify table addresses, axis values, units, and data against your own stock flash read before making any edits, and ensure valid Bosch checksums before flashing.
- **No tuning or emissions removal support:** We will not help with any tuning or emissions removal. Requests for tunes, file editing, DPF/EGR/SCR/AdBlue deletes, or emissions bypasses will not be answered.
- **No binary or proprietary files:** No ECU dumps, ROMs, HEX images, or proprietary Bosch A2L/DAMOS files are stored in this repository. Only open TunerPro XDF definitions, documentation, and Python tooling are included.

## Repository Layout

The repository root contains:

- `README.md` — library overview, policy, and SW compatibility index
- [`LICENSE`](./LICENSE) — Dual Copyleft license overview & third-party copyright/trademark notice (`tools/` under [`GPL-3.0`](./tools/LICENSE); XDFs, translations & docs under [`CC BY-SA 4.0`](./LICENSE-DATA))
- [`evidence/`](./evidence/) — one CSV per SW: every table/constant, whether it is in CORE or research-only, and why
- [`tools/`](./tools/) — standalone stdlib Python locator (`edc17_locator/locate.py`) and strict validator (`validate_xdf.py`) to build and verify an XDF for any EDC17CP09 SW binary using your own Bosch A2L + HEX reference
- One folder per supported software version, containing:
  - The TunerPro definition files: `..._CORE_v2.5.xdf` (**start here**), `..._v2.5.xdf` (full, regrouped) and the original `..._v2.1.xdf` (or `v1.0`) kept for reference
  - A per-version `README.md` listing compatible hardware/software IDs, covered vehicles, changelog, and the complete index of every table and constant

All XDF definitions target the **2 MB internal PFlash** (`0x000000`–`0x1FFFFF`) inside the calibration region (`0x180000`–`0x1FE900`), covering **24,910 tables + 88,925 constants = 113,835 definitions in the full v2.5 edition** (CORE editions are smaller) across 21 definitions (15 E/F-series SWs + 6 unified F-series `V8T8` layouts covering all 25 PSdZData variants) (v2.1 files: `0` validator errors; see the per-tier accuracy note below).

## Available Definitions (`v2.5`; counts are the full edition, CORE counts in each folder's README)

| Software ID (SW) | Bosch HW | Engine | Vehicles | Tables | Constants | Version | Folder |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | :--- |
| `1037550612` | `0281032045` | M57D30T2 / M57TU2 | BMW X5 xDrive35d (E70, North America / US, 2009-2013, AT); BMW 335d (E90, North America / US, 2009-2011, AT/MT variants in SP-Daten) | 1,343 | 4,253 | v2.5 (CORE 644) | [SW1037550612_E70-E90_M57TU2](./SW1037550612_E70-E90_M57TU2/) |
| `1037550611` | `0281032049` | M57D30T2 / M57TU2 | BMW X5 xDrive35d (E70, North America / US, MY2013, AT) | 1,326 | 4,278 | v2.5 (CORE 627) | [SW1037550611_E70_M57TU2](./SW1037550611_E70_M57TU2/) |
| `1037523267` | `0281019393` | M57D30T2-US | BMW X5 xDrive35d (E70, North America / US, 2012-2013, AT) | 1,328 | 4,254 | v2.5 (CORE 640) | [SW1037523267_E70_M57TU2](./SW1037523267_E70_M57TU2/) |
| `1037516282` | `0281018496` | M57D30T2-US | BMW X5 xDrive35d (E70, North America / US, 2011, AT); BMW 335d (E90, North America / US, 2011, AT) | 1,343 | 4,313 | v2.5 (CORE 639) | [SW1037516282_E70-E90_M57TU2](./SW1037516282_E70-E90_M57TU2/) |
| `1037513589` | `0281017487` | M57D30T2-US | BMW X5 xDrive35d (E70, North America / US, 2010-2011, AT) | 1,336 | 4,363 | v2.5 (CORE 637) | [SW1037513589_E70_M57TU2](./SW1037513589_E70_M57TU2/) |
| `1037513590` | `0281017967` | M57TU2-US | BMW X5 xDrive35d (E70, North America / US, 2010-2011, AT) | 1,376 | 4,453 | v2.5 (CORE 640) | [SW1037513590_E70_M57TU2](./SW1037513590_E70_M57TU2/) |
| `1037399047` | `0281014728` | M57TU2-US | BMW 335d (E90, North America / US, 2009, AT) | 1,390 | 4,600 | v2.5 (CORE 648) | [SW1037399047_E90_M57TU2](./SW1037399047_E90_M57TU2/) |
| `1037397456` | `0281014726` | N57D30O0 / N57DoL | BMW 330d (E90/E91/E92/E93, ECE, EU5, 2008-2009, 2WD, AT/MT); BMW 330xd (E90/E91/E92, ECE, EU5, 2008-2009, 4WD, AT/MT) | 1,175 | 4,468 | v2.5 (CORE 488) | [SW1037397456_E90_N57](./SW1037397456_E90_N57/) |
| `1037504248` | `0281016838` | N57D30O0 / N57D30U0 | BMW 330d / 330xd (E90/E91/E92/E93, ECE, EU3/EU5, 2011, 2WD/4WD, AT/MT); BMW 325d (E90/E91/E92/E93, ECE, EU5, 2011, 2WD, AT/MT) | 1,128 | 4,280 | v2.5 (CORE 507) | [SW1037504248_E90_N57](./SW1037504248_E90_N57/) |
| `1037504249` | `0281016840` | N57D30O0 / N57DoL | BMW 330d (E90/E91/E92/E93, ECE, EU6 BluePerformance, 2011, 2WD, MT) | 1,111 | 4,217 | v2.5 (CORE 511) | [SW1037504249_E90_N57](./SW1037504249_E90_N57/) |
| `1037504251` | `0281016844` | N57D30O0 / N57DoL | BMW 330d (E90/E91/E92/E93, ECE, EU6 BluePerformance NL, 2011, 2WD, MT) | 1,111 | 4,217 | v2.5 (CORE 511) | [SW1037504251_E90_N57](./SW1037504251_E90_N57/) |
| `1037504257` | `0281016842` | N57D30O0 / N57D30U0 | BMW 330d / 330xd (E90/E91/E92/E93, ECE, EU3/EU5 NL, 2011, 2WD/4WD, AT/MT); BMW 325d (E90/E91/E92/E93, ECE, EU5 NL, 2011, 2WD, AT/MT) | 1,128 | 4,280 | v2.5 (CORE 507) | [SW1037504257_E90_N57](./SW1037504257_E90_N57/) |
| `1037397572` | `0281014727` | N57D30O0 | BMW 730d / 730Ld (F01/F02, ECE, DDE73a, 2008-2010, AT) | 1,115 | 4,096 | v2.5 (CORE 499) | [SW1037397572_F01_N57](./SW1037397572_F01_N57/) |
| `1037504982` | `DDE73a` | N57D30O0 | BMW 530d Gran Turismo (F07, ECE, EU5, `V8SS` / `O_78SS-00000C40-052`, 2009-2011, AT) | 1,097 | 4,116 | v2.5 (CORE 470) | [SW1037504982_F07_N57](./SW1037504982_F07_N57/) |
| `1037514074` | `DDE73a (unlisted)` | N57D30O0 | BMW 530d Gran Turismo (F07, ECE, DDE73a, 2009-2011, AT) | 1,101 | 4,135 | v2.5 (CORE 486) | [SW1037514074_F07_N57](./SW1037514074_F07_N57/) |
| `O_78T8-0000063E-062` | `DDE73a` | N57D30O0 (EU5) | BMW 730d / 730Ld (F01/F02, ECE, EU5, 2008-2012, RWD, AT — LHD, RHD, Kaltland/SA842/S843, Belgium, AGDneu) (9 SWFL variants) | 1,091 | 4,120 | v2.5 (CORE 484) | [V8T8_SWFL0000063E_F01_N57OL_EU5](./V8T8_SWFL0000063E_F01_N57OL_EU5/) |
| `O_78T8-00000640-064` | `DDE73a` | N57D30O0 (EU3) | BMW 730d / 730Ld (F01/F02, EU3 / Thailand CKD 160 kW, 2008-2012, RWD, AT) (4 SWFL variants) | 1,092 | 4,109 | v2.5 (CORE 470) | [V8T8_SWFL00000640_F01_N57OL_EU3](./V8T8_SWFL00000640_F01_N57OL_EU3/) |
| `O_78T8-00000736-022` | `DDE73a` | N57D30O0 (EU5) | BMW 530d Gran Turismo / 530d xDrive GT (F07, ECE, EU5, 2009-2012, RWD/AWD, AT — LHD, RHD, Kaltland) (5 SWFL variants) | 1,091 | 4,137 | v2.5 (CORE 476) | [V8T8_SWFL00000736_F07_N57OL_EU5](./V8T8_SWFL00000736_F07_N57OL_EU5/) |
| `O_78T8-00000BA7-026` | `DDE73a` | N57D30O0 (EU3) | BMW 530d Gran Turismo (F07, EU3 Export, 2009-2012, RWD, AT) (1 SWFL variant) | 1,089 | 4,126 | v2.5 (CORE 463) | [V8T8_SWFL00000BA7_F07_N57OL_EU3](./V8T8_SWFL00000BA7_F07_N57OL_EU3/) |
| `O_78T8-00000642-012` | `DDE73a` | N57D30T0 (Twin-Turbo) | BMW 740d / 740d xDrive (F01/F02, ECE, EU5, 2009-2012, RWD/AWD, AT — LHD & RHD) (3 SWFL variants) | 1,068 | 4,062 | v2.5 (CORE 448) | [V8T8_SWFL00000642_F01_N57TL](./V8T8_SWFL00000642_F01_N57TL/) |
| `O_78T8-00000738-012` | `DDE73a` | N57D30T0 (Twin-Turbo) | BMW 535d Gran Turismo / 535d xDrive GT (F07, ECE, EU5, 2010-2012, RWD/AWD, AT — LHD & RHD) (3 SWFL variants) | 1,071 | 4,048 | v2.5 (CORE 445) | [V8T8_SWFL00000738_F07_N57TL](./V8T8_SWFL00000738_F07_N57TL/) |

## Index counts per XDF file

Definitions (tables / constants) in every XDF. CORE = passes the stock-bin checks; Full = everything located, regrouped; Original = previous unsorted release.

| SW folder | CORE tables | CORE constants | Full tables | Full constants | Original tables | Original constants |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| [SW1037397456_E90_N57](./SW1037397456_E90_N57/) | 488 | 3,750 | 1,175 | 4,468 | 1,165 | 4,468 |
| [SW1037397572_F01_N57](./SW1037397572_F01_N57/) | 499 | 3,415 | 1,115 | 4,096 | 1,086 | 4,096 |
| [SW1037399047_E90_M57TU2](./SW1037399047_E90_M57TU2/) | 648 | 3,896 | 1,390 | 4,600 | 1,387 | 4,600 |
| [SW1037504248_E90_N57](./SW1037504248_E90_N57/) | 507 | 3,616 | 1,128 | 4,280 | 1,099 | 4,280 |
| [SW1037504249_E90_N57](./SW1037504249_E90_N57/) | 511 | 3,559 | 1,111 | 4,217 | 1,076 | 4,217 |
| [SW1037504251_E90_N57](./SW1037504251_E90_N57/) | 511 | 3,559 | 1,111 | 4,217 | 1,076 | 4,217 |
| [SW1037504257_E90_N57](./SW1037504257_E90_N57/) | 507 | 3,616 | 1,128 | 4,280 | 1,099 | 4,280 |
| [SW1037504982_F07_N57](./SW1037504982_F07_N57/) | 470 | 3,430 | 1,097 | 4,116 | 1,076 | 4,116 |
| [SW1037513589_E70_M57TU2](./SW1037513589_E70_M57TU2/) | 637 | 3,629 | 1,336 | 4,363 | 1,331 | 4,363 |
| [SW1037513590_E70_M57TU2](./SW1037513590_E70_M57TU2/) | 640 | 3,719 | 1,376 | 4,453 | 1,372 | 4,453 |
| [SW1037514074_F07_N57](./SW1037514074_F07_N57/) | 486 | 3,433 | 1,101 | 4,135 | 1,074 | 4,135 |
| [SW1037516282_E70-E90_M57TU2](./SW1037516282_E70-E90_M57TU2/) | 639 | 3,595 | 1,343 | 4,313 | 1,338 | 4,313 |
| [SW1037523267_E70_M57TU2](./SW1037523267_E70_M57TU2/) | 640 | 3,561 | 1,328 | 4,254 | 1,323 | 4,254 |
| [SW1037550611_E70_M57TU2](./SW1037550611_E70_M57TU2/) | 627 | 3,456 | 1,326 | 4,278 | 1,323 | 4,278 |
| [SW1037550612_E70-E90_M57TU2](./SW1037550612_E70-E90_M57TU2/) | 644 | 3,561 | 1,343 | 4,253 | 1,338 | 4,253 |
| [V8T8_SWFL0000063E_F01_N57OL_EU5](./V8T8_SWFL0000063E_F01_N57OL_EU5/) | 484 | 3,430 | 1,091 | 4,120 | 1,059 | 4,120 |
| [V8T8_SWFL00000640_F01_N57OL_EU3](./V8T8_SWFL00000640_F01_N57OL_EU3/) | 470 | 3,421 | 1,092 | 4,109 | 1,060 | 4,109 |
| [V8T8_SWFL00000642_F01_N57TL](./V8T8_SWFL00000642_F01_N57TL/) | 448 | 3,365 | 1,068 | 4,062 | 1,065 | 4,062 |
| [V8T8_SWFL00000736_F07_N57OL_EU5](./V8T8_SWFL00000736_F07_N57OL_EU5/) | 476 | 3,435 | 1,091 | 4,137 | 1,061 | 4,137 |
| [V8T8_SWFL00000738_F07_N57TL](./V8T8_SWFL00000738_F07_N57TL/) | 445 | 3,343 | 1,071 | 4,048 | 1,068 | 4,048 |
| [V8T8_SWFL00000BA7_F07_N57OL_EU3](./V8T8_SWFL00000BA7_F07_N57OL_EU3/) | 463 | 3,426 | 1,089 | 4,126 | 1,059 | 4,126 |

Every per-SW `README.md` repeats these counts for its own folder and lists every table and constant of the full v2.5 file. `tools/README.md` and `tools/edc17_locator/README.md` document scripts and have no definition index.

## Which file should I open?

| Edition | File | What it is |
| :--- | :--- | :--- |
| **CORE** (recommended) | `*_CORE_v2.5.xdf` | Only entries that pass checks against that SW's stock calibration: verified placement, values inside the Bosch A2L limits, not blank/flat, axes in order, not larger than the A2L allows. Roughly 470-640 tables per SW. Passing means *plausible*, not proven used - always verify. |
| **Full / research** | `*_v2.5.xdf` | Everything the locator found (~1,050-1,400 tables + ~4,000 constants), regrouped into 30 function-based folders with readable names. Symbol, function and confidence tier are in each description; suspect entries carry a `Size check: SUSPECT` note. |
| **Original** | `*_v2.1.xdf` / `v1.0` | Unchanged previous release, kept for reference. |

Why two editions: the full set contains many blank, disabled or mislabelled entries (about a third of all tables hold a single value in the stock file). `evidence/` shows the reason for each decision. Maps confirmed by an independent map finder or a confirmed sibling SW are added (`Confidence: confirmed-external` / `confirmed-sibling`, scaling copied from a same-kind map and marked unverified). Corrections reported by users take precedence over the automatic labels - v2.5 fixes the exhaust-backpressure torque limiter (`EngDem_trqLimPDiff_MAP`), which earlier releases labelled `ETCtl_qPoI1Min_MAP` on the N57 builds (thanks to Glen B Wilding and Ellis Preston for the reports).

## Notes on Coverage & Exclusions

- **Included:** Inline and shared-axis `MAP` and `CURVE` tables, `VAL_BLK` arrays, standalone `AXIS_PTS` (`{shared axis}`), `VALUE` scalar constants, plus verified non-overlapping `DFES` / legacy tables.
- **Excluded from XDF:** Per-DTC Bosch A2L arrays (`DFES_*`, `DFC_*`, `DINH_*`, `DDRC_*`, `DSCHED_*` — slot counts differ between builds) and `FLOAT32_IEEE` parameters (reported in `edc17_locator`'s findings workbook only).
- **Accuracy by confidence tier:** `0` validator errors means the files are structurally sound (bounds, alignment, headers, axes, overlaps), not that every name is on the right table. Measured on the 14 factory bins with `edc17_locator`'s independent checks: `verified` ~98.4%, `bracketed` ~93% (89–92% on N57), `gap-aligned` ~94%, `sibling-matched` ~98.7% (hold-out). Treat lower tiers with more care and always verify against your own read.
- **Identical-copy series:** Byte-for-byte identical series tables (e.g. `IVCtl_uSetPress*`) are tagged `{copy order unconfirmed}`.
- **Stock-bin checks (v2.5):** CORE and the `Size check` notes come from comparing each entry with its stock bin and the Bosch A2L limits (`tools/tier_xdf.py`). Real values outside the A2L range, flat tables and oversize placements are signs of a mislabelled or mis-scaled entry; they stay in the full edition with the reason recorded in `evidence/`. These checks cannot prove a map is used by the ECU.
- **Translations:** English names/descriptions are applied where verified in `tools/a2l_translations_en.json`; remaining entries retain their original Bosch A2L descriptions.

## Basic Usage

1. Read your ECU's 2 MB internal PFlash (`TC1796`) and confirm your exact Bosch SW number (`1037xxxxxx`).
2. Open the matching `_CORE_v2.5.xdf` file in **TunerPro** (use the full `_v2.5.xdf` if you need entries CORE leaves out) alongside your stock 2 MB binary (if you have a 4 MB combined bench read, the internal PFlash is the first 2 MB).
3. If your SW is not listed above, generate a definition using your own Bosch A2L + HEX reference with [`tools/edc17_locator/locate.py`](./tools/edc17_locator/) and verify it with [`tools/validate_xdf.py`](./tools/validate_xdf.py).
4. Always verify values and axes against your stock read and ensure valid Bosch checksums before flashing.

## Verification & Dataset Notes

- **SP-Daten datasets:** Each XDF is verified against one factory calibration dataset for its SW; multi-dataset SP-Daten variants for the same SW share identical map layouts.
- **Internal calibration SW strings:** On `1037397456` and `1037504257`, the internal calibration header inside the binary reports base SW strings `1037397454` and `1037504250` respectively (folder names match the official BMW SP-Daten release SW IDs).

## License & Third-Party Copyright Notice

This repository uses a **dual copyleft** license (see [`LICENSE`](./LICENSE)):

- **Python tooling (`tools/`):** Licensed under the **GNU General Public License v3.0** ([`tools/LICENSE`](./tools/LICENSE)).
- **XDF definitions, English translations, and documentation (`SW*/`, `README.md`, `tools/a2l_translations_en.json`):** Licensed under **Creative Commons Attribution-ShareAlike 4.0 International** ([`LICENSE-DATA`](./LICENSE-DATA)).

**Third-party ownership:** `Bosch`, `EDC17`, `EDC17CP09`, Bosch ASAP2/A2L parameter identifiers, and quoted Bosch A2L descriptions remain the copyright and/or trademarks of **Robert Bosch GmbH** and are **not** covered by the licenses above. `BMW`, `DDE73`/`DDE73a`, and vehicle/engine/chassis designations are trademarks of **BMW AG**. This project is independent and not affiliated with Robert Bosch GmbH or BMW AG.

## Contributors

Thank you to everyone who has shared factory flash references, reverse-engineering findings, and cross-validation feedback to keep BMW EDC17CP09 calibration open to the community:

| Contributor | Contributions |
| :--- | :--- |
| **th3cavalry** | Project creator & maintainer — EDC17CP09 Master XDF Library (`SW*` & F-series `V8T8` coverage), TriCore reverse engineering, and `edc17_locator` integration/validation |
| **Bogdan Ionut** | Contributed the `SW 1037504982` (`F07 530d GT`, `V8SS` / `O_78SS-00000C40-052`) factory reference for [`SW1037504982_F07_N57`](./SW1037504982_F07_N57/), plus M57/N57 EPM (`CKP`/`CMP`), `RailP`, `MeUn`/`PCV`, and `SW 1037550612` cross-check findings |

Want to contribute an unlisted SW version, verify a parameter, or report an issue? Open a GitHub Issue or Pull Request (please do **not** upload proprietary Bosch A2L/DAMOS archives or binary dumps to the repo).
