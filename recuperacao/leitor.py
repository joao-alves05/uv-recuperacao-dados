# -*- coding: utf-8 -*-
"""Leitor de origem só leitura: arquivo comum, disco bruto ou volume, pela mesma interface.

    with abrir(caminho) as l:
        l.tamanho, l.setor, l.ler(offset, n)

Este módulo nunca pede acesso de escrita: no Windows o acesso é só GENERIC_READ (compartilhando leitura e escrita
com o resto do sistema); no Linux e para arquivos, só os.O_RDONLY. Em disco, a leitura é alinhada ao setor (o
leitor alarga o pedido ao setor e devolve só o que foi pedido).
"""
import errno
import os
import re
import stat

GENERIC_READ = 0x80000000
FILE_SHARE_READ = 0x1
FILE_SHARE_WRITE = 0x2
OPEN_EXISTING = 3
ERRO_ARQUIVO_NAO_ENCONTRADO = 2
ERRO_CAMINHO_NAO_ENCONTRADO = 3
ERRO_ACESSO_NEGADO = 5
IOCTL_DISK_GET_LENGTH_INFO = 0x0007405C
IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS = 0x00560000
IOCTL_STORAGE_QUERY_PROPERTY = 0x002D1400
IOCTL_DISK_GET_DRIVE_GEOMETRY = 0x00070000
IOCTL_DISK_GET_DRIVE_GEOMETRY_EX = 0x000700A0
BLKSSZGET = 0x1268
BLKGETSIZE64 = 0x80081272
CDROMREADTOCHDR = 0x5305
CDROMREADTOCENTRY = 0x5306
CDROM_LBA = 0x01
IOCTL_CDROM_READ_TOC_EX = 0x00024054
DRIVE_CDROM = 5

MAX_LEITURA = 1 << 30           # teto de bytes por chamada ao sistema (o Leitor repete até completar o pedido)
MSG_ADMIN = 'Para ler o disco inteiro, abra o programa como administrador'
SETOR_ARQUIVO = 512
SETOR_OPTICO = 2048
_DISCO_WINDOWS = re.compile(r'\\\\\.\\(?:PhysicalDrive\d+|[A-Za-z]:)', re.I)
_OPTICO_WINDOWS = re.compile(r'\\\\\.\\CdRom\d+', re.I)
_LETRA_WINDOWS = re.compile(r'\\\\\.\\([A-Za-z]):', re.I)
_DISPOSITIVO_LINUX = re.compile(r'/dev/[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*')
_OPTICO_LINUX = re.compile(r'/dev/(?:sr|scd)\d+')
O_BINARY = getattr(os, 'O_BINARY', 0)


class ErroLeitor(OSError):
    """Falha ao abrir a origem; a mensagem já vem em português para o painel."""


class ErroPermissao(ErroLeitor):
    pass


MSG_SUMIU = 'O cartão foi desconectado. Conecte de novo e clique em Retomar.'
# Códigos de "o dispositivo não está mais aí". Setor ruim NÃO entra aqui (EIO no Linux; 23 e 1117 no Windows são o
# defeito normal de um disco danificado): esses só viram "sumiu" pela regra das falhas seguidas + sonda (ver Vigia).
SUMICO_WINDOWS = frozenset([21, 55, 483, 1112, 1167, 1617])    # não pronto, dispositivo inexistente, removido, sem mídia, não conectado
SUMICO_POSIX = frozenset(getattr(errno, n) for n in ('ENODEV', 'ENXIO', 'ESHUTDOWN', 'ENOMEDIUM') if hasattr(errno, n))
SEGUIDAS_PARA_SONDAR = 4


class DispositivoSumiu(OSError):
    """O dispositivo parou de responder no meio da leitura (cartão, pendrive ou disco desconectado). Quem lê deve
    parar, deixar o que não foi lido como pendente e avisar o usuário; a mensagem já vem em português."""

    def __init__(self, mensagem=MSG_SUMIU):
        super().__init__(mensagem)
        self.mensagem = mensagem


def erro_de_dispositivo_ausente(e):
    """True se o código do erro diz que o dispositivo sumiu (e não que um setor está ruim)."""
    winerror = getattr(e, 'winerror', None)
    if winerror:
        return winerror in SUMICO_WINDOWS
    return getattr(e, 'errno', None) in SUMICO_POSIX


class Vigia:
    """Distingue "setor ruim" de "dispositivo sumiu" numa leitura aberta.

    Cada falha chama `falha(e)`; cada leitura boa, `acerto(pos, n)`. Há suspeita de sumiço quando o erro tem código de
    dispositivo ausente OU quando `seguidas` falhas se acumulam sem nenhuma leitura boa no meio. A suspeita só vira
    DispositivoSumiu se a sonda falhar: reabrir o dispositivo (só leitura) e reler um setor que já tinha lido bem. Disco
    com setores ruins mas ainda conectado passa na sonda, e o contador recomeça."""

    def __init__(self, aberto, seguidas=SEGUIDAS_PARA_SONDAR):
        self.aberto, self.seguidas = aberto, seguidas
        self.falhas = 0
        self.ok = None                                        # (posição, bytes) da última leitura boa
        self.ponto = (0, 1)                                   # (posição, bytes) da última leitura que falhou

    def acerto(self, pos, n):
        self.falhas = 0
        self.ok = (pos, max(1, min(n, getattr(self.aberto, 'setor', SETOR_ARQUIVO))))

    def falha(self, e, pos=0, n=None):
        self.falhas += 1
        self.ponto = (pos, max(1, min(n or SETOR_ARQUIVO, getattr(self.aberto, 'setor', SETOR_ARQUIVO))))
        if erro_de_dispositivo_ausente(e) or self.falhas % self.seguidas == 0:
            if self.sonda_falha():
                raise DispositivoSumiu() from None
            self.falhas = 0

    def sonda_falha(self):
        caminho = getattr(self.aberto, 'caminho', None)
        try:
            novo = abrir(caminho) if caminho else None        # reabrir é a prova mais forte de que o dispositivo está aí
            try:
                if self.ok:
                    (novo or self.aberto).ler(*self.ok)
                else:                                         # nunca leu nada bem: o leitor de um slot sem mídia abre, então
                    try:                                      # relê o ponto que falhou; só erro de ausente repetido é sumiço
                        (novo or self.aberto).ler(*self.ponto)
                    except OSError as e2:
                        if erro_de_dispositivo_ausente(e2):
                            return True
            finally:
                if novo is not None:
                    novo.fechar()
        except ErroPermissao:
            return False                                      # sem permissão para reabrir não prova que o disco sumiu
        except OSError:
            return True
        return False


def eh_dispositivo(caminho):
    """Caminho no formato de disco/volume (Windows \\\\.\\PhysicalDriveN ou \\\\.\\X:, Linux /dev/...). Não toca no disco."""
    if not isinstance(caminho, str) or any(p in ('.', '..') for p in caminho.split('/')):
        return False                                      # /dev/../etc/passwd não é dispositivo
    return bool(_DISCO_WINDOWS.fullmatch(caminho) or _OPTICO_WINDOWS.fullmatch(caminho)
                or _DISPOSITIVO_LINUX.fullmatch(caminho))


def eh_optico(caminho):
    return isinstance(caminho, str) and bool(_OPTICO_WINDOWS.fullmatch(caminho) or _OPTICO_LINUX.fullmatch(caminho))


def eh_administrador():
    try:
        if os.name == 'nt':
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        return os.geteuid() == 0
    except Exception:
        return False


class Leitor:
    """Base: valida o pedido, alinha ao setor quando preciso e corta no fim. Quem herda implementa `_bruto`."""
    alinhar = False

    def __init__(self, tamanho, setor):
        self.tamanho = tamanho
        self.setor = setor

    def _bruto(self, offset, n):
        raise NotImplementedError

    def ler(self, offset, n):
        if offset < 0 or n < 0:
            raise ValueError('offset e tamanho não podem ser negativos')
        n = min(n, max(0, self.tamanho - offset))
        if n == 0:
            return b''
        if not self.alinhar:
            return self._ler_completo(offset, n)
        s = self.setor
        ini = offset // s * s
        fim = -(-(offset + n) // s) * s
        bloco = self._ler_completo(ini, fim - ini, minimo=offset + n - ini)
        return bloco[offset - ini: offset - ini + n]

    def _ler_completo(self, offset, n, minimo=None):
        partes, lido = [], 0
        minimo = n if minimo is None else minimo
        while lido < n:
            b = self._bruto(offset + lido, n - lido)
            if not b:
                break
            partes.append(b)
            lido += len(b)
        if lido < minimo:
            raise OSError('leitura curta em %d (pedido %d, veio %d)' % (offset, n, lido))
        return b''.join(partes)

    def fechar(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.fechar()


def toc_linux(fd):
    """[(controle, setor inicial)] das faixas do CD/DVD pelo TOC (CDROMREADTOCHDR/CDROMREADTOCENTRY, só consulta).
    Os testes trocam por uma falsa; em quem não é óptico o ioctl falha com OSError."""
    import fcntl
    import struct
    primeira, ultima = struct.unpack('BB', fcntl.ioctl(fd, CDROMREADTOCHDR, bytes(2)))
    faixas = []
    for n in range(primeira, ultima + 1):
        e = fcntl.ioctl(fd, CDROMREADTOCENTRY, struct.pack('BBBxIBxxx', n, 0, CDROM_LBA, 0, 0))
        _, adr_ctrl, _, lba, _ = struct.unpack('BBBxIBxxx', e)
        faixas.append((adr_ctrl >> 4, lba))
    return faixas


class LeitorPosix(Leitor):
    def __init__(self, caminho, toc=None):
        if toc is not None or _OPTICO_LINUX.fullmatch(caminho):
            self._toc = toc or toc_linux
            self.sessoes = self._sessoes               # só unidade óptica (ou TOC injetado): em arquivo, o UDF segue sem sessões
        try:
            self.fd = os.open(caminho, os.O_RDONLY | O_BINARY)
        except PermissionError:
            raise ErroPermissao(MSG_ADMIN) from None
        except FileNotFoundError:
            raise ErroLeitor('Não encontrei a origem: %s' % caminho) from None
        except OSError as e:
            raise ErroLeitor('Não consegui abrir a origem para leitura: %s' % e.strerror) from None
        try:
            modo = os.fstat(self.fd).st_mode
            bloco = stat.S_ISBLK(modo)
            tamanho = os.lseek(self.fd, 0, os.SEEK_END) if (bloco or not stat.S_ISREG(modo)) else os.fstat(self.fd).st_size
            setor = SETOR_ARQUIVO
            if bloco:
                import fcntl
                import struct
                if tamanho <= 0:
                    tamanho = struct.unpack('Q', fcntl.ioctl(self.fd, BLKGETSIZE64, b'\0' * 8))[0]
                setor = struct.unpack('I', fcntl.ioctl(self.fd, BLKSSZGET, b'\0' * 4))[0] or SETOR_ARQUIVO
            self.alinhar = bloco
            super().__init__(tamanho, setor)
        except BaseException:
            os.close(self.fd)
            raise

    def _sessoes(self):
        """Setores iniciais das faixas de dados do TOC (uma por sessão, no caso comum); OSError se a unidade não responde."""
        return sorted({lba for ctrl, lba in self._toc(self.fd) if ctrl & 4})

    def _bruto(self, offset, n):
        os.lseek(self.fd, offset, os.SEEK_SET)
        return os.read(self.fd, n)

    def fechar(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def faixas_do_toc(dados):
    """[(controle, setor inicial)] de um CDROM_TOC (tamanho big-endian, faixa inicial e final, 8 bytes por faixa); a faixa 0xAA (fim) fica de fora."""
    import struct
    if len(dados) < 4:
        raise OSError('TOC vazio')
    tam = struct.unpack('>H', dados[:2])[0] + 2
    faixas = []
    for pos in range(4, min(tam, len(dados)) - 7, 8):
        _, adr_ctrl, numero, _, lba = struct.unpack('>BBBBI', dados[pos:pos + 8])
        if numero != 0xAA:
            faixas.append((adr_ctrl >> 4, lba))
    return faixas


class ApiWindows:
    """As únicas chamadas ao Windows: abrir só para leitura, medir, ler e fechar. Os testes trocam por uma falsa."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        self.k = k
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                  wintypes.DWORD, wintypes.HANDLE]
        k.CreateFileW.restype = wintypes.HANDLE
        k.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                      wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        k.DeviceIoControl.restype = wintypes.BOOL
        k.SetFilePointerEx.argtypes = [wintypes.HANDLE, ctypes.c_longlong, ctypes.POINTER(ctypes.c_longlong), wintypes.DWORD]
        k.SetFilePointerEx.restype = wintypes.BOOL
        k.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                               ctypes.c_void_p]
        k.ReadFile.restype = wintypes.BOOL
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        self.invalido = wintypes.HANDLE(-1).value

    def _erro(self):
        return OSError(None, 'erro do Windows', None, self.ct.get_last_error())

    def CreateFileW(self, caminho, acesso, compartilha, disposicao, flags):
        h = self.k.CreateFileW(caminho, acesso, compartilha, None, disposicao, flags, None)
        if h is None or h == self.invalido:
            raise self._erro()
        return h

    def _ioctl(self, h, codigo, saida):
        devolvidos = self.wt.DWORD(0)
        if not self.k.DeviceIoControl(h, codigo, None, 0, self.ct.byref(saida), self.ct.sizeof(saida),
                                      self.ct.byref(devolvidos), None):
            raise self._erro()

    def tamanho(self, h):
        saida = self.ct.c_longlong(0)
        self._ioctl(h, IOCTL_DISK_GET_LENGTH_INFO, saida)
        return saida.value

    def tamanho_por_geometria(self, h):
        """Tamanho pelo DiskSize da geometria: unidades ópticas nem sempre respondem ao IOCTL de tamanho."""
        return self._geometria_ex(h).DiskSize

    def _geometria_ex(self, h):
        ex = self._classes_geometria()[1]()
        self._ioctl(h, IOCTL_DISK_GET_DRIVE_GEOMETRY_EX, ex)
        return ex

    def _classes_geometria(self):
        class Geometria(self.ct.Structure):
            _fields_ = [('Cylinders', self.ct.c_longlong), ('MediaType', self.wt.DWORD), ('TracksPerCylinder', self.wt.DWORD),
                        ('SectorsPerTrack', self.wt.DWORD), ('BytesPerSector', self.wt.DWORD)]

        class GeometriaEx(self.ct.Structure):
            _fields_ = [('Geometry', Geometria), ('DiskSize', self.ct.c_longlong), ('Dados', self.ct.c_ubyte * 256)]
        return Geometria, GeometriaEx

    def setor(self, h):
        class Geometria(self.ct.Structure):
            _fields_ = [('Cylinders', self.ct.c_longlong), ('MediaType', self.wt.DWORD), ('TracksPerCylinder', self.wt.DWORD),
                        ('SectorsPerTrack', self.wt.DWORD), ('BytesPerSector', self.wt.DWORD)]

        class GeometriaEx(self.ct.Structure):
            _fields_ = [('Geometry', Geometria), ('DiskSize', self.ct.c_longlong), ('Dados', self.ct.c_ubyte * 256)]
        try:
            ex = GeometriaEx()
            self._ioctl(h, IOCTL_DISK_GET_DRIVE_GEOMETRY_EX, ex)
            return ex.Geometry.BytesPerSector
        except OSError:
            g = Geometria()
            self._ioctl(h, IOCTL_DISK_GET_DRIVE_GEOMETRY, g)
            return g.BytesPerSector

    def extensoes(self, h):
        """Números dos discos físicos onde o volume aberto em `h` tem dados (IOCTL só de consulta)."""
        import struct
        buf = (self.ct.c_ubyte * (8 + 24 * 32))()
        self._ioctl(h, IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS, buf)
        dados = bytes(buf)
        n = struct.unpack_from('<I', dados, 0)[0]
        return [struct.unpack_from('<I', dados, 8 + 24 * i)[0] for i in range(min(n, 32))]

    def seek_penalty(self, h):
        """True se o dispositivo tem penalidade de busca (HD), False se não (SSD): IOCTL_STORAGE_QUERY_PROPERTY, só consulta."""
        class Consulta(self.ct.Structure):
            _fields_ = [('PropertyId', self.wt.DWORD), ('QueryType', self.wt.DWORD), ('Extra', self.ct.c_ubyte * 1)]
        entrada = Consulta(7, 0)                            # StorageDeviceSeekPenaltyProperty, PropertyStandardQuery
        saida = (self.ct.c_ubyte * 16)()
        devolvidos = self.wt.DWORD(0)
        if not self.k.DeviceIoControl(h, IOCTL_STORAGE_QUERY_PROPERTY, self.ct.byref(entrada), self.ct.sizeof(entrada),
                                      self.ct.byref(saida), self.ct.sizeof(saida), self.ct.byref(devolvidos), None):
            raise self._erro()
        return bool(saida[8])                               # DEVICE_SEEK_PENALTY_DESCRIPTOR.IncursSeekPenalty

    def descritor(self, h):
        """(fabricante, modelo, número de série) do dispositivo: IOCTL_STORAGE_QUERY_PROPERTY (StorageDeviceProperty), só consulta."""
        import struct

        class Consulta(self.ct.Structure):
            _fields_ = [('PropertyId', self.wt.DWORD), ('QueryType', self.wt.DWORD), ('Extra', self.ct.c_ubyte * 1)]
        entrada = Consulta(0, 0)                            # StorageDeviceProperty, PropertyStandardQuery
        saida = (self.ct.c_ubyte * 1024)()
        devolvidos = self.wt.DWORD(0)
        if not self.k.DeviceIoControl(h, IOCTL_STORAGE_QUERY_PROPERTY, self.ct.byref(entrada), self.ct.sizeof(entrada),
                                      self.ct.byref(saida), self.ct.sizeof(saida), self.ct.byref(devolvidos), None):
            raise self._erro()
        dados = bytes(saida)[:devolvidos.value]

        def texto(pos):
            desloc = struct.unpack_from('<I', dados, pos)[0]      # 0 = o dispositivo não informa
            if not desloc or desloc >= len(dados):
                return ''
            return dados[desloc:].split(bytes(1), 1)[0].decode('ascii', 'replace').strip()
        return texto(12), texto(16), texto(24)                  # Vendor, Product, Serial (a revisão de firmware fica de fora)

    def tipo_unidade(self, letra):
        """GetDriveType da raiz da letra (DRIVE_CDROM = 5)."""
        self.k.GetDriveTypeW.argtypes = [self.wt.LPCWSTR]
        self.k.GetDriveTypeW.restype = self.wt.UINT
        return self.k.GetDriveTypeW(letra.upper() + ':' + chr(92))

    def toc(self, h):
        """[(controle, setor inicial)] das faixas do CD/DVD: IOCTL_CDROM_READ_TOC_EX, formato TOC, endereço em LBA (só consulta)."""
        entrada = (self.ct.c_ubyte * 4)()                   # Format = 0 (TOC), Msf = 0 (LBA), SessionTrack = 0
        saida = (self.ct.c_ubyte * (4 + 8 * 100))()
        devolvidos = self.wt.DWORD(0)
        if not self.k.DeviceIoControl(h, IOCTL_CDROM_READ_TOC_EX, self.ct.byref(entrada), self.ct.sizeof(entrada),
                                      self.ct.byref(saida), self.ct.sizeof(saida), self.ct.byref(devolvidos), None):
            raise self._erro()
        return faixas_do_toc(bytes(saida)[:devolvidos.value])

    def ler(self, h, offset, n):
        if not self.k.SetFilePointerEx(h, offset, None, 0):
            raise self._erro()
        n = min(n, MAX_LEITURA)                      # ReadFile conta bytes em 32 bits: pedido maior vira leituras seguidas
        buf = self.ct.create_string_buffer(n)
        lido = self.wt.DWORD(0)
        if not self.k.ReadFile(h, buf, n, self.ct.byref(lido), None):
            raise self._erro()
        return buf.raw[:lido.value]

    def fechar(self, h):
        self.k.CloseHandle(h)


class LeitorWindows(Leitor):
    alinhar = True

    def __init__(self, caminho, api=None, toc=None):
        self.api = api or ApiWindows()
        try:
            self.h = self.api.CreateFileW(caminho, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, OPEN_EXISTING, 0)
        except OSError as e:
            codigo = getattr(e, 'winerror', None) or e.errno
            if codigo == ERRO_ACESSO_NEGADO:
                raise ErroPermissao(MSG_ADMIN) from None
            if codigo in (ERRO_ARQUIVO_NAO_ENCONTRADO, ERRO_CAMINHO_NAO_ENCONTRADO):
                raise ErroLeitor('Não encontrei o disco %s. Ele foi removido?' % caminho) from None
            raise ErroLeitor('Não consegui abrir o disco para leitura (erro %s).' % codigo) from None
        try:
            optico = eh_optico(caminho)
            try:
                tamanho = self.api.tamanho(self.h)
            except OSError:
                if not optico:
                    raise
                tamanho = self.api.tamanho_por_geometria(self.h)       # CD/DVD: o IOCTL de tamanho costuma falhar
            try:
                setor = self.api.setor(self.h) or (SETOR_OPTICO if optico else SETOR_ARQUIVO)
            except OSError:
                setor = SETOR_OPTICO if optico else SETOR_ARQUIVO
            super().__init__(tamanho, setor)
            toc = toc or (getattr(self.api, 'toc', None) if self._eh_cdrom(caminho) else None)
            if toc:
                self._toc = toc
                self.sessoes = self._sessoes               # só unidade de CD/DVD (ou TOC injetado): em arquivo, o UDF segue sem sessões
        except BaseException as e:
            self.api.fechar(self.h)
            if isinstance(e, OSError):
                raise ErroLeitor('Não consegui medir o disco (erro %s).' % (getattr(e, 'winerror', None) or e.errno)) from None
            raise

    def _eh_cdrom(self, caminho):
        if _OPTICO_WINDOWS.fullmatch(caminho):
            return True
        letra = _LETRA_WINDOWS.fullmatch(caminho)
        try:
            return bool(letra) and self.api.tipo_unidade(letra.group(1)) == DRIVE_CDROM
        except (OSError, AttributeError):
            return False

    def _sessoes(self):
        """Setores iniciais das faixas de dados do TOC (uma por sessão, no caso comum); OSError se a unidade não responde.
        O formato TOC lista faixas, não sessões."""
        return sorted({lba for ctrl, lba in self._toc(self.h) if ctrl & 4})

    def _bruto(self, offset, n):
        return self.api.ler(self.h, offset, n)

    def fechar(self):
        if self.h is not None:
            self.api.fechar(self.h)
            self.h = None


def seek_penalty_do_disco(indice, api=None):
    """True se o disco físico N tem penalidade de busca (HD), False se não (SSD). Abre com acesso ZERO, só para perguntar."""
    api = api or ApiWindows()
    h = api.CreateFileW('\\\\.\\PhysicalDrive%d' % indice, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, OPEN_EXISTING, 0)
    try:
        return api.seek_penalty(h)
    finally:
        api.fechar(h)


def descritor_do_disco(indice, api=None):
    """(fabricante, modelo, série) do disco físico N. Abre com acesso ZERO, só para perguntar."""
    api = api or ApiWindows()
    h = api.CreateFileW('\\\\.\\PhysicalDrive%d' % indice, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, OPEN_EXISTING, 0)
    try:
        return api.descritor(h)
    finally:
        api.fechar(h)


def abrir(caminho, api=None, toc=None):
    """Abre a origem só para leitura. Caminho de disco do Windows usa a API do Windows; o resto, os.open."""
    if os.name == 'nt' and (api is not None or _DISCO_WINDOWS.fullmatch(caminho) or _OPTICO_WINDOWS.fullmatch(caminho)):
        aberto = LeitorWindows(caminho, api, toc)
    elif api is not None:
        aberto = LeitorWindows(caminho, api, toc)
    else:
        aberto = LeitorPosix(caminho, toc)
    aberto.caminho = caminho if api is None else None      # quem quiser reabrir a origem (outro descritor) usa este
    return aberto
