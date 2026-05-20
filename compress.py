#!/usr/bin/env python3
import io
import sys
import struct
from bitstream import BitWriter
from pgparse import parse_pgn
from metadata import MetadataCodec
from moves import MoveCodec, AdaptivePPM, ArithmeticCoder
from deflate import DeflateCodec


def compress(input_path, output_path):
    games = parse_pgn(input_path)

    meta = MetadataCodec()
    meta.build_dictionaries(games)

    mc = MoveCodec()
    mc.build_vocabulary(games)

    move_ids_list = []
    for g in games:
        move_ids = [mc.move_to_id.get(m, 0) for m in g['_moves']]
        move_ids_list.append(move_ids)

    meta_writer = BitWriter()
    meta_writer.write_bits(len(games), 32)
    for g in games:
        meta.encode_game(g, meta_writer)
    meta_bytes = meta_writer.get_bytes()

    ac = ArithmeticCoder()
    ac_writer = BitWriter()
    ac.set_writer(ac_writer)
    ppm = AdaptivePPM(mc.alphabet_size)
    eog = mc.eog_id
    prev = None
    for ids in move_ids_list:
        for mid in ids:
            ppm.encode(prev, mid, ac)
            prev = mid
        ppm.encode(prev, eog, ac)
        prev = eog
    ac.flush()
    ac_bytes = ac_writer.get_bytes()

    # Only the *compressible* part of the stream goes through LZSS+Huffman:
    # dictionaries, move vocabulary, and per-game metadata bits.  The AC byte
    # stream is already at the entropy floor (proposal §7.3) — running LZSS
    # over it just adds a flag bit per byte plus Huffman framing, so we
    # concatenate it raw at the end of the file instead.
    header_buf = io.BytesIO()
    meta.write_dicts(header_buf)
    mc.write_table(header_buf)
    header_buf.write(meta_bytes)
    header_bytes = header_buf.getvalue()

    deflate = DeflateCodec()
    encoded, huff_tree, packed_size = deflate.compress(header_bytes)

    with open(output_path, 'wb') as f:
        f.write(b'CDI\n')
        header_writer = BitWriter()
        huff_tree.write_tree(header_writer)
        f.write(header_writer.get_bytes())
        f.write(struct.pack('<I', len(header_bytes)))
        f.write(struct.pack('<I', packed_size))
        f.write(struct.pack('<I', len(encoded)))
        f.write(encoded)
        f.write(ac_bytes)

    import os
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
