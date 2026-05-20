#!/usr/bin/env python3
import io
import sys
import os
import struct
from bitstream import BitWriter
from pgparse import parse_pgn
from metadata import MetadataCodec
from moves import MoveEncoder, USE_ARITH, CDI_FLAG_ARITH
from deflate import DeflateCodec


def compress(input_path, output_path):
    games = parse_pgn(input_path)

    meta = MetadataCodec()
    meta.build_dictionaries(games)

    move_writer = BitWriter()
    MoveEncoder.encode_games(games, move_writer)
    move_bytes = move_writer.get_bytes()

    meta_writer = BitWriter()
    meta_writer.write_bits(len(games), 32)
    for g in games:
        meta.encode_game(g, meta_writer)
    meta_bytes = meta_writer.get_bytes()

    header_buf = io.BytesIO()
    meta.write_dicts(header_buf)
    header_buf.write(meta_bytes)
    header_bytes = header_buf.getvalue()

    deflate = DeflateCodec()
    encoded, huff_tree, packed_size = deflate.compress(header_bytes)

    with open(output_path, 'wb') as f:
        f.write(b'CDI\n')
        flags = CDI_FLAG_ARITH if USE_ARITH else 0x00
        f.write(bytes([flags]))
        header_writer = BitWriter()
        huff_tree.write_tree(header_writer)
        f.write(header_writer.get_bytes())
        f.write(struct.pack('<I', len(header_bytes)))
        f.write(struct.pack('<I', packed_size))
        f.write(struct.pack('<I', len(encoded)))
        f.write(encoded)
        f.write(move_bytes)

    original_size = os.path.getsize(input_path)
    compressed_size = os.path.getsize(output_path)
    ratio = original_size / max(compressed_size, 1)
    print(f'Compressed: {input_path} -> {output_path}')
    print(f'  Games: {len(games)}, Original: {original_size/1024:.1f} KB, '
          f'Compressed: {compressed_size/1024:.1f} KB, Ratio: {ratio:.2f}x')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        print(f'Usage: {sys.argv[0]} <input.pgn> <output.cdi>')
        sys.exit(1)
    compress(sys.argv[1], sys.argv[2])
