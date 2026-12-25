# -*- coding: utf-8 -*-
"""Validadores de arquivo compactado: ZIP e derivados, RAR, 7z, GZ, TAR, BZ2, XZ e CAB."""
import bz2
import lzma
import zlib

from ._base import (res, u16, u32, u64, _data)
from ._ganchos import ZIP_SUBTIPOS, zip_subtipo
from ._registro import validador


# --- ZIP e derivados (DOCX, XLSX, PPTX, ODT, ODS, ODP, EPUB, JAR, APK) -------------------------------------------------
_PK_LOCAL, _PK_CENTRAL, _PK_FIM = b'PK\x03\x04', b'PK\x01\x02', b'PK\x05\x06'
_METODOS_ZIP = frozenset([0, 8, 9, 12, 14, 93, 95, 98])
_MIMES = {b'application/vnd.oasis.opendocument.text': ('ODT', 'documento'),
          b'application/vnd.oasis.opendocument.spreadsheet': ('ODS', 'documento'),
          b'application/vnd.oasis.opendocument.presentation': ('ODP', 'documento'),
          b'application/vnd.oasis.opendocument.graphics': ('ODG', 'documento'),
          b'application/vnd.oasis.opendocument.base': ('ODB', 'documento'),
          b'application/vnd.oasis.opendocument.database': ('ODB', 'documento'),
          b'application/vnd.adobe.indesign-idml-package': ('IDML', 'documento'),
          b'application/epub+zip': ('EPUB', 'documento')}


def _data_dos(d, t):
    return _data(1980 + (d >> 9), (d >> 5) & 15, d & 31, t >> 11, (t >> 5) & 63, (t & 31) * 2)


def _zip_caminhar(j, off, fim):
    """Anda pelos cabeçalhos locais enquanto o tamanho de cada entrada é conhecido. Devolve (pos, nomes, motivo): `pos` é
    o fim da última entrada inteira; motivo = 'fim' (o que vem depois não é cabeçalho local), 'desc' (entrada com
    descritor de dados ou zip64: tamanho desconhecido) ou 'cortado' (a próxima entrada não cabe)."""
    pos, nomes = off, []
    while pos + 30 <= fim:
        h = j.ler(pos, 30)
        if len(h) < 30 or h[:4] != _PK_LOCAL:
            return pos, nomes, 'fim'
        flags, tc = u16(h, 6), u32(h, 18)
        nlen, xlen = u16(h, 26), u16(h, 28)
        if flags & 8:
            return pos, nomes, 'desc'
        if tc == 0xFFFFFFFF or u32(h, 22) == 0xFFFFFFFF:      # ZIP64: o tamanho de verdade está no campo extra 0x0001
            z64 = _zip64_extra(j.ler(pos + 30 + nlen, xlen), u32(h, 22), tc)
            if z64 is None:
                return pos, nomes, 'fim'
            tc = z64[1]
        novo = pos + 30 + nlen + xlen + tc
        if novo > fim:
            return pos, nomes, 'cortado'
        nomes.append(j.ler(pos + 30, nlen))
        pos = novo
    return pos, nomes, 'cortado' if pos < fim else 'fim'


def _zip64_extra(extra, usize, csize, lo=0):
    """(usize, csize, lo) com os campos 0xFFFFFFFF trocados pelos de 64 bits do campo extra 0x0001 (na ordem usize,
    csize, lo). None se o campo falta ou está curto."""
    falta = [i for i, v in enumerate((usize, csize, lo)) if v == 0xFFFFFFFF]
    vals = [usize, csize, lo]
    p = 0
    while p + 4 <= len(extra):
        ident, n = u16(extra, p), u16(extra, p + 2)
        if ident == 1:
            if n < 8 * len(falta) or p + 4 + 8 * len(falta) > len(extra):
                return None
            for k, i in enumerate(falta):
                vals[i] = u64(extra, p + 4 + 8 * k)
            return tuple(vals)
        p += 4 + n
    return None if falta else tuple(vals)


def _zip_fechar(j, off, ini_cd, fim):
    """Lê o diretório central a partir de ini_cd e confere o registro final. Devolve (fim_do_zip, nomes, data, entradas) ou None."""
    p = ini_cd
    nomes, data, n, entradas = [], None, 0, []
    while p + 46 <= fim:
        e = j.ler(p, 46)
        if len(e) < 46 or e[:4] != _PK_CENTRAL:
            break
        nlen, xlen, clen = u16(e, 28), u16(e, 30), u16(e, 32)
        nomes.append(j.ler(p + 46, nlen))
        if data is None:
            data = _data_dos(u16(e, 14), u16(e, 12))
        # o deslocamento do cabeçalho local tem de apontar para um cabeçalho local de verdade
        usize, csize, lo = u32(e, 24), u32(e, 20), u32(e, 42)
        if 0xFFFFFFFF in (usize, csize, lo):               # ZIP64: os valores de 64 bits vêm do campo extra
            z64 = _zip64_extra(j.ler(p + 46 + nlen, xlen), usize, csize, lo)
            if z64 is None:
                return None
            usize, csize, lo = z64
        if j.ler(off + lo, 4) != _PK_LOCAL:
            return None
        entradas.append((lo, u16(e, 8), u16(e, 10), u32(e, 16), csize, usize))
        p += 46 + nlen + xlen + clen
        n += 1
    if j.ler(p, 4) == b'PK\x05\x05':                      # assinatura digital: pula
        p += 6 + u16(j.ler(p + 4, 2), 0)
    f = j.ler(p, 22)
    if len(f) < 22 or f[:4] != _PK_FIM or p + 22 > fim:
        return None
    total, tam_cd, deslocamento, clen = u16(f, 10), u32(f, 12), u32(f, 16), u16(f, 20)
    if total != n or off + deslocamento != ini_cd or tam_cd != p - ini_cd or p + 22 + clen > fim:
        return None
    return p + 22 + clen, nomes, data, entradas


_ZIP_BLOCO = 1 << 20                    # a conferência dos dados lê em blocos de 1 MiB (nunca a entrada inteira)
_ZIP_CONFERIR_MAX = 256 << 20           # teto de bytes lidos (compactados) para conferir CRC; o que passa disso não é conferido
_ZIP_DESCOMP_BLOCO = 1 << 20            # o deflate sai em pedaços de 1 MiB (bomba de zeros: 300 KB viram 300 MiB), sem guardar
_ZIP_DESCOMP_MAX = 2 << 30              # teto de bytes DESCOMPACTADOS conferidos por ZIP; o que passa disso não é conferido


_METODO_NOME = {12: 'bzip2', 14: 'lzma', 9: 'deflate64', 93: 'zstd', 95: 'xz', 98: 'ppmd'}


def _zip_dados_ok(j, off, entradas):
    """Confere o CRC-32 de cada entrada (armazenada ou deflate) (dados que acabam em zeros antes do tamanho
    declarado não batem). Devolve (ok, nao_conferidas): `ok` False = achou dano; `nao_conferidas` é a lista dos motivos
    das entradas com dados que NÃO foram conferidas (cifrada, zip64, método que não lemos, ou passou do teto), vazia
    quando todas foram. Quem chama não pode tratar "não conferido" como "conferido"."""
    lido = lido_desc = 0
    puladas = []
    for k, (lo, flags, metodo, crc, csize, usize) in enumerate(entradas):
        if csize == 0 and usize == 0:
            continue                                   # pasta ou arquivo vazio: não há dados a conferir
        if flags & 1 or metodo not in (0, 8) or 0xFFFFFFFF in (lo, csize, usize):
            puladas.append('cifrada' if flags & 1 else 'zip64' if 0xFFFFFFFF in (lo, csize, usize)
                           else _METODO_NOME.get(metodo, 'método %d' % metodo))
            continue
        if lido + csize > _ZIP_CONFERIR_MAX or lido_desc + usize > _ZIP_DESCOMP_MAX:
            puladas += ['teto'] * sum(1 for e in entradas[k:] if not (e[4] == 0 and e[5] == 0))
            break
        h = j.ler(off + lo, 30)
        if len(h) < 30 or h[:4] != _PK_LOCAL:
            return False, puladas
        pos = off + lo + 30 + u16(h, 26) + u16(h, 28)
        fim_e = pos + csize
        d = zlib.decompressobj(-15) if metodo == 8 else None
        soma, total = 0, 0
        while pos < fim_e:
            c = j.ler(pos, min(_ZIP_BLOCO, fim_e - pos))
            if not c:
                return False, puladas
            pos += len(c)
            if d is None:
                soma = zlib.crc32(c, soma)
                total += len(c)
                continue
            while c:                                   # em pedaços, com o CRC corrido: nada fica guardado
                try:
                    saida = d.decompress(c, _ZIP_DESCOMP_BLOCO)
                except zlib.error:
                    return False, puladas
                soma = zlib.crc32(saida, soma)
                total += len(saida)
                if total > usize:                      # descomprime mais que o declarado: dano (ou bomba)
                    return False, puladas
                novo = d.unconsumed_tail
                if d.eof or len(novo) >= len(c) and not saida:
                    break
                c = novo
        if d is not None:
            if not d.eof:
                return False, puladas
        lido += csize
        lido_desc += usize
        if total != usize or soma != crc:
            return False, puladas
    return True, puladas


def _nota_nao_conferido(puladas):
    motivos = sorted(set(puladas))
    return 'dados de %d entradas não conferidos (%s)' % (len(puladas), ', '.join(motivos))


@zip_subtipo
def _zip_ooxml_especial(j, off, nomes):
    """Subtipos do pacote Open XML que o `[Content_Types].xml` e a pasta word/xl/ppt não separam: XLSB (livro binário),
    VSDX (Visio) e XPS/OXPS (documento de página fixa). Vão antes do teste de pasta, que chamaria XLSB de XLSX."""
    s = set(nomes)
    if '[Content_Types].xml' not in s:
        return None
    if 'xl/workbook.bin' in s:
        return 'XLSB', 'documento'
    if 'visio/document.xml' in s:
        return 'VSDX', 'documento'
    if any(n.endswith(('.fdseq', '.fpage')) for n in nomes):
        return 'XPS', 'documento'
    return None


@zip_subtipo
def _zip_iwork(j, off, nomes):
    """iWork atual (Pages, Numbers, Keynote): pacote com Index/Document.iwa. Pelos nomes das entradas, de memória e sem
    arquivo real: Index/CalculationEngine.iwa só existe no Numbers e Index/Slide*.iwa só no Keynote; o resto é Pages. O
    formato antigo (index.xml) não traz o aplicativo nos nomes e fica ZIP."""
    s = set(nomes)
    if 'Index/Document.iwa' not in s:
        return None
    if 'Index/CalculationEngine.iwa' in s:
        return 'NUMBERS', 'documento'
    if any(n.startswith('Index/Slide') and n.endswith('.iwa') for n in nomes):
        return 'KEY', 'documento'
    return 'PAGES', 'documento'


def _tipo_zip(j, off, nomes):
    nomes = [n.decode('utf-8', 'replace') for n in nomes]
    for subtipo in ZIP_SUBTIPOS:                            # ganchos: cada família de subtipo se registra em _ganchos
        achou = subtipo(j, off, nomes)
        if achou:
            return achou
    s = set(nomes)
    if '[Content_Types].xml' in s:
        for pref, t in (('word/', 'DOCX'), ('xl/', 'XLSX'), ('ppt/', 'PPTX')):
            if any(n.startswith(pref) for n in nomes):
                return t, 'documento'
    if 'mimetype' in s:
        h = j.ler(off, 30)
        if len(h) == 30 and h[:4] == _PK_LOCAL and u16(h, 8) == 0 and u32(h, 18) < 128:
            conteudo = j.ler(off + 30 + u16(h, 26) + u16(h, 28), u32(h, 18))
            if conteudo in _MIMES:
                return _MIMES[conteudo]
    if 'AndroidManifest.xml' in s:
        return 'APK', 'compactado'
    if 'META-INF/MANIFEST.MF' in s:
        return 'JAR', 'compactado'
    return 'ZIP', 'compactado'


@validador('zip')
def zip_(j, off, limite, a):
    h = j.ler(off, 30)
    if len(h) < 30 or h[:4] != _PK_LOCAL or u16(h, 4) > 100 or u16(h, 8) not in _METODOS_ZIP:
        return None
    nlen = u16(h, 26)
    nome = j.ler(off + 30, nlen)
    if nlen == 0 or len(nome) < nlen or any(b < 32 for b in nome):
        return None
    fim = off + limite
    pos, nomes, motivo = _zip_caminhar(j, off, fim)
    achou = None
    if motivo == 'fim' and j.ler(pos, 4) == _PK_CENTRAL:
        achou = _zip_fechar(j, off, pos, fim)
    elif motivo == 'desc':
        # entradas com descritor de dados: procura o registro final cujo diretório central termina exatamente nele
        # (isso descarta ZIP guardado dentro de outro e acasos)
        achou = _zip_procurar_fim(j, off, min(fim, off + (256 << 20)))
        if achou is None:
            return None
    if achou is not None:
        total, nomes_cd, data, entradas = achou
        tipo, grupo = _tipo_zip(j, off, nomes_cd)
        ok, puladas = _zip_dados_ok(j, off, entradas)
        if not ok:
            # a estrutura fecha, mas os dados de alguma entrada não batem com o CRC (resto zerado ou sobrescrito)
            return res(total - off, 'parcial', 45, tipo=tipo, extensao=tipo.lower(), grupo=grupo, data=data)
        if puladas:
            # estrutura fechada e o que deu para conferir bate, mas parte dos dados (bzip2, lzma, cifrada, teto...) não foi
            # conferida: continua `bom`, com pontuação menor e a nota dizendo o que ficou sem conferir
            return res(total - off, 'bom', 85, tipo=tipo, extensao=tipo.lower(), grupo=grupo, data=data,
                       nota=_nota_nao_conferido(puladas))
        return res(total - off, 'bom', 100, tipo=tipo, extensao=tipo.lower(), grupo=grupo, data=data)
    if not nomes:
        return None
    # cortado, ou sem o diretório central: ficam as entradas inteiras
    tipo, grupo = _tipo_zip(j, off, nomes)
    return res(pos - off, 'parcial', 45, tipo=tipo, extensao=tipo.lower(), grupo=grupo)


def _zip_procurar_fim(j, off, fim):
    pos = off
    while pos < fim:
        n = min(1 << 20, fim - pos)
        c = j.ler(pos, n)
        if not c:
            return None
        i = c.find(_PK_FIM)
        while i >= 0:
            if i + 22 <= len(c):
                tam_cd, deslocamento = u32(c, i + 12), u32(c, i + 16)
                p = pos + i
                if p - off == deslocamento + tam_cd:
                    r = _zip_fechar(j, off, off + deslocamento, fim)
                    if r is not None:
                        return r
            i = c.find(_PK_FIM, i + 1)
        if len(c) < n:
            return None
        pos += max(1, len(c) - 21)
    return None


# --- RAR ---------------------------------------------------------------------------------------------------------------
def _vint(b, o=0):
    """(valor, bytes usados) de um inteiro de tamanho variável do RAR5; None se inválido."""
    v, s = 0, 0
    for k in range(10):
        if o + k >= len(b):
            return None
        x = b[o + k]
        v |= (x & 0x7F) << s
        s += 7
        if not x & 0x80:
            return v, k + 1
    return None


@validador('rar')
def rar(j, off, limite, a):
    h = j.ler(off, 8)
    fim = off + limite
    if h[:7] == b'Rar!\x1a\x07\x00':
        pos, blocos, completo = off + 7, 0, False
        while pos + 7 <= fim:
            b = j.ler(pos, 11)
            if len(b) < 7:
                break
            tp, flags, tam = b[2], u16(b, 3), u16(b, 5)
            if not 0x72 <= tp <= 0x7B or tam < 7:
                break
            if blocos == 0:
                if tp != 0x73 or zlib.crc32(j.ler(pos + 2, tam - 2)) & 0xFFFF != u16(b, 0):
                    return None
            add = u32(b, 7) if flags & 0x8000 and len(b) >= 11 else 0
            if pos + tam + add > fim:
                break
            pos += tam + add
            blocos += 1
            if tp == 0x7B:
                completo = True
                break
        if blocos < 2:
            return None
        return res(pos - off, 'bom' if completo else 'parcial', 100 if completo else 60, tipo='RAR', extensao='rar')
    if h[:8] == b'Rar!\x1a\x07\x01\x00':
        pos, blocos, completo = off + 8, 0, False
        while pos + 8 <= fim:
            b = j.ler(pos, 64)
            if len(b) < 8:
                break
            t = _vint(b, 4)
            if t is None:
                break
            tam, ul = t
            total_cab = 4 + ul + tam
            if tam < 2 or total_cab > (1 << 20) or pos + total_cab > fim:
                break
            cab = j.ler(pos, total_cab)
            if len(cab) < total_cab or zlib.crc32(cab[4:]) & 0xFFFFFFFF != u32(cab, 0):
                break
            q = 4 + ul
            tp = _vint(cab, q)
            if tp is None:
                break
            tipo, q = tp[0], q + tp[1]
            fl = _vint(cab, q)
            if fl is None:
                break
            flags, q = fl[0], q + fl[1]
            if flags & 1:
                ex = _vint(cab, q)
                if ex is None:
                    break
                q += ex[1]
            dados = 0
            if flags & 2:
                dd = _vint(cab, q)
                if dd is None:
                    break
                dados = dd[0]
            if blocos == 0 and tipo != 1:
                return None
            if pos + total_cab + dados > fim:
                break
            pos += total_cab + dados
            blocos += 1
            if tipo == 5:
                completo = True
                break
        if blocos < 2:
            return None
        return res(pos - off, 'bom' if completo else 'parcial', 100 if completo else 60, tipo='RAR', extensao='rar')
    return None


# --- 7z ---------------------------------------------------------------------------------------------------------------
@validador('7z')
def sete_z(j, off, limite, a):
    h = j.ler(off, 32)
    if len(h) < 32 or h[:6] != b'7z\xbc\xaf\x27\x1c' or h[6] != 0:
        return None
    if zlib.crc32(h[12:32]) & 0xFFFFFFFF != u32(h, 8):
        return None
    noff, ntam = u64(h, 12), u64(h, 20)
    total = 32 + noff + ntam
    if total > a['tamanho_max']:
        return None
    if total > limite:
        return res(limite, 'parcial', 50)
    if ntam:
        prox = j.ler(off + 32 + noff, ntam) if ntam <= (64 << 20) else b''
        if len(prox) < ntam:
            return res(32, 'parcial', 20)
        if zlib.crc32(prox) & 0xFFFFFFFF != u32(h, 28):
            return res(total, 'ruim', 20)
    return res(total, 'bom', 100)


# --- GZ (gzip) ----------------------------------------------------------------------------------------------------------
_GZ_MAGIA = b'\x1f\x8b\x08'
_GZ_CAB_MAX = 80000                  # FEXTRA (até 64 KiB) + FNAME + FCOMMENT cabem aqui


def _gz_membro(j, pos, fim):
    """Um membro gzip a partir de pos. (estado, fim_do_membro, bytes_descompactados): 'ok', 'crc' (rodapé não bate),
    'cortado' (os dados acabaram), 'teto' (passou do teto descompactado) ou 'invalido' (cabeçalho ou deflate ruim)."""
    cab = j.ler(pos, min(_GZ_CAB_MAX, fim - pos))
    if len(cab) < 10 or cab[:3] != _GZ_MAGIA or cab[3] & 0xE0 or cab[8] not in (0, 2, 4) or not (cab[9] <= 13 or cab[9] == 255):
        return 'invalido', pos, 0
    flg, p = cab[3], 10
    if flg & 4:                                        # FEXTRA
        if len(cab) < p + 2:
            return 'cortado', pos + len(cab), 0
        p += 2 + u16(cab, p)
    for bit in (8, 16):                                # FNAME, FCOMMENT: texto terminado em zero
        if flg & bit:
            z = cab.find(b'\x00', p, p + 4096)
            if z < 0:
                return ('cortado' if len(cab) < p + 4096 and len(cab) < fim - pos else 'invalido'), pos + len(cab), 0
            p = z + 1
    if flg & 2:                                        # FHCRC: 16 bits baixos do CRC-32 do cabeçalho
        if len(cab) < p + 2:
            return 'cortado', pos + len(cab), 0
        if zlib.crc32(cab[:p]) & 0xFFFF != u16(cab, p):
            return 'invalido', pos, 0
        p += 2
    if len(cab) < p:
        return 'cortado', pos + len(cab), 0
    d = zlib.decompressobj(-15)
    q, crc, total = pos + p, 0, 0
    while True:
        c = j.ler(q, min(_ZIP_BLOCO, fim - q))
        if not c:
            return 'cortado', q, total
        buf = c
        while buf:                                     # em pedaços de 1 MiB, com o CRC corrido (bomba de zeros)
            try:
                saida = d.decompress(buf, _ZIP_DESCOMP_BLOCO)
            except zlib.error:
                return 'invalido', q, total
            crc = zlib.crc32(saida, crc)
            total += len(saida)
            if total > _ZIP_DESCOMP_MAX:
                return 'teto', q + len(c), total
            if d.eof:
                fim_def = q + len(c) - len(d.unused_data)
                rod = j.ler(fim_def, min(8, fim - fim_def))
                if len(rod) < 8:
                    return 'cortado', fim_def + len(rod), total
                bom = u32(rod, 0) == crc and u32(rod, 4) == total & 0xFFFFFFFF
                return ('ok' if bom else 'crc'), fim_def + 8, total
            novo = d.unconsumed_tail
            if len(novo) >= len(buf) and not saida:
                return 'invalido', q, total
            buf = novo
        q += len(c)


@validador('gz')
def gz(j, off, limite, a):
    """O fim não está no cabeçalho: descomprime o deflate em streaming até o rodapé (CRC-32 e ISIZE). Membros
    concatenados seguem enquanto vier outro 1F 8B 08 colado; o fim é o do último membro. Dado que acaba no meio do
    membro, rodapé que não bate ou passar do teto descompactado (o do ZIP) saem `parcial`."""
    fim = off + limite
    pos, membros, estado = off, 0, 'bom'
    while pos < fim:
        if membros and j.ler(pos, 3) != _GZ_MAGIA:
            break
        r, novo, total = _gz_membro(j, pos, fim)
        if r == 'invalido':
            if not membros:
                return None
            break
        if r != 'ok':
            if r == 'cortado' and not membros and total == 0:      # só o cabeçalho: pouco para dizer que é gzip
                return None
            pos, estado = novo, 'parcial'
            break
        pos, membros = novo, membros + 1
    if pos == off:
        return None
    return res(pos - off, estado, 100 if estado == 'bom' else 45, tipo='GZ', extensao='gz', grupo='compactado')


# --- TAR (ustar e GNU) ---------------------------------------------------------------------------------------------------
_TAR_MAGIAS = (b'ustar\x00', b'ustar ')                     # POSIX ("ustar\0" + "00") e GNU ("ustar " + " \0"), no byte 257
_TAR_TIPOS = frozenset(b'01234567gxXLKDMNSV\x00')           # tipo do registro: arquivo, links, dispositivos, pasta, pax, GNU...
_TAR_MAX_ENTRADAS = 5_000_000


def _tar_numero(campo):
    """Número de um campo do cabeçalho: octal em ASCII, ou base 256 (GNU, bit alto ligado). None se não for número."""
    if campo[0] & 0x80:
        return int.from_bytes(bytes([campo[0] & 0x7F]) + campo[1:], 'big')
    s = campo.split(b'\x00')[0].strip(b' ')
    if not s or s.strip(b'01234567'):
        return None
    return int(s, 8)


def _tar_dados(b):
    """Cabeçalho de 512 bytes -> tamanho dos dados que vêm depois, ou None se não for um cabeçalho de verdade (magia,
    checksum, nome e tamanho conferidos)."""
    if b[257:263] not in _TAR_MAGIAS or b[156] not in _TAR_TIPOS:
        return None
    nome = b[:100].split(b'\x00')[0]
    if not nome or any(c < 32 for c in nome):
        return None
    soma = sum(b) - sum(b[148:156]) + 8 * 32                # o checksum é a soma dos bytes com o próprio campo em espaços
    soma_com_sinal = soma - 256 * sum(1 for c in b[:148] + b[156:] if c > 127)
    if _tar_numero(b[148:156]) not in (soma, soma_com_sinal):
        return None
    tam = _tar_numero(b[124:136])
    if tam is None:
        return None
    return 0 if b[156] in b'123456' else tam                # link, dispositivo e pasta não têm dados


@validador('tar')
def tar(j, off, limite, a):
    """Anda de cabeçalho em cabeçalho (cada um com checksum) até os 2 blocos de 512 zeros do fim (bom). Sem eles
    (cortado, sobrescrito, bloco solto de zeros): parcial até a última entrada inteira. Precisa de pelo menos uma."""
    pos, entradas = 0, 0
    while entradas < _TAR_MAX_ENTRADAS and pos + 512 <= limite:
        b = j.ler(off + pos, 512)
        if len(b) < 512:
            break
        if not any(b):
            seguinte = j.ler(off + pos + 512, 512)
            if entradas and len(seguinte) == 512 and not any(seguinte):
                return res(pos + 1024, 'bom', 100, tipo='TAR', extensao='tar', grupo='compactado')
            break
        dados = _tar_dados(b)
        if dados is None:
            break
        novo = pos + 512 + (dados + 511) // 512 * 512
        if novo > limite:
            break
        pos, entradas = novo, entradas + 1
    if entradas == 0:
        return None
    return res(pos, 'parcial', 45, tipo='TAR', extensao='tar', grupo='compactado')


# --- BZ2 (bzip2) --------------------------------------------------------------------------------------------------------
_STREAM_ENTRADA = 1 << 16                                   # entrada alimentada aos descompactadores em pedaços de 64 KiB
_BZ2_BLOCO0 =b'\x31\x41\x59\x26\x53\x59'                   # magia do primeiro bloco (pi), logo depois de "BZh1" a "BZh9"


def _bz2_membro(j, pos, fim, teto):
    """Um fluxo bzip2 a partir de pos, descompactado em streaming (o bzip2 confere o CRC de cada bloco e o total).
    `teto` é o que resta do limite de saída (o do conjunto de fluxos colados).
    (estado, fim_do_fluxo, bytes_descompactados): 'ok', 'cortado' (os dados acabaram), 'teto' (passou do teto descompactado
    do ZIP) ou 'invalido' (cabeçalho ou dados ruins; o fim é o começo do pedaço de 64 KiB onde falhou)."""
    cab = j.ler(pos, 10)
    if len(cab) < 10 or cab[:3] != b'BZh' or not 0x31 <= cab[3] <= 0x39 or cab[4:10] != _BZ2_BLOCO0:
        return 'invalido', pos, 0
    d = bz2.BZ2Decompressor()
    q, total = pos, 0
    while q < fim:
        c = j.ler(q, min(_STREAM_ENTRADA, fim - q))
        if not c:
            break
        buf = c
        while True:
            try:
                saida = d.decompress(buf, _ZIP_DESCOMP_BLOCO)
            except (OSError, ValueError, EOFError):
                return 'invalido', q, total
            total += len(saida)
            if total > teto:
                return 'teto', q + len(c), total
            if d.eof:
                return 'ok', q + len(c) - len(d.unused_data), total
            if d.needs_input:
                break
            buf = b''
        q += len(c)
    return 'cortado', q, total


def _fluxos(membro, magia, j, off, limite):
    """Fluxos colados um no outro (pbzip2, xz concatenado): bom enquanto todos fecham; o primeiro que não fecha dá
    parcial até onde os dados foram lidos. Devolve (tamanho, estado) ou None se nem o primeiro é um arquivo."""
    fim, pos, fluxos, estado, saida = off + limite, off, 0, 'bom', 0
    while pos < fim:
        if fluxos and j.ler(pos, len(magia)) != magia:
            break
        r, novo, total = membro(j, pos, fim, _ZIP_DESCOMP_MAX - saida)     # o teto vale para a soma dos fluxos
        saida += total
        if r == 'invalido' and (fluxos or total):
            if fluxos == 0:
                pos, estado = novo, 'parcial'
            break
        if r == 'invalido' or (r == 'cortado' and not fluxos and total == 0):
            return None                                     # só o cabeçalho, ou dados que não são do formato
        if r != 'ok':
            pos, estado = novo, 'parcial'
            break
        pos, fluxos = novo, fluxos + 1
    return (pos - off, estado) if pos > off else None


@validador('bz2')
def bz2_(j, off, limite, a):
    r = _fluxos(_bz2_membro, b'BZh', j, off, limite)
    if r is None:
        return None
    return res(r[0], r[1], 100 if r[1] == 'bom' else 45, tipo='BZ2', extensao='bz2', grupo='compactado')


# --- XZ ----------------------------------------------------------------------------------------------------------------------
_XZ_MAGIA = b'\xfd7zXZ\x00'
_XZ_MEMORIA = 1 << 28                                       # teto de memória do descompactador (o dicionário vem do arquivo)


def _xz_membro(j, pos, fim, teto):
    """Um fluxo xz a partir de pos, em streaming. O liblzma confere o cabeçalho de blocos, o CRC/SHA de cada bloco, o
    índice e o rodapé (com o "YZ"). Mesmos retornos do `_bz2_membro`."""
    cab = j.ler(pos, 12)
    if len(cab) < 12 or cab[:6] != _XZ_MAGIA or cab[6] or cab[7] & 0xF0 or zlib.crc32(cab[6:8]) != u32(cab, 8):
        return 'invalido', pos, 0
    d = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=_XZ_MEMORIA)
    q, total = pos, 0
    while q < fim:
        c = j.ler(q, min(_STREAM_ENTRADA, fim - q))
        if not c:
            break
        buf = c
        while True:
            try:
                saida = d.decompress(buf, _ZIP_DESCOMP_BLOCO)
            except (lzma.LZMAError, ValueError, EOFError):
                return 'invalido', q, total
            total += len(saida)
            if total > teto:
                return 'teto', q + len(c), total
            if d.eof:
                return 'ok', q + len(c) - len(d.unused_data), total
            if d.needs_input:
                break
            buf = b''
        q += len(c)
    return 'cortado', q, total


@validador('xz')
def xz(j, off, limite, a):
    """Cabeçalho (magia e CRC dos flags) conferido; o fim é o do rodapé "YZ" depois do índice, que o liblzma verifica ao
    descompactar em streaming com teto de saída e de memória. Fluxos colados valem como um; cortado ou ruim: parcial."""
    r = _fluxos(_xz_membro, _XZ_MAGIA, j, off, limite)
    if r is None:
        return None
    return res(r[0], r[1], 100 if r[1] == 'bom' else 45, tipo='XZ', extensao='xz', grupo='compactado')


# --- CAB (Microsoft Cabinet) ------------------------------------------------------------------------------------------------
@validador('cab')
def cab(j, off, limite, a):
    """O CFHEADER traz o tamanho do cabinet (cbCabinet). Fora o cabeçalho (campos reservados em zero, versão 1.3, flags),
    confere o CFFOLDER, a lista de CFFILE (nomes, pasta e limites) e o primeiro CFDATA. Sem como conferir os dados
    (comprimidos): bom com pontuação 90; a mídia curta demais para o tamanho declarado: parcial."""
    h = j.ler(off, 36)
    if len(h) < 36 or h[:4] != b'MSCF' or u32(h, 4) or u32(h, 12) or u32(h, 20) or h[24] != 3 or h[25] != 1:
        return None
    tam, coff, nfold, nfiles, flags = u32(h, 8), u32(h, 16), u16(h, 26), u16(h, 28), u16(h, 30)
    if flags & ~7 or not nfold or not nfiles or not 44 <= coff < tam or tam > a['tamanho_max']:
        return None
    pos, cb_pasta = 36, 0
    if flags & 4:                                           # área reservada: tamanho do cabeçalho, de cada pasta e de cada dado
        r = j.ler(off + 36, 4)
        if len(r) < 4:
            return None
        pos, cb_pasta = 40 + u16(r, 0), r[2]
    for bit in (1, 2):                                      # cabinet anterior / seguinte: dois textos terminados em zero cada
        if flags & bit:
            for _ in range(2):
                t = j.ler(off + pos, 256)
                z = t.find(b'\x00')
                if z < 1 and not (z == 0 and _ == 1):       # o nome do cabinet não pode ser vazio (o do disco pode)
                    return None
                pos += z + 1
    if pos + nfold * (8 + cb_pasta) > coff:
        return None
    f = j.ler(off + pos, 8)
    if len(f) < 8 or not coff < u32(f, 0) < tam or u16(f, 6) & 0xF > 3:
        return None                                         # dados antes da lista de arquivos, fora do cabinet ou compressão inválida
    p = coff
    for _ in range(min(nfiles, 2000)):
        e = j.ler(off + p, 16 + 256)
        z = e.find(b'\x00', 16)
        if len(e) < 18 or z < 17 or any(c < 32 for c in e[16:z]) or not (u16(e, 8) < nfold or u16(e, 8) >= 0xFFFD):
            return None
        p += z + 1
        if p >= tam:
            return None
    d = j.ler(off + u32(f, 0), 8)
    if len(d) == 8 and (u16(d, 4) > 38912 or u16(d, 6) > 32768):
        return None                                         # bloco de dados maior que o permitido
    if tam > limite:
        return res(limite, 'parcial', 50, tipo='CAB', extensao='cab', grupo='compactado')
    return res(tam, 'bom', 90, tipo='CAB', extensao='cab', grupo='compactado')
