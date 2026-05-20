#!/usr/bin/env python3
import io
import sys
import struct
from bitstream import BitReader
from metadata import MetadataCodec
from moves import MoveCodec, AdaptivePPM, ArithmeticCoder
from deflate import DeflateCodec, CanonicalHuffman
from pgparse import format_pgn


def decompress(input_path, output_path):
    with open(input_path, 'rb') as f:
        magic = f.read(4)
        assert magic == b'CDI\n', f'Bad magic: {magic}'

        remaining = f.read()
        rdr = BitReader(remaining)
        huff_tree = CanonicalHuffman.read_tree(rdr)
        rdr.flush_to_byte()
        offset = rdr.byte_pos
        header_orig_size = struct.unpack('<I', remaining[offset:offset + 4])[0]
        packed_size = struct.unpack('<I', remaining[offset + 4:offset + 8])[0]
        encoded_size = struct.unpack('<I', remaining[offset + 8:offset + 12])[0]
        enc_start = offset + 12
        encoded = remaining[enc_start:enc_start + encoded_size]
        ac_bytes = remaining[enc_start + encoded_size:]

    deflate = DeflateCodec()
    header_bytes = deflate.decompress(encoded, huff_tree, header_orig_size, packed_size)

    header_buf = io.BytesIO(header_bytes)
    meta = MetadataCodec.read_dicts(header_buf)
    mc = MoveCodec.read_table(header_buf)
    tail_offset = header_buf.tell()

    reader = BitReader(header_bytes)
    reader.byte_pos = tail_offset
    num_games = reader.read_bits(32)

    games = []
    for _ in range(num_games):
        g = meta.decode_game(reader)
        games.append(g)

    ac = ArithmeticCoder()
    ac.set_reader(BitReader(ac_bytes))
    ppm = AdaptivePPM(mc.alphabet_size)
    eog = mc.eog_id
    prev = None
    for g in games:
        move_ids = []
        while True:
            sym = ppm.decode(prev, ac)
            if sym == eog:
                prev = eog
                break
            move_ids.append(sym)
            prev = sym
        g['_moves'] = [mc.id_to_move.get(mid, '') for mid in move_ids]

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
