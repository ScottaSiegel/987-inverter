import struct,sys; sys.path.insert(0,'.')
from crc import stm32crc
ram,flash,out=sys.argv[1:4]; changes=dict((k,float(v)) for k,v in (a.split('=') for a in sys.argv[4:]))
r=open(ram,'rb').read(); f=open(flash,'rb').read(); B=0x08000000
N=142; NUM=127
vals=list(struct.unpack_from('<%di'%N,r,0)); att=[struct.unpack_from('<IIIiiiHH',r,0x238+k*28) for k in range(N)]
flags=r[0x1235:0x1235+N]; names=[(lambda o:f[o:f.find(b'\0',o)].decode())(a[1]-B) for a in att]
assert names[0]=='boost' and 'potmode' in names, "RAM layout mismatch"
for k,v in changes.items():
    i=names.index(k); assert att[i][7]==0 and att[i][3]<=v*32<=att[i][4], k; vals[i]=int(round(v*32))
print("saved non-defaults:",[(names[i],vals[i]/32) for i in range(N) if att[i][7]==0 and vals[i]!=att[i][5]])
page=bytearray(b'\xff'*1024)
for i in range(NUM):
    if i<N and att[i][7]==0: struct.pack_into('<HBBi',page,i*8,att[i][6],0xFF,flags[i],vals[i])
struct.pack_into('<I',page,NUM*8,stm32crc(struct.unpack_from('<%dI'%(2*NUM),page,0)))
open(out,'wb').write(page)
