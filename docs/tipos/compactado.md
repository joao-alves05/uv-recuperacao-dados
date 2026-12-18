# Tipos: compactado

Gerado por `python -m recuperacao.lista_tipos` a partir de `recuperacao/assinaturas/compactado.json`. Não edite à mão.

| Tipo | Extensão | Grupo | Cabeçalho (hex) | Offset | Rodapé (hex) | Tamanho máx. (bytes) | Validador | Nota |
|---|---|---|---|---|---|---|---|---|
| ZIP | zip | compactado | 504B0304 | 0 | 504B0506 | 4294967296 | zip | Subtipos pelos nomes e pelo mimetype: DOCX, XLSX, PPTX, ODT, ODS, ODP, ODG, ODB, IDML, EPUB, APK, JAR (e os do gancho zip_subtipo: XLSB, VSDX, XPS, e PAGES, NUMBERS, KEY do iWork atual) |
| RAR | rar | compactado | 526172211A07 | 0 |  | 4294967296 | rar |  |
| 7Z | 7z | compactado | 377ABCAF271C | 0 |  | 4294967296 | 7z |  |
| GZ | gz | compactado | 1F8B08 | 0 |  | 4294967296 | gz |  |
| TAR | tar | compactado | 7573746172 | 257 |  | 17179869184 | tar | ustar/GNU: cabeçalhos de 512 bytes com checksum até os 2 blocos de zeros; sem eles, parcial até a última entrada inteira |
| BZ2 | bz2 | compactado | 425A68 | 0 |  | 4294967296 | bz2 | bzip2: descompacta em streaming (teto de saída) conferindo os CRCs; fluxos colados valem como um; cortado ou ruim, parcial |
| XZ | xz | compactado | FD377A585A00 | 0 |  | 4294967296 | xz | xz: cabeçalho com CRC; o fim é o rodapé YZ depois do índice, conferido ao descompactar em streaming (teto de saída e de memória); cortado ou ruim, parcial |
| CAB | cab | compactado | 4D534346 | 0 |  | 2147483648 | cab | Microsoft Cabinet: o tamanho vem do CFHEADER (cbCabinet), com pasta, lista de arquivos e primeiro bloco conferidos; mídia mais curta, parcial |
