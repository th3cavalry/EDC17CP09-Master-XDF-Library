# **FUCK THE GATEKEEPERS**

---

# EDC17CP09 Master XDF Library

Open TunerPro XDF definition library for BMW Bosch EDC17CP09 (Infineon TC1796, DDE73 / DDE73a) diesel ECUs.

## Disclaimer and Policy

- **Work in progress:** Definitions are currently at `v1.6` and are under active refinement. Table names, descriptions, scaling, and coverage will continue to be verified and expanded over time.
- **No liability / use at your own risk:** We assume no liability for any damage to your ECU, engine, drivetrain, or vehicle. Use these files strictly at your own risk.
- **Verify before flashing:** Always verify table addresses, axis values, units, and data against your own stock flash read before making any edits, and ensure valid Bosch checksums before flashing.
- **No tuning or emissions removal support:** We will not help with any tuning or emissions removal. Requests for tunes, file editing, DPF/EGR/SCR/AdBlue deletes, or emissions bypasses will not be answered.
- **No binary or proprietary files:** No ECU dumps, ROMs, HEX images, or proprietary Bosch A2L/DAMOS files are stored in this repository. Only open TunerPro XDF definitions, documentation, and Python tooling are included.

## Repository Layout

The repository root contains:

- `README.md` - library overview, policy, and SW compatibility index
- [`LICENSE`](./LICENSE) - MIT license
- [`tools/`](./tools/) - standalone Python generator and validator (`generate_xdf.py`, `validate_xdf.py`) to build an XDF for an unlisted EDC17CP09 SW binary using your own Bosch A2L + HEX reference
- One folder per supported software version, containing:
  - The TunerPro definition file (`BMW_EDC17CP09_SW<sw>_<chassis>_<engine>_v1.6.xdf`)
  - A per-version `README.md` listing compatible hardware/software IDs, covered vehicles, changelog, and the full index of every table name, hex location, and description

All XDF definitions target the **2 MB internal PFlash** (`0x000000` - `0x1FFFFF`), with every table verified inside the calibration dataset region (`0x180000` - `0x1FE900`).

## Available Definitions

| Software ID (SW) | Bosch HW | Engine | Vehicles | Tables | Constants | Version | Folder |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | :--- |
| `1037550612` | `0281032045` | M57D30T2 / M57TU2 | BMW X5 xDrive35d (E70, North America / US, 2009-2013, AT); BMW 335d (E90, North America / US, 2009-2011, AT/MT variants in SP-Daten) | 642 | 368 | v1.6 | [SW1037550612_E70-E90_M57TU2](./SW1037550612_E70-E90_M57TU2/) |
| `1037550611` | `0281032049` | M57D30T2 / M57TU2 | BMW X5 xDrive35d (E70, North America / US, MY2013, AT) | 593 | 368 | v1.6 | [SW1037550611_E70_M57TU2](./SW1037550611_E70_M57TU2/) |
| `1037523267` | `0281019393` | M57D30T2-US | BMW X5 xDrive35d (E70, North America / US, 2012-2013, AT) | 618 | 370 | v1.6 | [SW1037523267_E70_M57TU2](./SW1037523267_E70_M57TU2/) |
| `1037516282` | `0281018496` | M57D30T2-US | BMW X5 xDrive35d (E70, North America / US, 2011, AT); BMW 335d (E90, North America / US, 2011, AT) | 614 | 370 | v1.6 | [SW1037516282_E70-E90_M57TU2](./SW1037516282_E70-E90_M57TU2/) |
| `1037513589` | `0281017487` | M57D30T2-US | BMW X5 xDrive35d (E70, North America / US, 2010-2011, AT) | 609 | 373 | v1.6 | [SW1037513589_E70_M57TU2](./SW1037513589_E70_M57TU2/) |
| `1037513590` | `0281017967` | M57TU2-US | BMW X5 xDrive35d (E70, North America / US, 2010-2011, AT) | 649 | 411 | v1.6 | [SW1037513590_E70_M57TU2](./SW1037513590_E70_M57TU2/) |
| `1037399047` | `0281014728` | M57TU2-US | BMW 335d (E90, North America / US, 2009, AT) | 656 | 420 | v1.6 | [SW1037399047_E90_M57TU2](./SW1037399047_E90_M57TU2/) |
| `1037397456` | `0281014726` | N57D30O0 / N57DoL | BMW 330d (E90/E91/E92/E93, ECE, EU5, 2008-2009, 2WD, AT/MT); BMW 330xd (E90/E91/E92, ECE, EU5, 2008-2009, 4WD, AT/MT) | 483 | 359 | v1.6 | [SW1037397456_E90_N57](./SW1037397456_E90_N57/) |
| `1037504248` | `0281016838` | N57D30O0 / N57D30U0 | BMW 330d / 330xd (E90/E91/E92/E93, ECE, EU3/EU5, 2011, 2WD/4WD, AT/MT); BMW 325d (E90/E91/E92/E93, ECE, EU5, 2011, 2WD, AT/MT) | 448 | 331 | v1.6 | [SW1037504248_E90_N57](./SW1037504248_E90_N57/) |
| `1037504249` | `0281016840` | N57D30O0 / N57DoL | BMW 330d (E90/E91/E92/E93, ECE, EU6 BluePerformance, 2011, 2WD, MT) | 446 | 311 | v1.6 | [SW1037504249_E90_N57](./SW1037504249_E90_N57/) |
| `1037504251` | `0281016844` | N57D30O0 / N57DoL | BMW 330d (E90/E91/E92/E93, ECE, EU6 BluePerformance NL, 2011, 2WD, MT) | 446 | 311 | v1.6 | [SW1037504251_E90_N57](./SW1037504251_E90_N57/) |
| `1037504257` | `0281016842` | N57D30O0 / N57D30U0 | BMW 330d / 330xd (E90/E91/E92/E93, ECE, EU3/EU5 NL, 2011, 2WD/4WD, AT/MT); BMW 325d (E90/E91/E92/E93, ECE, EU5 NL, 2011, 2WD, AT/MT) | 448 | 331 | v1.6 | [SW1037504257_E90_N57](./SW1037504257_E90_N57/) |
| `1037397572` | `0281014727` | N57D30O0 | BMW 730d / 730Ld (F01/F02, ECE, DDE73a, 2008-2010, AT) | 453 | 306 | v1.6 | [SW1037397572_F01_N57](./SW1037397572_F01_N57/) |
| `1037514074` | `DDE73a (unlisted)` | N57D30O0 | BMW 530d Gran Turismo (F07, ECE, DDE73a, 2009-2011, AT) | 449 | 290 | v1.6 | [SW1037514074_F07_N57](./SW1037514074_F07_N57/) |

## Basic Usage

1. Identify your ECU software ID (`1037xxxxxx`) from your own 2 MB internal flash read.
2. Open the matching folder above and review its `README.md` to confirm HW/SW and vehicle compatibility.
3. Load the `v1.6` `.xdf` file in TunerPro / TunerPro RT alongside your own 2 MB internal flash binary.
4. Inspect axes and values on known stock maps (such as RPM, pedal, and rail pressure) to confirm alignment before making any changes.
5. If your SW version is not listed above, see [`tools/README.md`](./tools/README.md) to generate and validate an XDF from your own 2 MB flash read and your own Bosch A2L + HEX reference.

