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


# --- VHD (dinâmico) ----------------------------------------------------------------------------------------------------
def _soma_complemento(b, pos_ck):
    s = sum(b[:pos_ck]) + sum(b[pos_ck + 4:])
    return ~s & 0xFFFFFFFF


@validador('vhd')
def vhd(j, off, limite, a):
    """VHD dinâmico/diferencial: cópia do rodapé "conectix" no começo (checksum de complemento de 1), cabeçalho "cxsparse"
    em data offset, e a BAT (tabela de alocação). O fim é o maior bloco alocado (bitmap + dados) e o rodapé final.
    VHD fixo não tem cópia do rodapé no início (só no fim): não dá para achar o começo pela assinatura."""
    f = j.ler(off, 512)
    if len(f) < 512 or f[:8] != b'conectix' or u32(f, 12, False) >> 16 != 1 or u32(f, 60, False) not in (3, 4) \
            or u32(f, 64, False) != _soma_complemento(f, 64):
        return None
    dados_off = u64(f, 16, False)
    if not 512 <= dados_off <= 1 << 20 or dados_off % 512:
        return None
    h = j.ler(off + dados_off, 1024)
    if len(h) < 1024:
        return res(min(limite, dados_off + len(h)), 'parcial', 30, tipo='VHD', extensao='vhd', grupo='outro') \
            if len(h) >= 8 and h[:8] == b'cxsparse' else None
    if h[:8] != b'cxsparse' or u32(h, 36, False) != _soma_complemento(h, 36) or u32(h, 24, False) >> 16 != 1:
        return None
    tab, n, bloco = u64(h, 16, False), u32(h, 28, False), u32(h, 32, False)
    if not 1 <= n <= 1 << 21 or tab % 512 or tab < dados_off + 1024 or bloco < 4096 or bloco & (bloco - 1) \
            or bloco > 1 << 30 or tab > a['tamanho_max']:
        return None
    bitmap = -(-((bloco // 512 + 7) // 8) // 512) * 512
    bat_bytes = -(-n * 4 // 512) * 512
    fim = tab + bat_bytes
    if fim + 512 > limite:
        return res(limite, 'parcial', 40, tipo='VHD', extensao='vhd', grupo='outro')
    for v in _tabela_u32(j.ler(off + tab, n * 4), n, True):         # setor onde o bloco começa (big-endian)
        if v != 0xFFFFFFFF:
            if v * 512 < tab + bat_bytes:
                return None
            fim = max(fim, v * 512 + bitmap + bloco)
    if fim + 512 > limite:
        return res(limite, 'parcial', 40, tipo='VHD', extensao='vhd', grupo='outro')
    r = j.ler(off + fim, 512)
    if r[:8] != b'conectix' or len(r) < 512 or u32(r, 64, False) != _soma_complemento(r, 64):
        return res(fim, 'parcial', 40, tipo='VHD', extensao='vhd', grupo='outro')
    return res(fim + 512, 'bom', 100, tipo='VHD', extensao='vhd', grupo='outro')
