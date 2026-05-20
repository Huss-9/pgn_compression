"""Static range arithmetic coder for move indices."""
import json
import os

from bitstream import BitWriter, BitReader

PRECISION = 32
TOP = 1 << PRECISION
HALF = 1 << (PRECISION - 1)
QTR = 1 << (PRECISION - 2)
THREE_QTR = 3 << (PRECISION - 2)
MASK = TOP - 1


class ArithEncoder:
    def __init__(self, writer, cumfreq):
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
        self.low = self.low + (rng * self.cumfreq[sym]) // self.total
        while True:
            if self.high < HALF:
                self._emit(0)
            elif self.low >= HALF:
                self._emit(1)
                self.low -= HALF
                self.high -= HALF
            elif self.low >= QTR and self.high < THREE_QTR:
                self.pending += 1
                self.low -= QTR
                self.high -= QTR
            else:
                break
            self.low = (self.low << 1) & MASK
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
        lo, hi = 0, len(self.cumfreq) - 1
        while hi - lo > 1:
            mid = (lo + hi) >> 1
            if self.cumfreq[mid] <= target:
                lo = mid
            else:
                hi = mid
        sym = lo
        self.high = self.low + (rng * self.cumfreq[sym + 1]) // self.total - 1
        self.low = self.low + (rng * self.cumfreq[sym]) // self.total
        while True:
            if self.high < HALF:
                pass
            elif self.low >= HALF:
                self.value -= HALF
                self.low -= HALF
                self.high -= HALF
            elif self.low >= QTR and self.high < THREE_QTR:
                self.value -= QTR
                self.low -= QTR
                self.high -= QTR
            else:
                break
            self.low = (self.low << 1) & MASK
            self.high = ((self.high << 1) | 1) & MASK
            self.value = ((self.value << 1) & MASK) | self.reader.read_bit()
        return sym


def load_cumfreq(path='move_freqs.json'):
    if not os.path.exists(path):
        raise RuntimeError(
            f'Arithmetic codec needs {path} - run train_huffman.py first'
        )
    with open(path) as f:
        freqs = json.load(f)
    max_idx = max(int(k) for k in freqs.keys())
    n = max_idx + 1
    counts = [1] * n
    for k, v in freqs.items():
        counts[int(k)] += int(v)
    cumfreq = [0] * (n + 1)
    for i, c in enumerate(counts):
        cumfreq[i + 1] = cumfreq[i] + c
    return cumfreq
