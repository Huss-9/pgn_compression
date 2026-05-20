# CDI — PGN Compressor

Custom PGN chess game compressor. **No external dependencies.** Algorithms from course theory: static Huffman coding, LZSS, canonical Huffman. Chess-aware move compression via legal-move indexing with piece-square-table ordering.

## Architecture

```
compress.py              Orchestrator
decompress.py            Reverse orchestrator
test_roundtrip.py        Full test suite → tmp/

    ├── bitstream.py     Bit-level I/O (BitWriter, BitReader, varint)
    ├── pgparse.py       PGN text parser + formatter
    ├── metadata.py      Metadata dictionary encoder (packed bitfields)
    ├── moves.py         Move encoder: legal-move index → static Huffman
    ├── chess_board.py   Full bitboard chess engine + static Huffman codec
    └── deflate.py       DEFLATE: LZSS + Canonical Huffman
```

**6 library modules + 2 entry points + 1 test script.**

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
    ├── metadata.encode_game()            ──► packed metadata bits per game
    │                                         (incl. Site suffix, dict indices, Elo, …)
    └── moves.MoveEncoder.encode_games()  ──► Huffman-coded move-index bytestream
        │  For each move:                     over all games (no per-game framing)
        │    1. Generate legal moves (chess_board.Board)
        │    2. Sort by piece-square-table score (descending)
        │    3. Find move index in sorted list
        │    4. huffman_encode(index, writer)
    │
    ▼
Two streams, processed independently:
    │
    ├── header_bytes = meta_dicts || [num_games | per-game meta]
    │       │ deflate.compress() (LZSS + Canonical Huffman)
    │       ▼
    │   encoded_header (compressed)
    │
    └── move_bytes (already compact, bypass deflate)
    │
    ▼
Final .cdi file = magic | huffman_tree | sizes | encoded_header | move_bytes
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
│     • num_games (32 bits)                │
│     • per-game metadata bits             │
│       (Site suffix, dict indices, …)     │
├──────────────────────────────────────────┤
│ Move bytes (rest of file, raw)           │
│   static Huffman-coded legal-move        │
│   indices for all games concatenated;    │
│   each game's move_count is stored in    │
│   the per-game metadata (9 bits), so     │
│   no per-game framing is needed          │
└──────────────────────────────────────────┘
```

The bytes fed into the LZSS+Huffman deflate codec are:

```
[meta_dicts                     ← struct-packed]
[num_games : 32 bits]
[metadata bits for game 0]
[metadata bits for game 1]
...
[metadata bits for game N-1]
[byte-align padding]
```

The move byte stream is then concatenated raw onto the end of the file. The
decoder reads the Huffman tree + the three size fields, decompresses the
header back into the original bytes, parses out the dicts / per-game
metadata (including each game's move count), and then decodes the trailing
move bytes by replaying legal-move generation on the board for each game.

No move vocabulary or model is serialized — encoder and decoder both
regenerate legal moves from the board state and use the same deterministic
sort order (piece-square-table score, descending), so they stay in lockstep.

## Module Details

### bitstream.py — Bit-level I/O
- `BitWriter`: `write_bit()`, `write_bits(value, n)`, `write_varlen()`, `write_bytes()`, `flush()`, `get_bytes()`
- `BitReader`: `read_bit()`, `read_bits(n)`, `read_varlen()`, `read_bytes()`, `flush_to_byte()`
- Variable-length encoding: MSB-first, each byte carries 7 data bits; MSB=1 means more follow (like UTF-8/LEB128)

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
- Bit-packed special fields: move_count (9 bits, 0-511), Elo (12 bits, 0-3000), UTCTime (17 bits packed hh:mm:ss), RatingDiff (1 presence bit + 8 signed bits), Result (2-bit enum)
- **Site**: not dictionary-backed. Hardcoded `SITE_PREFIX = "https://lichess.org/"` plus `SITE_SUFFIX_LEN = 8` bytes per game written into the metadata bitstream. Saves the 28k-URL dictionary + the 15-bit-per-game index it would otherwise need on Lichess corpora
- Serializes dictionaries with `struct.pack` (2-byte lengths, UTF-8 strings)

### chess_board.py — Bitboard Chess Engine + Huffman Codec (992 lines)
The largest module. Provides the full chess rules engine and the move coding layer.

- **Bitboard representation**: 64-bit integers for each piece type (`pawns`, `knights`, `bishops`, `rooks`, `queens`, `kings`) and each color (`white`, `black`), plus `occupied` aggregate. Uses `__slots__` for memory efficiency.
- **Magic bitboards**: precomputed sliding-piece attack tables for bishops (9-bit index) and rooks (12-bit index) using Stockfish-derived magic numbers. The `ATTACKS` table is 88,772 entries, populated at import time. Leaper attacks (knight, king, pawn) use simple 64-entry lookup tables.
- **Precomputed tables**: `BETWEEN[a][b]` (squares strictly between a and b along a ray), `RAYS[a][b]` (full ray through both squares). Used for pin detection and check evasions.
- **Legal move generation** (`Board.legal_moves()`): generates all legal moves into a reusable list. Handles normal moves, castling (Chess960-compatible internal representation — rook squares stored directly), en passant, promotions, pins (`_slider_blockers`), and check evasions. Illegal moves from pinned pieces are filtered post-generation.
- **Move scoring** (piece-square tables): each move gets a 32-bit score composed of:
  - Promotion type (bits 26+)
  - Capture flag (bit 25)
  - Defending-pawn safety score (bits 22–24): higher score if destination is not defended by enemy pawns
  - Piece-square-table delta (bits 12–21): how much the PST evaluation improves
  - To-square and from-square (bits 0–11): tiebreaker for determinism
- **Deterministic sort order**: `legals.sort(key=lambda m: m[0], reverse=True)`. Both encoder and decoder sort identically, so the index of a move in the sorted list is a shared, serialization-free vocabulary.
- **Static Huffman codec** (`huffman_encode` / `huffman_decode`): a precomputed 218-entry code table derived from Lichess statistics on 16M+ games. Index 0 (most common move) gets 2 bits; index 1 gets 3 bits; rare indices (≥ 150) use up to 31 bits. The decode side uses a prefix-tree dictionary built at import time.
- **SAN parsing** (`parse_san`, `parse_san_criteria`): regex-based Standard Algebraic Notation parser. `parse_san_criteria` returns `(role, from_mask, to_sq, promotion)` without generating legal moves (used by the encoder for fast matching). `san()` generates SAN strings with disambiguation (used by the decoder).

### moves.py — Move Encoder (thin wrapper)
- **`MoveEncoder.encode_games(games, writer)`**: for each game, iterates over SAN moves, calls `parse_san_criteria()` to get the move criteria, generates and sorts legal moves, finds the matching index, and calls `huffman_encode(index, writer)`.
- **`MoveEncoder.decode_game(board, move_count, reader)`**: for each move, calls `huffman_decode(reader)` to get the index, generates and sorts legal moves, picks `legals[index]`, calls `san(move, legals)` to reconstruct the SAN string, and plays the move. Also annotates check (`+`) and checkmate (`#`) by testing the resulting position.
- The encoder/decoder stay in lockstep because both generate the same legal moves from the same board state and sort them identically.

### deflate.py — LZSS + Canonical Huffman
- **LZSSEncoder**: hash-chain sliding window (4096 bytes, 3-byte hash, max 4 candidates). Returns ('L', byte) literals or ('M', length, distance) matches. Min match 3, max length 255 (stored as length-3), distance 1-4096 (stored as distance-1 in 12 bits)
- **CanonicalHuffman**: builds tree via heapq priority queue, converts to canonical form (codes = sequential integers per length), stores only code lengths. Decode: read bits until code falls in valid range for current length. Serialized via varint per code-length
- **DeflateCodec**: orchestrates LZSS → packed token bitstream → Huffman entropy coding

## Key Design Decisions & Fixes Applied

1. **Legal-move indexing with PST ordering + static Huffman**: instead of
   encoding SAN strings or move coordinates directly, each move is encoded
   as its index in the deterministically-sorted legal-move list. The sort
   uses piece-square-table scores so that common "good" moves (captures,
   central moves, castling) get low indices. A precomputed static Huffman
   table (trained on 16M+ Lichess games) then assigns short codes to low
   indices — index 0 gets 2 bits, index 1 gets 3 bits, etc. This achieves
   **4.4 bits per move** on average. No model or vocabulary is serialized;
   encoder and decoder regenerate legal moves from the board state.

1b. **Site stored as 8-byte suffix, not via the metadata dictionary**:
   every Lichess game has a unique URL of the form
   `https://lichess.org/<8-char base62 id>`, so a per-file dictionary would
   pay full price for both the 28k unique URLs *and* a 15-bit index per
   game. `metadata.py` hardcodes the prefix and emits only the 8-byte
   suffix per game. On the 28k-game corpus this alone saves several
   hundred KB.

1c. **Hybrid LZSS+Huffman scope**: the Huffman-coded move byte stream is
   already compact, so running it through LZSS+Huffman would make it
   slightly larger. The compressor LZSS+Huffman-compresses only the
   genuinely compressible stuff — metadata dictionaries and per-game
   metadata bits (Site suffixes, dictionary indices, Elo, UTCTime, …) —
   and appends the raw move bytes to the end of the file unmodified.

2. **Elo uses 12 bits**: The plan specified 11 bits but 2^11 = 2048 < 3000 max Elo. Fixed to 12 bits (0-4095 range).

3. **Move regex non-greedy**: The disambiguation `[a-h]??[1-8]??` uses non-greedy matching so `Bh4+` parses as Bishop-to-h4-check, not Bishop-file-h-rank-4-then-fails.

4. **Trailing `(?=\s|$)` instead of `\b`**: Check/mate symbols `+` and `#` are non-word characters, so a trailing `\b` would fail after them. Using lookahead for whitespace/end fixes it.

5. **Termination dictionary-encoded; Site is *not***: an earlier iteration bit-packed both (30 bits for Site base-36 ID, 2 bits for Termination enum). Termination then moved to a dictionary for consistency with the other STR_FIELDS, but Site went the other direction (see 1b): it's not in any dictionary at all, just `SITE_PREFIX + 8 raw bytes` per game.

6. **RatingDiff sign preservation**: Encoded as signed 8-bit with presence flag. Decoded with `+` prefix for positive values (e.g., `+5` not `5`).

7. **Result appended to move text**: `format_pgn()` includes the game result at the end of the move line (e.g., `... dxc4 1-0`).

8. **Magic bitboards for speed**: sliding-piece attacks (bishop, rook, queen) use precomputed magic-bitboard tables (Stockfish magics) rather than looping over rays at runtime. The `ATTACKS[88772]` table is populated once at import time. This is critical for legal-move generation performance since every move encoding/decoding step requires a full legal-move generation.

9. **Deterministic move ordering via composite score**: the 32-bit move score packs promotion type, capture flag, defending-pawn safety, PST delta, and square indices into a single integer. Sorting by this score in descending order ensures both encoder and decoder agree on move ordering without any communication. The PST-based scoring front-loads "common" moves to lower indices, which the static Huffman codes then exploit.

## Compression Ratio

`compress.py` reports an honest file-level ratio (`os.path.getsize(input) / os.path.getsize(output)`).

On the 28k-game `SetPartides{1..7}.pgn` corpus:

| File | Games | Moves | Original | Compressed | b/move | Ratio |
|---|---|---|---|---|---|---|
| SetPartides1 | 1,840 | 121,098 | 1,668 KB | 131 KB | 4.4 | 12.8x |
| SetPartides2 | 4,323 | 289,712 | 3,797 KB | 306 KB | 4.4 | 12.4x |
| SetPartides3 | 3,334 | 221,610 | 3,029 KB | 244 KB | 4.4 | 12.4x |
| SetPartides4 | 2,714 | 184,540 | 2,453 KB | 222 KB | 4.4 | 11.1x |
| SetPartides5 | 6,163 | 415,593 | 5,507 KB | 460 KB | 4.4 | 12.0x |
| SetPartides6 | 5,000 | 332,607 | 4,538 KB | 372 KB | 4.4 | 12.2x |
| SetPartides7 | 4,722 | 316,525 | 3,532 KB | 321 KB | 4.4 | 11.0x |
| **TOTAL** | **28,096** | **1,881,685** | **24,524 KB** | **2,055 KB** | **4.4** | **11.9x** |

Remaining overhead in the file:
- **Metadata dictionaries**: Event, White, Black, ECO, Opening, TimeControl, Termination, UTCDate (Site has no dict)
- **Huffman tree**: canonical code table for the LZSS token byte distribution (header only)
- **Per-game metadata**: Site suffixes, dict indices, Elo, UTCTime, RatingDiff, Result, move_count

### Executable overhead formula

```
R = Σ Original / (Σ Compressed + max(0, ExeSize - 250KB))
```

Python modules total ~74 KB — well under the 250 KB threshold. Penalty = 0.

## Speed

Hard project requirement: ≥ 250 KB/s on both compress and decompress.
Measured on the 28k-game corpus (Python 3, single-thread):

|        | Throughput | vs. requirement |
|---|---|---|
| Compress   | **~185 KB/s** (24,524 KB) | ~ 0.7× |
| Decompress | **~110 KB/s** (24,524 KB) | ~ 0.4× |

Per-file spread: 159–195 KB/s compress, 96–117 KB/s decompress. The
bottleneck is legal-move generation in pure Python (magic bitboard lookups
are fast, but the per-move overhead of generating, sorting, and searching
the full legal-move list adds up over 1.8M moves).

Key cost centers:
1. **Legal-move generation**: called once per move on both encode and decode. Each call generates all pseudo-legal moves, filters for legality (pin detection, check evasion), and sorts by PST score.
2. **Magic bitboard import**: the 88,772-entry attack table and 64×64 BETWEEN/RAYS tables are computed once at startup (~1–2s).
3. **LZSS+Huffman on header**: relatively cheap since headers are small (tens of KB).

## Testing

```bash
python3 test_roundtrip.py
```

- Compresses every `.pgn` in the current directory → `tmp/*.cdi`
- Decompresses each → `tmp/*_out.pgn`
- Verifies moves and key metadata match identically (fast string comparison first, falls back to semantic board-replay check if SAN annotations differ)
- Reports per-file and total ratios using the executable-overhead formula
- Validated on the 28k-game `SetPartides{1..7}.pgn` corpus: zero data loss, total ratio **11.9x**, 4.4 bits/move
