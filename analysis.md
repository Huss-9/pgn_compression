# CDI Project - PGN Compression Analysis

## Dataset Overview

- **28,096 chess games** across 7 PGN files
- **Total original size:** 25,113,010 bytes (23.95 MB)
- **Source:** Lichess.org games (2013-2017)

### Per-File Breakdown

| File | Games | Size (MB) |
|------|-------|-----------|
| SetPartides1.pgn | 1,840 | 1.63 |
| SetPartides2.pgn | 4,323 | 3.71 |
| SetPartides3.pgn | 3,334 | 2.96 |
| SetPartides4.pgn | 2,714 | 2.40 |
| SetPartides5.pgn | 6,163 | 5.38 |
| SetPartides6.pgn | 5,000 | 4.43 |
| SetPartides7.pgn | 4,722 | 3.45 |
| **Total** | **28,096** | **23.95** |

## PGN Structure

### Content Distribution

| Component | Bytes | % of Data |
|-----------|-------|-----------|
| Metadata (headers) | 11,295,424 | 45.0% |
| Moves (algebraic notation) | 13,817,586 | 55.0% |
| **Total** | **25,113,010** | **100%** |

### Game Statistics

- **Total moves:** 1,881,685
- **Average moves per game:** 67.0
- **Total eval annotations:** 176,858
- **Average eval annotations per game:** 6.3

---

## Metadata Analysis

### Field Distribution & Compressibility

| Field | Occurrences | Unique Values | Reuse Ratio | Compressibility |
|-------|-------------|---------------|-------------|-----------------|
| Result | 28,096 | 4 | 7,024x | Trivial (2 bits) |
| Termination | 28,096 | 4 | 7,024x | Trivial (2 bits) |
| UTCDate | 28,096 | 10 | 2,810x | 4 bits index |
| Event | 28,096 | 50 | 562x | 6 bits index |
| ECO | 28,096 | 388 | 72x | 9 bits index |
| TimeControl | 28,096 | 320 | 88x | 9 bits index |
| Opening | 28,096 | 1,608 | 17.5x | 11 bits index |
| WhiteElo | 28,096 | 1,528 | 18.4x | 11 bits (int) |
| BlackElo | 28,096 | 1,510 | 18.6x | 11 bits (int) |
| WhiteRatingDiff | 28,014 | 440 | 63.7x | 9 bits (signed) |
| BlackRatingDiff | 28,014 | 444 | 63.1x | 9 bits (signed) |
| White | 28,096 | 13,390 | 2.1x | 14 bits index |
| Black | 28,096 | 13,465 | 2.1x | 14 bits index |
| UTCTime | 28,096 | 14,442 | 1.9x | 17 bits (packed) |
| Site | 28,096 | 28,096 | 1.0x | 15 bits (game hash suffix) |

### Result Distribution

| Result | Count | % |
|--------|-------|---|
| 1-0 (White wins) | 14,082 | 50.1% |
| 0-1 (Black wins) | 13,011 | 46.3% |
| 1/2-1/2 (Draw) | 999 | 3.6% |
| * (Unknown) | 4 | 0.01% |

### Termination Distribution

| Termination | Count |
|-------------|-------|
| Normal | 19,068 |
| Time forfeit | 8,913 |
| Abandoned | 112 |
| Rules infraction | 3 |

### ECO Code Distribution (Top 10)

| ECO | Count | Typical Opening |
|-----|-------|-----------------|
| A00 | 1,919 | Irregular Openings |
| C00 | 1,386 | French Defense |
| A40 | 1,356 | Queen's Pawn |
| B01 | 1,248 | Scandinavian |
| D00 | 1,104 | Queen's Pawn Game |
| B00 | 1,038 | King's Pawn |
| C41 | 997 | Philidor Defense |
| C20 | 948 | King's Pawn Game |
| B20 | 651 | Sicilian Defense |
| C40 | 506 | King's Knight |

### Metadata Compression Potential

| Field | Avg Orig Bytes/Game | Target Bytes/Game | Ratio |
|-------|---------------------|-------------------|-------|
| Event | 33.0 | 1.00 | 33.0x |
| Site | 37.0 | 4.00 | 9.2x |
| White | 18.5 | 2.00 | 9.3x |
| Black | 18.5 | 2.00 | 9.3x |
| Result | 14.1 | 0.25 | 56.6x |
| UTCDate | 22.0 | 2.00 | 11.0x |
| UTCTime | 20.0 | 3.00 | 6.7x |
| WhiteElo | 17.0 | 2.00 | 8.5x |
| BlackElo | 17.0 | 2.00 | 8.5x |
| ECO | 11.0 | 1.00 | 11.0x |
| Opening | 42.5 | 2.00 | 21.2x |
| TimeControl | 20.8 | 1.00 | 20.8x |
| Termination | 23.9 | 0.25 | 95.7x |
| WhiteRatingDiff | 22.5 | 2.00 | 11.2x |
| BlackRatingDiff | 22.5 | 2.00 | 11.2x |
| **TOTAL** | **340.4** | **26.50** | **12.8x** |

Total metadata: 9.1 MB original → 0.71 MB compressed (without residual entropy coding).

---

## Move Analysis

### Top 30 Most Common Moves

| Move | Count | Move | Count |
|------|-------|------|-------|
| O-O | 35,781 | h4 | 10,027 |
| Nf3 | 27,315 | a4 | 9,849 |
| e4 | 26,209 | Bd3 | 9,787 |
| d4 | 24,886 | a3 | 9,768 |
| Nf6 | 24,564 | a5 | 9,696 |
| e5 | 23,788 | h5 | 9,664 |
| d5 | 22,448 | O-O-O | 9,474 |
| Nc3 | 20,723 | Be2 | 9,303 |
| Nc6 | 20,393 | Bc4 | 9,267 |
| c5 | 16,289 | exd5 | 8,471 |
| e6 | 15,016 | Bf4 | 8,457 |
| c4 | 14,956 | cxd4 | 7,986 |
| d6 | 12,760 | Nxd4 | 7,942 |
| f4 | 12,451 | Qd2 | 7,872 |
| b5 | 11,646 | dxe5 | 7,829 |

### Top 15 Move Bigrams (order-1 transitions)

| Transition | Count | Transition | Count |
|------------|-------|------------|-------|
| e4 → e5 | 7,241 | e4 → c5 | 3,115 |
| e5 → Nf3 | 4,533 | Nf6 → Nc3 | 2,583 |
| Nf3 → Nc6 | 4,332 | d4 → exd4 | 2,413 |
| d4 → d5 | 4,305 | Nf3 → d6 | 2,366 |
| d5 → exd5 | 4,246 | e4 → e6 | 2,117 |
| O-O → O-O | 3,667 | c5 → Nf3 | 2,110 |
| Nf3 → Nf6 | 2,088 |
| e5 → dxe5 | 2,043 |

### Character Set

- **Metadata:** 66 unique characters
- **Moves:** 31 unique characters (heavily dominated by: space, digits 0-9, letters a-h, KQRBN, x, +, #, -, =)

### Entropy Analysis (Move Encoding)

| Model | bits/move | Total KB | Compression (vs 2B/move) |
|-------|-----------|----------|---------------------------|
| Uniform (12.3 bits) | 12.34 | 2,838 | 1.29x |
| Order-0 (Huffman) | 9.14 | 2,100 | 1.75x |
| Order-1 context (PPM) | 6.98 | 1,603 | 2.29x |
| Order-2 context (PPM) | **3.13** | **719** | **5.11x** |
| Naive 2 bytes/move | 16.00 | 3,675 | 1.00x |

Context model details:
- Order-1: 4,438 unique contexts (3,244 appear multiple times)
- Order-2: 336,558 unique contexts (166,409 appear multiple times)

---

## Standard Compressor Benchmarks

All tests run on concatenated PGN text (25,113,010 bytes).

| Compressor | Level | Compressed (bytes) | Ratio | % of original |
|------------|-------|--------------------|-------|---------------|
| gzip | -1 | 9,005,617 | 2.79x | 35.9% |
| gzip | -6 | 7,247,895 | 3.47x | 28.9% |
| gzip | -9 | 7,120,832 | 3.53x | 28.4% |
| bzip2 | -1 | 5,353,260 | 4.69x | 21.3% |
| bzip2 | -6 | 4,499,818 | 5.58x | 17.9% |
| **bzip2** | **-9** | **4,358,751** | **5.76x** | **17.4%** |
| xz/lzma | -1 | 6,498,064 | 3.86x | 25.9% |
| xz/lzma | -6 | 4,766,112 | 5.27x | 19.0% |
| xz/lzma | -9 | 4,705,408 | 5.34x | 18.7% |
| zstd | -1 | 7,750,852 | 3.24x | 30.9% |
| zstd | -10 | 5,822,729 | 4.31x | 23.2% |
| zstd | -19 | 4,912,351 | 5.11x | 19.6% |

**Best general-purpose compressor:** bzip2 -9 at **5.76x**

---

## Transform + Compress Prototype Results

Naive prototype: metadata dictionaries + 2-byte move codes → standard compressor.

| Pipeline | Size (bytes) | Cumulative Ratio |
|----------|-------------|-----------------|
| Original PGN text | 25,113,010 | 1.00x |
| After binary transform (no compression) | 9,689,570 | 2.59x |
| Transform + zlib -1 | 4,246,551 | 5.91x |
| Transform + zlib -9 | 4,044,940 | 6.21x |
| Transform + bz2 -1 | 3,420,217 | 7.34x |
| **Transform + bz2 -9** | **3,086,722** | **8.14x** |
| Transform + lzma -0 | 3,669,352 | 6.84x |
| Transform + lzma -6 | 3,090,624 | 8.13x |
| Transform + lzma -9 | 3,090,624 | 8.13x |

**Result:** Binary transform alone gives 2.59x. Transform + bz2 yields **8.14x** — a 41% improvement over raw bz2 (5.76x). This is with a naive 2-byte move encoding and no context modeling.

---

## Theoretical Compression Limits

Combining metadata dictionary encoding + order-2 PPM move encoding:

| Component | Original (KB) | Compressed (KB) | Ratio |
|-----------|---------------|-----------------|-------|
| Metadata (dictionary encoded) | 9,118 | 712 | 12.8x |
| Moves (order-2 PPM) | 13,818 | 719 | 19.2x |
| **Total** | **22,936** | **1,431** | **~16x** |

With residual LZMA/BWT on the combined binary stream, the ratio could approach **18-20x**.

---

## Algorithm Proposals

### Option A: Transform + LZMA (Simplest)
**Expected ratio: ~10x**

1. Parse PGN → structured records
2. Global dictionaries for all metadata string fields → uint16 indices
3. Global move table → 2-byte uint16 per move
4. Packed bits for Result (2b), Termination (2b), Date, Elo
5. Final: `lzma.compress(serialized_binary)`

**Pros:** Python stdlib only, very fast, simple implementation (~200 lines)
**Cons:** Leaves ~40% compression on the table

---

### Option B: Custom Token-Level LZ77
**Expected ratio: ~12x**

1. Tokenize PGN into token stream (metadata keys, metadata values, move IDs)
2. Implement LZ77 sliding window matching on **tokens** (not chars)
3. Finds repeated opening sequences across games (e.g., `e4 e5 Nf3 Nc6` appears thousands of times)
4. Unmatched tokens: Huffman-coded from pre-computed frequencies
5. Match lengths/distances: variable-length integer codes

**Pros:** True custom LZ implementation, exploits inter-game redundancy via token-level matching
**Cons:** ~500 lines of Python, hash-chain matching implementation needed

---

### Option C: PPM Move Encoder + LZMA (Recommended)
**Expected ratio: ~15x**

1. **Metadata:** Dictionary indices + packed bitfields per field
2. **Moves:** Build order-1 Markov model; encode each move via arithmetic coding conditional on previous move, with escape symbol for unseen transitions
3. **Residual:** Apply `lzma.compress` on the final bitstream

**Pros:** Gets within ~20% of Shannon limit for moves; uses Python stdlib for LZMA
**Cons:** Need to implement arithmetic coder (~150 lines of Python)

---

### Option D: Full PPM + Custom BWT Pipeline (Maximum Ratio)
**Expected ratio: ~18-20x**

1. Encode moves with order-2 backoff PPM using arithmetic coding
2. Encode metadata as packed binary records
3. Concatenate all games into a token stream
4. Apply custom **Burrows-Wheeler Transform → Move-to-Front → Run-Length → Huffman** pipeline

**Pros:** Theoretically highest ratio, demonstrates deep compression knowledge
**Cons:** Complex implementation (~800 lines), BWT + MTF + RLE + Huffman from scratch
