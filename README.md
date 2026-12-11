# **FUCK THE GATEKEEPERS**

---

# EDC17CP09 Master XDF Library

Open TunerPro XDF definition library for BMW Bosch EDC17CP09 (Infineon TC1796, DDE73 / DDE73a) diesel ECUs.

## Disclaimer and Policy

- **Work in progress:** Definitions are currently at `v1.5` and are under active refinement. Table names, descriptions, scaling, and coverage will continue to be verified and expanded over time.
- **No liability / use at your own risk:** We assume no liability for any damage to your ECU, engine, drivetrain, or vehicle. Use these files strictly at your own risk.
- **Verify before flashing:** Always verify table addresses, axis values, units, and data against your own stock flash read before making any edits, and ensure valid Bosch checksums before flashing.
- **No tuning or emissions removal support:** We will not help with any tuning or emissions removal. Requests for tunes, file editing, DPF/EGR/SCR/AdBlue deletes, or emissions bypasses will not be answered.
- **No production ECU dumps:** No production vehicle ROM reads or customer binaries are stored in this repository. Only XDF definitions, documentation, and the pre-production Bosch P574 factory engineering reference archive (`Bosch_EDC17CP09_P574_Factory_Definitions_A2L_HEX.zip`) are included.

## Repository Layout

The repository root contains:

- `README.md` - library overview, policy, SW compatibility index, and factory A2L verification notes
- [`Bosch_EDC17CP09_P574_Factory_Definitions_A2L_HEX.zip`](./Bosch_EDC17CP09_P574_Factory_Definitions_A2L_HEX.zip) - paired Bosch P574 factory engineering A2L and Intel HEX reference archive used as the ground-truth calibration source
- [`tools/`](./tools/) - standalone Python generator and validator (`generate_xdf.py`, `validate_xdf.py`) to build an XDF for any unsupported EDC17CP09 SW binary directly from the factory A2L + HEX
- One folder per supported software version, containing:
  - The TunerPro definition file (`BMW_EDC17CP09_SW<sw>_<chassis>_<engine>_v1.5.xdf`)
  - A per-version `README.md` listing compatible hardware/software IDs, covered vehicles, changelog, and the full index of every table name, hex location, and description

All XDF definitions target the **2 MB internal PFlash** (`0x000000` - `0x1FFFFF`), with every table verified inside the calibration dataset region (`0x180000` - `0x1FE900`).

## Available Definitions

| Software ID (SW) | Bosch HW | Engine | Vehicles | Tables | Constants | Version | Folder |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | :--- |
| `1037550612` | `0281032045` | M57D30T2 / M57TU2 | BMW X5 xDrive35d (E70, North America / US, 2009-2013, AT); BMW 335d (E90, North America / US, 2009-2011, AT/MT variants in SP-Daten) | 642 | 369 | v1.5 | [SW1037550612_E70-E90_M57TU2](./SW1037550612_E70-E90_M57TU2/) |
| `1037550611` | `0281032049` | M57D30T2 / M57TU2 | BMW X5 xDrive35d (E70, North America / US, MY2013, AT) | 593 | 369 | v1.5 | [SW1037550611_E70_M57TU2](./SW1037550611_E70_M57TU2/) |
| `1037523267` | `0281019393` | M57D30T2-US | BMW X5 xDrive35d (E70, North America / US, 2012-2013, AT) | 618 | 371 | v1.5 | [SW1037523267_E70_M57TU2](./SW1037523267_E70_M57TU2/) |
| `1037516282` | `0281018496` | M57D30T2-US | BMW X5 xDrive35d (E70, North America / US, 2011, AT); BMW 335d (E90, North America / US, 2011, AT) | 614 | 371 | v1.5 | [SW1037516282_E70-E90_M57TU2](./SW1037516282_E70-E90_M57TU2/) |
| `1037513589` | `0281017487` | M57D30T2-US | BMW X5 xDrive35d (E70, North America / US, 2010-2011, AT) | 609 | 374 | v1.5 | [SW1037513589_E70_M57TU2](./SW1037513589_E70_M57TU2/) |
| `1037513590` | `0281017967` | M57TU2-US | BMW X5 xDrive35d (E70, North America / US, 2010-2011, AT) | 649 | 412 | v1.5 | [SW1037513590_E70_M57TU2](./SW1037513590_E70_M57TU2/) |
| `1037399047` | `0281014728` | M57TU2-US | BMW 335d (E90, North America / US, 2009, AT) | 656 | 421 | v1.5 | [SW1037399047_E90_M57TU2](./SW1037399047_E90_M57TU2/) |
| `1037397456` | `0281014726` | N57D30O0 / N57DoL | BMW 330d (E90/E91/E92/E93, ECE, EU5, 2008-2009, 2WD, AT/MT); BMW 330xd (E90/E91/E92, ECE, EU5, 2008-2009, 4WD, AT/MT) | 483 | 360 | v1.5 | [SW1037397456_E90_N57](./SW1037397456_E90_N57/) |
| `1037504248` | `0281016838` | N57D30O0 / N57D30U0 | BMW 330d / 330xd (E90/E91/E92/E93, ECE, EU3/EU5, 2011, 2WD/4WD, AT/MT); BMW 325d (E90/E91/E92/E93, ECE, EU5, 2011, 2WD, AT/MT) | 448 | 332 | v1.5 | [SW1037504248_E90_N57](./SW1037504248_E90_N57/) |
| `1037504249` | `0281016840` | N57D30O0 / N57DoL | BMW 330d (E90/E91/E92/E93, ECE, EU6 BluePerformance, 2011, 2WD, MT) | 446 | 312 | v1.5 | [SW1037504249_E90_N57](./SW1037504249_E90_N57/) |
| `1037504251` | `0281016844` | N57D30O0 / N57DoL | BMW 330d (E90/E91/E92/E93, ECE, EU6 BluePerformance NL, 2011, 2WD, MT) | 446 | 312 | v1.5 | [SW1037504251_E90_N57](./SW1037504251_E90_N57/) |
| `1037504257` | `0281016842` | N57D30O0 / N57D30U0 | BMW 330d / 330xd (E90/E91/E92/E93, ECE, EU3/EU5 NL, 2011, 2WD/4WD, AT/MT); BMW 325d (E90/E91/E92/E93, ECE, EU5 NL, 2011, 2WD, AT/MT) | 448 | 332 | v1.5 | [SW1037504257_E90_N57](./SW1037504257_E90_N57/) |
| `1037397572` | `0281014727` | N57D30O0 | BMW 730d / 730Ld (F01/F02, ECE, DDE73a, 2008-2010, AT) | 453 | 307 | v1.5 | [SW1037397572_F01_N57](./SW1037397572_F01_N57/) |
| `1037514074` | `DDE73a (unlisted)` | N57D30O0 | BMW 530d Gran Turismo (F07, ECE, DDE73a, 2009-2011, AT) | 449 | 291 | v1.5 | [SW1037514074_F07_N57](./SW1037514074_F07_N57/) |

## Bosch Factory Reference Definitions (P574 A2L + HEX)

Archive: [`Bosch_EDC17CP09_P574_Factory_Definitions_A2L_HEX.zip`](./Bosch_EDC17CP09_P574_Factory_Definitions_A2L_HEX.zip) (2.38 MB, SHA-256: `ded0e9fcfddd196433415a273696915ef3166dad9fff690c67083966332fe2cf`)

### What It Is

This archive contains the genuine Robert Bosch GmbH pre-production engineering ASAP2 description file (`.a2l`) and its paired Intel HEX firmware/calibration image (`.hex`) for Bosch project **`P_574`** (`EDC17_CP09`, BMW DDE7.3 6-cylinder diesel, software version **`V8KB`**, built October 2006). It is the factory ground-truth engineering reference used to cross-identify Bosch calibration symbol names, axis layouts, scaling formulas, units, and TriCore `A9` module structures across the production SW XDFs in this library.

> **Do not flash `X_78KBMN022A.hex` onto any vehicle.** It is a 2006 pre-production engineering calibration image with a different internal memory map (calibration at `0x80020000`-`0x8007FE78` and application code at `0x80080000`-`0x801FFE78`, whereas production EDC17CP09 ECUs place application code at `0x80020000`-`0x8017FFFF` and calibration at `0x80180000`-`0x801FE900`).

### Contents

| File | Uncompressed Size | SHA-256 | Role |
| :--- | ---: | :--- | :--- |
| `6P8KB574_a.a2l` | 15,717,546 bytes (15.0 MB) | `fee704fdb2bcab2f8855b113a0d87b7cd73d4a627631b49e6ea91e77efee2100` | Bosch ASAP2 v1.4 calibration and measurement definition file |
| `X_78KBMN022A.hex` | 5,047,158 bytes (4.8 MB) | `7960ab4483d8725c7630a09e28676673125364e1201bb834d16f8edbd5e521e4` | Paired 2 MB TC1796 internal flash image in Intel HEX format |

Object inventory parsed directly from `6P8KB574_a.a2l`:

- **23,295 `CHARACTERISTIC` objects** - full factory calibration parameter set (2D maps, 1D curves, scalar constants, arrays, and bitfields) with original German Bosch DAMOS descriptions
- **17,579 `MEASUREMENT` signals** - internal TriCore RAM runtime variables for ECU logging and calibration instrumentation
- **1,235 `FUNCTION` modules** - Bosch software architecture hierarchy mapping every parameter and signal to its owning control module
- **934 `COMPU_METHOD` definitions** - exact physical scaling equations, offsets, decimal precision, and engineering units
- **182 `AXIS_PTS` definitions** - standalone shared breakpoint axis tables referenced by `MapG`/`CurG` shared-axis maps
- **68 `RECORD_LAYOUT` templates** - exact TriCore byte-ordering, header, and element-width memory descriptors
- **61 `MEMORY_SEGMENT` descriptors** - flash and RAM section boundaries for the TC1796 target

### Authenticity Verification

The paired files were forensically checked to confirm they are genuine Bosch factory engineering output rather than an auto-generated or third-party map-pack conversion:

1. **Bosch internal toolchain headers:** `6P8KB574_a.a2l` carries native `DAMOS++ V3.12B Test-1 Win2000` and `MODASAP17 (V4.0 - 05.05.2006)` build stamps dated `25.10.2006 11:39:08` from Bosch's internal build path `V:\SOFTWARE\BMW\DDE7.3\V8K.B\6-ZYLINDER\6P8KB574+.a2l` (`PROJECT P_574`, `VERSION V8KB`).
2. **Exact `ADDR_EPK` binary binding:** The A2L declares `ADDR_EPK 0x80020C78` with expected EPK string `33/1/EDC17_CP09/11/P_574//V8KB///`. Reading `X_78KBMN022A.hex` at `0x80020C78` (file offset `0x20C78`) yields the exact byte-for-byte ASCII match `33/1/EDC17_CP09/11/P_574//V8KB///`.
3. **Full hardware calibration metadata:** The A2L includes complete `A2ML` bypass blocks and Bosch hardware calibration interface descriptors (`394` `ASAP1B`, `39` `ETK`, and `11` `DISTAB` entries) alongside 17,579 internal RAM `MEASUREMENT` addresses and 1,235 `FUNCTION` modules. Auto-generated or third-party map packs cannot synthesize internal RAM variable symbols, Bosch module trees, or ETK/DISTAB hardware interface tables.
4. **Direct calibration and TriCore code alignment:** Inline map/curve addresses in `6P8KB574_a.a2l` resolve directly to valid Bosch dimension headers, monotonic axes, and physically accurate diesel calibration tables inside `X_78KBMN022A.hex`. Its 774-entry TriCore `A9` calibration module pointer table (`0x1CF480` in `X_78KBMN022A.hex`) and `[a9]` code references align cleanly across all 14 production EDC17CP09 software versions in this repository.

## Basic Usage

1. Identify your ECU software ID (`1037xxxxxx`) from your own 2 MB internal flash read.
2. Open the matching folder above and review its `README.md` to confirm HW/SW and vehicle compatibility.
3. Load the `v1.5` `.xdf` file in TunerPro / TunerPro RT alongside your own 2 MB internal flash binary.
4. Inspect axes and values on known stock maps (such as RPM, pedal, and rail pressure) to confirm alignment before making any changes.
5. If your SW version is not listed above, see [`tools/README.md`](./tools/README.md) to generate and validate an XDF from your own 2 MB flash read and the included Bosch A2L + HEX archive.

