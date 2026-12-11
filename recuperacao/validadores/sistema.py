# -*- coding: utf-8 -*-
"""Validadores de sistema: certificados (PFX/P12, PEM), executáveis PE, fontes TrueType/OpenType e hives do registro."""
import re

from ._base import res, u16, u32
from ._registro import validador


# --- PFX / P12 (PKCS#12, DER) ------------------------------------------------------------------------------------------
_OID_PKCS7_DATA = bytes.fromhex('2A864886F70D010701')


def _der_comprimento(b, o):
    """(valor, bytes usados) do comprimento DER em b[o:]; None se faltar byte ou for indefinido."""
    if o >= len(b):
        return None
    n = b[o]
    if n < 0x80:
        return n, 1
    k = n & 0x7F
    if not 1 <= k <= 4 or o + 1 + k > len(b):
        return None
    return int.from_bytes(b[o + 1:o + 1 + k], 'big'), 1 + k


@validador('pfx')
def pfx(j, off, limite, a):
    """PFX/P12: SEQUENCE 3082 + tamanho de 2 bytes, versão 3 (020103), authSafe (ContentInfo 3082) com o OID pkcs7-data
    logo no começo, o conteúdo (A0 82 .. 04 82 ..) fechando o authSafe e, se houver, o MacData fechando exatamente o
    tamanho DER total (4 + tamanho). Se a mídia acaba antes do fim declarado, sai parcial até onde há dados."""
    h = j.ler(off, 30)
    if len(h) < 30 or h[:2] != b'\x30\x82' or h[4:7] != b'\x02\x01\x03' or h[7:9] != b'\x30\x82':
        return None
    total = 4 + u16(h, 2, False)
    interno = u16(h, 9, False)
    if h[11:13] != b'\x06\x09' or h[13:22] != _OID_PKCS7_DATA or h[22] != 0xA0:
        return None
    fim_auth = 7 + 4 + interno                     # onde o authSafe termina, a partir do início do arquivo
    if h[23] != 0x82 or h[26] != 0x04 or h[27] != 0x82 or 22 + 4 + u16(h, 24, False) != fim_auth \
            or u16(h, 24, False) != u16(h, 28, False) + 4:
        return None                                # A0 82 .. 04 82 ..: o conteúdo de dados tem de fechar o authSafe
    if total < 64 or fim_auth > total or total > a['tamanho_max']:
        return None
    if total > limite:
        return res(limite, 'parcial', 40, tipo='PFX', extensao='pfx', grupo='documento')
    if fim_auth < total:                           # sobra o MacData: SEQUENCE que fecha o tamanho total
        m = j.ler(off + fim_auth, 8)
        c = _der_comprimento(m, 1) if m[:1] == b'\x30' else None
        if not c or fim_auth + 1 + c[1] + c[0] != total:
            return None
    return res(total, 'bom', 100, tipo='PFX', extensao='pfx', grupo='documento')
