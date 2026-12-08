# -*- coding: utf-8 -*-
"""Amostras sintéticas da família e-mail/banco: arquivos pequenos montados em Python (nenhum arquivo de cliente)."""
import struct
import zlib

import amostras as A


# --- PST / OST / PAB ---------------------------------------------------------------------------------------------
def crc_pst(dados):
    """CRC do PST: CRC-32 padrão com semente 0 e sem inversão final (escrito aqui por conta própria, sem usar o validador)."""
    r = 0
    for b in dados:
        r ^= b
        for _ in range(8):
            r = (r >> 1) ^ 0xEDB88320 if r & 1 else r >> 1
    return r


def pst(cliente=b'SM', versao=23, eof=0x42600, semente=7):
    """PST com cabeçalho coerente, mapas de alocação em 0x4400 + n * 0x3E000 e as páginas raiz da NBT (0x4600) e da BBT
    (0x4800 ou 0x5000, nas de 4096 bytes). O miolo é aleatório. `eof` precisa ser múltiplo de 512."""
    unicode_ = versao >= 23
    pag = 4096 if versao >= 36 else 512
    nbt, bbt = (0x4600, 0x4800) if pag == 512 else (0x5000, 0x6000)
    ultima = 0x4400 + (eof - 0x4400 - 512) // 0x3E000 * 0x3E000
    dados = bytearray(A.aleatorio(eof, semente))
    h = bytearray(564 if unicode_ else 512)
    h[0:4] = b'!BDN'
    h[8:10] = cliente
    struct.pack_into('<HH', h, 10, versao, 19)
    h[14] = h[15] = 1
    if unicode_:
        struct.pack_into('<QQ', h, 184, eof, ultima)
        struct.pack_into('<QQQQ', h, 216, 4, nbt, 8, bbt)
    else:
        struct.pack_into('<II', h, 168, eof, ultima)
        struct.pack_into('<IIII', h, 184, 4, nbt, 8, bbt)
    struct.pack_into('<I', h, 4, crc_pst(bytes(h[8:479])))
    dados[:len(h)] = h
    dados[len(h):0x4400] = bytes(0x4400 - len(h))
    tr = 16 if unicode_ else 12
    for ib, tp, pt in ((nbt, pag, 0x81), (bbt, pag, 0x80)):
        dados[ib + tp - tr: ib + tp - tr + 2] = bytes([pt, pt])
    for ib in range(0x4400, eof, 0x3E000):                  # cada mapa de alocação termina com o trailer 0x84
        dados[ib + 512 - tr: ib + 512 - tr + 2] = b'\x84\x84'
    return bytes(dados)
