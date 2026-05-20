import re

_HEADER_RE = re.compile(r'\[(\w+)\s+"(.*?)"\]')
_EVAL_STRIP_RE = re.compile(r'\{[^}]*\}')
_MOVE_RE = re.compile(
    r'\b(?:[KQRBN]?[a-h]??[1-8]??x?[a-h][1-8](?:=[QRBN])?[\+#]?|O-O(?:-O)?[\+#]?)[?!]{0,2}(?=\s|$)'
)


def parse_pgn(filepath):
    with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
        text = f.read()

    chunks = re.split(r'\n\n(?=\[Event)', text)
    games = []
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk or not chunk.startswith('['):
            continue

        header_part, _, move_part = chunk.partition('\n\n')
        headers = {}
        field_order = []
        for key, val in _HEADER_RE.findall(header_part):
            if key not in headers:
                field_order.append(key)
            headers[key] = val

        if move_part:
            clean = _EVAL_STRIP_RE.sub('', move_part)
            moves = _MOVE_RE.findall(clean)
        else:
            moves = []

        headers['_moves'] = moves
        headers['_field_order'] = field_order
        games.append(headers)

    return games


def format_pgn(games):
    lines = []
    for i, g in enumerate(games):
        field_order = g.get('_field_order', [])
        if not field_order:
            field_order = [
                'Event', 'Site', 'Date', 'Round', 'White', 'Black', 'Result',
                'UTCDate', 'UTCTime', 'WhiteElo', 'BlackElo',
                'WhiteRatingDiff', 'BlackRatingDiff',
                'ECO', 'Opening', 'TimeControl', 'Termination',
            ]
        for field in field_order:
            if field in g and field not in ('_moves', '_field_order'):
                val = g[field]
                val = val.replace('\\', '\\\\').replace('"', '\\"')
                lines.append(f'[{field} "{val}"]')

        moves = g.get('_moves', [])
        if moves:
            lines.append('')
            line_parts = []
            move_n = 1
            is_white = True
            for m in moves:
                if is_white:
                    line_parts.append(f'{move_n}. {m}')
                else:
                    line_parts.append(m)
                    move_n += 1
                is_white = not is_white
            result = g.get('Result', '')
            if result and result != '*':
                line_parts.append(result)
            lines.append(' '.join(line_parts))

        if i < len(games) - 1:
            lines.append('')

    return '\n'.join(lines) + '\n'
