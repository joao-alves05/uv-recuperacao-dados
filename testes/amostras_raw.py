# -*- coding: utf-8 -*-
"""Amostras sintéticas de RAW de câmera com cabeçalho TIFF: IFD0 com Make e Model, SubIFD com os dados do sensor,
EXIF com MakerNote. Os dados são aleatórios com semente fixa; só a estrutura importa para o carving."""
import struct

import amostras as A

_FMT = {1: 'B', 3: 'H', 4: 'I'}


def _ifd(pos, entradas, e):
    """IFD que começa em `pos`, seguido dos valores que não cabem nos 4 bytes. `entradas`: (tag, tipo, valor), com
    valor em bytes (ASCII, indefinido) ou lista de inteiros (BYTE, SHORT, LONG)."""
    n = len(entradas)
    corpo, dados = struct.pack(e + 'H', n), b''
    onde = pos + 2 + 12 * n + 4
    for tag, tp, v in sorted(entradas, key=lambda x: x[0]):
        bruto = v if isinstance(v, bytes) else b''.join(struct.pack(e + _FMT[tp], x) for x in v)
        cnt = len(v)
        if len(bruto) <= 4:
            campo = bruto.ljust(4, b'\x00')
        else:
            campo = struct.pack(e + 'I', onde + len(dados))
            dados += bruto + (b'\x00' if len(bruto) & 1 else b'')
        corpo += struct.pack(e + 'HHI', tag, tp, cnt) + campo
    return corpo + struct.pack(e + 'I', 0) + dados


def raw_tiff(make, model, cr2=False, tiles=False, ordem='II', strip=4000, makernote=0, ultimo='raw', semente=5, dng=False):
    """RAW com cabeçalho TIFF. Blocos: IFD0 (Make, Model, SubIFD, EXIF), SubIFD (tiras ou blocos do sensor), EXIF
    (com MakerNote de `makernote` bytes) e os dados do sensor. `ultimo`: 'raw' deixa os dados do sensor por último;
    'exif' deixa o EXIF com o MakerNote por último (o fim do arquivo vem do MakerNote)."""
    e = '<' if ordem == 'II' else '>'
    ini = 16 if cr2 else 8
    cab = (b'II*\x00' if ordem == 'II' else b'MM\x00*') + struct.pack(e + 'I', ini) + (b'CR\x02\x00\x00\x00\x00\x00' if cr2 else b'')

    def montar(pa, pb, pc, pd):
        a = _ifd(ini, [(256, 3, [16]), (257, 3, [12]), (271, 2, make + b'\x00'), (272, 2, model + b'\x00'),
                       (330, 4, [pb]), (34665, 4, [pc])] + ([(50706, 1, [1, 4, 0, 0])] if dng else []), e)   # DNGVersion 1.4
        if tiles:
            sub = [(256, 3, [64]), (257, 3, [48]), (322, 3, [32]), (323, 3, [24]), (324, 4, [pd, pd + strip // 2]),
                   (325, 4, [strip // 2, strip - strip // 2])]
        else:
            sub = [(256, 3, [64]), (257, 3, [48]), (273, 4, [pd]), (279, 4, [strip])]
        b = _ifd(pb, sub, e)
        ex = [(36867, 2, b'2021:05:17 10:20:30\x00')] + ([(37500, 7, A.aleatorio(makernote, semente + 1))] if makernote else [])
        c = _ifd(pc, ex, e)
        return a, b, c

    # os tamanhos de a, b, c não dependem dos endereços: monta uma vez só para medi-los
    a, b, c = montar(0, 0, 0, 0)
    pa = ini
    pb = pa + len(a)
    if ultimo == 'raw':
        pc = pb + len(b)
        pd = pc + len(c)
    else:
        pd = pb + len(b)
        pc = pd + strip
    a, b, c = montar(pa, pb, pc, pd)
    dados = A.aleatorio(strip, semente)
    miolo = (a + b + c + dados) if ultimo == 'raw' else (a + b + dados + c)
    return cab + miolo
