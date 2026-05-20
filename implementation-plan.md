# PGN Compressor — Implementation Plan

## Architecture

```
compress.py              Orchestrator
decompress.py            Reverse orchestrator

    ├── bitstream.py     Bit-level I/O
    ├── pgparse.py       PGN text parser
    ├── metadata.py      Metadata dictionary encoder (packed bitfields)
    ├── moves.py         PPM order-1 + arithmetic coder
    └── deflate.py       DEFLATE: LZSS + Canonical Huffman
                             ├── LZSSEncoder (hash-chain sliding window)
                             ├── CanonicalHuffman (tree build/encode/decode)
                             └── DeflateCodec (orchestrates LZSS + Huffman)
```

**6 modules, ~630 lines total.** No external dependencies. All algorithms from course theory.

## Data Flow

```
PGN text
    │ pgparse()
    ▼
List[GameDict]
    │
    ├── metadata.encode_all() ──► packed metadata bits     (~0.7 MB)
    └── moves.encode_all()    ──► arithmetic-encoded moves  (~1.6 MB)
    │
    ▼
Combined binary stream                                     (~2.3 MB)
    │
    │  deflate.compress()
    │    ├── LZSS: hash-chain window → matches repeated byte sequences
    │    └── Huffman: canonical tree → entropy-codes LZSS output
    ▼
Final compressed file                                      (~1.2-1.5 MB)
    [header: metadata_dicts + move_table + PPM_model + huffman_tree]
    [data: huffman-encoded LZSS stream]
```

## Module 1: `bitstream.py` (~50 lines)

Bit-level I/O primitives used by all other modules.

```python
class BitWriter:
    def write_bit(self, bit)
    def write_bits(self, value, n)
    def write_varlen(self, value)   # LEB128-style variable-length integer
    def flush(self)
    def get_bytes(self) -> bytes

class BitReader:
    def __init__(self, data: bytes)
    def read_bit(self) -> int
    def read_bits(self, n) -> int
    def read_varlen(self) -> int
```

Variable-length encoding: each byte carries 7 data bits; MSB=1 means "more bytes follow" (like UTF-8 continuation).

## Module 2: `pgparse.py` (~40 lines)

```python
def parse_pgn(filepath: str) -> list[dict]:
    """
    Parse .pgn file into game dicts.

    Returns: [{
        'Event': 'Rated Blitz game',
        'Site': 'https://lichess.org/0S7CAXvH',
        'White': 'EderMolina',
        'Black': 'TheManMachine0',
        'Result': '0-1',
        'UTCDate': '2014.09.29',
        'UTCTime': '23:05:35',
        'WhiteElo': '1383',
        'BlackElo': '2097',
        'ECO': 'B07',
        'Opening': "Pirc Defense: Roscher Gambit",
        'TimeControl': '300+0',
        'Termination': 'Normal',
        '_moves': ['e4', 'd6', 'Nf3', 'Nf6', ...]
    }, ...]
    """
```

- Split text on `\n\n[Event` to separate games
- Regex `\[(\w+)\s+"(.*?)"\]` extracts metadata fields
- Strip eval annotations `{[%eval ...]}` from move text
- Regex `[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?[\+#]?|O-O(?:-O)?` extracts moves

## Module 3: `metadata.py` (~80 lines)

```python
class MetadataCodec:
    FIELDS = ['Event', 'Site', 'White', 'Black', 'Result', 'UTCDate', 'UTCTime',
              'WhiteElo', 'BlackElo', 'ECO', 'Opening', 'TimeControl', 'Termination']

    def build_dictionaries(self, games)
    def write_dicts(self, file_handle)
    def read_dicts(file_handle)
    def encode_game(self, game: dict, writer: BitWriter)
    def decode_game(self, reader: BitReader) -> dict
```

**Bit allocation per field** (packed without byte-alignment):

| Field | Bits | Encoding |
|-------|------|----------|
| Result | 2 | Enum: 00=1-0, 01=0-1, 10=1/2-1/2, 11=* |
| Termination | 2 | Enum: 00=Normal, 01=Time forfeit, 10=Abandoned, 11=Rules infraction |
| Event | 6 | Index into 50-entry dictionary |
| UTCDate | 4 | Index into 10-entry dictionary |
| ECO | 9 | Index into 388-entry dictionary |
| TimeControl | 9 | Index into 320-entry dictionary |
| Opening | 11 | Index into 1608-entry dictionary |
| WhiteElo | 11 | Integer parse, 0-3000 range |
| BlackElo | 11 | Integer parse, 0-3000 range |
| White | 14 | Index into 13390-entry username dict |
| Black | 14 | Index into 13465-entry username dict |
| UTCTime | 17 | packed: hh(5) + mm(6) + ss(6) |
| WhiteRatingDiff | 8 | Signed int (skip if absent, 1-bit presence flag) |
| BlackRatingDiff | 8 | Signed int (skip if absent, 1-bit presence flag) |
| Site | 30 | Lichess game ID suffix (8 alphanumeric chars) |
| **Total** | **~170** | **~21 bytes/game vs 340 bytes text** |

## Module 4: `moves.py` (~180 lines)

PPM order-1 move encoder with arithmetic coding. **Based on Tema 5.4 (PPM).**

```python
class MoveCodec:
    def build_model(self, games):
        """
        1. Build global move→ID map (5197 unique moves → 13-bit IDs)
        2. Build PPM order-1 table: contexts[prev_id][next_id] = count
        3. Build PPM order-0 fallback: unconditional[next_id] = count
        4. Convert counts to cumulative frequency tables for arithmetic coder
        """

    def encode_moves(self, move_ids: list[int], writer: BitWriter):
        """
        For each move:
          1. Look up PPM context from previous move
          2. If (prev, next) seen before: encode with conditional probabilities
          3. If not: emit escape symbol, encode with unconditional probabilities
        """

    def decode_moves(self, count: int, reader: BitReader) -> list[int]:
        """Reverse of encode_moves using the same model."""

    def write_model(self, file_handle):
        """Serialize move table + PPM cumulative frequency tables."""

    def read_model(file_handle):
        """Deserialize move table + PPM cumulative frequency tables."""
```

### Arithmetic Coder

```python
class ArithmeticCoder:
    """
    32-bit integer arithmetic coder.

    State: low (32-bit), high (32-bit)

    encode(symbol, cumulative_freqs, total_freq) → writes bits to BitWriter
    decode(cumulative_freqs, total_freq) → reads bits → symbol index

    Range update:
        range = high - low + 1
        new_low  = low + range * cum_low  // total
        new_high = low + range * cum_high // total - 1
    """
```

### PPM Escape Mechanism

When a (prev, next) pair has never been seen in the training data:
1. Emit an ESCAPE symbol (reserved with frequency 1 in each context)
2. Fall back to order-0 unconditional probabilities
3. This handles ~169,000 unseen order-2 contexts gracefully

**Expected bits/move:** ~7.0 (order-1 PPM with arithmetic coding)

## Module 5: `deflate.py` (~180 lines)

DEFLATE implementation combining LZSS + Canonical Huffman. **Based on Tema 4.2 (LZSS) and Tema 2 (Huffman).**

### 5a. `LZSSEncoder` (~70 lines)

Hash-chain sliding window matcher on raw bytes.

```python
class LZSSEncoder:
    WINDOW_SIZE = 4096        # 12-bit offsets
    MIN_MATCH = 3
    MAX_MATCH = 255           # fits in 1 byte (stored as length-3, 0-252)

    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0
        self.hash_table = {}  # 3-byte hash → list of positions

    def next_token(self):
        """
        Returns ('L', byte_value) for literal,
        or ('M', length, distance) for match.
        Returns None at end.
        """

    def _match_len(self, a, b):
        """Count matching bytes forward from positions a and b."""
```

**Algorithm:**
1. Hash current 3 bytes: `h = (data[pos] << 10) ^ (data[pos+1] << 5) ^ data[pos+2]`
2. Walk hash chain, find longest match within window
3. If match >= 3 bytes: return `('M', length, distance)`, advance by `length`
4. Else: return `('L', byte)`, advance by 1
5. Store current position in hash chain

**Design decisions:**
- Max 4 candidates checked per hash (speed vs compression)
- `insert(0, ...)` keeps newest matches first (locality)
- Window 4096 bytes fits ~60 games of metadata + opening moves

### 5b. `CanonicalHuffman` (~80 lines)

Standard canonical Huffman tree — same as taught in Tema 2.

```python
class CanonicalHuffman:
    MAX_BITS = 16

    def build_tree(self, freq: dict[int, int]):
        """
        1. Build Huffman tree via heapq (priority queue)
        2. Compute code lengths per symbol
        3. Convert to canonical form:
           - Sort symbols by (code_length, symbol_value)
           - Assign sequential codes:
             code[0] = 0
             code[i] = (code[i-1] + 1) << (len[i] - len[i-1])
        """

    def encode(self, symbol: int, writer: BitWriter):
        """Write canonical code (length bits, MSB first)."""

    def decode(self, reader: BitReader) -> int:
        """
        Read bits one at a time. Compare against first_code[length].
        Stop when code is in valid range.
        """

    def write_tree(self, writer: BitWriter):
        """
        Serializes:
          for len = 1..MAX_BITS:
            symbol_count(varlen)
            symbol_count × symbol_value(varlen)
        """

    def read_tree(self, reader: BitReader) -> 'CanonicalHuffman':
        """Reverse of write_tree."""
```

**Decoding logic:**
```python
def decode(self, reader):
    code = 0
    for length in range(1, self.MAX_BITS + 1):
        code = (code << 1) | reader.read_bit()
        if code < self.first_code[length + 1]:
            # Found! Subtract offset to get symbol index
            return self.symbols[length][code - self.first_code[length]]
```

### 5c. `DeflateCodec` (~30 lines)

Orchestrator combining LZSS + Huffman.

```python
class DeflateCodec:
    def compress(self, data: bytes) -> (bytes, CanonicalHuffman):
        """
        1. Run LZSS on data → stream of tokens
        2. Pack tokens into byte stream:
           For each token:
             - Write 1-bit flag: 0 = literal, 1 = match
             - If literal: write 8-bit byte value
             - If match: write 8-bit (length-3) + 12-bit (distance-1)
        3. Count byte frequencies of packed stream
        4. Build canonical Huffman tree
        5. Huffman-encode packed bytes
        Returns (encoded_bytes, huffman_tree)
        """

    def decompress(self, data: bytes, tree: CanonicalHuffman,
                   expected_size: int) -> bytes:
        """
        1. Huffman-decode bytes → packed LZSS bitstream
        2. Parse packed bitstream:
           For each token:
             - Read 1-bit flag
             - If 0: read 8-bit literal, append to output
             - If 1: read 8-bit (length-3) + 12-bit (distance-1)
               copy length bytes from output[distance:] to output end
        3. Return reconstructed data
        """
```

**Token bitstream format:**

```
[1 flag bit]
  0 → [8-bit literal byte]
  1 → [8-bit match length-3] [12-bit match distance-1]
...repeat...

Flags + literals + match data are all packed into bits (MSB first per byte),
then the resulting byte stream is Huffman-encoded.
```

### Why DEFLATE works well on our binary stream

- Metadata from consecutive games share dates, events, time controls → LZSS finds identical byte runs
- Opening move IDs repeat across thousands of games → LZSS matches sequence after first occurrence
- Game boundary markers create periodic structure → LZSS windows capture adjacent games
- Huffman then catches byte frequency skew in the resulting packed bitstream

## Module 6: `compress.py` (~50 lines)

```python
#!/usr/bin/env python3
import sys, struct
from bitstream import BitWriter
from pgparse import parse_pgn
from metadata import MetadataCodec
from moves import MoveCodec
from deflate import DeflateCodec

def compress(input_path, output_path):
    # 1. Parse PGN
    games = parse_pgn(input_path)

    # 2. Build semantic models
    meta = MetadataCodec()
    meta.build_dictionaries(games)
    mc = MoveCodec()
    mc.build_model(games)

    # 3. Encode all games → combined binary stream
    writer = BitWriter()
    writer.write_bits(len(games), 32)
    for g in games:
        meta.encode_game(g, writer)
        mc.encode_moves(g['_moves'], writer)
    combined = writer.get_bytes()

    # 4. DEFLATE
    deflate = DeflateCodec()
    encoded, huff_tree = deflate.compress(combined)

    # 5. Write output file
    with open(output_path, 'wb') as f:
        f.write(b'CDI\n')
        meta.write_dicts(f)
        mc.write_model(f)
        header_writer = BitWriter()
        huff_tree.write_tree(header_writer)
        f.write(header_writer.get_bytes())
        f.write(struct.pack('<I', len(combined)))
        f.write(encoded)
```

## Module 7: `decompress.py` (~50 lines)

```python
#!/usr/bin/env python3
import sys, struct
from bitstream import BitWriter, BitReader
from metadata import MetadataCodec
from moves import MoveCodec
from deflate import DeflateCodec, CanonicalHuffman

def decompress(input_path, output_path):
    with open(input_path, 'rb') as f:
        assert f.read(4) == b'CDI\n'
        meta = MetadataCodec.read_dicts(f)
        mc = MoveCodec.read_model(f)
        huff_reader = BitReader(f.read())  # rest of file after dicts+model
        huff_tree = CanonicalHuffman.read_tree(huff_reader)
        orig_size = struct.unpack('<I', f.read(4))[0]
        encoded = f.read()

    # 1. DEFLATE decompress → combined binary
    deflate = DeflateCodec()
    combined = deflate.decompress(encoded, huff_tree, orig_size)

    # 2. Decode games from combined binary
    reader = BitReader(combined)
    num_games = reader.read_bits(32)
    games = []
    for _ in range(num_games):
        g = meta.decode_game(reader)
        g['_moves'] = mc.decode_moves(reader)
        games.append(g)

    # 3. Format and write PGN
    from pgparse import format_pgn
    pgn_text = format_pgn(games)
    with open(output_path, 'w') as f:
        f.write(pgn_text)
```

## File Format

```
┌──────────────────────────────────────────┐
│ Magic: "CDI\n" (4 bytes)                 │
├──────────────────────────────────────────┤
│ Metadata dictionaries (variable)         │
│   field_count(1B)                        │
│   for each field:                        │
│     name_len(1B) + name                  │
│     value_count(2B)                      │
│     for each value: val_len(2B) + value  │
├──────────────────────────────────────────┤
│ Move table (variable)                    │
│   move_count(2B)                         │
│   for each move: len(1B) + string        │
├──────────────────────────────────────────┤
│ PPM model (variable)                     │
│   context_count(2B)                      │
│   for each context:                      │
│     prev_id(2B) + sym_count(2B)          │
│     for each sym: id(2B) + cum_freq(2B)  │
│   unconditional_count(2B)                │
│   for each sym: id(2B) + cum_freq(2B)    │
├──────────────────────────────────────────┤
│ Huffman tree (variable)                  │
│   for len = 1..MAX_BITS:                 │
│     count(varlen)                        │
│     count × symbol(varlen)               │
├──────────────────────────────────────────┤
│ Original size (4 bytes, uint32)          │
├──────────────────────────────────────────┤
│ Huffman-encoded LZSS data (until EOF)    │
│   ┌ flag bits + literals + match pairs   │
│   └ entropy-encoded as byte stream       │
└──────────────────────────────────────────┘
```

## Module Summary

| # | File | Lines | Theory Source |
|---|------|-------|---------------|
| 1 | `bitstream.py` | 50 | Utility |
| 2 | `pgparse.py` | 40 | Utility |
| 3 | `metadata.py` | 80 | Custom dictionary encoding |
| 4 | `moves.py` | 180 | Tema 5.4 — PPM + arithmetic coding |
| 5 | `deflate.py` | 180 | Tema 4.2 — LZSS + Tema 2 — Huffman |
| 6 | `compress.py` | 50 | Integration |
| 7 | `decompress.py` | 50 | Integration |
| **Total** | | **~630** | |

## Implementation Order

| # | Milestone | Lines | Test |
|---|-----------|-------|------|
| 1 | `bitstream.py` | 50 | Round-trip random bits |
| 2 | `pgparse.py` | 40 | Parse all 7 PGNs, verify game/move counts |
| 3 | `metadata.py` | 80 | Encode→decode 1 game, verify all fields match |
| 4 | `moves.py` — ArithmeticCoder | 80 | Encode→decode random symbol sequence |
| 5 | `moves.py` — PPM model + MoveCodec | 100 | Encode→decode moves round-trip, measure bits/move |
| 6 | `deflate.py` — CanonicalHuffman | 80 | Build tree from byte frequencies, encode→decode bytes |
| 7 | `deflate.py` — LZSSEncoder | 70 | Run on known repeated data, verify matches |
| 8 | `deflate.py` — DeflateCodec | 30 | Compress→decompress bytes round-trip |
| 9 | `compress.py` | 50 | Full pipeline on 1 small PGN file |
| 10 | `decompress.py` | 50 | Decompress → verify identical PGN output |
| 11 | Tune LZSS window size, Huffman block size | — | Measure ratio on all 7 files |

## Expected Performance

| Metric | Estimate |
|--------|----------|
| Compression ratio | **14-18x** |
| Output size | 1.4-1.8 MB (from 25 MB) |
| Compression speed | ~600 kB/s |
| Decompression speed | ~1 MB/s |
| Total Python code | ~630 lines |
| Standard library only | `struct`, `heapq`, `re`, `sys`, `os` |
| No compression imports | No `zlib`, `bz2`, `lzma`, `gzip` |

## Design Notes

1. **Every algorithm comes from course theory:** PPM (Tema 5.4), LZSS (Tema 4.2), Huffman (Tema 2), arithmetic coding (lectures).

2. **DEFLATE on pre-compressed binary, not raw PGN.** The PPM model already squeezes moves to ~7 bits each. DEFLATE catches remaining byte-level redundancy: repeated metadata patterns and identical opening sequences across games.

3. **Canonical Huffman stores only code lengths** (not the full tree structure). This is how real-world codecs (JPEG, PNG, DEFLATE/gzip) serialize their Huffman tables — compact and efficient.

4. **Simplified LZSS** (no lazy matching, greedy parsing, hash chain instead of binary tree) keeps the implementation clean while still finding most matches.
