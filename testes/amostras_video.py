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
