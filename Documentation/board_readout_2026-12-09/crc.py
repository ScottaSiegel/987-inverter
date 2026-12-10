def stm32crc(words):
    c=0xFFFFFFFF
    for w in words:
        c^=w
        for _ in range(32):
            c=((c<<1)^0x04C11DB7)&0xFFFFFFFF if c&0x80000000 else (c<<1)&0xFFFFFFFF
    return c
