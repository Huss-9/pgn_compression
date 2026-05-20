from operator import itemgetter
from bitstream import BitWriter, BitReader
from chess_board import (
    Board, parse_san_criteria, san, huffman_encode, huffman_decode, lsb, RANKS
)

_SORT_KEY = itemgetter(0)


class MoveEncoder:
    @staticmethod
    def encode_games(games, writer):
        board = Board()
        legals = []
        for g in games:
            board.reset()
            for mv in g['_moves']:
                criteria = parse_san_criteria(mv)
                if criteria is None:
                    raise ValueError(f'Invalid move: {mv}')
                role, from_mask, to_sq, promotion = criteria

                # Special handling for castling
                if to_sq is None:  # O-O-O
                    to_sq = lsb(board.rooks & RANKS[0 if board.turn else 7])
                elif to_sq == -1:  # O-O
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

                huffman_encode(found, writer)
                board.play(move)

    @staticmethod
    def decode_game(board, move_count, reader):
        legals = []
        moves = []
        # Deferred check annotation: when we generate legal moves for
        # move i, we can annotate move i-1's check/checkmate status
        # using the same legal_moves call, avoiding a second call.
        for i in range(move_count):
            in_check = board.legal_moves(legals)
            legals.sort(key=_SORT_KEY, reverse=True)

            # Annotate previous move's check/checkmate
            if moves and in_check:
                moves[-1] += '#' if not legals else '+'

            idx = huffman_decode(reader)
            move = legals[idx]
            moves.append(san(move, legals))
            board.play(move)

        # Annotate last move if needed
        if moves:
            in_check = board.legal_moves(legals)
            if in_check:
                moves[-1] += '#' if not legals else '+'
        return moves
