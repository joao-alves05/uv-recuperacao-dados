# -*- coding: utf-8 -*-
"""Amostras sintéticas de imagem de disco para os testes: ISO9660, VHD, VHDX, VDI, VMDK, QCOW2 e WIM (nada de disco real)."""
import random
import struct
import uuid
import zlib


def aleatorio(n, semente=1):
    return random.Random(semente).randbytes(n)


# --- ISO9660 ---------------------------------------------------------------------------------------------------------
def iso(blocos=60, semente=1):
    d = bytearray(aleatorio(blocos * 2048, semente))
    d[:32768] = aleatorio(32768, semente + 50)
    pvd = bytearray(2048)
    pvd[:7] = b'\x01CD001\x01'
    struct.pack_into('<I', pvd, 80, blocos)
    struct.pack_into('>I', pvd, 84, blocos)
    struct.pack_into('<H', pvd, 128, 2048)
    struct.pack_into('>H', pvd, 130, 2048)
    raiz = bytearray(34)
    raiz[0] = 34
    struct.pack_into('<I', raiz, 2, 20)
    struct.pack_into('>I', raiz, 6, 20)
    struct.pack_into('<I', raiz, 10, 2048)
    struct.pack_into('>I', raiz, 14, 2048)
    raiz[25] = 2
    struct.pack_into('<H', raiz, 28, 1)
    struct.pack_into('>H', raiz, 30, 1)
    raiz[32] = 1
    pvd[156:190] = raiz
    d[32768:34816] = pvd
    d[34816:34816 + 2048] = b'\xffCD001\x01' + bytes(2041)
    return bytes(d)


# --- VHD (dinâmico) ----------------------------------------------------------------------------------------------------
def _ck(b, pos):
    return ~(sum(b[:pos]) + sum(b[pos + 4:])) & 0xFFFFFFFF


def vhd(blocos_usados=4, bloco=8192, entradas=8, semente=1):
    rod = bytearray(512)
    rod[:8] = b'conectix'
    struct.pack_into('>IIQ', rod, 8, 2, 0x10000, 512)
    struct.pack_into('>QQ', rod, 40, entradas * bloco, entradas * bloco)
    struct.pack_into('>I', rod, 60, 3)
    rod[68:84] = aleatorio(16, semente + 9)
    struct.pack_into('>I', rod, 64, _ck(rod, 64))
    cab = bytearray(1024)
    cab[:8] = b'cxsparse'
    struct.pack_into('>QQIII', cab, 8, 0xFFFFFFFFFFFFFFFF, 1536, 0x10000, entradas, bloco)
    struct.pack_into('>I', cab, 36, _ck(cab, 36))
    bat_bytes = -(-entradas * 4 // 512) * 512
    bat = bytearray(b'\xff' * bat_bytes)
    corpo = b''
    prox = (1536 + bat_bytes) // 512
    bitmap = 512
    for i in range(blocos_usados):
        struct.pack_into('>I', bat, i * 4, prox)
        corpo += aleatorio(bitmap + bloco, semente + i)
        prox += (bitmap + bloco) // 512
    return bytes(rod) + bytes(cab) + bytes(bat) + corpo + bytes(rod)


# --- VHDX ------------------------------------------------------------------------------------------------------------
_T = []
for _i in range(256):
    _c = _i
    for _ in range(8):
        _c = (_c >> 1) ^ 0x82F63B78 if _c & 1 else _c >> 1
    _T.append(_c)


def _crc32c(dados):
    c = 0xFFFFFFFF
    for b in dados:
        c = _T[(c ^ b) & 0xFF] ^ (c >> 8)
    return c ^ 0xFFFFFFFF


MB = 1 << 20


def vhdx(payload=2, pai=False):
    g = lambda s: uuid.UUID(s).bytes_le
    tipo = bytearray(65536)
    tipo[:8] = b'vhdxfile'
    tipo[8:8 + 18] = 'sintetico'.encode('utf-16-le')
    cabs = b''
    for seq in (7, 8):
        c = bytearray(4096)
        c[:4] = b'head'
        struct.pack_into('<Q', c, 8, seq)
        c[16:32] = aleatorio(16, seq)
        struct.pack_into('<HHIQ', c, 64, 0, 1, MB, MB)
        struct.pack_into('<I', c, 4, _crc32c(bytes(c)))
        cabs += bytes(c) + bytes(65536 - 4096)
    reg = bytearray(65536)
    reg[:4] = b'regi'
    struct.pack_into('<I', reg, 8, 2)
    reg[16:32] = g('2DC27766-F623-4200-9D64-115E9BFD4A08')
    struct.pack_into('<QII', reg, 32, 2 * MB, MB, 1)
    reg[48:64] = g('8B7CA206-4790-4B9A-B8FE-575F050F886E')
    struct.pack_into('<QII', reg, 64, 3 * MB, MB, 1)
    struct.pack_into('<I', reg, 4, _crc32c(bytes(reg)))
    meta = bytearray(MB)
    meta[:8] = b'metadata'
    struct.pack_into('<H', meta, 10, 1)
    meta[32:48] = g('CAA16737-FA36-4D43-B3B6-33F0AA44E76B')
    struct.pack_into('<III', meta, 48, 65536, 8, 4)
    struct.pack_into('<II', meta, 65536, MB, 2 if pai else 0)
    bat = bytearray(MB)
    for i in range(payload):
        struct.pack_into('<Q', bat, i * 8, (4 + i) << 20 | 6)
    log = aleatorio(4096, 3) + bytes(MB - 4096)
    corpo = b''.join(aleatorio(3000, 40 + i) + bytes(MB - 3000) for i in range(payload))
    return bytes(tipo) + cabs + bytes(reg) + bytes(MB - 262144) + log + bytes(bat) + bytes(meta) + corpo


# --- VDI -------------------------------------------------------------------------------------------------------------
def vdi(bloco=8192, mapa=(0, 0xFFFFFFFF, 1, 0xFFFFFFFE), semente=1):
    alocados = len([m for m in mapa if m < 0xFFFFFFFE])
    h = bytearray(1024)
    h[:64] = b'<<< Oracle VM VirtualBox Disk Image >>>\n'.ljust(64, b'\0')
    struct.pack_into('<IIII', h, 64, 0xBEDA107F, 0x10001, 400, 1)
    struct.pack_into('<II', h, 340, 512, 1024)
    struct.pack_into('<I', h, 360, 512)
    struct.pack_into('<QII', h, 368, len(mapa) * bloco, bloco, 0)
    struct.pack_into('<II', h, 384, len(mapa), alocados)
    h[392:408] = aleatorio(16, semente)
    for i, m in enumerate(mapa):
        struct.pack_into('<I', h, 512 + 4 * i, m)
    return bytes(h) + b''.join(aleatorio(bloco, semente + i) for i in range(alocados))


# --- VMDK ------------------------------------------------------------------------------------------------------------
def vmdk(graos=6, semente=1):
    h = bytearray(512)
    h[:4] = b'KDMV'
    struct.pack_into('<IIQQQQ', h, 4, 1, 3, 4096, 8, 1, 20)
    struct.pack_into('<IQQQ', h, 44, 512, 21, 26, 32)
    h[73:77] = b'\n \r\n'
    desc = b'# Disk DescriptorFile\nversion=1\nCID=fffffffe\ncreateType="monolithicSparse"\n'.ljust(20 * 512, b'\0')
    gt = bytearray(2048)
    for i in range(graos):
        struct.pack_into('<I', gt, 4 * i, 32 + 8 * i)
    rgd = struct.pack('<I', 22).ljust(512, b'\0')
    gd = struct.pack('<I', 27).ljust(512, b'\0')
    return (bytes(h) + desc + rgd + bytes(gt) + gd + bytes(gt) + bytes(512)
            + b''.join(aleatorio(4096, semente + i) for i in range(graos)))


# --- QCOW2 -----------------------------------------------------------------------------------------------------------
def qcow2(dados=3, semente=1):
    cl = 4096
    h = bytearray(cl)
    h[:4] = b'QFI\xfb'
    struct.pack_into('>IQIIQIIQIIQ', h, 4, 3, 0, 0, 12, 2 * MB, 0, 2, cl, 0, 0, 0)
    struct.pack_into('>Q', h, 48, 2 * cl)
    struct.pack_into('>I', h, 56, 1)
    struct.pack_into('>I', h, 100, 104)
    l1 = bytearray(cl)
    struct.pack_into('>Q', l1, 0, 1 << 63 | 4 * cl)
    rc = bytearray(cl)
    struct.pack_into('>Q', rc, 0, 3 * cl)
    l2 = bytearray(cl)
    for i in range(dados):
        struct.pack_into('>Q', l2, 8 * i, 1 << 63 | (5 + i) * cl)
    return (bytes(h) + bytes(l1) + bytes(rc) + aleatorio(cl, semente) + bytes(l2)
            + b''.join(aleatorio(cl, semente + 1 + i) for i in range(dados)))


# --- WIM -------------------------------------------------------------------------------------------------------------
def wim(semente=1):
    dados = aleatorio(1000, semente)
    tab_off, tab_tam = 208 + len(dados), 150
    xml = '<WIM><TOTALBYTES>1558</TOTALBYTES><IMAGE INDEX="1"><NAME>sintetica</NAME></IMAGE></WIM>'.encode('utf-16-le')
    xml = (b'\xff\xfe' + xml).ljust(200, b'\0')
    xml_off = tab_off + tab_tam
    h = bytearray(208)
    h[:8] = b'MSWIM\0\0\0'
    struct.pack_into('<IIII', h, 8, 208, 0x10D00, 0, 32768)
    h[24:40] = aleatorio(16, semente + 5)
    struct.pack_into('<HHI', h, 40, 1, 1, 1)
    for pos, o, t in ((48, tab_off, tab_tam), (72, xml_off, len(xml))):
        h[pos:pos + 7] = t.to_bytes(7, 'little')
        struct.pack_into('<QQ', h, pos + 8, o, t)
    return bytes(h) + dados + aleatorio(tab_tam, semente + 2) + xml
