import struct
from bitstream import BitWriter, BitReader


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
    def __init__(self):
        self.move_to_id = {}
        self.id_to_move = {}
        self.conditional = {}
        self.cond_total = {}
        self.unconditional = []
        self.uncond_total = 0
        self.escape_id = None

    def build_model(self, games):
        move_freq = {}
        for g in games:
            for m in g.get('_moves', []):
                move_freq[m] = move_freq.get(m, 0) + 1

        sorted_moves = sorted(move_freq.items(), key=lambda x: (-x[1], x[0]))
        for i, (move, _) in enumerate(sorted_moves):
            self.move_to_id[move] = i
            self.id_to_move[i] = move

        self.escape_id = len(sorted_moves)

        cond_counts = {}
        for g in games:
            moves = g.get('_moves', [])
            prev_id = None
            for m in moves:
                mid = self.move_to_id.get(m)
                if mid is None:
                    continue
                if prev_id is not None:
                    if prev_id not in cond_counts:
                        cond_counts[prev_id] = {}
                    cond_counts[prev_id][mid] = cond_counts[prev_id].get(mid, 0) + 1
                prev_id = mid

        for prev_id, counts in cond_counts.items():
            table = []
            total = 0
            for mid, cnt in sorted(counts.items(), key=lambda x: (-x[1], x[0])):
                total += cnt
                table.append((mid, total))
            total += 1
            table.append((self.escape_id, total))
            self.conditional[prev_id] = table
            self.cond_total[prev_id] = total

        cum = 0
        for i in range(len(sorted_moves)):
            cum += move_freq.get(self.id_to_move[i], 1)
            self.unconditional.append(cum)
        self.uncond_total = cum

    def encode_moves(self, move_ids, ac):
        prev_id = None
        for mid in move_ids:
            if prev_id is not None and prev_id in self.conditional:
                table = self.conditional[prev_id]
                total = self.cond_total[prev_id]
                sym_low = 0
                found = False
                for sym, sym_high in table:
                    if sym == mid:
                        ac.encode(sym_low, sym_high, total)
                        found = True
                        break
                    sym_low = sym_high
                if found:
                    prev_id = mid
                    continue
                for sym, sym_high in table:
                    if sym == self.escape_id:
                        ac.encode(sym_low, sym_high, total)
                        break
                    sym_low = sym_high
            self._encode_unconditional(mid, ac)
            prev_id = mid

    def _encode_unconditional(self, mid, ac):
        cum_low = self.unconditional[mid - 1] if mid > 0 else 0
        cum_high = self.unconditional[mid]
        ac.encode(cum_low, cum_high, self.uncond_total)

    def decode_moves(self, count, ac):
        move_ids = []
        prev_id = None
        for _ in range(count):
            if prev_id is not None and prev_id in self.conditional:
                table = self.conditional[prev_id]
                total = self.cond_total[prev_id]
                target = ac.decode_target(total)
                sym_low = 0
                mid = None
                for sym, sym_high in table:
                    if target < sym_high:
                        mid = sym
                        ac.decode_update(sym_low, sym_high, total)
                        break
                    sym_low = sym_high
                if mid is None:
                    mid = 0
                if mid == self.escape_id:
                    mid = self._decode_unconditional(ac)
            else:
                mid = self._decode_unconditional(ac)
            move_ids.append(mid)
            prev_id = mid
        return move_ids

    def _decode_unconditional(self, ac):
        target = ac.decode_target(self.uncond_total)
        for i, cum in enumerate(self.unconditional):
            if target < cum:
                cum_low = self.unconditional[i - 1] if i > 0 else 0
                ac.decode_update(cum_low, cum, self.uncond_total)
                return i
        last = len(self.unconditional) - 1
        cum_low = self.unconditional[last - 1] if last > 0 else 0
        ac.decode_update(cum_low, self.unconditional[last], self.uncond_total)
        return last

    def write_model(self, f):
        f.write(struct.pack('<H', len(self.id_to_move)))
        for i in range(len(self.id_to_move)):
            move = self.id_to_move[i]
            mb = move.encode('utf-8')
            f.write(struct.pack('<B', len(mb)))
            f.write(mb)

        f.write(struct.pack('<I', self.uncond_total))
        f.write(struct.pack('<H', len(self.unconditional)))
        for v in self.unconditional:
            f.write(struct.pack('<I', v))

        f.write(struct.pack('<H', len(self.conditional)))
        for prev_id, table in self.conditional.items():
            f.write(struct.pack('<H', prev_id))
            f.write(struct.pack('<I', self.cond_total[prev_id]))
            f.write(struct.pack('<H', len(table)))
            for sym, cum in table:
                f.write(struct.pack('<H', sym))
                f.write(struct.pack('<I', cum))

    @staticmethod
    def read_model(f):
        mc = MoveCodec()
        move_count = struct.unpack('<H', f.read(2))[0]
        for _ in range(move_count):
            mlen = struct.unpack('<B', f.read(1))[0]
            move = f.read(mlen).decode('utf-8')
            mc.move_to_id[move] = len(mc.id_to_move)
            mc.id_to_move[len(mc.id_to_move)] = move

        mc.escape_id = move_count
        mc.uncond_total = struct.unpack('<I', f.read(4))[0]
        ulen = struct.unpack('<H', f.read(2))[0]
        mc.unconditional = []
        for _ in range(ulen):
            mc.unconditional.append(struct.unpack('<I', f.read(4))[0])

        cond_count = struct.unpack('<H', f.read(2))[0]
        for _ in range(cond_count):
            prev_id = struct.unpack('<H', f.read(2))[0]
            total = struct.unpack('<I', f.read(4))[0]
            mc.cond_total[prev_id] = total
            tblen = struct.unpack('<H', f.read(2))[0]
            table = []
            for __ in range(tblen):
                sym = struct.unpack('<H', f.read(2))[0]
                cum = struct.unpack('<I', f.read(4))[0]
                table.append((sym, cum))
            mc.conditional[prev_id] = table

        return mc
