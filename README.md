# fxES Lab · U8 Lab v0.2

A Python simulator for nX-U8/100 programs with a two-pass assembler, a [BIN and ROM disassembler](#disassemble-a-bin-or-rom) and [calculator input macros](#fast-input-and-saved-macros). Inspect registers and memory, set breakpoints and watch writes to a simulated 96 × 32 display.

## Resources

[fxES+ Pocket Technical Reference](resources/fxES_A6_booklet.pdf) · A6 PDF, 40 pages

See pages 3–4 for memory and the VRAM row table, 6–9 for byte mappings and 10–39 for CPU architecture and opcodes. For the simulator’s current keyboard controls, see [Keyboard preview](#keyboard-preview) below.

To print, select booklet mode on A5 paper, double-sided with left binding. Fold the 10 sheets in half for A6 pages.

## Run the Pong example

Download and extract the repository or clone it. Keep `emulator.py`, `calculator.py`, `disassembler.py`, `keypad.py`, `opcodes.csv` and the examples together. Use Python 3.10 or newer with Tkinter. No pip packages are required.

On Windows, open a terminal in the project folder and run

```sh
py -3 emulator.py
```

On Linux or macOS, use `python3 emulator.py`. Select **Pong** and press **F5**. The simulator assembles `pong.asm` in memory and draws two paddles. This example demonstrates display writes and has no game controls.

- **F8** pauses execution. **F7** steps one instruction.
- Double-click a disassembly row to toggle a breakpoint. **F5** resumes.
- Enter a hexadecimal address such as `F810` in the **Memory** tab to check display data.

## Execution speed

**Full speed** is on by default. The CPU reuses decoded instructions and checks breakpoints on every step. The LCD updates up to 30 times a second. Register and disassembly views update less frequently during a run and refresh when you pause. Speed depends on your computer and the program.

Turn **Full speed** off to use the paced **Batch** control. Smaller batches slow down games and make it easier to watch a loop. If a program runs too fast, try a batch of 256 and increase it gradually.

## Boot a calculator ROM

Choose **Open ROM**, select your own firmware dump and press **F5**. Wait for the calculator cursor, then click **1**, **+**, **2**, **=** once each. Each click queues a press and release. In paced mode, switching from a raw program to a ROM sets Batch to 4096. No firmware is bundled.

The first two little-endian words supply the initial stack pointer and reset PC. Starting at zero can send execution into text or tables. **Open BIN** and **Open ASM / C** prompt when they detect likely firmware. Choose **Yes** to use the vectors or **No** to run a raw program at zero.

## Disassemble a BIN or ROM

1. Choose **Open ROM** for calculator firmware or **Open BIN** for a raw program. The **Disassembly** tab shows file offsets, original bytes and decoded operands immediately, even if the simulator cannot execute the code.
2. Enter an even hexadecimal byte offset in **Address** and press **Go** to browse without moving the CPU. **Show PC** returns to the running instruction and turns **Follow PC** back on.
3. Choose **Export ASM** for the full image with branch labels, addresses and byte comments. The suggested `-disasm.asm` suffix keeps the original binary separate when you rebuild with **Open ASM / C**.

You can also export from a terminal without Tkinter. Use a new output filename. Omit `-o` to print the listing.

```sh
python disassembler.py calculator.bin --rom -o calculator-disasm.asm
python disassembler.py program.bin --raw -o program-disasm.asm
```

With neither flag, the tool checks for ES Plus vectors in 64 or 128 KiB files. ROM mode marks the initial SP, reset PC and BRK PC and keeps relative branches within their segment. The linear scan can interpret embedded data as instructions. Unknown words, incomplete instructions and trailing bytes are retained as `DW` or `DB`. The export uses fxES Lab syntax, including `DSR_PREFIX`.

## Fast input and saved macros

Open a ROM, press **F6**, type or paste `AC 12.5*4=` and press **Enter**. **Send & run** starts the CPU if paused and adds the keys to the queue. A macro sends individual key presses in order, just like the on-screen keypad.

| Type | Keys sent |
| --- | --- |
| `11+22=` | `1 1 PLUS 2 2 EQ` |
| `(8-2)×3=` | `LPAREN 8 MINUS 2 RPAREN MUL 3 EQ` |
| `SHIFT SIN 1 ) =` | `SHIFT SIN 1 RPAREN EQ` |
| `UP RIGHT DEL` | Three navigation and editing keys |

Use the keypad names in any case. Separate names with spaces or commas. Digits, `+ - * / ^ ( ) . =`, `× ÷ − √` and arrow symbols work directly. Use `NEG` for the negative-sign key. An invalid sequence queues nothing.

- Enter a name and click **Save macro**. Double-click a saved row to replay it. **Edit** loads it into the input field. Saved sequences live in `~/.fxes-lab/macros.json`.
- **F8** pauses input and execution. **F5** resumes. **Stop input** or **Release all** clears pending and held keys. Reset and loading another image also clear the queue.
- ROM playback waits for the keypad and preserves the release gap between repeated presses. Raw programs receive taps when they read the selected keyboard column at `F040`. A program that never scans the requested key leaves it queued.

## Start at a different PC

Load a program first. Enter an even hexadecimal byte offset such as `0004`, `0x04` or `04h`. Assembly builds also accept labels such as `_snake_main`. Numeric offsets are relative to the start of the loaded code image.

- **Set start PC** or Enter resets registers and data memory and pauses at the requested address. **Reset** reuses it until a new image loads.
- **Start at selected row** does the same for the selected disassembly row.
- **Jump only** pauses and changes PC while retaining registers, memory, history and the saved reset address.
- **F5** runs from the current PC, stepping past a breakpoint at that PC once. **F7** steps once.

You can start at any complete aligned word, even inside a longer instruction. The simulator does not relocate code or initialize skipped setup. Start Snake at 0000 for normal gameplay so the generated startup code initializes RAM and sets up its return address.

## Load your own program

**Open BIN** loads a raw little-endian image at code address zero. **Open ASM / C** assembles a source file and overwrites the corresponding `.bin` beside it. C input requires CCU8 on PATH and runs `ccu8 /T c /Om filename.c`. The assembler skips the trailing CSEG startup section and cannot link external symbols.

The assembler, disassembler and simulator share `opcodes.csv`. Exported assembly uses `SHORT` for compact BP or FP offsets, as in `L R3, SHORT -2[FP]`. Existing source keeps its original encoding. The optional `fxes.h` header provides experimental pixel and raw keyboard macros for C programs.

## Check the installation

Run `python emulator.py --test` to check the display demo, the original Pong binary checksum, simulated Pong execution, a memory load/store round trip and synthetic ROM startup. The checksum applies to the unmodified example. Run `python -m unittest -v` for the disassembler, byte preservation, input timing, saved macros and desktop controls. The desktop test skips automatically when no display is available.

## Limits

ROM support is experimental. One 128 KiB ES Plus image booted and evaluated 1 + 2 in a headless test. The simulator implements only part of the instruction set and approximates timers, standby and wake events. Other images and calculator functions may stop or behave differently. Raw KI injection overrides the low matrix byte until a key is selected or all keys are released. Physical fx-991ES PLUS 2nd Edition compatibility remains unverified.

## Keyboard preview

The clickable keypad follows the fx-570ES PLUS 2nd edition layout. The round **ON** button starts or resumes execution like **F5**. Hover over any other key to see its macro name. The gold Shift and pink Alpha labels show the physical key legends. The loaded firmware determines what each combination does.

The [ES/ES+ keyboard diagram](https://casiocalc.wikidot.com/keyboard) maps 49 keys. In raw program mode, click any button to latch it, then click again to release. For momentary arrows, click the LCD and hold a direction. Release all clears the raw override and held keys. Pong only draws the paddles.

To test without a program, pause, edit F046 to 04, then click UP. KI should change from FF to 7F. LEFT alone gives BF. Both give 3F. Selecting multiple columns combines the inputs. The simulator models ideal switches without ghosting, scan delays or board identification pins.

In C, select a column before testing a key. Other keys in the same row share its input bit. This example assumes the simulated response is immediate.

```c
unsigned char saved = FX_KO_LOW;
FX_SELECT_KEY(FX_KEY_UP);
if (FX_KEY_PRESSED(FX_KEY_UP)) FX_SET_PIXEL(10, 10);
FX_KO_LOW = saved;
```

Hardware settling time and fx-991ES PLUS 2nd Edition compatibility have not been tested. The header uses the original small-model address assumptions.


## Snake example

Choose **Open ASM / C** and select [snek.asm](snek.asm). This creates and loads `snek.bin`. For the original game speed, turn off **Full speed**, set Batch to 4096 and press F5. Click the LCD to use the arrow keys. Hold a direction through the next move. AC exits the program. Release all and Reset before starting again.

This build supports small-model calls, control-register lists, stack frames, CMPC, DIV and simple CCU8 NEAR data blocks. For data-bearing programs, the simulator allocates static data at 0x8000 and emits startup instructions for the initialization table and the entry call. It selects a defined _main or a single public function. This is a limited simulator convention, not a general linker or a physical calculator image.
