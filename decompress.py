#!/usr/bin/env python3
import sys
import struct
from bitstream import BitWriter, BitReader
from metadata import MetadataCodec
from moves import MoveCodec, ArithmeticCoder
from deflate import DeflateCodec, CanonicalHuffman
from pgparse import format_pgn


def decompress(input_path, output_path):
    with open(input_path, 'rb') as f:
        magic = f.read(4)
        assert magic == b'CDI\n', f'Bad magic: {magic}'

        meta = MetadataCodec.read_dicts(f)
        mc = MoveCodec.read_model(f)

        remaining = f.read()
        rdr = BitReader(remaining)
        huff_tree = CanonicalHuffman.read_tree(rdr)
        rdr.flush_to_byte()
        offset = rdr.byte_pos
        orig_size = struct.unpack('<I', remaining[offset:offset + 4])[0]
        packed_size = struct.unpack('<I', remaining[offset + 4:offset + 8])[0]
        encoded = remaining[offset + 8:]

    deflate = DeflateCodec()
    combined = deflate.decompress(encoded, huff_tree, orig_size, packed_size)

    reader = BitReader(combined)
    num_games = reader.read_bits(32)

    games = []
    for _ in range(num_games):
        g = meta.decode_game(reader)
        move_count = reader.read_bits(16)
        ac_byte_count = reader.read_bits(16)
        ac_bytes = bytes(reader.read_bits(8) for _ in range(ac_byte_count))
        ac = ArithmeticCoder()
        ac.set_reader(BitReader(ac_bytes))
        move_ids = mc.decode_moves(move_count, ac)
        g['_moves'] = [mc.id_to_move.get(mid, '') for mid in move_ids]
        games.append(g)

    pgn_text = format_pgn(games)
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(pgn_text)

    print(f'Decompressed: {input_path} -> {output_path}')
    print(f'  Games: {len(games)}')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        print(f'Usage: {sys.argv[0]} <input.cdi> <output.pgn>')
        sys.exit(1)
    decompress(sys.argv[1], sys.argv[2])
