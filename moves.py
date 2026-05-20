import os
from operator import itemgetter
from bitstream import BitWriter, BitReader
from chess_board import (
    Board, parse_san_criteria, san, huffman_encode, huffman_decode, lsb, RANKS
)

USE_ARITH = bool(int(os.environ.get('USE_ARITH', '1')))
CDI_FLAG_ARITH = 0x01

_SORT_KEY = itemgetter(0)
_CUMFREQ = None
_arith_decoder = None


def _get_cumfreq():
    global _CUMFREQ
    if _CUMFREQ is None:
        from arith import load_cumfreq
        _CUMFREQ = load_cumfreq()
    return _CUMFREQ


def reset_arith_decoder():
    global _arith_decoder
    _arith_decoder = None


class MoveEncoder:
    @staticmethod
    def encode_games(games, writer):
        board = Board()
        legals = []
        coder = None
        if USE_ARITH:
            from arith import ArithEncoder
            coder = ArithEncoder(writer, _get_cumfreq())
        for g in games:
            board.reset()
            for mv in g['_moves']:
                criteria = parse_san_criteria(mv)
                if criteria is None:
                    raise ValueError(f'Invalid move: {mv}')
                role, from_mask, to_sq, promotion = criteria

                if to_sq is None:
                    to_sq = lsb(board.rooks & RANKS[0 if board.turn else 7])
                elif to_sq == -1:
                    to_sq = (board.rooks & RANKS[0 if board.turn else 7]).bit_length() - 1

                board.legal_moves(legals)
                legals.sort(key=_SORT_KEY, reverse=True)

                found = None
                for i, legal in enumerate(legals):
                    lscore, ltype, lrole, lfrom, lcap, lto, lpromo = legal
                    if lrole == role and lto == to_sq and lpromo == promotion and (from_mask >> lfrom) & 1:
                        found = i
                        move = legal
                        break
                if found is None:
                    raise ValueError(f'Move {mv} not found in legal moves')

                if USE_ARITH:
                    coder.encode(found)
                else:
                    huffman_encode(found, writer)
                board.play(move)
        if USE_ARITH:
            coder.finish()

    @staticmethod
    def decode_game(board, move_count, reader):
        global _arith_decoder
        legals = []
        moves = []
        decoder = None
        if USE_ARITH:
            if _arith_decoder is None:
                from arith import ArithDecoder
                _arith_decoder = ArithDecoder(reader, _get_cumfreq())
            decoder = _arith_decoder

        for i in range(move_count):
            in_check = board.legal_moves(legals)
            legals.sort(key=_SORT_KEY, reverse=True)

            if moves and in_check:
                moves[-1] += '#' if not legals else '+'

            if USE_ARITH:
                idx = decoder.decode()
            else:
                idx = huffman_decode(reader)
            move = legals[idx]
            moves.append(san(move, legals))
            board.play(move)

        if moves:
            in_check = board.legal_moves(legals)
            if in_check:
                moves[-1] += '#' if not legals else '+'
        return moves
