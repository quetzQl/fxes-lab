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

/* ES/ES+ keyboard map from https://casiocalc.wikidot.com/keyboard
 * Packed key = KO mask in high byte, active-low KI mask in low byte.
 * Select one column, allow hardware to settle, then test its row.
 * Selection preserves KO bit 7. Save/restore KO when sharing the keyboard.
 */
#define FX_KI_LOW() FX_REG8(0xF040u)
#define FX_KI_HIGH() FX_REG8(0xF041u)
#define FX_KO_LOW FX_REG8(0xF046u)
#define FX_KO_HIGH FX_REG8(0xF047u)
#define FX_READ_KEYS_RAW() FX_KI_LOW()
#define FX_SELECT_KEY(k) (FX_KO_LOW = (unsigned char)((FX_KO_LOW & 0x80u) | ((unsigned int)(k) >> 8)))
#define FX_KEY_PRESSED(k) ((FX_KI_LOW() & (unsigned char)(k)) == 0u)
#define FX_KEY_SHIFT 0x0180u
#define FX_KEY_ALPHA 0x0280u
#define FX_KEY_UP 0x0480u
#define FX_KEY_RIGHT 0x0880u
#define FX_KEY_MODE 0x1080u
#define FX_KEY_CALC 0x0140u
#define FX_KEY_INTEGRAL 0x0240u
#define FX_KEY_LEFT 0x0440u
#define FX_KEY_DOWN 0x0840u
#define FX_KEY_RECIP 0x1040u
#define FX_KEY_LOGBASE 0x2040u
#define FX_KEY_FRAC 0x0120u
#define FX_KEY_SQRT 0x0220u
#define FX_KEY_SQUARE 0x0420u
#define FX_KEY_POWER 0x0820u
#define FX_KEY_LOG 0x1020u
#define FX_KEY_LN 0x2020u
#define FX_KEY_NEG 0x0110u
#define FX_KEY_DMS 0x0210u
#define FX_KEY_HYP 0x0410u
#define FX_KEY_SIN 0x0810u
#define FX_KEY_COS 0x1010u
#define FX_KEY_TAN 0x2010u
#define FX_KEY_0 0x4010u
#define FX_KEY_RCL 0x0108u
#define FX_KEY_ENG 0x0208u
#define FX_KEY_LPAREN 0x0408u
#define FX_KEY_RPAREN 0x0808u
#define FX_KEY_SD 0x1008u
#define FX_KEY_MPLUS 0x2008u
#define FX_KEY_DOT 0x4008u
#define FX_KEY_7 0x0104u
#define FX_KEY_8 0x0204u
#define FX_KEY_9 0x0404u
#define FX_KEY_DEL 0x0804u
#define FX_KEY_AC 0x1004u
#define FX_KEY_EXP 0x4004u
#define FX_KEY_4 0x0102u
#define FX_KEY_5 0x0202u
#define FX_KEY_6 0x0402u
#define FX_KEY_MUL 0x0802u
#define FX_KEY_DIV 0x1002u
#define FX_KEY_ANS 0x4002u
#define FX_KEY_1 0x0101u
#define FX_KEY_2 0x0201u
#define FX_KEY_3 0x0401u
#define FX_KEY_PLUS 0x0801u
#define FX_KEY_MINUS 0x1001u
#define FX_KEY_EQ 0x4001u
#endif
