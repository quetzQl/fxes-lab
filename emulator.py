import tkinter as tk
from tkinter import filedialog, messagebox, ttk, simpledialog
from collections import deque
from bisect import bisect_left
import subprocess
import re, struct, hashlib
from pathlib import Path
from calculator import CalculatorFace
from keypad import KEYS, MACRO_FILE, load_macros, parse_macro, save_macros
import sys
from time import perf_counter
from disassembler import (ASM_ROWS, CONTROL, ROOT, assembly_lines, decode,
                          instruction_offsets, instruction, looks_like_rom, lookup, signed)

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
  # Disambiguate compact exported offsets without changing existing CCU8 builds.
  if a.startswith('SHORT '):
   if not t.startswith('Disp6'):return None
   a=a[6:].strip()
  m=re.fullmatch(r'(.+)\[(ER\d+|BP|FP)\]',a)
  if not m:return None
  if t=='Disp16[ERm]':
   r=match('ERm',m[2],labels,pc,probe);return dict(r,D=bounded(val(m[1]),16,raw=True)) if r is not None else None
  if m[2]!=t[t.index('[')+1:-1]:return None
  return {'D':bounded(val(m[1]),6,signed=True)}
 if t in ('Rn.bit_offset','Dbitadr'):
  base,dot,bit=a.rpartition('.')
  if not dot or not bit.isdigit():return None
  fields=match('Rn' if t=='Rn.bit_offset' else 'Dadr',base,labels,pc,probe)
  if fields is not None:return dict(fields,b=bounded(int(bit),3))
  return None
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

def encode(op,args,labels,pc,probe=False):
 if op in ('DB','DW'):
  if not args:raise AsmError(op+' requires data')
  width=1 if op=='DB' else 2
  if probe:return bytes(len(args)*width)
  return b''.join(bounded(number(a,labels),width*8,raw=True).to_bytes(width,'little') for a in args)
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

# Branch conditions in opcode order, indexed by the four live flag bits.
def _conditions(c, z, s, ov):
 return (not c, c, not c and not z, z or c, not (s^ov), s^ov,
         not ((s^ov) or z), (s^ov) or z, not z, z, not ov, ov, not s, s, True)

BRANCHES=tuple(_conditions(f&1, (f>>1)&1, (f>>2)&1, (f>>3)&1) for f in range(16))
WIDTHS={'Rn':8,'ERn':16,'XRn':32,'QRn':64}

class CPU:
 def __init__(self,code=b'',rom=False):
  self.code=code; self.r=[0]*16; self.mem=bytearray(65536); self.pc=0; self.sp=0x8dfe; self.c=self.z=self.s=self.ov=self.hc=0; self.steps=0; self.ea=0
  self.lr=self.elr=self.epsw=self.mie=self.level=0
  self.rom=rom
  self._decoded={}
  self.dsr=0
  self.prefix=None
  if rom:
   if len(code)<6:raise ValueError('Missing ROM reset vectors')
   self.sp,self.pc=struct.unpack_from('<HH',code)
   if self.pc<6 or self.pc%2 or self.pc+2>len(code):raise ValueError(f'Invalid reset PC {self.pc:04X}')
   size=min(0x8000,len(code))
   self.mem[:size]=code[:size]
  self.key_queue=deque()
  self.active_key=None
  self.raw_gap=False
  self.key_ticks=0
  self.standby=False
  self.held=set()
  self.latched=set()
  self.raw_ki=None
  self.scan()
 def clear_keys(self):
  self.key_queue.clear()
  self.active_key=None
  self.raw_gap=False
  self.key_ticks=0
  self.held.clear()
  self.latched.clear()
  self.raw_ki=None
  self.mem[0xf041]=0
  self.scan()
 def queue_macro(self,text):
  # Validate the entire sequence before changing pending input or raw KI.
  keys=parse_macro(text)
  if self.raw_ki is not None:self.clear_keys()
  self.key_queue.extend(keys)
 def scan(self):
  value=255
  down=self.held | self.latched
  if self.active_key:down.add(self.active_key)
  for key in down:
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
   if self.key_ticks==20:self.active_key=None
  if not self.key_ticks and self.key_queue:
   # Boot and calculation also enter standby. Wait for a keypad wake.
   col,row=KEYS[self.key_queue[0]]
   if self.mem[0xf042]&row and self.mem[0xf046]&col:
    self.active_key=self.key_queue.popleft()
    self.key_ticks=44
  if self.mem[0xf042] & ~self.scan():self.mem[0xf014]|=2

 def poll_key(self):
  # Raw programs have no standby clock. Inject just this read, even if
  # it is the final instruction, then leave a key-up read between taps.
  if self.raw_gap:
   self.raw_gap=False
  elif self.key_queue and self.mem[0xf046]&KEYS[self.key_queue[0]][0]:
   self.active_key=self.key_queue.popleft()
   self.raw_gap=True
 def get(self,n,w=8):
  r=self.r
  if w==8:return r[n]
  if w==16:return r[n] | (r[n+1]<<8)
  return int.from_bytes(r[n:n+w//8],'little')
 def put(self,n,v,w=8):
  self.r[n]=v&255
  if w==8:return
  self.r[n+1]=(v>>8)&255
  if w>16:
   for i in range(2,w//8):self.r[n+i]=(v>>(8*i))&255
 def flags(self,v,w,chain=False): self.z=int(v==0 and (not chain or self.z)); self.s=(v>>(w-1))&1
 def stack(self,size,value=None):
  slot=max(2,size)
  if value is None:
   value=sum(self.mem[(self.sp+i)&65535]<<(8*i) for i in range(size))
   self.sp=(self.sp+slot)&65535
   return value
  self.sp=(self.sp-slot)&65535
  for i in range(size): self.mem[(self.sp+i)&65535]=(value>>(8*i))&255
 def _decode(self,p):
  # Cache only static operands and trace text. Register values, indirect
  # targets, segment prefixes and keyboard state must be read at execution.
  code=self.code
  if p<0:raise RuntimeError('PC below image')
  if p==len(code):raise RuntimeError('Program finished')
  if p+2>len(code):raise RuntimeError('End of code image')
  word,=struct.unpack_from('<H',code,p)
  row=lookup(word)
  if row is None:raise RuntimeError(f'Unknown opcode {word:04X} at {p:04X}')
  op,a,b=row['mnemonic'],row['operand1'],row['operand2']
  size=int(row['length_bytes'])
  nextpc=p+size
  if nextpc>len(code):raise RuntimeError('Truncated instruction')
  n=(word>>8)&15
  m=(word>>4)&15
  imm=word&255
  ext=struct.unpack_from('<H',code,p+2)[0] if size==4 else 0
  ins=instruction(word,ext,p,self.rom)
  line=f'{p:04X}: {word:04X}  {ins.text}'
  seg=p&0xf0000
  if self.rom and op not in ('B','BL','RT','POP'):nextpc=seg|(nextpc&65535)
  w=WIDTHS.get(a,8)
  mask=(1<<w)-1
  kind=op
  if a=='Radr':
   kind='branch'
   ext=ins.target
  elif op in ('MOV','ADD','ADDC','AND','OR','XOR','SUB','CMP','CMPC','SUBC') and a in ('Rn','ERn') and b in ('Rm','ERm','#imm8','#imm7'):
   kind='alu'
   if b=='#imm7':imm=signed(imm&127,7)&mask
  elif op in ('L','LD','ST') and a in WIDTHS:
   kind='memory'
   if b in ('Disp6[BP]','Disp6[FP]'):
    m=12 if b=='Disp6[BP]' else 14
    ext=signed(imm&63,6)
    b='Disp16[ERm]'
  decoded=(kind,op,a,b,n,m,imm,ext,w,mask,nextpc,seg,line)
  if isinstance(code,bytes):self._decoded[p]=decoded
  return decoded
 def step(self):
  if self.standby:self.wake()
  p=self.pc
  decoded=self._decoded.get(p)
  if decoded is None:decoded=self._decode(p)
  kind,op,a,b,n,m,imm,ext,w,mask,nextpc,seg,line=decoded
  r=self.r
  if kind=='branch':
   if BRANCHES[self.c | self.z<<1 | self.s<<2 | self.ov<<3][n]:nextpc=ext
  elif kind=='alu':
   if w==8:
    x=r[n]
    y=r[m] if b=='Rm' else imm
   else:
    x=r[n] | (r[n+1]<<8)
    y=r[m] | (r[m+1]<<8) if b=='ERm' else imm
   if op=='MOV':v=y
   elif op=='AND':v=x&y
   elif op=='OR':v=x|y
   elif op=='XOR':v=x^y
   else:
    carry=self.c if op in ('ADDC','CMPC','SUBC') else 0
    sub=op in ('SUB','CMP','CMPC','SUBC')
    raw=x-y-carry if sub else x+y+carry
    v=raw&mask
    self.c=int(raw<0 if sub else raw>mask)
    self.ov=(((x^y) if sub else ~(x^y)) & (x^v))>>(w-1)&1
    h=mask>>4
    self.hc=int((x&h)<(y&h)+carry if sub else (x&h)+(y&h)+carry>h)
   if op not in ('CMP','CMPC'):
    r[n]=v&255
    if w==16:r[n+1]=v>>8
   self.z=int(v==0 and (op not in ('ADDC','CMPC','SUBC') or self.z))
   self.s=v>>(w-1)
  elif kind=='memory':
   mem=self.mem
   if b=='[ERm]':addr=r[m] | (r[m+1]<<8)
   elif b=='Dadr':addr=ext
   elif b=='Disp16[ERm]':addr=((r[m] | (r[m+1]<<8))+ext)&65535
   elif b in ('[EA]','[EA+]'):addr=self.ea
   else:raise RuntimeError('Unsupported memory addressing '+b)
   count=w//8
   if self.prefix:
    full=(self.prefix<<16)|addr
    if not self.rom or full+count>len(self.code):raise RuntimeError(f'Unmapped data at {full:06X} from PC {p:05X}')
    if op=='ST':raise RuntimeError(f'Write to ROM at {full:06X}')
    v=int.from_bytes(self.code[full:full+count],'little')
    self.put(n,v,w);self.flags(v,w)
   elif op=='ST':
    if not (self.rom and addr<0x8000):
     mem[addr]=r[n]
     if count==2:mem[(addr+1)&65535]=r[n+1]
     elif count>2:
      for i in range(1,count):mem[(addr+i)&65535]=r[n+i]
     if addr<=0xf046<addr+count or addr<=0xf040<addr+count:self.scan()
   else:
    if addr<=0xf040<addr+count:
     if not self.rom:self.poll_key()
     self.scan()
    v=mem[addr]
    r[n]=v
    if count==2:
     r[n+1]=mem[(addr+1)&65535]
     v|=r[n+1]<<8
    elif count>2:
     for i in range(1,count):
      r[n+i]=mem[(addr+i)&65535]
      v|=r[n+i]<<(8*i)
    self.z=int(v==0)
    self.s=v>>(w-1)
    if not self.rom and self.active_key:
     self.active_key=None
     self.scan()
   if b=='[EA+]':self.ea=(self.ea+count)&65535
  elif op=='DSR_PREFIX':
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
    width=w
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
  else:raise RuntimeError('Unimplemented instruction at '+line)
  if self.rom and self.mem[0xf009]==2:
   self.mem[0xf009]=0
   self.standby=True
  if op!='DSR_PREFIX': self.prefix=None
  self.pc=nextpc
  self.steps+=1
  if op in ('B','BL') and a=='ERn':return f'{line} -> {nextpc:05X}'
  return line
def demo():
 # MOV ER2,#0; MOV R2,#00; MOV R3,#F8; MOV R0,#FF; ST R0,[ER2]; ADD ER2,#16; BAL back to store
 return b''.join(x.to_bytes(2,'little') for x in [0xE200,0x0200,0x03F8,0x00FF,0x9021,0xE290,0xCEFD])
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

class MacroPanel(ttk.Frame):
    def __init__(self, tabs, send, stop):
        super().__init__(tabs, padding=14)
        self.send = send
        self.tabs = tabs
        tabs.add(self, text='Input macros  F6')
        ttk.Label(self, text='Key sequence', font='TkHeadingFont').pack(anchor='w')
        ttk.Label(self, text='Type or paste calculator keys. Press Enter to send and run.').pack(anchor='w', pady=4)
        self.entry = ttk.Entry(self, font='TkFixedFont')
        self.entry.pack(fill='x', ipady=5)
        self.entry.bind('<Return>', self.play)
        self.entry.bind('<KP_Enter>', self.play)
        controls = ttk.Frame(self)
        controls.pack(fill='x', pady=(8, 4))
        ttk.Button(controls, text='Send & run', command=self.play).pack(side='left')
        ttk.Button(controls, text='Stop input', command=stop).pack(side='left', padx=6)
        self.progress = ttk.Label(controls)
        self.progress.pack(side='right')
        ttk.Label(self, text='Try  12.5*4=     or     AC 11+22=     or     SHIFT SIN 1 ) =',
                  font='TkFixedFont').pack(anchor='w', pady=6)
        ttk.Separator(self).pack(fill='x', pady=12)
        ttk.Label(self, text='Saved macros', font='TkHeadingFont').pack(anchor='w')
        save_row = ttk.Frame(self)
        save_row.pack(fill='x', pady=8)
        ttk.Label(save_row, text='Name').pack(side='left')
        self.name = ttk.Entry(save_row)
        self.name.pack(side='left', fill='x', expand=True, padx=8)
        self.name.bind('<Return>', self.save)
        self.save_button = ttk.Button(save_row, text='Save macro', command=self.save)
        self.save_button.pack(side='left')
        self.hint = ttk.Label(self, text='Double-click a saved macro to run it.', wraplength=440)
        self.hint.pack(anchor='w', pady=(0, 6))
        box = ttk.Frame(self)
        box.pack(fill='both', expand=True)
        self.saved = ttk.Treeview(box, columns=('name', 'keys'), show='headings',
                                  selectmode='browse', height=6)
        self.saved.heading('name', text='Name', anchor='w')
        self.saved.heading('keys', text='Sequence', anchor='w')
        self.saved.column('name', width=130)
        self.saved.column('keys', width=240)
        scrollbar = ttk.Scrollbar(box, command=self.saved.yview)
        self.saved.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right', fill='y')
        self.saved.pack(fill='both', expand=True)
        self.saved.bind('<Double-1>', lambda e: self.run_saved() if self.saved.identify_row(e.y) else None)
        self.saved.bind('<Return>', self.run_saved)
        actions = ttk.Frame(self)
        actions.pack(fill='x', pady=8)
        ttk.Button(actions, text='Run selected', command=self.run_saved).pack(side='left')
        ttk.Button(actions, text='Edit', command=self.edit).pack(side='left', padx=6)
        ttk.Button(actions, text='Delete', command=self.delete).pack(side='left')
        ttk.Separator(self).pack(fill='x', pady=8)
        ttk.Label(self, text='Use digits, +  -  *  /  ^  (  )  .  =  or keypad names such as AC, '
                  'SHIFT, FRAC, RIGHT and ANS. Separate names with spaces. '
                  'Each send appends to the queue. Stop input releases all keys.',
                  wraplength=445, justify='left').pack(anchor='w')
        self.macros = {}
        try:
            self.show_macros(load_macros())
        except (ValueError, OSError) as exc:
            self.save_button.state(['disabled'])
            self.hint.config(text=f'Cannot read {MACRO_FILE}. Saving disabled. {exc}')

    def focus_entry(self, event=None):
        self.tabs.select(self)
        self.entry.focus_set()
        self.entry.selection_range(0, 'end')
        return 'break'

    def play(self, event=None):
        self.send(self.entry.get())
        self.focus_entry()
        return 'break'

    def show_macros(self, macros, selected=None):
        self.macros = macros
        self.saved.delete(*self.saved.get_children())
        for name in sorted(macros, key=str.casefold):
            row = self.saved.insert('', 'end', values=(name, macros[name]))
            if name == selected:
                self.saved.selection_set(row)
                self.saved.see(row)

    def selected(self):
        rows = self.saved.selection()
        if rows:
            return self.saved.set(rows[0], 'name')
        self.hint.config(text='Select a saved macro first.')

    def run_saved(self, event=None):
        name = self.selected()
        if name:
            self.send(self.macros[name])
        return 'break'

    def edit(self):
        name = self.selected()
        if name:
            self.name.delete(0, 'end')
            self.name.insert(0, name)
            self.entry.delete(0, 'end')
            self.entry.insert(0, self.macros[name])
            self.focus_entry()

    def save(self, event=None):
        if self.save_button.instate(['disabled']):
            return
        name = self.name.get().strip()
        text = self.entry.get().strip()
        if not name:
            self.name.focus_set()
            self.hint.config(text='Enter a name to save this sequence.')
            return
        try:
            parse_macro(text)
        except ValueError as exc:
            messagebox.showerror('Invalid sequence', str(exc))
            return
        if name in self.macros and not messagebox.askyesno('Replace macro', f'Replace "{name}"?'):
            return
        self.store({**self.macros, name: text}, name)

    def delete(self):
        name = self.selected()
        if name and messagebox.askyesno('Delete macro', f'Delete "{name}"?'):
            macros = self.macros.copy()
            del macros[name]
            self.store(macros)

    def store(self, macros, selected=None):
        try:
            save_macros(macros)
        except OSError as exc:
            messagebox.showerror('Cannot save macros', str(exc))
            return
        self.show_macros(macros, selected)
        self.hint.config(text='Saved locally. Double-click a macro to run it.' if selected else 'Macro deleted.')


class CodeView(ttk.Treeview):
    """Scroll over the full address index with just a small window of Tk rows."""

    def __init__(self, parent, breakpoints):
        super().__init__(parent, columns=('addr','bytes','op'), show='headings',
                         selectmode='browse', style='Code.Treeview')
        self.breakpoints = breakpoints
        self.addresses = []
        self.start = self.count = 0
        self.visible = 30
        self.scroll = ttk.Scrollbar(parent, command=self.scroll_to)
        self.scroll.pack(side='right', fill='y')
        self.configure(yscrollcommand=self.update_scroll)
        self.bind('<Home>', lambda e: self.select_end(0))
        self.bind('<End>', lambda e: self.select_end(-1))

    def load(self, cpu):
        self.code, self.rom = cpu.code, cpu.rom
        self.addresses = list(instruction_offsets(self.code, self.rom))
        self.current = cpu.pc
        self.selected = None
        self.delete(*self.get_children())
        self.populate(bisect_left(self.addresses, cpu.pc) - self.visible//2)

    def row_tags(self, pc):
        if pc in self.breakpoints:
            return ('both','bp','pc') if pc == self.current else ('bp',)
        return ('pc',) if pc == self.current else ()

    def populate(self, top):
        total = len(self.addresses)
        top = max(0, min(total-self.visible, top))
        self.count = min(total, self.visible+96)
        self.start = max(0, min(total-self.count, top-48))
        if self.selection():
            self.selected = self.selection()[0]
        self.delete(*self.get_children())
        for pc in self.addresses[self.start:self.start+self.count]:
            size, text = decode(self.code, pc, self.rom)
            values = (f'{pc:04X}', self.code[pc:pc+size].hex(' ').upper(), text)
            self.insert('', 'end', iid=str(pc), values=values, tags=self.row_tags(pc))
        if self.selected and self.exists(self.selected):
            self.selection_set(self.selected)
            self.focus(self.selected)
        if self.count:
            self.yview_moveto((top-self.start)/self.count)
            # Tk only emits yscrollcommand if the local fractions changed.
            # Two distant addresses can occupy the same position in a window.
            self.scroll.set(top/total, min(1, (top+self.visible)/total))

    def update_scroll(self, first, last):
        total = len(self.addresses)
        if not total or not self.count:
            return
        top = self.start + round(float(first)*self.count)
        end = self.start + round(float(last)*self.count)
        self.visible = max(1, end-top)
        self.scroll.set(top/total, end/total)
        # Recenter before a mouse wheel or Page Down reaches a window edge.
        if ((self.start and top-self.start < 8) or
                (self.start+self.count < total and self.start+self.count-end < 8)):
            self.populate(top)

    def scroll_to(self, action, value, *args):
        if action == 'moveto':
            self.populate(round(float(value)*len(self.addresses)))
        else:
            self.yview_scroll(int(value), *args)

    def ensure(self, pc):
        if self.exists(str(pc)) or not 0 <= pc < len(self.code):
            return
        index = bisect_left(self.addresses, pc)
        # A computed jump may enter the second word of a long instruction.
        if index == len(self.addresses) or self.addresses[index] != pc:
            self.addresses.insert(index, pc)
        self.populate(index-self.visible//2)

    def select_end(self, index):
        if self.addresses:
            pc = self.addresses[index]
            self.ensure(pc)
            self.selection_set(str(pc))
            self.focus(str(pc))
            self.see(str(pc))
        return 'break'


class App:
 def __init__(self):
  self.root=tk.Tk();self.root.title('U8 Lab 0.2 | Development simulator');self.root.geometry(f'1140x{min(860,max(600,self.root.winfo_screenheight()-100))}');self.cpu=CPU(demo());self.running=False;self.job=None;self.breakpoints=set();self.history=deque(maxlen=500);self.source=None
  bar=ttk.Frame(self.root,padding=6);bar.pack(fill='x')
  for name,fn in [('Open BIN',self.open),('Open ASM / C',self.build),('Demo',self.load_demo),('Pong',self.pong),('Step',self.step),('Run',self.run),('Pause',self.pause),('Reset',self.reset),('Export VRAM',self.export)]:ttk.Button(bar,text=name,command=fn).pack(side='left',padx=2)
  self.full_speed=tk.BooleanVar(value=True)
  self.speed=tk.IntVar(value=64)
  self.batch=ttk.Spinbox(bar,from_=1,to=4096,textvariable=self.speed,width=6,state='disabled')
  ttk.Checkbutton(bar,text='Full speed',variable=self.full_speed,
                  command=lambda:self.batch.config(state='disabled' if self.full_speed.get() else 'normal')).pack(side='left',padx=4)
  ttk.Label(bar,text='Batch').pack(side='left')
  self.batch.pack(side='left')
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
  pane=ttk.Panedwindow(self.root,orient='horizontal')
  pane.pack(fill='both',expand=True)
  left=ttk.Frame(pane,padding=(8,2))
  right=ttk.Frame(pane,padding=(8,2))
  pane.add(left,weight=1)
  pane.add(right,weight=2)
  self.screen=CalculatorFace(left,self.toggle,self.key_hint)
  self.screen.pack(fill='both',expand=True)
  self.screen.bind('<KeyPress>',lambda e:self.arrow(e,True))
  self.screen.bind('<KeyRelease>',lambda e:self.arrow(e,False))
  self.screen.bind('<FocusOut>',self.blur)
  self.reg=ttk.Label(right,font='TkFixedFont',justify='left')
  self.reg.pack(anchor='w',pady=(4,6))
  controls=ttk.Frame(right)
  controls.pack(fill='x')
  self.kistatus=ttk.Label(controls)
  self.kistatus.pack(side='left')
  ttk.Button(controls,text='Raw KI',command=self.keys).pack(side='right')
  ttk.Button(controls,text='Release all',command=self.release_all).pack(side='right')
  self.hint=ttk.Label(right)
  self.hint.pack(anchor='w',pady=(3,8))
  self.key_hint(None)
  tabs=ttk.Notebook(right);tabs.pack(fill='both',expand=True)
  self.tabs=tabs
  self.disassembly_tab(tabs)
  self.macros=MacroPanel(tabs,self.send_macro,self.release_all)
  self.root.bind('<F6>',self.macros.focus_entry)
  memory=ttk.Frame(tabs,padding=10)
  tabs.add(memory,text='Memory')
  self.memory=memory
  frame=ttk.Frame(memory)
  frame.pack(fill='x')
  ttk.Label(frame,text='Memory (hex)').pack(side='left')
  self.addr=ttk.Entry(frame,width=8)
  self.addr.insert(0,'F800')
  self.addr.pack(side='left',padx=6)
  self.addr.bind('<Return>',lambda e:self.refresh())
  ttk.Button(frame,text='Inspect',command=self.refresh).pack(side='left')
  ttk.Button(frame,text='Edit byte',command=self.edit).pack(side='left')
  self.dump=ttk.Label(memory,font='TkFixedFont',justify='left')
  self.dump.pack(anchor='w',pady=12)
  hist=ttk.Frame(tabs);tabs.add(hist,text='Execution history');self.trace=tk.Text(hist,font=('Consolas',10),width=68,wrap='none');self.trace.pack(fill='both',expand=True)
  self.hist=hist
  tabs.bind('<<NotebookTabChanged>>',lambda e:self.refresh())
  src=ttk.Frame(tabs);tabs.add(src,text='Assembly listing');self.listing=tk.Text(src,font=('Consolas',10),width=68,wrap='none');self.listing.pack(fill='both',expand=True)
  self.status=ttk.Label(self.root,wraplength=1000);self.status.pack(fill='x',padx=8,pady=6);self.root.bind('<F7>',lambda e:self.step());self.root.bind('<F5>',lambda e:self.run());self.root.bind('<F8>',lambda e:self.pause());self.rebuild();self.refresh()
 def disassembly_tab(self,tabs):
  self.dis=ttk.Frame(tabs,padding=(6,6))
  tabs.add(self.dis,text='Disassembly')
  bar=ttk.Frame(self.dis)
  bar.pack(fill='x',pady=(0,6))
  ttk.Label(bar,text='Address').pack(side='left')
  self.browse=ttk.Entry(bar,width=10)
  self.browse.pack(side='left',padx=5)
  self.browse.bind('<Return>',lambda e:self.go_to())
  ttk.Button(bar,text='Go',width=5,command=self.go_to).pack(side='left')
  ttk.Button(bar,text='Show PC',command=self.show_pc).pack(side='left',padx=4)
  ttk.Button(bar,text='Export ASM…',command=self.export_asm).pack(side='right')
  bottom=ttk.Frame(self.dis)
  bottom.pack(side='bottom',fill='x',pady=(6,0))
  self.follow=tk.BooleanVar(value=True)
  ttk.Checkbutton(bottom,text='Follow PC',variable=self.follow,command=self.change_follow).pack(side='left')
  ttk.Button(bottom,text='Toggle breakpoint',command=self.breakpoint).pack(side='right')
  ttk.Style(self.root).configure('Code.Treeview',font='TkFixedFont')
  self.tree=CodeView(self.dis,self.breakpoints)
  self.tree.pack(fill='both',expand=True)
  for k,name,w in [('addr','Address',78),('bytes','Bytes',114),('op','Instruction',255)]:
   self.tree.heading(k,text=name,anchor='w')
   self.tree.column(k,width=w,stretch=(k=='op'))
  self.tree.tag_configure('both',background='#ffd7d7',foreground='#003f8f')
  self.tree.tag_configure('bp',background='#ffd7d7')
  self.tree.tag_configure('pc',background='#d0e9ff')
  self.tree.bind('<Double-1>',lambda e:self.breakpoint() if self.tree.identify_row(e.y) else None)
 def change_follow(self):
  if self.follow.get():self.show_pc()
 def go_to(self):
  try:target=parse_pc(self.browse.get(),self.cpu.code,self.symbol_listing)
  except ValueError as exc:
   messagebox.showerror('Invalid address',str(exc))
   return
  self.follow.set(False)
  self.reveal(target)
 def show_pc(self):
  self.follow.set(True)
  self.reveal(self.cpu.pc)
 def reveal(self,pc):
  self.tree.ensure(pc)
  if self.tree.exists(str(pc)):
   self.browse.delete(0,'end')
   self.browse.insert(0,f'{pc:04X}')
   self.tree.selection_set(str(pc))
   self.tree.focus(str(pc))
   self.center_row(pc)
 def center_row(self,pc):
  self.tree.see(str(pc))
  row=self.tree.bbox(str(pc))
  if row:
   self.tree.yview_scroll((row[1]-self.tree.winfo_height()//2)//row[3],'units')
 def export_asm(self):
  self.pause()
  f=filedialog.asksaveasfilename(title='Export disassembly',defaultextension='.asm',
          initialfile=Path(self.source or 'program').stem+'-disasm.asm',
          filetypes=[('Assembly','*.asm'),('Text','*.txt')])
  if not f:return
  dest=Path(f)
  try:
   if dest.suffix.lower()=='.bin' or (self.source and dest.resolve()==Path(self.source).resolve()):
    raise ValueError('Choose a new .asm file to keep the input intact.')
   text='\n'.join(assembly_lines(self.cpu.code,self.cpu.rom))+'\n'
   dest.write_text(text,encoding='utf-8')
   self.status.config(text=f'Disassembly saved to {dest}')
  except (OSError,ValueError) as exc:messagebox.showerror('Export failed',str(exc))
 def send_macro(self,text):
  try:self.cpu.queue_macro(text)
  except ValueError as exc:
   messagebox.showerror('Invalid sequence',str(exc))
   return
  self.run()
 def load(self,code,label,listing='',rom=False):
  if not code:raise ValueError('Empty binary image')
  cpu=CPU(code,rom)
  self.pause()
  self.source=label
  self.tabs.select(self.dis)
  self.follow.set(True)
  self.browse.delete(0,'end')
  if rom!=self.cpu.rom:self.speed.set(4096 if rom else 64)
  self.cpu=cpu
  self.start_pc=cpu.pc
  self.symbol_listing=listing
  self.pc_text.set(f'{cpu.pc:04X}')
  self.pc_note.set(f'Reset PC: {cpu.pc:04X}')
  self.key_hint(None)
  self.breakpoints.clear()
  self.history.clear()
  self.listing.delete('1.0','end')
  self.listing.insert('1.0',listing)
  self.rebuild()
  self.status.config(text=f'{label}   PC {cpu.pc:04X}   SP {cpu.sp:04X}')
  self.refresh()
  self.center_row(cpu.pc)
 def confirm_rom(self,code):
  return looks_like_rom(code) and messagebox.askyesno('ROM reset vectors detected','Use firmware reset vectors? Select No for a raw program at zero.')
 def open(self,rom=False):
  self.pause()
  f=filedialog.askopenfilename(filetypes=[('Binary','*.bin'),('All files','*')])
  if not f:return
  try:
   code=Path(f).read_bytes()
   self.load(code,f,rom=rom or self.confirm_rom(code))
  except Exception as e:messagebox.showerror('Load failed',str(e))
 def build(self):
  f=filedialog.askopenfilename(filetypes=[('Assembly or C','*.asm *.c'),('All files','*')]);
  if not f:return
  self.pause();p=Path(f)
  try:
   if p.suffix.lower()=='.c':subprocess.run(['ccu8','/T','c','/Om',p.name],cwd=p.parent,check=True,timeout=60);p=p.with_suffix('.asm')
   code,listing=assemble(p.read_text(encoding='utf-8-sig'))
   if not code:raise ValueError('No instructions or data to assemble')
   p.with_suffix('.bin').write_bytes(code)
   self.load(code,str(p),listing,rom=self.confirm_rom(code))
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
  self.follow.set(True)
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
  self.follow.set(True)
  old=self.cpu
  self.cpu=CPU(old.code,old.rom)
  # The image is unchanged, so the decoded operands remain valid.
  self.cpu._decoded=old._decoded
  self.cpu.pc=self.start_pc
  self.pc_text.set(f'{self.start_pc:04X}')
  self.history.clear()
  self.status.config(text=f'Reset to {self.start_pc:04X}. F5 runs, F7 steps.')
  self.refresh()
 def pause(self):
  if self.job is not None:
   self.root.after_cancel(self.job)
   self.job=None
  if self.running:
   self.running=False
   self.refresh()
 def step(self):
  self.pause()
  self.follow.set(True)
  try:
   line=self.cpu.step()
   self.history.append(line)
   self.status.config(text=line)
  except Exception as exc:self.status.config(text=str(exc))
  self.refresh()
 def run(self):
  if self.running:return
  self.running=True
  self.next_frame=self.next_inspection=0
  self.idling=False
  self.tick(True)
 def tick(self,first=False):
  self.job=None
  if not self.running:return
  fast=self.full_speed.get()
  if fast:
   # Give Tk control at least once per short time slice. Redraw separately
   # from CPU execution so the debugger does not set the simulated clock.
   count=16384
   deadline=perf_counter()+0.012
  else:
   try:count=max(1,min(4096,self.speed.get()))
   except tk.TclError:count=64
  cpu=self.cpu
  step=cpu.step
  record=self.history.append
  stops=self.breakpoints
  waits=0
  idle=False
  try:
   for i in range(count):
    if stops and cpu.pc in stops and not (first and i==0):
     self.status.config(text=f'Breakpoint at {cpu.pc:04X}')
     self.pause()
     return
    record(step())
    if cpu.standby:
     waits+=1
     if not (cpu.key_queue or cpu.key_ticks):
      if cpu.mem[0xf042] and not cpu.held:
       idle=True
       break
      if not fast and waits>=4:break
    if fast and (i&255)==255 and perf_counter()>=deadline:break
  except Exception as exc:
   self.status.config(text=str(exc))
   self.pause()
   return
  now=perf_counter()
  newly_idle=idle and not self.idling
  self.idling=idle
  if not fast or now>=self.next_frame or newly_idle:
   # Keep the LCD responsive while limiting expensive debugger scrolling.
   if not fast or newly_idle or now>=self.next_inspection:
    self.status.config(text=self.history[-1])
    self.refresh()
    self.next_inspection=perf_counter()+0.125
   else:self.refresh_face()
   self.next_frame=perf_counter()+(0.125 if idle else 1/30)
  if fast:delay=15 if idle else 1
  else:delay=1 if cpu.key_queue or cpu.key_ticks else (15 if cpu.rom else 40)
  self.job=self.root.after(delay,self.tick)
 def rebuild(self):
  self.tree.load(self.cpu)
  self.oldpc=None
 def breakpoint(self):
  sel=self.tree.selection()
  if not sel:return
  p=int(sel[0])
  self.breakpoints.symmetric_difference_update({p})
  self.tree.item(sel[0],tags=self.tree.row_tags(p))
 def edit(self):
  self.pause()
  try:
   a=int(self.addr.get(),16);v=simpledialog.askstring('Edit byte',f'New hex byte at {a:04X}')
   if v is None:return
   self.cpu.mem[a]=int(v,16);self.refresh()
  except Exception as e:messagebox.showerror('Invalid byte',str(e))
 def release_all(self):
  self.cpu.clear_keys()
  self.refresh()
 def blur(self,event=None):
  self.cpu.held.clear()
  self.cpu.scan()
 def key_hint(self,key):
  if key=='ON':text='ON    Start or resume execution (F5)'
  elif key:text=f'Macro key    {key}     ·     F6 opens input macros'
  elif self.cpu.rom:text='ROM mode. Click once per key or press F6 for input macros.'
  else:text='Click to latch a key. Focus the calculator for arrows. F6 opens macros.'
  self.hint.config(text=text)
 def toggle(self,key):
  if key=='ON':
   self.run()
   return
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
   self.cpu.clear_keys();self.cpu.raw_ki=b[0];self.cpu.mem[0xf040:0xf042]=b;self.refresh()
  except ValueError as e:messagebox.showerror('Invalid input',str(e))
 def export(self):
  f=filedialog.asksaveasfilename(defaultextension='.bin');
  if f:Path(f).write_bytes(self.cpu.mem[0xf800:0xfa00])
 def refresh_face(self):
  c=self.cpu
  self.screen.display(bytes(c.mem[0xf800:0xfa00]))
  pending=len(c.key_queue)
  if c.active_key:progress=f'{c.active_key} down   ·   {pending} queued'
  elif pending:progress=f'{pending} queued'
  elif c.key_ticks:progress='Releasing key…'
  else:progress='Queue empty'
  self.macros.progress.configure(text=progress)
  pressed=c.held | c.latched
  if c.active_key:pressed.add(c.active_key)
  self.screen.pressed(pressed)
 def refresh(self):
  c=self.cpu
  self.refresh_face()
  self.kistatus.config(text=f"KO {c.mem[0xf046]:02X}   KI {c.scan():02X}   "+("Matrix" if c.raw_ki is None else "Raw"))
  regs=[f'R{i}:{v:02X}'.ljust(6) for i,v in enumerate(c.r)]
  self.reg.config(text=' '.join(regs[:8])+'\n'+' '.join(regs[8:])+f'\nPC:{c.pc:04X} SP:{c.sp:04X} EA:{c.ea:04X} C:{c.c} Z:{c.z} S:{c.s} OV:{c.ov} Steps:{c.steps}')
  tab=self.tabs.select()
  if tab==str(self.memory):
   try:
    a=int(self.addr.get(),16)&65535
    self.dump.config(text='\n'.join(f'{(a+i)&65535:04X}: '+' '.join(f'{c.mem[(a+i+j)&65535]:02X}' for j in range(16)) for i in range(0,256,16)))
   except ValueError:self.dump.config(text='Invalid address')
  if tab==str(self.dis) and (self.oldpc!=c.pc or not self.running):
   if self.oldpc is not None and self.tree.exists(str(self.oldpc)):
    self.tree.item(str(self.oldpc),tags=('bp',) if self.oldpc in self.breakpoints else ())
   self.tree.current=c.pc
   if self.follow.get():self.tree.ensure(c.pc)
   if self.tree.exists(str(c.pc)):
    self.tree.item(str(c.pc),tags=self.tree.row_tags(c.pc))
    if self.follow.get():self.tree.see(str(c.pc))
   self.oldpc=c.pc
  if tab==str(self.hist):
   self.trace.delete('1.0','end')
   self.trace.insert('1.0','\n'.join(self.history))
   self.trace.see('end')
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
