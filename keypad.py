"""ES/ES+ key matrix and user-defined key sequences."""
import json
import re
import tempfile
from pathlib import Path

# ES/ES+ matrix, https://casiocalc.wikidot.com/keyboard
KEY_GRID = (
    ('SHIFT', 'ALPHA', 'UP', 'RIGHT', 'MODE', '.', '.'),
    ('CALC', 'INTEGRAL', 'LEFT', 'DOWN', 'RECIP', 'LOGBASE', '.'),
    ('FRAC', 'SQRT', 'SQUARE', 'POWER', 'LOG', 'LN', '.'),
    ('NEG', 'DMS', 'HYP', 'SIN', 'COS', 'TAN', '0'),
    ('RCL', 'ENG', 'LPAREN', 'RPAREN', 'SD', 'MPLUS', 'DOT'),
    ('7', '8', '9', 'DEL', 'AC', '.', 'EXP'),
    ('4', '5', '6', 'MUL', 'DIV', '.', 'ANS'),
    ('1', '2', '3', 'PLUS', 'MINUS', '.', 'EQ'),
)
KEYS = {name: (1 << col, 128 >> row)
        for row, names in enumerate(KEY_GRID)
        for col, name in enumerate(names) if name != '.'}

ALIASES = {
    '+': 'PLUS', '-': 'MINUS', '−': 'MINUS', '*': 'MUL', '×': 'MUL',
    'X': 'MUL', '/': 'DIV', '÷': 'DIV', '^': 'POWER', '√': 'SQRT',
    '(': 'LPAREN', ')': 'RPAREN', '.': 'DOT', '=': 'EQ', 'ENTER': 'EQ',
    '↑': 'UP', '↓': 'DOWN', '←': 'LEFT', '→': 'RIGHT',
}
MACRO_FILE = Path.home() / '.fxes-lab' / 'macros.json'


def parse_macro(text):
    """Translate calculator notation or space-separated key names, without eval."""
    keys = []
    for match in re.finditer(r'[A-Za-z]+|[^\s,]', text):
        token = match[0].upper()
        key = ALIASES.get(token, token)
        if key not in KEYS:
            raise ValueError(f'Unknown key "{match[0]}" at character {match.start() + 1}. '
                             'Separate key names with spaces.')
        keys.append(key)
    if not keys:
        raise ValueError('Enter a key sequence, for example 12+34=')
    return keys


def load_macros(path=MACRO_FILE):
    try:
        macros = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    if not isinstance(macros, dict):
        raise ValueError('Expected a JSON object of named macros.')
    for name, text in macros.items():
        if not name.strip() or not isinstance(text, str):
            raise ValueError('Each macro needs a name and a key sequence.')
        parse_macro(text)
    return macros


def save_macros(macros, path=MACRO_FILE):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Replace only after writing the entire file successfully.
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode='w',
                                      encoding='utf-8')
    tmp_path = Path(tmp.name)
    try:
        with tmp:
            json.dump(macros, tmp, ensure_ascii=False, indent=2)
        tmp_path.replace(path)
    finally:
        tmp_path.unlink(missing_ok=True)
