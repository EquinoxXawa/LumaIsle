"""短文本二维码：QR Model 2，版本 1–5、L 级单块、UTF-8 ECI、固定掩模 0。"""
from PySide6 import QtGui, QtCore


def _ecc(data, degree):
    def mul(x,y):
        out = 0
        while y:
            if y & 1:
                out ^= x
            x = (x<<1) ^ (0x11d if x & 128 else 0)
            y >>= 1
        return out
    poly = [1]
    root = 1
    for _ in range(degree):
        nxt = poly+[0]
        for j,b in enumerate(poly):
            nxt[j+1] ^= mul(b,root)
        root = mul(root,2)
        poly = nxt
    parity = [0]*degree
    for byte in data:
        factor = byte^parity[0]
        parity = [a^mul(b,factor) for a,b in zip(parity[1:]+[0],poly[1:])]
    return parity


def matrix(text):
    raw=text.encode('utf-8')
    for version,(capacity,degree) in enumerate(((19,7),(34,10),(55,15),(80,20),(108,26)),1):
        if len(raw)+3<=capacity:
            break
    else:
        raise ValueError('请选择不超过 105 个 UTF-8 字节的短文本。')
    # ECI 26 / byte mode / byte count
    data=[0x71,0xa4,len(raw),*raw]
    if len(data)<capacity:
        data.append(0)
    data.extend([0xec,0x11][j%2] for j in range(capacity-len(data)))
    data.extend(_ecc(data,degree))
    n=17+4*version
    cells=[[None]*n for _ in range(n)]
    for j in range(n):
        cells[6][j]=cells[j][6]=not j%2
    for cx,cy in ((3,3),(3,n-4),(n-4,3)):
        for y in range(max(0,cy-4),min(n,cy+5)):
            for x in range(max(0,cx-4),min(n,cx+5)):
                cells[y][x]=max(abs(y-cy),abs(x-cx)) not in (2,4)
    if version>1:
        for dy in range(-2,3):
            for dx in range(-2,3):
                cells[n-7+dy][n-7+dx]=max(abs(dx),abs(dy))!=1
    # 两份格式位按低位在先写入。
    a=[(8,y) for y in (0,1,2,3,4,5,7,8)]+[(x,8) for x in (7,5,4,3,2,1,0)]
    b=[(n-1-j,8) for j in range(8)]+[(8,n-7+j) for j in range(7)]
    for locations in (a,b):
        for j,(x,y) in enumerate(locations):
            cells[y][x]=bool((0x77c4>>j)&1)
    cells[n-8][8]=True
    bits=iter((byte>>j)&1 for byte in data for j in range(7,-1,-1))
    right=n-1
    up=True
    while right>0:
        if right==6:
            right-=1
        for y in (range(n-1,-1,-1) if up else range(n)):
            for x in (right,right-1):
                if cells[y][x] is None:
                    cells[y][x]=bool(next(bits,0)) ^ ((x+y)%2==0)
        right-=2
        up=not up
    return cells


def render(text):
    cells=matrix(text)
    size=len(cells)+8
    image=QtGui.QImage(size,size,QtGui.QImage.Format.Format_RGB32)
    image.fill(QtCore.Qt.GlobalColor.white)
    for y,row in enumerate(cells):
        for x,ink in enumerate(row):
            if ink:
                image.setPixel(x+4,y+4,0xff000000)
    return image.scaled(size*10,size*10,QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                        QtCore.Qt.TransformationMode.FastTransformation)
