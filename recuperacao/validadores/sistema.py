# -*- coding: utf-8 -*-
"""Validadores de sistema: certificados (PFX/P12, PEM), executáveis PE, fontes TrueType/OpenType e hives do registro."""
import re

from ._base import res, u16, u32
from ._registro import validador


# --- PFX / P12 (PKCS#12, DER) ------------------------------------------------------------------------------------------
_OID_PKCS7_DATA = bytes.fromhex('2A864886F70D010701')


def _der_comprimento(b, o):
    """(valor, bytes usados) do comprimento DER em b[o:]; None se faltar byte ou for indefinido."""
    if o >= len(b):
        return None
    n = b[o]
    if n < 0x80:
        return n, 1
    k = n & 0x7F
    if not 1 <= k <= 4 or o + 1 + k > len(b):
        return None
    return int.from_bytes(b[o + 1:o + 1 + k], 'big'), 1 + k


@validador('pfx')
def pfx(j, off, limite, a):
    """PFX/P12: SEQUENCE 3082 + tamanho de 2 bytes, versão 3 (020103), authSafe (ContentInfo 3082) com o OID pkcs7-data
    logo no começo, o conteúdo (A0 82 .. 04 82 ..) fechando o authSafe e, se houver, o MacData fechando exatamente o
    tamanho DER total (4 + tamanho). Se a mídia acaba antes do fim declarado, sai parcial até onde há dados."""
    h = j.ler(off, 30)
    if len(h) < 30 or h[:2] != b'\x30\x82' or h[4:7] != b'\x02\x01\x03' or h[7:9] != b'\x30\x82':
        return None
    total = 4 + u16(h, 2, False)
    interno = u16(h, 9, False)
    if h[11:13] != b'\x06\x09' or h[13:22] != _OID_PKCS7_DATA or h[22] != 0xA0:
        return None
    fim_auth = 7 + 4 + interno                     # onde o authSafe termina, a partir do início do arquivo
    if h[23] != 0x82 or h[26] != 0x04 or h[27] != 0x82 or 22 + 4 + u16(h, 24, False) != fim_auth \
            or u16(h, 24, False) != u16(h, 28, False) + 4:
        return None                                # A0 82 .. 04 82 ..: o conteúdo de dados tem de fechar o authSafe
    if total < 64 or fim_auth > total or total > a['tamanho_max']:
        return None
    if total > limite:
        return res(limite, 'parcial', 40, tipo='PFX', extensao='pfx', grupo='documento')
    if fim_auth < total:                           # sobra o MacData: SEQUENCE que fecha o tamanho total
        m = j.ler(off + fim_auth, 8)
        c = _der_comprimento(m, 1) if m[:1] == b'\x30' else None
        if not c or fim_auth + 1 + c[1] + c[0] != total:
            return None
    return res(total, 'bom', 100, tipo='PFX', extensao='pfx', grupo='documento')


# --- PEM / CRT / KEY -------------------------------------------------------------------------------------------------
_PEM_INICIO = re.compile(rb'-----BEGIN ([A-Z0-9][A-Z0-9 ]{0,38}[A-Z0-9])-----\r?\n')
_PEM_BASE64 = re.compile(rb'[A-Za-z0-9+/]{1,128}={0,2}')


def _pem_corpo_ok(corpo, completo):
    """Linhas de base64 (até 128 caracteres) e, no começo, cabeçalhos "Chave: valor" (chave criptografada)."""
    linhas = corpo.split(b'\n')
    if not completo:
        linhas = linhas[:-1]                       # a última pode ter sido cortada no meio
    base64 = 0
    for l in linhas:
        l = l.rstrip(b'\r')
        if not l:
            continue
        if _PEM_BASE64.fullmatch(l):
            base64 += 1
        elif not (base64 == 0 and re.fullmatch(rb'[A-Za-z0-9-]{1,32}: ?[ -~]{0,200}', l)):
            return False
    return base64 > 0


@validador('pem')
def pem(j, off, limite, a):
    """PEM: "-----BEGIN <rótulo>-----", linhas de base64 e o rodapé "-----END <MESMO rótulo>-----". CERTIFICATE sai CRT;
    chave privada sai KEY; o resto sai PEM. Sem rodapé até o fim da mídia, mas com o corpo válido, sai parcial."""
    dados = j.ler(off, min(limite, a['tamanho_max']))
    m = _PEM_INICIO.match(dados)
    if not m:
        return None
    rotulo = m.group(1)
    rodape = b'-----END ' + rotulo + b'-----'
    i = dados.find(rodape, m.end())
    if rotulo in (b'CERTIFICATE', b'TRUSTED CERTIFICATE'):
        tipo, ext = 'CRT', 'crt'
    elif rotulo.endswith(b'PRIVATE KEY'):
        tipo, ext = 'KEY', 'key'
    else:
        tipo, ext = 'PEM', 'pem'
    extra = {'tipo': tipo, 'extensao': ext, 'grupo': 'documento'}
    if i >= 0:
        if not _pem_corpo_ok(dados[m.end():i], True):
            return None
        fim = i + len(rodape)
        for fim_linha in (b'\r\n', b'\n'):
            if dados[fim:fim + len(fim_linha)] == fim_linha:
                fim += len(fim_linha)
                break
        return res(fim, 'bom', 100, **extra)
    if len(dados) == limite and limite <= a['tamanho_max'] and _pem_corpo_ok(dados[m.end():], False):
        return res(len(dados), 'parcial', 40, **extra)
    return None
