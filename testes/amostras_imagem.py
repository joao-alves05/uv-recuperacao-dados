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
