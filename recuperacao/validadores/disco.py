# -*- coding: utf-8 -*-
"""Validadores de imagem de disco: ISO9660, VHD, VHDX, VDI, VMDK (sparse), QCOW2 e WIM."""
import array
import sys
import uuid

from ._base import res, u16, u32, u64
from ._registro import validador


def _tabela(codigo, tam, dados, n, big=False):
    t = array.array(codigo)
    t.frombytes(dados[:min(len(dados), n * tam) // tam * tam])
    if (sys.byteorder == 'big') != big:
        t.byteswap()
    return t


def _tabela_u32(dados, n, big=False):
    return _tabela('I', 4, dados, n, big)


def _tabela_u64(dados, n, big=False):
    return _tabela('Q', 8, dados, n, big)


# --- ISO9660 ---------------------------------------------------------------------------------------------------------
@validador('iso9660')
def iso9660(j, off, limite, a):
    """ISO9660: o PVD fica em 0x8000 ("\\x01CD001\\x01"), com campos duplos (LE/BE) que se repetem, o registro do diretório
    raiz coerente e, depois dele, os descritores até o terminador (tipo 255). O tamanho é volume space size x block size.
    A assinatura está no offset 32768: `off` é o início do arquivo, a 32768 bytes antes do PVD."""
    pvd = j.ler(off + 32768, 2048)
    if len(pvd) < 2048 or pvd[:7] != b'\x01CD001\x01' or pvd[8] != 0:
        return None
    vss, bs = u32(pvd, 80), u16(pvd, 128)
    if vss != u32(pvd, 84, False) or bs != u16(pvd, 130, False) or bs not in (512, 1024, 2048, 4096):
        return None
    raiz = pvd[156:190]
    if raiz[0] != 34 or raiz[32] != 1 or raiz[33] != 0 or not raiz[25] & 2 or u32(raiz, 2) != u32(raiz, 6, False) \
            or u32(raiz, 2) >= vss:
        return None
    tam = vss * bs
    if tam < 32768 + 2 * 2048 or tam > a['tamanho_max']:
        return None
    terminador, cortado = False, False
    for k in range(1, 40):
        pos = 32768 + 2048 * k
        d = j.ler(off + pos, 7) if pos + 7 <= limite else b''
        if len(d) < 7:
            cortado = True
            break
        if d[1:6] != b'CD001' or d[6] != 1 or d[0] not in (0, 1, 2, 3, 255):
            return None
        if d[0] == 255:
            terminador = True
            break
    if not terminador and not cortado:
        return None
    if tam > limite or cortado:
        return res(min(tam, limite), 'parcial', 40, tipo='ISO', extensao='iso', grupo='outro')
    return res(tam, 'bom', 100, tipo='ISO', extensao='iso', grupo='outro')
