import struct
import bisect


class ArithmeticCoder:
    def __init__(self):
        self.low = 0
        self.high = 0xFFFFFFFF
        self.pending_bits = 0
        self.writer = None
        self.reader = None
        self.code = 0

    def set_writer(self, writer):
        self.writer = writer
        self.reader = None
        self.low = 0
        self.high = 0xFFFFFFFF
        self.pending_bits = 0

    def set_reader(self, reader):
        self.reader = reader
        self.writer = None
        self.low = 0
        self.high = 0xFFFFFFFF
        self.code = 0
        for _ in range(32):
            self.code = (self.code << 1) | self.reader.read_bit()

    def _output_bit_plus_pending(self, bit):
        self.writer.write_bit(bit)
        while self.pending_bits > 0:
            self.writer.write_bit(1 - bit)
            self.pending_bits -= 1

    def _renorm(self):
        TOP = 0x80000000
        while True:
            if self.high < TOP:
                if self.writer is not None:
                    self._output_bit_plus_pending(0)
            elif self.low >= TOP:
                if self.writer is not None:
                    self._output_bit_plus_pending(1)
                self.low -= TOP
                self.high -= TOP
                if self.reader is not None:
                    self.code -= TOP
            elif self.low >= 0x40000000 and self.high < 0xC0000000:
                if self.writer is not None:
                    self.pending_bits += 1
                self.low -= 0x40000000
                self.high -= 0x40000000
                if self.reader is not None:
                    self.code -= 0x40000000
            else:
                break
            self.low <<= 1
            self.high = (self.high << 1) | 1
            if self.reader is not None:
                self.code = (self.code << 1) | self.reader.read_bit()

    def encode(self, cum_low, cum_high, total):
        r = self.high - self.low + 1
        self.high = self.low + (r * cum_high) // total - 1
        self.low = self.low + (r * cum_low) // total
        self._renorm()

    def decode_target(self, total):
        r = self.high - self.low + 1
        return ((self.code - self.low + 1) * total - 1) // r

    def decode_update(self, cum_low, cum_high, total):
        r = self.high - self.low + 1
        self.high = self.low + (r * cum_high) // total - 1
        self.low = self.low + (r * cum_low) // total
        self._renorm()

    def flush(self):
        if self.writer is not None:
            self.pending_bits += 1
            if self.low < 0x40000000:
                self._output_bit_plus_pending(0)
            else:
                self._output_bit_plus_pending(1)
            self.writer.flush()


class MoveCodec:
    """Move vocabulary: id <-> SAN string mapping.

    The probability model lives in AdaptivePPM and is *not* serialized;
    only the vocabulary is written to the file.
    """

    def __init__(self):
        self.move_to_id = {}
        self.id_to_move = {}

    def build_vocabulary(self, games):
        freq = {}
        for g in games:
            for m in g.get('_moves', []):
                freq[m] = freq.get(m, 0) + 1
        sorted_moves = sorted(freq.items(), key=lambda x: (-x[1], x[0]))
        for i, (move, _) in enumerate(sorted_moves):
            self.move_to_id[move] = i
            self.id_to_move[i] = move

    @property
    def num_moves(self):
        return len(self.id_to_move)

    @property
    def eog_id(self):
        return len(self.id_to_move)

    @property
    def alphabet_size(self):
        return len(self.id_to_move) + 1

    def write_table(self, f):
        f.write(struct.pack('<H', len(self.id_to_move)))
        for i in range(len(self.id_to_move)):
            mb = self.id_to_move[i].encode('utf-8')
            f.write(struct.pack('<B', len(mb)))
            f.write(mb)

    @staticmethod
    def read_table(f):
        mc = MoveCodec()
        count = struct.unpack('<H', f.read(2))[0]
        for _ in range(count):
            mlen = struct.unpack('<B', f.read(1))[0]
            move = f.read(mlen).decode('utf-8')
            mc.move_to_id[move] = len(mc.id_to_move)
            mc.id_to_move[len(mc.id_to_move)] = move
        return mc


class AdaptivePPM:
    """Adaptive PPMC: order-1 -> order-0 -> uniform over unseen.

    Both encoder and decoder start from an empty model and call _update()
    after every symbol, so they stay in lockstep. Nothing about the model
    is ever written to the file.

    Escape probability follows Method C (PPMC):
        P(esc) = distinct_syms / (total_count + distinct_syms)
    so the escape slot occupies [total_count, total_count + distinct).

    Data layout per context (one list, accessed by index in hot loop):
        ctx[0] = syms    : list[int]        symbol IDs in insertion order
        ctx[1] = counts  : list[int]        parallel counts
        ctx[2] = idx_map : dict[int -> int] sym -> position in syms/counts
        ctx[3] = total   : int              sum(counts)
    Encode iterates counts[:idx] to compute cum_low (O(k) but with cheap
    list-index loop instead of Python dict iteration). Update is O(1):
    just ``counts[idx] += 1``. Decode iterates counts to locate the
    target; same constant as encode.
    """

    # Keep total + esc (what the AC sees) strictly under 2^14, the safe limit
    # for a 32-bit arithmetic coder (r >= 2^30 after renorm gives r/total >= 2^16
    # of resolution per symbol).  Pushing this close to 2^14 instead of the
    # textbook-cautious 8000 matters because the rescale check is
    # `total + len(counts) >= MAX_TOTAL`: once a context's distinct-symbol
    # count grows past MAX_TOTAL/2, the halving-counts rescale can never bring
    # the trigger below threshold and it would fire on *every* update.  Chess
    # alphabets are well under 8000 so 16383 gives generous headroom.
    MAX_TOTAL = 16383

    def __init__(self, n_symbols):
        self.N = n_symbols
        self.cond = {}                  # prev_sym -> [syms, counts, idx_map, total]
        self.uncond_syms = []
        self.uncond_counts = []
        self.uncond_idx = {}
        self.uncond_total = 0
        self.seen = set()

    def encode(self, prev, sym, ac):
        # ---------------- Order-1 ----------------
        if prev is not None:
            ctx = self.cond.get(prev)
            if ctx is not None:
                counts = ctx[1]
                base = ctx[3]
                esc = len(counts)
                total = base + esc
                idx = ctx[2].get(sym)
                if idx is not None:
                    cum_low = 0
                    for i in range(idx):
                        cum_low += counts[i]
                    ac.encode(cum_low, cum_low + counts[idx], total)
                    self._update(prev, sym)
                    return
                ac.encode(base, total, total)

        # ---------------- Order-0 ----------------
        u_total = self.uncond_total
        if u_total > 0:
            counts = self.uncond_counts
            esc = len(counts)
            total = u_total + esc
            idx = self.uncond_idx.get(sym)
            if idx is not None:
                cum_low = 0
                for i in range(idx):
                    cum_low += counts[i]
                ac.encode(cum_low, cum_low + counts[idx], total)
                self._update(prev, sym)
                return
            ac.encode(u_total, total, total)

        # ---------------- Order-(-1): uniform over unseen ----------------
        unseen_count = self.N - len(self.seen)
        idx = self._unseen_index(sym)
        ac.encode(idx, idx + 1, unseen_count)
        self._update(prev, sym)

    def decode(self, prev, ac):
        # ---------------- Order-1 ----------------
        if prev is not None:
            ctx = self.cond.get(prev)
            if ctx is not None:
                syms = ctx[0]
                counts = ctx[1]
                base = ctx[3]
                esc = len(counts)
                total = base + esc
                target = ac.decode_target(total)
                if target < base:
                    cum = 0
                    for i in range(len(counts)):
                        new_cum = cum + counts[i]
                        if target < new_cum:
                            ac.decode_update(cum, new_cum, total)
                            sym = syms[i]
                            self._update(prev, sym)
                            return sym
                        cum = new_cum
                ac.decode_update(base, total, total)

        # ---------------- Order-0 ----------------
        u_total = self.uncond_total
        if u_total > 0:
            counts = self.uncond_counts
            syms = self.uncond_syms
            esc = len(counts)
            total = u_total + esc
            target = ac.decode_target(total)
            if target < u_total:
                cum = 0
                for i in range(len(counts)):
                    new_cum = cum + counts[i]
                    if target < new_cum:
                        ac.decode_update(cum, new_cum, total)
                        sym = syms[i]
                        self._update(prev, sym)
                        return sym
                    cum = new_cum
            ac.decode_update(u_total, total, total)

        # ---------------- Order-(-1) ----------------
        unseen_count = self.N - len(self.seen)
        target = ac.decode_target(unseen_count)
        sym = self._sym_from_unseen_index(target)
        ac.decode_update(target, target + 1, unseen_count)
        self._update(prev, sym)
        return sym

    def _unseen_index(self, sym):
        below = 0
        for s in self.seen:
            if s < sym:
                below += 1
        return sym - below

    def _sym_from_unseen_index(self, idx):
        sym = idx
        for s in sorted(self.seen):
            if s <= sym:
                sym += 1
            else:
                break
        return sym

    def _update(self, prev, sym):
        # Order-1 update
        if prev is not None:
            ctx = self.cond.get(prev)
            if ctx is None:
                self.cond[prev] = [[sym], [1], {sym: 0}, 1]
            else:
                counts = ctx[1]
                idx_map = ctx[2]
                pos = idx_map.get(sym)
                if pos is None:
                    idx_map[sym] = len(counts)
                    ctx[0].append(sym)
                    counts.append(1)
                else:
                    counts[pos] += 1
                ctx[3] += 1
                if ctx[3] + len(counts) >= self.MAX_TOTAL:
                    new_total = 0
                    for i in range(len(counts)):
                        c = counts[i] >> 1
                        if c < 1:
                            c = 1
                        counts[i] = c
                        new_total += c
                    ctx[3] = new_total

        # Order-0 update
        u_idx = self.uncond_idx
        pos = u_idx.get(sym)
        if pos is None:
            u_idx[sym] = len(self.uncond_syms)
            self.uncond_syms.append(sym)
            self.uncond_counts.append(1)
            self.seen.add(sym)
        else:
            self.uncond_counts[pos] += 1
        self.uncond_total += 1

        if self.uncond_total + len(self.uncond_counts) >= self.MAX_TOTAL:
            counts = self.uncond_counts
            new_total = 0
            for i in range(len(counts)):
                c = counts[i] >> 1
                if c < 1:
                    c = 1
                counts[i] = c
                new_total += c
            self.uncond_total = new_total
