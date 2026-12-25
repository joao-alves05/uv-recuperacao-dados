# Tipos: documento

Gerado por `python -m recuperacao.lista_tipos` a partir de `recuperacao/assinaturas/documento.json`. Não edite à mão.

| Tipo | Extensão | Grupo | Cabeçalho (hex) | Offset | Rodapé (hex) | Tamanho máx. (bytes) | Validador | Nota |
|---|---|---|---|---|---|---|---|---|
| PDF | pdf | documento | 25504446 | 0 | 2525454F46 | 1073741824 | pdf |  |
| DOC | doc | documento | D0CF11E0A1B11AE1 | 0 |  | 268435456 | ole2 |  |
| RTF | rtf | documento | 7B5C72746631 | 0 |  | 67108864 | rtf |  |
| DWG | dwg | documento | 41433130 | 0 |  | 2147483648 | dwg | AutoCAD AC10xx: R13 a R2000 pelos localizadores do cabecalho; R2004+ pelo bloco cifrado em 0x80 (fim da ultima pagina, pontuacao 70, nao conferido com arquivo real) |
| CDR | cdr | documento | 52494646 | 0 |  | 1073741824 | cdr | CorelDRAW ate o X4 (RIFF CDR?); o X5 em diante e ZIP e sai pelo gancho zip_subtipo (content/riffData.cdr) |
| EPS | eps | documento | 252150532D41646F62652D | 0 |  | 536870912 | eps | PostScript %!PS-Adobe: EPS se a primeira linha traz EPSF, senao PS; o fim e o primeiro %%EOF fora de %%BeginDocument. O AI com compatibilidade PDF sai pelo gancho pdf_subtipo |
| INDD | indd | documento | 0606EDF5D81D46E5BD31EFE7FE74B71D | 0 |  | 4294967296 | indd | InDesign: GUID das paginas mestras e DOCUMENT; tamanho = paginas x tamanho da pagina (deslocamentos nao conferidos com arquivo real, pontuacao 80) |
| DXF | dxf | documento | 2020300A53454354494F4E | 0 |  | 536870912 | dxf | DXF de texto: pares codigo/valor e fim em 0/EOF (variantes de abertura: dois espacos ou nao, LF ou CRLF) |
| DXF | dxf | documento | 2020300D0A53454354494F4E | 0 |  | 536870912 | dxf |  |
| DXF | dxf | documento | 300A53454354494F4E | 0 |  | 536870912 | dxf |  |
| DXF | dxf | documento | 300D0A53454354494F4E | 0 |  | 536870912 | dxf |  |
| DJVU | djvu | documento | 41542654464F524D | 0 |  | 1073741824 | djvu | DjVu: AT&TFORM, tamanho big-endian e pedacos encadeados; fim = 12 + tamanho |
| SKP | skp | documento | FFFEFF0E53006B0065007400630068005500700020004D006F00640065006C00 | 0 |  | 1073741824 | skp | SketchUp nao declara o tamanho: sempre parcial, ate 4096 zeros seguidos |
