# EDC17CP09 XDF Generator & Validator Tools

Standalone, generic Python 3.10+ tools for generating and validating TunerPro `.xdf` calibration definitions for any BMW Bosch **EDC17CP09** (Infineon TC1796, DDE73 / DDE73a) 2 MB internal flash binary using your own Bosch A2L + HEX reference.

> **Disclaimer:** Work in progress. We assume no liability for any damage to your ECU, engine, or vehicle. Always verify addresses, axes, scaling, and Bosch checksums before flashing. No tuning or emissions removal support is provided.
> **No proprietary files:** Proprietary Bosch A2L/HEX reference files and ECU binaries are not included in this repository — supply your own via `--a2l-zip` or `--a2l` + `--hex`.

## Contents

| Path | Purpose |
| :--- | :--- |
| [`edc17_locator/`](./edc17_locator/) | Stdlib seed-and-extend A2L parameter locator (`locate.py`) with built-in TriCore TC1.3 decoder, DP struct matcher, findings workbook generator, and `--evaluate` accuracy self-checks |
| [`edc17_locator/batch.py`](./edc17_locator/batch.py) | Two-stage batch over several SW reads: stage 1 locator on every read, then stage 2 sibling matching (a parameter placed in one SW is copied into another when its bytes + context occur exactly once there, 3+ siblings agree, and structure/alignment/load width check out); extends each SW's XDF, refreshes its README, and writes a cross-SW `A2L_vs_XDF_by_SW.xlsx` (missing parameters per SW + reverse-engineering targets) |
| [`validate_xdf.py`](./validate_xdf.py) | Strict XDF-vs-binary validator (AST-safe equation checker, calibration bounds, zero Z-data overlaps, zero real axis-vs-Z collisions, natural 16/32-bit alignment, Bosch header & monotonic-axis checks, duplicate symbol & unused category checks) |
| [`regroup_xdf.py`](./regroup_xdf.py) | Regroups an XDF into 30 function-based folders, expands Bosch symbols into readable titles (`a2l_translations_en.json` + mechanical expansion), moves symbol/tier into descriptions, adds the A2L size check (`a2l_axis_limits.json`) and can restore dropped legacy tables (`--restore`) |
| [`tier_xdf.py`](./tier_xdf.py) | Judges every table/constant against its stock bin (A2L value limits in `a2l_value_limits.json`, flat/blank, axis order, size check, cross-SW failures) and writes a CORE XDF plus an evidence CSV per SW. Bins are only read, never copied |
| [`add_confirmed_maps.py`](./add_confirmed_maps.py) | Adds maps listed by an independent map finder (`external_maplists.json`: address, size, kind only) after checking both axes are ascending in the stock bin (layout: Y axis, X axis, data), copies scaling from a same-kind map (flagged unverified), removes overlapping research entries, and propagates to sibling SWs by axis-byte signature (ambiguous hits resolved by the offset of unique anchors). Writes `external_confirmed.json`, which `tier_xdf.py` uses to keep confirmed maps in CORE |
| [`fix_trqlimpdiff.py`](./fix_trqlimpdiff.py) | One-off correction: relabels the exhaust-backpressure torque limiter that older releases called `ETCtl_qPoI1Min_MAP` (Nm / rpm / hPa) |
| `a2l_axis_limits.json`, `a2l_value_limits.json` | Derived per-symbol maximum axis points and value ranges from the Bosch reference A2L (numbers only, no A2L content) |
| `a2l_translations_en.json` | Verified English titles and descriptions for Bosch A2L symbols |
| `requirements.txt` | Optional dependencies (`openpyxl` for `.xlsx` reports; core tools require Python 3.10+ stdlib only) |

## Quick Start

### 1. Generate a fresh XDF for an unlisted EDC17CP09 SW binary

```bash
python3 tools/edc17_locator/locate.py /path/to/my_2mb_flash.bin \
    --a2l-zip /path/to/bosch_reference_a2l_hex.zip \
    -o out/ --evaluate
```

*(You can also pass `--a2l /path/to/ref.a2l --hex /path/to/ref.hex`, or `--xdf path/to/existing.xdf` to extend an existing XDF for the same SW. See [`edc17_locator/README.md`](./edc17_locator/README.md) for all options.)*

### 2. Rebuild several SWs at once (adds sibling-matched entries)

```bash
python3 tools/edc17_locator/batch.py --bins /path/to/bins/ \
    --a2l-zip /path/to/bosch_reference_a2l_hex.zip \
    --repo . --out-version 2.1 -o out/ --evaluate
```

### 3. Validate any XDF against its 2 MB flash binary

```bash
python3 tools/validate_xdf.py out/SW1037XXXXXX_located.xdf /path/to/my_2mb_flash.bin
```

`validate_xdf.py` returns exit code `0` only when every check passes (`0` out-of-bounds, `0` Z-data overlaps, `0` real axis-vs-Z collisions, `0` misaligned 16/32-bit entries, `0` duplicate Bosch symbols, `0` header mismatches, `0` non-monotonic/constant axes, `0` bad/scientific equations, `0` bad/unused categories, `0` duplicate UIDs). Shared `AXIS_PTS` tables (`{shared axis}`) referencing the same bytes as their consumer maps' X/Y axes are counted separately as `SharedAxisRefs`.

### 4. Build the friendly full + CORE editions

```bash
python3 tools/regroup_xdf.py in_v2.1.xdf out_v2.5.xdf --version v2.5          # folders, readable names, size check
python3 tools/tier_xdf.py xdf_dir/ bins_dir/ out/                              # *_CORE_v2.5.xdf + evidence_<SW>.csv (needs your stock bins)
```
