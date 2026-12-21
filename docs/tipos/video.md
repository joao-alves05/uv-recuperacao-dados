# Tipos: video

Gerado por `python -m recuperacao.lista_tipos` a partir de `recuperacao/assinaturas/video.json`. Não edite à mão.

| Tipo | Extensão | Grupo | Cabeçalho (hex) | Offset | Rodapé (hex) | Tamanho máx. (bytes) | Validador | Nota |
|---|---|---|---|---|---|---|---|---|
| MP4 | mp4 | video | 66747970 | 4 |  | 8589934592 | iso |  |
| AVI | avi | video | 52494646 | 0 |  | 4294967296 | riff |  |
| MKV | mkv | video | 1A45DFA3 | 0 |  | 17179869184 | mkv |  |
| TS | ts | video | 474000 | 0 |  | 4294967296 | ts |  |
| MTS | mts | video | 474000 | 4 |  | 4294967296 | ts |  |
| WMV | wmv | video | 3026B2758E66CF11A6D900AA0062CE6C | 0 |  | 8589934592 | asf | ASF: o fim vem do File Size do File Properties; WMV ou WMA (audio) pelo stream |
| FLV | flv | video | 464C5601 | 0 |  | 4294967296 | flv | cabecalho de 9 bytes e cadeia de tags conferida pelo PreviousTagSize; o fim e onde a cadeia acaba |
| MPG | mpg | video | 000001BA | 0 |  | 8589934592 | mpg | MPEG-PS (MPG, VOB, MOD): pack com marcadores validos e 3 ou mais pacotes seguidos; o fim e o 000001B9 ou o codigo invalido; MPEG-1 ou 2 pelo pack |
| SWF | swf | video | 465753 | 0 |  | 268435456 | swf | Flash sem compressao (FWS): FileLength do cabecalho e cadeia de tags ate a End exatamente no fim |
| SWF | swf | video | 435753 | 0 |  | 268435456 | swf | Flash CWS (zlib): o fluxo tem de descompactar em FileLength-8 bytes, com o adler32 conferido |
| SWF | swf | video | 5A5753 | 0 |  | 268435456 | swf | Flash ZWS (LZMA): o fluxo tem de descompactar em FileLength-8 bytes e acabar numa tag End |
| DAT | dat | video | 52494646 | 0 |  | 4294967296 | vcd_dat | DAT de Video CD (RIFF CDXA): data com setores de 2352 bytes, cada um com o sync 00 FF*10 00 em modo 2; o fim e o do data |
| AEP | aep | video | 52494658 | 0 |  | 1073741824 | aep | After Effects (RIFX big-endian, forma Egg! e pedaco head): os pedacos se encadeiam ate exatamente o tamanho do RIFX |
