# Recuperação de Dados — notas técnicas

Serviço local com jobs gravados em disco e um painel que se reconecta. O contrato com o painel está em `docs/FASE1.md`; as fases seguintes têm contrato próprio (`FASE2.md`, `FASE3-4.md`, `FASE5.md`, `FASE6.md`). O guia de uso está no `README.md`.

## Mapa dos módulos (fases 2 a 6)

| Módulo | Papel |
|---|---|
| `recuperacao/leitor.py` | Único ponto de leitura da origem (arquivo, disco, volume, CD/DVD), só leitura, alinhado ao setor |
| `recuperacao/fontes.py`, `unidade.py` | Lista de discos e recusa de destino no mesmo disco da origem |
| `recuperacao/tipos/imagem.py` | Cópia bit a bit com mapa de setores ruins (estilo ddrescue), inclusive CD/DVD |
| `recuperacao/particoes.py`, `tipos/particoes.py` | Tabelas MBR/GPT/BSD/APM, busca de partição perdida e tabela proposta (`.json`, `.mbr`, `.gpt`) |
| `recuperacao/sa/` | Sistemas de arquivos em Python puro, só leitura: FAT, exFAT, NTFS, ext, ISO 9660/Joliet/Rock Ridge, UDF |
| `recuperacao/carving.py`, `validadores/` (fachada `validar.py`), `assinaturas/` (um .json por família) | Busca por assinatura e validação de cada arquivo |
| `recuperacao/tipos/varredura.py`, `recuperar.py` | Jobs de varredura (sistema de arquivos, rápida, profunda) e de recuperação para o destino, com relatório |
| `recuperacao/setores_ruins.py` | Cruza o mapa da imagem com os arquivos: trechos não lidos viram `lacunas.csv` |
| `recuperacao/achados.py`, `rotas_*.py` | Tabela `achados` e as rotas de resultados, partições e árvore de pastas |

## Arquitetura

- `recuperacao/servico.py`: app Flask (só `127.0.0.1`), rotas `/api/*`, SSE em `/api/eventos`, cookie `recdados` e o ciclo de vida (bind exclusivo na porta, encerramento limpo).
- `recuperacao/jobs.py`: `JobStore` em SQLite (WAL, uma conexão por thread): tabelas `jobs`, `eventos`, `achados`. Horários em segundos desde 1970.
- `recuperacao/executor.py`: até 2 jobs ao mesmo tempo; pausar, retomar, cancelar (uma ação por vez em cada job, a outra recebe 409); checkpoint a cada 2 s ou 64 MiB.
- `recuperacao/tipos/imagem.py`: cópia bit a bit de um arquivo para uma imagem, com mapfile `<destino>.mapa.json` (faixas `[inicio, fim, "ok"|"ruim"|"pendente"]`, fim exclusivo). A origem só é aberta com `O_RDONLY`.
- `recuperacao/config.py`: pasta de dados, porta, token e marca.
- `iniciar.py`: sobe o serviço destacado se preciso e abre o navegador com o token.

O trabalho mora no serviço: fechar a aba não interrompe nada. Se o serviço cair, o job que rodava vira `interrompido` e só continua quando alguém pedir **Retomar**.

## Como iniciar

    python iniciar.py

Para subir só o serviço (em primeiro plano): `python -m recuperacao.servico`. Ctrl+C ou `POST /api/desligar` pausam os jobs e saem limpo.

## Configuração (variáveis de ambiente)

| Variável | Padrão |
|---|---|
| `RECDADOS_DADOS` | `%LOCALAPPDATA%\RecuperacaoDados` (Windows) ou `~/.local/share/recuperacao-dados` |
| `RECDADOS_PORTA` | `8765` |
| `RECDADOS_MARCA_APP`, `_EMPRESA`, `_SITE`, `_COR` | nome "UV Recuperação de Dados", empresa, site e cor vazios |

A marca também pode vir de `marca.json` na pasta de dados (`{"app","empresa","site","cor"}`); a variável vence o arquivo. Regras: textos até 80 caracteres, site só `https://`, cor só `#rrggbb`; valor inválido cai no padrão. O painel lê tudo em `GET /api/marca`. Nenhum dado de empresa (telefone, endereço, cidade, e-mail, site, CNPJ, clientes) fica no código; um teste varre o projeto e reprova se aparecer.

Na pasta de dados: `jobs.db`, `token` (criado na primeira subida), `servico.lock` (trava de subida do `iniciar.py`) e `logs/`.

## Como rodar os testes

    cd recuperacao-dados
    python -m unittest discover -s testes -v

Só usam arquivos temporários, porta livre e pasta de dados temporária; nunca abrem disco real. Os testes de persistência sobem o serviço em outro processo e o matam no fim. `RECDADOS_ATRASO_BLOCO` (segundos por bloco) existe só para os testes deixarem um job lento.

## Limitações desta fase

- A origem só pode ser um arquivo (disco bruto entra na fase 2).
- Tentativa de leitura: 2 por bloco; bloco ruim vira zero na imagem e fica `ruim` no mapa (não é relido na retomada).
- Se o serviço for morto, perde-se até 2 s de cópia (o que passou do último checkpoint é relido na retomada).
- A conferência final por SHA-256 relê origem e imagem inteiras e só vale quando não há setor ruim.
- A tabela `achados` é gravada pelo job `varredura` (carving) e, na fase 4, pelos achados do sistema de arquivos; contrato em `docs/FASE5.md`.
- O mapfile fica ao lado da imagem (`<destino>.mapa.json`), não na pasta de dados.
- Não há autenticação além do token local: quem lê a pasta de dados do usuário lê o token.
- Só arquivos locais: caminhos de rede, `\.\`, `\?\` e nomes de dispositivo do Windows (NUL, CON, COM1...) são recusados; disco bruto entra na fase 2.
- Setor ruim (como no ddrescue): primeira passada em blocos grandes (bloco com erro vira `suspeito`, sem zerar o vizinho; depois de 3 erros seguidos pula áreas cada vez maiores, `pulado`, e volta depois); bisseção só dentro dos blocos suspeitos até o tamanho do setor; segunda passada nos setores ruins, do fim para o começo, com `tentativas` leituras (padrão 1, 0 = não relê). Opções: `tentativas`, `limite_velocidade` (B/s, 0 = sem limite) e `pular` (padrão verdadeiro). A fase em andamento fica no mapa, então pausar, cair e retomar continua de onde parou sem reler o que está `ok`. `GET /api/jobs/<id>/mapa` devolve as faixas resumidas (no máximo 2000) para a barra de setores.
- Queda antes do primeiro mapa: o mapa (com marca de dono e `etapa: criando`) é gravado antes da imagem; se o serviço cair, a retomada recria a imagem ou usa a vazia que ele mesmo tinha criado. Destino que já existe sem mapa nosso nunca é tocado; se a queda ocorrer depois de a imagem receber o tamanho e antes do mapa final, o job recusa seguir (não dá para provar que o arquivo é nosso) e o usuário escolhe outro nome.

## Acesso e segurança

- O token fica no arquivo `token` da pasta de dados e nunca vai para a URL nem para o cookie. O `iniciar.py` confere a identidade do serviço (desafio HMAC), pede um ticket de uso único (60 s) e abre `/?t=<ticket>`; o serviço troca o ticket por um cookie de sessão aleatório (12 h, só em memória). Link antigo no histórico do navegador não abre mais nada.
- Toda resposta leva `Content-Security-Policy` restrito a `'self'` (o painel não pode ter estilo ou script inline).
- A imagem e o mapa são criados com modo 0600. No Windows o modo não se aplica: o arquivo herda as permissões da pasta de destino, então escolha uma pasta que só o seu usuário (e administradores) acessem.
- Um job por destino: pedir de novo o mesmo destino enquanto o primeiro não terminou devolve 409.

## Dados pessoais e como apagar

Caminhos de origem e destino (que podem ter nomes de pessoas ou clientes) ficam no banco `jobs.db` (tabelas `jobs` e `eventos`), em `logs/` e no mapa ao lado de cada imagem. Para apagar: cancele ou deixe terminar os jobs, feche o serviço (`POST /api/desligar` ou Ctrl+C) e apague `jobs.db`, `jobs.db-wal`, `jobs.db-shm` e a pasta `logs/` da pasta de dados (inclui `logs/jobs/`, o log de cada trabalho); apague também cada imagem e seu `.mapa.json`. Apagar a pasta de dados inteira remove também o token e a marca (um novo token é criado na próxima subida).

## Desempenho da varredura (fase 7)

Medido num arquivo sintético de 1 GiB (dados aleatórios com 205 arquivos de 8 tipos espalhados), no PC de desenvolvimento (Windows, i5 de 4 núcleos, arquivo no cache do sistema, então os números mostram o limite do programa, não o do disco). Leitura pura em blocos de 4 MiB: 1070 a 1430 MB/s.

| | antes | depois |
|---|---|---|
| Rápida, só o motor | 85 MB/s | 1585 MB/s |
| Profunda, só o motor | 83 MB/s | 220 MB/s |
| Rápida, job completo (serviço, banco, 205 achados) | não medido | 413 MiB/s (2,5 s) |
| Profunda, job completo | não medido | 161 MiB/s (6,4 s) |

O que mudou (`recuperacao/carving.py`):
- **Rápida:** em vez de 17 buscas por bloco, pega o primeiro byte de cada setor de uma vez com fatia de passo `setor` (em C) e só confere o cabeçalho completo onde esse byte bate. Mais leitura antecipada: 2 threads (cada uma com a sua própria abertura só leitura da origem) mantêm 4 blocos prontos à frente.
- **Profunda:** continua a olhar todo byte (um `bytes.find` por cabeçalho, que no CPython gira em torno de 1,8 GB/s por cabeçalho), mas a busca de candidatos roda em até 3 processos (`min(3, núcleos - 1)`), cada um lendo o seu bloco; a validação continua em ordem na thread do job. Tentei a busca de todos os cabeçalhos por uma regex só e por filtro de bytes com `translate` + inteiros grandes: ficaram em ~90 MB/s, sem ganho.
- Só entra em segundo plano em origem com caminho real e 64 MiB ou mais; abaixo disso, ou com leitor falso, tudo roda na thread do job. Se um trabalhador não consegue abrir a origem ou morre, a varredura segue sozinha no mesmo ponto. Pausar fecha o gerador, que encerra os trabalhadores.
- **Memória:** no máximo `2 x trabalhadores` blocos em andamento (cada um 4 MiB + a sobra do cabeçalho). Pico medido no processo principal: 35 MiB na rápida e 27 MiB na profunda, com a origem de 1 GiB; cada processo da profunda usa mais uns 30 MiB.

- **Lista de achados com muitos resultados:** a tabela `achados` tem índices `(job_id, tipo)`, `(job_id, estado)`, `(job_id, grupo)`, `(job_id, tamanho)` e `(job_id, nome COLLATE NOCASE, id)` (`INDICES_ACHADOS` em `recuperacao/jobs.py`, `CREATE INDEX IF NOT EXISTS`: bancos antigos ganham ao abrir). Com 300 mil achados em 3 trabalhos, `listar` de um trabalho (100 mil) caiu de 0,13 a 0,18 s para 0,06 s no filtro por grupo e 0,04 s na ordem por tamanho; tipo (0,16 s) e estado (0,19 s) ficaram parecidos porque o filtro devolve 1/8 e 1/3 das linhas e a ordem por nome ainda ordenava à parte. Com 1 milhão de achados num trabalho só, a ordem por nome (a padrão) levava 10,2 s na página 1 e 152 s na última (página 20.000, 50 por página), porque ordenava tudo a cada chamada; com o índice de nome (`ix_achados_nome`) caiu para 0,37 s na página 1 e 0,48 s na última (com filtro de grupo, 0,36 s e 0,68 s). Custo: gravar 1 milhão de achados por `adicionar_achados` (lotes de 5.000) levou 558 s sem o índice e 543 s com ele (diferença dentro do ruído; o tempo é dominado pelo caminho Python) e o banco passou de 164 MB para 196 MB (+20%). A ordem por tamanho com filtro de grupo ainda leva ~10 s nas páginas fundas (sem índice composto). Teste: `testes/test_achados_escala.py` (confere com `EXPLAIN QUERY PLAN`). Não medido com o disco frio.

### Imagens grandes (acima de 4 GiB e de 1 TB)

- Todo offset, tamanho e posição é `int` do Python; no banco são `INTEGER` de 64 bits; no JSON do mapa e do painel valem até 2^53 (9 PB). Os campos de 32 bits que existem são os do formato dos arquivos (tamanhos dentro de JPG, ZIP, etc.), lidos com o cuidado de sempre.
- Achado: o único ponto de 32 bits na leitura era o `ReadFile` do Windows (`DWORD`); agora cada chamada pede no máximo 1 GiB e o `Leitor` repete até completar. Teste com arquivo esparso de 4 GiB + 16 MiB (acha um JPG em 4 GiB + 1 MiB e um PNG mais adiante, nos dois modos, com e sem segundo plano) e teste do teto do `ReadFile`.
- Teto de achados por varredura: 2 milhões (`config.max_achados()`, ajustável por `RECDADOS_MAX_ACHADOS`), para cabeçalhos falsos num disco enorme não fazerem o banco crescer sem limite. Ao passar, a varredura guarda até o teto, para, conclui (não é erro) com o aviso "Limite de N achados atingido..." na mensagem e nos eventos; retomar depois não acrescenta nada. `testes/test_teto_achados.py`.
- A varredura não guarda mapa nenhum: a memória não depende do tamanho da origem. O job de imagem guarda o mapa como lista de faixas `[inicio, fim, estado]`: uma faixa só no começo, e cresce com o número de trechos ruins, não com o tamanho do disco. Um disco de 1 TB sem erros é uma faixa; com milhões de setores ruins espalhados a lista (que é regravada a cada checkpoint) fica grande e lenta. Medido em 16/12 com 2 milhões de faixas alternadas (boa/ruim, equivalente a ~1 GB de setores ruins espalhados): o mapa tem 56 MB e antes gravava em 12 s a cada checkpoint, marcava cada bloco em 2,1 s (varria a lista toda) e a rota `GET /api/jobs/<id>/mapa` levava 5 s por pergunta. Agora grava em ~2 s (`json.dumps` em C, sem espaços), marca um bloco por bisseção em ~5 ms e a rota guarda o resumo enquanto o mapa não muda (resposta repetida em < 1 ms; a primeira ainda leva ~5 s, é a leitura do JSON). A rota já devolvia no máximo 2000 faixas (ruim vence na barra) com os totais exatos. O checkpoint continua sendo regravado inteiro (não é incremental); `testes/test_mapa_grande.py` guarda os limites.

## Log por job e relatório da imagem

- Cada trabalho grava `logs/jobs/<id>.log` na pasta de dados (`recuperacao/logjob.py`): uma linha por fato, com a hora. Tudo o que vai para os eventos da tela também vai para o log, mais o detalhe que não cabe na tela: **lido** (origem, tamanho, fases, bytes lidos no total), **pulado** (áreas puladas depois de erros seguidos, na imagem) e **falhou** (cada bloco e setor ilegível com a posição, cada arquivo que não gravou com o motivo). Na varredura, uma linha por achado (tipo, posição, tamanho, estado, pontuação); no `recuperar`, uma linha por arquivo (nome no destino, resultado, bytes, extents na origem, SHA-256). **Nunca conteúdo de arquivo.**
- Retomar acrescenta no mesmo arquivo. Máximo de 100000 linhas por execução (depois vem um aviso e o resto é descartado). Falha ao escrever o log (disco cheio, sem permissão) nunca derruba o trabalho. O arquivo é criado só para o dono (0600; no Windows herda a pasta). Tem caminhos e nomes de arquivo, como o banco: apague junto com ele.
- O job `imagem` agora também gera, ao concluir, `<destino>.relatorio.html` e `<destino>.relatorio.csv` (nunca por cima de um arquivo existente: se já houver, sai `<destino>.relatorio-<id do job>.*`). Trazem origem, imagem, tamanho, quanto foi lido, as faixas ilegíveis (início, fim, bytes, setores), a conferência SHA-256 (quando não há trecho ilegível) e a duração. Os nomes ficam no checkpoint do job (`relatorio`). O relatório da imagem sai por `GET /api/jobs/<id>/relatorio` (`rotas_achados.py`).

## Identidade da origem (`identidade.py`)

- Arquivo: tamanho + SHA-256 do primeiro e do último MiB. Disco físico ou volume (as pontas mudam com o uso normal): tamanho + `ids` estáveis (fabricante/modelo/série pelo IOCTL, assinatura MBR ou GUID GPT, número de série do volume), `tipo: "dispositivo"`.
- Gravada ao criar imagem ou varredura; conferida antes de recuperar, de mostrar prévia e de retomar (`identidade.conferir`).
- Reprova (`MSG_MUDOU`) só tamanho diferente ou parte lida nas duas vezes e diferente. Parte ilegível (`None` de um lado) não bloqueia: chama o `aviso` (evento do job) e segue. Impressão antiga (pontas) num dispositivo só confere o tamanho e avisa. `completa()` diz se serial e descritor foram lidos.

## Destino sugerido

- `GET /api/destinos?origem=...` devolve `{sugerido, opcoes[{caminho, rotulo, livre}], aviso}`; `aviso` vem quando só existe o disco da origem. Código em `tipos/recuperar.sugerir_destinos`; só sugere, não cria pasta.
- Windows: volumes com letra das fontes, menos a letra da origem. Linux: `/proc/mounts` (`PROC_MOUNTS`), só `/dev/*` montado em `/media`, `/run/media` ou `/mnt`, sem sistemas virtuais (proc, sysfs, tmpfs, overlay, squashfs...) e sem o disco da origem (partição inclusive). Todo candidato passa por `recuperar.validar` e pelo `minimo` de espaço livre.
- `POST /api/jobs/<id>/recuperar` com destino recusado devolve 400 com `sugestao` (o melhor destino) quando existe outro disco; sem outro disco, sem `sugestao`.

## Prioridade baixa (`servico.baixar_prioridade`)

- Windows: `SetPriorityClass(BELOW_NORMAL)` no serviço (os filhos herdam) e prioridade de E/S baixa por `NtSetInformationProcess(ProcessIoPriority=33, 1)`. Não use `PROCESS_MODE_BACKGROUND_BEGIN`: ele leva a CPU para IDLE. Falhas são ignoradas. No Linux não faz nada.
- `testes/test_servico.TestPrioridadeBaixa` (só Windows) lê a classe de CPU e a prioridade de E/S (`NtQueryInformationProcess`) num processo filho.

## ext2/ext3 grande e tetos contra disco corrompido

- Arquivo com mapa de blocos acima de `MAX_BLOCOS_MAPA` (1 Mi blocos): lê só até o teto, `estado = parcial`, runs só do trecho lido, nota diz que o resto não foi lido. Em `achados`, `tamanho` é o que foi coberto. Ext4 (extents) não usa esse teto.
- Estruturas que passam do teto deixam o item `ruim` (ou a varredura recusa), nunca travam ou esgotam memória: ext `MAX_NOS_EXTENTS` 256 e `MAX_EXTENTS` 100000; NTFS `MAX_RUNS` 100000 e `MAX_CLUSTERS_CONFERIDOS` 1 Mi; exFAT/FAT `MAX_PASTA` 64 MiB (FAT `MAX_PAGINAS` 256); ISO e UDF `MAX_TOTAL_PASTAS` 256 MiB lidos por varredura (pastas sobrepostas) e UDF `MAX_ANCORAS` 64; profundidade de pastas `MAX_PROFUNDIDADE` 64; partições `MAX_LOGICAS` 128, `MAX_ENTRADAS_GPT` 4096, `MAX_BYTES_GPT` 4 MiB.

## ext2/ext3: mapa de blocos em runs

- O mapa de blocos (ponteiros diretos, indireto simples, duplo e triplo) vira uma lista de runs `[início físico, quantidade]`: blocos contíguos (ou buracos seguidos) se juntam à medida que os indiretos são lidos. A memória cresce com o número de fragmentos, não com o tamanho do arquivo; não há mais o teto de 1 Mi blocos (arquivo de 1 GiB ou mais, com blocos de 1 KiB, sai `bom`).
- Limites de segurança contra imagem corrompida, em `recuperacao/sa/ext.py`: `MAX_BLOCOS_MAPA` (blocos lógicos, 2^32), `MAX_RUNS_MAPA` (1 Mi runs por arquivo) e `MAX_INDIRETOS` (1 Mi blocos de ponteiros lidos por arquivo). Ponteiro indireto que aponta para um bloco do próprio caminho (loop) ou para fora do volume também para a leitura. Em todos os casos o arquivo sai `parcial`, com o que foi lido até ali e o motivo na nota. Testes em `testes/test_ext_grande.py` (imagem falsa: zeros nos dados, só os metadados são reais).
