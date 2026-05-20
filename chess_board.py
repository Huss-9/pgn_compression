import re

# ---------------------------------------------------------------------------
# Square helpers
# ---------------------------------------------------------------------------
A1, C1, D1, F1, G1, H1, A8, H8 = 0, 2, 3, 5, 6, 7, 56, 63


def sq(file, rank):
    return file ^ (rank << 3)


def file_(s):
    return s & 7


def rank_(s):
    return s >> 3


def mirror(s):
    return s ^ 0x38


def combine(a, b):
    return file_(a) ^ (rank_(b) << 3)


def distance(a, b):
    return max(abs(file_(a) - file_(b)), abs(rank_(a) - rank_(b)))


def aligned(a, b, c):
    return (RAYS[a][b] >> c) & 1


# ---------------------------------------------------------------------------
# Bitboard helpers
# ---------------------------------------------------------------------------
ALL = 0xFFFFFFFFFFFFFFFF


def lsb(b):
    return (b & -b).bit_length() - 1


def more_than_one(b):
    return (b & (b - 1)) != 0


def contains(b, sq):
    return (b >> sq) & 1


# ---------------------------------------------------------------------------
# Precomputed ranks / files
# ---------------------------------------------------------------------------
RANKS = [0xff << (i * 8) for i in range(8)]
FILES = [0x0101010101010101 << i for i in range(8)]

# ---------------------------------------------------------------------------
# Sliding attack generation (used only for table init)
# ---------------------------------------------------------------------------
KNIGHT_DELTAS = [17, 15, 10, 6, -17, -15, -10, -6]
BISHOP_DELTAS = [7, -7, 9, -9]
ROOK_DELTAS = [1, -1, 8, -8]
KING_DELTAS = [1, 7, 8, 9, -1, -7, -8, -9]
WHITE_PAWN_DELTAS = [7, 9]
BLACK_PAWN_DELTAS = [-7, -9]


def _sliding_attacks(square, occupied, deltas):
    attacks = 0
    for delta in deltas:
        s = square
        while True:
            s += delta
            if s < 0 or s >= 64 or distance(s, s - delta) > 2:
                break
            attacks |= 1 << s
            if (occupied >> s) & 1:
                break
    return attacks


# ---------------------------------------------------------------------------
# Attack tables for leapers
# ---------------------------------------------------------------------------
KNIGHT_ATTACKS = [0] * 64
KING_ATTACKS = [0] * 64
WHITE_PAWN_ATTACKS = [0] * 64
BLACK_PAWN_ATTACKS = [0] * 64

for s in range(64):
    KNIGHT_ATTACKS[s] = _sliding_attacks(s, ALL, KNIGHT_DELTAS)
    KING_ATTACKS[s] = _sliding_attacks(s, ALL, KING_DELTAS)
    WHITE_PAWN_ATTACKS[s] = _sliding_attacks(s, ALL, WHITE_PAWN_DELTAS)
    BLACK_PAWN_ATTACKS[s] = _sliding_attacks(s, ALL, BLACK_PAWN_DELTAS)

PAWN_ATK = [BLACK_PAWN_ATTACKS, WHITE_PAWN_ATTACKS]


def pawn_attacks(white, square):
    return PAWN_ATK[white][square]


# ---------------------------------------------------------------------------
# Magic bitboards
# ---------------------------------------------------------------------------
class Magic:
    __slots__ = ('mask', 'factor', 'offset')

    def __init__(self, mask, factor, offset):
        self.mask = mask
        self.factor = factor
        self.offset = offset


ROOK_MAGICS = [
    Magic(0x000101010101017e, 0x00280077ffebfffe, 26304),
    Magic(0x000202020202027c, 0x2004010201097fff, 35520),
    Magic(0x000404040404047a, 0x0010020010053fff, 38592),
    Magic(0x0008080808080876, 0x0040040008004002, 8026),
    Magic(0x001010101010106e, 0x7fd00441ffffd003, 22196),
    Magic(0x002020202020205e, 0x4020008887dffffe, 80870),
    Magic(0x004040404040403e, 0x004000888847ffff, 76747),
    Magic(0x008080808080807e, 0x006800fbff75fffd, 30400),
    Magic(0x0001010101017e00, 0x000028010113ffff, 11115),
    Magic(0x0002020202027c00, 0x0020040201fcffff, 18205),
    Magic(0x0004040404047a00, 0x007fe80042ffffe8, 53577),
    Magic(0x0008080808087600, 0x00001800217fffe8, 62724),
    Magic(0x0010101010106e00, 0x00001800073fffe8, 34282),
    Magic(0x0020202020205e00, 0x00001800e05fffe8, 29196),
    Magic(0x0040404040403e00, 0x00001800602fffe8, 23806),
    Magic(0x0080808080807e00, 0x000030002fffffa0, 49481),
    Magic(0x00010101017e0100, 0x00300018010bffff, 2410),
    Magic(0x00020202027c0200, 0x0003000c0085fffb, 36498),
    Magic(0x00040404047a0400, 0x0004000802010008, 24478),
    Magic(0x0008080808760800, 0x0004002020020004, 10074),
    Magic(0x00101010106e1000, 0x0001002002002001, 79315),
    Magic(0x00202020205e2000, 0x0001001000801040, 51779),
    Magic(0x00404040403e4000, 0x0000004040008001, 13586),
    Magic(0x00808080807e8000, 0x0000006800cdfff4, 19323),
    Magic(0x000101017e010100, 0x0040200010080010, 70612),
    Magic(0x000202027c020200, 0x0000080010040010, 83652),
    Magic(0x000404047a040400, 0x0004010008020008, 63110),
    Magic(0x0008080876080800, 0x0000040020200200, 34496),
    Magic(0x001010106e101000, 0x0002008010100100, 84966),
    Magic(0x002020205e202000, 0x0000008020010020, 54341),
    Magic(0x004040403e404000, 0x0000008020200040, 60421),
    Magic(0x008080807e808000, 0x0000820020004020, 86402),
    Magic(0x0001017e01010100, 0x00fffd1800300030, 50245),
    Magic(0x0002027c02020200, 0x007fff7fbfd40020, 76622),
    Magic(0x0004047a04040400, 0x003fffbd00180018, 84676),
    Magic(0x0008087608080800, 0x001fffde80180018, 78757),
    Magic(0x0010106e10101000, 0x000fffe0bfe80018, 37346),
    Magic(0x0020205e20202000, 0x0001000080202001, 370),
    Magic(0x0040403e40404000, 0x0003fffbff980180, 42182),
    Magic(0x0080807e80808000, 0x0001fffdff9000e0, 45385),
    Magic(0x00017e0101010100, 0x00fffefeebffd800, 61659),
    Magic(0x00027c0202020200, 0x007ffff7ffc01400, 12790),
    Magic(0x00047a0404040400, 0x003fffbfe4ffe800, 16762),
    Magic(0x0008760808080800, 0x001ffff01fc03000, 0),
    Magic(0x00106e1010101000, 0x000fffe7f8bfe800, 38380),
    Magic(0x00205e2020202000, 0x0007ffdfdf3ff808, 11098),
    Magic(0x00403e4040404000, 0x0003fff85fffa804, 21803),
    Magic(0x00807e8080808000, 0x0001fffd75ffa802, 39189),
    Magic(0x007e010101010100, 0x00ffffd7ffebffd8, 58628),
    Magic(0x007c020202020200, 0x007fff75ff7fbfd8, 44116),
    Magic(0x007a040404040400, 0x003fff863fbf7fd8, 78357),
    Magic(0x0076080808080800, 0x001fffbfdfd7ffd8, 44481),
    Magic(0x006e101010101000, 0x000ffff810280028, 64134),
    Magic(0x005e202020202000, 0x0007ffd7f7feffd8, 41759),
    Magic(0x003e404040404000, 0x0003fffc0c480048, 1394),
    Magic(0x007e808080808000, 0x0001ffffafd7ffd8, 40910),
    Magic(0x7e01010101010100, 0x00ffffe4ffdfa3ba, 66516),
    Magic(0x7c02020202020200, 0x007fffef7ff3d3da, 3897),
    Magic(0x7a04040404040400, 0x003fffbfdfeff7fa, 3930),
    Magic(0x7608080808080800, 0x001fffeff7fbfc22, 72934),
    Magic(0x6e10101010101000, 0x0000020408001001, 72662),
    Magic(0x5e20202020202000, 0x0007fffeffff77fd, 56325),
    Magic(0x3e40404040404000, 0x0003ffffbf7dfeec, 66501),
    Magic(0x7e80808080808000, 0x0001ffff9dffa333, 14826),
]

BISHOP_MAGICS = [
    Magic(0x0040201008040200, 0x007fbfbfbfbfbfff, 5378),
    Magic(0x0000402010080400, 0x0000a060401007fc, 4093),
    Magic(0x0000004020100a00, 0x0001004008020000, 4314),
    Magic(0x0000000040221400, 0x0000806004000000, 6587),
    Magic(0x0000000002442800, 0x0000100400000000, 6491),
    Magic(0x0000000204085000, 0x000021c100b20000, 6330),
    Magic(0x0000020408102000, 0x0000040041008000, 5609),
    Magic(0x0002040810204000, 0x00000fb0203fff80, 22236),
    Magic(0x0020100804020000, 0x0000040100401004, 6106),
    Magic(0x0040201008040000, 0x0000020080200802, 5625),
    Magic(0x00004020100a0000, 0x0000004010202000, 16785),
    Magic(0x0000004022140000, 0x0000008060040000, 16817),
    Magic(0x0000000244280000, 0x0000004402000000, 6842),
    Magic(0x0000020408500000, 0x0000000801008000, 7003),
    Magic(0x0002040810200000, 0x000007efe0bfff80, 4197),
    Magic(0x0004081020400000, 0x0000000820820020, 7356),
    Magic(0x0010080402000200, 0x0000400080808080, 4602),
    Magic(0x0020100804000400, 0x00021f0100400808, 4538),
    Magic(0x004020100a000a00, 0x00018000c06f3fff, 29531),
    Magic(0x0000402214001400, 0x0000258200801000, 45393),
    Magic(0x0000024428002800, 0x0000240080840000, 12420),
    Magic(0x0002040850005000, 0x000018000c03fff8, 15763),
    Magic(0x0004081020002000, 0x00000a5840208020, 5050),
    Magic(0x0008102040004000, 0x0000020008208020, 4346),
    Magic(0x0008040200020400, 0x0000804000810100, 6074),
    Magic(0x0010080400040800, 0x0001011900802008, 7866),
    Magic(0x0020100a000a1000, 0x0000804000810100, 32139),
    Magic(0x0040221400142200, 0x000100403c0403ff, 57673),
    Magic(0x0002442800284400, 0x00078402a8802000, 55365),
    Magic(0x0004085000500800, 0x0000101000804400, 15818),
    Magic(0x0008102000201000, 0x0000080800104100, 5562),
    Magic(0x0010204000402000, 0x00004004c0082008, 6390),
    Magic(0x0004020002040800, 0x0001010120008020, 7930),
    Magic(0x0008040004081000, 0x000080809a004010, 13329),
    Magic(0x00100a000a102000, 0x0007fefe08810010, 7170),
    Magic(0x0022140014224000, 0x0003ff0f833fc080, 27267),
    Magic(0x0044280028440200, 0x007fe08019003042, 53787),
    Magic(0x0008500050080400, 0x003fffefea003000, 5097),
    Magic(0x0010200020100800, 0x0000101010002080, 6643),
    Magic(0x0020400040201000, 0x0000802005080804, 6138),
    Magic(0x0002000204081000, 0x0000808080a80040, 7418),
    Magic(0x0004000408102000, 0x0000104100200040, 7898),
    Magic(0x000a000a10204000, 0x0003ffdf7f833fc0, 42012),
    Magic(0x0014001422400000, 0x0000008840450020, 57350),
    Magic(0x0028002844020000, 0x00007ffc80180030, 22813),
    Magic(0x0050005008040200, 0x007fffdd80140028, 56693),
    Magic(0x0020002010080400, 0x00020080200a0004, 5818),
    Magic(0x0040004020100800, 0x0000101010100020, 7098),
    Magic(0x0000020408102000, 0x0007ffdfc1805000, 4451),
    Magic(0x0000040810204000, 0x0003ffefe0c02200, 4709),
    Magic(0x00000a1020400000, 0x0000000820806000, 4794),
    Magic(0x0000142240000000, 0x0000000008403000, 13364),
    Magic(0x0000284402000000, 0x0000000100202000, 4570),
    Magic(0x0000500804020000, 0x0000004040802000, 4282),
    Magic(0x0000201008040200, 0x0004010040100400, 14964),
    Magic(0x0000402010080400, 0x00006020601803f4, 4026),
    Magic(0x0002040810204000, 0x0003ffdfdfc28048, 4826),
    Magic(0x0004081020400000, 0x0000000820820020, 7354),
    Magic(0x000a102040000000, 0x0000000008208060, 4848),
    Magic(0x0014224000000000, 0x0000000000808020, 15946),
    Magic(0x0028440200000000, 0x0000000001002020, 14932),
    Magic(0x0050080402000000, 0x0000000401002008, 16588),
    Magic(0x0020100804020000, 0x0000004040404040, 6905),
    Magic(0x0040201008040200, 0x007fff9fdf7ff813, 16076),
]

ATTACKS = [0] * 88772


def _init_magics(square, magic, shift, deltas):
    subset = 0
    while True:
        attack = _sliding_attacks(square, subset, deltas)
        idx = (((magic.factor * (subset & magic.mask)) & 0xFFFFFFFFFFFFFFFF) >> (64 - shift)) + magic.offset
        ATTACKS[idx] = attack
        subset = (subset - magic.mask) & magic.mask
        if subset == 0:
            break


for s in range(64):
    _init_magics(s, ROOK_MAGICS[s], 12, ROOK_DELTAS)
    _init_magics(s, BISHOP_MAGICS[s], 9, BISHOP_DELTAS)


def bishop_attacks(square, occupied):
    m = BISHOP_MAGICS[square]
    return ATTACKS[(((m.factor * (occupied & m.mask)) & 0xFFFFFFFFFFFFFFFF) >> (64 - 9)) + m.offset]


def rook_attacks(square, occupied):
    m = ROOK_MAGICS[square]
    return ATTACKS[(((m.factor * (occupied & m.mask)) & 0xFFFFFFFFFFFFFFFF) >> (64 - 12)) + m.offset]


def queen_attacks(square, occupied):
    return bishop_attacks(square, occupied) ^ rook_attacks(square, occupied)


# ---------------------------------------------------------------------------
# BETWEEN / RAYS
# ---------------------------------------------------------------------------
BETWEEN = [[0] * 64 for _ in range(64)]
RAYS = [[0] * 64 for _ in range(64)]

for a in range(64):
    for b in range(64):
        if (_sliding_attacks(a, 0, ROOK_DELTAS) >> b) & 1:
            BETWEEN[a][b] = _sliding_attacks(a, 1 << b, ROOK_DELTAS) & _sliding_attacks(b, 1 << a, ROOK_DELTAS)
            RAYS[a][b] = (1 << a) | (1 << b) | (_sliding_attacks(a, 0, ROOK_DELTAS) & _sliding_attacks(b, 0, ROOK_DELTAS))
        elif (_sliding_attacks(a, 0, BISHOP_DELTAS) >> b) & 1:
            BETWEEN[a][b] = _sliding_attacks(a, 1 << b, BISHOP_DELTAS) & _sliding_attacks(b, 1 << a, BISHOP_DELTAS)
            RAYS[a][b] = (1 << a) | (1 << b) | (_sliding_attacks(a, 0, BISHOP_DELTAS) & _sliding_attacks(b, 0, BISHOP_DELTAS))


# ---------------------------------------------------------------------------
# Piece-square tables
# ---------------------------------------------------------------------------
PSQT = [
    [0, 0, 0, 0, 0, 0, 0, 0,
     50, 50, 50, 50, 50, 50, 50, 50,
     10, 10, 20, 30, 30, 20, 10, 10,
     5, 5, 10, 25, 25, 10, 5, 5,
     0, 0, 0, 20, 21, 0, 0, 0,
     5, -5, -10, 0, 0, -10, -5, 5,
     5, 10, 10, -31, -31, 10, 10, 5,
     0, 0, 0, 0, 0, 0, 0, 0],
    [-50, -40, -30, -30, -30, -30, -40, -50,
     -40, -20, 0, 0, 0, 0, -20, -40,
     -30, 0, 10, 15, 15, 10, 0, -30,
     -30, 5, 15, 20, 20, 15, 5, -30,
     -30, 0, 15, 20, 20, 15, 0, -30,
     -30, 5, 10, 15, 15, 11, 5, -30,
     -40, -20, 0, 5, 5, 0, -20, -40,
     -50, -40, -30, -30, -30, -30, -40, -50],
    [-20, -10, -10, -10, -10, -10, -10, -20,
     -10, 0, 0, 0, 0, 0, 0, -10,
     -10, 0, 5, 10, 10, 5, 0, -10,
     -10, 5, 5, 10, 10, 5, 5, -10,
     -10, 0, 10, 10, 10, 10, 0, -10,
     -10, 10, 10, 10, 10, 10, 10, -10,
     -10, 5, 0, 0, 0, 0, 5, -10,
     -20, -10, -10, -10, -10, -10, -10, -20],
    [0, 0, 0, 0, 0, 0, 0, 0,
     5, 10, 10, 10, 10, 10, 10, 5,
     -5, 0, 0, 0, 0, 0, 0, -5,
     -5, 0, 0, 0, 0, 0, 0, -5,
     -5, 0, 0, 0, 0, 0, 0, -5,
     -5, 0, 0, 0, 0, 0, 0, -5,
     -5, 0, 0, 0, 0, 0, 0, -5,
     0, 0, 0, 5, 5, 0, 0, 0],
    [-20, -10, -10, -5, -5, -10, -10, -20,
     -10, 0, 0, 0, 0, 0, 0, -10,
     -10, 0, 5, 5, 5, 5, 0, -10,
     -5, 0, 5, 5, 5, 5, 0, -5,
     0, 0, 5, 5, 5, 5, 0, -5,
     -10, 5, 5, 5, 5, 5, 0, -10,
     -10, 0, 5, 0, 0, 0, 0, -10,
     -20, -10, -10, -5, -5, -10, -10, -20],
    [-30, -40, -40, -50, -50, -40, -40, -30,
     -30, -40, -40, -50, -50, -40, -40, -30,
     -30, -40, -40, -50, -50, -40, -40, -30,
     -30, -40, -40, -50, -50, -40, -40, -30,
     -20, -30, -30, -40, -40, -30, -30, -20,
     -10, -20, -20, -20, -20, -20, -20, -10,
     20, 20, 0, 0, 0, 0, 20, 20,
     0, 30, 10, 0, 0, 10, 30, 0],
]

PAWN_I, KNIGHT_I, BISHOP_I, ROOK_I, QUEEN_I, KING_I = range(6)
ROLE_SYMBOLS = ['', 'N', 'B', 'R', 'Q', 'K']
CAPTURE_VAL = (1, 3, 3, 5, 9, 0)  # P, N, B, R, Q, K

# ---------------------------------------------------------------------------
# Move representation
# ---------------------------------------------------------------------------
NORMAL, EN_PASSANT, CASTLING = range(3)


def _cap_score(victim, attacker):
    s = 6 + (CAPTURE_VAL[victim] - CAPTURE_VAL[attacker])
    if s < 1:
        s = 1
    if s > 15:
        s = 15
    return s


def _move_score(board, role, from_sq, capture, to_sq, promotion):
    mv = PSQT[role][mirror(to_sq) if board.turn else to_sq] - \
         PSQT[role][mirror(from_sq) if board.turn else from_sq]
    if role == PAWN_I:
        dp_score = 6
    else:
        defending_pawns = pawn_attacks(board.turn, to_sq) & board.pawns & board._them()
        dp_score = 6 if defending_pawns == 0 else (5 - role)
    cap = _cap_score(board.role_at(to_sq), role) if capture else 0
    promo_score = (promotion << 29) if promotion is not None else 0
    return promo_score + (cap << 25) + (dp_score << 22) + ((512 + mv) << 12) + (to_sq << 6) + from_sq


def _normal(board, role, from_sq, capture, to_sq, promotion=None):
    turn = board.turn
    mv = PSQT[role][(to_sq ^ 0x38) if turn else to_sq] - \
         PSQT[role][(from_sq ^ 0x38) if turn else from_sq]
    if role == PAWN_I:
        dp_score = 6
    else:
        them = board.black if turn else board.white
        dp_score = 6 if (PAWN_ATK[turn][to_sq] & board.pawns & them) == 0 else (5 - role)
    cap = _cap_score(board.role_at(to_sq), role) if capture else 0
    score = ((promotion << 29) if promotion is not None else 0) + \
            (cap << 25) + \
            (dp_score << 22) + \
            ((512 + mv) << 12) + \
            (to_sq << 6) + from_sq
    return (score, NORMAL, role, from_sq, capture, to_sq, promotion)


def _promotion(board, from_sq, capture, to_sq, promotion):
    turn = board.turn
    mv = PSQT[PAWN_I][(to_sq ^ 0x38) if turn else to_sq] - \
         PSQT[PAWN_I][(from_sq ^ 0x38) if turn else from_sq]
    dp_score = 6
    cap = _cap_score(board.role_at(to_sq), PAWN_I) if capture else 0
    score = (promotion << 29) + \
            (cap << 25) + \
            (dp_score << 22) + \
            ((512 + mv) << 12) + \
            (to_sq << 6) + from_sq
    return (score, NORMAL, PAWN_I, from_sq, capture, to_sq, promotion)


def _castle(board, king, rook):
    turn = board.turn
    mv = PSQT[KING_I][(rook ^ 0x38) if turn else rook] - \
         PSQT[KING_I][(king ^ 0x38) if turn else king]
    them = board.black if turn else board.white
    dp_score = 6 if (PAWN_ATK[turn][rook] & board.pawns & them) == 0 else 0
    score = (dp_score << 22) + ((512 + mv) << 12) + (rook << 6) + king
    return (score, CASTLING, KING_I, king, False, rook, None)


def _en_passant(board, capturer, to_sq):
    turn = board.turn
    mv = PSQT[PAWN_I][(to_sq ^ 0x38) if turn else to_sq] - \
         PSQT[PAWN_I][(capturer ^ 0x38) if turn else capturer]
    dp_score = 6
    cap = _cap_score(0, PAWN_I)
    score = (cap << 25) + (dp_score << 22) + ((512 + mv) << 12) + (to_sq << 6) + capturer
    return (score, EN_PASSANT, PAWN_I, capturer, True, to_sq, None)


# ---------------------------------------------------------------------------
# SAN regex
# ---------------------------------------------------------------------------
_SAN_RE = re.compile(
    r'^([NBKRQ])?([a-h])?([1-8])?x?([a-h][1-8])(?:=([NBRQ]))?[\+#]?$'
)


def _char_to_role(c):
    return {'N': KNIGHT_I, 'B': BISHOP_I, 'R': ROOK_I, 'Q': QUEEN_I, 'K': KING_I}[c]


def _role_to_char(role):
    return ROLE_SYMBOLS[role]


# ---------------------------------------------------------------------------
# Board
# ---------------------------------------------------------------------------
class Board:
    __slots__ = ('pawns', 'knights', 'bishops', 'rooks', 'queens', 'kings',
                 'white', 'black', 'occupied', 'turn', 'ep_square', 'castling_rights')

    def __init__(self):
        self.reset()

    def reset(self):
        self.pawns = 0xff00000000ff00
        self.knights = 0x4200000000000042
        self.bishops = 0x2400000000000024
        self.rooks = 0x8100000000000081
        self.queens = 0x800000000000008
        self.kings = 0x1000000000000010
        self.white = 0xffff
        self.black = 0xffff000000000000
        self.occupied = 0xffff00000000ffff
        self.turn = True
        self.ep_square = 0
        self.castling_rights = self.rooks

    def copy(self):
        b = Board.__new__(Board)
        b.pawns = self.pawns
        b.knights = self.knights
        b.bishops = self.bishops
        b.rooks = self.rooks
        b.queens = self.queens
        b.kings = self.kings
        b.white = self.white
        b.black = self.black
        b.occupied = self.occupied
        b.turn = self.turn
        b.ep_square = self.ep_square
        b.castling_rights = self.castling_rights
        return b

    def _is_occupied(self, square):
        return (self.occupied >> square) & 1

    def _discard(self, square):
        if not self._is_occupied(square):
            return
        mask = 1 << square
        if (self.pawns >> square) & 1:
            self.pawns ^= mask
        elif (self.knights >> square) & 1:
            self.knights ^= mask
        elif (self.bishops >> square) & 1:
            self.bishops ^= mask
        elif (self.rooks >> square) & 1:
            self.rooks ^= mask
        elif (self.queens >> square) & 1:
            self.queens ^= mask
        elif (self.kings >> square) & 1:
            self.kings ^= mask

        if (self.white >> square) & 1:
            self.white ^= mask
        else:
            self.black ^= mask
        self.occupied ^= mask

    def _put(self, square, white, role):
        self._discard(square)
        mask = 1 << square
        if role == PAWN_I:
            self.pawns ^= mask
        elif role == KNIGHT_I:
            self.knights ^= mask
        elif role == BISHOP_I:
            self.bishops ^= mask
        elif role == ROOK_I:
            self.rooks ^= mask
        elif role == QUEEN_I:
            self.queens ^= mask
        elif role == KING_I:
            self.kings ^= mask

        if white:
            self.white ^= mask
        else:
            self.black ^= mask
        self.occupied ^= mask

    def role_at(self, square):
        if (self.pawns >> square) & 1:
            return PAWN_I
        if (self.knights >> square) & 1:
            return KNIGHT_I
        if (self.bishops >> square) & 1:
            return BISHOP_I
        if (self.rooks >> square) & 1:
            return ROOK_I
        if (self.queens >> square) & 1:
            return QUEEN_I
        if (self.kings >> square) & 1:
            return KING_I
        return None

    def white_at(self, square):
        return (self.white >> square) & 1

    def _us(self):
        return self.white if self.turn else self.black

    def _them(self):
        return self.black if self.turn else self.white

    def _king(self, white):
        b = self.kings & (self.white if white else self.black)
        return lsb(b)

    def _slider_blockers(self, king):
        snipers = self._them() & (
            (rook_attacks(king, 0) & (self.rooks ^ self.queens)) |
            (bishop_attacks(king, 0) & (self.bishops ^ self.queens))
        )
        blockers = 0
        while snipers:
            sniper = lsb(snipers)
            between = BETWEEN[king][sniper] & self.occupied
            if not more_than_one(between):
                blockers |= between
            snipers &= snipers - 1
        return blockers

    def is_check(self):
        return self._attacks_to(self._king(self.turn), not self.turn) != 0

    def _attacks_to(self, square, attacker, occupied=None):
        if occupied is None:
            occupied = self.occupied
        oc = self.white if attacker else self.black
        return oc & (
            (rook_attacks(square, occupied) & (self.rooks ^ self.queens)) |
            (bishop_attacks(square, occupied) & (self.bishops ^ self.queens)) |
            (KNIGHT_ATTACKS[square] & self.knights) |
            (KING_ATTACKS[square] & self.kings) |
            (pawn_attacks(not attacker, square) & self.pawns)
        )

    # -----------------------------------------------------------------------
    # Move generation
    # -----------------------------------------------------------------------
    def legal_moves(self, moves):
        moves.clear()
        king = self._king(self.turn)
        has_ep = self._gen_en_passant(moves)
        checkers = self._attacks_to(king, not self.turn)
        if checkers == 0:
            target = ~self._us()
            self._gen_non_king(target, moves)
            self._gen_safe_king(king, target, moves)
            self._gen_castling(king, moves)
        else:
            self._gen_evasions(king, checkers, moves)

        blockers = self._slider_blockers(king)
        if blockers != 0 or has_ep:
            # Filter illegal moves
            i = 0
            while i < len(moves):
                if not self._is_safe(king, moves[i], blockers):
                    moves[i] = moves[-1]
                    moves.pop()
                else:
                    i += 1
        return checkers != 0

    def _gen_non_king(self, mask, moves):
        self._gen_pawn(mask, moves)
        turn = self.turn
        occupied = self.occupied
        us = self.white if turn else self.black
        them = self.black if turn else self.white
        pawns_bb = self.pawns
        them_pawns = pawns_bb & them
        them_knights = self.knights & them
        them_bishops = self.bishops & them
        them_rooks = self.rooks & them
        them_queens = self.queens & them
        _append = moves.append
        _PSQT = PSQT
        _PAWN_ATK = PAWN_ATK
        _NORMAL = NORMAL
        _CAPTURE_VAL = CAPTURE_VAL

        knights = us & self.knights
        attacker_val = _CAPTURE_VAL[KNIGHT_I]
        while knights:
            from_sq = (knights & -knights).bit_length() - 1
            targets = KNIGHT_ATTACKS[from_sq] & mask
            psqt = _PSQT[KNIGHT_I]
            from_psq = psqt[from_sq ^ 0x38] if turn else psqt[from_sq]
            while targets:
                to_sq = (targets & -targets).bit_length() - 1
                to_bb = 1 << to_sq
                if to_bb & them:
                    if to_bb & them_pawns:
                        victim_val = 1
                    elif to_bb & them_knights:
                        victim_val = 3
                    elif to_bb & them_bishops:
                        victim_val = 3
                    elif to_bb & them_rooks:
                        victim_val = 5
                    else:
                        victim_val = 9
                    cap = 6 + victim_val - attacker_val
                    if cap < 1:
                        cap = 1
                    if cap > 15:
                        cap = 15
                    cap_flag = 1
                else:
                    cap = 0
                    cap_flag = 0
                mv = (psqt[to_sq ^ 0x38] if turn else psqt[to_sq]) - from_psq
                dp = 6 if (_PAWN_ATK[turn][to_sq] & pawns_bb & them) == 0 else 4
                score = (cap << 25) + (dp << 22) + ((512 + mv) << 12) + (to_sq << 6) + from_sq
                _append((score, _NORMAL, KNIGHT_I, from_sq, cap_flag, to_sq, None))
                targets &= targets - 1
            knights &= knights - 1

        bishops = us & self.bishops
        attacker_val = _CAPTURE_VAL[BISHOP_I]
        while bishops:
            from_sq = (bishops & -bishops).bit_length() - 1
            targets = bishop_attacks(from_sq, occupied) & mask
            psqt = _PSQT[BISHOP_I]
            from_psq = psqt[from_sq ^ 0x38] if turn else psqt[from_sq]
            while targets:
                to_sq = (targets & -targets).bit_length() - 1
                to_bb = 1 << to_sq
                if to_bb & them:
                    if to_bb & them_pawns:
                        victim_val = 1
                    elif to_bb & them_knights:
                        victim_val = 3
                    elif to_bb & them_bishops:
                        victim_val = 3
                    elif to_bb & them_rooks:
                        victim_val = 5
                    else:
                        victim_val = 9
                    cap = 6 + victim_val - attacker_val
                    if cap < 1:
                        cap = 1
                    if cap > 15:
                        cap = 15
                    cap_flag = 1
                else:
                    cap = 0
                    cap_flag = 0
                mv = (psqt[to_sq ^ 0x38] if turn else psqt[to_sq]) - from_psq
                dp = 6 if (_PAWN_ATK[turn][to_sq] & pawns_bb & them) == 0 else 3
                score = (cap << 25) + (dp << 22) + ((512 + mv) << 12) + (to_sq << 6) + from_sq
                _append((score, _NORMAL, BISHOP_I, from_sq, cap_flag, to_sq, None))
                targets &= targets - 1
            bishops &= bishops - 1

        rooks = us & self.rooks
        attacker_val = _CAPTURE_VAL[ROOK_I]
        while rooks:
            from_sq = (rooks & -rooks).bit_length() - 1
            targets = rook_attacks(from_sq, occupied) & mask
            psqt = _PSQT[ROOK_I]
            from_psq = psqt[from_sq ^ 0x38] if turn else psqt[from_sq]
            while targets:
                to_sq = (targets & -targets).bit_length() - 1
                to_bb = 1 << to_sq
                if to_bb & them:
                    if to_bb & them_pawns:
                        victim_val = 1
                    elif to_bb & them_knights:
                        victim_val = 3
                    elif to_bb & them_bishops:
                        victim_val = 3
                    elif to_bb & them_rooks:
                        victim_val = 5
                    else:
                        victim_val = 9
                    cap = 6 + victim_val - attacker_val
                    if cap < 1:
                        cap = 1
                    if cap > 15:
                        cap = 15
                    cap_flag = 1
                else:
                    cap = 0
                    cap_flag = 0
                mv = (psqt[to_sq ^ 0x38] if turn else psqt[to_sq]) - from_psq
                dp = 6 if (_PAWN_ATK[turn][to_sq] & pawns_bb & them) == 0 else 2
                score = (cap << 25) + (dp << 22) + ((512 + mv) << 12) + (to_sq << 6) + from_sq
                _append((score, _NORMAL, ROOK_I, from_sq, cap_flag, to_sq, None))
                targets &= targets - 1
            rooks &= rooks - 1

        queens = us & self.queens
        attacker_val = _CAPTURE_VAL[QUEEN_I]
        while queens:
            from_sq = (queens & -queens).bit_length() - 1
            targets = queen_attacks(from_sq, occupied) & mask
            psqt = _PSQT[QUEEN_I]
            from_psq = psqt[from_sq ^ 0x38] if turn else psqt[from_sq]
            while targets:
                to_sq = (targets & -targets).bit_length() - 1
                to_bb = 1 << to_sq
                if to_bb & them:
                    if to_bb & them_pawns:
                        victim_val = 1
                    elif to_bb & them_knights:
                        victim_val = 3
                    elif to_bb & them_bishops:
                        victim_val = 3
                    elif to_bb & them_rooks:
                        victim_val = 5
                    else:
                        victim_val = 9
                    cap = 6 + victim_val - attacker_val
                    if cap < 1:
                        cap = 1
                    if cap > 15:
                        cap = 15
                    cap_flag = 1
                else:
                    cap = 0
                    cap_flag = 0
                mv = (psqt[to_sq ^ 0x38] if turn else psqt[to_sq]) - from_psq
                dp = 6 if (_PAWN_ATK[turn][to_sq] & pawns_bb & them) == 0 else 0
                score = (cap << 25) + (dp << 22) + ((512 + mv) << 12) + (to_sq << 6) + from_sq
                _append((score, _NORMAL, QUEEN_I, from_sq, cap_flag, to_sq, None))
                targets &= targets - 1
            queens &= queens - 1

    def _gen_safe_king(self, king, mask, moves):
        _attacks_to = self._attacks_to
        not_turn = not self.turn
        targets = KING_ATTACKS[king] & mask
        while targets:
            to_sq = (targets & -targets).bit_length() - 1
            if _attacks_to(to_sq, not_turn) == 0:
                moves.append(_normal(self, KING_I, king, (self.occupied >> to_sq) & 1, to_sq))
            targets &= targets - 1

    def _gen_evasions(self, king, checkers, moves):
        sliders = checkers & (self.bishops ^ self.rooks ^ self.queens)
        attacked = 0
        while sliders:
            slider = (sliders & -sliders).bit_length() - 1
            attacked |= RAYS[king][slider] ^ (1 << slider)
            sliders &= sliders - 1
        self._gen_safe_king(king, ~self._us() & ~attacked, moves)

        if checkers != 0 and not more_than_one(checkers):
            checker = (checkers & -checkers).bit_length() - 1
            target = BETWEEN[king][checker] | checkers
            self._gen_non_king(target, moves)

    def _gen_pawn(self, mask, moves):
        turn = self.turn
        us = self.white if turn else self.black
        them = self.black if turn else self.white
        capturers = us & self.pawns
        while capturers:
            from_sq = (capturers & -capturers).bit_length() - 1
            targets = PAWN_ATK[turn][from_sq] & them & mask
            while targets:
                to_sq = (targets & -targets).bit_length() - 1
                self._add_pawn_moves(from_sq, True, to_sq, moves)
                targets &= targets - 1
            capturers &= capturers - 1

        if turn:
            single_moves = ~self.occupied & ((self.white & self.pawns) << 8)
            double_moves = ~self.occupied & (single_moves << 8) & RANKS[3]
        else:
            single_moves = ~self.occupied & ((self.black & self.pawns) >> 8)
            double_moves = ~self.occupied & (single_moves >> 8) & RANKS[4]

        single_moves &= mask
        double_moves &= mask

        while single_moves:
            to_sq = (single_moves & -single_moves).bit_length() - 1
            from_sq = to_sq - 8 if turn else to_sq + 8
            self._add_pawn_moves(from_sq, False, to_sq, moves)
            single_moves &= single_moves - 1

        while double_moves:
            to_sq = (double_moves & -double_moves).bit_length() - 1
            from_sq = to_sq - 16 if turn else to_sq + 16
            moves.append(_normal(self, PAWN_I, from_sq, False, to_sq))
            double_moves &= double_moves - 1

    def _add_pawn_moves(self, from_sq, capture, to_sq, moves):
        if rank_(to_sq) == (7 if self.turn else 0):
            moves.append(_promotion(self, from_sq, capture, to_sq, QUEEN_I))
            moves.append(_promotion(self, from_sq, capture, to_sq, KNIGHT_I))
            moves.append(_promotion(self, from_sq, capture, to_sq, ROOK_I))
            moves.append(_promotion(self, from_sq, capture, to_sq, BISHOP_I))
        else:
            moves.append(_normal(self, PAWN_I, from_sq, capture, to_sq))

    def _gen_en_passant(self, moves):
        if self.ep_square == 0:
            return False
        pawns = self._us() & self.pawns & pawn_attacks(not self.turn, self.ep_square)
        found = False
        while pawns:
            pawn = (pawns & -pawns).bit_length() - 1
            moves.append(_en_passant(self, pawn, self.ep_square))
            found = True
            pawns &= pawns - 1
        return found

    def _gen_castling(self, king, moves):
        rooks = self.castling_rights & RANKS[0 if self.turn else 7]
        while rooks:
            rook = (rooks & -rooks).bit_length() - 1
            path = BETWEEN[king][rook]
            if path & self.occupied:
                rooks &= rooks - 1
                continue
            king_to = combine(C1 if rook < king else G1, king)
            king_path = BETWEEN[king][king_to] | (1 << king_to) | (1 << king)
            _attacks_to = self._attacks_to
            not_turn = not self.turn
            occ_no_king = self.occupied ^ (1 << king)
            safe = True
            while king_path:
                sq = (king_path & -king_path).bit_length() - 1
                if _attacks_to(sq, not_turn, occ_no_king) != 0:
                    safe = False
                    break
                king_path &= king_path - 1
            if safe:
                moves.append(_castle(self, king, rook))
            rooks &= rooks - 1

    def _is_safe(self, king, move, blockers):
        score, type_, role, from_sq, capture, to_sq, promotion = move
        if type_ == NORMAL:
            return not ((self._us() & blockers) >> from_sq) & 1 or aligned(from_sq, to_sq, king)
        elif type_ == EN_PASSANT:
            occ = self.occupied
            occ ^= 1 << from_sq
            occ ^= 1 << combine(to_sq, from_sq)
            occ |= 1 << to_sq
            return ((rook_attacks(king, occ) & self._them() & (self.rooks ^ self.queens)) == 0 and
                    (bishop_attacks(king, occ) & self._them() & (self.bishops ^ self.queens)) == 0)
        else:
            return True

    # -----------------------------------------------------------------------
    # Play
    # -----------------------------------------------------------------------
    def play(self, move):
        self.ep_square = 0
        score, type_, role, from_sq, capture, to_sq, promotion = move
        if type_ == NORMAL:
            if role == PAWN_I and abs(to_sq - from_sq) == 16:
                self.ep_square = from_sq + (8 if self.turn else -8)

            if self.castling_rights != 0:
                if role == KING_I:
                    self.castling_rights &= RANKS[7 if self.turn else 0]
                elif role == ROOK_I:
                    self.castling_rights &= ~(1 << from_sq)

                if capture:
                    self.castling_rights &= ~(1 << to_sq)

            self._discard(from_sq)
            self._put(to_sq, self.turn, promotion if promotion is not None else role)

        elif type_ == CASTLING:
            self.castling_rights &= RANKS[7 if self.turn else 0]
            rook_to = combine(D1 if to_sq < from_sq else F1, to_sq)
            king_to = combine(C1 if to_sq < from_sq else G1, from_sq)
            self._discard(from_sq)
            self._discard(to_sq)
            self._put(rook_to, self.turn, ROOK_I)
            self._put(king_to, self.turn, KING_I)

        elif type_ == EN_PASSANT:
            self._discard(combine(to_sq, from_sq))
            self._discard(from_sq)
            self._put(to_sq, self.turn, PAWN_I)

        self.turn = not self.turn


# ---------------------------------------------------------------------------
# SAN parsing / generation
# ---------------------------------------------------------------------------
def parse_san(board, san_str):
    san_str = san_str.rstrip('!?+#')
    if san_str.startswith('O-O-O'):
        role = KING_I
        from_mask = board.kings
        to_sq = lsb(board.rooks & RANKS[0 if board.turn else 7])
        promotion = None
    elif san_str.startswith('O-O'):
        role = KING_I
        from_mask = board.kings
        to_sq = (board.rooks & RANKS[0 if board.turn else 7]).bit_length() - 1
        # msb: bit_length() - 1 works for highest set bit
        promotion = None
    else:
        m = _SAN_RE.match(san_str)
        if not m:
            return None
        role_str, file_str, rank_str, to_str, promo_str = m.groups()
        role = PAWN_I if role_str is None else _char_to_role(role_str)
        from_mask = ALL
        if file_str is not None:
            from_mask &= FILES[ord(file_str) - 97]
        if rank_str is not None:
            from_mask &= RANKS[ord(rank_str) - 49]
        to_sq = sq(ord(to_str[0]) - 97, ord(to_str[1]) - 49)
        promotion = None if promo_str is None else _char_to_role(promo_str)

    legals = []
    board.legal_moves(legals)
    legals.sort(key=lambda m: m[0], reverse=True)

    found = None
    for legal in legals:
        lscore, ltype, lrole, lfrom, lcap, lto, lpromo = legal
        if lrole == role and lto == to_sq and lpromo == promotion and (from_mask >> lfrom) & 1:
            if found is not None:
                return None  # ambiguous
            found = legal
    return found


def parse_san_criteria(san_str):
    """Parse SAN string and return (role, from_mask, to_sq, promotion).
    Does not generate legal moves."""
    san_str = san_str.rstrip('!?+#')
    if san_str.startswith('O-O-O'):
        return KING_I, ALL, None, None  # special: to_sq = None means lsb of back rank rooks
    elif san_str.startswith('O-O'):
        return KING_I, ALL, -1, None   # special: to_sq = -1 means msb of back rank rooks
    else:
        m = _SAN_RE.match(san_str)
        if not m:
            return None
        role_str, file_str, rank_str, to_str, promo_str = m.groups()
        role = PAWN_I if role_str is None else _char_to_role(role_str)
        from_mask = ALL
        if file_str is not None:
            from_mask &= FILES[ord(file_str) - 97]
        if rank_str is not None:
            from_mask &= RANKS[ord(rank_str) - 49]
        to_sq = sq(ord(to_str[0]) - 97, ord(to_str[1]) - 49)
        promotion = None if promo_str is None else _char_to_role(promo_str)
        return role, from_mask, to_sq, promotion


def san(move, legals):
    score, type_, role, from_sq, capture, to_sq, promotion = move
    if type_ == CASTLING:
        return 'O-O-O' if from_sq > to_sq else 'O-O'

    builder = []
    builder.append(ROLE_SYMBOLS[role])

    if role != PAWN_I:
        file_needed = False
        rank_needed = False
        others = 0
        for other in legals:
            oscore, otype, orole, ofrom, ocap, oto, opromo = other
            if orole == role and oto == to_sq and ofrom != from_sq:
                others |= 1 << ofrom
        if others:
            if others & RANKS[rank_(from_sq)]:
                file_needed = True
            if others & FILES[file_(from_sq)]:
                rank_needed = True
            else:
                file_needed = True
        if file_needed:
            builder.append(chr(file_(from_sq) + 97))
        if rank_needed:
            builder.append(chr(rank_(from_sq) + 49))
    elif capture:
        builder.append(chr(file_(from_sq) + 97))

    if capture:
        builder.append('x')

    builder.append(chr(file_(to_sq) + 97))
    builder.append(chr(rank_(to_sq) + 49))

    if promotion is not None:
        builder.append('=')
        builder.append(ROLE_SYMBOLS[promotion])

    return ''.join(builder)


# ---------------------------------------------------------------------------
# Static Huffman codec (corpus-tuned)
# ---------------------------------------------------------------------------
# AUTO-GENERATED by train_huffman.py - do not edit by hand
# AUTO-GENERATED by train_huffman.py - do not edit by hand
HUFFMAN_CODES = [
    (0, 2), (2, 3), (6, 4), (7, 4), (8, 4), (18, 5), (19, 5), (20, 5),
    (21, 5), (22, 5), (46, 6), (47, 6), (48, 6), (49, 6), (50, 6), (51, 6),
    (52, 6), (53, 6), (54, 6), (55, 6), (56, 6), (57, 6), (58, 6), (118, 7),
    (119, 7), (120, 7), (121, 7), (122, 7), (123, 7), (124, 7), (250, 8), (251, 8),
    (252, 8), (506, 9), (507, 9), (508, 9), (1018, 10), (1019, 10), (1020, 10), (1021, 10),
    (2044, 11), (2045, 11), (4092, 12), (4093, 12), (8188, 13), (8189, 13), (16380, 14), (16381, 14),
    (32764, 15), (65530, 16), (65531, 16), (65532, 16), (131066, 17), (262134, 18), (262135, 18), (262136, 18),
    (262137, 18), (1048558, 20), (524276, 19), (1048559, 20), (524277, 19), (1048560, 20), (524278, 19), (1048561, 20),
    (2097130, 21), (2097131, 21), (2097132, 21), (2097133, 21), (1048562, 20), (1048563, 20), (2097134, 21), (2097135, 21),
    (2097136, 21), (1048564, 20), (2097137, 21), (2097138, 21), (2097139, 21), (2097140, 21), (2097141, 21), (2097142, 21),
    (2097143, 21), (2097144, 21), (2097145, 21), (2097146, 21), (2097147, 21), (2097148, 21), (2097149, 21), (2097150, 21),
    (2097151, 21)
]

# Build decode tree
_HUFFMAN_TREE = {}
for _value, (_code, _bits) in enumerate(HUFFMAN_CODES):
    _node = _HUFFMAN_TREE
    for _i in range(_bits - 1, -1, -1):
        _bit = (_code >> _i) & 1
        if _bit not in _node:
            _node[_bit] = {}
        _node = _node[_bit]
    _node['v'] = _value

# Build lookup table for fast decode of short codes
_HUFFMAN_LUT_BITS = 12
_HUFFMAN_LUT = [None] * (1 << _HUFFMAN_LUT_BITS)
for _value, (_code, _bits) in enumerate(HUFFMAN_CODES):
    if _bits <= _HUFFMAN_LUT_BITS:
        _padding = _HUFFMAN_LUT_BITS - _bits
        for _p in range(1 << _padding):
            _HUFFMAN_LUT[(_code << _padding) | _p] = (_value, _bits)


def huffman_encode(value, writer):
    code, bits = HUFFMAN_CODES[value]
    writer.write_bits(code, bits)


def huffman_decode(reader):
    # Fast path: peek LUT_BITS and use lookup table
    data = reader.data
    bp = reader.byte_pos
    bip = reader.bit_pos
    avail = (len(data) - bp) * 8 - bip
    if avail >= _HUFFMAN_LUT_BITS:
        # Read _HUFFMAN_LUT_BITS without advancing
        n = _HUFFMAN_LUT_BITS
        val = 0
        cbp = bp
        cbip = bip
        remaining = n
        if cbip > 0:
            a = 8 - cbip
            if a >= remaining:
                val = (data[cbp] >> (a - remaining)) & ((1 << remaining) - 1)
                cbip += remaining
                if cbip == 8:
                    cbip = 0
                    cbp += 1
                remaining = 0
            else:
                val = data[cbp] & ((1 << a) - 1)
                remaining -= a
                cbp += 1
                cbip = 0
        while remaining >= 8:
            val = (val << 8) | data[cbp]
            cbp += 1
            remaining -= 8
        if remaining > 0:
            val = (val << remaining) | (data[cbp] >> (8 - remaining))
            cbip = remaining
        entry = _HUFFMAN_LUT[val]
        if entry is not None:
            symbol, nbits = entry
            # Advance by exactly nbits
            total = bp * 8 + bip + nbits
            reader.byte_pos = total >> 3
            reader.bit_pos = total & 7
            return symbol
    # Slow path: tree walk
    node = _HUFFMAN_TREE
    while 'v' not in node:
        bit = reader.read_bit()
        node = node[bit]
    return node['v']
