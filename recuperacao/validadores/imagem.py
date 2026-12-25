# -*- coding: utf-8 -*-
"""Validadores de imagem: JPG, PNG, GIF, BMP, WebP, ICO/CUR, DICOM, PSD/PSB, ICNS e SVG."""
import array
import bisect
import re
import struct
import sys
import zlib

from ._base import (res, u16, u32, u64, ZEROS, _exif_data)
from ._ganchos import marca_iso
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
    fim_max, fim_ver, cortado = inicio_dados, inicio_dados, False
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
        # a imagem que começa na mídia e passa do fim vale até o fim da mídia; a que começa depois dele não vale nada
        if desl < limite:
            fim_ver = max(fim_ver, min(desl + tam, limite))
        if (w or 256) * (hh or 256) >= largura * altura:
            largura, altura = (w or 256), (hh or 256)
    if cortado:
        return res(fim_ver, 'parcial', 50, largura=largura, altura=altura)
    return res(fim_max, 'bom', 100, largura=largura, altura=altura)


# --- DICOM ----------------------------------------------------------------------------------------------------------------
# 128 bytes de preâmbulo, "DICM" e o grupo 0002 (sempre VR explícito, little-endian), que diz a sintaxe de transferência
# do resto. Os elementos são percorridos pelo comprimento até o dado da imagem (7FE0,0010).
_DICOM_VR_LONGOS = frozenset([b'OB', b'OD', b'OF', b'OL', b'OV', b'OW', b'SQ', b'SV', b'UC', b'UN', b'UR', b'UT', b'UV'])
_DICOM_VR_CURTOS = frozenset([b'AE', b'AS', b'AT', b'CS', b'DA', b'DS', b'DT', b'FD', b'FL', b'IS', b'LO', b'LT', b'PN',
                              b'SH', b'SL', b'SS', b'ST', b'TM', b'UI', b'UL', b'US'])
_DICOM_INDEF = 0xFFFFFFFF
_DICOM_ITEM, _DICOM_FIM_ITEM, _DICOM_FIM_SEQ = (0xFFFE, 0xE000), (0xFFFE, 0xE00D), (0xFFFE, 0xE0DD)
_DICOM_MAX_ELEMENTOS = 400000
_DICOM_PROF_MAX = 12
_DICOM_PIXELS = (0x7FE0, 0x0010)


class _Dicom:
    """Estado de uma leitura: a janela, o fim permitido, a sintaxe e o que se viu pelo caminho."""

    def __init__(self, j, fim, explicito, le):
        self.j, self.fim, self.explicito, self.le = j, fim, explicito, le
        self.elementos = 0
        self.linhas = self.colunas = None


def _dicom_cab(d, pos, explicito=None):
    """(grupo, elemento, vr, comprimento, início do valor) do elemento em `pos`; None se não cabe ou não faz sentido.
    Os itens e delimitadores (grupo FFFE) nunca têm VR."""
    explicito = d.explicito if explicito is None else explicito
    c = d.j.ler(pos, 12) if pos + 8 <= d.fim else b''
    if len(c) < 8:
        return None
    g, e = u16(c, 0, d.le), u16(c, 2, d.le)
    if g == 0xFFFE or not explicito:
        return g, e, None, u32(c, 4, d.le), pos + 8
    vr = c[4:6]
    if vr in _DICOM_VR_LONGOS:
        if len(c) < 12 or c[6:8] != b'\x00\x00':
            return None
        return g, e, vr, u32(c, 8, d.le), pos + 12
    if vr in _DICOM_VR_CURTOS:
        return g, e, vr, u16(c, 6, d.le), pos + 8
    return None


def _dicom_sequencia(d, pos, nivel):
    """Itens de uma sequência (ou do dado da imagem encapsulado) de comprimento indefinido, até o delimitador FFFE,E0DD.
    Devolve (posição depois dele, 'ok' | 'corte' | 'ruim')."""
    if nivel > _DICOM_PROF_MAX:
        return pos, 'ruim'
    while True:
        d.elementos += 1
        if d.elementos > _DICOM_MAX_ELEMENTOS:
            return pos, 'ruim'
        h = _dicom_cab(d, pos)
        if h is None:
            return pos, 'corte' if pos + 8 > d.fim else 'ruim'
        g, e, _, n, ini = h
        if (g, e) == _DICOM_FIM_SEQ:
            return (ini, 'ok') if n == 0 else (pos, 'ruim')
        if (g, e) != _DICOM_ITEM:
            return pos, 'ruim'
        if n == _DICOM_INDEF:
            pos, st = _dicom_conjunto(d, ini, nivel + 1)
            if st != 'ok':
                return pos, st
        else:
            if ini + n > d.fim:
                return d.fim, 'corte'
            pos = ini + n


def _dicom_conjunto(d, pos, nivel):
    """Elementos de um conjunto. No nível 0 vai até o dado da imagem (devolve a posição dele, 'pixels'); aninhado, até o
    delimitador de item FFFE,E00D (devolve a posição depois dele, 'ok')."""
    anterior = (-1, -1)
    while True:
        d.elementos += 1
        if d.elementos > _DICOM_MAX_ELEMENTOS:
            return pos, 'ruim'
        h = _dicom_cab(d, pos)
        if h is None:
            return pos, 'corte' if pos + 8 > d.fim else 'ruim'
        g, e, vr, n, ini = h
        if (g, e) == _DICOM_FIM_ITEM and nivel > 0:
            return (ini, 'ok') if n == 0 else (pos, 'ruim')
        if g == 0xFFFE or (g, e) <= anterior:                    # a ordem das etiquetas é crescente em todo conjunto
            return pos, 'ruim'
        anterior = (g, e)
        if nivel == 0 and (g, e) == _DICOM_PIXELS:
            return pos, 'pixels'
        if n == _DICOM_INDEF:
            if vr not in (b'SQ', b'UN', None):
                return pos, 'ruim'
            pos, st = _dicom_sequencia(d, ini, nivel + 1)
            if st != 'ok':
                return pos, st
            continue
        if ini + n > d.fim:
            return d.fim, 'corte'
        if g == 0x0028 and e in (0x0010, 0x0011) and n == 2 and nivel == 0:
            v = d.j.ler(ini, 2)
            if len(v) == 2:
                if e == 0x0010:
                    d.linhas = u16(v, 0, d.le)
                else:
                    d.colunas = u16(v, 0, d.le)
        pos = ini + n


@validador('dicom')
def dicom(j, off, limite, a):
    if j.ler(off + 128, 4) != b'DICM':
        return None
    fim = off + limite
    d = _Dicom(j, fim, True, True)
    # grupo 0002: começa pelo comprimento do grupo (UL de 4 bytes) e termina exatamente onde ele diz
    ini = off + 132
    c = j.ler(ini, 12)
    if len(c) < 12 or c[:8] != bytes.fromhex('02000000554c') + b'\x04\x00':
        return None
    fim_meta = ini + 12 + u32(c, 8)
    if not 12 + 8 <= fim_meta - ini <= 12 + 65536 or fim_meta > fim:
        return None
    pos, sintaxe = ini + 12, None
    while pos < fim_meta:
        h = _dicom_cab(d, pos)
        if h is None or h[0] != 2 or h[3] == _DICOM_INDEF or h[4] + h[3] > fim_meta:
            return None
        if h[1] == 0x0010 and h[2] == b'UI':
            sintaxe = j.ler(h[4], h[3]).rstrip(b'\x00 ')
        pos = h[4] + h[3]
    if pos != fim_meta or sintaxe is None or not re.fullmatch(rb'[0-9.]{1,64}', sintaxe):
        return None
    if sintaxe == b'1.2.840.10008.1.2.1.99':
        return None                                    # o conjunto de dados vem comprimido (deflate): não dá para percorrer
    d.explicito = sintaxe != b'1.2.840.10008.1.2'
    d.le = sintaxe != b'1.2.840.10008.1.2.2'
    inicio_dados = pos
    pos, estado = _dicom_conjunto(d, pos, 0)
    if estado == 'pixels':
        h = _dicom_cab(d, pos)
        if h is None:
            estado = 'corte' if pos + 8 > fim else 'ruim'
        elif h[3] == _DICOM_INDEF:
            pos, estado = _dicom_sequencia(d, h[4], 1)
        elif h[4] + h[3] > fim:
            pos, estado = fim, 'corte'
        else:
            pos, estado = h[4] + h[3], 'ok'
    extra = {'largura': d.colunas, 'altura': d.linhas}
    if estado == 'ok':
        return res(pos - off, 'bom', 100, **extra)
    if pos <= inicio_dados:
        return None                                    # nenhum elemento do conjunto principal: só o grupo 0002
    if estado == 'corte':
        return res(min(pos, fim) - off, 'parcial', 50, **extra)
    return res(pos - off, 'parcial', 30, **extra)


# --- PSD e PSB ------------------------------------------------------------------------------------------------------------
_PSD_MODOS = frozenset([0, 1, 2, 3, 4, 7, 8, 9])


@validador('psd')
def psd(j, off, limite, a):
    """Photoshop (versão 1) e documento grande (versão 2). Cabeçalho de 26 bytes, três seções com comprimento (cores,
    recursos de imagem, camadas) e os dados da imagem: crus pelo tamanho, RLE pela tabela de contagens. Os recursos
    precisam existir e começar em 8BIM (o Photoshop sempre grava): é o que separa um arquivo de um cabeçalho solto."""
    h = j.ler(off, 26)
    grande = a['tipo'] == 'PSB'
    if len(h) < 26 or h[:4] != b'8BPS' or u16(h, 4, False) != (2 if grande else 1) or h[6:12] != bytes(6):
        return None
    canais, altura, largura = u16(h, 12, False), u32(h, 14, False), u32(h, 18, False)
    prof, modo = u16(h, 22, False), u16(h, 24, False)
    maximo = 300000 if grande else 30000
    if not 1 <= canais <= 56 or not 1 <= altura <= maximo or not 1 <= largura <= maximo:
        return None
    if prof not in (1, 8, 16, 32) or modo not in _PSD_MODOS or (modo == 0 and prof != 1):
        return None
    if (modo == 3 and canais < 3) or (modo == 4 and canais < 4) or (modo in (0, 1, 2, 8) and canais < 1):
        return None
    fim = off + limite
    extra = {'largura': largura, 'altura': altura}
    pos = off + 26
    n_cor = j.ler(pos, 4)
    if len(n_cor) < 4:
        return None
    cor = u32(n_cor, 0, False)
    if cor != (768 if modo == 2 else 0) and not (modo == 8 and cor <= 65536):
        return None
    pos += 4 + cor
    n_rec = j.ler(pos, 4) if pos + 4 <= fim else b''
    if len(n_rec) < 4:
        return None                                              # nem o comprimento dos recursos cabe: não dá para conferir
    rec = u32(n_rec, 0, False)
    if rec < 12 or j.ler(pos + 4, 4) != b'8BIM':
        return None
    # Um ponteiro que passa do fim da mídia não confere nada: o parcial vai só até o fim da última estrutura conferida
    # (cabeçalho, cores, recursos, o marcador de compressão), nunca até o resto da mídia.
    ini_rec = pos
    pos += 4 + rec
    if pos > fim:
        return res(ini_rec + 8 - off, 'parcial', 50, **extra)     # os recursos passam da mídia: vale até o "8BIM"
    tam_camadas = 8 if grande else 4
    n_cam = j.ler(pos, tam_camadas) if pos + tam_camadas <= fim else b''
    if len(n_cam) < tam_camadas:
        return res(pos - off, 'parcial', 50, **extra)
    camadas = u64(n_cam, 0, False) if grande else u32(n_cam, 0, False)
    fim_rec = pos
    pos += tam_camadas + camadas
    comp = j.ler(pos, 2) if pos + 2 <= fim else b''
    if len(comp) < 2:
        return res((fim_rec if pos > fim else pos) - off, 'parcial', 50, **extra)
    comp = u16(comp, 0, False)
    pos += 2
    linha = (largura * prof + 7) // 8
    if comp == 0:
        pos += linha * altura * canais
    elif comp == 1:
        tam_conta = 4 if grande else 2
        linhas = altura * canais
        if pos + linhas * tam_conta > fim:
            return res(limite, 'parcial', 50, **extra)
        tabela = j.ler(pos, linhas * tam_conta)
        if len(tabela) < linhas * tam_conta:
            return res(limite, 'parcial', 50, **extra)
        v = array.array('I' if grande else 'H')
        v.frombytes(tabela)
        if sys.byteorder == 'little':
            v.byteswap()
        if max(v) > 2 * linha + 16:                              # uma linha RLE não passa de ~2x a linha crua
            return None
        pos += len(tabela) + sum(v)
    else:
        # ZIP (2 e 3): o fim não se acha sem descomprimir; o cabeçalho e as seções estão certos, então sai parcial
        return res(min(pos, fim) - off, 'parcial', 30, **extra)
    if pos > fim:
        return res(limite, 'parcial', 50, **extra)        # os pixels começam na mídia (camadas conferidas) e passam do fim dela
    return res(pos - off, 'bom', 100, **extra)


# --- ICNS -----------------------------------------------------------------------------------------------------------------
_ICNS_TIPOS = frozenset(t.encode() for t in (
    'ICON ICN# icm# icm4 icm8 ics# ics4 ics8 is32 s8mk icl4 icl8 il32 l8mk ich# ich4 ich8 ih32 h8mk it32 t8mk icp4 icp5 icp6 '
    'ic04 ic05 ic07 ic08 ic09 ic10 ic11 ic12 ic13 ic14 icsb icsB sb24 SB24 icnV name info'.split() + ['TOC ']))

@validador('icns')
def icns(j, off, limite, a):
    """Ícone do macOS: 'icns' + tamanho total (big-endian) e elementos (tipo de 4 caracteres + tamanho, que inclui o
    próprio cabeçalho de 8 bytes) encadeados até o fim."""
    h = j.ler(off, 16)
    if len(h) < 16 or h[:4] != b'icns':
        return None
    total = u32(h, 4, False)
    if total < 16 or total > a['tamanho_max']:
        return None
    fim_icns = off + total
    fim = off + limite
    pos, elementos, inteiro = off + 8, 0, True
    while pos < fim_icns:
        c = j.ler(pos, 8) if pos + 8 <= fim else b''
        if len(c) < 8:
            if fim_icns <= fim:
                inteiro = False
            break
        n = u32(c, 4, False)
        if not re.fullmatch(rb'[A-Za-z0-9# ]{4}', c[:4]) or n < 8 or pos + n > fim_icns:
            if elementos == 0:
                return None
            inteiro = False
            break
        if elementos == 0 and c[:4] not in _ICNS_TIPOS:         # o primeiro elemento tem de ser um tipo conhecido
            return None
        pos += n
        elementos += 1
    if not inteiro:
        return res(max(16, pos - off), 'parcial', 30)
    if fim_icns > fim:
        return res(limite, 'parcial', 50) if elementos else None       # cortado: o resto não está na mídia
    return res(total, 'bom', 100)


# --- SVG ------------------------------------------------------------------------------------------------------------------
_SVG_XMLNS = b'http://www.w3.org/2000/svg'
_SVG_TAGS = re.compile(rb'<svg[\s>]|</svg\s*>')


@validador('svg')
def svg(j, off, limite, a):
    """Imagem vetorial em texto: '<svg' com o espaço de nomes do SVG dentro do primeiro marcador (nos primeiros 512
    bytes) e fim no '</svg>' que fecha o primeiro (conta os <svg> aninhados). Texto não tem bytes zero: um zero antes
    do fim corta o achado. Sem '</svg>' sai parcial."""
    ini = j.ler(off, 512)
    if len(ini) < 20 or ini[:4] != b'<svg' or ini[4:5] not in (b' ', b'\t', b'\r', b'\n'):
        return None
    marcador = ini.find(b'>')
    if marcador < 0 or _SVG_XMLNS not in ini[:marcador] or bytes(1) in ini[:marcador]:
        return None
    fim = off + limite
    pos, profundidade, cauda = off + 4, 1, b''
    processado = off + 4                                  # até onde as marcas já foram contadas
    while pos < fim:
        c = j.ler(pos, min(1 << 20, fim - pos))
        if not c:
            break
        z = c.find(bytes(1))
        texto = c if z < 0 else c[:z]
        janela = cauda + texto
        base = pos - len(cauda)
        for m in _SVG_TAGS.finditer(janela):
            if base + m.end() <= processado:
                continue
            profundidade += -1 if m.group().startswith(b'</') else 1
            if profundidade == 0:
                return res(base + m.end() - off, 'bom', 100)
        processado = base + len(janela)
        if z >= 0:
            return res(pos + z - off, 'parcial', 30)      # o texto acaba num zero antes do </svg>
        cauda = janela[-8:]
        pos += len(c)
        if len(c) < 1 << 20 and pos < fim:
            break
    return res(min(pos, fim) - off, 'parcial', 40)


# --- AVIF (caixas ISO; o contêiner é o validador `iso`, da família video) -----------------------------------------------
@marca_iso
def avif(marca, compat):
    """Gancho do validador `iso`: AVIF (marca avif/avis, ou mif1/msf1 que lista avif/avis entre as compatíveis) sai AVIF.
    Como o HEIC, só é completo com a caixa `meta`."""
    if marca in (b'avif', b'avis') or (marca in (b'mif1', b'msf1') and (b'avif' in compat or b'avis' in compat)):
        return {'tipo': 'AVIF', 'extensao': 'avif', 'grupo': 'foto', 'exige': b'meta'}
    return None
