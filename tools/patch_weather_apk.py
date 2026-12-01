
# -*- coding: utf-8 -*-
"""把天气 App(.035) 的接口域名改成本机反代，供现场复现。

做法：在 classes2.dex 里原地等长替换一个零引用字符串槽（string@18949，原本是
40 字节的 "https://api.twibida.com/tcm/v1/instance/"，无任何代码引用），写成
40 字节的 "https://127.0.0.1:8899/aaaaaaaaaaaaaaaa/"；再把 Lbk2;-><init> 里
const-string 的字符串索引 18959 改成 18949。

两个硬约束（改变任何一条都会失败）：
  1. 长度必须完全相等 —— 缩短 string_data 会让 ART 判定后续字符串边界错误，
     报 "String data shorter than indicated utf16_size"，直接 NoClassDefFoundError。
  2. 必须以 '/' 结尾 —— Retrofit 的 baseUrl 校验要求，否则启动即
     IllegalArgumentException: baseUrl must end in /。
另外替换后的字符串必须仍严格排在 string_ids 顺序里（第 8 位 '1' < 'a'，成立）。

产物是未签名 APK，之后用 uber-apk-signer 签名再 adb install -r。
见 docs/abnormal-weather-adb-audit.md 第 2 节。
"""
import binascii, hashlib, io, os, struct, zipfile, zlib

SRC = r'D:\代码\phone-remote\tools\_tmp_weather_base.apk'
DST = r'D:\代码\phone-remote\tools\_tmp_weather_patched7.apk'
URL = b'https://127.0.0.1:8899/' + b'a' * 16 + b'/'
IDX, OLD_IDX = 18949, 18959
assert len(URL) == 40


def uleb(d, off):
    r = 0; s = 0
    while True:
        b = d[off]; off += 1
        r |= (b & 0x7f) << s
        if b < 0x80: break
        s += 7
    return r, off


raw = open(SRC, 'rb').read()
z = zipfile.ZipFile(io.BytesIO(raw))
info = z.getinfo('classes2.dex')
dex = bytearray(z.read('classes2.dex'))
sis, sio = struct.unpack('<II', dex[56:64])
off = struct.unpack('<I', dex[sio + 4 * IDX: sio + 4 * IDX + 4])[0]
ln, p = uleb(dex, off)
assert ln == 40 and dex[p + ln] == 0, (ln, bytes(dex[p:p+ln]))
dex[p:p + ln] = URL

pat = bytes([0x1a, 0x01, OLD_IDX & 0xff, OLD_IDX >> 8])
hits, i = [], 0
while True:
    i = dex.find(pat, i)
    if i < 0: break
    hits.append(i); i += 1
assert len(hits) == 1, hits
struct.pack_into('<H', dex, hits[0] + 2, IDX)

dex[12:32] = hashlib.sha1(bytes(dex[32:])).digest()
dex[8:12] = struct.pack('<I', zlib.adler32(bytes(dex[12:])) & 0xffffffff)

lh = info.header_offset
nlen, elen = struct.unpack('<HH', raw[lh + 26:lh + 30])
data_off = lh + 30 + nlen + elen
assert raw[data_off:data_off + len(dex)] == z.read('classes2.dex')
out = bytearray(raw)
out[data_off:data_off + len(dex)] = dex
crc = binascii.crc32(bytes(dex)) & 0xffffffff
out[lh + 14:lh + 18] = struct.pack('<I', crc)
pos, patched = 0, 0
while True:
    pos = raw.find(b'PK\x01\x02', pos)
    if pos < 0: break
    clen = struct.unpack('<H', raw[pos + 28:pos + 30])[0]
    if raw[pos + 46:pos + 46 + clen] == b'classes2.dex':
        out[pos + 16:pos + 20] = struct.pack('<I', crc); patched += 1
    pos += 4
assert patched == 1
open(DST, 'wb').write(bytes(out))
print('wrote', DST, os.path.getsize(DST))

d2 = zipfile.ZipFile(DST).read('classes2.dex')
sio2 = struct.unpack('<I', d2[60:64])[0]
offs = struct.unpack('<%dI' % sis, d2[sio2:sio2 + 4 * sis])
def rawstr(i):
    n, o = uleb(d2, offs[i]); return d2[o:d2.index(0, o)]
def units(bs):
    u, k = [], 0
    while k < len(bs):
        b = bs[k]
        if b < 0x80: u.append(b); k += 1
        elif (b & 0xE0) == 0xC0: u.append(((b&0x1f)<<6)|(bs[k+1]&0x3f)); k += 2
        else: u.append(((b&0x0f)<<12)|((bs[k+1]&0x3f)<<6)|(bs[k+2]&0x3f)); k += 3
    return tuple(u)
prev, bad = None, []
for k in range(sis):
    c = units(rawstr(k))
    if prev is not None and c < prev: bad.append(k)
    prev = c
print('out-of-order:', bad, '(baseline was [2,16747,16751,31987,...])')
print('slot:', rawstr(IDX))
print('testzip:', zipfile.ZipFile(DST).testzip())