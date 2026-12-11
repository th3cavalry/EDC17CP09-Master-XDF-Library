# edc17_locator

Locates Bosch A2L parameters (maps, curves, arrays, shared axes, and scalar constants) in any BMW Bosch EDC17CP09 (Infineon TC1796, DDE73 / DDE73a) 2 MB internal flash read using a reference Bosch A2L + HEX (such as the P574 reference).

Outputs:
- `SW<sw>_located.xdf` — TunerPro XDF (fresh, or extending an existing XDF for the same SW)
- `SW<sw>_report.xlsx` (or CSV directory with `--no-xlsx`) — full findings workbook (Summary, Located, Candidates, Conflicts, Hand-named to Bosch, Unidentified tables, Not located)
- `SW<sw>_placements.json` — machine-readable symbol-to-address map

> **Work in progress — verify before flashing.** Check every table you edit against your own stock read and ensure valid Bosch checksums before flashing. No tuning or emissions removal support is provided.

## Requirements

- **Python 3.10+** — uses only the Python standard library (built-in TriCore TC1.3 decoder included; Capstone is not required).
- Optional: `openpyxl` for `.xlsx` workbook output (falls back to CSV files automatically if absent).
- Your own reference Bosch `.a2l` + matching `.hex`/`.bin` (or a `.zip` containing one `.a2l` and one `.hex`/`.bin`). Proprietary Bosch files are not hosted in this repository.
- A stock 2 MB internal flash read (`2,097,152` bytes) or 4 MB combined bench read (first 2 MB used).

## Usage

Build a fresh XDF for any EDC17CP09 software version:

```bash
python3 tools/edc17_locator/locate.py my_read.bin \
    --a2l-zip /path/to/bosch_reference_a2l_hex.zip \
    -o out/ --evaluate
```

Or pass separate `--a2l` and `--hex` files:

```bash
python3 tools/edc17_locator/locate.py my_read.bin \
    --a2l /path/to/reference.a2l --hex /path/to/reference.hex \
    -o out/
```

Extend an existing XDF for the same software version:

```bash
python3 tools/edc17_locator/locate.py my_read.bin \
    --xdf SW1037550612_E70-E90_M57TU2/BMW_EDC17CP09_SW1037550612_E70-E90_M57TU2_v2.0.xdf \
    --a2l-zip /path/to/bosch_reference_a2l_hex.zip \
    -o out/ --evaluate
```

### Several software versions at once (two-stage batch)

When you have reads for several SW versions, `batch.py` runs stage 1 (below) on every read, then **stage 2 sibling matching**: a parameter placed in one SW is copied into another SW only when its bytes plus 16 bytes of context on each side occur exactly once in that build, at least 3 sibling SWs independently agree on the address, and the target passes the structure / alignment / firmware load-width checks. Only stage-1 placements are propagated, so errors cannot chain.

```bash
python3 tools/edc17_locator/batch.py \
    --bins /path/to/bins/ \
    --a2l-zip /path/to/bosch_reference_a2l_hex.zip \
    --repo . --out-version 2.1 -o out/ --evaluate
```

- `--bins` takes folders or globs of 2 MB internal-flash reads; the SW is taken from a `1037xxxxxx` folder/file name, else from the image. External-flash and EEPROM files are skipped. When a SW has both a plain and a `*bench*` read, the plain one is used unless `--prefer-bench`.
- With `--repo`, each SW's newest `SW<sw>_*/` XDF is extended (legacy entries kept) and written as `_v<out-version>.xdf` with a refreshed per-SW `README.md` (summary, changelog line, full table and constant indexes).
- Stage 1 does **not** seed from the base XDF unless `--xdf-seeds` is given: if the base XDF was produced by this tool, seeding with it would relabel `bracketed` placements as `verified` without new evidence.
- Writes per-SW reports, `A2L_vs_XDF_by_SW.xlsx` (Summary, Missing by SW, RE targets) and, with `--evaluate`, `sibling_evaluation.txt`.
- `--min-sources N` (default 3) and `--ctx N` (default 16) tune stage 2; `--no-sibling` runs stage 1 only.

### CLI Options (`locate.py`)

| Option | Meaning |
| :--- | :--- |
| `--a2l-zip PATH` | Zip archive containing one Bosch `.a2l` and one matching `.hex`/`.bin` |
| `--a2l PATH` / `--hex PATH` | Separate reference `.a2l` and `.hex`/`.bin` files |
| `--xdf PATH` | Optional base XDF for the same SW to extend (usable A2L entries also seed search) |
| `--no-xdf-seeds` | Extend `--xdf` without using its entries as seeds |
| `--translations PATH` | English names/descriptions JSON (auto-loads `tools/a2l_translations_en.json`) |
| `--sw ID` | Override auto-detected Bosch SW ID |
| `--author NAME` | XDF author field for fresh XDFs (default: `th3cavalry`) |
| `-o DIR` | Output directory (default: `locator_out/`) |
| `--cal-start` / `--cal-end` | Target calibration region (default: `0x180000`–`0x1FE900`) |
| `--code-start` / `--code-end` | Target code region to scan (default: `0x020000` to `--cal-start`) |
| `--evaluate` | Run independent accuracy self-checks (~4× runtime) and write `SW<sw>_evaluation.txt` |
| `--no-xlsx` | Write CSV files instead of `.xlsx` |

## How It Works

1. **Reference index (`a2l.py`):** Decodes every `CHARACTERISTIC` and `AXIS_PTS` using exact ASAP2 record layouts (including `RESERVED` padding bytes, `ALIGNMENT_WORD`/`ALIGNMENT_LONG`, and escaped `""` quotes) and assigns each parameter to its Bosch calibration module via the full `A9` module pointer table.
2. **TriCore code tracing (`tcdec.py`):** Built-in stdlib TC1.3 decoder (verified 0 mismatches against Capstone across 439k+ instructions) locates every `ld.a aX,[a9]#mod` and traces downstream struct field loads/stores (`ld.b/bu/h/hu/w`, `lea`) to record exact load widths and signedness at every referenced calibration address.
3. **Seeding & DP struct extension (`locator.py`):** Combines unique byte matches, structural inline map matching (`structmatch.py`), code-access fingerprints, and optional base-XDF anchors, then runs dynamic programming over each calibration module's field chain using code load widths, valid monotonic map headers, data correlation, and A2L physical limits.
4. **Gap alignment & post-processing:** Fits changed-struct gaps with data/structure confirmation, flags nearby byte-identical series copies as `{copy order unconfirmed}`, and enforces full record (header + axes + Z) non-overlap and duplicate-symbol checks (`xdf_out.py`).

5. **Sibling matching (`crossref.py`, batch only):** see above.

## Confidence Tiers

Run with `--evaluate` to measure accuracy directly on your own flash read (independent of code evidence). Measured on stock EDC17CP09 reads:

| Tier | Meaning | Typical accuracy |
| :--- | :--- | ---: |
| `verified` | Own evidence at that exact address (code load width, valid map structure, and/or matching data) | ~98–99% |
| `bracketed` | Between verified neighbours at the same offset shift | ~91–96% |
| `gap-aligned` | Fitted inside a changed struct and data/structure-confirmed | ~93–98% |
| `sibling-matched` | Batch stage 2: identical bytes + context of a sibling SW placement found exactly once in this build, 3+ siblings agree, structure/alignment/load width checked | ~97% (hold-out lower bound) |
| candidates | One-sided extension or unconfirmed gap fit (**workbook only, not written to XDF**) | ~75–83% |

## Known Limitations

- **Per-DTC diagnostic arrays excluded (`DFES`, `DFC`, `DINH`, `DDRC`, `DSCHED`):** Fault slot counts differ between builds (e.g., 965 vs 1,240 slots), so reference names cannot be mapped by position.
- **FLOAT32 parameters** are reported in the findings workbook only, not emitted to the XDF.
- **Identical-copy series** (e.g. `IVCtl_uSetPress*`) are byte-for-byte identical; these are tagged `{copy order unconfirmed}`.
- **Map orientation** follows Bosch `COLUMN_DIR` / TunerPro convention: A2L X axis maps to TunerPro rows (`y`), A2L Y axis maps to columns (`x`).
