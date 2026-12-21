# -*- coding: utf-8 -*-
"""Amostras sintéticas de vídeo para os testes dos tipos novos (ASF/WMV/WMA, FLV, MPEG-PS)."""
import random
import struct


def aleatorio(n, semente=1):
    return random.Random(semente).randbytes(n)


# --- ASF -------------------------------------------------------------------------------------------------------------
G_CABECALHO = bytes.fromhex('3026B2758E66CF11A6D900AA0062CE6C')
G_DADOS = bytes.fromhex('3626B2758E66CF11A6D900AA0062CE6C')
G_ARQUIVO = bytes.fromhex('A1DCAB8C47A9CF118EE400C00C205365')
G_STREAM = bytes.fromhex('9107DCB7B7A9CF118EE600C00C205365')
G_INDICE = bytes.fromhex('90080033B1E5CF1189F400A0C90349CB')
G_AUDIO = bytes.fromhex('409E69F84D5BCF11A8FD00805F5C442B')
G_VIDEO = bytes.fromhex('C0EF19BC4D5BCF11A8FD00805F5C442B')


def _obj(guid, corpo):
    return guid + struct.pack('<Q', 24 + len(corpo)) + corpo


def asf(video=True, pacotes=40, indice=True):
    """WMV (video=True) ou WMA (False): Header Object, Data Object e um objeto de índice no fim."""
    dados_corpo = aleatorio(16, 5) + struct.pack('<QH', pacotes, 0x0101) + b''.join(
        b'\x82\x00\x00' + aleatorio(1000, 100 + i) for i in range(pacotes))
    dados = _obj(G_DADOS, dados_corpo)
    ind = _obj(G_INDICE, aleatorio(300, 7)) if indice else b''
    stream = _obj(G_STREAM, (G_VIDEO if video else G_AUDIO) + bytes(16) + aleatorio(40, 3))
    # File Properties tem 104 bytes; o File Size (offset 40) é preenchido depois
    fp = bytearray(_obj(G_ARQUIVO, aleatorio(16, 2) + bytes(8) + bytes(8) + struct.pack("<Q", pacotes) + bytes(40)))
    assert len(fp) == 104
    cab_len = 30 + len(fp) + len(stream)
    struct.pack_into('<Q', fp, 40, cab_len + len(dados) + len(ind))
    cab = G_CABECALHO + struct.pack('<QIBB', cab_len, 2, 1, 2)
    return cab + bytes(fp) + stream + dados + ind


# --- FLV -------------------------------------------------------------------------------------------------------------
def flv(tags=12):
    saida = bytearray(b'FLV\x01\x05' + struct.pack('>I', 9) + bytes(4))
    for i in range(tags):
        tipo = 18 if i == 0 else (8 if i % 3 == 0 else 9)
        corpo = aleatorio(80 + 13 * i, 50 + i)
        ts = i * 40
        saida += bytes([tipo]) + len(corpo).to_bytes(3, 'big') + (ts & 0xFFFFFF).to_bytes(3, 'big') + bytes([ts >> 24]) \
            + bytes(3) + corpo + struct.pack('>I', 11 + len(corpo))
    return bytes(saida)


# --- MPEG-PS ---------------------------------------------------------------------------------------------------------
PACK2 = b'\x00\x00\x01\xba\x44\x00\x04\x00\x04\x01\x01\x89\xc3\xf8'
PACK1 = b'\x00\x00\x01\xba\x21\x00\x01\x00\x01\x80\x00\x01'
SISTEMA = b'\x00\x00\x01\xbb\x00\x0c' + bytes.fromhex('80c4e106e1ffe0e0e8c0c020')


def pes(cod, corpo, mpeg2=True):
    cab = b'\x80\x00\x00' if mpeg2 and cod not in (0xBE, 0xBF) else b''
    return b'\x00\x00\x01' + bytes([cod]) + struct.pack('>H', len(cab) + len(corpo)) + cab + corpo


def mpg(mpeg2=True, setores=6):
    pack = PACK2 if mpeg2 else PACK1
    s = bytearray()
    for i in range(setores):
        resto = 2048 - len(pack) - 6 - (3 if mpeg2 else 0)
        s += pack + pes(0xE0 if i % 2 == 0 else 0xC0, aleatorio(resto, 200 + i), mpeg2)
    return bytes(s) + b'\x00\x00\x01\xb9'


def vob(setores=5):
    nav = PACK2 + SISTEMA + pes(0xBF, aleatorio(980, 9)) + pes(0xBF, aleatorio(1024, 10))
    assert len(nav) == 2048
    return nav + mpg(True, setores)


# --- SWF -------------------------------------------------------------------------------------------------------------
def lzma_literais(dados):
    """LZMA1 só com literais (lc=3, lp=0, pb=2) e sem marcador de fim, como o Flash grava (o tamanho vem no cabeçalho do SWF).
    Codificador de intervalo escrito de novo, para os testes não dependerem de um arquivo real."""
    low, rng, cache, cache_size, out = 0, 0xFFFFFFFF, 0, 1, bytearray()
    is_match = [1024] * 16
    literal = [1024] * (0x300 * 8)

    def desloca():
        nonlocal low, cache, cache_size
        if low < 0xFF000000 or low >= 1 << 32:
            carry, temp = low >> 32, cache
            while True:
                out.append((temp + carry) & 0xFF)
                temp = 0xFF
                cache_size -= 1
                if cache_size == 0:
                    break
            cache = (low >> 24) & 0xFF
        cache_size += 1
        low = (low & 0x00FFFFFF) << 8

    def bit(probs, i, b):
        nonlocal low, rng
        p = probs[i]
        limite = (rng >> 11) * p
        if b == 0:
            rng = limite
            probs[i] = p + ((2048 - p) >> 5)
        else:
            low += limite
            rng -= limite
            probs[i] = p - (p >> 5)
        while rng < 1 << 24:
            rng = (rng << 8) & 0xFFFFFFFF
            desloca()

    anterior = 0
    for pos, byte in enumerate(dados):
        bit(is_match, pos & 3, 0)
        base, sim = 0x300 * (anterior >> 5), 1
        for k in range(7, -1, -1):
            b = (byte >> k) & 1
            bit(literal, base + sim, b)
            sim = (sim << 1) | b
        anterior = byte
    for _ in range(5):
        desloca()
    return bytes(out)


def _tag_swf(cod, corpo, longa=False):
    if len(corpo) < 63 and not longa:
        return struct.pack('<H', cod << 6 | len(corpo)) + corpo
    return struct.pack('<HI', cod << 6 | 0x3F, len(corpo)) + corpo


def swf_corpo(tags=12, semente=1):
    """Corpo descompactado de um SWF: RECT 550x400 px (em twips), taxa, número de quadros, tags variadas e a End."""
    rect = bytes([0x78, 0x00, 0x05, 0x5F, 0x00, 0x00, 0x0F, 0xA0, 0x00])        # 15 bits: 0..11000 x 0..8000
    corpo = bytearray(rect + struct.pack('<HH', 12 << 8, 1))
    corpo += _tag_swf(69, struct.pack('<I', 0x08))                              # FileAttributes
    corpo += _tag_swf(9, bytes([255, 255, 255]))                                # SetBackgroundColor
    for i in range(tags):
        n = 40 + i * 53 if i % 4 != 3 else 900 + i                                 # a 4ª de cada 4 passa de 62 bytes: formato longo
        corpo += _tag_swf(12 if i % 2 else 21, bytes(n // 2) + aleatorio(n - n // 2, semente + i), longa=i % 5 == 4)
    corpo += _tag_swf(1, b'') + _tag_swf(0, b'')
    return bytes(corpo)


def swf(modo='F', tags=12, versao=10, semente=1):
    """SWF inteiro: 'F' = FWS, 'C' = CWS (zlib), 'Z' = ZWS (LZMA)."""
    import zlib
    corpo = swf_corpo(tags, semente)
    total = 8 + len(corpo)
    if modo == 'F':
        return b'FWS' + bytes([versao]) + struct.pack('<I', total) + corpo
    if modo == 'C':
        return b'CWS' + bytes([versao]) + struct.pack('<I', total) + zlib.compress(corpo, 9)
    dados = lzma_literais(corpo)
    props = bytes([0x5D]) + struct.pack('<I', 1 << 16)
    return b'ZWS' + bytes([versao]) + struct.pack('<I', total) + struct.pack('<I', len(dados)) + props + dados


# --- DAT de VCD (RIFF/CDXA) --------------------------------------------------------------------------------------------
def vcd_dat(setores=12, semente=1):
    """RIFF CDXA com `setores` setores brutos de 2352 bytes (sync, cabeçalho em modo 2, subcabeçalho e dados Form 2)."""
    corpo = b''
    for i in range(setores):
        cab = bytes([0, 2, i % 75, 2]) + bytes([1, 1, 0x62, 0x01]) * 2
        corpo += b'\x00' + b'\xff' * 10 + b'\x00' + cab + aleatorio(2352 - 12 - len(cab), semente + i)
    fmt = struct.pack('<HHH', 0, 0, 0x4115) + b'XA' + b'\x01' + bytes(7)
    return b'RIFF' + struct.pack('<I', 36 + len(corpo)) + b'CDXAfmt ' + struct.pack('<I', 16) + fmt \
        + b'data' + struct.pack('<I', len(corpo)) + corpo


# --- AEP (RIFX/Egg!) ------------------------------------------------------------------------------------------------------
def aep(listas=6, semente=1):
    """RIFX big-endian 'Egg!' com o pedaço `head`, pedaços LIST (alguns de tamanho ímpar, com o byte de enchimento) e dados."""
    def pedaco(id_, corpo):
        return id_ + struct.pack('>I', len(corpo)) + corpo + (b'\x00' if len(corpo) & 1 else b'')

    corpo = pedaco(b'head', bytes.fromhex('0000000700000000000500000000dead'))
    for i in range(listas):
        interno = pedaco(b'tdb4', aleatorio(30 + i * 7, semente + i)) + pedaco(b'cdta', aleatorio(41 + i, semente + 50 + i))
        corpo += pedaco(b'LIST', b'Fold' + interno)
        corpo += pedaco(b'Utf8', aleatorio(100 + i * 13, semente + 90 + i))
    return b'RIFX' + struct.pack('>I', 4 + len(corpo)) + b'Egg!' + corpo
