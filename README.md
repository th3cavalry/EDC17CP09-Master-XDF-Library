# **FUCK THE GATEKEEPERS**

---

# EDC17CP09 Master XDF Library

Open TunerPro XDF definition library and standalone generator tooling for BMW Bosch **EDC17CP09** (Infineon TC1796, DDE73 / DDE73a) diesel ECUs.

## Disclaimer and Policy

- **Work in progress:** Definitions are currently at `v2.0` and under active refinement. Every A2L entry includes its confidence tier (`verified`, `bracketed`, or `gap-aligned`); non-A2L legacy tables are separated into their own category.
- **No liability / use at your own risk:** We assume no liability for any damage to your ECU, engine, drivetrain, or vehicle. Use these files strictly at your own risk.
- **Verify before flashing:** Always verify table addresses, axis values, units, and data against your own stock flash read before making any edits, and ensure valid Bosch checksums before flashing.
- **No tuning or emissions removal support:** We will not help with any tuning or emissions removal. Requests for tunes, file editing, DPF/EGR/SCR/AdBlue deletes, or emissions bypasses will not be answered.
- **No binary or proprietary files:** No ECU dumps, ROMs, HEX images, or proprietary Bosch A2L/DAMOS files are stored in this repository. Only open TunerPro XDF definitions, documentation, and Python tooling are included.

## Repository Layout

The repository root contains:

- `README.md` — library overview, policy, and SW compatibility index
- [`LICENSE`](./LICENSE) — MIT license
- [`tools/`](./tools/) — standalone stdlib Python locator (`edc17_locator/locate.py`) and strict validator (`validate_xdf.py`) to build and verify an XDF for any EDC17CP09 SW binary using your own Bosch A2L + HEX reference
- One folder per supported software version, containing:
  - The TunerPro definition file (`BMW_EDC17CP09_SW<sw>_<chassis>_<engine>_v2.0.xdf`)
  - A per-version `README.md` listing compatible hardware/software IDs, covered vehicles, changelog, and the complete index of every table and constant

All XDF definitions target the **2 MB internal PFlash** (`0x000000`–`0x1FFFFF`) inside the calibration region (`0x180000`–`0x1FE900`), covering **16,858 tables + 59,180 constants = 76,038 validated definitions** across 14 software versions (`0` validator errors).

## Available Definitions (`v2.0`)

| Software ID (SW) | Bosch HW | Engine | Vehicles | Tables | Constants | Version | Folder |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | :--- |
| `1037550612` | `0281032045` | M57D30T2 / M57TU2 | BMW X5 xDrive35d (E70, North America / US, 2009-2013, AT); BMW 335d (E90, North America / US, 2009-2011, AT/MT variants in SP-Daten) | 1,328 | 4,189 | v2.0 | [SW1037550612_E70-E90_M57TU2](./SW1037550612_E70-E90_M57TU2/) |
| `1037550611` | `0281032049` | M57D30T2 / M57TU2 | BMW X5 xDrive35d (E70, North America / US, MY2013, AT) | 1,288 | 4,143 | v2.0 | [SW1037550611_E70_M57TU2](./SW1037550611_E70_M57TU2/) |
| `1037523267` | `0281019393` | M57D30T2-US | BMW X5 xDrive35d (E70, North America / US, 2012-2013, AT) | 1,313 | 4,190 | v2.0 | [SW1037523267_E70_M57TU2](./SW1037523267_E70_M57TU2/) |
| `1037516282` | `0281018496` | M57D30T2-US | BMW X5 xDrive35d (E70, North America / US, 2011, AT); BMW 335d (E90, North America / US, 2011, AT) | 1,328 | 4,239 | v2.0 | [SW1037516282_E70-E90_M57TU2](./SW1037516282_E70-E90_M57TU2/) |
| `1037513589` | `0281017487` | M57D30T2-US | BMW X5 xDrive35d (E70, North America / US, 2010-2011, AT) | 1,320 | 4,285 | v2.0 | [SW1037513589_E70_M57TU2](./SW1037513589_E70_M57TU2/) |
| `1037513590` | `0281017967` | M57TU2-US | BMW X5 xDrive35d (E70, North America / US, 2010-2011, AT) | 1,342 | 4,314 | v2.0 | [SW1037513590_E70_M57TU2](./SW1037513590_E70_M57TU2/) |
| `1037399047` | `0281014728` | M57TU2-US | BMW 335d (E90, North America / US, 2009, AT) | 1,380 | 4,501 | v2.0 | [SW1037399047_E90_M57TU2](./SW1037399047_E90_M57TU2/) |
| `1037397456` | `0281014726` | N57D30O0 / N57DoL | BMW 330d (E90/E91/E92/E93, ECE, EU5, 2008-2009, 2WD, AT/MT); BMW 330xd (E90/E91/E92, ECE, EU5, 2008-2009, 4WD, AT/MT) | 1,142 | 4,365 | v2.0 | [SW1037397456_E90_N57](./SW1037397456_E90_N57/) |
| `1037504248` | `0281016838` | N57D30O0 / N57D30U0 | BMW 330d / 330xd (E90/E91/E92/E93, ECE, EU3/EU5, 2011, 2WD/4WD, AT/MT); BMW 325d (E90/E91/E92/E93, ECE, EU5, 2011, 2WD, AT/MT) | 1,091 | 4,243 | v2.0 | [SW1037504248_E90_N57](./SW1037504248_E90_N57/) |
| `1037504249` | `0281016840` | N57D30O0 / N57DoL | BMW 330d (E90/E91/E92/E93, ECE, EU6 BluePerformance, 2011, 2WD, MT) | 1,067 | 4,182 | v2.0 | [SW1037504249_E90_N57](./SW1037504249_E90_N57/) |
| `1037504251` | `0281016844` | N57D30O0 / N57DoL | BMW 330d (E90/E91/E92/E93, ECE, EU6 BluePerformance NL, 2011, 2WD, MT) | 1,067 | 4,182 | v2.0 | [SW1037504251_E90_N57](./SW1037504251_E90_N57/) |
| `1037504257` | `0281016842` | N57D30O0 / N57D30U0 | BMW 330d / 330xd (E90/E91/E92/E93, ECE, EU3/EU5 NL, 2011, 2WD/4WD, AT/MT); BMW 325d (E90/E91/E92/E93, ECE, EU5 NL, 2011, 2WD, AT/MT) | 1,091 | 4,243 | v2.0 | [SW1037504257_E90_N57](./SW1037504257_E90_N57/) |
| `1037397572` | `0281014727` | N57D30O0 | BMW 730d / 730Ld (F01/F02, ECE, DDE73a, 2008-2010, AT) | 1,056 | 4,032 | v2.0 | [SW1037397572_F01_N57](./SW1037397572_F01_N57/) |
| `1037514074` | `DDE73a (unlisted)` | N57D30O0 | BMW 530d Gran Turismo (F07, ECE, DDE73a, 2009-2011, AT) | 1,045 | 4,072 | v2.0 | [SW1037514074_F07_N57](./SW1037514074_F07_N57/) |

## Notes on Coverage & Exclusions

- **Included:** Inline and shared-axis `MAP` and `CURVE` tables, `VAL_BLK` arrays, standalone `AXIS_PTS` (`{shared axis}`), `VALUE` scalar constants, plus verified non-overlapping `DFES` / legacy tables.
- **Excluded from XDF:** Per-DTC Bosch A2L arrays (`DFES_*`, `DFC_*`, `DINH_*`, `DDRC_*`, `DSCHED_*` — slot counts differ between builds) and `FLOAT32_IEEE` parameters (reported in `edc17_locator`'s findings workbook only).
- **Identical-copy series:** Byte-for-byte identical series tables (e.g. `IVCtl_uSetPress*`) are tagged `{copy order unconfirmed}`.
- **Translations:** English names/descriptions are applied where verified in `tools/a2l_translations_en.json`; remaining entries retain their original Bosch A2L descriptions.

## Basic Usage

1. Read your ECU's 2 MB internal PFlash (`TC1796`) and confirm your exact Bosch SW number (`1037xxxxxx`).
2. Open the matching `v2.0` `.xdf` file in **TunerPro** alongside your stock 2 MB binary (if you have a 4 MB combined bench read, the internal PFlash is the first 2 MB).
3. If your SW is not listed above, generate a definition using your own Bosch A2L + HEX reference with [`tools/edc17_locator/locate.py`](./tools/edc17_locator/) and verify it with [`tools/validate_xdf.py`](./tools/validate_xdf.py).
4. Always verify values and axes against your stock read and ensure valid Bosch checksums before flashing.
