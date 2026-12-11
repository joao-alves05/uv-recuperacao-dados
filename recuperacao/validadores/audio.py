# -*- coding: utf-8 -*-
"""Validadores de áudio: MP3 (com e sem ID3), AAC ADTS, AMR, AIFF/AIFC, MIDI, OGG (Vorbis, Opus, FLAC em Ogg) e FLAC nativo."""
import re
import struct
import zlib

from ._base import (res, u16, u32)
from ._registro import validador


# --- MP3 -------------------------------------------------------------------------------------------------------------
_BR = {(3, 3): [32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
       (3, 2): [32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384],
       (3, 1): [32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448],
       (2, 1): [32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256],
       (2, 2): [8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
       (2, 3): [8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}
_SR = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def _quadro_mpeg(f):
    """Tamanho do quadro MPEG de áudio que começa em f (4 bytes), ou None."""
    if len(f) < 4 or f[0] != 0xFF or (f[1] & 0xE0) != 0xE0:
        return None
    ver, camada = (f[1] >> 3) & 3, 4 - ((f[1] >> 1) & 3)      # ver: 3 = MPEG1, 2 = MPEG2, 0 = 2.5; camada 1..3
    br, sr, pad = f[2] >> 4, (f[2] >> 2) & 3, (f[2] >> 1) & 1
    if ver == 1 or camada == 4 or br in (0, 15) or sr == 3:
        return None
    kbps = _BR[(3 if ver == 3 else 2, camada)][br - 1] * 1000
    hz = _SR[ver][sr]
    if camada == 1:
        return (12 * kbps // hz + pad) * 4
    return (144 if ver == 3 or camada == 2 else 72) * kbps // hz + pad


@validador('mp3')
def mp3(j, off, limite, a):
    h = j.ler(off, 10)
    if len(h) < 10 or h[:3] != b'ID3' or h[3] not in (2, 3, 4) or h[4] == 0xFF or any(b & 0x80 for b in h[6:10]):
        return None
    pos = off + 10 + (h[6] << 21 | h[7] << 14 | h[8] << 7 | h[9]) + (10 if h[3] == 4 and h[5] & 0x10 else 0)
    fim = off + limite
    quadros = 0
    while pos + 4 <= fim:
        n = _quadro_mpeg(j.ler(pos, 4))
        if not n:
            break
        pos += n
        quadros += 1
    if quadros < 3:
        return None
    parou_por_falta = pos + 4 > fim
    if not parou_por_falta and j.ler(pos, 3) == b'TAG':
        pos += 128
    if pos > fim:
        return res(fim - off, 'parcial', 50)
    if parou_por_falta:
        return res(pos - off, 'parcial', 60)
    return res(pos - off, 'bom', 90)


@validador('mp3_sem_id3')
def mp3_sem_id3(j, off, limite, a):
    """MP3 que começa direto no quadro (sem ID3v2): a sincronia de 2 bytes é curta e comum demais, então só vale uma
    cadeia de 12 ou mais quadros seguidos (cada um pelo tamanho que o cabeçalho anterior prevê), todos com a mesma
    versão, camada, taxa de amostragem e modo de canais (o bitrate pode variar: VBR). O fim é o último quadro inteiro,
    mais o TAG do ID3v1 (128 bytes) se vier; quadro cujo fim passa do limite deixa o achado `parcial`."""
    fim = off + limite
    pos, quadros, ref, cortado = off, 0, None, False
    while pos + 4 <= fim:
        f = j.ler(pos, 4)
        n = _quadro_mpeg(f)
        if not n or len(f) < 4 or f[3] & 3 == 2:                   # emphasis 2 é reservado
            break
        chave = (f[1] & 0xFE, f[2] & 0x0C, f[3] & 0xC0)
        if ref is None:
            ref = chave
        elif chave != ref:
            break
        if pos + n > fim:
            cortado = True
            break
        pos += n
        quadros += 1
    if quadros < 12:
        return None
    if cortado:
        return res(pos - off, 'parcial', 50)
    if pos + 128 <= fim and j.ler(pos, 3) == b'TAG':
        pos += 128
    return res(pos - off, 'bom', 75)


# --- AAC ADTS --------------------------------------------------------------------------------------------------------
def _quadro_adts(f):
    """(tamanho, chave de coerência) do quadro ADTS que começa em f (7 bytes), ou None."""
    if len(f) < 7 or f[0] != 0xFF or f[1] & 0xF6 != 0xF0:           # sync de 12 bits, camada 00
        return None
    sfi, canais = (f[2] >> 2) & 15, ((f[2] & 1) << 2) | (f[3] >> 6)
    n = ((f[3] & 3) << 11) | (f[4] << 3) | (f[5] >> 5)
    if sfi > 12 or canais == 0 or n < (7 if f[1] & 1 else 9):         # CRC (protection_absent = 0) pede 9 bytes de cabeçalho
        return None
    return n, (f[1] & 0x09, f[2] >> 2, canais)


@validador('aac_adts')
def aac_adts(j, off, limite, a):
    """AAC em ADTS: cada quadro traz o próprio comprimento (13 bits), então a cadeia anda de cabeçalho em cabeçalho.
    Vale com 10 ou mais quadros seguidos com o mesmo ID, perfil, taxa e canais. O fim é o último quadro inteiro; quadro
    que passa do limite deixa o achado `parcial`. Não pega MP3: a camada de um quadro MPEG de áudio nunca é 00."""
    fim = off + limite
    pos, quadros, ref, cortado = off, 0, None, False
    while pos + 7 <= fim:
        q = _quadro_adts(j.ler(pos, 7))
        if q is None or (ref is not None and q[1] != ref):
            break
        ref = q[1]
        if pos + q[0] > fim:
            cortado = True
            break
        pos += q[0]
        quadros += 1
    if quadros < 10:
        return None
    return res(pos - off, 'parcial' if cortado else 'bom', 50 if cortado else 75)


# --- AMR e AMR-WB ----------------------------------------------------------------------------------------------------
# Tamanho do quadro (com o byte de cabeçalho) pelo tipo FT: voz nos modos, SID, "sem dados" (e "voz perdida" no WB).
_AMR_NB = {0: 13, 1: 14, 2: 16, 3: 18, 4: 20, 5: 21, 6: 27, 7: 32, 8: 6, 15: 1}
_AMR_WB = {0: 18, 1: 24, 2: 33, 3: 37, 4: 41, 5: 47, 6: 51, 7: 59, 8: 61, 9: 6, 14: 1, 15: 1}


@validador('amr')
def amr(j, off, limite, a):
    """A linha `#!AMR` (ou `#!AMR-WB`) e os quadros de armazenamento: um byte (0, FT de 4 bits, Q, 0, 0) e os dados, com o
    tamanho vindo da tabela do FT. Todo quadro precisa ter os bits de enchimento em 0 e o bit de qualidade em 1, o que
    barra zeros e lixo. Vale com 5 ou mais quadros (3 ou mais com voz). O fim é o último quadro inteiro; quadro que
    passa do limite deixa o achado `parcial`."""
    fim = off + limite
    cab = j.ler(off, 9)
    if cab[:6] == b'#!AMR\n':
        tabela, pos = _AMR_NB, off + 6
    elif cab[:9] == b'#!AMR-WB\n':
        tabela, pos = _AMR_WB, off + 9
    else:
        return None
    quadros, com_voz, cortado = 0, 0, False
    while pos < fim:
        b = j.ler(pos, 1)
        n = tabela.get(b[0] >> 3 & 15) if b and b[0] & 0x83 == 0 and b[0] & 0x04 else None
        if n is None:
            break
        if pos + n > fim:
            cortado = True
            break
        pos += n
        quadros += 1
        com_voz += n > 1
    if quadros < 5 or com_voz < 3:
        return None
    return res(pos - off, 'parcial' if cortado else 'bom', 50 if cortado else 80)


# --- AIFF e AIFC -----------------------------------------------------------------------------------------------------
@validador('aiff')
def aiff(j, off, limite, a):
    """`FORM` + tamanho (big-endian, +8 = tamanho do arquivo) + `AIFF` ou `AIFC`, e os pedaços (4 letras ASCII + tamanho
    big-endian, com 1 byte de enchimento se ímpar) encadeados até o fim declarado. Precisa de COMM (canais, bits por
    amostra) e SSND. Bom: a cadeia fecha no fim declarado. Cortado: `parcial`, até o pedaço que não coube (se o corte pega
    o miolo do SSND, até o fim dos dados). Pedaço inválido no meio: `parcial` até ali; sem COMM válido não é achado."""
    h = j.ler(off, 12)
    if len(h) < 12 or h[:4] != b'FORM' or h[8:12] not in (b'AIFF', b'AIFC'):
        return None
    tam = u32(h, 4, False) + 8
    if tam < 12 + 26 + 16 or tam > a['tamanho_max']:
        return None
    disp = min(tam, limite)                                  # o que existe de fato, relativo a off
    pos, comm, ssnd, estado, parte = 12, False, False, 'bom', None
    while pos < tam:
        c = j.ler(off + pos, 8)
        if pos + 8 > disp or len(c) < 8:
            estado = 'parcial'
            break
        ident, tc = c[:4], u32(c, 4, False)
        if not re.fullmatch(rb'[ -~]{4}', ident) or pos + 8 + tc > tam:
            estado = 'parcial'
            break
        if ident == b'COMM':
            corpo = j.ler(off + pos + 8, 18)
            if comm or tc < 18 or len(corpo) < 18 or u16(corpo, 0, False) == 0 or not 1 <= u16(corpo, 6, False) <= 32:
                estado = 'parcial'
                break
            comm = True
        elif ident == b'SSND':
            if ssnd or tc < 8:
                estado = 'parcial'
                break
            ssnd = True
        if pos + 8 + tc > disp:                              # o corte pegou este pedaço no meio
            estado, parte = 'parcial', ident
            break
        pos += 8 + tc + (tc & 1)
    if not comm:
        return None
    if estado == 'bom':
        return res(tam, 'bom', 100) if ssnd else res(tam, 'parcial', 40)
    if parte == b'SSND':
        return res(disp, 'parcial', 50)
    return res(pos, 'parcial', 50)


# --- MIDI (SMF) ------------------------------------------------------------------------------------------------------
_MTHD = bytes.fromhex('4d546864' '00000006')


@validador('midi')
def midi(j, off, limite, a):
    """`MThd` com tamanho 6 (formato 0 a 2, ao menos 1 trilha, divisão não nula) e as trilhas `MTrk` declaradas, uma atrás
    da outra: cada uma tem de terminar no meta-evento de fim de trilha (FF 2F 00). O tamanho é a soma dos cabeçalhos e das
    trilhas. Faltando trilha (cortado ou danificado), `parcial` até a última trilha inteira; sem nenhuma trilha inteira não
    é achado, porque cabeçalho de 14 bytes sozinho não prova nada."""
    h = j.ler(off, 14)
    if len(h) < 14 or h[:8] != _MTHD:
        return None
    formato, trilhas, divisao = u16(h, 8, False), u16(h, 10, False), u16(h, 12, False)
    if formato > 2 or trilhas < 1 or (formato == 0 and trilhas != 1) or divisao == 0:
        return None
    if divisao & 0x8000 and ((divisao >> 8) not in (0xE8, 0xE7, 0xE3, 0xE2) or divisao & 0xFF == 0):
        return None
    fim = off + limite
    pos, feitas = off + 14, 0
    while feitas < trilhas and pos + 8 <= fim:
        t = j.ler(pos, 8)
        if len(t) < 8 or t[:4] != b'MTrk':
            break
        ln = u32(t, 4, False)
        fim_t = pos + 8 + ln
        if ln < 3 or fim_t > fim or j.ler(fim_t - 3, 3) != bytes.fromhex('ff2f00'):
            break
        pos, feitas = fim_t, feitas + 1
    if not feitas:
        return None
    if feitas == trilhas:
        return res(pos - off, 'bom', 95)
    return res(pos - off, 'parcial', 50)


# --- OGG (Vorbis, Opus, FLAC e Theora em Ogg) ---------------------------------------------------------------------------
_OGG_REV = bytes(int('{:08b}'.format(i)[::-1], 2) for i in range(256))
_OGG_CODECS = ((b'\x01vorbis', 'OGG', 'ogg', 'audio'), (b'OpusHead', 'OPUS', 'opus', 'audio'),
               (b'\x7fFLAC', 'OGA', 'oga', 'audio'), (b'\x80theora', 'OGV', 'ogv', 'video'),
               (b'Speex   ', 'OGG', 'ogg', 'audio'))


def _crc_ogg(dados):
    """CRC do Ogg: polinômio 0x04C11DB7 sem reflexão, início 0, sem xor final. Sai do zlib (refletido) com os bytes
    invertidos bit a bit e o resultado invertido de volta, que é feito em C e roda a dezenas de MB/s."""
    r = zlib.crc32(dados.translate(_OGG_REV), 0xFFFFFFFF) ^ 0xFFFFFFFF
    return int('{:032b}'.format(r)[::-1], 2)


def _ogg_pagina(j, pos, fim):
    """(tamanho, tipo, serie, sequência, corpo_inicio) da página em pos, ou None se não é uma página Ogg íntegra."""
    h = j.ler(pos, 27)
    if len(h) < 27 or h[:4] != b'OggS' or h[4] != 0 or h[5] & 0xF8:
        return None
    n = h[26]
    tab = j.ler(pos + 27, n)
    if len(tab) < n:
        return None
    tam = 27 + n + sum(tab)
    if pos + tam > fim:
        return None
    pag = j.ler(pos, tam)
    if len(pag) < tam or _crc_ogg(pag[:22] + b'\x00\x00\x00\x00' + pag[26:]) != u32(pag, 22):
        return None
    return tam, h[5], u32(h, 14), u32(h, 18), pag[27 + n:27 + n + 8]


@validador('ogg')
def ogg(j, off, limite, a):
    """Anda de página em página (27 bytes + tabela de segmentos), conferindo o CRC, o número de série e a sequência. O
    fim é a página EOS (de todos os fluxos abertos); sem EOS, até a última página válida, como `parcial`. O codec vem
    da primeira página (Vorbis/Speex = OGG, Opus, FLAC = OGA, Theora = OGV)."""
    fim = off + limite
    p = _ogg_pagina(j, off, fim)
    if p is None or not p[1] & 2 or p[1] & 1:
        return None
    codec = next((c for c in _OGG_CODECS if p[4].startswith(c[0])), None)
    if codec is None:
        return None
    pos, paginas, abertos, ultima = off, 0, set(), {}
    while pos < fim:
        p = _ogg_pagina(j, pos, fim)
        if p is None:
            break
        tam, tp, serie, seq, _ = p
        if tp & 2:                                     # BOS: fluxo novo (multiplexado, ou outro elo de um Ogg encadeado)
            if serie in abertos:
                break
            if not abertos:
                ultima.clear()
            abertos.add(serie)
            ultima[serie] = seq
        elif serie not in abertos or seq != ultima[serie] + 1:
            break                                      # fluxo desconhecido ou página perdida no meio
        else:
            ultima[serie] = seq
        pos += tam
        paginas += 1
        if tp & 4:
            abertos.discard(serie)
            if not abertos:
                prox = _ogg_pagina(j, pos, fim) if pos < fim else None
                if prox is None or not prox[1] & 2:    # sem outro elo encadeado: acabou
                    break
    estado = 'bom' if paginas and not abertos else 'parcial'
    if paginas < 2 and estado != 'bom':
        return None
    _, tipo, ext, grupo = codec
    return res(pos - off, estado, 100 if estado == 'bom' else 50, tipo=tipo, extensao=ext, grupo=grupo)


# --- FLAC nativo ---------------------------------------------------------------------------------------------------------
_FLAC_SYNC = re.compile(rb'\xff[\xf8\xf9]')
_FLAC_8 = []
_FLAC_16 = []                          # tabela de 65536 entradas (2 bytes por passo), montada na primeira vez que precisa


def _flac_tabelas():
    for i in range(256):
        r = i << 8
        for _ in range(8):
            r = ((r << 1) ^ 0x8005) & 0xFFFF if r & 0x8000 else (r << 1) & 0xFFFF
        _FLAC_8.append(r)
    _FLAC_16.extend(((x << 8) & 0xFFFF) ^ _FLAC_8[x >> 8] for x in range(65536))
    _FLAC_16[:] = [((y << 8) & 0xFFFF) ^ _FLAC_8[y >> 8] for y in _FLAC_16]


def _crc16_flac(dados):
    """CRC-16 do FLAC (0x8005, sem reflexão, início 0). Dá 0 sobre o quadro inteiro, com o CRC no fim."""
    if not _FLAC_8:
        _flac_tabelas()
    r = 0
    n = len(dados) // 2
    t = _FLAC_16
    for w in struct.unpack('>%dH' % n, dados[:2 * n]):
        r = t[r ^ w]
    if len(dados) & 1:
        r = ((r << 8) & 0xFFFF) ^ _FLAC_8[(r >> 8) ^ dados[-1]]
    return r


def _crc8_flac(dados):
    r = 0
    for b in dados:
        r ^= b
        for _ in range(8):
            r = ((r << 1) ^ 0x07) & 0xFF if r & 0x80 else (r << 1) & 0xFF
    return r


def _flac_cab(b, i, max_bloco):
    """(tamanho_do_cabeçalho, amostras) do quadro em b[i:] se o cabeçalho é válido (sync, campos e CRC-8), senão None."""
    if len(b) < i + 7 or b[i] != 0xFF or b[i + 1] not in (0xF8, 0xF9):
        return None
    bs, sr, ch, sz = b[i + 2] >> 4, b[i + 2] & 15, b[i + 3] >> 4, (b[i + 3] >> 1) & 7
    if bs == 0 or sr == 15 or ch > 10 or sz == 3 or b[i + 3] & 1:
        return None
    c = b[i + 4]
    n = 8 - (~c & 0xFF).bit_length()                   # bytes do número do quadro (UTF-8 estendido)
    n = 1 if n == 0 else n
    if n == 1 and c >= 0x80 or n > 7:
        return None
    p = i + 4 + n
    if len(b) < p + 5 or any(x & 0xC0 != 0x80 for x in b[i + 5:p]):
        return None
    if bs == 6:
        amostras, p = b[p] + 1, p + 1
    elif bs == 7:
        amostras, p = u16(b, p, False) + 1, p + 2
    else:
        amostras = 192 if bs == 1 else 576 << (bs - 2) if bs <= 5 else 256 << (bs - 8)
    p += {12: 1, 13: 2, 14: 2}.get(sr, 0)
    if len(b) < p + 1 or amostras > max_bloco or _crc8_flac(b[i:p]) != b[p]:
        return None
    return p + 1 - i, amostras


@validador('flac')
def flac(j, off, limite, a):
    """`fLaC` + STREAMINFO (obrigatório, com o total de amostras) + os quadros. Sem decodificar o áudio: anda de
    cabeçalho de quadro (sync + CRC-8) em cabeçalho, e um quadro só vale quando o CRC-16 dele fecha em 0 no ponto
    onde o próximo começa. O último quadro fecha pelo total de amostras do STREAMINFO (CRC-16 em 0 no fim); sem total,
    só se acabar exatamente no fim dos dados. O fim é o do último quadro verificado; falta de quadros = `parcial`."""
    fim = off + limite
    h = j.ler(off, 8)
    if len(h) < 8 or h[:4] != b'fLaC' or h[4] & 0x7F or h[5:8] != b'\x00\x00\x22':
        return None
    si = j.ler(off + 8, 34)
    if len(si) < 34:
        return None
    min_b, max_b = u16(si, 0, False), u16(si, 2, False)
    min_f, max_f = int.from_bytes(si[4:7], 'big'), int.from_bytes(si[7:10], 'big')
    pacote = int.from_bytes(si[10:18], 'big')
    taxa, total = pacote >> 44, pacote & ((1 << 36) - 1)
    if min_b < 16 or max_b < min_b or not 0 < taxa <= 655350 or (min_f and max_f and min_f > max_f):
        return None
    pos, ultimo, n_blocos = off + 42, h[4] >> 7, 0
    while not ultimo:                                  # demais blocos de metadados (Vorbis comment, picture, padding...)
        bh = j.ler(pos, 4)
        if len(bh) < 4 or bh[0] & 0x7F == 127 or n_blocos > 4096:
            return None
        ultimo = bh[0] >> 7
        pos += 4 + int.from_bytes(bh[1:4], 'big')
        n_blocos += 1
        if pos > fim:
            return None
    teto_q = max_f + 64 if max_f else 1 << 20          # tamanho máximo de um quadro
    buf, base = j.ler(pos, 1 << 20), pos
    cab = _flac_cab(buf, 0, max_b)
    if cab is None:
        return None
    ini, amostras, fechado = 0, 0, pos                 # `ini`: posição do quadro atual em buf; `fechado`: fim absoluto do último verificado

    def mais():
        nonlocal buf
        novo = j.ler(base + len(buf), min(1 << 20, fim - base - len(buf)))
        buf += novo
        return bool(novo)

    estado = 'parcial'
    while True:
        hdr, n_q = cab
        ultimo_q = bool(total) and amostras + n_q >= total
        achou = None
        busca, falhas = ini + hdr, 0
        while not ultimo_q:
            m = _FLAC_SYNC.search(buf, busca)
            if m is None:
                antes = len(buf)
                if len(buf) - ini > teto_q or not mais():
                    break
                busca = max(busca, antes - 1)
                continue
            c = m.start()
            if c - ini > teto_q:
                break
            if len(buf) < c + 24 and mais():
                continue
            nc = _flac_cab(buf, c, max_b)
            if nc is None:
                busca = c + 1
                continue
            if _crc16_flac(buf[ini:c]) == 0:
                achou = (c, nc)
                break
            falhas += 1
            if falhas >= 8:
                break
            busca = c + 1
        if achou:
            c, cab = achou
            amostras += n_q
            fechado = base + c
            buf, base, ini = buf[c:], base + c, 0
            continue
        # sem quadro seguinte verificado: o atual fecha no fim dos dados, ou, sendo o último pelo total, onde o CRC-16 zera
        while len(buf) - ini < teto_q and mais():
            pass
        resto = buf[ini:ini + teto_q] if ultimo_q else buf[ini:]
        e = None
        if ultimo_q:
            r = 0
            for k in range(len(resto)):
                b = resto[k]
                r = ((r << 8) & 0xFFFF) ^ _FLAC_8[(r >> 8) ^ b]
                if k + 1 >= hdr + 3 and r == 0:
                    e = k + 1
                    break
        elif len(resto) <= teto_q:                     # tem de acabar no fim dos dados (zeros de enchimento depois valem)
            ate = len(resto.rstrip(b'\x00'))              # CRC-16 sem xor final: zeros depois do CRC mantêm o resultado em 0
            e = next((x for x in (ate, ate + 1, ate + 2) if hdr + 3 <= x <= len(resto) and _crc16_flac(resto[:x]) == 0), None)
        if e is not None:
            amostras += n_q
            fechado = base + ini + e
            if not total or amostras >= total:
                estado = 'bom'
        break
    if not amostras:
        return None
    return res(fechado - off, estado, 100 if estado == 'bom' else 50, tipo='FLAC', extensao='flac', grupo='audio')
