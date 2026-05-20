#!/usr/bin/env python3
import io
import sys
import os
import glob
import struct
import time
from bitstream import BitWriter, BitReader
from pgparse import parse_pgn, format_pgn
from metadata import MetadataCodec
from moves import MoveEncoder, USE_ARITH, CDI_FLAG_ARITH
from chess_board import Board
from deflate import DeflateCodec, CanonicalHuffman


def compress_pgn(input_path, output_path):
    games = parse_pgn(input_path)
    meta = MetadataCodec()
    meta.build_dictionaries(games)

    total_moves = sum(len(g['_moves']) for g in games)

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

    return len(games), total_moves, len(move_bytes)


def decompress_pgn(input_path, output_path):
    with open(input_path, 'rb') as f:
        magic = f.read(4)
        assert magic == b'CDI\n', f'Bad magic: {magic}'
        flags = f.read(1)[0]
        if bool(flags & CDI_FLAG_ARITH) != USE_ARITH:
            raise ValueError(
                f'CDI flags=0x{flags:02x} but USE_ARITH={USE_ARITH}'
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

    from moves import reset_arith_decoder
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

    return len(games)


from chess_board import Board, parse_san


def _strip_move(s):
    return s.rstrip('?!+#')


def verify(orig_path, decomp_path):
    orig = parse_pgn(orig_path)
    result = parse_pgn(decomp_path)

    errors = []
    for i in range(len(orig)):
        if len(orig[i]['_moves']) != len(result[i]['_moves']):
            errors.append(f'Game {i}: move count mismatch {len(orig[i]["_moves"])} vs {len(result[i]["_moves"])}')
            break

        # Fast string comparison after stripping annotations
        fast_match = True
        for j in range(len(orig[i]['_moves'])):
            if _strip_move(orig[i]['_moves'][j]) != _strip_move(result[i]['_moves'][j]):
                fast_match = False
                break

        if fast_match:
            for k in ['White', 'Black', 'Result']:
                if orig[i].get(k) != result[i].get(k):
                    errors.append(f'Game {i} {k}: {orig[i].get(k)} vs {result[i].get(k)}')
                    break
            if errors:
                break
            continue

        # Slow semantic check for this game only
        b1 = Board()
        b2 = Board()
        for j in range(len(orig[i]['_moves'])):
            m1 = parse_san(b1, orig[i]['_moves'][j])
            m2 = parse_san(b2, result[i]['_moves'][j])
            if m1 != m2:
                errors.append(f'Game {i} move {j}: {orig[i]["_moves"][j]} vs {result[i]["_moves"][j]}')
                break
            b1.play(m1)
            b2.play(m2)
        if errors:
            break
        for k in ['White', 'Black', 'Result']:
            if orig[i].get(k) != result[i].get(k):
                errors.append(f'Game {i} {k}: {orig[i].get(k)} vs {result[i].get(k)}')
                break
        if errors:
            break

    return len(errors) == 0, errors


if __name__ == '__main__':
    pgn_files = sorted(glob.glob('*.pgn'))
    if not pgn_files:
        print('No .pgn files found in current directory')
        sys.exit(1)

    tmpdir = 'tmp'
    os.makedirs(tmpdir, exist_ok=True)

    exe_files = glob.glob('*.py')
    exe_size = sum(os.path.getsize(f) for f in exe_files if os.path.exists(f))
    penalty = max(0, exe_size - 250 * 1024)

    print(f'{"File":<25s} {"Games":>6s} {"Moves":>8s} {"Orig":>8s} {"Comp":>8s} '
          f'{"b/mv":>6s} {"CmpSpd":>8s} {"DcmpSpd":>8s} {"Ratio":>5s} {"Status"}')
    print('-' * 95)

    total_orig = 0
    total_comp = 0
    total_games = 0
    total_moves = 0
    total_move_bytes = 0
    all_pass = True
    per_file_penalty = penalty / len(pgn_files) if pgn_files else 0

    for pgn in pgn_files:
        cdi = os.path.join(tmpdir, pgn.replace('.pgn', '.cdi'))
        out = os.path.join(tmpdir, pgn.replace('.pgn', '_out.pgn'))

        t0 = time.perf_counter()
        games, moves, move_bytes = compress_pgn(pgn, cdi)
        t1 = time.perf_counter()
        decompress_pgn(cdi, out)
        t2 = time.perf_counter()
        ok, errors = verify(pgn, out)

        orig_size = os.path.getsize(pgn)
        comp_size = os.path.getsize(cdi)
        ratio = orig_size / (comp_size + per_file_penalty) if (comp_size + per_file_penalty) > 0 else 0

        total_orig += orig_size
        total_comp += comp_size
        total_games += games
        total_moves += moves
        total_move_bytes += move_bytes

        comp_speed = orig_size / ((t1 - t0) * 1024) if (t1 - t0) > 0 else 0
        dcmp_speed = orig_size / ((t2 - t1) * 1024) if (t2 - t1) > 0 else 0
        bits_per_move = move_bytes * 8 / moves if moves > 0 else 0

        status = 'PASS' if ok else 'FAIL'
        if not ok:
            all_pass = False

        print(f'{pgn:<25s} {games:>6d} {moves:>8d} {orig_size/1024:>6.1f}K {comp_size/1024:>6.1f}K '
              f'{bits_per_move:>5.1f} {comp_speed:>6.0f}K/s {dcmp_speed:>6.0f}K/s {ratio:>4.1f}x  {status}')

        if errors:
            for e in errors[:3]:
                print(f'    {e}')

    overall_ratio = total_orig / (total_comp + penalty) if (total_comp + penalty) > 0 else 0
    overall_bits = total_move_bytes * 8 / total_moves if total_moves > 0 else 0
    print('-' * 95)
    print(f'{"TOTAL":<25s} {total_games:>6d} {total_moves:>8d} {total_orig/1024:>6.1f}K {total_comp/1024:>6.1f}K '
          f'{overall_bits:>5.1f} {"-":>7s} {"-":>7s} {overall_ratio:>4.1f}x  '
          f'{"ALL PASS" if all_pass else "FAILURES"}')
    print(f'\nExecutable: {exe_size/1024:.1f} KB | Threshold: 250.0 KB | Penalty: {penalty/1024:.1f} KB')
