type (c)
model small, near
$$NCODpong segment code 2h #0h
STACKSEG 0400h
CVERSION 3.10.7
CFILE 0000H 0000002EH "pong.c"
rseg $$NCODpong
_main :
mov r2,#00h
bal _$L24
_$L3 :
mov r0,r2
extbw er0
mov er2,er0
srlc r2,#04h
sra r3,#04h
add r2,#010h
addc r3,#0f8h
mov er8,er2
and r0,#0fh
and r1,#00h
add r0,#01bh
addc r1,#0f8h
mov bp,er0
mov r6,#00h
bal _$L10
_$L7 :
mov r0,r6
extbw er0
mov er2,er0
add er2,er8
mov r4,#040h
st r4,[er2]
add er0,bp
mov r2,#02h
st r2,[er0]
add r6,#010h
_$L10 :
bal _$L7
_$L24 :
bal _$L3
public _main
extrn code : $$start_up
cseg #00h at 02h
dw $$start_up
end
