# -*- coding: utf-8 -*-
"""Um comando: sobe o serviço se não estiver no ar e abre o navegador já com o token.

    python iniciar.py

Se o serviço já responde em /api/saude, só abre o navegador. Se não, sobe destacado (sem janela no
Windows), espera a porta (até 10 s) e abre. Dois cliques seguidos não sobem duas cópias (trava O_EXCL).
"""
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.request
import webbrowser

PASTA = os.path.dirname(os.path.abspath(__file__))
if PASTA not in sys.path:
    sys.path.insert(0, PASTA)

from recuperacao import config  # noqa: E402

PRAZO_SUBIDA_S = 10.0
VALIDADE_TRAVA_S = 10.0
NO_WINDOW = 0x08000000
DETACHED = 0x00000008
NEW_GROUP = 0x00000200
BREAKAWAY = 0x01000000


def servico_no_ar(porta, timeout=1.0):
    """True só se quem responde na porta é o nosso serviço (ok + versao em /api/saude)."""
    try:
        with urllib.request.urlopen('http://%s:%d/api/saude' % (config.HOST, porta), timeout=timeout) as r:
            dados = json.loads(r.read(4096))
        return isinstance(dados, dict) and dados.get('ok') is True and 'versao' in dados
    except (OSError, ValueError):
        return False


def identidade_confere(porta, timeout=2.0):
    """Quem responde na porta sabe o token do arquivo? Manda um desafio aleatório e confere o HMAC.
    Só depois disso o token é usado para pedir o ticket (nunca vai para um programa desconhecido)."""
    desafio = secrets.token_hex(16)
    try:
        with urllib.request.urlopen('http://%s:%d/api/saude?desafio=%s' % (config.HOST, porta, desafio),
                                    timeout=timeout) as r:
            dados = json.loads(r.read(4096))
        prova = dados.get('prova') if isinstance(dados, dict) else None
    except (OSError, ValueError):
        return False
    esperado = hmac.new(config.obter_token().encode(), desafio.encode(), hashlib.sha256).hexdigest()
    return isinstance(prova, str) and hmac.compare_digest(prova, esperado)


def pedir_ticket(porta, timeout=5.0):
    """Ticket de uso único (60 s) para o ?t= da URL: o token do arquivo nunca aparece na URL."""
    req = urllib.request.Request('http://%s:%d/api/ticket' % (config.HOST, porta), data=b'{}', method='POST',
                                 headers={'X-RecDados-Token': config.obter_token(), 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(4096))['ticket']


def servico_admin(porta, timeout=2.0):
    """O serviço que está no ar roda como administrador? (/api/saude informa; não mostra nada do usuário.)"""
    try:
        with urllib.request.urlopen('http://%s:%d/api/saude' % (config.HOST, porta), timeout=timeout) as r:
            return json.loads(r.read(4096)).get('admin') is True
    except (OSError, ValueError, AttributeError):
        return False


def identidade_exe():
    """Caminho absoluto, tamanho e data do .exe em uso (igual à do serviço, em recuperacao/servico.py)."""
    caminho = os.path.abspath(sys.executable)
    info = os.stat(caminho)
    return {'caminho': caminho, 'tamanho': info.st_size, 'mtime_ns': info.st_mtime_ns}


def servico_desatualizado(porta, timeout=2.0):
    """Só no .exe: o serviço no ar roda de outro executável (outro arquivo, ou o mesmo caminho com tamanho ou data
    diferentes), ou é de uma versão que não informa isso. Em Python nada é comparado."""
    if not getattr(sys, 'frozen', False):
        return False
    try:
        with urllib.request.urlopen('http://%s:%d/api/saude' % (config.HOST, porta), timeout=timeout) as r:
            exe = json.loads(r.read(4096)).get('exe')
        meu = identidade_exe()
    except (OSError, ValueError, AttributeError):
        return False                                        # sem resposta ou sem como ler o próprio .exe: não mexe
    if not isinstance(exe, dict):
        return True
    return (os.path.normcase(str(exe.get('caminho'))), exe.get('tamanho'), exe.get('mtime_ns')) != \
           (os.path.normcase(meu['caminho']), meu['tamanho'], meu['mtime_ns'])


def desligar_servico(porta, espera=20.0):
    """Pede o encerramento limpo (jobs ficam pausados) e espera a porta liberar."""
    req = urllib.request.Request('http://%s:%d/api/desligar' % (config.HOST, porta), data=b'{}', method='POST',
                                 headers={'X-RecDados-Token': config.obter_token(), 'Content-Type': 'application/json'})
    try:
        urllib.request.urlopen(req, timeout=5).read()
    except OSError:
        return False
    fim = time.monotonic() + espera
    while time.monotonic() < fim:
        if not servico_no_ar(porta, 0.5):
            return True
        time.sleep(0.2)
    return False


def pegar_trava(caminho, agora=time.time):
    """Cria o arquivo com O_EXCL. Trava com mais de 10 s é de uma subida que morreu e é refeita."""
    for _ in range(2):
        try:
            fd = os.open(caminho, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            return True
        except FileExistsError:
            try:
                if agora() - os.path.getmtime(caminho) < VALIDADE_TRAVA_S:
                    return False
                os.remove(caminho)
            except OSError:
                return False
    return False


def comando_servico():
    """Como subir o serviço. No .exe (PyInstaller) não existe `python -m`: o próprio .exe sobe o
    serviço com --servico, e a pasta de trabalho é a do .exe (a pasta temporária de extração do
    iniciador some quando ele fecha)."""
    if getattr(sys, 'frozen', False):
        return [sys.executable, '--servico'], os.path.dirname(os.path.abspath(sys.executable))
    return [sys.executable, '-m', 'recuperacao.servico'], PASTA


def ambiente_servico():
    """No .exe de arquivo único, um filho que chama o próprio .exe reaproveita a pasta temporária do pai,
    e essa pasta é apagada quando o iniciador fecha: o serviço ficava sem o painel ("Painel em construção").
    PYINSTALLER_RESET_ENVIRONMENT=1 faz o serviço extrair a sua própria pasta."""
    if getattr(sys, 'frozen', False):
        return dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1')
    return None


def subir_servico():
    config.garantir_pastas()
    args, pasta = comando_servico()
    registro = open(os.path.join(config.pasta_logs(), 'servico.log'), 'ab')
    kw = dict(cwd=pasta, close_fds=True, stdin=subprocess.DEVNULL, stdout=registro, stderr=registro,
              env=ambiente_servico())
    try:
        if os.name == 'nt':
            base = DETACHED | NO_WINDOW | NEW_GROUP
            try:
                subprocess.Popen(args, creationflags=base | BREAKAWAY, **kw)
            except OSError:
                subprocess.Popen(args, creationflags=base, **kw)
        else:
            subprocess.Popen(args, start_new_session=True, **kw)
    finally:
        registro.close()


PRAZO_SUBIDA_EXE_S = 90.0


def prazo_subida():
    """No .exe o serviço extrai a própria pasta antes de subir (e o antivírus examina tudo na primeira vez):
    10 s não bastam num PC lento. Em Python continua 10 s."""
    return PRAZO_SUBIDA_EXE_S if getattr(sys, 'frozen', False) else PRAZO_SUBIDA_S


def esperar_servico(porta, prazo=None):
    if prazo is None:
        prazo = prazo_subida()
        if getattr(sys, 'frozen', False):
            print('Abrindo o programa... na primeira vez pode levar até um minuto.', flush=True)
    fim = time.monotonic() + prazo
    while time.monotonic() < fim:
        if servico_no_ar(porta, 0.5):
            return True
        time.sleep(0.2)
    return False


def principal(no_ar=servico_no_ar, subir=subir_servico, esperar=esperar_servico, abrir=webbrowser.open,
              trava=None, identidade=identidade_confere, ticket=pedir_ticket, exigir_admin=False,
              admin_no_ar=servico_admin, desligar=desligar_servico, desatualizado=servico_desatualizado):
    porta = config.porta()
    if no_ar(porta) and identidade(porta) and desatualizado(porta):
        # o serviço do .exe velho continua no ar depois que o navegador fecha: troca pelo deste .exe (jobs ficam pausados)
        print('Atualizando o programa: se havia uma recuperação em andamento, ela continua de onde parou.', flush=True)
        if not desligar(porta):
            print('Não consegui fechar a versão antiga do programa (porta %d). Feche-a pelo Gerenciador de Tarefas '
                  '(RecuperacaoDeDados.exe) e abra de novo.' % porta, file=sys.stderr)
            return 1
    if exigir_admin and no_ar(porta) and identidade(porta) and not admin_no_ar(porta):
        # o serviço velho roda sem privilégio e não consegue ler o disco inteiro: troca por um elevado (jobs ficam pausados)
        if not desligar(porta):
            print('Não consegui trocar o serviço em andamento por um com administrador. Feche-o e tente de novo.',
                  file=sys.stderr)
            return 1
    if not no_ar(porta):
        config.garantir_pastas()
        trava = trava or (lambda: pegar_trava(config.caminho_lock()))
        if trava():
            subir()
        if not esperar(porta):
            print('Não consegui iniciar o serviço. Veja %s' % os.path.join(config.pasta_logs(), 'servico.log'),
                  file=sys.stderr)
            return 1
    if not identidade(porta):
        print('Outro programa está usando a porta %d (ou é o serviço de outro usuário). Nada foi aberto.' % porta,
              file=sys.stderr)
        return 2
    try:
        t = ticket(porta)
    except (OSError, ValueError, KeyError):
        print('O serviço não deu a chave de acesso. Nada foi aberto.', file=sys.stderr)
        return 1
    abrir('http://%s:%d/?t=%s' % (config.HOST, porta, t))
    return 0


if __name__ == '__main__':
    sys.exit(principal(exigir_admin='--admin' in sys.argv[1:]))
