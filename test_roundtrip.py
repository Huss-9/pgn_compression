#!/usr/bin/env python3
import sys
import os
import glob
from bitstream import BitWriter, BitReader
from pgparse import parse_pgn, format_pgn
from metadata import MetadataCodec
from moves import MoveCodec, ArithmeticCoder
from deflate import DeflateCodec, CanonicalHuffman


def compress_pgn(input_path, output_path):
    games = parse_pgn(input_path)
    meta = MetadataCodec()
    meta.build_dictionaries(games)
    mc = MoveCodec()
    mc.build_model(games)

    move_ids_list = []
    for g in games:
        move_ids = [mc.move_to_id.get(m, 0) for m in g['_moves']]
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

    return len(games)


def decompress_pgn(input_path, output_path):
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

    return len(games)


def verify(orig_path, decomp_path):
    orig = parse_pgn(orig_path)
    result = parse_pgn(decomp_path)

    errors = []
    for i in range(len(orig)):
        if orig[i]['_moves'] != result[i]['_moves']:
            errors.append(f'Game {i}: moves mismatch')
            break
        for k in ['White', 'Black', 'Result']:
            if orig[i].get(k) != result[i].get(k):
                errors.append(f'Game {i} {k}: {orig[i].get(k)} vs {result[i].get(k)}')
                break
        if errors:
            break

    return len(errors) == 0, errors


if __name__ == '__main__':
    import struct

    pgn_files = sorted(glob.glob('*.pgn'))
    if not pgn_files:
        print('No .pgn files found in current directory')
        sys.exit(1)

    tmpdir = 'tmp'
    os.makedirs(tmpdir, exist_ok=True)

    exe_files = ['bitstream.py', 'pgparse.py', 'metadata.py', 'moves.py',
                  'deflate.py', 'compress.py', 'decompress.py']
    exe_size = sum(os.path.getsize(f) for f in exe_files if os.path.exists(f))
    penalty = max(0, exe_size - 250 * 1024)

    print(f'{"File":<25s} {"Games":>6s} {"Original":>10s} {"Compressed":>10s} {"Ratio":>6s} {"Status"}')
    print('-' * 73)

    total_orig = 0
    total_comp = 0
    total_games = 0
    all_pass = True
    per_file_penalty = penalty / len(pgn_files) if pgn_files else 0

    for pgn in pgn_files:
        cdi = os.path.join(tmpdir, pgn.replace('.pgn', '.cdi'))
        out = os.path.join(tmpdir, pgn.replace('.pgn', '_out.pgn'))

        games = compress_pgn(pgn, cdi)
        decompress_pgn(cdi, out)
        ok, errors = verify(pgn, out)

        orig_size = os.path.getsize(pgn)
        comp_size = os.path.getsize(cdi)
        ratio = orig_size / (comp_size + per_file_penalty) if (comp_size + per_file_penalty) > 0 else 0

        total_orig += orig_size
        total_comp += comp_size
        total_games += games

        status = 'PASS' if ok else 'FAIL'
        if not ok:
            all_pass = False

        print(f'{pgn:<25s} {games:>6d} {orig_size/1024:>8.1f}K {comp_size/1024:>8.1f}K {ratio:>5.1f}x  {status}')

        if errors:
            for e in errors:
                print(f'    {e}')

    overall_ratio = total_orig / (total_comp + penalty) if (total_comp + penalty) > 0 else 0
    print('-' * 73)
    print(f'{"TOTAL":<25s} {total_games:>6d} {total_orig/1024:>8.1f}K {total_comp/1024:>8.1f}K {overall_ratio:>5.1f}x  '
          f'{"ALL PASS" if all_pass else "FAILURES"}')
    print(f'\nExecutable: {exe_size/1024:.1f} KB | Threshold: 250.0 KB | Penalty: {penalty/1024:.1f} KB')
