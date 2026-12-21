# Tipos: raw

Gerado por `python -m recuperacao.lista_tipos` a partir de `recuperacao/assinaturas/raw.json`. Não edite à mão.

| Tipo | Extensão | Grupo | Cabeçalho (hex) | Offset | Rodapé (hex) | Tamanho máx. (bytes) | Validador | Nota |
|---|---|---|---|---|---|---|---|---|
| TIFF | tif | foto | 49492A00 | 0 |  | 268435456 | tiff | TIFF e RAW de câmera com cabeçalho TIFF: o fim é o maior deslocamento + tamanho entre IFDs, tiras, blocos, SubIFD, EXIF e MakerNote; a marca vem do gancho marca_tiff (Make e Model): NEF, NRW (Coolpix), ARW, SR2 (DSC-R1), PEF, SRW, ERF, 3FR, MOS, IIQ, MEF, DCR, KDC; CR2 e DNG pelo cabeçalho e pela tag DNGVersion |
| TIFF | tif | foto | 4D4D002A | 0 |  | 268435456 | tiff |  |
| ORF | orf | foto | 4949524F | 0 |  | 268435456 | tiff |  |
| ORF | orf | foto | 49495253 | 0 |  | 268435456 | tiff |  |
| ORF | orf | foto | 4D4D4F52 | 0 |  | 268435456 | tiff |  |
| RW2 | rw2 | foto | 49495500 | 0 |  | 268435456 | tiff |  |
| RAF | raf | foto | 46554A4946494C4D4343442D52415720 | 0 |  | 268435456 | raf |  |
