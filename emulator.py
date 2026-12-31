import tkinter as tk
from tkinter import filedialog, messagebox, ttk, simpledialog
from collections import deque
import subprocess
import re, struct, hashlib
from functools import lru_cache
from pathlib import Path
import csv, sys
ROOT=Path(__file__).parent
ROWS=list(csv.DictReader(open(ROOT/'opcodes.csv',encoding='utf-8-sig')))
# Integrated two-pass assembler uses the original opcode order.
ASM_ROWS = ROWS.copy()

class AsmError(ValueError): pass

def number(s,labels):
 s=s.strip().upper()
 if s in labels:return labels[s]
 expr=re.fullmatch(r'([\w.$]+)\s*([+-])\s*(\w+)',s)
 if expr:
  return number(expr[1],labels)+(1 if expr[2]=='+' else -1)*number(expr[3],labels)
 if re.fullmatch(r'[+-]?[0-9A-F]+H',s):return int(s[:-1],16)
 if re.fullmatch(r'[+-]?\d+',s):return int(s,10)
 if re.fullmatch(r'[+-]?0X[0-9A-F]+',s):return int(s,16)
 raise AsmError('unknown number or symbol '+s)
def bounded(v,b,signed=False,raw=False):
 lo=-(1<<(b-1)) if signed or raw else 0;hi=(1<<(b-1))-1 if signed else (1<<b)-1
 if not lo<=v<=hi:raise AsmError(f'{v} outside {b}-bit range {lo}..{hi}')
 return v&((1<<b)-1)
def match(t,a,labels,pc,probe):
 a=a.upper(); val=lambda s: 0 if probe else number(s,labels)
 if t in ('[EA]','[EA+]','SP','PSW','EPSW','ECSR','ELR'):return {} if a==t else None
 if t in ('Rn','Rm','Rd','ERn','ERm','XRn','QRn','CRn','CRm','CERn','CERm','CXRn','CXRm','CQRn','CQRm'):
  prefix=t[:-1]; a={'BP':'ER12','FP':'ER14'}.get(a,a); m=re.fullmatch(prefix+r'(\d+)',a)
  if not m:return None
  v=int(m[1]); align=8 if 'QR' in prefix else 4 if 'XR' in prefix else 2 if 'ER' in prefix else 1
  if v>15 or v%align:raise AsmError('invalid register '+a)
  return {t[-1]:v//align}
 if t.startswith('#'):
  if not a.startswith('#'):return None
  b={'#imm8':8,'#imm7':7,'#width':3,'#signed8':8,'#unsigned8':8,'#snum':6}.get(t)
  if b is None:return None
  return {'w' if t=='#width' else 'i':bounded(val(a[1:]),b,signed=t in ('#imm7','#signed8'),raw=t=='#imm8')}
 if t=='[ERm]':
  m=re.fullmatch(r'\[(ER\d+|BP|FP)\]',a);return match('ERm',m[1],labels,pc,probe) if m else None
 if t.startswith('Disp'):
  m=re.fullmatch(r'(.+)\[(ER\d+|BP|FP)\]',a)
  if not m:return None
  if t=='Disp16[ERm]':
   r=match('ERm',m[2],labels,pc,probe);return dict(r,D=bounded(val(m[1]),16,raw=True)) if r is not None else None
  if m[2]!=t[t.index('[')+1:-1]:return None
  return {'D':bounded(val(m[1]),6,signed=True)}
 if t=='Radr':
  if a.startswith(('#','[')):return None
  d=0 if probe else val(a)-pc-2
  if d%2:raise AsmError('unaligned branch target')
  return {'r':bounded(d//2,8,signed=True)}
 if t in ('Dadr','Cadr'):
  if re.search(r'[\[\]#]',a) or re.fullmatch(r'(?:C?[EXQ]?R\d+|BP|FP|SP|EA|PSW|EPSW|ECSR|ELR)',a):return None
  if t=='Dadr':return {'D':bounded(val(a),16)}
  v=bounded(val(a),20);return {'g':v>>16,'C':v&65535}
 return None

CONTROL = {'PUSH': {'ELR':2,'EPSW':4,'LR':8,'EA':1},
           'POP': {'EA':1,'LR':8,'PSW':4,'PC':2}}

def encode(op,args,labels,pc,probe=False):
 if op in CONTROL:
  names=[x.upper() for x in args]
  if any(x in CONTROL[op] for x in names):
   if len(set(names))!=len(names) or any(x not in CONTROL[op] for x in names):
    raise AsmError('invalid control register list')
   bits=sum(CONTROL[op][x] for x in names)
   return struct.pack('<H',(0xF0CE if op=='PUSH' else 0xF08E) | (bits<<8))
 op={'LD':'L'}.get(op,op);errors=[]
 for row in ASM_ROWS:
  if row['mnemonic']!=op:continue
  ts=[row[k] for k in ('operand1','operand2') if row[k]]
  if len(ts)!=len(args):continue
  try:
   fields={}
   for t,a in zip(ts,args):
    f=match(t,a,labels,pc,probe)
    if f is None:break
    fields.update(f)
   else:
    words=[]
    for key in ('word1_pattern','word2_pattern'):
     p=row[key].replace('_','')
     if not p:continue
     counts={c:p.count(c) for c in set(p)-{'0','1'}};w=0
     for c in p:
      if c in '01':bit=int(c)
      else:
       if c not in fields:raise AsmError('unsupported field '+c)
       counts[c]-=1;bit=(fields[c]>>(counts[c]%3 if op=='EXTBW' and c=='n' else counts[c]))&1
      w=(w<<1)|bit
     words.append(w)
    return struct.pack('<'+'H'*len(words),*words)
  except AsmError as e:errors.append(str(e))
 raise AsmError(f'{op} {", ".join(args)}: '+('; '.join(dict.fromkeys(errors)) or 'unsupported operand form'))

def layout(source):
 # Small-model CCU8 data blocks live in simulated data space only.
 lines=source.splitlines()
 symbols={}
 section=''
 data=0x8000
 init=[]
 initialized=[]
 for i,raw in enumerate(lines):
  text=raw.split(';',1)[0].strip().upper()
  if not text: continue
  if text.startswith('RSEG ' ) or text.startswith('RSEG\t'):
   section=text.split()[1]
   continue
  if section.startswith(('$$NVAR','$$NINIT')) and text!='END':
   lines[i]=''
   if text.endswith(':'):
    name=text[:-1].strip()
    if name in symbols: raise AsmError(f'line {i+1}: duplicate data label')
    symbols[name]=data
   elif text=='ALIGN': data+=data%2
   elif text.startswith('DS') and section!='$$NINITTAB':
    count=bounded(number(text[2:],symbols),16)
    if section=='$$NINITVAR': initialized.extend(range(data,data+count))
    data+=count
    if data>0x8dfe: raise AsmError('data exceeds simulated RAM')
   elif section=='$$NINITTAB' and text[:2] in ('DW','DB'):
    size=2 if text[:2]=='DW' else 1
    for part in text[2:].split(','):
     init.extend(bounded(number(part,symbols),8*size,raw=True).to_bytes(size,'little'))
   else: raise AsmError(f'line {i+1}: unsupported data directive {text}')
 if len(init)!=len(initialized):raise AsmError('initializer size differs from allocated data')
 entry=None
 for name in ('_MAIN',):
  if any(re.match(r'^\s*'+name+r'\s*:',line,re.I) for line in lines):
   entry=name
   break
 if not entry:
  public=[x.split()[1] for x in lines if re.match(r'^\s*public\s+\w+',x,re.I)]
  if len(public)==1 and symbols: entry=public[0]
 start=[]
 for addr,byte in zip(initialized,init):
  start.extend([f'mov r0,#{byte}',f'st r0,{addr}'])
 if start: start.append('mov r0,#0')
 if entry and symbols:
  start.extend(['bl '+entry,'b $$LAB_EXIT'])
  lines.append('$$LAB_EXIT:')
 return start,lines,symbols

def assemble(source):
 labels={};items=[];pc=0;skipped=[];trailer=False
 start,lines,labels=layout(source)
 for line,raw in enumerate(start+lines,1-len(start)):
  s=raw.split(';',1)[0].strip()
  if not s:continue
  if re.match(r'(?i)^cseg\b',s):trailer=True;skipped.append((line,s));continue
  if trailer:
   skipped.append((line,s));continue
  if re.match(r'(?i)^(type|model|stackseg|cversion|cfile|rseg|public|extrn|end)\b',s) or re.match(r'(?i)^\S+\s+segment\b',s):skipped.append((line,s));continue
  m=re.match(r'^([\w.$]+)\s*:\s*(.*)$',s)
  if m:
   k=m[1].upper()
   if k in labels:raise AsmError(f'line {line}: duplicate label {k}')
   labels[k]=pc;s=m[2].strip()
   if not s:continue
  parts=s.split(None,1);op=parts[0].upper();args=[re.sub(r'(?i)^near\s+','',a.strip()) for a in parts[1].split(',')] if len(parts)>1 else []
  try:b=encode(op,args,labels,pc,True)
  except AsmError as e:raise AsmError(f'line {line}: {e}') from e
  items.append((line,pc,op,args,s,len(b)));pc+=len(b)
 out=bytearray();listing=[]
 for line,pc,op,args,s,size in items:
  try:b=encode(op,args,labels,pc)
  except AsmError as e:raise AsmError(f'line {line}: {e}') from e
  if len(b)!=size:raise AsmError(f'line {line}: instruction size changed')
  out.extend(b);listing.append(f'{pc:04X}  {b.hex(" ").upper():12} {s}')
 return bytes(out),'\n'.join(listing)+'\n\nSymbols:\n'+'\n'.join(f'{k} = {v:04X}' for k,v in labels.items())+'\n\nOmitted metadata / startup section:\n'+'\n'.join(f'{n}: {s}' for n,s in skipped)+'\n'


def pong_image():
    return assemble((ROOT / 'pong.asm').read_text(encoding='utf-8-sig'))

# Decode more specific patterns first.
ROWS.sort(key=lambda r:int(r['word1_mask'],16).bit_count(),reverse=True)
def signed(x,n): return x-(1<<n) if x&(1<<(n-1)) else x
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

@lru_cache(maxsize=65536)
def lookup(word):
 for row in ROWS:
  if word & int(row['word1_mask'],16) != int(row['word1_value'],16):continue
  if row['mnemonic']=='EXTBW' and ((word>>8)&15)!=((word>>4)&15)+1:continue
  return row
 return None

class CPU:
 def __init__(self,code=b'',rom=False):
  self.code=code; self.r=[0]*16; self.mem=bytearray(65536); self.pc=0; self.sp=0x8dfe; self.c=self.z=self.s=self.ov=self.hc=0; self.steps=0; self.ea=0
  self.lr=self.elr=self.epsw=self.mie=self.level=0
  self.rom=rom
  self.dsr=0
  self.prefix=None
  if rom:
   if len(code)<6:raise ValueError('Missing ROM reset vectors')
   self.sp,self.pc=struct.unpack_from('<HH',code)
   if self.pc<6 or self.pc%2 or self.pc+2>len(code):raise ValueError(f'Invalid reset PC {self.pc:04X}')
   size=min(0x8000,len(code))
   self.mem[:size]=code[:size]
  self.key_queue=deque()
  self.key_ticks=0
  self.standby=False
  self.held=set()
  self.latched=set()
  self.raw_ki=None
  self.scan()
 def scan(self):
  value=255
  for key in self.held | self.latched:
   col,row=KEYS[key]
   if self.mem[0xF046] & col:
    value &= ~row
  self.mem[0xF040]=value if self.raw_ki is None else self.raw_ki
  return self.mem[0xF040]
 def wake(self):
  # Approximate standby intervals. Hold each button through the scan/debounce
  # cycle, then provide a release gap before accepting another queued key.
  self.standby=False
  if self.key_ticks:
   self.key_ticks-=1
   if self.key_ticks==20:self.latched.clear()
  if not self.key_ticks and self.key_queue:
   self.latched={self.key_queue.popleft()}
   self.key_ticks=44
  if self.mem[0xf042] & ~self.scan():self.mem[0xf014]|=2

 def get(self,n,w=8): return sum(self.r[n+i]<<(8*i) for i in range(w//8))
 def put(self,n,v,w=8):
  for i in range(w//8):self.r[n+i]=(v>>(8*i))&255
 def flags(self,v,w,chain=False): self.z=int(v==0 and (not chain or self.z)); self.s=(v>>(w-1))&1
 def stack(self,size,value=None):
  slot=max(2,size)
  if value is None:
   value=sum(self.mem[(self.sp+i)&65535]<<(8*i) for i in range(size))
   self.sp=(self.sp+slot)&65535
   return value
  self.sp=(self.sp-slot)&65535
  for i in range(size): self.mem[(self.sp+i)&65535]=(value>>(8*i))&255
 def step(self):
  if self.standby:self.wake()
  p=self.pc
  if p<0:raise RuntimeError('PC below image')
  if p==len(self.code):raise RuntimeError("Program finished")
  if p+2>len(self.code): raise RuntimeError('End of code image')
  word=int.from_bytes(self.code[p:p+2],'little'); n=(word>>8)&15;m=(word>>4)&15; imm=word&255
  row=lookup(word)
  if row is None: raise RuntimeError(f'Unknown opcode {word:04X} at {p:04X}')
  op,a,b=row['mnemonic'],row['operand1'],row['operand2']
  size=int(row['length_bytes']); nextpc=p+size
  if nextpc>len(self.code):raise RuntimeError('Truncated instruction')
  w=16 if a=='ERn' else 8; mask=(1<<w)-1
  seg=p&0xf0000
  data_segment=self.prefix or 0
  ext=int.from_bytes(self.code[p+2:p+4],'little') if size==4 else 0
  if op=='DSR_PREFIX':
   if a=='Rd':self.dsr=self.r[m]
   elif a=='#imm8':self.dsr=imm
   self.prefix=self.dsr
  elif op=='LEA':
   self.ea=(ext+(0 if a=='Dadr' else self.get(m,16)))&65535
  elif op=='NOP':pass
  elif op in ('TB','SB','RB'):
   maskbit=1<<(m&7)
   obj=self.mem if a=='Dbitadr' else self.r
   index=ext if a=='Dbitadr' else n
   self.z=int(not (obj[index]&maskbit))
   if op=='SB':obj[index]|=maskbit
   if op=='RB':obj[index]&=~maskbit
  elif op in ('EI','DI'):self.mie=int(op=='EI')
  elif op in ('SC','RC','CPLC'):self.c={'SC':1,'RC':0,'CPLC':1-self.c}[op]
  elif op=='MOV' and a=='PSW':
   value=self.r[m] if b=='Rm' else imm
   self.c,self.z,self.s,self.ov,self.mie,self.hc=[(value>>j)&1 for j in range(7,1,-1)]
   self.level=value&3
  elif op=='MOV' and b=='PSW':
   self.r[n]=self.c*128+self.z*64+self.s*32+self.ov*16+self.mie*8+self.hc*4+self.level
  elif op=='MUL':
   value=self.r[n]*self.r[m]
   self.put(n,value,16);self.z=int(value==0)
  elif op in ('INC','DEC'):
   x=self.mem[self.ea]
   v=(x+(1 if op=='INC' else -1))&255
   self.ov=int(x==(127 if op=='INC' else 128))
   self.hc=int((x&15)==(15 if op=='INC' else 0))
   self.flags(v,8)
   if not (self.rom and self.ea<0x8000):self.mem[self.ea]=v
  elif op in ('DAA','DAS'):
   x=self.r[n]
   low=6 if self.hc or (x&15)>9 else 0
   self.c=int(bool(self.c or x>=0xa0 or (op=="DAA" and not self.hc and x>0x99)))
   adj=low+96*self.c
   self.hc=int((x&15)+low>15 if op=='DAA' else (x&15)<low)
   self.r[n]=(x+adj if op=='DAA' else x-adj)&255
   self.flags(self.r[n],8)
  elif op=='NEG':
   x=self.r[n]
   self.r[n]=(-x)&255
   self.c=int(x!=0);self.hc=int(bool(x&15));self.ov=int(x==128)
   self.flags(self.r[n],8)
  elif op in CONTROL:
   if a=='register_list':
    if not n: raise RuntimeError('Empty control register list')
    for reg,bit in CONTROL[op].items():
     if not n&bit:continue
     slot=4 if self.rom and reg in ('LR','ELR','PC') else 2
     if op=='PUSH': self.stack(slot,getattr(self,reg.lower()))
     else:
      value=self.stack(slot)
      if reg=='PC': nextpc=value&0xffffe
      elif reg=='PSW':
       self.c,self.z,self.s,self.ov,self.mie,self.hc=[(value>>j)&1 for j in range(7,1,-1)]
       self.level=value&3
      else:setattr(self,reg.lower(),value)
   else:
    width={'Rn':8,'ERn':16,'XRn':32,'QRn':64}[a]
    if op=='PUSH':self.stack(width//8,self.get(n,width))
    else:self.put(n,self.stack(width//8),width)
  elif op in ('B','BL'):
   target=(seg|self.get(m,16)) if a=='ERn' else (n<<16)|ext
   if (target&~1)+2>len(self.code) and target!=len(self.code):raise RuntimeError(f'{op} at {p:05X} targets {target:05X} outside image. Check ROM mode and start PC.')
   if op=='BL': self.lr=nextpc
   nextpc=target&~1
  elif op=='RT': nextpc=self.lr&~1
  elif op=='ADD' and a=='SP':self.sp=(self.sp+signed(imm,8))&65535
  elif op=='MOV' and b=='SP':self.put(n,self.sp,16)
  elif op=='MOV' and a=='SP':self.sp=self.get(m,16)
  elif op=='DIV':
   divisor=self.r[m]
   self.c=int(divisor==0)
   if divisor:
    quotient,remainder=divmod(self.get(n,16),divisor)
    self.put(n,quotient,16)
    self.put(m,remainder)
    self.z=int(quotient==0)
  elif op=='EXTBW': self.put(m,signed(self.r[m],8),16);self.flags(self.get(m,16),16)
  elif op in ('MOV','ADD','ADDC','AND','OR','XOR','SUB','CMP','CMPC','SUBC') and a in ('Rn','ERn') and b in ('Rm','ERm','#imm8','#imm7'):
   x=self.get(n,w); y=self.get(m,w) if b in ('Rm','ERm') else (signed(imm&127,7)&mask if b=='#imm7' else imm); carry=self.c if op in ('ADDC','CMPC','SUBC') else 0
   if op=='MOV':v=y
   elif op=='AND':v=x&y
   elif op=='OR':v=x|y
   elif op=='XOR':v=x^y
   else:
    sub=op in ('SUB','CMP','CMPC','SUBC'); raw=x-y-carry if sub else x+y+carry; v=raw&mask; self.c=int(raw<0 if sub else raw>mask); sign=1<<(w-1); self.ov=int(bool((x^y)&(x^v)&sign) if sub else bool(~(x^y)&(x^v)&sign)); h=(1<<(w-4))-1; self.hc=int((x&h)<(y&h)+carry if sub else (x&h)+(y&h)+carry>h)
   if op not in ('CMP','CMPC'):self.put(n,v,w)
   self.flags(v,w,op in ('ADDC','CMPC','SUBC'))
  elif op in ('SRL','SRLC','SRA','SLL','SLLC') and a=='Rn':
   k=(m&7) if b=='#width' else self.r[m]&7; x=self.r[n]
   if k:
    if op=='SRLC':x|=self.r[(n+1)%16]<<8
    if op=='SRA':x=signed(x,8)
    if op in ('SLL','SLLC'):
     self.c=(x>>(8-k))&1;v=x<<k
     if op=='SLLC':v|=self.r[(n-1)%16]>>(8-k)
    else:self.c=(x>>(k-1))&1;v=x>>k
    self.put(n,v)
  elif op in ('L','LD','ST') and a in ('Rn','ERn','XRn','QRn'):
   w={'Rn':8,'ERn':16,'XRn':32,'QRn':64}[a]
   ext=int.from_bytes(self.code[p+2:p+4],'little')
   if b=='[ERm]':addr=self.get(m&14,16)
   elif b=='Dadr':addr=ext
   elif b=='Disp16[ERm]':addr=self.get(m&14,16)+ext
   elif b in ('[EA]','[EA+]'):addr=self.ea
   elif b in ('Disp6[BP]','Disp6[FP]'):addr=self.get(12 if b=='Disp6[BP]' else 14,16)+signed(imm&63,6)
   else:raise RuntimeError('Unsupported memory addressing '+b)
   addr &= 65535
   if data_segment:
    full=(data_segment<<16)|addr
    if not self.rom or full+w//8>len(self.code):raise RuntimeError(f'Unmapped data at {full:06X} from PC {p:05X}')
    if op=='ST':raise RuntimeError(f'Write to ROM at {full:06X}')
    v=int.from_bytes(self.code[full:full+w//8],'little')
    self.put(n,v,w);self.flags(v,w)
   elif op=='ST' and not (self.rom and addr<0x8000):
    for i in range(w//8):self.mem[(addr+i)&65535]=(self.get(n,w)>>(8*i))&255
    self.scan()
   elif op=='L':
    self.scan()
    v=sum(self.mem[(addr+i)&65535]<<(8*i) for i in range(w//8));self.put(n,v,w);self.flags(v,w)
   if b=='[EA+]':self.ea=(self.ea+w//8)&65535
  elif word>>12==12 and n<15:
   c,z,s,o=self.c,self.z,self.s,self.ov; cond=[not c,c,not c and not z,z or c,not(s^o),s^o,not((s^o) or z),(s^o) or z,not z,z,not o,o,not s,s,True][n]
   if cond:nextpc+=signed(imm,8)*2
  else:raise RuntimeError(f'Unimplemented {op} {a},{b} ({word:04X}) at {p:04X}')
  if self.rom and self.mem[0xf009]==2:
   self.mem[0xf009]=0
   self.standby=True
  if op!='DSR_PREFIX': self.prefix=None
  if self.rom and op not in ('B','BL','RT','POP'):nextpc=seg|(nextpc&65535)
  self.pc=nextpc
  self.steps+=1
  args=f'{nextpc:05X}' if op in ('B','BL') else f'{a} {b}'
  return f'{p:04X}: {word:04X}  {op} {args}'
def demo():
 # MOV ER2,#0; MOV R2,#00; MOV R3,#F8; MOV R0,#FF; ST R0,[ER2]; ADD ER2,#16; BAL back to store
 return b''.join(x.to_bytes(2,'little') for x in [0xE200,0x0200,0x03F8,0x00FF,0x9021,0xE290,0xCEFD])
def decode(code,p):
 word=int.from_bytes(code[p:p+2],'little')
 row=lookup(word)
 if row and p+int(row['length_bytes'])<=len(code):
  if row['operand1']=='Cadr':
   target=(((word>>8)&15)<<16)|int.from_bytes(code[p+2:p+4],'little')
   return 4, f"{row['mnemonic']} {target&~1:05X}"
  return int(row['length_bytes']), f"{row['mnemonic']} {row['operand1']} {row['operand2']}"
 return 2,'UNKNOWN / truncated'

def looks_like_rom(code):
 if len(code) not in (65536,131072):return False
 sp,pc=struct.unpack_from('<HH',code)
 return 0x8000<=sp<=0x8e00 and 6<=pc<len(code)-1 and pc%2==0

def parse_pc(text,code,listing=''):
 """Return an even byte offset within this image, including alternate entry points."""
 token=text.strip().upper()
 if re.fullmatch(r'(?:0X[0-9A-F]+|[0-9A-F]+H?)',token):
  pc=int(token.rstrip('H'),16)
 else:
  symbols=listing.partition('Symbols:\n')[2].split('\n\n',1)[0]
  labels=dict(re.findall(r'^([\w.$]+) = ([0-9A-F]+)$',symbols,re.M))
  if token not in labels:
   raise ValueError('Enter a hexadecimal offset or an assembled label.')
  pc=int(labels[token],16)
 if pc%2:raise ValueError('PC must be even. Instructions start on word boundaries.')
 if len(code)<2:raise ValueError('Load an image with at least one instruction first.')
 if pc+2>len(code):
  raise ValueError(f'PC outside image. Last complete word starts at {(len(code)-2)&~1:04X}.')
 return pc

class App:
 def __init__(self):
  self.root=tk.Tk();self.root.title('U8 Lab 0.2 | Development simulator');self.root.geometry('1140x860');self.cpu=CPU(demo());self.running=False;self.job=None;self.breakpoints=set();self.history=deque(maxlen=500);self.source=None
  bar=ttk.Frame(self.root,padding=6);bar.pack(fill='x')
  for name,fn in [('Open BIN',self.open),('Open ASM / C',self.build),('Demo',self.load_demo),('Pong',self.pong),('Step',self.step),('Run',self.run),('Pause',self.pause),('Reset',self.reset),('Export VRAM',self.export)]:ttk.Button(bar,text=name,command=fn).pack(side='left',padx=2)
  ttk.Label(bar,text='Batch').pack(side='left');self.speed=tk.IntVar(value=64);ttk.Spinbox(bar,from_=1,to=4096,textvariable=self.speed,width=6).pack(side='left')
  self.start_pc=0
  self.pc_text=tk.StringVar(value='0000')
  self.pc_note=tk.StringVar(value='Reset PC: 0000')
  self.symbol_listing=''
  pcbar=ttk.Frame(self.root,padding=(8,0,8,4))
  pcbar.pack(fill='x')
  ttk.Button(pcbar,text='Open ROM',command=lambda:self.open(True)).pack(side='left',padx=5)
  ttk.Label(pcbar,text='PC (hex or label)').pack(side='left')
  field=ttk.Entry(pcbar,textvariable=self.pc_text,width=18)
  field.pack(side='left',padx=6)
  field.bind('<Return>',lambda e:self.set_pc())
  ttk.Button(pcbar,text='Set start PC',command=self.set_pc).pack(side='left')
  ttk.Button(pcbar,text='Jump only',command=lambda:self.set_pc(False)).pack(side='left',padx=5)
  ttk.Button(pcbar,text='Start at selected row',command=self.selected_pc).pack(side='left')
  ttk.Label(pcbar,textvariable=self.pc_note).pack(side='left',padx=12)
  pane=ttk.Panedwindow(self.root,orient='horizontal');pane.pack(fill='both',expand=True)
  left=ttk.Frame(pane,padding=8);right=ttk.Frame(pane,padding=8);pane.add(left,weight=1);pane.add(right,weight=1)
  self.screen=tk.Canvas(left,width=480,height=160,bg='#b8c5a1',highlightthickness=0);self.screen.pack();self.pixels=[self.screen.create_rectangle(x*5,y*5,x*5+5,y*5+5,fill='#b8c5a1',outline='') for y in range(32) for x in range(96)];self.last_pixels=None
  self.reg=ttk.Label(left,font=('Consolas',11),justify='left');self.reg.pack(pady=8)
  frame=ttk.Frame(left);frame.pack(fill='x');ttk.Label(frame,text='Memory (hex)').pack(side='left');self.addr=ttk.Entry(frame,width=8);self.addr.insert(0,'F800');self.addr.pack(side='left');ttk.Button(frame,text='Inspect',command=self.refresh).pack(side='left');ttk.Button(frame,text='Edit byte',command=self.edit).pack(side='left')
  self.dump=ttk.Label(left,font=('Consolas',10),justify='left');self.dump.pack(anchor='w',pady=5)
  controls=ttk.Frame(left); controls.pack(fill='x')
  self.kistatus=ttk.Label(controls); self.kistatus.pack(side='left')
  ttk.Button(controls,text='Raw KI',command=self.keys).pack(side='right')
  ttk.Button(controls,text='Release all',command=self.release_all).pack(side='right')
  self.hint=ttk.Label(left,text='Click to latch or release a key. Hold arrow keys while the display has focus.')
  self.hint.pack()
  pad=ttk.Frame(left); pad.pack()
  self.buttons={}
  for i,row in enumerate(KEY_GRID):
   for j,key in enumerate(row):
    if key=='.': continue
    button=tk.Button(pad,text=key,width=8,padx=0,pady=0,command=lambda k=key:self.toggle(k))
    button.grid(row=i,column=j,sticky='nsew')
    self.buttons[key]=button
  self.screen.bind('<Button-1>',lambda e:self.screen.focus_set())
  self.screen.bind('<KeyPress>',lambda e:self.arrow(e,True))
  self.screen.bind('<KeyRelease>',lambda e:self.arrow(e,False))
  self.screen.bind('<FocusOut>',self.blur)
  tabs=ttk.Notebook(right);tabs.pack(fill='both',expand=True)
  dis=ttk.Frame(tabs);tabs.add(dis,text='Disassembly');self.tree=ttk.Treeview(dis,columns=('addr','bytes','op'),show='headings',selectmode='browse');self.tree.pack(fill='both',expand=True)
  for k,w in [('addr',70),('bytes',100),('op',220)]:self.tree.heading(k,text=k.upper());self.tree.column(k,width=w)
  self.tree.tag_configure('bp',background='#ffd7d7');self.tree.tag_configure('pc',background='#d0e9ff');self.tree.bind('<Double-1>',lambda e:self.breakpoint());ttk.Button(dis,text='Toggle selected breakpoint',command=self.breakpoint).pack()
  hist=ttk.Frame(tabs);tabs.add(hist,text='Execution history');self.trace=tk.Text(hist,font=('Consolas',10),wrap='none');self.trace.pack(fill='both',expand=True)
  src=ttk.Frame(tabs);tabs.add(src,text='Assembly listing');self.listing=tk.Text(src,font=('Consolas',10),wrap='none');self.listing.pack(fill='both',expand=True)
  self.status=ttk.Label(self.root,wraplength=1000);self.status.pack(fill='x',padx=8,pady=6);self.root.bind('<F7>',lambda e:self.step());self.root.bind('<F5>',lambda e:self.run());self.root.bind('<F8>',lambda e:self.pause());self.rebuild();self.refresh()
 def load(self,code,label,listing='',rom=False):
  cpu=CPU(code,rom)
  self.pause()
  if rom!=self.cpu.rom:self.speed.set(4096 if rom else 64)
  self.cpu=cpu
  self.start_pc=cpu.pc
  self.symbol_listing=listing
  self.pc_text.set(f'{cpu.pc:04X}')
  self.pc_note.set(f'Reset PC: {cpu.pc:04X}')
  self.hint.config(text='ROM mode: F5 to run. Click once per key. Timers and wake events are approximate.' if rom else 'Click to latch or release a key. Hold arrows with the LCD focused.')
  self.breakpoints.clear()
  self.history.clear()
  self.listing.delete('1.0','end')
  self.listing.insert('1.0',listing)
  self.rebuild()
  self.status.config(text=f'{label}   PC {cpu.pc:04X}   SP {cpu.sp:04X}')
  self.refresh()
 def open(self,rom=False):
  self.pause()
  f=filedialog.askopenfilename(filetypes=[('Binary','*.bin'),('All files','*')])
  if not f:return
  try:
   code=Path(f).read_bytes()
   if not rom and looks_like_rom(code):
    rom=messagebox.askyesno('ROM reset vectors detected','Use firmware reset vectors? Select No for a raw program at zero.')
   self.load(code,f,rom=rom)
  except Exception as e:messagebox.showerror('Load failed',str(e))
 def build(self):
  f=filedialog.askopenfilename(filetypes=[('Assembly or C','*.asm *.c'),('All files','*')]);
  if not f:return
  self.pause();p=Path(f)
  try:
   if p.suffix.lower()=='.c':subprocess.run(['ccu8','/T','c','/Om',p.name],cwd=p.parent,check=True,timeout=60);p=p.with_suffix('.asm')
   code,listing=assemble(p.read_text(encoding='utf-8-sig'));p.with_suffix('.bin').write_bytes(code);self.load(code,str(p),listing)
  except Exception as e:messagebox.showerror('Build failed',str(e))
 def load_demo(self):self.load(demo(),'Built-in demo')
 def pong(self):
  self.pause()
  try:
   code,listing=pong_image()
   self.load(code,'Pong display example',listing)
  except (OSError, ValueError) as err:
   messagebox.showerror('Pong build failed',str(err))
 def selected_pc(self):
  selection=self.tree.selection()
  if not selection:
   self.status.config(text='Select an instruction in Disassembly first.')
   return
  self.pc_text.set(f'{int(selection[0]):04X}')
  self.set_pc()
 def set_pc(self,remember=True):
  self.pause()
  try:target=parse_pc(self.pc_text.get(),self.cpu.code,self.symbol_listing)
  except ValueError as err:
   messagebox.showerror('Invalid PC',str(err))
   return
  self.pc_text.set(f'{target:04X}')
  if remember:
   self.start_pc=target
   self.pc_note.set(f'Reset PC: {target:04X}')
   self.reset()
  else:
   self.history.append(f'Jump {self.cpu.pc:04X} -> {target:04X}')
   self.cpu.prefix=None
   self.cpu.standby=False
   self.cpu.pc=target
   self.status.config(text=f'Paused at {target:04X}. Registers and memory preserved.')
   self.refresh()
 def reset(self):
  self.pause()
  self.cpu=CPU(self.cpu.code,self.cpu.rom)
  self.cpu.pc=self.start_pc
  self.pc_text.set(f'{self.start_pc:04X}')
  self.history.clear()
  self.status.config(text=f'Reset to {self.start_pc:04X}. F5 runs, F7 steps.')
  self.refresh()
 def pause(self):
  self.running=False
  if self.job is not None:self.root.after_cancel(self.job);self.job=None
 def execute(self):
  try:
   line=self.cpu.step();self.history.append(line)
   if not self.running:self.status.config(text=line)
   return True
  except Exception as e:self.pause();self.status.config(text=str(e));return False
 def step(self):self.pause();self.execute();self.refresh()
 def run(self):
  if not self.running:self.running=True;self.tick(True)
 def tick(self,first=False):
  self.job=None
  if not self.running:return
  try:count=max(1,min(4096,self.speed.get()))
  except tk.TclError:count=64
  waits=0
  for i in range(count):
   if self.cpu.pc in self.breakpoints and not(first and i==0):self.pause();self.status.config(text=f'Breakpoint at {self.cpu.pc:04X}');break
   if not self.execute():break
   if self.cpu.standby:
    waits+=1
    if waits>=4 or (self.cpu.mem[0xf042] and not (self.cpu.key_queue or self.cpu.key_ticks or self.cpu.held)):break
  if self.running:self.status.config(text=self.history[-1])
  self.refresh()
  if self.running:self.job=self.root.after(15 if self.cpu.rom else 40,self.tick)
 def rebuild(self):
  self.tree.delete(*self.tree.get_children());p=0
  while p<len(self.cpu.code):
   if self.cpu.rom and p<6:
    size=2
    op=('Initial SP','Reset PC','BRK PC')[p//2]
   else:size,op=decode(self.cpu.code,p)
   self.tree.insert('', 'end',iid=str(p),values=(f'{p:04X}',self.cpu.code[p:p+size].hex(' ').upper(),op));p+=size
  self.oldpc=None
 def breakpoint(self):
  sel=self.tree.selection()
  if not sel:return
  p=int(sel[0]);self.breakpoints.symmetric_difference_update({p});self.tree.item(sel[0],tags=('bp',) if p in self.breakpoints else ())
 def edit(self):
  self.pause()
  try:
   a=int(self.addr.get(),16);v=simpledialog.askstring('Edit byte',f'New hex byte at {a:04X}')
   if v is None:return
   self.cpu.mem[a]=int(v,16);self.refresh()
  except Exception as e:messagebox.showerror('Invalid byte',str(e))
 def release_all(self):
  self.cpu.key_queue.clear()
  self.cpu.key_ticks=0
  self.cpu.latched.clear()
  self.blur()
  self.cpu.raw_ki=None
  self.cpu.mem[0xf041]=0
  self.refresh()
 def blur(self,event=None):
  self.cpu.held.clear()
  self.cpu.scan()
 def toggle(self,key):
  self.cpu.raw_ki=None
  if self.cpu.rom:self.cpu.key_queue.append(key)
  else:self.cpu.latched.symmetric_difference_update({key})
  self.screen.focus_set()
  self.refresh()
 def arrow(self,event,down):
  key=event.keysym.upper()
  if key in ('UP','DOWN','LEFT','RIGHT'):
   self.cpu.raw_ki=None
   (self.cpu.held.add if down else self.cpu.held.discard)(key)
   self.refresh()
 def keys(self):
  self.pause();v=simpledialog.askstring('Raw KI injection','Two hex bytes (low high), e.g. 01 00')
  if v is None:return
  try:
   b=bytes.fromhex(v)
   if len(b)!=2:raise ValueError('Enter exactly two bytes')
   self.cpu.latched.clear();self.cpu.raw_ki=b[0];self.cpu.mem[0xf040:0xf042]=b;self.refresh()
  except ValueError as e:messagebox.showerror('Invalid input',str(e))
 def export(self):
  f=filedialog.asksaveasfilename(defaultextension='.bin');
  if f:Path(f).write_bytes(self.cpu.mem[0xf800:0xfa00])
 def refresh(self):
  c=self.cpu
  self.kistatus.config(text=f"KO {c.mem[0xf046]:02X}   KI {c.scan():02X}   "+("Matrix" if c.raw_ki is None else "Raw"))
  for key,button in self.buttons.items():
   button.config(relief='sunken' if key in c.held or key in c.latched else 'raised')
  self.reg.config(text='  '.join(f'R{i}:{v:02X}' for i,v in enumerate(c.r[:8]))+'\n'+'  '.join(f'R{i+8}:{v:02X}' for i,v in enumerate(c.r[8:]))+f'\nPC:{c.pc:04X} SP:{c.sp:04X} EA:{c.ea:04X} C:{c.c} Z:{c.z} S:{c.s} OV:{c.ov} Steps:{c.steps}')
  data=bytes(c.mem[0xf800:0xfa00])
  if data!=self.last_pixels:
   for y in range(32):
    for x in range(96):
     i=y*16+x//8;mask=128>>(x%8)
     if self.last_pixels is None or (data[i]^self.last_pixels[i])&mask:self.screen.itemconfig(self.pixels[y*96+x],fill='#263522' if data[i]&mask else '#b8c5a1')
   self.last_pixels=data
  try:
   a=int(self.addr.get(),16)&65535;self.dump.config(text='\n'.join(f'{(a+i)&65535:04X}: '+' '.join(f'{c.mem[(a+i+j)&65535]:02X}' for j in range(16)) for i in range(0,128,16)))
  except ValueError:self.dump.config(text='Invalid address')
  if self.oldpc is not None and self.tree.exists(str(self.oldpc)):self.tree.item(str(self.oldpc),tags=('bp',) if self.oldpc in self.breakpoints else ())
  # A manually chosen entry can lie inside a linear sweep's two-word instruction.
  if 0<=c.pc<=len(c.code)-2 and not self.tree.exists(str(c.pc)):
   from bisect import bisect_left
   idx=bisect_left(list(map(int,self.tree.get_children())),c.pc)
   size,op=decode(c.code,c.pc)
   self.tree.insert('',idx,iid=str(c.pc),values=(f'{c.pc:04X}',c.code[c.pc:c.pc+size].hex(' ').upper(),op))
  if self.tree.exists(str(c.pc)):self.tree.item(str(c.pc),tags=('pc',));self.tree.see(str(c.pc))
  self.oldpc=c.pc;self.trace.delete('1.0','end');self.trace.insert('1.0','\n'.join(self.history));self.trace.see('end')
if __name__=='__main__':
 if '--test' in sys.argv:
  c=CPU(demo());[c.step() for _ in range(10)];assert c.mem[0xf800]==255 and c.mem[0xf810]==255
  code,_=pong_image();assert hashlib.sha256(code).hexdigest()=='abeb2c42ef2d0148341434b4706f28c92d04c238b2da6421a8687c1b94240a45';c=CPU(code);[c.step() for _ in range(200)];assert c.mem[0xf81b]==2
  code,_=assemble('mov er2,#0\nmov r0,#42\nst r0,[er2]\nl r1,[er2]');c=CPU(code);[c.step() for _ in range(4)];assert c.r[1]==42
  for key,(ko,ki) in KEYS.items():
   c=CPU(assemble(f'mov r0,#{ko}\nst r0,0F046h\nl r1,0F040h')[0])
   c.held.add(key)
   assert c.scan()==255
   for _ in range(3): c.step()
   assert c.r[1]==255-ki, key
   c.held.clear()
   assert c.scan()==255
  c.held={'UP','LEFT','DOWN'}
  for ko,ki in [(4,0x3f),(8,0xbf),(12,0x3f),(0,255)]:
   c.mem[0xf046]=ko
   assert c.scan()==ki
  assert assemble('push lr\npop pc')[0]==bytes.fromhex('ce f8 8e f2')
  c=CPU(assemble('bl f\nb done\nf: push lr\npush xr4\nbl g\npop xr4\npop pc\ng: mov r4,#1\nrt\ndone: nop')[0])
  for _ in range(10):c.step()
  assert c.sp==0x8dfe and c.pc==len(c.code) and c.r[4]==0
  code,listing=assemble('mov r0,#1\nentry: mov r1,#42\nnop')
  for token in ('2','0002','0x02','2h','entry'):
   c=CPU(code)
   c.pc=parse_pc(token,code,listing)
   c.step()
   assert (c.pc,c.r[0],c.r[1])==(4,0,42)
  for token in ('1','6','-2','missing',''):
   try:parse_pc(token,code,listing)
   except ValueError:pass
   else:raise AssertionError(token)
  image=bytearray(131072)
  struct.pack_into('<HHH',image,0,0x8df0,6,6)
  struct.pack_into('<HHHHHH',image,6,0xe301,0x9010,6,0xf101,0,0xfe8f)
  struct.pack_into('<HHHH',image,65536,0xf8ce,0xf28e,0,0x42)
  c=CPU(image,True)
  assert c.pc==6 and c.sp==0x8df0 and CPU(image).pc==0
  for _ in range(5):c.step()
  assert c.r[0]==0x42 and c.pc==16 and c.sp==0x8df0
  c.mem[0xf042]=255
  c.mem[0xf046]=1
  c.key_queue.append('1')
  c.wake()
  assert c.mem[0xf014]&2 and c.scan()==254
  for _ in range(24):c.wake()
  assert c.scan()==255
  print('ROM reset, segmented call, data and key tests passed')
  print('Demo, Pong, load/store, keyboard, stack and PC tests passed')
 else:
  a=App();a.root.mainloop()
