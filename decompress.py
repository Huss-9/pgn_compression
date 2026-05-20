#!/usr/bin/env python3
import io
import sys
import struct
from bitstream import BitReader
from metadata import MetadataCodec
from moves import MoveEncoder, USE_ARITH, CDI_FLAG_ARITH, reset_arith_decoder
from deflate import DeflateCodec, CanonicalHuffman
from pgparse import format_pgn
from chess_board import Board


def decompress(input_path, output_path):
    with open(input_path, 'rb') as f:
        magic = f.read(4)
        assert magic == b'CDI\n', f'Bad magic: {magic}'
        flags = f.read(1)[0]
        if bool(flags & CDI_FLAG_ARITH) != USE_ARITH:
            raise ValueError(
                f'CDI flags=0x{flags:02x} but USE_ARITH={USE_ARITH} '
                f'(set USE_ARITH env to match file)'
            )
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
        move_bytes = remaining[enc_start + encoded_size:]

    deflate = DeflateCodec()
    header_bytes = deflate.decompress(encoded, huff_tree, header_orig_size, packed_size)

    header_buf = io.BytesIO(header_bytes)
    meta = MetadataCodec.read_dicts(header_buf)
    tail_offset = header_buf.tell()

    reader = BitReader(header_bytes)
    reader.byte_pos = tail_offset
    num_games = reader.read_bits(32)
    games = []
    for _ in range(num_games):
        g = meta.decode_game(reader)
        games.append(g)

    move_reader = BitReader(move_bytes)
    reset_arith_decoder()
    board = Board()
    for g in games:
        board.reset()
        move_count = g['_move_count']
        g['_moves'] = MoveEncoder.decode_game(board, move_count, move_reader)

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
