# -*- coding: utf-8 -*-
"""Validadores de documento: PDF (e AI), OLE2 (DOC, XLS, PPT, MSG, MSI, VSD, PUB, RVT), RTF, DWG, CDR, EPS/PS, INDD,
DXF, DJVU e SKP."""
import re
import struct
import uuid

from ._base import (res, u16, u32, u64, _data, _ate_zeros)
from ._ganchos import OLE2_SUBTIPOS, PDF_SUBTIPOS, ole2_subtipo, pdf_subtipo, zip_subtipo
from ._registro import validador


# --- PDF -------------------------------------------------------------------------------------------------------------
_CONTINUA_PDF = re.compile(rb'\d+\s+\d+\s+obj|xref|trailer|startxref')
_PDF_DATA = re.compile(rb'/CreationDate\s*\(D:(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})')


def _pdf(j, off, limite, a):
    cabeca = j.ler(off, 1024)
    if not re.match(rb'%PDF-[12]\.\d', cabeca) or b'obj' not in cabeca:
        return None
    fim = off + limite
    pos = off + 8
    fim_pdf = None
    while pos < fim:
        n = min(1 << 20, fim - pos)
        c = j.ler(pos, n)
        if not c:
            break
        i = c.find(b'%%EOF')
        if i < 0:
            if len(c) < n:
                break
            pos += max(1, len(c) - 4)
            continue
        e = pos + i + 5
        cauda = j.ler(e, 48)
        k = 0
        while k < len(cauda) and cauda[k] in b'\r\n \t':
            k += 1
        fim_pdf = e + (2 if cauda[:2] == b'\r\n' else 1 if cauda[:1] in (b'\r', b'\n') else 0)
        if _CONTINUA_PDF.match(cauda[k:]):
            pos = e
            continue
        break
    # a data: dicionário Info costuma estar no começo (arquivo pequeno) ou no fim
    data = None
    for ini, tam in ((off, 16384), (max(off, (fim_pdf or off) - 4096), 4096)):
        m = _PDF_DATA.search(j.ler(ini, tam))
        if m:
            data = _data(*(int(x) for x in m.groups()))
            if data:
                break
    if fim_pdf is None:
        return res(_ate_zeros(j, off + 8, fim) - off, 'parcial', 30, data=data)
    tail = j.ler(max(off, fim_pdf - 1100), min(1100, fim_pdf - off))
    k = tail.rfind(b'startxref')
    ok = False
    if k >= 0:
        m = re.match(rb'startxref\s+(\d+)', tail[k:])
        if m:
            alvo = j.ler(off + int(m.group(1)), 40) if int(m.group(1)) < limite else b''
            ok = bool(re.match(rb'xref|\d+\s+\d+\s+obj', alvo))
    if ok:
        return res(fim_pdf - off, 'bom', 100, data=data)
    return res(fim_pdf - off, 'parcial', 60, data=data)


@validador('pdf')
def pdf(j, off, limite, a):
    r = _pdf(j, off, limite, a)
    if r is not None:
        cabeca = j.ler(off, 65536)
        sub = next((x for x in (f(cabeca) for f in PDF_SUBTIPOS) if x), None)
        if sub:
            r.update(tipo=sub[0], extensao=sub[0].lower(), grupo=sub[1])
    return r


# --- OLE2 (DOC, XLS, PPT antigos) ---------------------------------------------------------------------------------------
_OLE_LIVRE = 0xFFFFFFFF
_NOMES_OLE = (('WordDocument', 'DOC'), ('Workbook', 'XLS'), ('Book', 'XLS'), ('PowerPoint Document', 'PPT'))


@validador('ole2')
def ole2(j, off, limite, a):
    h = j.ler(off, 512)
    if len(h) < 512 or h[:8] != b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
        return None
    sh = u16(h, 30)
    if sh not in (9, 12) or u16(h, 32) != 6 or u16(h, 28) != 0xFFFE:
        return None
    setor = 1 << sh
    nfat, dir0, difat0, ndifat = u32(h, 44), u32(h, 48), u32(h, 68), u32(h, 72)
    if not 0 < nfat < 100000 or ndifat > 1000:
        return None
    fat_setores = [x for x in struct.unpack_from('<109I', h, 76) if x != _OLE_LIVRE][:nfat]
    prox, vistos = difat0, 0
    while len(fat_setores) < nfat and prox < 0xFFFFFFFA and vistos < ndifat:
        d = j.ler(off + (prox + 1) * setor, setor)
        if len(d) < setor:
            return None
        ent = struct.unpack_from('<%dI' % (setor // 4), d)
        fat_setores += [x for x in ent[:-1] if x != _OLE_LIVRE]
        prox, vistos = ent[-1], vistos + 1
    fat_setores = fat_setores[:nfat]
    fat = []
    for s in fat_setores:
        d = j.ler(off + (s + 1) * setor, setor)
        if len(d) < setor:
            return res(min(limite, (s + 2) * setor), 'parcial', 40)
        fat.extend(struct.unpack_from('<%dI' % (setor // 4), d))
    ultimo = max((i for i, v in enumerate(fat) if v != _OLE_LIVRE), default=-1)
    if ultimo < 0:
        return None
    total = (ultimo + 2) * setor
    # o tipo vem do diretório (cadeia a partir de dir0)
    tipo = 'DOC'
    achado, s, n = False, dir0, 0
    nomes, clsid, grupo = set(), b'', None
    while s < len(fat) and s < 0xFFFFFFFA and n < 64:
        d = j.ler(off + (s + 1) * setor, setor)
        for k in range(0, len(d) - 127, 128):
            nl = u16(d, k + 64)
            if n == 0 and k == 0:
                clsid = bytes(d[80:96])
            if 2 <= nl <= 64:
                nm = d[k:k + nl - 2].decode('utf-16-le', 'replace')
                nomes.add(nm)
                for chave, t in _NOMES_OLE:
                    if nm == chave:
                        tipo, achado = t, True
        s, n = fat[s], n + 1
    if not achado:
        tipo = 'DOC'
    sub = next((x for x in (f(nomes, clsid) for f in OLE2_SUBTIPOS) if x), None)
    if sub:
        tipo, grupo, achado = sub[0], sub[1], True
    if total > a['tamanho_max']:
        return None
    if total > limite:
        return res(limite, 'parcial', 50, tipo=tipo, extensao=tipo.lower(), grupo=grupo)
    return res(total, 'bom', 100 if achado else 70, tipo=tipo, extensao=tipo.lower(), grupo=grupo)


# --- RTF ---------------------------------------------------------------------------------------------------------------
_RTF_CONTROLE = re.compile(rb'\\(ansi|mac|pca?|deff\d|adeflang|fonttbl|uc\d)')
_RTF_TOKEN =re.compile(rb'\\.|[{}]', re.S)


@validador('rtf')
def rtf(j, off, limite, a):
    cabeca = j.ler(off, 200)
    if cabeca[:6] != b'{\\rtf1' or not _RTF_CONTROLE.search(cabeca):
        return None
    fim = off + limite
    pos, prof = off, 0
    while pos < fim:
        n = min(1 << 20, fim - pos)
        c = j.ler(pos, n)
        if not c:
            break
        avanco = len(c)
        if avanco == n and pos + n < fim and (len(c) - len(c.rstrip(b'\\'))) % 2 == 1:
            c, avanco = c[:-1], avanco - 1             # barra solta no fim: o caractere escapado vem no próximo pedaço
        for m in _RTF_TOKEN.finditer(c):
            if m.group() == b'{':
                prof += 1
            elif m.group() == b'}':
                prof -= 1
                if prof == 0:
                    return res(pos + m.end() - off, 'bom', 90)
        pos += avanco
        if avanco < n:
            break
    util = _ate_zeros(j, off, fim) - off
    return res(util, 'parcial', 30) if util >= 64 else None


# --- DWG (AutoCAD) ---------------------------------------------------------------------------------------------------
_DWG_VERSOES = (b'AC1012', b'AC1014', b'AC1015', b'AC1018', b'AC1021', b'AC1024', b'AC1027', b'AC1032')
_DWG_SENT_CABECALHO = bytes.fromhex('CF7B1F23FDDE38A95F7C68B84E6D335F')       # abre a seção de variáveis (R13 a R2000)
_DWG_SENT_IMAGEM = bytes.fromhex('1F256D07D4362828 9D57CA3F9D44102B'.replace(' ', ''))


def _dwg_decifrar(d):
    """O bloco de 0x6C bytes do cabeçalho do R2004+ é cifrado com um gerador congruencial linear (semente 1)."""
    semente, saida = 1, bytearray()
    for b in d:
        semente = (semente * 0x343FD + 0x269EC3) & 0xFFFFFFFF
        saida.append(b ^ (semente >> 16 & 0xFF))
    return bytes(saida)


@validador('dwg')
def dwg(j, off, limite, a):
    """DWG: "AC10xx". R13 a R2000: tabela de localizadores (número, posição, tamanho) no cabeçalho; o fim é o maior
    posição + tamanho, ou o fim da imagem de pré-visualização. R2004 em diante: o bloco cifrado em 0x80 traz "AcFssFcAJMB"
    e o endereço do fim da última página de seção (relativo a 0x100). Esse fim do R2004+ vem da especificação, não de
    arquivo real: pontuação 70."""
    h = j.ler(off, 0x100)
    if len(h) < 0x100 or h[:6] not in _DWG_VERSOES:
        return None
    extra = {'tipo': 'DWG', 'extensao': 'dwg', 'grupo': 'documento'}
    if h[:6] <= b'AC1015':
        n = u32(h, 0x15)
        if not 3 <= n <= 6:
            return None
        fim, ini_dados = 0, 0x19 + 9 * n
        for k in range(n):
            num, pos, tam = h[0x19 + 9 * k], u32(h, 0x1A + 9 * k), u32(h, 0x1E + 9 * k)
            if num != k or pos < ini_dados or not tam or pos + tam > a['tamanho_max']:
                return None
            fim = max(fim, pos + tam)
            if k == 0 and pos + 16 <= limite and j.ler(off + pos, 16) != _DWG_SENT_CABECALHO:
                return None
        img = u32(h, 0x0D)
        if img:
            c = j.ler(off + img, 20) if img + 20 <= limite else b''
            if c and c[:16] != _DWG_SENT_IMAGEM:
                return None
            if len(c) == 20:
                fim = max(fim, img + 16 + 4 + u32(c, 16) + 16)
        pont = 90
    else:
        d = _dwg_decifrar(h[0x80:0x80 + 0x6C])
        if d[:12] != b'AcFssFcAJMB\0' or u32(d, 0x10) != 0x6C:
            return None
        fim = u64(d, 0x2C) + 0x100
        if not 0x200 <= fim <= a['tamanho_max']:
            return None
        pont = 70
    if fim > limite:
        return res(limite, 'parcial', 40, **extra)
    return res(fim, 'bom', pont, **extra)


# --- CDR (CorelDRAW) ---------------------------------------------------------------------------------------------------
@validador('cdr')
def cdr(j, off, limite, a):
    """CDR até o X4: RIFF de forma "CDR?" (o último caractere é a versão) com os pedaços encadeados até o fim declarado.
    O X5 em diante é um ZIP e sai pelo gancho zip_subtipo (content/riffData.cdr)."""
    h = j.ler(off, 20)
    if len(h) < 20 or h[:4] != b'RIFF' or h[8:11] != b'CDR' or not re.match(rb'[0-9A-Za-z]', h[11:12]):
        return None
    tam = u32(h, 4) + 8
    if tam < 20 or tam > a['tamanho_max'] or h[12:16] not in (b'vrsn', b'LIST', b'DISP', b'doc '):
        return None
    pos, alcance, validos = off + 12, min(off + tam, off + limite), 0
    extra = {'tipo': 'CDR', 'extensao': 'cdr', 'grupo': 'documento'}
    for _ in range(1000000):
        if pos >= alcance - 1:
            break
        c = j.ler(pos, 8)
        if len(c) < 8 or not re.fullmatch(rb'[ -~]{4}', c[:4]) or pos + 8 + u32(c, 4) > off + tam:
            return res(pos - off, 'parcial', 40, **extra) if validos >= 2 else None     # 1 pedaço só não prova nada
        validos += 1
        fim_chunk = pos + 8 + u32(c, 4)
        pos = fim_chunk + (u32(c, 4) & 1)
    if off + tam > off + limite:
        return res(limite, 'parcial', 50, **extra)
    return res(tam, 'bom', 100, **extra)


@zip_subtipo
def _zip_cdr(j, off, nomes):
    """CorelDRAW X5 em diante: pacote ZIP com content/riffData.cdr."""
    if 'content/riffData.cdr' in nomes:
        return 'CDR', 'documento'
    return None


# --- AI (Illustrator, PDF compatível) ---------------------------------------------------------------------------------
@pdf_subtipo
def _pdf_illustrator(cabeca):
    """AI salvo com compatibilidade PDF: o criador (Info, XMP) é o Adobe Illustrator nos primeiros 64 KiB. Também pega PDF
    exportado pelo Illustrator, que o próprio programa abre como AI."""
    if b'Adobe Illustrator' in cabeca:
        return 'AI', 'documento'
    return None


# --- EPS / PS ------------------------------------------------------------------------------------------------------
_EPS_MARCA = re.compile(rb'(?:^|[\r\n])%%(BeginDocument|EndDocument|EOF)')


@validador('eps')
def eps(j, off, limite, a):
    """PostScript: "%!PS-Adobe-N.N" e cabeçalho de texto; EPS se a primeira linha traz EPSF. O fim é o primeiro %%EOF
    fora de %%BeginDocument/%%EndDocument. Sem %%EOF, sai parcial até os zeros."""
    cab = j.ler(off, 4096)
    texto = cab.split(b'%%EOF')[0]                  # o que vem depois do fim não conta para o teste de texto
    if not re.match(rb'%!PS-Adobe-[1-3]\.\d', cab) or sum(1 for b in texto if b > 126 or b < 32 and b not in b'\r\n\t\f') > len(texto) // 50:
        return None
    primeira = cab.split(b'\n', 1)[0].split(b'\r', 1)[0]
    extra = {'tipo': 'EPS', 'extensao': 'eps', 'grupo': 'documento'} if b'EPSF' in primeira \
        else {'tipo': 'PS', 'extensao': 'ps', 'grupo': 'documento'}
    fim, pos, prof, cauda, feito = off + limite, off, 0, b'', off
    while pos < fim:
        c = j.ler(pos, min(1 << 20, fim - pos))
        if not c:
            break
        janela, base = cauda + c, pos - len(cauda)
        for m in _EPS_MARCA.finditer(janela):
            if base + m.end() <= feito:
                continue
            nome = m.group(1)
            if nome == b'BeginDocument':
                prof += 1
            elif nome == b'EndDocument':
                prof = max(0, prof - 1)
            elif prof == 0:
                e = base + m.end()
                fim_linha = j.ler(e, 2)
                e += 2 if fim_linha == b'\r\n' else 1 if fim_linha[:1] in (b'\r', b'\n') else 0
                return res(e - off, 'bom', 100, **extra)
        feito = base + len(janela)
        cauda = janela[-16:]
        pos += len(c)
    util = _ate_zeros(j, off, off + limite) - off
    return res(util, 'parcial', 30, **extra) if util >= 64 else None


# --- INDD (InDesign) ---------------------------------------------------------------------------------------------------
_INDD_GUID = bytes.fromhex('0606EDF5D81D46E5BD31EFE7FE74B71D')


@validador('indd')
def indd(j, off, limite, a):
    """InDesign: duas páginas mestras de 4096 bytes (a segunda também abre com o GUID) com "DOCUMENT" e a ordem de bytes;
    o tamanho é número de páginas x tamanho da página. Os deslocamentos 40 (página) e 280 (número de páginas) vêm de
    documentação de formato, não de arquivo real: pontuação 80."""
    h = j.ler(off, 512)
    if len(h) < 512 or h[:16] != _INDD_GUID or h[16:24] != b'DOCUMENT' or h[24] not in (1, 2):
        return None
    le = h[24] == 1
    pagina, paginas = u32(h, 40, le), u32(h, 280, le)
    if pagina < 4096 or pagina & (pagina - 1) or pagina > 65536 or paginas < 2 or paginas * pagina > a['tamanho_max']:
        return None
    segunda = j.ler(off + pagina, 24) if 2 * pagina <= limite else b''
    if segunda and (segunda[:16] != _INDD_GUID or segunda[16:24] != b'DOCUMENT'):
        return None
    extra = {'tipo': 'INDD', 'extensao': 'indd', 'grupo': 'documento'}
    if paginas * pagina > limite:
        return res(limite, 'parcial', 40, **extra)
    return res(paginas * pagina, 'bom', 80, **extra)


# --- OLE2: MSG ----------------------------------------------------------------------------------------------------------
@ole2_subtipo
def _ole2_msg(nomes, clsid):
    """Outlook MSG: fluxo __properties_version1.0 e armazenamentos __substg1.0_*."""
    if '__properties_version1.0' in nomes and any(n.startswith('__substg1.0_') for n in nomes):
        return 'MSG', 'documento'
    return None


# --- OLE2: MSI ---------------------------------------------------------------------------------------------------------
_CLSID_MSI = uuid.UUID('000C1084-0000-0000-C000-000000000046').bytes_le


@ole2_subtipo
def _ole2_msi(nomes, clsid):
    """Windows Installer: o CLSID da raiz é {000C1084-0000-0000-C000-000000000046}."""
    if clsid == _CLSID_MSI:
        return 'MSI', 'outro'
    return None


# --- OLE2: VSD ---------------------------------------------------------------------------------------------------------
@ole2_subtipo
def _ole2_vsd(nomes, clsid):
    """Visio antigo: fluxo VisioDocument."""
    return ('VSD', 'documento') if 'VisioDocument' in nomes else None


# --- OLE2: PUB ---------------------------------------------------------------------------------------------------------
@ole2_subtipo
def _ole2_pub(nomes, clsid):
    """Publisher: fluxos Contents e o armazenamento Quill."""
    return ('PUB', 'documento') if 'Quill' in nomes and 'Contents' in nomes else None


# --- OLE2: RVT ---------------------------------------------------------------------------------------------------------
@ole2_subtipo
def _ole2_rvt(nomes, clsid):
    """Revit: BasicFileInfo mais Formats ou Global."""
    if 'BasicFileInfo' in nomes and ('Formats' in nomes or 'Global' in nomes):
        return 'RVT', 'documento'
    return None


# --- DXF ---------------------------------------------------------------------------------------------------------------
_DXF_SECOES = (b'HEADER', b'CLASSES', b'TABLES', b'BLOCKS', b'ENTITIES', b'OBJECTS')
_DXF_FIM = re.compile(rb'\n[ \t]*0[ \t]*\r?\nEOF[ \t]*(\r?\n)?')


@validador('dxf')
def dxf(j, off, limite, a):
    """DXF de texto: pares código/valor (código inteiro numa linha, valor na seguinte) abrindo com 0/SECTION e o nome de
    uma seção conhecida. O fim é o par "0 / EOF". Sem ele, sai parcial até os zeros."""
    cab = j.ler(off, 2048)
    linhas = cab.replace(b'\r\n', b'\n').split(b'\n')
    texto = cab.split(b'EOF')[0]
    if len(linhas) < 6 or any(b > 126 or b < 9 for b in texto):
        return None
    if linhas[0].strip() != b'0' or linhas[1].strip() != b'SECTION' or linhas[2].strip() != b'2' \
            or linhas[3].strip() not in _DXF_SECOES:
        return None
    for k in range(0, min(len(linhas) - 1, 40), 2):
        if not re.fullmatch(rb'\s*-?\d{1,4}\s*', linhas[k]):
            return None
    fim, pos, cauda = off + limite, off, b''
    while pos < fim:
        c = j.ler(pos, min(1 << 20, fim - pos))
        if not c:
            break
        janela, base = cauda + c, pos - len(cauda)
        m = _DXF_FIM.search(janela)
        if m:
            return res(base + m.end() - off, 'bom', 100, tipo='DXF', extensao='dxf', grupo='documento')
        cauda = janela[-32:]
        pos += len(c)
    util = _ate_zeros(j, off, off + limite) - off
    return res(util, 'parcial', 30, tipo='DXF', extensao='dxf', grupo='documento') if util >= 64 else None


# --- DJVU --------------------------------------------------------------------------------------------------------------
@validador('djvu')
def djvu(j, off, limite, a):
    """DjVu: "AT&TFORM", tamanho big-endian (de "DJVU"/"DJVM"/"DJVI"/"THUM" em diante) e pedaços (id de 4 letras, tamanho
    big-endian, dados com preenchimento par) que fecham o tamanho. O fim é 12 + tamanho."""
    h = j.ler(off, 16)
    if len(h) < 16 or h[:8] != b'AT&TFORM' or h[12:16] not in (b'DJVU', b'DJVM', b'DJVI', b'THUM'):
        return None
    tam = 12 + u32(h, 8, False)
    if tam < 24 or tam > a['tamanho_max']:
        return None
    extra = {'tipo': 'DJVU', 'extensao': 'djvu', 'grupo': 'documento'}
    pos, alcance = off + 16, min(off + tam, off + limite)
    primeiro = True
    while pos < alcance:
        c = j.ler(pos, 8)
        if len(c) < 8 or not re.fullmatch(rb'[A-Za-z0-9]{4}', c[:4]) or primeiro and c[:4] not in (b'INFO', b'DIRM', b'Djbz'):
            if primeiro:
                return None
            return res(max(16, pos - off), 'parcial', 40, **extra)
        primeiro = False
        n = u32(c, 4, False)
        if pos + 8 + n > off + tam:
            return res(max(16, pos - off), 'parcial', 40, **extra)
        pos += 8 + n + (n & 1)
    if off + tam > off + limite:
        return res(limite, 'parcial', 50, **extra)
    return res(tam, 'bom', 100, **extra)


# --- SKP (SketchUp) ----------------------------------------------------------------------------------------------------
_SKP_MARCA = b'\xff\xfe\xff\x0e' + 'SketchUp Model'.encode('utf-16-le')


@validador('skp')
def skp(j, off, limite, a):
    """SketchUp: cabeçalho \\xff\\xfe\\xff\\x0e + "SketchUp Model" em UTF-16. O formato não declara o tamanho: o arquivo vai até
    os zeros (4096 seguidos) e o achado é sempre parcial."""
    c = j.ler(off, len(_SKP_MARCA) + 6)
    n = len(_SKP_MARCA)
    if c[:n] != _SKP_MARCA or c[n:n + 3] != b'\xff\xfe\xff' or c[n + 4:n + 6] != b'{\0':
        return None
    util = _ate_zeros(j, off, off + limite) - off
    if util < 1024:
        return None
    return res(util, 'parcial', 30, tipo='SKP', extensao='skp', grupo='documento')
