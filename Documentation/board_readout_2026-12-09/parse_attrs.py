import struct,sys,json
f=open('dump/flash_128k.bin','rb').read(); B=0x08000000
def cstr(a):
    o=a-B
    if not (0<=o<len(f)): return None
    e=f.find(b'\0',o); s=f[o:e]
    if e-o>400: return None
    try: s=s.decode('utf-8')
    except: return None
    return s if all(ord(c)>=32 for c in s) else None
# find attribute table start: entry with name 'boost'?
# scan for 24-byte entries whose name ptr points to a valid identifier
ents=[]
i=f.find(struct.pack('<iii',0,3196,3196)+struct.pack('<H',164))-12
# walk backward to start of table
def ok(o):
    c,n,u,mn,mx,df,pid,t=struct.unpack_from('<IIIiiiHH',f,o)
    return (c==0 or cstr(c) is not None) and cstr(n) is not None and (u==0 or cstr(u) is not None) and t in (0,1,2) and pid<10000
s=i
while ok(s-28): s-=28
o=s
while ok(o):
    c,n,u,mn,mx,df,pid,t=struct.unpack_from('<IIIiiiHH',f,o)
    ents.append(dict(cat=cstr(c),name=cstr(n),unit=cstr(u) if u else "",min=mn/32,max=mx/32,default=df/32,id=pid,type=t)); o+=28
print("table @",hex(B+s),"entries",len(ents),file=sys.stderr)
json.dump(ents,open('attrs.json','w'),indent=0)
