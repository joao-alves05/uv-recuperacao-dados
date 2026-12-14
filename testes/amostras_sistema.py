# -*- coding: utf-8 -*-
"""Amostras sintéticas de sistema para os testes: PFX, PEM, PE, TTF/OTF e hive do registro."""
import base64
import random
import struct


def aleatorio(n, semente=1):
    return random.Random(semente).randbytes(n)


# --- PFX -------------------------------------------------------------------------------------------------------------
def _compr(n, dois=False):
    if dois or n >= 256:
        return b'\x82' + n.to_bytes(2, 'big')
    return bytes([n]) if n < 128 else b'\x81' + bytes([n])


def _der(tag, corpo, dois=False):
    return bytes([tag]) + _compr(len(corpo), dois) + corpo


def pfx(tamanho=2400, mac=True, semente=1):
    conteudo = _der(0x04, aleatorio(tamanho, semente), True)
    auth = _der(0x30, b'\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x07\x01' + _der(0xA0, conteudo, True), True)
    macdata = _der(0x30, _der(0x30, _der(0x30, b'\x06\x05\x2b\x0e\x03\x02\x1a\x05\x00') + _der(0x04, aleatorio(20, 4)))
                   + _der(0x04, aleatorio(8, 5)) + b'\x02\x02\x07\xd0') if mac else b''
    return _der(0x30, b'\x02\x01\x03' + auth + macdata, True)


# --- PEM -------------------------------------------------------------------------------------------------------------
def pem(rotulo=b'CERTIFICATE', n=900, fim=b'\n', semente=2, cabecalhos=b''):
    b64 = base64.b64encode(aleatorio(n, semente))
    linhas = [b64[i:i + 64] for i in range(0, len(b64), 64)]
    return (b'-----BEGIN ' + rotulo + b'-----' + fim + cabecalhos + fim.join(linhas) + fim
            + b'-----END ' + rotulo + b'-----' + fim)
