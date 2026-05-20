from bitstream import BitWriter, BitReader
from chess_board import (
    Board, parse_san_criteria, san, huffman_encode, huffman_decode, lsb, RANKS
)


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
                legals.sort(key=lambda m: m[0], reverse=True)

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
        for i in range(move_count):
            idx = huffman_decode(reader)
            board.legal_moves(legals)
            legals.sort(key=lambda m: m[0], reverse=True)
            move = legals[idx]
            moves.append(san(move, legals))
            board.play(move)
            # Check/checkmate annotation for the move just played
            board.legal_moves(legals)
            if board.is_check():
                moves[-1] += '#' if not legals else '+'
        return moves
