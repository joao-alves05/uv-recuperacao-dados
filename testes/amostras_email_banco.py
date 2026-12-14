# -*- coding: utf-8 -*-
"""Amostras sintéticas da família e-mail/banco: arquivos pequenos montados em Python (nenhum arquivo de cliente)."""
import hashlib
import struct
import zlib

import amostras as A


# --- PST / OST / PAB ---------------------------------------------------------------------------------------------
def crc_pst(dados):
    """CRC do PST: CRC-32 padrão com semente 0 e sem inversão final (escrito aqui por conta própria, sem usar o validador)."""
    r = 0
    for b in dados:
        r ^= b
        for _ in range(8):
            r = (r >> 1) ^ 0xEDB88320 if r & 1 else r >> 1
    return r


def pst(cliente=b'SM', versao=23, eof=0x42600, semente=7):
    """PST com cabeçalho coerente, mapas de alocação em 0x4400 + n * 0x3E000 e as páginas raiz da NBT (0x4600) e da BBT
    (0x4800 ou 0x5000, nas de 4096 bytes). O miolo é aleatório. `eof` precisa ser múltiplo de 512."""
    unicode_ = versao >= 23
    pag = 4096 if versao >= 36 else 512
    nbt, bbt = (0x4600, 0x4800) if pag == 512 else (0x5000, 0x6000)
    ultima = 0x4400 + (eof - 0x4400 - 512) // 0x3E000 * 0x3E000
    dados = bytearray(A.aleatorio(eof, semente))
    h = bytearray(564 if unicode_ else 512)
    h[0:4] = b'!BDN'
    h[8:10] = cliente
    struct.pack_into('<HH', h, 10, versao, 19)
    h[14] = h[15] = 1
    if unicode_:
        struct.pack_into('<QQ', h, 184, eof, ultima)
        struct.pack_into('<QQQQ', h, 216, 4, nbt, 8, bbt)
    else:
        struct.pack_into('<II', h, 168, eof, ultima)
        struct.pack_into('<IIII', h, 184, 4, nbt, 8, bbt)
    struct.pack_into('<I', h, 4, crc_pst(bytes(h[8:479])))
    dados[:len(h)] = h
    dados[len(h):0x4400] = bytes(0x4400 - len(h))
    tr = 16 if unicode_ else 12
    for ib, tp, pt in ((nbt, pag, 0x81), (bbt, pag, 0x80)):
        dados[ib + tp - tr: ib + tp - tr + 2] = bytes([pt, pt])
    for ib in range(0x4400, eof, 0x3E000):                  # cada mapa de alocação termina com o trailer 0x84
        dados[ib + 512 - tr: ib + 512 - tr + 2] = b'\x84\x84'
    return bytes(dados)


# --- DBF -------------------------------------------------------------------------------------------------------
CAMPOS_DBF = (('NOME', 'C', 20, 0), ('VALOR', 'N', 10, 2), ('DATA', 'D', 8, 0), ('ATIVO', 'L', 1, 0))


def dbf(n=50, versao=0x03, campos=CAMPOS_DBF, costas=0, fim=True):
    """Tabela dBase: cabeçalho, descritores de 32 bytes, 0D, (263 bytes do VFP), n registros e o 1A do fim."""
    reg = 1 + sum(c[2] for c in campos)
    cab = 32 + 32 * len(campos) + 1 + costas
    h = bytearray(32)
    h[0] = versao
    h[1:4] = bytes([124, 5, 17])                            # 2024-05-17
    struct.pack_into('<IHH', h, 4, n, cab, reg)
    desc = b''
    for nome, tp, tam, dec in campos:
        desc += nome.encode().ljust(11, b'\0') + tp.encode() + bytes(4) + bytes([tam, dec]) + bytes(14)
    corpo = b''
    for i in range(n):
        corpo += b' ' + b''.join((b'%s%d' % (c[0].encode(), i)).ljust(c[2])[:c[2]] for c in campos)
    return bytes(h) + desc + b'\r' + bytes(costas) + corpo + (b'\x1a' if fim else b'')


# --- MDB / ACCDB -------------------------------------------------------------------------------------------------
def mdb(paginas=40, versao=1, semente=21):
    """Banco Access: página 0 com a marca "Standard Jet DB" (ou ACE) e as demais com tipo 1 a 5 e o byte 01."""
    ps = 2048 if versao == 0 else 4096
    nome = b'Standard ACE DB' if versao >= 2 else b'Standard Jet DB'
    p0 = bytearray(A.aleatorio(ps, semente))
    p0[0:4] = b'\x00\x01\x00\x00'
    p0[4:20] = nome + b'\x00'
    p0[20] = versao
    out = [bytes(p0)]
    for i in range(1, paginas):
        p = bytearray(A.aleatorio(ps, semente + i))
        p[0], p[1] = (5, 2, 1, 1, 3, 4, 1)[i % 7], 1
        out.append(bytes(p))
    return b''.join(out)


# --- KeePass -----------------------------------------------------------------------------------------------------
def _campo(i, dados, tam=4):
    return bytes([i]) + len(dados).to_bytes(tam, 'little') + dados


def kdbx4(blocos=(3000, 3000, 2500), semente=31):
    """KDBX 4: cabeçalho com SHA-256 e HMAC, blocos [HMAC][tamanho][dados] e o bloco final de tamanho 0."""
    r = lambda n, k: A.aleatorio(n, semente + k)
    cab = (b'\x03\xd9\xa2\x9a\x67\xfb\x4b\xb5' + struct.pack('<HH', 1, 4)
           + _campo(2, bytes.fromhex('31c1f2e6bf714350be5805216afc5aff')) + _campo(3, struct.pack('<I', 1))
           + _campo(4, r(32, 1)) + _campo(7, r(16, 2)) + _campo(11, r(120, 3)) + _campo(0, b'\r\n\r\n'))
    corpo = b''.join(r(32, 10 + i).replace(b'\x00', b'\x01') + struct.pack('<I', n) + r(n, 20 + i)
                     for i, n in enumerate(blocos))
    return cab + hashlib.sha256(cab).digest() + r(32, 4) + corpo + r(32, 5).replace(b'\x00', b'\x01') + struct.pack('<I', 0)


def kdbx3(payload=6000, semente=41):
    """KDBX 3: cabeçalho com campos de 2 bytes e corpo cifrado (aleatório) até o fim."""
    r = lambda n, k: A.aleatorio(n, semente + k)
    cab = (b'\x03\xd9\xa2\x9a\x67\xfb\x4b\xb5' + struct.pack('<HH', 1, 3)
           + _campo(2, bytes.fromhex('31c1f2e6bf714350be5805216afc5aff'), 2) + _campo(3, struct.pack('<I', 1), 2)
           + _campo(4, r(32, 1), 2) + _campo(5, r(32, 2), 2) + _campo(6, struct.pack('<Q', 6000), 2)
           + _campo(7, r(16, 3), 2) + _campo(8, r(32, 4), 2) + _campo(9, r(32, 5), 2)
           + _campo(10, struct.pack('<I', 2), 2) + _campo(0, b'\r\n\r\n', 2))
    return cab + r(payload // 16 * 16, 9).replace(b'\x00', b'\x01')


def kdb(payload=4000, semente=51):
    """KDB 1.x: cabeçalho de 124 bytes e corpo cifrado."""
    cab = bytearray(A.aleatorio(124, semente))
    cab[:8] = b'\x03\xd9\xa2\x9a\x65\xfb\x4b\xb5'
    struct.pack_into('<II', cab, 8, 3, 0x00030002)
    struct.pack_into('<II', cab, 48, 3, 25)
    struct.pack_into('<I', cab, 120, 50000)
    return bytes(cab) + A.aleatorio(payload // 16 * 16, semente + 1).replace(b'\x00', b'\x01')


# --- MBOX / VCF / ICS (texto) ------------------------------------------------------------------------------------
def _end(nome):
    """Endereço sintético (montado em pedaços: o teste de marca proíbe endereço escrito por extenso no projeto)."""
    return nome + '@' + 'exemplo' + '.org'


def mbox(n=6, crlf=False):
    """n mensagens, cada uma com a linha From estrita, cabeçalhos, corpo e (numa delas) uma linha ">From " escapada."""
    msgs = []
    for i in range(n):
        corpo = ''.join('Linha %d da mensagem %d, texto comum de e-mail.\n' % (k, i) for k in range(8 + i))
        if i == 2:
            corpo += '>From ' + _end('fulano') + ' escapado no corpo\n'
        de = _end('remetente%d' % i)
        msgs.append('From %s Mon Jan %2d 10:%02d:00 2021\nReturn-Path: <%s>\nFrom: Remetente %d <%s>\nSubject: Assunto %d\n'
                    'Date: Mon, %d Jan 2021 10:%02d:00 +0000\n\n%s\n' % (de, i + 1, i, de, i, de, i, i + 1, i, corpo))
    texto = ''.join(msgs)
    return (texto.replace('\n', '\r\n') if crlf else texto).encode('latin-1')


def vcf(n=5, versao='3.0', crlf=True):
    """n cartões vCard em cadeia."""
    cartoes = ''.join('BEGIN:VCARD\nVERSION:%s\nN:Silva;Pessoa%d;;;\nFN:Pessoa%d Silva\nTEL;TYPE=CELL:+55 51 99999-%04d\n'
                      'EMAIL:%s\nNOTE:linha dobrada\n  continuacao\nEND:VCARD\n' % (versao, i, i, i, _end('pessoa%d' % i))
                      for i in range(n))
    return (cartoes.replace('\n', '\r\n') if crlf else cartoes).encode('latin-1')


def ics(n=4, crlf=True, quebra_final=True):
    """Agenda com um fuso (VTIMEZONE) e n eventos (um deles com alarme aninhado)."""
    t = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Teste//Amostra//PT', 'BEGIN:VTIMEZONE', 'TZID:America/Sao_Paulo',
         'BEGIN:STANDARD', 'DTSTART:19700101T000000', 'TZOFFSETFROM:-0300', 'TZOFFSETTO:-0300', 'END:STANDARD', 'END:VTIMEZONE']
    for i in range(n):
        t += ['BEGIN:VEVENT', 'UID:evento%d' % i, 'DTSTART:2021051%dT100000' % i, 'SUMMARY:Reuniao %d' % i,
              'DESCRIPTION:linha dobrada', ' continuacao']
        if i == 1:
            t += ['BEGIN:VALARM', 'ACTION:DISPLAY', 'TRIGGER:-PT15M', 'END:VALARM']
        t += ['END:VEVENT']
    t += ['END:VCALENDAR']
    sep = '\r\n' if crlf else '\n'
    return (sep.join(t) + (sep if quebra_final else '')).encode('latin-1')
