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


# --- PE (EXE, DLL, SYS) ----------------------------------------------------------------------------------------------
@validador('pe')
def pe(j, off, limite, a):
    """PE: "MZ", e_lfanew para "PE\\0\\0", cabeçalho opcional PE32/PE32+ e tabela de seções coerente (nomes ASCII, ponteiros
    dentro do tamanho máximo e depois dos cabeçalhos). O tamanho é o maior PointerToRawData + SizeOfRawData mais a tabela
    de certificados. Pontuação até 70: o que o instalador anexa depois das seções (overlay) fica de fora e não dá para
    saber o quanto é."""
    d = j.ler(off, 64)
    if len(d) < 64 or d[:2] != b'MZ':
        return None
    lf = u32(d, 60)
    if not 64 <= lf <= 4096:
        return None
    c = j.ler(off + lf, 24 + 4)
    if len(c) < 28 or c[:4] != b'PE\0\0':
        return None
    n_sec, soh, carac = u16(c, 6), u16(c, 20), u16(c, 22)
    magia = u16(c, 24)
    pe32mais = magia == 0x20B
    if magia not in (0x10B, 0x20B) or not 1 <= n_sec <= 96 or not 96 <= soh <= 1024:
        return None
    opt = j.ler(off + lf + 24, soh)
    if len(opt) < soh:
        return None
    tam_cab = u32(opt, 60)
    dir_ini = 112 if pe32mais else 96
    secoes = j.ler(off + lf + 24 + soh, n_sec * 40)
    if len(secoes) < n_sec * 40:
        return None
    fim = 0
    conferido = lf + 24 + soh + n_sec * 40          # fim da tabela de seções; depois, das seções que cabem na mídia
    for k in range(n_sec):
        s = secoes[k * 40:k * 40 + 40]
        if not re.fullmatch(rb'[\x21-\x7e]{1,8}\0*', s[:8]):
            return None
        tam_raw, ptr = u32(s, 16), u32(s, 20)
        if tam_raw and (ptr < tam_cab or ptr + tam_raw > a['tamanho_max']):
            return None
        fim = max(fim, ptr + tam_raw if tam_raw else 0)
        if tam_raw and ptr < limite:                        # seção que começa fora da mídia não conta; a que passa do fim vale até o fim
            conferido = max(conferido, min(ptr + tam_raw, limite))
    if not fim:
        return None
    if soh >= dir_ini + 40 and u32(opt, dir_ini - 4) > 4:          # tabela de certificados: o ponteiro é de arquivo
        cert_off, cert_tam = u32(opt, dir_ini + 32), u32(opt, dir_ini + 36)
        if cert_off and cert_tam and cert_off + cert_tam <= a['tamanho_max']:
            fim = max(fim, cert_off + cert_tam)
    if carac & 0x2000:
        tipo, ext = 'DLL', 'dll'
    elif u16(opt, 68) == 1:
        tipo, ext = 'SYS', 'sys'
    else:
        tipo, ext = 'EXE', 'exe'
    extra = {'tipo': tipo, 'extensao': ext, 'grupo': 'outro'}
    if fim > limite:
        return res(conferido, 'parcial', 40, **extra)       # ponteiro fora da mídia: só até o que foi conferido
    return res(fim, 'bom', 70, **extra)


# --- TTF / OTF -------------------------------------------------------------------------------------------------------
@validador('fonte')
def fonte(j, off, limite, a):
    """TrueType (00010000, true) e OpenType-CFF (OTTO): diretório de tabelas (numTables de 1 a 60, searchRange,
    entrySelector e rangeShift coerentes, tags ASCII em ordem). O fim é o maior offset + length das tabelas, alinhado a
    4; a tabela head tem de existir e, se estiver na mídia, ter o número mágico 5F0F3CF5."""
    d = j.ler(off, 12)
    if len(d) < 12 or d[:4] not in (b'\0\1\0\0', b'true', b'OTTO'):
        return None
    n = u16(d, 4, False)
    if not 1 <= n <= 60:
        return None
    sel = n.bit_length() - 1
    if u16(d, 8, False) != sel or u16(d, 6, False) != 16 << sel or u16(d, 10, False) != n * 16 - (16 << sel):
        return None
    t = j.ler(off + 12, n * 16)
    if len(t) < n * 16:
        return None
    fim, cab, anterior = 12 + n * 16, None, b''
    for k in range(n):
        e = t[k * 16:k * 16 + 16]
        tag, o, ln = e[:4], u32(e, 8, False), u32(e, 12, False)
        if not re.fullmatch(rb'[\x20-\x7e]{4}', tag) or tag < anterior or o < 12 + n * 16 or ln > a['tamanho_max'] \
                or o + ln > a['tamanho_max']:
            return None
        anterior = tag
        fim = max(fim, o + ln)
        if tag == b'head':
            cab = o
    if cab is None:
        return None
    if cab + 16 <= limite and u32(j.ler(off + cab + 12, 4), 0, False) != 0x5F0F3CF5:
        return None
    alinhado = (fim + 3) & ~3
    cff = d[:4] == b'OTTO'
    extra = {'tipo': 'OTF' if cff else 'TTF', 'extensao': 'otf' if cff else 'ttf', 'grupo': 'outro'}
    if alinhado <= limite:
        return res(alinhado, 'bom', 100, **extra)
    if fim <= limite:
        return res(fim, 'bom', 90, **extra)
    return res(limite, 'parcial', 40, **extra)


# --- REG (hive do Windows) -------------------------------------------------------------------------------------------
@validador('reg')
def reg(j, off, limite, a):
    """Hive do registro: cabeçalho "regf" de 4096 bytes (versão 1.x, checksum XOR dos 127 primeiros dwords em 508) e
    hbins de 4096 em 4096 cujo tamanho total vem do cabeçalho. Cada hbin repete seu deslocamento e seu tamanho."""
    h = j.ler(off, 4096)
    if len(h) < 512 or h[:4] != b'regf' or u32(h, 20) != 1 or not 1 <= u32(h, 24) <= 6:
        return None
    ck = 0
    for k in range(127):
        ck ^= u32(h, k * 4)
    ck = 1 if ck == 0 else 0xFFFFFFFE if ck == 0xFFFFFFFF else ck
    if ck != u32(h, 508):
        return None
    dados = u32(h, 40)
    if not dados or dados % 4096 or 4096 + dados > a['tamanho_max']:
        return None
    pos = 0
    while pos < dados:
        if 4096 + pos + 4096 > limite:
            break
        b = j.ler(off + 4096 + pos, 32)
        if len(b) < 32 or b[:4] != b'hbin' or u32(b, 4) != pos or not u32(b, 8) or u32(b, 8) % 4096 \
                or pos + u32(b, 8) > dados:
            break
        pos += u32(b, 8)
    extra = {'tipo': 'REG', 'extensao': 'reg', 'grupo': 'outro'}
    if pos == dados:
        return res(4096 + dados, 'bom', 100, **extra)
    if pos == 0:
        return None
    return res(4096 + pos, 'parcial', 50, **extra)
