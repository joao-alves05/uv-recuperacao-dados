# -*- coding: utf-8 -*-
"""Amostras sintéticas de documento para os testes: DWG, CDR, AI, EPS/PS, INDD, OLE2 com subtipo, DXF, DJVU e SKP."""
import io
import random
import struct
import uuid
import zipfile


def aleatorio(n, semente=1):
    return random.Random(semente).randbytes(n)


def ole2(nomes, clsid=None):
    """OLE2 com setores de 512 bytes: FAT (setor 0), diretório (setores 1 a k) e um setor de dados. `nomes` são
    fluxos/armazenamentos da raiz; `clsid` (bytes) vai na entrada raiz."""
    livre = 0xFFFFFFFF
    entradas = [(u'Root Entry', 5)] + [(n, 2) for n in nomes]
    k = -(-len(entradas) // 4)
    cab = bytearray(512)
    cab[0:8] = b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
    struct.pack_into('<HHHHH', cab, 24, 0x3E, 3, 0xFFFE, 9, 6)
    struct.pack_into('<IIIIII', cab, 40, 0, 1, 1, 0, 4096, 0xFFFFFFFE)
    struct.pack_into('<II', cab, 64, 0, 0xFFFFFFFE)
    struct.pack_into('<I', cab, 72, 0)
    struct.pack_into('<109I', cab, 76, 0, *([livre] * 108))
    fat = [0xFFFFFFFD] + [i + 1 for i in range(1, k)] + [0xFFFFFFFE, 0xFFFFFFFE]
    fat = struct.pack('<128I', *(fat + [livre] * (128 - len(fat))))
    dire = b''
    for i, (n, tipo) in enumerate(entradas):
        e = bytearray(128)
        nb = n.encode('utf-16-le') + b'\x00\x00'
        e[0:len(nb)] = nb
        struct.pack_into('<H', e, 64, len(nb))
        e[66] = tipo
        if i == 0 and clsid:
            e[80:96] = clsid
        dire += bytes(e)
    dire += bytes(512 * k - len(dire))
    return bytes(cab) + fat + dire + aleatorio(512, 15)


# --- DWG -------------------------------------------------------------------------------------------------------------
def dwg(versao=b'AC1015', semente=1):
    if versao <= b'AC1015':
        h = bytearray(0x100)
        h[:6] = versao
        sent_cab = bytes.fromhex('CF7B1F23FDDE38A95F7C68B84E6D335F')
        sent_img = bytes.fromhex('1F256D07D4362828' '9D57CA3F9D44102B')
        ini = 0x100
        img = 0x100 + 1000 + 600 + 400
        h[0x0D:0x11] = struct.pack('<I', img)
        struct.pack_into('<I', h, 0x15, 3)
        for k, (pos, tam) in enumerate(((ini, 1000), (ini + 1000, 600), (ini + 1600, 400))):
            h[0x19 + 9 * k] = k
            struct.pack_into('<II', h, 0x1A + 9 * k, pos, tam)
        corpo = sent_cab + aleatorio(1000 - 16, semente) + aleatorio(600, semente + 1) + aleatorio(400, semente + 2)
        imagem = sent_img + struct.pack('<I', 300) + aleatorio(300, semente + 3) + aleatorio(16, semente + 4)
        return bytes(h) + corpo + imagem
    h = bytearray(aleatorio(0x100, semente))
    h[:6] = versao
    h[6:0x80] = bytes(0x80 - 6)
    d = bytearray(0x6C)
    d[:12] = b'AcFssFcAJMB\0'
    struct.pack_into('<I', d, 0x10, 0x6C)
    total = 0x100 + 4000
    struct.pack_into('<Q', d, 0x2C, total - 0x100)
    seed, cif = 1, bytearray()
    for b in d:
        seed = (seed * 0x343FD + 0x269EC3) & 0xFFFFFFFF
        cif.append(b ^ (seed >> 16 & 0xFF))
    h[0x80:0x80 + 0x6C] = cif
    return bytes(h) + aleatorio(4000, semente + 1)


# --- CDR -------------------------------------------------------------------------------------------------------------
def _chunk(tag, corpo):
    return tag + struct.pack('<I', len(corpo)) + corpo + (b'\0' if len(corpo) & 1 else b'')


def cdr(versao=b'CDR6', semente=1):
    corpo = versao + _chunk(b'vrsn', b'\x06\x00') + _chunk(b'LIST', b'DISP' + aleatorio(300, semente)) \
        + _chunk(b'LIST', b'doc ' + aleatorio(601, semente + 1)) + _chunk(b'LIST', b'page' + aleatorio(500, semente + 2))
    return b'RIFF' + struct.pack('<I', len(corpo)) + corpo


def cdr_zip(semente=1):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', zipfile.ZIP_STORED) as z:
        z.writestr('content/riffData.cdr', aleatorio(900, semente))
        z.writestr('metadata.xml', b'<x/>')
    return b.getvalue()


# --- AI --------------------------------------------------------------------------------------------------------------
def ai(semente=1):
    """PDF mínimo com o criador "Adobe Illustrator" no primeiro objeto (dicionário Info)."""
    corpo = (b'%PDF-1.5\n1 0 obj\n<< /Creator (Adobe Illustrator 26.0) /CreationDate (D:20210517102030) >>\nendobj\n'
             b'2 0 obj\n<< /Type /Catalog /Pages 3 0 R >>\nendobj\n3 0 obj\n<< /Type /Pages /Kids [] /Count 0 >>\nendobj\n')
    xref = len(corpo)
    corpo += b'xref\n0 4\n0000000000 65535 f \n'
    return corpo + b'trailer\n<< /Size 4 /Root 2 0 R /Info 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % xref


def pdf_comum():
    return ai().replace(b'Adobe Illustrator 26.0', b'Algum Programa 1.0')


# --- EPS -------------------------------------------------------------------------------------------------------------
def eps(epsf=True, aninhado=False):
    cab = b'%!PS-Adobe-3.0 EPSF-3.0\n' if epsf else b'%!PS-Adobe-3.0\n'
    corpo = cab + b'%%Title: sintetico\n%%BoundingBox: 0 0 100 100\n%%Creator: teste\n%%EndComments\n'
    corpo += b'newpath 0 0 moveto 100 100 lineto stroke\n' * 20
    if aninhado:
        corpo += b'%%BeginDocument: interno.eps\n%!PS-Adobe-3.0 EPSF-3.0\nshowpage\n%%EOF\n%%EndDocument\n'
    return corpo + b'showpage\n%%EOF\n'


# --- INDD ------------------------------------------------------------------------------------------------------------
def indd(paginas=6, pagina=4096, little=True, semente=1):
    guid = bytes.fromhex('0606EDF5D81D46E5BD31EFE7FE74B71D')
    e = '<' if little else '>'
    saida = bytearray()
    for i in range(paginas):
        p = bytearray(aleatorio(pagina, semente + i))
        if i < 2:
            p[:16] = guid
            p[16:24] = b'DOCUMENT'
            p[24] = 1 if little else 2
            struct.pack_into(e + 'I', p, 40, pagina)
            struct.pack_into(e + 'I', p, 280, paginas)
        saida += p
    return bytes(saida)


# --- OLE2: MSG --------------------------------------------------------------------------------
def msg():
    return ole2(['__properties_version1.0', '__substg1.0_0037001F', '__nameid_version1.0'])


# --- OLE2: MSI -----------------------------------------------------------------------------------------------
def msi():
    return ole2(['SummaryInformation'], uuid.UUID('000C1084-0000-0000-C000-000000000046').bytes_le)


# --- OLE2: VSD -----------------------------------------------------------------------------------------------
def vsd():
    return ole2(['VisioDocument', 'SummaryInformation'])


# --- OLE2: PUB -----------------------------------------------------------------------------------------------
def pub():
    return ole2(['Quill', 'Contents', 'Escher'])


# --- OLE2: RVT -----------------------------------------------------------------------------------------------
def rvt():
    return ole2(['BasicFileInfo', 'Formats', 'Latest', 'Global'])


# --- DXF -------------------------------------------------------------------------------------------------------------
def dxf(fim=b'\n', secao=b'ENTITIES'):
    t = [b'  0', b'SECTION', b'  2', b'HEADER', b'  9', b'$ACADVER', b'  1', b'AC1015', b'  0', b'ENDSEC',
         b'  0', b'SECTION', b'  2', secao]
    for i in range(30):
        t += [b'  0', b'LINE', b'  8', b'0', b' 10', b'%d.5' % i, b' 20', b'1.0']
    t += [b'  0', b'ENDSEC', b'  0', b'EOF']
    return fim.join(t) + fim


# --- DJVU ------------------------------------------------------------------------------------------------------------
def djvu(tipo=b'DJVU', semente=1):
    def chunk(i, c):
        return i + struct.pack('>I', len(c)) + c + (b'\0' if len(c) & 1 else b'')
    corpo = tipo + chunk(b'INFO', aleatorio(10, semente)) + chunk(b'Sjbz', aleatorio(701, semente + 1)) \
        + chunk(b'BG44', aleatorio(400, semente + 2))
    return b'AT&TFORM' + struct.pack('>I', len(corpo)) + corpo


# --- SKP -------------------------------------------------------------------------------------------------------------
def skp(semente=1):
    cab = b'\xff\xfe\xff\x0e' + 'SketchUp Model'.encode('utf-16-le') + b'\xff\xfe\xff\x0c' + '{16.0.19912}'.encode('utf-16-le')
    return cab + aleatorio(5000, semente).replace(b'\0\0', b'\1\1') + bytes(4096)
