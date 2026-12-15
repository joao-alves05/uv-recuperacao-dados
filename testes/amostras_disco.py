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
