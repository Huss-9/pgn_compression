class BitWriter:
    def __init__(self):
        self.bits = []
        self._byte = 0
        self._count = 0

    def write_bit(self, bit):
        self._byte = (self._byte << 1) | (bit & 1)
        self._count += 1
        if self._count == 8:
            self.bits.append(self._byte)
            self._byte = 0
            self._count = 0

    def write_bits(self, value, n):
        if n <= 0:
            return
        for i in range(n - 1, -1, -1):
            self.write_bit((value >> i) & 1)

    def write_varlen(self, value):
        self.flush()
        if value == 0:
            self.bits.append(0)
            return
        nbytes = max(1, (value.bit_length() + 6) // 7)
        for i in range(nbytes - 1, -1, -1):
            byte_val = (value >> (7 * i)) & 0x7F
            if i > 0:
                byte_val |= 0x80
            self.bits.append(byte_val)

    def flush(self):
        if self._count > 0:
            self._byte <<= (8 - self._count)
            self.bits.append(self._byte)
            self._byte = 0
            self._count = 0

    def get_bytes(self):
        self.flush()
        return bytes(self.bits)

    def write_bytes(self, data):
        self.flush()
        if isinstance(data, str):
            data = data.encode('utf-8')
        self.bits.extend(data)


class BitReader:
    def __init__(self, data):
        if isinstance(data, (bytes, bytearray)):
            self.data = bytes(data)
        else:
            self.data = data
        self.byte_pos = 0
        self.bit_pos = 0

    def read_bit(self):
        if self.byte_pos >= len(self.data):
            return 0
        byte = self.data[self.byte_pos]
        bit = (byte >> (7 - self.bit_pos)) & 1
        self.bit_pos += 1
        if self.bit_pos == 8:
            self.bit_pos = 0
            self.byte_pos += 1
        return bit

    def read_bits(self, n):
        if n <= 0:
            return 0
        value = 0
        for _ in range(n):
            value = (value << 1) | self.read_bit()
        return value

    def read_varlen(self):
        value = 0
        while True:
            byte = self.data[self.byte_pos]
            self.byte_pos += 1
            self.bit_pos = 0
            value = (value << 7) | (byte & 0x7F)
            if not (byte & 0x80):
                break
        return value

    def read_bytes(self, n):
        result = bytearray()
        for _ in range(n):
            if self.bit_pos != 0:
                self.bit_pos = 0
                self.byte_pos += 1
            if self.byte_pos < len(self.data):
                result.append(self.data[self.byte_pos])
                self.byte_pos += 1
        return bytes(result)

    def remaining_bytes(self):
        self.flush_to_byte()
        return len(self.data) - self.byte_pos

    def flush_to_byte(self):
        if self.bit_pos != 0:
            self.bit_pos = 0
            self.byte_pos += 1
