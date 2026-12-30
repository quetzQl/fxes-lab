#ifndef FXES_H
#define FXES_H

/* Experimental ES PLUS hardware definitions; verify on target firmware.
 * Assumes CCU8 small/near model with 16-bit data addresses.
 * Coordinates must satisfy 0 <= x < 96, 0 <= y < 32.
 * Pixel macros may evaluate x and y more than once.
 */
#define FX_WIDTH 96u
#define FX_HEIGHT 32u
#define FX_STRIDE 16u
#define FX_VRAM 0xF800u
#define FX_REG8(a) (*(volatile unsigned char *)(a))
#define FX_PIXEL_BYTE(x,y) FX_REG8(FX_VRAM + (unsigned int)(y)*FX_STRIDE + ((unsigned int)(x)>>3))
#define FX_PIXEL_MASK(x) ((unsigned char)(0x80u >> ((unsigned int)(x)&7u)))
#define FX_SET_PIXEL(x,y) (FX_PIXEL_BYTE(x,y) |= FX_PIXEL_MASK(x))
#define FX_CLEAR_PIXEL(x,y) (FX_PIXEL_BYTE(x,y) &= (unsigned char)~FX_PIXEL_MASK(x))
#define FX_TOGGLE_PIXEL(x,y) (FX_PIXEL_BYTE(x,y) ^= FX_PIXEL_MASK(x))
#define FX_GET_PIXEL(x,y) ((FX_PIXEL_BYTE(x,y) & FX_PIXEL_MASK(x)) != 0u)
#define FX_WRITE_PIXEL(x,y,v) do { if (v) { FX_SET_PIXEL(x,y); } else { FX_CLEAR_PIXEL(x,y); } } while (0)
#define FX_CLEAR_SCREEN() do { unsigned int fx_i_; for (fx_i_=0; fx_i_<FX_HEIGHT; ++fx_i_) { unsigned int fx_j_; for (fx_j_=0; fx_j_<12u; ++fx_j_) FX_REG8(FX_VRAM+fx_i_*FX_STRIDE+fx_j_)=0u; } } while (0)

/* Raw keyboard matrix access only. Polarity, scan masks, timing and
 * key positions must be established for the actual calculator.
 * Do not assume these are ASCII or decoded key codes.
 */
#define FX_KI_LOW() FX_REG8(0xF040u)
#define FX_KI_HIGH() FX_REG8(0xF041u)
#define FX_KO_LOW FX_REG8(0xF046u)
#define FX_KO_HIGH FX_REG8(0xF047u)
#define FX_READ_KEYS_RAW() FX_KI_LOW()

#endif
