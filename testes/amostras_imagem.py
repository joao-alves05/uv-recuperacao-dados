# -*- coding: utf-8 -*-
"""Amostras sintéticas dos tipos de imagem acrescentados ao carving (nenhum arquivo real).

Conteúdo comprimido = aleatório de semente fixa: o que importa é a estrutura (cabeçalhos, tamanhos, pedaços)."""
import random
import struct


def aleatorio(n, semente=1):
    return random.Random(semente).randbytes(n)


# --- WebP --------------------------------------------------------------------------------------------------------
def _chunk_riff(tp, dados):
    return tp + struct.pack('<I', len(dados)) + dados + (b'\x00' if len(dados) & 1 else b'')


def webp_lossy(largura=64, altura=48, dados=3001):
    """VP8 (com perdas): quadro-chave com o código de início 9D 01 2A."""
    quadro = b'\x10\x02\x00' + b'\x9d\x01\x2a' + struct.pack('<HH', largura, altura) + aleatorio(dados, 5)
    corpo = b'WEBP' + _chunk_riff(b'VP8 ', quadro)
    return b'RIFF' + struct.pack('<I', len(corpo)) + corpo


def webp_lossless(largura=32, altura=16, dados=1500):
    """VP8L (sem perdas): assinatura 2F, largura-1 e altura-1 em 14 bits, versão 0."""
    bits = (largura - 1) | (altura - 1) << 14
    corpo = b'WEBP' + _chunk_riff(b'VP8L', b'\x2f' + struct.pack('<I', bits) + aleatorio(dados, 6))
    return b'RIFF' + struct.pack('<I', len(corpo)) + corpo


def webp_estendido(largura=64, altura=48):
    """VP8X com ICC, imagem VP8 e EXIF depois."""
    vp8x = b'\x24\x00\x00\x00' + (largura - 1).to_bytes(3, 'little') + (altura - 1).to_bytes(3, 'little')
    quadro = b'\x10\x02\x00' + b'\x9d\x01\x2a' + struct.pack('<HH', largura, altura) + aleatorio(777, 7)
    corpo = (b'WEBP' + _chunk_riff(b'VP8X', vp8x) + _chunk_riff(b'ICCP', aleatorio(101, 8))
             + _chunk_riff(b'VP8 ', quadro) + _chunk_riff(b'EXIF', aleatorio(55, 9)))
    return b'RIFF' + struct.pack('<I', len(corpo)) + corpo


# --- ICO e CUR -----------------------------------------------------------------------------------------------------
def _png_minimo(lado):
    import zlib
    def pedaco(tp, d):
        return struct.pack('>I', len(d)) + tp + d + struct.pack('>I', zlib.crc32(tp + d) & 0xFFFFFFFF)
    linhas = b''.join(bytes(1) + aleatorio(lado * 4, 20 + k) for k in range(lado))
    return (bytes.fromhex('89504e470d0a1a0a') + pedaco(b'IHDR', struct.pack('>IIBBBBB', lado, lado, 8, 6, 0, 0, 0))
            + pedaco(b'IDAT', zlib.compress(linhas)) + pedaco(b'IEND', b''))


def _bitmap_ico(lado):
    """BITMAPINFOHEADER (altura dobrada: pixels + máscara) e pixels de 32 bits."""
    cab = struct.pack('<IiiHHIIiiII', 40, lado, lado * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    return cab + aleatorio(lado * lado * 4, 30 + lado) + bytes(lado * ((lado + 31) // 32 * 4))


def ico(cursor=False, lados=(16, 32), png_no_ultimo=True):
    """Ícone (ou cursor) com várias imagens: bitmaps e, no último, um PNG."""
    imagens = []
    for k, lado in enumerate(lados):
        imagens.append(_png_minimo(lado) if png_no_ultimo and k == len(lados) - 1 else _bitmap_ico(lado))
    desl = 6 + 16 * len(imagens)
    cab = struct.pack('<HHH', 0, 2 if cursor else 1, len(imagens))
    entradas = b''
    for lado, im in zip(lados, imagens):
        a, b = (3, 5) if cursor else (1, 32)               # cursor: ponto quente; ícone: planos e bits
        entradas += struct.pack('<BBBBHHII', lado % 256, lado % 256, 0, 0, a, b, len(im), desl)
        desl += len(im)
    return cab + entradas + b''.join(imagens)


# --- DICOM ---------------------------------------------------------------------------------------------------------
_LONGOS = (b'OB', b'OD', b'OF', b'OL', b'OV', b'OW', b'SQ', b'SV', b'UC', b'UN', b'UR', b'UT', b'UV')


def _el(g, e, vr, valor, explicito=True, indef=False):
    """Elemento little-endian. `indef`: comprimento indefinido (para SQ e dado da imagem encapsulado)."""
    if len(valor) & 1:
        valor += b' '
    n = 0xFFFFFFFF if indef else len(valor)
    if not explicito:
        return struct.pack('<HHI', g, e, n) + valor
    if vr in _LONGOS:
        return struct.pack('<HH', g, e) + vr + bytes(2) + struct.pack('<I', n) + valor
    return struct.pack('<HH', g, e) + vr + struct.pack('<H', n) + valor


def _item(conteudo, indef=False):
    if indef:
        return struct.pack('<HHI', 0xFFFE, 0xE000, 0xFFFFFFFF) + conteudo + struct.pack('<HHI', 0xFFFE, 0xE00D, 0)
    return struct.pack('<HHI', 0xFFFE, 0xE000, len(conteudo)) + conteudo


FIM_SEQ = struct.pack('<HHI', 0xFFFE, 0xE0DD, 0)


def dicom(sintaxe='1.2.840.10008.1.2.1', pixels=4000, encapsulado=False, sequencia=False, linhas=40, colunas=50):
    """Arquivo DICOM: preâmbulo, DICM, grupo 0002, conjunto principal e dado da imagem. `sintaxe` decide VR implícito/explícito
    e o dado encapsulado (comprimento indefinido, itens e delimitador)."""
    explicito = sintaxe != '1.2.840.10008.1.2'
    uid = sintaxe.encode()
    meta_corpo = (_el(2, 1, b'OB', b'\x00\x01') + _el(2, 2, b'UI', b'1.2.840.10008.5.1.4.1.1.7')
                  + _el(2, 3, b'UI', b'1.2.826.0.1.3680043.8.498.1') + _el(2, 0x10, b'UI', uid)
                  + _el(2, 0x12, b'UI', b'1.2.826.0.1.3680043.8.498'))
    meta = _el(2, 0, b'UL', struct.pack('<I', len(meta_corpo))) + meta_corpo
    ex = explicito
    dados = _el(8, 0x16, b'UI', b'1.2.840.10008.5.1.4.1.1.7', ex) + _el(8, 0x60, b'CS', b'OT', ex)
    if sequencia:         # sequência de comprimento indefinido com um item de comprimento indefinido dentro
        dados += _el(8, 0x1140, b'SQ', _item(_el(8, 0x1150, b'UI', b'1.2.3.4', ex), indef=True) + FIM_SEQ, ex, indef=True)
    dados += _el(0x10, 0x10, b'PN', b'TESTE^SINTETICO', ex)
    dados += (_el(0x28, 2, b'US', struct.pack('<H', 1), ex) + _el(0x28, 0x10, b'US', struct.pack('<H', linhas), ex)
              + _el(0x28, 0x11, b'US', struct.pack('<H', colunas), ex))
    if encapsulado:
        quadro = aleatorio(pixels, 11)
        dados += (_el(0x7FE0, 0x10, b'OB', _item(b'') + _item(quadro) + FIM_SEQ, ex, indef=True))
    else:
        dados += _el(0x7FE0, 0x10, b'OW', aleatorio(pixels, 12), ex)
    return bytes(128) + b'DICM' + meta + dados


# --- PSD e PSB -----------------------------------------------------------------------------------------------------
def psd(grande=False, largura=40, altura=30, canais=3, prof=8, rle=False, camadas=300, modo=3):
    """Photoshop: cabeçalho, seção de cores vazia, recursos (um bloco 8BIM), camadas e imagem crua ou RLE."""
    cab = (b'8BPS' + struct.pack('>H', 2 if grande else 1) + bytes(6)
           + struct.pack('>HIIHH', canais, altura, largura, prof, modo))
    recurso = b'8BIM' + struct.pack('>H', 0x03ED) + bytes(2) + struct.pack('>I', 16) + aleatorio(16, 40)
    secao_camadas = aleatorio(camadas, 41)
    linha = (largura * prof + 7) // 8
    if rle:
        linhas = []
        for k in range(altura * canais):
            cru = aleatorio(linha, 50 + k)
            # PackBits só com trechos literais: um byte de contagem (n-1) antes de cada pedaço de até 128 bytes
            linhas.append(b''.join(bytes([min(128, len(cru) - i) - 1]) + cru[i:i + 128] for i in range(0, len(cru), 128)))
        tabela = b''.join(struct.pack('>I' if grande else '>H', len(x)) for x in linhas)
        imagem = struct.pack('>H', 1) + tabela + b''.join(linhas)
    else:
        imagem = struct.pack('>H', 0) + aleatorio(linha * altura * canais, 60)
    return (cab + struct.pack('>I', 0) + struct.pack('>I', len(recurso)) + recurso
            + struct.pack('>Q' if grande else '>I', len(secao_camadas)) + secao_camadas + imagem)


# --- ICNS ----------------------------------------------------------------------------------------------------------
def icns(elementos=((b'ic07', 1200), (b'ic08', 900), (b'is32', 300))):
    corpo = b''.join(tp + struct.pack('>I', 8 + n) + aleatorio(n, 70 + k) for k, (tp, n) in enumerate(elementos))
    return b'icns' + struct.pack('>I', 8 + len(corpo)) + corpo


# --- SVG -----------------------------------------------------------------------------------------------------------
def svg(formas=60, aninhado=False, quebras=False):
    sep = '\n' if quebras else ' '
    abre = '<svg' + sep + 'xmlns="http://www.w3.org/2000/svg"' + sep + 'width="64" height="64" viewBox="0 0 64 64">\n'
    corpo = ''.join('<path d="M%d %d L%d %d" fill="#%06x"/>\n' % (k, k, k + 5, k * 2, k * 7919 % 0xFFFFFF) for k in range(formas))
    if aninhado:
        corpo += '<svg x="4" y="4" width="8" height="8"><rect width="8" height="8"/></svg>\n'
    return (abre + corpo + '</svg>\n').encode()
