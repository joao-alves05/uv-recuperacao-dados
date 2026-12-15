# -*- coding: utf-8 -*-
"""Amostras sintéticas de sistema para os testes: PFX, PEM, PE, TTF/OTF e hive do registro."""
import base64
import random
import struct


def aleatorio(n, semente=1):
    return random.Random(semente).randbytes(n)


# --- PFX -------------------------------------------------------------------------------------------------------------
def _compr(n, dois=False):
    if dois or n >= 256:
        return b'\x82' + n.to_bytes(2, 'big')
    return bytes([n]) if n < 128 else b'\x81' + bytes([n])


def _der(tag, corpo, dois=False):
    return bytes([tag]) + _compr(len(corpo), dois) + corpo


def pfx(tamanho=2400, mac=True, semente=1):
    conteudo = _der(0x04, aleatorio(tamanho, semente), True)
    auth = _der(0x30, b'\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x07\x01' + _der(0xA0, conteudo, True), True)
    macdata = _der(0x30, _der(0x30, _der(0x30, b'\x06\x05\x2b\x0e\x03\x02\x1a\x05\x00') + _der(0x04, aleatorio(20, 4)))
                   + _der(0x04, aleatorio(8, 5)) + b'\x02\x02\x07\xd0') if mac else b''
    return _der(0x30, b'\x02\x01\x03' + auth + macdata, True)


# --- PEM -------------------------------------------------------------------------------------------------------------
def pem(rotulo=b'CERTIFICATE', n=900, fim=b'\n', semente=2, cabecalhos=b''):
    b64 = base64.b64encode(aleatorio(n, semente))
    linhas = [b64[i:i + 64] for i in range(0, len(b64), 64)]
    return (b'-----BEGIN ' + rotulo + b'-----' + fim + cabecalhos + fim.join(linhas) + fim
            + b'-----END ' + rotulo + b'-----' + fim)


# --- PE --------------------------------------------------------------------------------------------------------------
def pe(mais=False, dll=False, sys=False, cert=0):
    lf = 0x80
    dos = b'MZ' + bytes(58) + struct.pack('<I', lf) + bytes(lf - 64)
    soh = 240 if mais else 224
    carac = 0x0022 | (0x2000 if dll else 0)
    coff = struct.pack('<HHIIIHH', 0x8664 if mais else 0x14C, 2, 0, 0, 0, soh, carac)
    opt = bytearray(soh)
    struct.pack_into('<H', opt, 0, 0x20B if mais else 0x10B)
    struct.pack_into('<I', opt, 60, 0x200)
    struct.pack_into('<H', opt, 68, 1 if sys else 3)
    dir_ini = 112 if mais else 96
    struct.pack_into('<I', opt, dir_ini - 4, 16)
    if cert:
        struct.pack_into('<II', opt, dir_ini + 32, 0x600, cert)
    secoes = b''
    for k, (nome, ptr) in enumerate(((b'.text', 0x200), (b'.data', 0x400))):
        secoes += struct.pack('<8sIIIIIIHHI', nome, 0x200, 0x1000 * (k + 1), 0x200, ptr, 0, 0, 0, 0, 0x60000020)
    cab = (dos + b'PE\0\0' + coff + bytes(opt) + secoes)
    cab += bytes(0x200 - len(cab))
    return cab + aleatorio(0x200, 11) + aleatorio(0x200, 12) + (aleatorio(cert, 13) if cert else b'')


# --- TTF / OTF -------------------------------------------------------------------------------------------------------
def fonte(cff=False, semente=1):
    head = bytearray(54)
    struct.pack_into('>I', head, 12, 0x5F0F3CF5)
    tabelas = {b'head': bytes(head), b'maxp': aleatorio(32, semente), b'cmap': aleatorio(70, semente + 1),
               b'name': aleatorio(123, semente + 2), (b'CFF ' if cff else b'glyf'): aleatorio(500, semente + 3)}
    n = len(tabelas)
    sel = n.bit_length() - 1
    cab = (b'OTTO' if cff else b'\0\1\0\0') + struct.pack('>HHHH', n, 16 << sel, sel, n * 16 - (16 << sel))
    pos, dir_, corpo = 12 + n * 16, b'', b''
    for tag in sorted(tabelas):
        t = tabelas[tag]
        dir_ += tag + struct.pack('>III', 0, pos + len(corpo), len(t))
        corpo += t + bytes(-len(t) % 4)
    return cab + dir_ + corpo


# --- REG -------------------------------------------------------------------------------------------------------------
def reg(hbins=4):
    h = bytearray(4096)
    h[:4] = b'regf'
    struct.pack_into('<IIQIIIIIII', h, 4, 7, 7, 132000000000000000, 1, 5, 0, 1, 0x20, hbins * 4096, 1)
    ck = 0
    for k in range(127):
        ck ^= struct.unpack_from('<I', h, k * 4)[0]
    struct.pack_into('<I', h, 508, ck or 1)
    saida = bytes(h)
    for i in range(hbins):
        saida += b'hbin' + struct.pack('<III', i * 4096, 4096, 0) + bytes(4) + aleatorio(4096 - 20, 30 + i)
    return saida
