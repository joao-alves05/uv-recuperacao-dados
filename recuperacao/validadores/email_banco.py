# -*- coding: utf-8 -*-
"""Validadores de e-mail e banco de dados: SQLite, PST/OST/PAB, DBF."""
import datetime
import re
import zlib

from ._base import (_data, res, u16, u32, u64)
from ._registro import validador


# --- SQLite ------------------------------------------------------------------------------------------------------------
@validador('sqlite')
def sqlite(j, off, limite, a):
    h = j.ler(off, 100)
    if len(h) < 100 or h[:16] != b'SQLite format 3\x00':
        return None
    pagina = u16(h, 16, False)
    pagina = 65536 if pagina == 1 else pagina
    if pagina < 512 or pagina & (pagina - 1) or h[21:24] != b'\x40\x20\x20':
        return None
    paginas = u32(h, 28, False)
    if paginas == 0 or u32(h, 24, False) != u32(h, 92, False):
        return None                                     # tamanho em páginas não confiável: sem como saber o fim
    if u32(h, 56, False) not in (1, 2, 3) or not 1 <= u32(h, 44, False) <= 4:
        return None                                     # codificação do texto e formato do esquema fora do padrão
    total = paginas * pagina
    if total > a['tamanho_max']:
        return None
    primeira = j.ler(off + 100, 1)                      # a página do esquema é uma página de árvore (folha ou interna)
    if not primeira or primeira[0] not in (5, 13):
        return None
    if total > limite:
        return res(limite // pagina * pagina or pagina, 'parcial', 50)
    # confere o corpo por amostra: página inteira de zeros no meio do banco = trecho sobrescrito ou perdido
    passo = max(1, paginas // 64)
    for n in range(1, paginas, passo):
        if not any(j.ler(off + n * pagina, min(pagina, 4096))):
            return res(n * pagina, 'parcial', 40)
    return res(total, 'bom', 100)


# --- PST / OST / PAB (Outlook) -----------------------------------------------------------------------------------------
# Fonte: [MS-PST] 2.2.2.6 HEADER, 2.2.2.5 ROOT e 2.2.2.7.1 PAGETRAILER. Os deslocamentos do cabeçalho Unicode (ibFileEof em 184,
# ibAMapLast em 192, BREFNBT em 216, BREFBBT em 232) e o CRC parcial foram conferidos em OSTs reais (ibFileEof = tamanho do
# arquivo; CRC bate). Os do ANSI (ibFileEof em 168) e a conferência das páginas raiz vêm da especificação, sem arquivo real.
_PST_CLIENTE = {b'SM': ('PST', 'pst'), b'SO': ('OST', 'ost'), b'AB': ('PAB', 'pab')}


def _crc_pst(dados):
    """CRC-32 do PST: o padrão (polinômio refletido 0xEDB88320) com semente 0 e sem a inversão final."""
    return zlib.crc32(dados, 0xFFFFFFFF) ^ 0xFFFFFFFF


@validador('pst')
def pst(j, off, limite, a):
    h = j.ler(off, 564)
    if len(h) < 564 or h[:4] != b'!BDN' or h[8:10] not in _PST_CLIENTE or h[14] != 1 or h[15] != 1:
        return None
    tipo, ext = _PST_CLIENTE[h[8:10]]
    versao = u16(h, 10)
    if versao in (14, 15):                                  # ANSI: ponteiros de 32 bits, páginas de 512 bytes
        eof, ultima_amap = u32(h, 168), u32(h, 172)
        refs, pagina, trailer = (u32(h, 188), u32(h, 196)), (512,), 12
    elif versao in (23, 36, 37):                            # Unicode (36 e 37: páginas de 4096 bytes)
        eof, ultima_amap = u64(h, 184), u64(h, 192)
        refs, pagina, trailer = (u64(h, 224), u64(h, 240)), ((512,) if versao == 23 else (4096, 512)), 16
    else:
        return None
    if eof < 0x4600 or eof % 64 or eof > a['tamanho_max'] or ultima_amap % 512 or ultima_amap >= eof:
        return None
    if versao < 36 and (ultima_amap - 0x4400) % 0x3E000:    # os mapas de alocação ficam em 0x4400 + n * 0x3E000
        return None
    crc = u32(h, 4) == _crc_pst(h[8:479])
    for ib, ptype in zip(refs, (0x81, 0x80)):               # raiz da árvore de nós (NBT) e de blocos (BBT)
        if ib % 512 or ib < 0x4400 or ib + 512 > eof:
            return None
        if ib + pagina[0] > limite:
            return res(limite // 512 * 512, 'parcial', 50, tipo=tipo, extensao=ext)   # cortado antes de dar para conferir
        confere = False
        for tp in pagina:
            t = j.ler(off + ib + tp - trailer, 2)
            confere = confere or (len(t) == 2 and t[0] == t[1] == ptype and ib + tp <= eof)
        if not confere:
            return None
    if eof > limite:
        return res(limite // 512 * 512, 'parcial', 50, tipo=tipo, extensao=ext)
    return res(eof, 'bom', 100 if crc else 80, tipo=tipo, extensao=ext)


# --- DBF (dBase, FoxPro, Clipper) ------------------------------------------------------------------------------------------
# O cabeçalho tem 1 byte de versão: por isso a conferência é pesada e rejeita cedo (32 bytes de cabeçalho, depois os campos).
_DBF_CAMPOS = b'CNFDLMGBIYT@+OP0VWQ'                         # tipos de campo (dBase, FoxPro, Visual FoxPro)
_DBF_NOME = re.compile(rb'[A-Za-z_][A-Za-z0-9_]{0,10}')
_DBF_COSTAS = 263                                           # o Visual FoxPro guarda 263 bytes (ligação ao .dbc) depois do 0D


@validador('dbf')
def dbf(j, off, limite, a):
    h = j.ler(off, 32)
    if len(h) < 32 or h[12:14] != b'\x00\x00' or h[30:32] != b'\x00\x00':
        return None
    ano = h[1] + (1900 if h[1] >= 80 else 2000)
    try:
        datetime.date(ano, h[2], h[3])
    except ValueError:
        return None
    n, cab, reg = u32(h, 4), u16(h, 8), u16(h, 10)
    if reg < 2 or not 65 <= cab <= 32 + 32 * 255 + 1 + _DBF_COSTAS or (cab - 33) % 32 not in (0, _DBF_COSTAS % 32):
        return None
    total = cab + n * reg + 1
    if total > a['tamanho_max']:
        return None
    c = j.ler(off, cab)
    if len(c) < cab:
        return None
    pos, soma = 32, 1                                       # 1 byte de marca de apagado por registro
    while pos < cab and c[pos] != 0x0D:
        d = c[pos:pos + 32]
        nome = d[:11].split(b'\x00')[0]
        if len(d) < 32 or pos + 32 >= cab or not _DBF_NOME.fullmatch(nome) or d[11] not in _DBF_CAMPOS or d[16] == 0:
            return None
        soma += d[16]
        pos += 32
    if pos + 1 != cab and pos + 1 + _DBF_COSTAS != cab or soma != reg:
        return None
    ini = off + cab
    inteiro = total - 1 <= limite
    q = n if inteiro else (limite - cab) // reg             # registros inteiros que a mídia traz
    if q <= 0 and n > 0:
        return None
    passo = max(1, q // 64)
    bons = 0
    for i in sorted(set(range(0, q, passo)) | {q - 1}) if q else ():
        f = j.ler(ini + i * reg, 1)
        if not f or f[0] not in (0x20, 0x2A):               # marca de apagado: espaço ou asterisco
            return res(cab + bons * reg, 'parcial', 40, data=_data(ano, h[2], h[3])) if bons else None
        bons = i + 1
    extra = dict(data=_data(ano, h[2], h[3]))
    if not inteiro:
        return res(cab + q * reg, 'parcial', 50, **extra)
    if j.ler(off + total - 1, 1) != b'':
        return res(cab + n * reg, 'parcial', 40, **extra) if n else None   # sem a marca de fim: tabela não fechada
    return res(total, 'bom', 100, **extra)
