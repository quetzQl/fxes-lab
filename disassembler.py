"""Table-driven nX-U8/100 disassembly for fxES Lab. No GUI required."""
import argparse
import csv
import struct
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent
with (ROOT / 'opcodes.csv').open(encoding='utf-8-sig') as source:
    ASM_ROWS = list(csv.DictReader(source))

# Assembly uses CSV order. Decode specific opcodes before broad patterns.
_PATTERNS = sorted(
    ((int(row['word1_mask'], 16), int(row['word1_value'], 16), row)
     for row in ASM_ROWS),
    key=lambda item: item[0].bit_count(), reverse=True,
)
# Only scan patterns compatible with the high byte of the first word.
_BY_HIGH_BYTE = tuple(
    tuple(item for item in _PATTERNS if (hi << 8) & item[0] == item[1] & 0xff00)
    for hi in range(256)
)
CONTROL = {'PUSH': {'ELR': 2, 'EPSW': 4, 'LR': 8, 'EA': 1},
           'POP': {'EA': 1, 'LR': 8, 'PSW': 4, 'PC': 2}}
VECTORS = ('Initial SP', 'Reset PC', 'BRK PC')


def signed(x, bits):
    return x - (1 << bits) if x & (1 << (bits - 1)) else x


def looks_like_rom(code):
    if len(code) not in (65536, 131072):
        return False
    sp, pc = struct.unpack_from('<HH', code)
    return 0x8000 <= sp <= 0x8e00 and 6 <= pc < len(code) - 1 and pc % 2 == 0


@lru_cache(maxsize=65536)
def lookup(word):
    for mask, value, row in _BY_HIGH_BYTE[word >> 8]:
        if word & mask != value:
            continue
        if row['mnemonic'] == 'EXTBW' and ((word >> 8) & 15) != ((word >> 4) & 15) + 1:
            continue
        return row
    return None


class Instruction(NamedTuple):
    size: int
    text: str
    note: str = ''
    target: int | None = None

    def display(self):
        return f'{self.text}  ; {self.note}' if self.note else self.text

    def source(self):
        # Unqualified BP/FP offsets assemble as long displacements for
        # compatibility with previously built programs.
        if self.text.endswith(('[BP]', '[FP]')):
            return self.text.replace(', ', ', SHORT ', 1)
        return self.text


def _operand(token, pattern, word, extra):
    # A register field starts at bit 11 or 7. Its low alignment zeros are
    # part of the nibble. EXTBW repeats the index, with the even copy last.
    def register(name):
        shift = 4 if name[-1] in pattern[8:12] else 8
        return f'{name[:-1]}{(word >> shift) & 15}'

    if 'R' in token and token.endswith(('n', 'm', 'd')):
        return register(token)
    if token in ('#imm8', '#unsigned8'):
        return f'#0x{word & 255:02X}'
    if token == '#imm7':
        return f'#{signed(word & 127, 7)}'
    if token == '#signed8':
        return f'#{signed(word & 255, 8)}'
    if token == '#snum':
        return f'#{word & 63}'
    if token == '#width':
        return f'#{(word >> 4) & 7}'
    if token == 'Dadr':
        return f'0x{extra:04X}'
    if token == '[ERm]':
        return f'[{register("ERm")}]'
    if token == 'Disp16[ERm]':
        return f'0x{extra:04X}[{register("ERm")}]'
    if token.startswith('Disp6'):
        return f'{signed(word & 63, 6)}{token[5:]}'
    if token in ('Rn.bit_offset', 'Dbitadr'):
        base = register('Rn') if token == 'Rn.bit_offset' else f'0x{extra:04X}'
        return f'{base}.{(word >> 4) & 7}'
    return token  # Fixed control registers, [EA] and [EA+].


@lru_cache(maxsize=65536)
def instruction(word, extra, pc, rom):
    """Format a complete instruction for the debugger, trace and export."""
    row = lookup(word)
    if not row:
        return Instruction(2, f'DW 0x{word:04X}', 'unknown opcode')
    op, a, b = row['mnemonic'], row['operand1'], row['operand2']
    size = int(row['length_bytes'])
    if a == 'register_list':
        bits = (word >> 8) & 15
        if not bits:
            return Instruction(2, f'DW 0x{word:04X}', 'empty register list')
        args = ', '.join(reg for reg, bit in CONTROL[op].items() if bits & bit)
    elif a in ('Radr', 'Cadr'):
        if a == 'Radr':
            target = pc + 2 + signed(word & 255, 8) * 2
            if rom:
                target = (pc & 0xf0000) | (target & 0xffff)
        else:
            target = ((word >> 8) & 15) << 16 | (extra & ~1)
        return Instruction(size, f'{op} {hex_address(target)}', target=target)
    else:
        pattern = row['word1_pattern'].replace('_', '')
        args = ', '.join(_operand(t, pattern, word, extra) for t in (a, b) if t)
    return Instruction(size, f'{op} {args}' if args else op)


def hex_address(target):
    return f'0x{target:05X}' if target >= 0 else f'-0x{-target:05X}'


def _before_vector_target(code, pc, rom):
    return rom and len(code) >= 6 and pc + 2 in struct.unpack_from('<HH', code, 2)


def instruction_offsets(code, rom=False):
    """Index the image without formatting each line or constructing UI rows."""
    pc = 0
    while pc < len(code):
        yield pc
        if pc + 4 <= len(code) and not (rom and pc < 6):
            row = lookup(struct.unpack_from('<H', code, pc)[0])
            if row and row['length_bytes'] == '4' and not _before_vector_target(code, pc, rom):
                pc += 4
                continue
        pc += 2


def decode_at(code, pc, rom=False):
    if not 0 <= pc < len(code):
        raise ValueError('Address outside image')
    if pc + 1 == len(code):
        return Instruction(1, f'DB 0x{code[pc]:02X}', 'trailing byte')
    word, = struct.unpack_from('<H', code, pc)
    if rom and pc < 6:
        return Instruction(2, f'DW 0x{word:04X}', VECTORS[pc // 2])
    row = lookup(word)
    extra = 0
    if row and row['length_bytes'] == '4':
        if pc + 4 > len(code):
            return Instruction(2, f'DW 0x{word:04X}', 'truncated ' + row['mnemonic'])
        if _before_vector_target(code, pc, rom):
            return Instruction(2, f'DW 0x{word:04X}', 'before vector target')
        extra, = struct.unpack_from('<H', code, pc + 2)
    return instruction(word, extra, pc, rom)


def decode(code, pc, rom=False):
    ins = decode_at(code, pc, rom)
    return ins.size, ins.display()


def disassemble(code, rom=False):
    """Linear sweep, preserving all bytes and known ROM entry boundaries."""
    pc = 0
    while pc < len(code):
        ins = decode_at(code, pc, rom)
        yield pc, ins
        pc += ins.size


def assembly_lines(code, rom=False):
    """Emit reassemblable source with addresses, original bytes and local labels."""
    rows = list(disassemble(code, rom))
    destinations = {ins.target for _, ins in rows if ins.target is not None}
    labels = {pc: f'loc_{pc:05X}' for pc, _ in rows if pc in destinations}
    if rom and len(code) >= 6:
        reset, brk = struct.unpack_from('<HH', code, 2)
        for addr, name in ((brk, 'brk'), (reset, 'reset')):
            if 6 <= addr < len(code) and not addr % 2:
                labels[addr] = f'{name}_{addr:05X}'
    yield '; fxES Lab | nX-U8/100 | ' + ('ROM' if rom else 'raw BIN')
    yield '; Linear disassembly. Embedded data can look like instructions.'
    for pc, ins in rows:
        if pc in labels:
            yield labels[pc] + ':'
        raw = code[pc:pc + ins.size]
        text, note = ins.source(), ins.note
        if ins.target is not None:
            op = text.split()[0]
            dest = labels.get(ins.target, hex_address(ins.target))
            if ins.size == 2 and not -256 <= ins.target - pc - 2 <= 254:
                # The assembler uses flat addresses. Preserve a bank-wrapping branch.
                text, note = f'DW 0x{int.from_bytes(raw, "little"):04X}', ins.text
            else:
                # The CPU ignores bit 0 of an absolute target. Keep it in the source.
                low_bit = '+1' if ins.size == 4 and raw[2] & 1 else ''
                text = f'{op} {dest}{low_bit}'
        yield f'    {text:<28} ; {pc:05X}  {raw.hex(" ").upper():11}  {note}'.rstrip()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Disassemble an nX-U8/100 .bin image.')
    parser.add_argument('image', type=Path)
    parser.add_argument('-o', '--output', type=Path, help='new .asm file (default: stdout)')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--rom', action='store_true', help='mark SP, reset and BRK vectors')
    mode.add_argument('--raw', action='store_true', help='decode from offset zero')
    args = parser.parse_args(argv)
    try:
        code = args.image.read_bytes()
        if not code:
            parser.error('Empty binary image')
        rom = args.rom or (not args.raw and looks_like_rom(code))
        lines = assembly_lines(code, rom)
        if args.output:
            with args.output.open('x', encoding='utf-8') as out:
                for line in lines:
                    print(line, file=out)
        else:
            for line in lines:
                print(line)
    except BrokenPipeError:
        return
    except OSError as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
