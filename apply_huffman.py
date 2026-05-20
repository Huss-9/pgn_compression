#!/usr/bin/env python3
"""Replace HUFFMAN_CODES block in chess_board.py from train_huffman output."""
import re
import sys


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else 'chess_board_huffman_new.py'
    target = sys.argv[2] if len(sys.argv) > 2 else 'chess_board.py'

    with open(src) as f:
        new_block = f.read().strip()

    with open(target) as f:
        content = f.read()

    pattern = r'HUFFMAN_CODES = \[.*?\]\n\n# Build decode tree'
    replacement = f'{new_block}\n\n# Build decode tree'
    new_content, n = re.subn(pattern, replacement, content, count=1, flags=re.DOTALL)
    if n != 1:
        print('Could not find HUFFMAN_CODES block to replace', file=sys.stderr)
        sys.exit(1)

    with open(target, 'w') as f:
        f.write(new_content)
    print(f'Updated {target}')


if __name__ == '__main__':
    main()
