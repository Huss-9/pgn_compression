#!/usr/bin/env python3
"""Hill-climb PSQT to minimize Huffman-coded move bits (file-symmetric).

Expect many hours for 50k iterations on ~120k moves; use --iterations for shorter runs.
"""
import argparse
import json
import random
import sys
import time
from operator import itemgetter

from pgparse import parse_pgn
from bitstream import BitWriter
from chess_board import Board, parse_san_criteria, huffman_encode, lsb, RANKS
import chess_board

_SORT_KEY = itemgetter(0)
PAWN_I = 0


def total_bits(games):
    board = Board()
    legals = []
    bw = BitWriter()
    for g in games:
        board.reset()
        for mv in g['_moves']:
            role, from_mask, to_sq, promotion = parse_san_criteria(mv)
            if to_sq is None:
                to_sq = lsb(board.rooks & RANKS[0 if board.turn else 7])
            elif to_sq == -1:
                to_sq = (board.rooks & RANKS[0 if board.turn else 7]).bit_length() - 1
            board.legal_moves(legals)
            legals.sort(key=_SORT_KEY, reverse=True)
            for i, legal in enumerate(legals):
                _, _, lrole, lfrom, _, lto, lpromo = legal
                if (lrole == role and lto == to_sq and lpromo == promotion
                        and (from_mask >> lfrom) & 1):
                    huffman_encode(i, bw)
                    board.play(legal)
                    break
    return len(bw.get_bytes()) * 8


def hill_climb(games, iterations, save_every=1000, checkpoint_path=None):
    best = total_bits(games)
    psqt = chess_board.PSQT
    accepted = 0
    t0 = time.perf_counter()
    for it in range(iterations):
        piece = random.randrange(6)
        sq = random.randrange(32)
        rank = sq >> 2
        file_left = sq & 3
        if piece == PAWN_I and (rank == 0 or rank == 7):
            continue
        idx_left = rank * 8 + file_left
        idx_right = rank * 8 + (7 - file_left)
        delta = random.randint(-15, 15)
        if delta == 0:
            continue
        old_left = psqt[piece][idx_left]
        old_right = psqt[piece][idx_right]
        psqt[piece][idx_left] = old_left + delta
        psqt[piece][idx_right] = old_right + delta
        score = total_bits(games)
        if score < best:
            best = score
            accepted += 1
        else:
            psqt[piece][idx_left] = old_left
            psqt[piece][idx_right] = old_right
        if checkpoint_path and (it + 1) % save_every == 0:
            with open(checkpoint_path, 'w') as f:
                json.dump(psqt, f)
            elapsed = time.perf_counter() - t0
            print(
                f'iter {it+1}/{iterations} best={best} accepted={accepted} '
                f'elapsed={elapsed:.0f}s',
                file=sys.stderr,
            )
    return psqt, best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pgn_file')
    ap.add_argument('--iterations', type=int, default=50000)
    ap.add_argument('--out', default='psqt_tuned.json')
    ap.add_argument('--save-every', type=int, default=1000)
    args = ap.parse_args()

    games = parse_pgn(args.pgn_file)
    print(f'Training on {len(games)} games, {args.iterations} iterations', file=sys.stderr)
    psqt, best = hill_climb(
        games, args.iterations, args.save_every, args.out + '.checkpoint'
    )
    with open(args.out, 'w') as f:
        json.dump(psqt, f)
    print(f'Wrote {args.out} (best bits={best})', file=sys.stderr)


if __name__ == '__main__':
    main()
