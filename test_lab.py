"""Regression tests for the disassembler and calculator input macros."""
import io
import struct
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from disassembler import assembly_lines, decode, decode_at, disassemble, instruction, instruction_offsets, main
from emulator import CPU, App, ROOT, assemble, demo, encode, pong_image, tk
from keypad import KEYS, load_macros, parse_macro, save_macros


def words(*values):
    return struct.pack('<' + 'H' * len(values), *values)


class DisassemblyTests(unittest.TestCase):
    def test_operands(self):
        for raw, expected in [
            ('2A 04', 'MOV R4, #0x2A'), ('FF E2', 'ADD ER2, #-1'),
            ('FD CE', 'BAL -0x00004'), ('F4 E1', 'ADD SP, #-12'),
            ('01 F1 34 12', 'BL 0x11234'), ('A2 F0', 'B ER10'),
            ('3A 94', 'SLL R4, #3'), ('2F 83', 'EXTBW ER2'),
            ('13 92 46 F0', 'ST ER2, 0xF046'), ('7E D3', 'L R3, -2[FP]'),
            ('88 A2 10 80', 'L ER2, 0x8010[ER8]'), ('CE F9', 'PUSH LR, EA'),
            ('8E F2', 'POP PC'), ('A1 A0 40 F0', 'TB 0xF040.2'),
            ('51 A5', 'TB R5.5'), ('AF 90', 'DSR_PREFIX R10'),
            ('1F FE', 'RT'), ('8F FE', 'NOP'),
        ]:
            code = bytes.fromhex(raw)
            with self.subTest(raw=raw):
                self.assertEqual(decode(code, 0), (len(code), expected))

    def test_all_first_words(self):
        # Exercise every register alignment, operand form, control list and
        # invalid pattern. An even extension word avoids branch bit 0 masking.
        for word in range(65536):
            raw = words(word, 0xBCDE)
            ins = decode_at(raw, 0)
            op, _, args = ins.source().partition(' ')
            rebuilt = encode(op, args.split(', ') if args else [], {}, 0)
            self.assertEqual(rebuilt, raw[:ins.size], f'{word:04X} {ins.text}')

    def test_rom_vectors_alignment_and_branch_wrap(self):
        code = words(0x8DF0, 8, 10, 0xF000, 0xCEFF, 0xFE8F)
        rows = dict(disassemble(code, rom=True))
        self.assertEqual(rows[0].note, 'Initial SP')
        self.assertEqual(rows[2].note, 'Reset PC')
        self.assertEqual(rows[4].note, 'BRK PC')
        self.assertEqual(rows[6].size, 2)
        self.assertEqual(rows[8].target, 8)
        self.assertEqual(instruction(0xCE00, 0, 0x1FFFE, True).target, 0x10000)
        self.assertEqual(instruction(0xCE00, 0, 0x1FFFE, False).target, 0x20000)
        source = '\n'.join(assembly_lines(code, rom=True))
        self.assertIn('BAL reset_00008', source)
        self.assertEqual(assemble(source)[0], code)

    def test_preserve_data_and_examples(self):
        self.assertEqual(assemble('L R3,-2[FP]')[0], words(0x93E8, 0xFFFE))
        self.assertEqual(assemble('L R3,SHORT -2[FP]')[0], words(0xD37E))
        odd = words(0xF001, 5, 0xCF00, 0x9010) + b'\x42'
        rows = dict(disassemble(odd))
        self.assertIn('unknown', rows[4].note)
        self.assertIn('truncated', rows[6].note)
        self.assertEqual(rows[8].text, 'DB 0x42')
        for code in [odd, demo(), pong_image()[0], assemble((ROOT/'snek.asm').read_text())[0]]:
            source = '\n'.join(assembly_lines(code))
            self.assertEqual(assemble(source)[0], code)

    def test_cli_modes_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'input.bin'
            path.write_bytes(words(0x8DF0, 6, 6, 0xFE8F).ljust(65536, b'\0'))
            output = path.with_suffix('.asm')
            main([str(path), '-o', str(output)])
            self.assertIn('Reset PC', output.read_text())
            path.write_bytes(words(0xFE8F))
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                main([str(path), '-o', str(path)])
            self.assertEqual(path.read_bytes(), words(0xFE8F))


class ExecutionTests(unittest.TestCase):
    def test_cached_decode_uses_live_flags_registers_and_targets(self):
        cpu = CPU(assemble('MOV R1,R0\nBNE done\nMOV R2,#42\ndone: B ER4')[0])
        for value in (0, 123, 0):
            cpu.pc = 0
            cpu.r[0] = value
            cpu.step()
            self.assertEqual(cpu.r[1], value)
            cpu.step()
            self.assertEqual(cpu.pc, 6 if value else 4)
            cpu.pc = 6
            cpu.r[4] = 4 if value else 0
            self.assertIn(f'-> {cpu.r[4]:05X}', cpu.step())
            self.assertEqual(cpu.pc, cpu.r[4])

    def test_mutable_images_and_memory_wrap(self):
        image = bytearray(words(0x0001))
        cpu = CPU(image)
        cpu.step()
        image[0] = 9
        cpu.pc = 0
        cpu.step()
        self.assertEqual(cpu.r[0], 9)
        cpu = CPU(assemble('ST ER0,0xFFFF\nL ER2,0xFFFF')[0])
        cpu.put(0, 0xA134, 16)
        cpu.step()
        cpu.step()
        self.assertEqual((cpu.mem[65535], cpu.mem[0], cpu.get(2,16)), (0x34, 0xA1, 0xA134))

    def test_address_index_matches_listing(self):
        code = words(0x8DF0, 8, 12, 0xF000, 0xF001, 0xFFEE, 0xFE8F, 0x9010) + b'\x11'
        for rom in (False, True):
            offsets = [p for p, _ in disassemble(code, rom)]
            self.assertEqual(list(instruction_offsets(code, rom)), offsets)


class MacroTests(unittest.TestCase):
    def test_names_symbols_and_repeated_keys(self):
        self.assertEqual(parse_macro(' ac 11.2×(3-1)÷2= '),
                         'AC 1 1 DOT 2 MUL LPAREN 3 MINUS 1 RPAREN DIV 2 EQ'.split())
        self.assertEqual(parse_macro('shift sin 1 → Enter'), ['SHIFT', 'SIN', '1', 'RIGHT', 'EQ'])
        for name in KEYS:
            self.assertEqual(parse_macro(name.lower()), [name])

    def test_invalid_input_is_atomic(self):
        cpu = CPU()
        cpu.raw_ki = 12
        for text in ['', '   ', '1 + OOPS 2', 'AC &']:
            with self.assertRaises(ValueError):
                cpu.queue_macro(text)
            self.assertEqual(cpu.raw_ki, 12)
            self.assertFalse(cpu.key_queue)
        cpu.queue_macro('2')
        cpu.queue_macro('+3=')
        self.assertIsNone(cpu.raw_ki)
        self.assertEqual(list(cpu.key_queue), ['2', 'PLUS', '3', 'EQ'])

    def test_standby_wait_debounce_and_cancel(self):
        cpu = CPU(words(0x8DF0, 6, 6, 0xFE8F), rom=True)
        cpu.queue_macro('11+')
        cpu.wake()
        self.assertEqual(len(cpu.key_queue), 3)
        cpu.mem[0xF042] = 0xFF
        cpu.mem[0xF046] = 1
        samples = []
        for _ in range(45):
            cpu.wake()
            samples.append(cpu.scan())
        self.assertEqual(samples, [254] * 24 + [255] * 20 + [254])
        cpu.clear_keys()
        self.assertEqual(cpu.scan(), 255)
        self.assertFalse(cpu.key_queue or cpu.active_key or cpu.key_ticks)

    def test_raw_input_waits_for_matching_column_and_releases(self):
        cpu = CPU(assemble('L R0,0xF040\n' * 4)[0])
        cpu.queue_macro('11')
        for col, expected in [(4, 255), (1, 254), (1, 255), (1, 254)]:
            cpu.mem[0xF046] = col
            cpu.step()
            self.assertEqual(cpu.r[0], expected)
            self.assertEqual(cpu.scan(), 255)
        self.assertFalse(cpu.key_queue or cpu.active_key)

    def test_saved_macros(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'new' / 'macros.json'
            self.assertEqual(load_macros(path), {})
            macros = {'Decimal': '12.5×4=', 'Arrows': 'UP RIGHT'}
            save_macros(macros, path)
            self.assertEqual(load_macros(path), macros)
            save_macros({}, path)
            self.assertEqual(load_macros(path), {})
            path.write_text('{"Test": "bad key"}')
            with self.assertRaises(ValueError):
                load_macros(path)


class DesktopTests(unittest.TestCase):
    def setUp(self):
        try:
            with patch('emulator.load_macros', return_value={'Demo': '11+22='}):
                self.app = App()
        except tk.TclError as exc:
            if 'display' in str(exc):
                self.skipTest('Tk requires a display')
            raise
        self.addCleanup(self.app.root.destroy)
        self.addCleanup(self.app.pause)
        self.app.root.update()

    def click(self, key):
        screen = self.app.screen
        x1, y1, x2, y2 = screen.key_bounds[key]
        for event in ('<ButtonPress-1>', '<ButtonRelease-1>'):
            screen.event_generate(event, x=(x1+x2)//2, y=(y1+y2)//2)

    def test_physical_key_layout_and_stepping(self):
        app = self.app
        app.load(words(0x8DF0, 6, 6, 0xFE8F, 0xCEFE), 'test.bin', rom=True)
        for size in ('1140x860', '1040x685'):
            app.root.geometry(size)
            app.root.update()
            self.assertEqual(set(app.screen.key_bounds), set(KEYS) | {'ON'})
            for key in KEYS:
                self.click(key)
            self.assertEqual(list(app.cpu.key_queue), list(KEYS))
            app.release_all()
        app.breakpoints.add(8)
        self.click('ON')
        self.assertFalse(app.running)
        self.assertEqual((app.cpu.pc, app.cpu.steps), (8, 1))
        app.step()
        self.assertEqual(app.cpu.pc, 6)
        app.breakpoints.clear()
        app.full_speed.set(False)
        app.speed.set(7)
        app.run()
        app.pause()
        self.assertEqual(app.cpu.steps, 9)
        self.assertIsNone(app.job)

    def test_virtual_scroll_and_lcd(self):
        app = self.app
        app.load(words(0xFE8F) * 8192, 'test.bin')
        app.root.update()
        self.assertLess(len(app.tree.get_children()), 256)
        for pos in (0.25, 0.75):
            app.tree.scroll_to('moveto', str(pos))
            app.root.update()
            self.assertAlmostEqual(app.tree.scroll.get()[0], pos, places=3)
        app.reveal(16382)
        app.breakpoint()
        app.reveal(0)
        app.reveal(16382)
        self.assertIn('bp', app.tree.item('16382','tags'))
        app.cpu.mem[0xf800] = 0x81
        app.cpu.mem[0xf80f] = 0xff
        app.cpu.mem[0xf810] = 0x40
        app.refresh()
        lcd = app.screen.image
        pitch = lcd.width() // 96
        self.assertEqual(lcd.get(0,0), lcd.get(pitch+1,pitch+1))
        self.assertNotEqual(lcd.get(0,0), lcd.get(0,pitch+1))

    def test_browse_export_play_and_stop(self):
        app = self.app
        code = words(0x8DF0, 6, 6, 0xF001, 6, 0xFE8F)
        app.load(code, 'test.bin', rom=True)
        app.browse.insert(0, '8')
        app.go_to()
        self.assertEqual(app.cpu.pc, 6)
        self.assertEqual(app.tree.selection(), ('8',))
        app.breakpoint()
        self.assertIn(8, app.breakpoints)
        app.show_pc()
        self.assertEqual(app.tree.selection(), ('6',))
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'out.asm'
            with patch('emulator.filedialog.asksaveasfilename', return_value=str(out)):
                app.export_asm()
            self.assertEqual(assemble(out.read_text())[0], code)
        app.macros.focus_entry()
        app.macros.saved.selection_set(app.macros.saved.get_children()[0])
        app.macros.run_saved()
        self.assertTrue(app.running)
        self.assertEqual(list(app.cpu.key_queue), parse_macro('11+22='))
        app.release_all()
        self.assertFalse(app.cpu.key_queue)
        app.reset()
        self.assertFalse(app.running)


if __name__ == '__main__':
    unittest.main()
