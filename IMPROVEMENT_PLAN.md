# Buffett improvements for CDI - implementation plan

Add graduated capture scoring, pawn-defense exception, corpus-tuned PSTs, and static arithmetic coding to CDI in a measurable, reversible way - with a benchmark+training harness gating each change so we never regress speed (185/110 KB/s) or ratio (11.9x).

Source: [Compressing Chess Moves Even Further, To 3.7 Bits Per Move](https://mbuffett.com/posts/compressing-chess-moves-even-further/) by Marcus Buffett.

## Todo summary

- [ ] **Phase 0**: Add `bench.py` harness; capture baseline (bits/move, ratio, MB/s) on `SetPartides{1..7}.pgn`.
- [ ] **Phase 1**: Add `train_huffman.py` that emits a corpus-tuned `HUFFMAN_CODES` literal and a `move_freqs.json`.
- [ ] **Phase 2**: Rewrite the 5 score builders + the inlined non-king loop in `chess_board.py`: 4-bit MVV-LVA capture score + pawn-defense exception; retrain Huffman if bits/move regresses.
- [ ] **Phase 3**: Add `tune_psqt.py` hill-climber with file-symmetry constraint; replace `PSQT`; retrain Huffman again if needed.
- [ ] **Phase 4**: Add `arith.py` (static arithmetic coder with cumulative freqs); wire `USE_ARITH` flag in `moves.py` and a 1-byte codec marker in the `.cdi` header.
- [ ] **Phase 5**: Validate every phase with `test_roundtrip.py` + `bench.py`; gate rollout on no-regression in ratio and speed.

---

## Invariants you must preserve

1. **Lockstep encode/decode**. Both [moves.py](moves.py) `encode_games` and `decode_game` call `board.legal_moves(legals)` then `legals.sort(key=_SORT_KEY, reverse=True)` (where `_SORT_KEY = itemgetter(0)`). Any change to the score word automatically affects both sides; you must NOT introduce any state that lives only on one side.
2. **The score is field 0 of the move tuple** `(score, type_, role, from_sq, capture, to_sq, promotion)` and is only used as a sort key - it is never serialized. So you can grow it beyond 32 bits (Python ints are arbitrary precision) without breaking the file format.
3. **Scoring is implemented in TWO places** in [chess_board.py](chess_board.py) and both must stay consistent:
   - The helpers `_normal`, `_promotion`, `_castle`, `_en_passant` and the (currently dead) reference function `_move_score` at lines 365-413.
   - The inlined fast path inside `Board._gen_non_king` (lines 617-679) which duplicates the scoring for knights/bishops/rooks/queens to avoid the function-call overhead. It uses hard-coded per-piece dp values (4, 3, 2, 0 - note queen is 0 not 1, intentional discrepancy with `5-role`).
4. **Static Huffman risk**. The 218-entry table `HUFFMAN_CODES` (lines 953-1010) is trained on Lichess scoring. If we change ordering, the index distribution shifts and the existing codes may fit worse. After every Phase 2/3 change we measure bits/move; if it regresses we re-emit `HUFFMAN_CODES` from the corpus.
5. **Speed budget**. We are at ~185 KB/s compress / ~110 KB/s decompress; the requirement is 250 KB/s. Don't ship anything that loses >5% on either number unless gated by a flag.
6. **Course constraint**. `AGENTS.md` lists "static Huffman, LZSS, canonical Huffman" as the allowed algorithms. Arithmetic coding (Phase 4) sits outside that list - it ships as an opt-in flag, never as default.

---

## Phase 0 - `bench.py` measurement harness

Create `bench.py` at the repo root. It is the only way we know whether subsequent changes are wins.

### Behavior

```bash
python3 bench.py                    # bench all SetPartides*.pgn, default label "baseline"
python3 bench.py --label phase2
python3 bench.py --files foo.pgn bar.pgn --label custom
python3 bench.py --speed-strict     # exit non-zero if speed dropped >5% vs latest baseline JSON
```

### Required output (stdout + JSON)

Per file, capture: `name`, `games`, `moves`, `original_bytes`, `compressed_bytes`, `move_bytes`, `compress_seconds`, `decompress_seconds`. Derive: `ratio = original_bytes / compressed_bytes`, `bits_per_move = move_bytes * 8 / moves`, `compress_kbps = original_bytes/1024 / compress_seconds`, `decompress_kbps = original_bytes/1024 / decompress_seconds`.

Aggregate the same fields summed across files.

### Implementation notes

- Use `time.perf_counter()`.
- For each file: compress to `tmp/bench/<file>.cdi`, decompress to `tmp/bench/<file>_out.pgn`.
- To measure `move_bytes` cleanly, mirror the slicing logic from [decompress.py](decompress.py) lines 14-27: read the 4-byte magic, the future 1-byte flags (Phase 4 adds this; before Phase 4 there is no flags byte - the script must support BOTH versions, e.g. by parsing the file structure with the same code).
- Save JSON to `bench_results/<git_sha>-<label>.json`. Use `subprocess.check_output(['git','rev-parse','--short','HEAD'])` for the SHA; fall back to `'nogit'` if `git` is unavailable.
- `--speed-strict`: find the JSON with label `baseline`, compare aggregate `compress_kbps` and `decompress_kbps`; exit `1` if either dropped by more than 5%.

### Acceptance: Phase 0 done

`python3 bench.py --label baseline` runs end to end on all 7 SetPartides files, produces a JSON file under `bench_results/`, prints a per-file table, and `test_roundtrip.py` still passes. Record the baseline numbers in `bench_results/baseline.json` (you can symlink or just rely on a known label name).

---

## Phase 1 - `train_huffman.py` retraining tool

Create `train_huffman.py`. This is only invoked manually; it never runs as part of compress/decompress.

### Behavior

```bash
python3 train_huffman.py SetPartides*.pgn -o chess_board_huffman_new.py --freqs move_freqs.json
```

### Algorithm

```python
# Skeleton - exact API to write
import json
from collections import Counter
from operator import itemgetter
from pgparse import parse_pgn
from chess_board import Board, parse_san_criteria, lsb, RANKS
from deflate import CanonicalHuffman

_SORT_KEY = itemgetter(0)

def collect_histogram(paths):
    hist = Counter()
    board = Board()
    legals = []
    for p in paths:
        for g in parse_pgn(p):
            board.reset()
            for mv in g['_moves']:
                role, from_mask, to_sq, promotion = parse_san_criteria(mv)
                if to_sq is None:
                    to_sq = lsb(board.rooks & RANKS[0 if board.turn else 7])
                elif to_sq == -1:
                    to_sq = (board.rooks & RANKS[0 if board.turn else 7]).bit_length() - 1
                board.legal_moves(legals)
                legals.sort(key=_SORT_KEY, reverse=True)
                for i, legal in enumerate(legals):
                    _, _, lrole, lfrom, _, lto, lpromo = legal
                    if lrole == role and lto == to_sq and lpromo == promotion and (from_mask >> lfrom) & 1:
                        hist[i] += 1
                        board.play(legal)
                        break
    return hist
```

### Building codes (use `CanonicalHuffman`)

The existing `CanonicalHuffman` in [deflate.py](deflate.py) limits codes to `MAX_BITS = 16`. Move indices can need up to 31 bits in the current Lichess table for the tail (indices 150-218). For move coding we must allow longer codes. Two options:

- **Option A (recommended)**: Subclass `CanonicalHuffman` overriding `MAX_BITS = 32` and reuse `build_tree` / `_make_canonical`. This is a 3-line subclass; no other changes needed.
- Option B: write a small standalone canonical builder. More code, no benefit.

Use Option A:

```python
class _LongCanonical(CanonicalHuffman):
    MAX_BITS = 32
```

Pad symbols with frequency 0 up to the maximum index seen, so the table has contiguous indices 0..N-1.

### Output format

The script writes `chess_board_huffman_new.py` containing exactly:

```python
# AUTO-GENERATED by train_huffman.py - do not edit by hand
HUFFMAN_CODES = [
    (CODE, BITS),
    ...
]
```

formatted to match the existing literal in [chess_board.py](chess_board.py) lines 953-1010 (8 entries per line). The user manually replaces that block. Also write a `move_freqs.json` with `{index: count, ...}` for Phase 4.

### Acceptance: Phase 1 done

Running `train_huffman.py SetPartides1.pgn` produces a `chess_board_huffman_new.py` and `move_freqs.json`. Copy-pasting the new `HUFFMAN_CODES` block into [chess_board.py](chess_board.py) and re-running `python3 test_roundtrip.py` still passes round-trip. Re-running `bench.py --label phase1_lichess_scoring_corpus_huffman` should give a SMALL improvement (~1-3%) since the Lichess Huffman was trained on a different corpus.

---

## Phase 2 - Graduated captures + pawn-defense exception

This phase edits only [chess_board.py](chess_board.py). No format change, no API change.

### Step 2.1 - Add capture-value table and victim helper

Insert just after `ROLE_SYMBOLS` (around line 357):

```python
CAPTURE_VAL = (1, 3, 3, 5, 9, 0)  # P, N, B, R, Q, K (king never captured)
```

Add a method on `Board` (e.g. just before `_gen_non_king`):

```python
def victim_role(self, to_sq):
    m = 1 << to_sq
    if m & self.pawns:   return 0
    if m & self.knights: return 1
    if m & self.bishops: return 2
    if m & self.rooks:   return 3
    if m & self.queens:  return 4
    return 0  # never hit; defensive default for non-captures (caller checks cap first)
```

### Step 2.2 - New score layout

The score word stays a sort key only (never serialized), so we can widen it freely. New layout (least significant first):

```
bits  0..5   from_sq           (6 bits)
bits  6..11  to_sq             (6 bits)
bits 12..21  PSQT delta + 512  (10 bits, biased)
bits 22..24  dp_score          (3 bits)
bits 25..28  cap_score         (4 bits)  - NEW: was 1-bit cap flag at bit 25
bits 29..32  promotion role    (4 bits)
```

Note we shifted promotion from bit 26 to bit 29 to make room for the 4-bit capture field.

### Step 2.3 - Helper `_cap_score(victim, attacker)`

Place near `_move_score`:

```python
def _cap_score(victim, attacker):
    # 6 for equal-value, scaled by piece-value delta, clamped to [1,15] for captures, 0 for non-capture.
    # Caller must guarantee this is only called when the move IS a capture.
    s = 6 + (CAPTURE_VAL[victim] - CAPTURE_VAL[attacker])
    if s < 1:  s = 1     # captures always outrank non-captures
    if s > 15: s = 15
    return s
```

### Step 2.4 - Rewrite `_normal` (line 375)

```python
def _normal(board, role, from_sq, capture, to_sq, promotion=None):
    turn = board.turn
    mv = PSQT[role][(to_sq ^ 0x38) if turn else to_sq] - \
         PSQT[role][(from_sq ^ 0x38) if turn else from_sq]
    if role == PAWN_I:
        dp_score = 6
    else:
        them = board.black if turn else board.white
        dp_score = 6 if (PAWN_ATK[turn][to_sq] & board.pawns & them) == 0 else (5 - role)
    if capture:
        cap = _cap_score(board.victim_role(to_sq), role)
    else:
        cap = 0
    score = ((promotion << 29) if promotion is not None else 0) + \
            (cap << 25) + \
            (dp_score << 22) + \
            ((512 + mv) << 12) + \
            (to_sq << 6) + from_sq
    return (score, NORMAL, role, from_sq, capture, to_sq, promotion)
```

### Step 2.5 - Rewrite `_promotion` (line 387)

```python
def _promotion(board, from_sq, capture, to_sq, promotion):
    turn = board.turn
    mv = PSQT[PAWN_I][(to_sq ^ 0x38) if turn else to_sq] - \
         PSQT[PAWN_I][(from_sq ^ 0x38) if turn else from_sq]
    dp_score = 6  # pawn-defense exception: pawn moves never penalized
    cap = _cap_score(board.victim_role(to_sq), PAWN_I) if capture else 0
    score = (promotion << 29) + \
            (cap << 25) + \
            (dp_score << 22) + \
            ((512 + mv) << 12) + \
            (to_sq << 6) + from_sq
    return (score, NORMAL, PAWN_I, from_sq, capture, to_sq, promotion)
```

### Step 2.6 - Rewrite `_castle` (line 399)

Castling never captures and the king is never on a pawn-defended square in legal play. Keep its dp logic intact but ensure the cap field is 0 and promotion shift is 29:

```python
def _castle(board, king, rook):
    turn = board.turn
    mv = PSQT[KING_I][(rook ^ 0x38) if turn else rook] - \
         PSQT[KING_I][(king ^ 0x38) if turn else king]
    them = board.black if turn else board.white
    dp_score = 6 if (PAWN_ATK[turn][rook] & board.pawns & them) == 0 else 0
    score = (dp_score << 22) + ((512 + mv) << 12) + (rook << 6) + king
    return (score, CASTLING, KING_I, king, False, rook, None)
```

(No cap field needed since castling cannot capture.)

### Step 2.7 - Rewrite `_en_passant` (line 407)

En passant is always a pawn capturing a pawn:

```python
def _en_passant(board, capturer, to_sq):
    turn = board.turn
    mv = PSQT[PAWN_I][(to_sq ^ 0x38) if turn else to_sq] - \
         PSQT[PAWN_I][(capturer ^ 0x38) if turn else capturer]
    dp_score = 6  # pawn move - exempt
    cap = _cap_score(0, PAWN_I)  # pawn takes pawn -> 6 + 0 = 6
    score = (cap << 25) + (dp_score << 22) + ((512 + mv) << 12) + (to_sq << 6) + capturer
    return (score, EN_PASSANT, PAWN_I, capturer, True, to_sq, None)
```

### Step 2.8 - Update the inlined non-king fast path (lines 604-679)

This is the most error-prone edit. The current code uses `cap = (occupied >> to_sq) & 1` and inlines `(cap << 25) + (dp << 22) + ...`. We must:

1. Hoist victim-bitboard locals out of the per-piece loop.
2. Replace the `cap << 25` inline with the graduated `cap_score << 25`.
3. dp values for non-pawn pieces are unchanged (knight=4, bishop=3, rook=2, queen=0).

Apply this pattern in EACH of the four non-king blocks (knights at 617, bishops at 633, rooks at 649, queens at 665):

```python
# At top of _gen_non_king, after the existing local hoists:
them_pawns   = pawns_bb & them
them_knights = self.knights & them
them_bishops = self.bishops & them
them_rooks   = self.rooks   & them
them_queens  = self.queens  & them
_CAPTURE_VAL = CAPTURE_VAL

# In each piece block, define the attacker value once:
attacker_val = _CAPTURE_VAL[KNIGHT_I]   # adapt per piece
```

And replace the inner loop body:

```python
while targets:
    to_sq = (targets & -targets).bit_length() - 1
    to_bb = 1 << to_sq
    if to_bb & them:
        if   to_bb & them_pawns:   victim_val = 1
        elif to_bb & them_knights: victim_val = 3
        elif to_bb & them_bishops: victim_val = 3
        elif to_bb & them_rooks:   victim_val = 5
        else:                      victim_val = 9      # queen
        cap = 6 + victim_val - attacker_val
        if cap < 1:  cap = 1
        if cap > 15: cap = 15
        cap_flag = 1
    else:
        cap = 0
        cap_flag = 0
    mv = (psqt[to_sq ^ 0x38] if turn else psqt[to_sq]) - from_psq
    dp = 6 if (_PAWN_ATK[turn][to_sq] & pawns_bb & them) == 0 else <PIECE_DP>
    score = (cap << 25) + (dp << 22) + ((512 + mv) << 12) + (to_sq << 6) + from_sq
    _append((score, _NORMAL, <ROLE_I>, from_sq, cap_flag, to_sq, None))
    targets &= targets - 1
```

Note that `cap_flag` (0 or 1) is what goes into the move tuple's `capture` slot - the move tuple's capture flag stays a boolean as elsewhere in the codebase (`Board.play`, `san()`). `cap` is the score-only magnitude.

For knights `<PIECE_DP> = 4`, bishops `= 3`, rooks `= 2`, queens `= 0`, and `<ROLE_I>` is `KNIGHT_I`, `BISHOP_I`, `ROOK_I`, `QUEEN_I` respectively.

### Step 2.9 - Update `_gen_safe_king` (line 681)

King captures pass through `_normal(self, KING_I, ...)` which already handles the new layout. No change needed here.

### Step 2.10 - Update `_add_pawn_moves` (line 741)

This already delegates to `_normal`/`_promotion`. No change.

### Step 2.11 - Validation

Run in order:

```bash
python3 test_roundtrip.py                  # must pass with zero data loss
python3 bench.py --label phase2_old_huffman # measures impact with OLD Huffman table
```

- If `bits_per_move` drops or stays equal: ship it. Move to Phase 3.
- If `bits_per_move` rises by >0.5%: run `train_huffman.py SetPartides1.pgn` to emit a new `HUFFMAN_CODES`. Replace the block in [chess_board.py](chess_board.py). Re-run `test_roundtrip.py` + `bench.py --label phase2_new_huffman` on held-out files SetPartides{2..7}.pgn. If still worse than baseline, REVERT this phase - the change isn't a win for your corpus.

### Expected speed cost

Adding the victim lookup is ~5 bitwise ops per move. On the 1.8M-move corpus this is real but small. Worst-case projection: 3-5% slower compress, similar decompress. Acceptable.

---

## Phase 3 - `tune_psqt.py` PST hill-climber

Create `tune_psqt.py`. Like `train_huffman.py`, this is only run manually.

### Behavior

```bash
python3 tune_psqt.py SetPartides1.pgn --iterations 50000 --out psqt_tuned.json
```

### Algorithm

```python
import json, random, time
from operator import itemgetter
from pgparse import parse_pgn
from bitstream import BitWriter
from chess_board import Board, parse_san_criteria, huffman_encode, lsb, RANKS
import chess_board

_SORT_KEY = itemgetter(0)

def total_bits(games):
    board = Board()
    legals = []
    bw = BitWriter()
    for g in games:
        board.reset()
        for mv in g['_moves']:
            role, from_mask, to_sq, promotion = parse_san_criteria(mv)
            if to_sq is None:
                to_sq = lsb(board.rooks & RANKS[0 if board.turn else 7])
            elif to_sq == -1:
                to_sq = (board.rooks & RANKS[0 if board.turn else 7]).bit_length() - 1
            board.legal_moves(legals)
            legals.sort(key=_SORT_KEY, reverse=True)
            for i, legal in enumerate(legals):
                _, _, lrole, lfrom, _, lto, lpromo = legal
                if lrole == role and lto == to_sq and lpromo == promotion and (from_mask >> lfrom) & 1:
                    huffman_encode(i, bw)
                    board.play(legal)
                    break
    return len(bw.get_bytes()) * 8

def hill_climb(games, iterations):
    best = total_bits(games)
    psqt = chess_board.PSQT
    for _ in range(iterations):
        piece = random.randrange(6)
        sq = random.randrange(32)         # only files a..d on each rank
        # Convert (rank, file in 0..3) to literal indices for left and right
        rank = sq >> 2
        file_left = sq & 3
        idx_left  = rank * 8 + file_left
        idx_right = rank * 8 + (7 - file_left)
        delta = random.randint(-15, 15)
        if delta == 0:
            continue
        old_left  = psqt[piece][idx_left]
        old_right = psqt[piece][idx_right]
        psqt[piece][idx_left]  = old_left  + delta
        psqt[piece][idx_right] = old_right + delta
        score = total_bits(games)
        if score < best:
            best = score
        else:
            psqt[piece][idx_left]  = old_left
            psqt[piece][idx_right] = old_right
    return psqt, best
```

### Key constraints

- **File symmetry**: pair up squares `idx_left` and `idx_left ^ 7` (XOR-with-7 flips file) so the table stays left/right symmetric.
- **Pawn rank-1/rank-8 are always 0**: skip `piece == PAWN_I and (rank == 0 or rank == 7)`. Pawns can't legally be there.
- **Periodic save**: every 1000 iterations, dump current best PSQT as JSON.
- **Sample size**: use one file (~1840 games, ~120k moves) for speed. One iteration ~ a few seconds in pure Python. For 50k iterations, expect many hours - mention this in the script's docstring.

### Output

`psqt_tuned.json` containing `[[..64 ints..], ..., [..]]` (6 lists of 64). Replace the literal `PSQT = [...]` block in [chess_board.py](chess_board.py) lines 305-353 manually after reviewing.

### Validation

After replacing `PSQT`, re-run `train_huffman.py` (the new PSQT shifts ordering again so codes need to be re-derived), then `test_roundtrip.py` and `bench.py --label phase3`.

Realistic gain on full games: 1-3%. Skip this phase if you're satisfied with Phase 2 results.

---

## Phase 4 - Optional static arithmetic coder (`arith.py`)

This phase adds two things: a new module `arith.py` and a 1-byte flags field in the .cdi file format.

### Step 4.1 - Add `arith.py`

```python
# Static range arithmetic coder (Witten-Neal-Cleary scheme, 32-bit precision).
# Reads/writes through BitWriter/BitReader from bitstream.

PRECISION = 32
TOP        = 1 << PRECISION         # 2^32
HALF       = 1 << (PRECISION - 1)   # 2^31
QTR        = 1 << (PRECISION - 2)   # 2^30
THREE_QTR  = 3 << (PRECISION - 2)   # 3 * 2^30
MASK       = TOP - 1


class ArithEncoder:
    def __init__(self, writer, cumfreq):
        # cumfreq: list of length N+1, cumfreq[0]=0, cumfreq[N]=total
        self.writer = writer
        self.cumfreq = cumfreq
        self.total = cumfreq[-1]
        self.low = 0
        self.high = MASK
        self.pending = 0

    def _emit(self, bit):
        self.writer.write_bit(bit)
        inv = 1 - bit
        for _ in range(self.pending):
            self.writer.write_bit(inv)
        self.pending = 0

    def encode(self, sym):
        rng = self.high - self.low + 1
        self.high = self.low + (rng * self.cumfreq[sym + 1]) // self.total - 1
        self.low  = self.low + (rng * self.cumfreq[sym]) // self.total
        while True:
            if self.high < HALF:
                self._emit(0)
            elif self.low >= HALF:
                self._emit(1)
                self.low  -= HALF
                self.high -= HALF
            elif self.low >= QTR and self.high < THREE_QTR:
                self.pending += 1
                self.low  -= QTR
                self.high -= QTR
            else:
                break
            self.low  = (self.low  << 1) & MASK
            self.high = ((self.high << 1) | 1) & MASK

    def finish(self):
        self.pending += 1
        self._emit(0 if self.low < QTR else 1)


class ArithDecoder:
    def __init__(self, reader, cumfreq):
        self.reader = reader
        self.cumfreq = cumfreq
        self.total = cumfreq[-1]
        self.low = 0
        self.high = MASK
        self.value = 0
        for _ in range(PRECISION):
            self.value = (self.value << 1) | reader.read_bit()

    def decode(self):
        rng = self.high - self.low + 1
        target = ((self.value - self.low + 1) * self.total - 1) // rng
        # binary search in cumfreq
        lo, hi = 0, len(self.cumfreq) - 1
        while hi - lo > 1:
            mid = (lo + hi) >> 1
            if self.cumfreq[mid] <= target:
                lo = mid
            else:
                hi = mid
        sym = lo
        self.high = self.low + (rng * self.cumfreq[sym + 1]) // self.total - 1
        self.low  = self.low + (rng * self.cumfreq[sym]) // self.total
        while True:
            if self.high < HALF:
                pass
            elif self.low >= HALF:
                self.value -= HALF
                self.low   -= HALF
                self.high  -= HALF
            elif self.low >= QTR and self.high < THREE_QTR:
                self.value -= QTR
                self.low   -= QTR
                self.high  -= QTR
            else:
                break
            self.low   = (self.low  << 1) & MASK
            self.high  = ((self.high << 1) | 1) & MASK
            self.value = ((self.value << 1) & MASK) | self.reader.read_bit()
        return sym
```

### Step 4.2 - Load cumfreq from `move_freqs.json`

Add in `arith.py`:

```python
import json, os

def load_cumfreq(path='move_freqs.json'):
    if not os.path.exists(path):
        raise RuntimeError(f'Arithmetic codec needs move_freqs.json - run train_huffman.py first')
    with open(path) as f:
        freqs = json.load(f)
    # Normalize: contiguous indices 0..N-1, every entry > 0 (Laplace smoothing).
    max_idx = max(int(k) for k in freqs.keys())
    N = max_idx + 1
    counts = [1] * N   # +1 smoothing so every symbol is decodable
    for k, v in freqs.items():
        counts[int(k)] += int(v)
    cumfreq = [0] * (N + 1)
    for i, c in enumerate(counts):
        cumfreq[i + 1] = cumfreq[i] + c
    return cumfreq
```

### Step 4.3 - File format change: 1-byte flags field

This is the only file-format change in the whole plan.

In [compress.py](compress.py) lines 37-46, change:

```python
with open(output_path, 'wb') as f:
    f.write(b'CDI\n')
    flags = 0x01 if USE_ARITH else 0x00
    f.write(bytes([flags]))
    header_writer = BitWriter()
    ...
```

In [decompress.py](decompress.py) lines 14-21, change:

```python
magic = f.read(4)
assert magic == b'CDI\n', f'Bad magic: {magic}'
flags = f.read(1)[0]
USE_ARITH = bool(flags & 0x01)
remaining = f.read()
```

Both `compress.py` and `decompress.py` import `USE_ARITH` from [moves.py](moves.py) (or a small `config.py` module) and propagate it.

**Backward compatibility**: this breaks reading any .cdi file produced before this phase. Acceptable since we have no shipped .cdi files in the wild and `test_roundtrip.py` regenerates everything fresh.

### Step 4.4 - Wire into `moves.py`

```python
# moves.py
from operator import itemgetter
from bitstream import BitWriter, BitReader
from chess_board import (
    Board, parse_san_criteria, san, huffman_encode, huffman_decode, lsb, RANKS
)

USE_ARITH = False    # toggle to switch codec

_SORT_KEY = itemgetter(0)

if USE_ARITH:
    from arith import ArithEncoder, ArithDecoder, load_cumfreq
    _CUMFREQ = load_cumfreq()


class MoveEncoder:
    @staticmethod
    def encode_games(games, writer):
        board = Board()
        legals = []
        coder = ArithEncoder(writer, _CUMFREQ) if USE_ARITH else None
        for g in games:
            board.reset()
            for mv in g['_moves']:
                # ... same as today through `found = i; move = legal`
                if USE_ARITH:
                    coder.encode(found)
                else:
                    huffman_encode(found, writer)
                board.play(move)
        if USE_ARITH:
            coder.finish()

    @staticmethod
    def decode_game(board, move_count, reader, _coder_state=[None]):
        # _coder_state caches the ArithDecoder across calls in arith mode,
        # because arith state is global to the whole move stream, not per-game.
        if USE_ARITH:
            if _coder_state[0] is None:
                _coder_state[0] = ArithDecoder(reader, _CUMFREQ)
            decoder = _coder_state[0]
        legals = []
        moves = []
        for i in range(move_count):
            in_check = board.legal_moves(legals)
            legals.sort(key=_SORT_KEY, reverse=True)
            if moves and in_check:
                moves[-1] += '#' if not legals else '+'
            if USE_ARITH:
                idx = decoder.decode()
            else:
                idx = huffman_decode(reader)
            move = legals[idx]
            moves.append(san(move, legals))
            board.play(move)
        if moves:
            in_check = board.legal_moves(legals)
            if in_check:
                moves[-1] += '#' if not legals else '+'
        return moves
```

**Important**: the `ArithDecoder` must be shared across all games in a file because the arithmetic coder writes the whole move stream as one continuous codeword. The `_coder_state` default-arg cache above is one way; cleaner is to reset it explicitly in `decompress.py` before the per-game loop. Either approach is fine - pick one and document it.

In [decompress.py](decompress.py), reset the cache before the per-game loop:

```python
import moves as moves_module
moves_module.MoveEncoder.decode_game.__defaults__ = (..., [None])  # or expose a reset
```

Simpler API: move the cache into a `MoveEncoder` instance field and instantiate per file. Refactor `MoveEncoder.encode_games` and `MoveEncoder.decode_game` to be instance methods.

### Step 4.5 - Validation

```bash
USE_ARITH=0 python3 test_roundtrip.py    # default, Huffman path
USE_ARITH=1 python3 test_roundtrip.py    # arithmetic path
python3 bench.py --label phase4_arith
```

Compression target: 5-10% smaller move bytes vs Huffman.
Speed target: stay above 100 KB/s compress / 60 KB/s decompress. If we fall below that, the flag stays opt-in and not default.

(Reading `USE_ARITH` from an env var requires a small change in `moves.py` - `USE_ARITH = bool(int(os.environ.get('USE_ARITH', '0')))`. Alternative: a `--arith` CLI flag on `compress.py`.)

---

## Phase 5 - Validation rollout per phase

After EVERY phase:

1. `python3 test_roundtrip.py` - zero data loss on all 7 files. Non-negotiable.
2. `python3 bench.py --label phase<N>` - capture numbers.
3. Compare to `bench_results/baseline.json`:
   - `bits_per_move`: must drop or stay equal.
   - `compress_kbps` and `decompress_kbps`: must stay within 5% (Phases 0-3) or 30% (Phase 4 arithmetic mode).

If a phase regresses the gates, the rule is:

- Phase 2: retrain Huffman first (Phase 1 tool). If still bad, REVERT.
- Phase 3: retrain Huffman. If still bad, keep old PSQT.
- Phase 4: keep `USE_ARITH = False` as default; do not ship as the default codec.

---

## Files touched - final tally

New:
- `bench.py`
- `train_huffman.py`
- `tune_psqt.py`
- `arith.py`
- `move_freqs.json` (generated)
- `psqt_tuned.json` (generated)
- `bench_results/*.json` (generated)
- `chess_board_huffman_new.py` (generated, manual copy into chess_board.py)

Modified:
- [chess_board.py](chess_board.py):
  - Add `CAPTURE_VAL` constant (~line 357).
  - Add `Board.victim_role` method (~line 600).
  - Rewrite `_normal`, `_promotion`, `_castle`, `_en_passant` (lines 375-413).
  - Add `_cap_score` helper (~line 365).
  - Rewrite the four inlined blocks in `_gen_non_king` (lines 617-679) with hoisted victim bitboards and graduated capture.
  - Replace `HUFFMAN_CODES` block (lines 953-1010) with retrained codes.
  - Replace `PSQT` block (lines 305-353) with tuned tables (if Phase 3 ships).
- [moves.py](moves.py): codec branch (Phase 4 only).
- [compress.py](compress.py): 1-byte flags field after magic (Phase 4 only).
- [decompress.py](decompress.py): read 1-byte flags field after magic (Phase 4 only).

Unchanged: [bitstream.py](bitstream.py), [pgparse.py](pgparse.py), [metadata.py](metadata.py), [deflate.py](deflate.py).

---

## Decision flow

```mermaid
flowchart TD
    Baseline["Phase 0 baseline<br/>4.4 b/move, 185/110 KB/s"] --> Tool["Phase 1 train_huffman.py tool"]
    Tool --> Score["Phase 2 graduated captures + pawn exception"]
    Score --> Gate1{"bits/move regressed?"}
    Gate1 -->|no| Pst["Phase 3 PST hill-climb (optional)"]
    Gate1 -->|yes| RetrainA["Retrain HUFFMAN_CODES on corpus"]
    RetrainA --> Gate1b{"Still regressed?"}
    Gate1b -->|no| Pst
    Gate1b -->|yes| RevertScore["Revert Phase 2"]
    RevertScore --> Pst
    Pst --> Arith["Phase 4 arithmetic coding (flag)"]
    Arith --> Gate3{"Speed acceptable?"}
    Gate3 -->|yes| OptIn["Keep USE_ARITH opt-in (course constraint)"]
    Gate3 -->|no| OptIn
```
