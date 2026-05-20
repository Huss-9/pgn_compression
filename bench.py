#!/usr/bin/env python3
"""Benchmark compress/decompress: bits/move, ratio, throughput."""
import argparse
import glob
import json
import os
import subprocess
import sys
import time

from compress import compress
from decompress import decompress


def _git_sha():
    try:
        return subprocess.check_output(
            ['git', 'rev-parse', '--short', 'HEAD'],
            stderr=subprocess.DEVNULL,
        ).decode().strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return 'nogit'


def _move_bytes_from_cdi(path):
    with open(path, 'rb') as f:
        magic = f.read(4)
        if magic != b'CDI\n':
            raise ValueError(f'Bad magic in {path}')
        flags = f.read(1)
        remaining = f.read()
    from bitstream import BitReader
    import struct
    from deflate import CanonicalHuffman

    rdr = BitReader(remaining)
    CanonicalHuffman.read_tree(rdr)
    rdr.flush_to_byte()
    offset = rdr.byte_pos
    encoded_size = struct.unpack('<I', remaining[offset + 8:offset + 12])[0]
    enc_start = offset + 12
    return len(remaining) - enc_start - encoded_size, flags[0]


def bench_file(pgn_path, tmp_dir):
    name = os.path.basename(pgn_path)
    cdi_path = os.path.join(tmp_dir, name.replace('.pgn', '.cdi'))
    out_path = os.path.join(tmp_dir, name.replace('.pgn', '_out.pgn'))

    from pgparse import parse_pgn
    games = parse_pgn(pgn_path)
    moves = sum(len(g['_moves']) for g in games)

    t0 = time.perf_counter()
    compress(pgn_path, cdi_path)
    t1 = time.perf_counter()
    decompress(cdi_path, out_path)
    t2 = time.perf_counter()

    original_bytes = os.path.getsize(pgn_path)
    compressed_bytes = os.path.getsize(cdi_path)
    move_bytes, _flags = _move_bytes_from_cdi(cdi_path)
    compress_seconds = t1 - t0
    decompress_seconds = t2 - t1

    return {
        'name': name,
        'games': len(games),
        'moves': moves,
        'original_bytes': original_bytes,
        'compressed_bytes': compressed_bytes,
        'move_bytes': move_bytes,
        'compress_seconds': compress_seconds,
        'decompress_seconds': decompress_seconds,
        'ratio': original_bytes / compressed_bytes if compressed_bytes else 0,
        'bits_per_move': move_bytes * 8 / moves if moves else 0,
        'compress_kbps': (original_bytes / 1024) / compress_seconds if compress_seconds else 0,
        'decompress_kbps': (original_bytes / 1024) / decompress_seconds if decompress_seconds else 0,
    }


def aggregate(rows):
    total = {
        'games': sum(r['games'] for r in rows),
        'moves': sum(r['moves'] for r in rows),
        'original_bytes': sum(r['original_bytes'] for r in rows),
        'compressed_bytes': sum(r['compressed_bytes'] for r in rows),
        'move_bytes': sum(r['move_bytes'] for r in rows),
        'compress_seconds': sum(r['compress_seconds'] for r in rows),
        'decompress_seconds': sum(r['decompress_seconds'] for r in rows),
    }
    total['ratio'] = (
        total['original_bytes'] / total['compressed_bytes']
        if total['compressed_bytes'] else 0
    )
    total['bits_per_move'] = (
        total['move_bytes'] * 8 / total['moves'] if total['moves'] else 0
    )
    total['compress_kbps'] = (
        (total['original_bytes'] / 1024) / total['compress_seconds']
        if total['compress_seconds'] else 0
    )
    total['decompress_kbps'] = (
        (total['original_bytes'] / 1024) / total['decompress_seconds']
        if total['decompress_seconds'] else 0
    )
    return total


def print_table(rows, total):
    hdr = (
        f'{"File":<22} {"Games":>6} {"Moves":>8} {"Orig":>8} {"Comp":>8} '
        f'{"b/mv":>6} {"CmpK/s":>7} {"DcmpK/s":>8} {"Ratio":>6}'
    )
    print(hdr)
    print('-' * len(hdr))
    for r in rows:
        print(
            f'{r["name"]:<22} {r["games"]:>6} {r["moves"]:>8} '
            f'{r["original_bytes"]/1024:>6.1f}K {r["compressed_bytes"]/1024:>6.1f}K '
            f'{r["bits_per_move"]:>5.2f} {r["compress_kbps"]:>6.0f} '
            f'{r["decompress_kbps"]:>7.0f} {r["ratio"]:>5.1f}x'
        )
    print('-' * len(hdr))
    print(
        f'{"TOTAL":<22} {total["games"]:>6} {total["moves"]:>8} '
        f'{total["original_bytes"]/1024:>6.1f}K {total["compressed_bytes"]/1024:>6.1f}K '
        f'{total["bits_per_move"]:>5.2f} {total["compress_kbps"]:>6.0f} '
        f'{total["decompress_kbps"]:>7.0f} {total["ratio"]:>5.1f}x'
    )


def find_baseline(results_dir):
    for path in sorted(glob.glob(os.path.join(results_dir, '*-baseline.json'))):
        with open(path) as f:
            return json.load(f)
    baseline_path = os.path.join(results_dir, 'baseline.json')
    if os.path.exists(baseline_path):
        with open(baseline_path) as f:
            return json.load(f)
    return None


def main():
    ap = argparse.ArgumentParser(description='CDI benchmark harness')
    ap.add_argument('--label', default='baseline', help='Result label')
    ap.add_argument('--files', nargs='*', help='PGN files (default: SetPartides*.pgn)')
    ap.add_argument('--speed-strict', action='store_true',
                    help='Exit 1 if speed dropped >5%% vs baseline')
    args = ap.parse_args()

    files = args.files or sorted(glob.glob('SetPartides*.pgn'))
    if not files:
        print('No PGN files found', file=sys.stderr)
        sys.exit(1)

    tmp_dir = os.path.join('tmp', 'bench')
    os.makedirs(tmp_dir, exist_ok=True)
    os.makedirs('bench_results', exist_ok=True)

    rows = [bench_file(p, tmp_dir) for p in files]
    total = aggregate(rows)
    print_table(rows, total)

    sha = _git_sha()
    out_path = os.path.join('bench_results', f'{sha}-{args.label}.json')
    payload = {
        'label': args.label,
        'git_sha': sha,
        'files': rows,
        'aggregate': total,
    }
    with open(out_path, 'w') as f:
        json.dump(payload, f, indent=2)
    print(f'\nWrote {out_path}')

    if args.speed_strict:
        baseline = find_baseline('bench_results')
        if baseline is None:
            print('No baseline JSON for --speed-strict', file=sys.stderr)
            sys.exit(1)
        agg = baseline['aggregate']
        for key in ('compress_kbps', 'decompress_kbps'):
            old = agg[key]
            new = total[key]
            if new < old * 0.95:
                print(f'SPEED REGRESSION: {key} {new:.0f} < 95% of {old:.0f}', file=sys.stderr)
                sys.exit(1)
        print('Speed check: OK')


if __name__ == '__main__':
    main()
