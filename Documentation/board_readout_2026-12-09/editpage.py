import struct,sys; sys.path.insert(0,'.')
from crc import stm32crc
binf,pagein,pageout=sys.argv[1:4]; changes=dict((k,float(v)) for k,v in (a.split('=') for a in sys.argv[4:]))
b=open(binf,'rb').read(); B=0x08001000
DATA_LOAD=0x0800d8fc; N=0x238//4                      # from local ELF: _data_loadaddr, sizeof(Param::values)
att=[struct.unpack_from('<IIIiiiHH',b,DATA_LOAD-B+0x238+k*28) for k in range(N)]
cs=lambda a:(lambda o:b[o:b.find(b'\0',o)].decode())(a-B)
names=[cs(a[1]) for a in att]; assert names[0]=='boost'
p=bytearray(open(pagein,'rb').read()); NUM=127
assert stm32crc(struct.unpack_from('<%dI'%(2*NUM),p,0))==struct.unpack_from('<I',p,NUM*8)[0], "input page CRC bad"
for k,v in changes.items():
    i=names.index(k); key,d,fl,old=struct.unpack_from('<HBBi',p,i*8)
    assert key==att[i][6] and att[i][7]==0 and att[i][3]<=v*32<=att[i][4], k
    new=int(round(v*32)); struct.pack_into('<HBBi',p,i*8,key,d,fl,new)
    print("%s (idx %d, id %d): %g -> %g   RAM addr 0x%08x"%(k,i,key,old/32,new/32,0x20000000+4*i))
struct.pack_into('<I',p,NUM*8,stm32crc(struct.unpack_from('<%dI'%(2*NUM),p,0)))
open(pageout,'wb').write(p)
nd=[(names[i],struct.unpack_from('<i',p,i*8+4)[0]/32) for i in range(min(NUM,N)) if att[i][7]==0 and struct.unpack_from('<i',p,i*8+4)[0]!=att[i][5]]
print("page non-defaults:",nd); print("udc idx",names.index('udc'),"addr 0x%08x"%(0x20000000+4*names.index('udc')))
