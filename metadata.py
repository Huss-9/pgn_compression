import struct
from bitstream import BitWriter, BitReader

FIELDS = [
    'Event', 'Site', 'White', 'Black', 'Result', 'UTCDate', 'UTCTime',
    'WhiteElo', 'BlackElo', 'ECO', 'Opening', 'TimeControl', 'Termination',
    'WhiteRatingDiff', 'BlackRatingDiff',
]

RESULT_MAP = {'1-0': 0, '0-1': 1, '1/2-1/2': 2, '*': 3}
RESULT_REV = {0: '1-0', 1: '0-1', 2: '1/2-1/2', 3: '*'}

TERM_MAP = {'Normal': 0, 'Time forfeit': 1, 'Abandoned': 2, 'Rules infraction': 3}
TERM_REV = {0: 'Normal', 1: 'Time forfeit', 2: 'Abandoned', 3: 'Rules infraction'}

UNKNOWN_TERM = 0
UNKNOWN_RESULT = 3

FIELD_NAMES = [
    'Event', 'Site', 'White', 'Black', 'Result', 'UTCDate', 'UTCTime',
    'WhiteElo', 'BlackElo', 'ECO', 'Opening', 'TimeControl', 'Termination',
    'WhiteRatingDiff', 'BlackRatingDiff',
]

STR_FIELDS = {'Event', 'White', 'Black', 'UTCDate', 'ECO', 'Opening', 'TimeControl', 'Termination'}

# Site is *not* in STR_FIELDS: every game on Lichess has a unique URL of the
# form "https://lichess.org/<8-char base62 id>", so a per-file dictionary
# would store all 28k URLs once *and* pay 15 bits per game for the index.
# Instead we hard-code the prefix and emit only the 8-byte suffix per game.
SITE_PREFIX = 'https://lichess.org/'
SITE_SUFFIX_LEN = 8


def _field_index(name):
    try:
        return FIELD_NAMES.index(name)
    except ValueError:
        return -1


class MetadataCodec:
    def __init__(self):
        self.dicts = {}
        self.reverse_dicts = {}

    def build_dictionaries(self, games):
        for field in STR_FIELDS:
            values = set()
            for g in games:
                if field in g:
                    values.add(g[field])
            sorted_vals = sorted(values)
            self.dicts[field] = sorted_vals
            self.reverse_dicts[field] = {v: i for i, v in enumerate(sorted_vals)}

    def write_dicts(self, f):
        f.write(struct.pack('<B', len(STR_FIELDS)))
        for field in sorted(STR_FIELDS):
            name = field.encode('utf-8')
            f.write(struct.pack('<B', len(name)))
            f.write(name)
            vals = self.dicts.get(field, [])
            f.write(struct.pack('<H', len(vals)))
            for v in vals:
                vb = v.encode('utf-8')
                f.write(struct.pack('<H', len(vb)))
                f.write(vb)

    @staticmethod
    def read_dicts(f):
        codec = MetadataCodec()
        field_count = struct.unpack('<B', f.read(1))[0]
        for _ in range(field_count):
            name_len = struct.unpack('<B', f.read(1))[0]
            name = f.read(name_len).decode('utf-8')
            val_count = struct.unpack('<H', f.read(2))[0]
            vals = []
            for __ in range(val_count):
                val_len = struct.unpack('<H', f.read(2))[0]
                val = f.read(val_len).decode('utf-8')
                vals.append(val)
            codec.dicts[name] = vals
            codec.reverse_dicts[name] = {v: i for i, v in enumerate(vals)}
        return codec

    def _get_bitlen(self, field):
        sz = len(self.dicts.get(field, []))
        if sz <= 1:
            return 1
        return max(1, (sz - 1).bit_length())

    def _encode_value(self, field, value, writer):
        idx_map = self.reverse_dicts.get(field, {})
        idx = idx_map.get(value, 0)
        bits = self._get_bitlen(field)
        writer.write_bits(idx, bits)

    def _decode_value(self, field, reader):
        bits = self._get_bitlen(field)
        idx = reader.read_bits(bits)
        return self.dicts.get(field, [''])[min(idx, len(self.dicts.get(field, [''])) - 1)]

    def encode_game(self, game, writer):
        move_count = len(game.get('_moves', []))
        writer.write_bits(move_count, 9)
        for field in FIELD_NAMES:
            if field == 'Result':
                continue
            if field in {'WhiteElo', 'BlackElo'}:
                val = game.get(field, '0')
                try:
                    elo = int(val)
                except ValueError:
                    elo = 0
                writer.write_bits(min(elo, 3000), 12)
            elif field == 'UTCTime':
                val = game.get(field, '00:00:00')
                parts = val.strip().split(':')
                h = int(parts[0]) if len(parts) > 0 else 0
                m = int(parts[1]) if len(parts) > 1 else 0
                s = int(parts[2]) if len(parts) > 2 else 0
                writer.write_bits(h & 0x1F, 5)
                writer.write_bits(m & 0x3F, 6)
                writer.write_bits(s & 0x3F, 6)
            elif field == 'Site':
                site = game.get('Site', '')
                if site.startswith(SITE_PREFIX):
                    suffix = site[len(SITE_PREFIX):]
                else:
                    suffix = site
                suffix = (suffix + '\x00' * SITE_SUFFIX_LEN)[:SITE_SUFFIX_LEN]
                for ch in suffix:
                    writer.write_bits(ord(ch) & 0xFF, 8)
            elif field in STR_FIELDS:
                self._encode_value(field, game.get(field, ''), writer)
            elif field == 'WhiteRatingDiff':
                val = game.get(field)
                writer.write_bit(1 if val is not None else 0)
                if val is not None:
                    try:
                        v = int(val)
                    except ValueError:
                        v = 0
                    if v < 0:
                        v = (abs(v) & 0x7F) | 0x80
                    else:
                        v = v & 0x7F
                    writer.write_bits(v, 8)
            elif field == 'BlackRatingDiff':
                val = game.get(field)
                writer.write_bit(1 if val is not None else 0)
                if val is not None:
                    try:
                        v = int(val)
                    except ValueError:
                        v = 0
                    if v < 0:
                        v = (abs(v) & 0x7F) | 0x80
                    else:
                        v = v & 0x7F
                    writer.write_bits(v, 8)

        result = game.get('Result', '*')
        writer.write_bits(RESULT_MAP.get(result, UNKNOWN_RESULT), 2)

    def decode_game(self, reader):
        game = {}
        game['_move_count'] = reader.read_bits(9)
        for field in FIELD_NAMES:
            if field == 'Result':
                continue
            if field in {'WhiteElo', 'BlackElo'}:
                elo = reader.read_bits(12)
                game[field] = str(elo)
            elif field == 'UTCTime':
                h = reader.read_bits(5)
                m = reader.read_bits(6)
                s = reader.read_bits(6)
                game[field] = f'{h:02d}:{m:02d}:{s:02d}'
            elif field == 'Site':
                chars = []
                for _ in range(SITE_SUFFIX_LEN):
                    chars.append(chr(reader.read_bits(8)))
                game['Site'] = SITE_PREFIX + ''.join(chars).rstrip('\x00')
            elif field in STR_FIELDS:
                game[field] = self._decode_value(field, reader)
            elif field == 'WhiteRatingDiff':
                present = reader.read_bit()
                if present:
                    v = reader.read_bits(8)
                    if v & 0x80:
                        v = -(v & 0x7F)
                    game[field] = f'+{v}' if v >= 0 else str(v)
            elif field == 'BlackRatingDiff':
                present = reader.read_bit()
                if present:
                    v = reader.read_bits(8)
                    if v & 0x80:
                        v = -(v & 0x7F)
                    game[field] = f'+{v}' if v >= 0 else str(v)

        game['Result'] = RESULT_REV.get(reader.read_bits(2), '*')
        return game
