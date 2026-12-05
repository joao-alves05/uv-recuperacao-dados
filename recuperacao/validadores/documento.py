# -*- coding: utf-8 -*-
"""Validadores de documento: PDF, OLE2 (DOC, XLS, PPT) e RTF."""
import re
import struct

from ._base import (res, u16, u32, _data, _ate_zeros)
from ._registro import validador


# --- PDF -------------------------------------------------------------------------------------------------------------
_CONTINUA_PDF = re.compile(rb'\d+\s+\d+\s+obj|xref|trailer|startxref')
_PDF_DATA = re.compile(rb'/CreationDate\s*\(D:(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})')


@validador('pdf')
def pdf(j, off, limite, a):
    cabeca = j.ler(off, 1024)
    if not re.match(rb'%PDF-[12]\.\d', cabeca) or b'obj' not in cabeca:
        return None
    fim = off + limite
    pos = off + 8
    fim_pdf = None
    while pos < fim:
        n = min(1 << 20, fim - pos)
        c = j.ler(pos, n)
        if not c:
            break
        i = c.find(b'%%EOF')
        if i < 0:
            if len(c) < n:
                break
            pos += max(1, len(c) - 4)
            continue
        e = pos + i + 5
        cauda = j.ler(e, 48)
        k = 0
        while k < len(cauda) and cauda[k] in b'\r\n \t':
            k += 1
        fim_pdf = e + (2 if cauda[:2] == b'\r\n' else 1 if cauda[:1] in (b'\r', b'\n') else 0)
        if _CONTINUA_PDF.match(cauda[k:]):
            pos = e
            continue
        break
    # a data: dicionário Info costuma estar no começo (arquivo pequeno) ou no fim
    data = None
    for ini, tam in ((off, 16384), (max(off, (fim_pdf or off) - 4096), 4096)):
        m = _PDF_DATA.search(j.ler(ini, tam))
        if m:
            data = _data(*(int(x) for x in m.groups()))
            if data:
                break
    if fim_pdf is None:
        return res(_ate_zeros(j, off + 8, fim) - off, 'parcial', 30, data=data)
    tail = j.ler(max(off, fim_pdf - 1100), min(1100, fim_pdf - off))
    k = tail.rfind(b'startxref')
    ok = False
    if k >= 0:
        m = re.match(rb'startxref\s+(\d+)', tail[k:])
        if m:
            alvo = j.ler(off + int(m.group(1)), 40) if int(m.group(1)) < limite else b''
            ok = bool(re.match(rb'xref|\d+\s+\d+\s+obj', alvo))
    if ok:
        return res(fim_pdf - off, 'bom', 100, data=data)
    return res(fim_pdf - off, 'parcial', 60, data=data)


# --- OLE2 (DOC, XLS, PPT antigos) ---------------------------------------------------------------------------------------
_OLE_LIVRE = 0xFFFFFFFF
_NOMES_OLE = (('WordDocument', 'DOC'), ('Workbook', 'XLS'), ('Book', 'XLS'), ('PowerPoint Document', 'PPT'))


@validador('ole2')
def ole2(j, off, limite, a):
    h = j.ler(off, 512)
    if len(h) < 512 or h[:8] != b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
        return None
    sh = u16(h, 30)
    if sh not in (9, 12) or u16(h, 32) != 6 or u16(h, 28) != 0xFFFE:
        return None
    setor = 1 << sh
    nfat, dir0, difat0, ndifat = u32(h, 44), u32(h, 48), u32(h, 68), u32(h, 72)
    if not 0 < nfat < 100000 or ndifat > 1000:
        return None
    fat_setores = [x for x in struct.unpack_from('<109I', h, 76) if x != _OLE_LIVRE][:nfat]
    prox, vistos = difat0, 0
    while len(fat_setores) < nfat and prox < 0xFFFFFFFA and vistos < ndifat:
        d = j.ler(off + (prox + 1) * setor, setor)
        if len(d) < setor:
            return None
        ent = struct.unpack_from('<%dI' % (setor // 4), d)
        fat_setores += [x for x in ent[:-1] if x != _OLE_LIVRE]
        prox, vistos = ent[-1], vistos + 1
    fat_setores = fat_setores[:nfat]
    fat = []
    for s in fat_setores:
        d = j.ler(off + (s + 1) * setor, setor)
        if len(d) < setor:
            return res(min(limite, (s + 2) * setor), 'parcial', 40)
        fat.extend(struct.unpack_from('<%dI' % (setor // 4), d))
    ultimo = max((i for i, v in enumerate(fat) if v != _OLE_LIVRE), default=-1)
    if ultimo < 0:
        return None
    total = (ultimo + 2) * setor
    # o tipo vem do diretório (cadeia a partir de dir0)
    tipo = 'DOC'
    achado, s, n = False, dir0, 0
    while s < len(fat) and s < 0xFFFFFFFA and n < 64:
        d = j.ler(off + (s + 1) * setor, setor)
        for k in range(0, len(d) - 127, 128):
            nl = u16(d, k + 64)
            if 2 <= nl <= 64:
                nm = d[k:k + nl - 2].decode('utf-16-le', 'replace')
                for chave, t in _NOMES_OLE:
                    if nm == chave:
                        tipo, achado = t, True
        s, n = fat[s], n + 1
    if not achado:
        tipo = 'DOC'
    if total > a['tamanho_max']:
        return None
    if total > limite:
        return res(limite, 'parcial', 50, tipo=tipo, extensao=tipo.lower())
    return res(total, 'bom', 100 if achado else 70, tipo=tipo, extensao=tipo.lower())


# --- RTF ---------------------------------------------------------------------------------------------------------------
_RTF_CONTROLE = re.compile(rb'\\(ansi|mac|pca?|deff\d|adeflang|fonttbl|uc\d)')
_RTF_TOKEN =re.compile(rb'\\.|[{}]', re.S)


@validador('rtf')
def rtf(j, off, limite, a):
    cabeca = j.ler(off, 200)
    if cabeca[:6] != b'{\\rtf1' or not _RTF_CONTROLE.search(cabeca):
        return None
    fim = off + limite
    pos, prof = off, 0
    while pos < fim:
        n = min(1 << 20, fim - pos)
        c = j.ler(pos, n)
        if not c:
            break
        avanco = len(c)
        if avanco == n and pos + n < fim and (len(c) - len(c.rstrip(b'\\'))) % 2 == 1:
            c, avanco = c[:-1], avanco - 1             # barra solta no fim: o caractere escapado vem no próximo pedaço
        for m in _RTF_TOKEN.finditer(c):
            if m.group() == b'{':
                prof += 1
            elif m.group() == b'}':
                prof -= 1
                if prof == 0:
                    return res(pos + m.end() - off, 'bom', 90)
        pos += avanco
        if avanco < n:
            break
    util = _ate_zeros(j, off, fim) - off
    return res(util, 'parcial', 30) if util >= 64 else None
