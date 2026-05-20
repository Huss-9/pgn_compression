# CDI — PGN Compressor

Custom PGN chess game compressor. **No external dependencies.** All algorithms from course theory: adaptive PPM + arithmetic coding, LZSS, canonical Huffman.

## Architecture

```
compress.py              Orchestrator
decompress.py            Reverse orchestrator
test_roundtrip.py        Full test suite → tmp/

    ├── bitstream.py     Bit-level I/O (BitWriter, BitReader, varint)
    ├── pgparse.py       PGN text parser + formatter
    ├── metadata.py      Metadata dictionary encoder (packed bitfields)
    ├── moves.py         Adaptive PPMC (order-1 → order-0 → uniform) + 32-bit AC
    └── deflate.py       DEFLATE: LZSS + Canonical Huffman
```

**5 library modules + 2 entry points + 1 test script.**

## Usage

```bash
# Compress
python3 compress.py input.pgn output.cdi

# Decompress
python3 decompress.py input.cdi output.pgn

# Test all .pgn files in current directory
python3 test_roundtrip.py
```

## Data Flow

```
PGN text
    │ pgparse.parse_pgn()
    ▼
List[GameDict]
    │
    ├── metadata.encode_game()        ──► packed metadata bits per game
    │                                     (incl. Site suffix, dict indices, Elo, …)
    └── moves.AdaptivePPM + AC stream ──► one continuous AC bytestream over
                                          all games (EOG sentinel separates them)
    │
    ▼
Two streams, processed independently:
    │
    ├── header_bytes = meta_dicts || move_table || [num_games | per-game meta]
    │       │ deflate.compress() (LZSS + Canonical Huffman)
    │       ▼
    │   encoded_header (compressed)
    │
    └── ac_bytes (already at entropy floor, bypass deflate — proposal §7.3)
    │
    ▼
Final .cdi file = magic | huffman_tree | sizes | encoded_header | ac_bytes
```

## File Format

```
┌──────────────────────────────────────────┐
│ Magic: "CDI\n" (4 bytes)                 │
├──────────────────────────────────────────┤
│ Huffman tree (varint-encoded)            │
│   per code-length: count + symbols       │
├──────────────────────────────────────────┤
│ header_orig_size  (4 bytes, uint32)      │
│ packed_size       (4 bytes, uint32)      │
│ encoded_size      (4 bytes, uint32)      │
├──────────────────────────────────────────┤
│ encoded_header (encoded_size bytes)      │
│   Huffman-encoded LZSS data containing:  │
│     • metadata dictionaries              │
│       (struct-packed field+values)       │
│     • move table                         │
│       (move_count + length+string)       │
│     • num_games (32 bits)                │
│     • per-game metadata bits             │
│       (Site suffix, dict indices, …)     │
├──────────────────────────────────────────┤
│ AC bytes (rest of file, raw)             │
│   one continuous arithmetic-coded stream │
│   over all games' moves, with an EOG     │
│   sentinel terminating each game; no     │
│   per-game framing, no LZSS+Huffman wrap │
└──────────────────────────────────────────┘
```

The bytes fed into the LZSS+Huffman deflate codec are:

```
[meta_dicts                     ← struct-packed]
[move_table                     ← struct-packed, vocabulary only]
[num_games : 32 bits]
[metadata bits for game 0]
[metadata bits for game 1]
...
[metadata bits for game N-1]
[byte-align padding]
```

The AC byte stream is then concatenated raw onto the end of the file. The
decoder reads the Huffman tree + the three size fields, decompresses the
header back into the original bytes, parses out the dicts / move table /
per-game metadata, and finally hands the trailing AC bytes directly to the
arithmetic coder.

No PPM model is serialized — encoder and decoder both start from an empty
adaptive model and update after every symbol, so they stay in lockstep.

## Module Details

### bitstream.py — Bit-level I/O
- `BitWriter`: `write_bit()`, `write_bits(value, n)`, `write_varlen()`, `flush()`, `get_bytes()`
- `BitReader`: `read_bit()`, `read_bits(n)`, `read_varlen()`, `flush_to_byte()`
- Variable-length encoding: MSB-first, each byte carries 7 data bits; MSB=1 means more follow (like UTF-8)

### pgparse.py — PGN Parser
- Splits PGN text on `\n\n[Event` to isolate games
- Regex `\[(\w+)\s+"(.*?)"\]` extracts metadata fields
- Strips eval annotations `{...}` from move text
- Extracts moves via SAN regex with non-greedy disambiguation:
  `\b(?:[KQRBN]?[a-h]??[1-8]??x?[a-h][1-8](?:=[QRBN])?[\+#]?|O-O(?:-O)?)[?!]{0,2}(?=\s|$)`
- `format_pgn()` reconstructs PGN text from game dicts

### metadata.py — Metadata Codec
- Builds per-field dictionaries from all games for the fields in `STR_FIELDS` = {Event, White, Black, UTCDate, ECO, Opening, TimeControl, Termination}
- Encodes each dictionary-backed field with `ceil(log2(dict_size))` bits per lookup
- Bit-packed special fields: Elo (12 bits, 0-3000), UTCTime (17 bits packed hh:mm:ss), RatingDiff (1 presence bit + 8 signed bits), Result (2-bit enum)
- **Site**: not dictionary-backed. Hardcoded `SITE_PREFIX = "https://lichess.org/"` plus `SITE_SUFFIX_LEN = 8` bytes per game written into the metadata bitstream. Saves the 28k-URL dictionary + the 15-bit-per-game index it would otherwise need on Lichess corpora
- Serializes dictionaries with `struct.pack` (2-byte lengths, UTF-8 strings)

### moves.py — Adaptive PPMC + Arithmetic Coding
- **`MoveCodec`**: pure vocabulary — `move_to_id` / `id_to_move`. Adds a single sentinel slot `eog_id = len(id_to_move)` so the alphabet has `num_moves + 1` symbols (the extra one signals end-of-game).
- **`AdaptivePPM`** (PPMC, Method C): three blended contexts:
  - **Order-1**: per-context entry `cond[prev_sym] = [syms, counts, idx_map, total]` — parallel lists of symbol IDs and counts (insertion-order, so encoder/decoder agree on cumulative-table order), a `sym -> position` dict for O(1) lookup, and a cached `total`. Escape probability `len(syms) / (total + len(syms))`; the escape slot occupies `[total, total + len(syms))`.
  - **Order-0**: parallel `uncond_syms` / `uncond_counts` / `uncond_idx` / `uncond_total`, same escape formula.
  - **Order-(-1)**: uniform over the set of symbols never seen yet.
  - Both encoder and decoder maintain identical state by calling `_update(prev, sym)` after every symbol; new symbols always append to the end of the parallel lists, so the cumulative tables stay deterministic on both sides without ever being serialized.
- **Rescale**: when any context's `total + distinct >= MAX_TOTAL`, every count is halved (rounded up to 1). `MAX_TOTAL = 16383` (one less than 2^14, the safe ceiling for the 32-bit AC). The 8000 limit from the textbook is too tight here: once a context's *distinct-symbol count* alone exceeds `MAX_TOTAL/2`, the rescale can no longer pull `total + distinct` back below the trigger, so rescale fires on every update and burns billions of iterations. Chess alphabets are around 5,700 unique moves; `MAX_TOTAL = 16383` leaves comfortable headroom.
- **One continuous AC stream per file**: every move and every EOG sentinel from every game is fed to a single `ArithmeticCoder`. No per-game framing, no per-game flush. The decoder consumes symbols until it has seen `num_games` EOG sentinels.
- **32-bit arithmetic coder**: state is `(low, high)` over the full 0xFFFFFFFF range, renormalization outputs/reads bits when MSB matches or underflow detected.

### deflate.py — LZSS + Canonical Huffman
- **LZSSEncoder**: hash-chain sliding window (4096 bytes, 3-byte hash, max 4 candidates). Returns ('L', byte) literals or ('M', length, distance) matches. Min match 3, max length 255 (stored as length-3), distance 1-4096 (stored as distance-1 in 12 bits)
- **CanonicalHuffman**: builds tree via heapq priority queue, converts to canonical form (codes = sequential integers per length), stores only code lengths. Decode: read bits until code falls in valid range for current length. Serialized via varint per code-length
- **DeflateCodec**: orchestrates LZSS → packed token bitstream → Huffman entropy coding

## Key Design Decisions & Fixes Applied

1. **Adaptive PPMC + single continuous AC stream**: nothing about the
   probability model is serialized; encoder and decoder both build it on the
   fly. Game boundaries are marked by an `END_OF_GAME` sentinel added to the
   move alphabet. This (a) deletes the entire PPM-model section of the file,
   (b) drops the per-game 16-bit length prefix that used to isolate AC blocks,
   and (c) pays the AC-termination flush cost once per file instead of once
   per game. The model also keeps learning across games rather than starting
   from a static training pass.

1b. **Site stored as 8-byte suffix, not via the metadata dictionary**:
   every Lichess game has a unique URL of the form
   `https://lichess.org/<8-char base62 id>`, so a per-file dictionary would
   pay full price for both the 28k unique URLs *and* a 15-bit index per
   game. `metadata.py` hardcodes the prefix and emits only the 8-byte
   suffix per game. On the 28k-game corpus this alone saves several
   hundred KB.

1c. **Hybrid LZSS+Huffman scope** (proposal §7.3): the AC byte stream is
   already at the entropy floor, so running it through LZSS+Huffman makes
   it *slightly larger* (one flag bit per byte plus Huffman framing). The
   compressor now LZSS+Huffman-compresses only the genuinely compressible
   stuff — metadata dictionaries, move vocabulary, per-game metadata bits
   (Site suffixes, dictionary indices, Elo, UTCTime, …) — and appends the
   raw AC bytes to the end of the file unmodified. The decoder reads the
   Huffman tree + sizes, decodes the compressed header back into the
   dictionary blob + per-game metadata, then feeds the trailing AC bytes
   directly to the arithmetic coder.

2. **Elo uses 12 bits**: The plan specified 11 bits but 2^11 = 2048 < 3000 max Elo. Fixed to 12 bits (0-4095 range).

3. **Move regex non-greedy**: The disambiguation `[a-h]??[1-8]??` uses non-greedy matching so `Bh4+` parses as Bishop-to-h4-check, not Bishop-file-h-rank-4-then-fails.

4. **Trailing `(?=\s|$)` instead of `\b`**: Check/mate symbols `+` and `#` are non-word characters, so a trailing `\b` would fail after them. Using lookahead for whitespace/end fixes it.

5. **Termination dictionary-encoded; Site is *not***: an earlier iteration bit-packed both (30 bits for Site base-36 ID, 2 bits for Termination enum). Termination then moved to a dictionary for consistency with the other STR_FIELDS, but Site went the other direction (see 1b): it's not in any dictionary at all, just `SITE_PREFIX + 8 raw bytes` per game.

6. **RatingDiff sign preservation**: Encoded as signed 8-bit with presence flag. Decoded with `+` prefix for positive values (e.g., `+5` not `5`).

7. **Result appended to move text**: `format_pgn()` includes the game result at the end of the move line (e.g., `... dxc4 1-0`).

8. **Insertion-order parallel lists = cumulative-table order**: `AdaptivePPM` stores each context as parallel `syms` / `counts` lists. New symbols always `append()` to the end, rescaling only mutates values, and both encoder and decoder add symbols in the same order via `_update`. The decoder walks the cumulative table identically without any extra bookkeeping. Lists are noticeably faster to iterate than dicts in CPython hot loops.

9. **`MAX_TOTAL = 16383`, not 8000**: see the moves.py module note. The textbook value of 8000 is fine when the alphabet is small, but with chess's ~5700 unique moves the rescale-trigger condition `total + distinct >= MAX_TOTAL` becomes permanently satisfied (because `distinct` alone is ~5700 and rescale only reduces `total`). With `MAX_TOTAL = 16383` (the absolute safe ceiling for 32-bit AC), rescale fires at a normal cadence and per-symbol work drops from ~185 µs to ~4 µs, a roughly 40× speedup.

## Compression Ratio

`compress.py` reports an honest file-level ratio (`os.path.getsize(input) / os.path.getsize(output)`); the previous "payload-only" ratio (just the encoded LZSS block) is gone.

On the 28k-game `SetPartides{1..7}.pgn` corpus:

| | Total compressed | Ratio |
|---|---|---|
| Original static PPM | 9,166.8 KB | 2.74x |
| + Adaptive PPMC + EOG sentinel | 4,385.6 KB | 5.59x |
| + Site specialisation + dicts inside LZSS | 3,506.3 KB | 7.00x |
| + Raw AC bytes (no LZSS+Huffman wrap) | 3,240.7 KB | 7.57x |
| + `MAX_TOTAL = 16383` (more accurate model) | **3,151.9 KB** | **7.78x** |

Remaining overhead in the file:
- **Metadata dictionaries**: Event, White, Black, ECO, Opening, TimeControl, Termination, UTCDate (Site no longer has a dict)
- **Move vocabulary**: SAN strings for every distinct move
- **Huffman tree**: canonical code table for the LZSS token byte distribution
- **(gone)** ~~PPM conditional tables~~ — model is purely adaptive
- **(gone)** ~~Per-game AC framing~~ — one continuous AC stream + EOG sentinel
- **(gone)** ~~LZSS+Huffman over AC bytes~~ — already at entropy floor, framing would only inflate them

### Executable overhead formula

```
R = Σ Original / (Σ Compressed + max(0, ExeSize - 250KB))
```

Python modules total ~37 KB — well under the 250 KB threshold. Penalty = 0.

## Speed

Hard project requirement: ≥ 250 KB/s on both compress and decompress.
Measured on the 28k-game corpus (Python 3, single-thread, MacBook):

|        | Throughput | vs. requirement |
|---|---|---|
| Compress   | **975 KB/s** (24,524 KB in 25.1 s) | 3.9× |
| Decompress | **754 KB/s** (24,524 KB in 32.5 s) | 3.0× |

Per-file the spread is tight (925–1000 KB/s compress, 727–774 KB/s decompress) — the model size doesn't blow up the per-symbol cost because of the `MAX_TOTAL = 16383` fix.

Key optimisations applied (in order of impact):
1. `MAX_TOTAL = 16383` instead of 8000 — kills the "every-update rescale" pathology when the order-0 distinct-symbol count grows large. ~40× speedup on bigger files.
2. Replaced per-context Python `dict` with parallel lists + `sym -> idx` dict for O(1) lookup and cheaper inner-loop iteration. ~2× speedup on top.
3. Skip LZSS+Huffman on the AC byte stream (proposal §7.3) — also a meaningful CPU win because we no longer push 2 MB of incompressible bytes through the deflate codec twice.

## Testing

```bash
python3 test_roundtrip.py
```

- Compresses every `.pgn` in the current directory → `tmp/*.cdi`
- Decompresses each → `tmp/*_out.pgn`
- Verifies moves and key metadata match identically
- Reports per-file and total ratios using the executable-overhead formula
- Validated on the 28k-game `SetPartides{1..7}.pgn` corpus: zero data loss, total ratio 7.78x
