import struct
import heapq
from bitstream import BitWriter, BitReader


class LZSSEncoder:
    WINDOW_SIZE = 4096
    MIN_MATCH = 3
    MAX_MATCH = 255
    MAX_CANDIDATES = 4

    def __init__(self, data):
        self.data = data
        self.pos = 0
        self.hash_table = {}

    def _hash_val(self, pos):
        if pos + 2 >= len(self.data):
            return None
        return (self.data[pos] << 10) ^ (self.data[pos + 1] << 5) ^ self.data[pos + 2]

    def _hash_pos(self, pos):
        h = self._hash_val(pos)
        if h is not None:
            chain = self.hash_table.get(h, [])
            chain.insert(0, pos)
            while len(chain) > self.MAX_CANDIDATES:
                chain.pop()
            self.hash_table[h] = chain

    def _match_len(self, a, b):
        n = 0
        while (b + n < len(self.data) and a + n < self.pos
               and n < self.MAX_MATCH and self.data[a + n] == self.data[b + n]):
            n += 1
        return n

    def next_token(self):
        if self.pos >= len(self.data):
            return None

        best_len = 0
        best_dist = 0

        h = self._hash_val(self.pos)
        if h is not None and h in self.hash_table:
            for cand in self.hash_table[h]:
                if self.pos - cand > self.WINDOW_SIZE:
                    continue
                length = self._match_len(cand, self.pos)
                if length > best_len:
                    best_len = length
                    best_dist = self.pos - cand
                    if best_len >= self.MAX_MATCH:
                        break

        if best_len >= self.MIN_MATCH:
            old_pos = self.pos
            self._hash_pos(old_pos)
            token = ('M', best_len, best_dist)
            self.pos += best_len
            for i in range(1, best_len):
                self._hash_pos(old_pos + i)
            return token
        else:
            literal = self.data[self.pos]
            self._hash_pos(self.pos)
            self.pos += 1
            return ('L', literal)


class CanonicalHuffman:
    MAX_BITS = 16

    def __init__(self):
        self.code_lengths = {}
        self.codes = {}
        self.first_code = {}
        self.symbol_table = {}

    def build_tree(self, freq):
        if not freq:
            return

        heap = []
        for sym, f in freq.items():
            if f > 0:
                heap.append((f, len(heap), [(sym, 0)]))

        if len(heap) == 0:
            heap = [(1, 0, [(0, 0)])]
        if len(heap) == 1:
            sym = heap[0][2][0][0]
            self.code_lengths[sym] = max(1, min(heap[0][2][0][1] + 1, self.MAX_BITS))
        else:
            heapq.heapify(heap)
            counter = len(heap)
            while len(heap) > 1:
                f1, _, left_symbols = heapq.heappop(heap)
                f2, _, right_symbols = heapq.heappop(heap)
                combined = []
                for sym, depth in left_symbols:
                    combined.append((sym, depth + 1))
                for sym, depth in right_symbols:
                    combined.append((sym, depth + 1))
                heapq.heappush(heap, (f1 + f2, counter, combined))
                counter += 1

            if heap:
                _, _, all_symbols = heap[0]
                for sym, depth in all_symbols:
                    self.code_lengths[sym] = min(depth, self.MAX_BITS)

        self._make_canonical()

    def _make_canonical(self):
        syms_by_len = self.code_lengths.items()
        sorted_syms = sorted(syms_by_len, key=lambda x: (x[1], x[0]))
        if not sorted_syms:
            return

        for length in range(1, self.MAX_BITS + 1):
            self.symbol_table[length] = []

        code = 0
        prev_len = sorted_syms[0][1]
        self.first_code[prev_len] = 0

        for sym, length in sorted_syms:
            if length > prev_len:
                code <<= (length - prev_len)
                self.first_code[length] = code
                prev_len = length
            self.codes[sym] = code
            self.symbol_table[length].append(sym)
            code += 1

        next_code = code
        for length in range(prev_len + 1, self.MAX_BITS + 2):
            self.first_code[length] = next_code
            next_code <<= 1

    def encode(self, symbol, writer):
        code = self.codes.get(symbol, 0)
        length = self.code_lengths.get(symbol, 0)
        if length > 0:
            writer.write_bits(code, length)

    def decode(self, reader):
        code = 0
        for length in range(1, self.MAX_BITS + 1):
            code = (code << 1) | reader.read_bit()
            if code < self.first_code.get(length + 1, (self.first_code.get(length, 0) + 1) << 1):
                idx = code - self.first_code.get(length, 0)
                table = self.symbol_table.get(length, [])
                if 0 <= idx < len(table):
                    return table[idx]
        return 0

    def write_tree(self, writer):
        max_len = max(self.code_lengths.values()) if self.code_lengths else 0
        for length in range(1, self.MAX_BITS + 1):
            if length > max_len:
                writer.write_varlen(0)
                continue
            syms = self.symbol_table.get(length, [])
            writer.write_varlen(len(syms))
            for sym in syms:
                writer.write_varlen(sym)

    @staticmethod
    def read_tree(reader):
        tree = CanonicalHuffman()
        for length in range(1, CanonicalHuffman.MAX_BITS + 1):
            count = reader.read_varlen()
            for _ in range(count):
                sym = reader.read_varlen()
                tree.code_lengths[sym] = length

        tree._make_canonical()
        return tree


class DeflateCodec:
    def compress(self, data):
        lz = LZSSEncoder(data)
        tokens = []
        while True:
            token = lz.next_token()
            if token is None:
                break
            tokens.append(token)

        packed = BitWriter()
        for token in tokens:
            if token[0] == 'L':
                packed.write_bit(0)
                packed.write_bits(token[1], 8)
            else:
                packed.write_bit(1)
                packed.write_bits(token[1] - 3, 8)
                packed.write_bits(token[2] - 1, 12)
        packed_bytes = packed.get_bytes()

        freq = {}
        for b in packed_bytes:
            freq[b] = freq.get(b, 0) + 1

        for i in range(256):
            if i not in freq:
                freq[i] = 0

        huff = CanonicalHuffman()
        huff.build_tree(freq)

        encoded = BitWriter()
        for b in packed_bytes:
            huff.encode(b, encoded)
        encoded_bytes = encoded.get_bytes()

        return encoded_bytes, huff, len(packed_bytes)

    def decompress(self, data, tree, expected_size, packed_size):
        dec_reader = BitReader(data)
        decoded_bytes = bytearray()
        total_bits = len(data) * 8
        bits_read = 0
        while len(decoded_bytes) < packed_size and dec_reader.byte_pos < len(data):
            b = tree.decode(dec_reader)
            decoded_bytes.append(b)

        token_bits = BitReader(bytes(decoded_bytes[:packed_size]))
        output = bytearray()

        while len(output) < expected_size:
            flag = token_bits.read_bit()
            if flag == 0:
                lit = token_bits.read_bits(8)
                output.append(lit)
            else:
                length = token_bits.read_bits(8) + 3
                dist = token_bits.read_bits(12) + 1
                start = len(output) - dist
                for i in range(length):
                    if start + i >= 0 and start + i < len(output):
                        output.append(output[start + i])
                    else:
                        output.append(0)

        return bytes(output[:expected_size])
