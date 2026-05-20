#!/usr/bin/env python3
import sys
import struct
from bitstream import BitWriter
from pgparse import parse_pgn
from metadata import MetadataCodec
from moves import MoveCodec, ArithmeticCoder
from deflate import DeflateCodec


def compress(input_path, output_path):
    games = parse_pgn(input_path)

    meta = MetadataCodec()
    meta.build_dictionaries(games)

    mc = MoveCodec()
    mc.build_model(games)

    move_ids_list = []
    for g in games:
        move_ids = []
        for m in g['_moves']:
            mid = mc.move_to_id.get(m, 0)
            move_ids.append(mid)
        move_ids_list.append(move_ids)

    writer = BitWriter()
    writer.write_bits(len(games), 32)

    for i, g in enumerate(games):
        meta.encode_game(g, writer)
        writer.write_bits(len(move_ids_list[i]), 16)
        ac = ArithmeticCoder()
        ac_writer = BitWriter()
        ac.set_writer(ac_writer)
        mc.encode_moves(move_ids_list[i], ac)
        ac.flush()
        ac_data = ac_writer.get_bytes()
        writer.write_bits(len(ac_data), 16)
        for b in ac_data:
            writer.write_bits(b, 8)

    combined = writer.get_bytes()

    deflate = DeflateCodec()
    encoded, huff_tree, packed_size = deflate.compress(combined)

    with open(output_path, 'wb') as f:
        f.write(b'CDI\n')
        meta.write_dicts(f)
        mc.write_model(f)
        header_writer = BitWriter()
        huff_tree.write_tree(header_writer)
        f.write(header_writer.get_bytes())
        f.write(struct.pack('<I', len(combined)))
        f.write(struct.pack('<I', packed_size))
        f.write(encoded)

    original_size = sum(len(g['_moves']) * 4 + 350 for g in games)
    compressed_size = 4 + len(encoded) + 4
    ratio = original_size / max(compressed_size, 1)
    print(f'Compressed: {input_path} -> {output_path}')
    print(f'  Games: {len(games)}, Original est: {original_size/1024:.1f} KB, '
          f'Compressed: {compressed_size/1024:.1f} KB, Ratio: {ratio:.1f}x')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        print(f'Usage: {sys.argv[0]} <input.pgn> <output.cdi>')
        sys.exit(1)
    compress(sys.argv[1], sys.argv[2])
