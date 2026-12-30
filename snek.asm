;; Compile Options : /Tc /Om 
;; Version Number  : Ver.3.10.7
;; File Name       : snek.c

	type (c) 
	model small, near
	$$NVARsnek segment data 2h #0h
	$$NINITVAR segment data 2h #0h
	$$NINITTAB segment table 2h any
	$$NCODsnek segment code 2h #0h
CVERSION 3.10.7
CFILE 0001H 00000055H "fxes.h"
CFILE 0000H 000000D6H "snek.c"

	rseg $$NCODsnek

_next_rand	:

;;static unsigned int next_rand(void) {

;;    unsigned int lsb = rng_state & 1u;
	l	er0,	NEAR _rng_state
	and	r0,	#01h
	and	r1,	#00h
	mov	er2,	er0

;;    rng_state >>= 1;
	l	er0,	NEAR _rng_state
	srlc	r0,	#01h
	srl	r1,	#01h
	st	er0,	NEAR _rng_state

;;    if (lsb) {
	mov	er2,	er2
	beq	_$L1

;;        rng_state ^= 0xB400u;
	xor	r1,	#0b4h
	st	er0,	NEAR _rng_state

;;    }
_$L1 :

;;    return rng_state;

;;}
	rt


_delay_loops	:

;;static void delay_loops(volatile unsigned int count) {
	push	fp
	mov	fp,	sp
	add	sp,	#-02
	push	er8
	mov	er8,	er0

;;    while (count--) {
_$L6 :
	mov	er2,	er8
	add	er8,	#-1
	st	er8,	-2[fp]
	mov	er2,	er2
	bne	_$L6

;;}
	pop	er8
	mov	sp,	fp
	pop	fp
	rt


_is_key_down	:

;;static unsigned char is_key_down(unsigned int key) {
	push	lr
	push	er8
	push	er4
	mov	er8,	er0

;;    unsigned char saved_ko = FX_KO_LOW;
	l	r0,	0f046h
	mov	r4,	r0

;;    FX_SELECT_KEY(key);
	mov	r1,	r9
	l	r0,	0f046h
	and	r0,	#080h
	or	r1,	r0
	st	r1,	0f046h

;;    delay_loops(12u); /* Allow hardware matrix lines to settle */
	mov	er0,	#12
	bl	_delay_loops

;;    pressed = FX_KEY_PRESSED(key);
	l	r2,	0f040h
	mov	r0,	r8
	mov	r1,	#00h
	and	r0,	r2
	and	r1,	#00h
	mov	r2,	#00h
	or	r0,	r1
	bne	_$M3
	mov	r2,	#01h
_$M3 :

;;    FX_KO_LOW = saved_ko;
	st	r4,	0f046h

;;    return pressed;
	mov	r0,	r2

;;}
	pop	er4
	pop	er8
	pop	pc


_draw_cell	:

;;static void draw_cell(unsigned char gx, unsigned char gy, unsigned char on) {
	push	fp
	mov	fp,	sp
	add	sp,	#-014
	push	xr8
	push	xr4
	push	bp
	mov	r9,	r1
	mov	r10,	r2

;;    unsigned int px = (unsigned int)gx * CELL_SIZE;
	mov	r1,	#00h
	add	er0,	er0
	mov	bp,	er0

;;    unsigned int py = (unsigned int)gy * CELL_SIZE;
	mov	r0,	r9
	mov	r1,	#00h
	add	er0,	er0
	st	er0,	-2[fp]
	mov	er2,	er0
	sllc	r3,	#04h
	sll	r2,	#04h
	mov	er0,	bp
	srlc	r0,	#03h
	srl	r1,	#03h
	mov	er4,	er2
	add	er4,	er0
	st	er2,	-6[fp]
	st	er0,	-8[fp]
	mov	er2,	bp
	and	r2,	#07h
	mov	r0,	#080h
	mov	r1,	#00h
	srlc	r0,	r2
	srl	r1,	r2
	mov	er6,	er0
	st	er0,	-4[fp]

;;    FX_WRITE_PIXEL(px,      py,      on);
	cmp	r10,	#00h
	beq	_$L14
	l	r2,	0f800h[er4]
	or	r2,	r0
	st	r2,	0f800h[er4]
	bal	_$L16
_$L14 :
	mov	r0,	r6
	xor	r0,	#0ffh
	l	r1,	0f800h[er4]
	and	r1,	r0
	st	r1,	0f800h[er4]
_$L16 :
	l	er6,	-4[fp]
	l	er0,	-6[fp]
	mov	er2,	er0
	l	er0,	-8[fp]
	st	er0,	-12[fp]
	mov	er0,	bp
	add	er0,	#1 
	st	er0,	-10[fp]
	mov	er0,	bp
	add	er0,	#1 
	srlc	r0,	#03h
	srl	r1,	#03h
	st	er0,	-14[fp]
	mov	er0,	bp
	add	er0,	#1 
	srlc	r0,	#03h
	srl	r1,	#03h
	add	er0,	er2
	mov	er4,	er0
	l	er0,	-10[fp]
	and	r0,	#07h
	mov	r2,	#080h
	mov	r3,	#00h
	srlc	r2,	r0
	srl	r3,	r0
	mov	bp,	er2

;;    FX_WRITE_PIXEL(px + 1u, py,      on);
	cmp	r10,	#00h
	beq	_$L21
	l	r2,	0f800h[er4]
	or	r2,	r12
	st	r2,	0f800h[er4]
	bal	_$L23
_$L21 :
	mov	r0,	r12
	xor	r0,	#0ffh
	l	r1,	0f800h[er4]
	and	r1,	r0
	st	r1,	0f800h[er4]
_$L23 :
	l	er0,	-2[fp]
	add	er0,	#1 
	sllc	r1,	#04h
	sll	r0,	#04h
	mov	er4,	er0
	l	er0,	-2[fp]
	add	er0,	#1 
	sllc	r1,	#04h
	sll	r0,	#04h
	l	er2,	-12[fp]
	add	er0,	er2
	mov	er2,	er0

;;    FX_WRITE_PIXEL(px,      py + 1u, on);
	cmp	r10,	#00h
	beq	_$L28
	l	r2,	0f800h[er0]
	or	r2,	r6
	st	r2,	0f800h[er0]
	bal	_$L30
_$L28 :
	mov	r0,	r6
	xor	r0,	#0ffh
	l	r1,	0f800h[er2]
	and	r1,	r0
	st	r1,	0f800h[er2]
_$L30 :
	l	er0,	-14[fp]
	add	er0,	er4
	mov	er2,	er0
	mov	er4,	bp

;;    FX_WRITE_PIXEL(px + 1u, py + 1u, on);
	cmp	r10,	#00h
	beq	_$L35
	l	r2,	0f800h[er0]
	or	r2,	r12
	st	r2,	0f800h[er0]
	bal	_$L37
_$L35 :
	mov	r0,	r4
	xor	r0,	#0ffh
	l	r1,	0f800h[er2]
	and	r1,	r0
	st	r1,	0f800h[er2]
_$L37 :

;;}
	pop	bp
	pop	xr4
	pop	xr8
	mov	sp,	fp
	pop	fp
	rt


_occupies_snake	:

;;static unsigned char occupies_snake(unsigned char x, unsigned char y) {
	push	er8
	push	er4
	mov	er8,	er0

;;    for (i = 0u; i < snake_len; ++i) {
	mov	er4,	#0 
	bal	_$L44
_$L41 :

;;        if (snake_x[i] == x && snake_y[i] == y) {
	l	r0,	NEAR _snake_x[er4]
	cmp	r0,	r8
	bne	_$L45
	l	r0,	NEAR _snake_y[er4]
	cmp	r0,	r9
	bne	_$L45

;;            return 1u;
	mov	r0,	#01h

;;}
_$L38 :
	pop	er4
	pop	er8
	rt

;;        }
_$L45 :

;;    for (i = 0u; i < snake_len; ++i) {
	add	er4,	#1 
_$L44 :
	l	er2,	NEAR _snake_len
	cmp	er4,	er2
	blt	_$L41

;;    return 0u;
	mov	r0,	#00h
	bal	_$L38


_spawn_food	:

;;static void spawn_food(void) {
	push	lr
	push	er4

;;    do {
_$L55 :

;;        fx = (unsigned char)(next_rand() % GRID_W);
	bl	_next_rand
	mov	er2,	er0
	mov	r0,	#030h
	div	er2,	r0
	mov	r5,	r0

;;        fy = (unsigned char)(next_rand() % GRID_H);
	bl	_next_rand
	and	r0,	#0fh
	mov	r4,	r0

;;    } while (occupies_snake(fx, fy));
	mov	r1,	r0
	mov	r0,	r5
	bl	_occupies_snake
	cmp	r0,	#00h
	bne	_$L55

;;    food_x = fx;
	st	r5,	NEAR _food_x

;;    food_y = fy;
	st	r4,	NEAR _food_y

;;    draw_cell(food_x, food_y, 1u);
	mov	r2,	#01h
	mov	r1,	r4
	mov	r0,	r5
	bl	_draw_cell

;;}
	pop	er4
	pop	pc


_init_game	:

;;static void init_game(void) {
	push	lr
	push	xr4

;;    FX_CLEAR_SCREEN();
	mov	er4,	#0 
_$L64 :
	mov	er6,	#0 
_$L70 :
	mov	er0,	er4
	sllc	r1,	#04h
	sll	r0,	#04h
	add	er0,	er6
	mov	r2,	#00h
	st	r2,	0f800h[er0]
	add	er6,	#1 
	cmp	r6,	#0ch
	cmpc	r7,	#00h
	blt	_$L70
	add	er4,	#1 
	cmp	r4,	#020h
	cmpc	r5,	#00h
	blt	_$L64

;;    snake_len = 4u;
	mov	er0,	#4 
	st	er0,	NEAR _snake_len

;;    cur_dir   = DIR_RIGHT;
	mov	r0,	#01h
	st	r0,	NEAR _cur_dir

;;    next_dir  = DIR_RIGHT;
	st	r0,	NEAR _next_dir

;;    for (i = 0u; i < snake_len; ++i) {
	mov	er4,	#0 
	bal	_$L79
_$L76 :

;;        snake_x[i] = (unsigned char)(12u - i);
	st	r0,	NEAR _snake_x[er4]

;;        snake_y[i] = GRID_H / 2u;
	mov	r2,	#08h
	st	r2,	NEAR _snake_y[er4]

;;        draw_cell(snake_x[i], snake_y[i], 1u);
	mov	r2,	#01h
	l	r1,	NEAR _snake_y[er4]
	bl	_draw_cell

;;    for (i = 0u; i < snake_len; ++i) {
	add	er4,	#1 
_$L79 :
	mov	r0,	#0ch
	sub	r0,	r4
	l	er2,	NEAR _snake_len
	cmp	er4,	er2
	blt	_$L76

;;    spawn_food();
	bl	_spawn_food

;;}
	pop	xr4
	pop	pc


_poll_input	:

;;static void poll_input(void) {
	push	lr

;;    next_rand(); /* Mix user polling timing into RNG */
	bl	_next_rand

;;    if (is_key_down(FX_KEY_UP) && cur_dir != DIR_DOWN) {
	mov	r0,	#080h
	mov	r1,	#04h
	bl	_is_key_down
	cmp	r0,	#00h
	beq	_$L81
	l	r0,	NEAR _cur_dir
	cmp	r0,	#02h
	beq	_$L81

;;        next_dir = DIR_UP;
	mov	r0,	#00h
	st	r0,	NEAR _next_dir

;;    } else if (is_key_down(FX_KEY_DOWN) && cur_dir != DIR_UP) {
	bal	_$L105
_$L81 :
	mov	r0,	#040h
	mov	r1,	#08h
	bl	_is_key_down
	cmp	r0,	#00h
	beq	_$L89
	l	r0,	NEAR _cur_dir
	beq	_$L89

;;        next_dir = DIR_DOWN;
	mov	r0,	#02h
	st	r0,	NEAR _next_dir

;;    } else if (is_key_down(FX_KEY_LEFT) && cur_dir != DIR_RIGHT) {
	bal	_$L105
_$L89 :
	mov	r0,	#040h
	mov	r1,	#04h
	bl	_is_key_down
	cmp	r0,	#00h
	beq	_$L97
	l	r0,	NEAR _cur_dir
	cmp	r0,	#01h
	beq	_$L97

;;        next_dir = DIR_LEFT;
	mov	r0,	#03h
	st	r0,	NEAR _next_dir

;;    } else if (is_key_down(FX_KEY_RIGHT) && cur_dir != DIR_LEFT) {
	bal	_$L105
_$L97 :
	mov	r0,	#080h
	mov	r1,	#08h
	bl	_is_key_down
	cmp	r0,	#00h
	beq	_$L105
	l	r0,	NEAR _cur_dir
	cmp	r0,	#03h
	beq	_$L105

;;        next_dir = DIR_RIGHT;
	mov	r0,	#01h
	st	r0,	NEAR _next_dir

;;    }
_$L105 :

;;}
	pop	pc


_flash_screen	:

;;static void flash_screen(void) {
	push	xr4

;;    for (y = 0u; y < FX_HEIGHT; ++y) {
	mov	er4,	#0 
_$L115 :

;;        for (x = 0u; x < 12u; ++x) {
	mov	er6,	#0 
_$L121 :

;;            FX_REG8(FX_VRAM + y * FX_STRIDE + x) ^= 0xFFu;
	mov	er0,	er4
	sllc	r1,	#04h
	sll	r0,	#04h
	add	er0,	er6
	l	r2,	0f800h[er0]
	xor	r2,	#0ffh
	st	r2,	0f800h[er0]

;;        for (x = 0u; x < 12u; ++x) {
	add	er6,	#1 
	cmp	r6,	#0ch
	cmpc	r7,	#00h
	blt	_$L121

;;    for (y = 0u; y < FX_HEIGHT; ++y) {
	add	er4,	#1 
	cmp	r4,	#020h
	cmpc	r5,	#00h
	blt	_$L115

;;}
	pop	xr4
	rt


_snake_main	:

;;void snake_main(void) {
	push	lr
	push	xr4
	push	bp
	push	er8

;;    init_game();
	bl	_init_game

;;    while (1) {
	bal	_$L126
_$L128 :

;;        for (i = 0u; i < 16u; ++i) {
	mov	er6,	#0 
_$L132 :

;;            poll_input();
	bl	_poll_input

;;            if (is_key_down(FX_KEY_AC)) {
	mov	r0,	#04h
	mov	r1,	#010h
	bl	_is_key_down
	cmp	r0,	#00h
	bne	_$L125

;;            delay_loops(280u);
	mov	r0,	#018h
	mov	r1,	#01h
	bl	_delay_loops

;;        for (i = 0u; i < 16u; ++i) {
	add	er6,	#1 
	cmp	r6,	#010h
	cmpc	r7,	#00h
	blt	_$L132

;;        cur_dir = next_dir;
	l	r0,	NEAR _next_dir
	st	r0,	NEAR _cur_dir

;;        head_x = snake_x[0];
	l	r0,	NEAR _snake_x
	mov	r5,	r0

;;        head_y = snake_y[0];
	l	r0,	NEAR _snake_y
	mov	r4,	r0

;;        if (cur_dir == DIR_UP) {
	l	r0,	NEAR _next_dir
	beq	_$M11
	b	_$L138
_$M11 :

;;            if (head_y == 0u) goto game_over;
	cmp	r4,	#00h
	bne	_$L140

;;    game_over:
_$L142 :

;;        flash_screen();
	bl	_flash_screen

;;        delay_loops(5000u);
	mov	r0,	#088h
	mov	r1,	#013h
	bl	_delay_loops

;;        flash_screen();
	bl	_flash_screen

;;        }
_$L198 :

;;        while (!is_key_down(FX_KEY_EQ)) {
	mov	r0,	#01h
	mov	r1,	#040h
	bl	_is_key_down
	cmp	r0,	#00h
	bne	_$L191

;;            if (is_key_down(FX_KEY_AC)) {
	mov	r0,	#04h
	mov	r1,	#010h
	bl	_is_key_down
	cmp	r0,	#00h
	bne	_$L125

;;            next_rand();
	bl	_next_rand

;;        }
	bal	_$L198
_$L191 :

;;        init_game();
	bl	_init_game

;;    }
_$L126 :

;;    while (1) {
	bal	_$L128

;;}
_$L125 :
	pop	er8
	pop	bp
	pop	xr4
	pop	pc

;;            if (head_y == 0u) goto game_over;
_$L140 :

;;            head_y--;
	add	r4,	#0ffh

;;            if (head_x >= GRID_W) goto game_over;
_$L156 :

;;        for (i = 0u; i < snake_len - 1u; ++i) {
	mov	er6,	#0 
	bal	_$L163
_$L160 :

;;            if (snake_x[i] == head_x && snake_y[i] == head_y) {
	l	r0,	NEAR _snake_x[er6]
	cmp	r0,	r5
	bne	_$L164
	l	r0,	NEAR _snake_y[er6]
	cmp	r0,	r4
	beq	_$L142

;;            }
_$L164 :

;;        for (i = 0u; i < snake_len - 1u; ++i) {
	add	er6,	#1 
_$L163 :
	l	er0,	NEAR _snake_len
	add	er0,	#-1
	mov	bp,	er0

;;        for (i = 0u; i < snake_len - 1u; ++i) {
	cmp	er6,	er0
	blt	_$L160

;;        ate_food = (head_x == food_x && head_y == food_y) ? 1u : 0u;
	l	r0,	NEAR _food_x
	cmp	r0,	r5
	bne	_$L171
	l	r0,	NEAR _food_y
	cmp	r0,	r4
	bne	_$L171
	mov	er0,	#1 
	bal	_$L178
_$L171 :
	mov	er0,	#0 
_$L178 :
	mov	r9,	r0

;;        tail_x = snake_x[snake_len - 1u];
	l	er0,	NEAR _snake_len
	l	r0,	NEAR _snake_x-01h[er0]
	mov	r3,	r0

;;        tail_y = snake_y[snake_len - 1u];
	l	er0,	NEAR _snake_len
	l	r8,	NEAR _snake_y-01h[er0]

;;        for (i = snake_len - 1u; i > 0u; --i) {
	mov	er6,	bp
	bal	_$L199
_$L181 :

;;            snake_x[i] = snake_x[i - 1u];
	l	r2,	NEAR _snake_x-01h[er6]
	st	r2,	NEAR _snake_x[er6]

;;            snake_y[i] = snake_y[i - 1u];
	l	r2,	NEAR _snake_y-01h[er6]
	st	r2,	NEAR _snake_y[er6]

;;        for (i = snake_len - 1u; i > 0u; --i) {
	add	er0,	#-1
	mov	er6,	er0
_$L199 :

;;        for (i = snake_len - 1u; i > 0u; --i) {
	mov	er0,	er6
	cmp	r6,	#00h
	cmpc	r7,	#00h
	bgt	_$L181

;;        snake_x[0] = head_x;
	st	r5,	NEAR _snake_x

;;        snake_y[0] = head_y;
	st	r4,	NEAR _snake_y

;;        if (ate_food) {
	cmp	r9,	#00h
	beq	_$L185

;;            if (snake_len < MAX_SNAKE) {
	l	er0,	NEAR _snake_len
	cmp	r0,	#0a0h
	cmpc	r1,	#00h
	bge	_$L187

;;                snake_x[snake_len] = tail_x;
	st	r3,	NEAR _snake_x[er0]

;;                snake_y[snake_len] = tail_y;
	st	r8,	NEAR _snake_y[er0]

;;                snake_len++;
	add	er0,	#1 
	st	er0,	NEAR _snake_len

;;            }
_$L187 :

;;            draw_cell(head_x, head_y, 1u);
	mov	r2,	#01h
	mov	r1,	r4
	mov	r0,	r5
	bl	_draw_cell

;;            spawn_food();
	bl	_spawn_food

;;        } else {
	bal	_$L189
_$L185 :

;;            draw_cell(tail_x, tail_y, 0u);
	mov	r2,	#00h
	mov	r1,	r8
	mov	r0,	r3
	bl	_draw_cell

;;            draw_cell(head_x, head_y, 1u);
	mov	r2,	#01h
	mov	r1,	r4
	mov	r0,	r5
	bl	_draw_cell

;;        }
_$L189 :

;;        continue;
	b	_$L126

;;        } else if (cur_dir == DIR_DOWN) {
_$L138 :
	l	r0,	NEAR _cur_dir
	cmp	r0,	#02h
	bne	_$L144

;;            head_y++;
	add	r4,	#01h

;;            if (head_y >= GRID_H) goto game_over;
	cmp	r4,	#010h
	blt	_$M12
	b	_$L142
_$M12 :

;;        } else if (cur_dir == DIR_LEFT) {
	b	_$L156
_$L144 :
	cmp	r0,	#03h
	bne	_$L149

;;            if (head_x == 0u) goto game_over;
	cmp	r5,	#00h
	bne	_$M13
	b	_$L142
_$M13 :

;;            head_x--;
	add	r5,	#0ffh

;;        } else if (cur_dir == DIR_RIGHT) {
	b	_$L156
_$L149 :
	cmp	r0,	#01h
	beq	_$M14
	b	_$L156
_$M14 :

;;            head_x++;
	add	r5,	#01h

;;            if (head_x >= GRID_W) goto game_over;
	cmp	r5,	#030h
	bge	_$M15
	b	_$L156
_$M15 :
	b	_$L142

	public _snake_main
	extrn code near : _main

	rseg $$NINITTAB
	dw	0ace1h

	rseg $$NINITVAR
_rng_state :
	ds	02h

	rseg $$NVARsnek
_next_dir :
	ds	01h
_food_x :
	ds	01h
_food_y :
	ds	01h
	align
_snake_len :
	ds	02h
_snake_x :
	ds	0a0h
_snake_y :
	ds	0a0h
_cur_dir :
	ds	01h

	end
