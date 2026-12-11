# EDC17CP09 XDF Generator Tools

Standalone Python tools to generate and validate a TunerPro `.xdf` definition for any BMW Bosch EDC17CP09 (Infineon TC1796, DDE73 / DDE73a) software version that is not yet listed in this repository, using your own 2 MB internal flash read and your own paired Bosch A2L + HEX reference files.

## Disclaimer and Policy

- **Work in progress:** Auto-generated XDF definitions are a starting point and must be verified before use.
- **No liability / use at your own risk:** We assume no liability for any damage to your ECU, engine, drivetrain, or vehicle.
- **Verify before flashing:** Always check table addresses, axis values, units, and decoded physical values in TunerPro against your own stock read, and ensure valid Bosch checksums before flashing.
- **No tuning or emissions removal support:** We will not help with any tuning or emissions removal.

## Requirements

- **Python 3.10 or newer** (Windows, macOS, or Linux)
- **Optional (recommended):** `capstone >= 5.0.0` for Stage 3 TriCore `A9` calibration module code-reference matching (recovers additional maps, curves, and key-module scalar constants). Without `capstone`, Stages 1 and 2 still run using Python standard library only.
- **Your own stock ECU flash read:**
  - 2 MB TC1796 internal PFlash (`2,097,152` bytes, `0x000000` - `0x1FFFFF`), or
  - 4 MB combined internal + external bench read (`4,194,304` bytes; the tool automatically uses the first 2 MB internal PFlash).
- **Your own paired Bosch A2L + HEX reference:**
  - Pass a paired `.a2l` and `.hex` (or raw 2 MB `.bin`) via `--a2l` and `--hex`, or a `.zip` containing both via `--a2l-zip`. No proprietary Bosch A2L or HEX files are hosted in this repository.

## Installation

Clone the repository and install the optional `capstone` dependency:

```bash
git clone https://github.com/th3cavalry/EDC17CP09-Master-XDF-Library.git
cd EDC17CP09-Master-XDF-Library
python3 -m pip install -r tools/requirements.txt
```

If you prefer zero external dependencies, skip `pip install` — the generator automatically detects whether `capstone` is installed and falls back cleanly to Stages 1 and 2.

## Usage

### 1. Generate an XDF for an unsupported SW version

Run from the repository root:

```bash
python3 tools/generate_xdf.py /path/to/your_ecu_2mb_flash.bin --a2l /path/to/ref.a2l --hex /path/to/ref.hex
```

By default, this:
1. Detects your binary's Bosch SW ID (`1037xxxxxx`) and EPK string.
2. Parses your supplied Bosch `.a2l` + `.hex` (or `--a2l-zip`) reference files.
3. Matches inline maps/curves, shared-axis (`MapG`/`CurG`) maps, TriCore `A9` module code-referenced maps, and key-module scalar constants inside the calibration region (`0x180000` - `0x1FE900`).
4. Applies plain English names and descriptions from `tools/a2l_translations_en.json` (retaining original Bosch A2L symbols in brackets).
5. Writes `BMW_EDC17CP09_SW<sw>_generated.xdf` and automatically runs `validate_xdf.py` against your binary.

Specify a custom output path:

```bash
python3 tools/generate_xdf.py my_read.bin --a2l ref.a2l --hex ref.hex -o my_sw_definition.xdf
```

### 2. Pass a zip archive containing `.a2l` and `.hex`

If you have another Bosch EDC17 `.a2l` + `.hex` (or raw 2 MB `.bin`) pair:

```bash
python3 tools/generate_xdf.py my_read.bin --a2l path/to/factory.a2l --hex path/to/factory.hex
```

Or pass a custom zip archive containing one `.a2l` and one `.hex`/`.bin`:

```bash
python3 tools/generate_xdf.py my_read.bin --a2l-zip path/to/custom_a2l_hex.zip
```

### 3. Additional options

| Flag | Description |
| :--- | :--- |
| `-o`, `--output PATH` | Output `.xdf` path (default: `BMW_EDC17CP09_SW<sw>_generated.xdf`) |
| `--a2l-zip PATH` | Path to `.zip` containing paired `.a2l` and `.hex` |
| `--a2l PATH --hex PATH` | Separate `.a2l` and `.hex`/`.bin` reference files |
| `--translations PATH` | Custom JSON symbol translation dictionary |
| `--no-a9` | Disable Stage 3 TriCore `A9` disassembly matching (pure Python stdlib) |
| `--no-validate` | Skip automatic post-generation validation |
| `--cal-start HEX` | Target calibration region start offset (default: `0x180000`) |
| `--cal-end HEX` | Target calibration region end offset (default: `0x1FE900`) |
| `--code-start HEX` | Target TriCore code region start offset (default: `0x020000`) |
| `--code-end HEX` | Target TriCore code region end offset (default: `0x17FF00`) |

### 4. Validate any XDF against a binary

Run the standalone validator on any generated or library `.xdf`:

```bash
python3 tools/validate_xdf.py path/to/definition.xdf path/to/your_ecu_2mb_flash.bin
```

The validator checks:
- Calibration region bounds (`0x180000` - `0x1FE900`)
- Zero byte overlaps across all table Z-data, X/Y axes, and scalar constants, plus natural 16/32-bit alignment and zero duplicate Bosch symbols
- Bosch inline dimension headers (`<HH` / `<H` / `<BB` / `<B`) ahead of inline axes
- Axis monotonicity (ascending or descending)
- Valid TunerPro fixed-decimal `<MATH>` equations (no scientific notation)
- Unique `uniqueid` attributes and valid category assignments

## Files in This Folder

| File | Purpose |
| :--- | :--- |
| `generate_xdf.py` | Main CLI tool to generate and validate an XDF from a 2 MB flash read |
| `validate_xdf.py` | Standalone XDF validator CLI against a target flash binary |
| `a2l_parser.py` | Generic Bosch ASAP2 (`.a2l`) and Intel HEX (`.hex`) parser |
| `match_engine.py` | Stage 1 monotonic landmark, Bosch header, and Z-correlation inline matcher |
| `match_ext.py` | Stage 2 shared-axis (`AXIS_PTS` / `MapG` / `CurG`) and context scalar matcher |
| `tricore_a9_engine.py` | Stage 3 TriCore `A9` module pointer table and optional Capstone `[a9]` code-reference matcher |
| `xdf_builder.py` | TunerPro XML builders and Bosch module category mapping |
| `a2l_translations_en.json` | Plain English titles and descriptions for 1,179 Bosch EDC17CP09 A2L symbols |
| `requirements.txt` | Optional Python dependencies (`capstone`) |

## How Matching Works

1. **Stage 1 (Inline Landmarks and Z-Correlation):** Locates unique Bosch inline map/curve signatures in the target calibration region, builds a monotonic landmark anchor chain (longest increasing subsequence), and resolves shifted inline maps/curves between landmarks using exact Bosch headers and Z-surface correlation.
2. **Stage 2 (Shared Axes and Scalar Context):** Matches standalone Bosch `AXIS_PTS` tables, resolves shared-axis `MapG`/`CurG` tables anchored by those axes and landmarks, and matches key-module `VALUE` scalars via surrounding context windows (12 bytes before + value + 12 bytes after; `VAL_BLK` arrays and `FLOAT32_IEEE` tables are currently skipped).
3. **Stage 3 (TriCore `A9` Module Alignment, optional):** Locates the Bosch `A9` calibration module pointer table in both reference and target flash images, disassembles TriCore `ld.a aX, [a9]#off` + `lea`/`ld.*` instructions with Capstone, aligns calibration modules between builds, and recovers additional maps, curves, and scalars whose byte layout changed.
4. **Stage 4 (Assembly and Validation):** Filters unused filler stubs, reserves every claimed byte span across tables and constants to prevent overlaps, formats TunerPro-safe fixed-decimal `<MATH>` equations, and verifies the resulting `.xdf` against the target binary.
