# -*- coding: utf-8 -*-
"""Validadores de imagem: JPG, PNG, GIF, BMP, WebP e ICO/CUR."""
import bisect
import re
import struct
import zlib

from ._base import (res, u16, u32, ZEROS, _exif_data)
from ._registro import validador


# --- JPEG -------------------------------------------------------------------------------------------------------
_SOF = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
_PODE_APOS_VARREDURA = frozenset([0xC4, 0xDA, 0xD9, 0xDB, 0xDC, 0xDD, 0xFE] + list(range(0xE0, 0xF0)))


def _fim_da_varredura_jpeg(j, pos, fim):
    """Percorre os dados comprimidos (FF00 e RSTn fazem parte deles). Devolve (posição, motivo): o próximo marcador de
    verdade, ou onde acabaram os dados ('zeros' = corrida de zeros, 'fim' = fim da mídia ou do limite)."""
    while pos < fim:
        n = min(65536, fim - pos)
        c = j.ler(pos, n)
        if not c:
            return pos, 'fim'
        z = c.find(bytes(ZEROS))
        lim = len(c) if z < 0 else z
        i = 0
        while True:
            i = c.find(b'\xff', i, lim)
            if i < 0:
                break
            if i + 1 >= len(c):
                break
            b = c[i + 1]
            if b == 0 or 0xD0 <= b <= 0xD7:
                i += 2
            elif b == 0xFF:
                i += 1
            else:
                return pos + i, 'marcador'
        if z >= 0:
            return pos + z, 'zeros'
        if len(c) < n:
            return pos + len(c), 'fim'
        pos += max(1, len(c) - ZEROS)
    return fim, 'fim'


_JPG_MARCADOR_INVALIDO = re.compile(rb'\xff[^\x00\xd0-\xd7\xd9\xff]')
_JPG_BLOCOS = (4096, 2048, 1024)        # tamanhos de bloco do sistema de arquivos que a heurística tenta
_JPG_RECUOS = 3                          # quantos blocos antes do ponto da quebra o lixo pode ter começado
_JPG_SALTO_MAX = 1 << 20                 # o lixo entre os pedaços pode ter até 1 MiB
_JPG_JANELA = 3 << 20                    # quanto se lê à frente para achar o resto (salto + continuação)
_JPG_RESTO_MIN = 16                      # o pedaço retomado tem de ter alguns bytes de dados antes do EOI


def _jpg_retomar(j, ini, quebra, fim):
    """Heurística do PhotoRec: os dados do JPEG pararam em `quebra` (lixo no meio). Procura, em posições múltiplas de
    um bloco, onde o resto da varredura continua limpo até o EOI (FFD9). Devolve (fim do 1o pedaço, início do 2o,
    fim do EOI) ou None. Só aceita retomada que chega a um EOI sem marcador inválido nem corrida de zeros."""
    e_min = max(ini + 1, (quebra // 512 - _JPG_RECUOS * 8) * 512)
    base = e_min
    w = j.ler(base, min(_JPG_JANELA, fim - base))
    if not w:
        return None
    invalidos = [m.start() for m in _JPG_MARCADOR_INVALIDO.finditer(w)]
    eois = []
    k = w.find(b'\xff\xd9')
    while k >= 0:
        eois.append(k)
        k = w.find(b'\xff\xd9', k + 1)
    if not eois:
        return None
    cands = []                                # (q, bloco, recuo, e): vale o primeiro q limpo (adiante dele já é o meio do resto); empate, o bloco maior
    for ib, bs in enumerate(_JPG_BLOCOS):
        for recuo in range(_JPG_RECUOS):
            e = (quebra // bs - recuo) * bs
            if e <= ini or e < base:
                continue
            for q in range(e + bs, min(e + _JPG_SALTO_MAX, base + len(w)) + 1, bs):
                cands.append((q, ib, recuo, e))
    for q, _, _, e in sorted(cands):
        r = q - base
        i = bisect.bisect_left(eois, r)
        if i >= len(eois):
            continue
        z = eois[i]
        if z - r < _JPG_RESTO_MIN:
            continue
        v = bisect.bisect_left(invalidos, r)
        if v < len(invalidos) and invalidos[v] < z:
            continue
        if bytes(ZEROS) in w[r:z]:
            continue
        pos, motivo = _fim_da_varredura_jpeg(j, q, fim)         # confirma com o mesmo critério da varredura normal
        if motivo == 'marcador' and pos == base + z:
            return e, q, pos + 2
    return None


@validador('jpg')
def jpg(j, off, limite, a):
    if j.ler(off, 3) != b'\xff\xd8\xff':
        return None
    fim = off + limite
    pos = off + 2
    largura = altura = data = None
    viu_sos = False
    while True:
        cab = j.ler(pos, 4) if pos + 2 <= fim else b''
        if len(cab) < 2:
            break                                                # acabou a mídia ou o limite no meio da estrutura
        if cab[0] != 0xFF:
            break
        m = cab[1]
        if m == 0xFF:
            pos += 1
            continue
        if m == 0xD9:
            if not viu_sos:
                return None
            return res(pos + 2 - off, 'bom', 100, largura=largura, altura=altura, data=data)
        if m == 0x01 or 0xD0 <= m <= 0xD7:
            pos += 2
            continue
        if m == 0xD8 or m == 0x00 or len(cab) < 4:
            break
        tam = u16(cab, 2, False)
        if tam < 2:
            break
        if m == 0xE1 and data is None:
            corpo = j.ler(pos + 4, min(tam - 2, 65536))
            if corpo[:6] == b'Exif\x00\x00':
                data = _exif_data(corpo[6:])
        if m in _SOF and largura is None:
            sof = j.ler(pos + 4, 6)
            if len(sof) == 6:
                altura, largura = u16(sof, 1, False), u16(sof, 3, False)
        pos += 2 + tam
        if m == 0xDA:
            viu_sos = True
            pos, motivo = _fim_da_varredura_jpeg(j, pos, fim)
            if motivo != 'marcador':
                break
            prox = j.ler(pos + 1, 1)
            if not prox or prox[0] not in _PODE_APOS_VARREDURA:
                break
    if not viu_sos:
        return None if largura is None else res(min(pos, fim) - off, 'ruim', 10, largura=largura, altura=altura, data=data)
    if a.get('fragmentado') and pos < fim:
        # dados interrompidos por lixo (arquivo fragmentado em 2 pedaços): tenta retomar depois dele
        r = _jpg_retomar(j, off, pos, fim)
        if r is not None:
            e, q, f = r
            return res((e - off) + (f - q), 'bom', 70, largura=largura, altura=altura, data=data,
                       extents=[[off, e - off], [q, f - q]])
    return res(min(pos, fim) - off, 'parcial', 50, largura=largura, altura=altura, data=data)


# --- PNG ----------------------------------------------------------------------------------------------------------
@validador('png')
def png(j, off, limite, a):
    if j.ler(off, 8) != b'\x89PNG\r\n\x1a\n':
        return None
    fim = off + limite
    pos = off + 8
    largura = altura = None
    crc_ruins = 0
    primeiro = True
    while True:
        cab = j.ler(pos, 8) if pos + 12 <= fim else b''
        if len(cab) < 8:
            break
        n, tp = u32(cab, 0, False), cab[4:8]
        if not re.fullmatch(rb'[A-Za-z]{4}', tp) or n > 0x7FFFFFFF:
            break
        if primeiro:
            if tp != b'IHDR' or n != 13:
                return None
            primeiro = False
        fim_chunk = pos + 12 + n
        if fim_chunk > fim:
            break
        crc = zlib.crc32(tp)
        p, falta = pos + 8, n
        while falta:
            pedaco = j.ler(p, min(falta, 1 << 20))
            if not pedaco:
                break
            crc = zlib.crc32(pedaco, crc)
            p, falta = p + len(pedaco), falta - len(pedaco)
        guardado = j.ler(pos + 8 + n, 4)
        if falta or len(guardado) < 4:
            break
        if u32(guardado, 0, False) != crc & 0xFFFFFFFF:
            crc_ruins += 1
        if tp == b'IHDR':
            ih = j.ler(pos + 8, 8)
            largura, altura = u32(ih, 0, False), u32(ih, 4, False)
        pos = fim_chunk
        if tp == b'IEND':
            if crc_ruins:
                return res(pos - off, 'ruim', 20, largura=largura, altura=altura)
            return res(pos - off, 'bom', 100, largura=largura, altura=altura)
    if primeiro:
        return None
    return res(pos - off, 'parcial', 50, largura=largura, altura=altura)


# --- GIF ----------------------------------------------------------------------------------------------------------
def _subblocos(j, pos, fim):
    """Posição depois dos sub-blocos (terminados por um de tamanho 0); None se acabam antes."""
    while pos < fim:
        b = j.ler(pos, 1)
        if not b:
            return None
        if b[0] == 0:
            return pos + 1
        pos += 1 + b[0]
    return None


@validador('gif')
def gif(j, off, limite, a):
    h = j.ler(off, 13)
    if len(h) < 13 or h[:6] not in (b'GIF87a', b'GIF89a'):
        return None
    largura, altura = u16(h, 6), u16(h, 8)
    if largura == 0 or altura == 0:
        return None
    fim = off + limite
    pos = off + 13
    if h[10] & 0x80:
        pos += 3 * (2 << (h[10] & 7))
    quadros = 0
    while pos < fim:
        b = j.ler(pos, 1)
        if not b:
            break
        if b[0] == 0x3B:
            return res(pos + 1 - off, 'bom', 100, largura=largura, altura=altura)
        if b[0] == 0x21:
            novo = _subblocos(j, pos + 2, fim)
        elif b[0] == 0x2C:
            d = j.ler(pos, 10)
            if len(d) < 10:
                break
            p = pos + 10 + (3 * (2 << (d[9] & 7)) if d[9] & 0x80 else 0) + 1
            novo = _subblocos(j, p, fim)
            quadros += 1
        else:
            break
        if novo is None:
            break
        pos = novo
    if not quadros:
        return res(min(pos, fim) - off, 'ruim', 10, largura=largura, altura=altura)
    return res(min(pos, fim) - off, 'parcial', 40, largura=largura, altura=altura)


# --- BMP ----------------------------------------------------------------------------------------------------------
@validador('bmp')
def bmp(j, off, limite, a):
    h = j.ler(off, 34)
    if len(h) < 30 or h[:2] != b'BM' or h[6:10] != b'\x00\x00\x00\x00':
        return None
    tam, ini_pixels, dib = u32(h, 2), u32(h, 10), u32(h, 14)
    if dib not in (12, 40, 52, 56, 64, 108, 124) or ini_pixels < 14 + dib or ini_pixels >= tam or tam > a['tamanho_max']:
        return None
    if dib == 12:
        largura, altura, bits = u16(h, 18), u16(h, 20), u16(h, 24)
    else:
        largura, altura, bits = u32(h, 18), abs(struct.unpack_from('<i', h, 22)[0]), u16(h, 28)
    if not 0 < largura <= 65535 or not 0 < altura <= 65535 or bits not in (1, 4, 8, 16, 24, 32):
        return None
    compressao = u32(h, 30) if dib >= 40 and len(h) >= 34 else 0
    if compressao not in (0, 3) and dib >= 40 and not (compressao <= 6):
        return None
    if compressao in (0, 3):
        # sem compressão: os pixels têm de caber no tamanho declarado (cabeçalho que mente = falso positivo)
        if ini_pixels + (largura * bits + 31) // 32 * 4 * altura > tam:
            return None
    if tam > limite:
        return res(limite, 'parcial', 50, largura=largura, altura=altura)
    return res(tam, 'bom', 100, largura=largura, altura=altura)


# --- WebP (RIFF com forma WEBP) ---------------------------------------------------------------------------------------
_WEBP_PRIMEIROS = (b'VP8 ', b'VP8L', b'VP8X')
_WEBP_IMAGENS = (b'VP8 ', b'VP8L', b'ANMF')


def _webp_dimensoes(tp, c):
    """(largura, altura) do primeiro pedaço, ou None se o cabeçalho dele não faz sentido. `c` = início dos dados."""
    if tp == b'VP8 ':
        if len(c) < 10 or c[0] & 1 or c[3:6] != bytes.fromhex('9d012a'):
            return None
        return u16(c, 6) & 0x3FFF, u16(c, 8) & 0x3FFF
    if tp == b'VP8L':
        if len(c) < 5 or c[0] != 0x2F:
            return None
        bits = u32(c, 1)
        if bits >> 29:                                    # versão tem de ser 0
            return None
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if len(c) < 10:                                       # VP8X
        return None
    return (c[4] | c[5] << 8 | c[6] << 16) + 1, (c[7] | c[8] << 8 | c[9] << 16) + 1


@validador('webp')
def webp(j, off, limite, a):
    h = j.ler(off, 30)
    if len(h) < 20 or h[:4] != b'RIFF' or h[8:12] != b'WEBP' or h[12:16] not in _WEBP_PRIMEIROS:
        return None
    tam = u32(h, 4) + 8
    n1 = u32(h, 16)
    if tam < 20 + n1 or tam > a['tamanho_max'] or (h[12:16] == b'VP8X' and n1 != 10):
        return None
    dim = _webp_dimensoes(h[12:16], h[20:30])
    if dim is None or not 0 < dim[0] <= 16384 or not 0 < dim[1] <= 16384:
        return None
    largura, altura = dim
    if h[12:16] == b'VP8X':           # cabeçalho todo zero não basta: precisa de bits reservados zerados e um pedaço depois
        prox = j.ler(off + 30, 4)
        if h[20] & 0xC1 or h[21:24] != bytes(3) or not re.fullmatch(rb'[A-Za-z0-9 ]{4}', prox):
            return None
    fim_riff = off + tam
    fim = off + limite
    pos, vistos, inteiro = off + 12, set(), True
    for _ in range(100000):
        if pos >= fim_riff - 1:
            break
        c = j.ler(pos, 8) if pos + 8 <= fim else b''
        if len(c) < 8:
            if fim_riff <= fim:                           # devia estar lá e não está (setor ilegível)
                inteiro = False
            break                                         # senão, a mídia acaba aqui
        if not re.fullmatch(rb'[ -~]{4}', c[:4]):
            inteiro = False
            break
        fim_chunk = pos + 8 + u32(c, 4)
        if fim_chunk > fim_riff:
            inteiro = False
            break
        vistos.add(c[:4])
        pos = fim_chunk + (u32(c, 4) & 1)
    if fim_riff > fim and inteiro:
        return res(limite, 'parcial', 50, largura=largura, altura=altura)         # cortado: o resto não está na mídia
    if not inteiro:
        return res(max(20, min(pos, fim_riff) - off), 'parcial', 40, largura=largura, altura=altura)
    if not any(v in vistos for v in _WEBP_IMAGENS):
        return res(tam, 'parcial', 40, largura=largura, altura=altura)
    return res(tam, 'bom', 100, largura=largura, altura=altura)


# --- ICO e CUR ------------------------------------------------------------------------------------------------------------
@validador('ico')
def ico(j, off, limite, a):
    """Ícone (tipo 1) ou cursor (tipo 2). O cabeçalho (00 00 01 00) é fraco, então a estrutura é conferida inteira:
    contagem de 1 a 64, bytes reservados zero, a primeira imagem logo depois do diretório e cada imagem começando em
    PNG ou em BITMAPINFOHEADER. O fim é o maior deslocamento + tamanho."""
    h = j.ler(off, 6)
    tipo = 2 if a['tipo'] == 'CUR' else 1
    if len(h) < 6 or u16(h, 0) != 0 or u16(h, 2) != tipo:
        return None
    n = u16(h, 4)
    if not 1 <= n <= 64:
        return None
    dirs = j.ler(off + 6, 16 * n)
    inicio_dados = 6 + 16 * n
    if len(dirs) < 16 * n:
        return None
    fim_max, cortado = inicio_dados, False
    largura = altura = 0
    for k in range(n):
        e = dirs[16 * k: 16 * k + 16]
        w, hh, reservado = e[0], e[1], e[3]
        tam, desl = u32(e, 8), u32(e, 12)
        bits = u16(e, 6)
        if reservado != 0 or tam < 8 or desl < inicio_dados or desl + tam > a['tamanho_max']:
            return None
        if k == 0 and desl != inicio_dados:
            return None
        if tipo == 1 and (u16(e, 4) > 1 or bits not in (0, 1, 2, 4, 8, 16, 24, 32)):
            return None
        if desl + tam > limite:
            cortado = True
        c = j.ler(off + desl, 16) if desl + 16 <= limite else b''
        if len(c) < 16:
            if k == 0:
                return None                                  # nem o começo da primeira imagem dá para conferir
        else:
            png_ok = c[:8] == bytes.fromhex('89504e470d0a1a0a') and c[12:16] == b'IHDR'
            bmp_ok = u32(c, 0) == 40 and u32(c, 4) == (w or 256)
            if not (png_ok or bmp_ok):
                return None
        fim_max = max(fim_max, desl + tam)
        if (w or 256) * (hh or 256) >= largura * altura:
            largura, altura = (w or 256), (hh or 256)
    if cortado:
        return res(limite, 'parcial', 50, largura=largura, altura=altura)
    return res(fim_max, 'bom', 100, largura=largura, altura=altura)
