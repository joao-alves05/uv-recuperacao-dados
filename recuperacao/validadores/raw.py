# -*- coding: utf-8 -*-
"""Validadores de RAW de câmera: TIFF (e suas variantes ORF, RW2, CR2, NEF, ARW, DNG) e RAF."""
import struct

from ._base import (res, u16, u32, TAM_TIPO, _exif_data)
from ._ganchos import MARCAS_TIFF, marca_tiff
from ._registro import validador


# --- TIFF e RAW de câmera ---------------------------------------------------------------------------------------
# Os RAW com cabeçalho TIFF comum são separados pelas tags Make (271) e Model (272) do IFD0: cada marca é um gancho
# `marca_tiff(marca, modelo)` que devolve o tipo ou None; vale o primeiro que responder (os mais específicos vão antes).
# Marcas e modelos abaixo vêm da especificação e da memória, sem arquivo real de câmera.
@marca_tiff
def _marca_nikon_compacta(marca, modelo):
    if marca.upper().startswith('NIKON') and modelo.upper().startswith('COOLPIX'):
        return 'NRW'


@marca_tiff
def _marca_sony_r1(marca, modelo):
    if marca.upper().startswith('SONY') and modelo.upper().startswith('DSC-R1'):
        return 'SR2'                                        # o SR2 é do Cyber-shot DSC-R1; os demais Sony são ARW


@marca_tiff
def _marca_nikon(marca, modelo):
    if marca.upper().startswith('NIKON'):
        return 'NEF'


@marca_tiff
def _marca_sony(marca, modelo):
    if marca.upper().startswith('SONY'):
        return 'ARW'


@marca_tiff
def _marca_pentax(marca, modelo):
    m = marca.upper()
    if m.startswith('PENTAX') or (m.startswith('RICOH') and 'PENTAX' in modelo.upper()):
        return 'PEF'


@marca_tiff
def _marca_samsung(marca, modelo):
    if marca.upper().startswith('SAMSUNG'):
        return 'SRW'


@marca_tiff
def _marca_mamiya(marca, modelo):
    if marca.upper().startswith('MAMIYA'):
        return 'MEF'


@marca_tiff
def _marca_kodak(marca, modelo):
    if marca.upper().startswith(('EASTMAN KODAK', 'KODAK')):
        return 'DCR' if 'DCS' in modelo.upper() else 'KDC'     # DCS (linha profissional) = DCR; as demais = KDC


@marca_tiff
def _marca_epson(marca, modelo):
    if marca.upper().startswith(('SEIKO EPSON', 'EPSON')):
        return 'ERF'


@marca_tiff
def _marca_hasselblad(marca, modelo):
    if marca.upper().startswith('HASSELBLAD'):
        return '3FR'


@marca_tiff
def _marca_leaf(marca, modelo):
    if marca.upper().startswith('LEAF'):
        return 'MOS'


@marca_tiff
def _marca_phase_one(marca, modelo):
    if marca.upper().startswith('PHASE ONE'):
        return 'IIQ'


_TIFF_RAW_CAB = (b'IIRO', b'IIRS', b'MMOR', b'IIU\x00')      # ORF (Olympus, 0x4F52 ou 0x5352) e RW2 (Panasonic, 0x55)


@validador('tiff')
def tiff(j, off, limite, a):
    limite = min(limite, a.get('tamanho_max', limite))      # o que passa do teto sai parcial, cortado nele (nunca some)
    cab = j.ler(off, 16)
    if len(cab) < 16 or cab[:4] not in (b'II*\x00', b'MM\x00*', *_TIFF_RAW_CAB):
        return None
    le = cab[:2] == b'II'
    rw2 = cab[:4] == b'IIU\x00'                    # RW2: 0x55 no lugar do 42; ORF: 'RO'/'RS' (o resto é TIFF)
    ifd0 = u32(cab, 4, le)
    if ifd0 < 8 or ifd0 >= limite:
        return None
    maximo = 8
    conferido = 8                                  # fim da última estrutura que cabe na mídia (o `maximo` pode apontar para fora)
    visitados, fila = set(), [ifd0]
    largura = altura = marca = modelo = None
    dng = False
    truncado = False
    primeiro = True
    raw_off = None
    while fila and len(visitados) < 64:
        pos = fila.pop()
        if pos in visitados or pos < 8 or pos + 2 > limite:
            continue
        visitados.add(pos)
        cabn = j.ler(off + pos, 2)
        n = u16(cabn, 0, le) if len(cabn) == 2 else 0
        if n == 0 or n > 2048:
            if primeiro:
                return None
            continue
        ent = j.ler(off + pos + 2, n * 12 + 4)
        if len(ent) < n * 12 + 4:
            truncado = True
            if primeiro:
                return None
            continue
        primeiro = False
        maximo = max(maximo, pos + 2 + n * 12 + 4)
        conferido = max(conferido, pos + 2 + n * 12 + 4)
        offs = cnts = None
        jo = jl = None
        for k in range(n):
            tag, tp, cnt = u16(ent, k * 12, le), u16(ent, k * 12 + 2, le), u32(ent, k * 12 + 4, le)
            vf = ent[k * 12 + 8: k * 12 + 12]
            tam = TAM_TIPO.get(tp)
            if not tam:
                continue
            total = tam * cnt
            voff = u32(vf, 0, le) if total > 4 else None
            if voff is not None:
                if voff + total > limite:
                    truncado = True
                    continue
                maximo = max(maximo, voff + total)
                conferido = max(conferido, voff + total)

            def valores(maxn=1 << 16):
                if cnt > maxn or tp not in (3, 4):
                    return []
                if voff is None:
                    bruto, base = vf, 0
                else:
                    bruto, base = j.ler(off + voff, total), 0
                if len(bruto) < total:
                    return []
                f, w = ('H', 2) if tp == 3 else ('I', 4)
                return list(struct.unpack(('<' if le else '>') + f * cnt, bruto[:total]))
            if tag in (273, 324):
                offs = valores()
            elif tag in (279, 325):
                cnts = valores()
            elif tag == 513 and tp == 4:                       # JPEGInterchangeFormat / Length (JPEG de prévia)
                jo = u32(vf, 0, le)
            elif tag == 514 and tp == 4:
                jl = u32(vf, 0, le)
            elif tag == 280 and rw2 and tp == 4:               # RW2: RawDataOffset (os dados vão até o fim das tiras)
                raw_off = u32(vf, 0, le)
            elif tag in (330, 34665, 34853) and tp in (4, 13):
                fila.extend(valores() if tag == 330 else [u32(vf, 0, le)])
            elif tag == 256 and largura is None and tp in (3, 4):
                largura = u16(vf, 0, le) if tp == 3 else u32(vf, 0, le)
            elif tag == 257 and altura is None and tp in (3, 4):
                altura = u16(vf, 0, le) if tp == 3 else u32(vf, 0, le)
            elif tag == 271 and tp == 2 and marca is None:
                marca = (j.ler(off + voff, min(total, 32)) if voff is not None else vf).split(b'\x00')[0].decode('latin-1')
            elif tag == 272 and tp == 2 and modelo is None:
                modelo = (j.ler(off + voff, min(total, 32)) if voff is not None else vf).split(b'\x00')[0].decode('latin-1')
            elif tag == 50706:
                dng = True
        if offs and cnts and len(offs) == len(cnts):
            maximo = max(maximo, max(o + c for o, c in zip(offs, cnts)))
            conferido = max([conferido] + [min(o + c, limite) for o, c in zip(offs, cnts) if o < limite])   # tira que começa fora da mídia não conta
        if jo is not None and jl is not None and jo >= 8:
            maximo = max(maximo, jo + jl)
            if jo + jl <= limite:
                conferido = max(conferido, jo + jl)
        prox = u32(ent, n * 12, le)
        if prox:
            if prox in visitados:                              # IFD em laço: estrutura inventada
                return None
            fila.append(prox)
    if rw2 and raw_off is not None and maximo <= raw_off:      # RawDataOffset sem tira que chegue a ele: dados faltam
        truncado, maximo = True, min(limite, max(maximo, raw_off))
    if maximo > limite:
        truncado, maximo = True, conferido           # ponteiro fora da mídia: vale até o fim da última estrutura conferida
    data = _exif_data(j.ler(off, min(limite, 1 << 20)))
    tipo = 'TIFF'
    if cab[:4] in _TIFF_RAW_CAB:
        tipo = 'RW2' if rw2 else 'ORF'
    elif cab[8:10] == b'CR':
        tipo = 'CR2'
    elif dng:
        tipo = 'DNG'
    elif marca:
        tipo = next((t for t in (f(marca, modelo or '') for f in MARCAS_TIFF) if t), 'TIFF')     # ganchos por marca
    extra = {'tipo': tipo, 'extensao': 'tif' if tipo == 'TIFF' else tipo.lower(), 'largura': largura,
             'altura': altura, 'data': data}
    if truncado:
        return res(maximo, 'parcial', 50, **extra)
    return res(maximo, 'bom', 100, **extra)


# --- RAF (RAW da Fujifilm) ---------------------------------------------------------------------------------------------
@validador('raf')
def raf(j, off, limite, a):
    """Cabeçalho de 108 bytes (ExifTool, tags do FujiFilm RAF), tudo big-endian: 0x00 "FUJIFILMCCD-RAW ", 0x10 versão
    (4 dígitos), 0x54/0x58 offset e tamanho do JPEG embutido, 0x5C/0x60 do cabeçalho CFA, 0x64/0x68 dos dados CFA. O fim
    é o maior offset + tamanho. Os três blocos ficam depois do cabeçalho e não se sobrepõem."""
    h = j.ler(off, 108)
    if len(h) < 108 or h[:16] != b'FUJIFILMCCD-RAW ' or not h[16:20].isdigit():
        return None
    blocos = sorted((u32(h, o, False), u32(h, o + 4, False)) for o in (84, 92, 100))
    if any(t == 0 or o < 108 for o, t in blocos):
        return None
    for (o1, t1), (o2, _) in zip(blocos, blocos[1:]):
        if o1 + t1 > o2:                       # sobrepostos
            return None
    fim = blocos[-1][0] + blocos[-1][1]
    if fim > a['tamanho_max']:
        return None
    jpg_off = u32(h, 84, False)
    if jpg_off < limite and j.ler(off + jpg_off, 2) not in (bytes((0xFF, 0xD8)), b''):
        return None
    if fim > limite:
        return res(limite, 'parcial', 40, tipo='RAF', extensao='raf', grupo='foto')
    return res(fim, 'bom', 100, tipo='RAF', extensao='raf', grupo='foto')
