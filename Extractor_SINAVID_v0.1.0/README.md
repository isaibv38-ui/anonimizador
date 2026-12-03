# Extractor y anonimizador SINAVID 0.1.1

Aplicación local en Python para extraer PDFs SINAVID, exportar su estructura a JSON y enmascarar datos personales. La recuperación del JSON original es opcional y requiere un archivo cifrado y una contraseña.

La carpeta conserva el nombre `Extractor_SINAVID_v0.1.0` por compatibilidad. Requiere Python 3.10 o posterior; se recomienda Python 3.12 para estos comandos. No incluye procesamiento RUSP ni Excel.

## Instalación en Windows (PowerShell)

Ejecuta estos comandos desde la carpeta que contiene `pyproject.toml`, `app.py` y `anonimizar.py`. En un clon del repositorio, esa carpeta es `anonimizador\Extractor_SINAVID_v0.1.0`.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[nlp]"
python -m spacy download es_core_news_md
```

Si ya tienes activo el entorno `(.venv)`, ejecuta solamente los dos últimos comandos. Usar `python -m pip` y `python -m spacy` mantiene instalación y modelo en el mismo intérprete.

El modelo predeterminado se define una sola vez en `src/extractor_sinavid/nlp.py`: **es_core_news_md**. El anonimizador y la prueba manual usan ese valor. Puedes elegir otro modelo instalado con `--modelo es_core_news_lg` en ambos comandos; no se descarga ningún modelo automáticamente.

Para trabajar sin reconocimiento de nombres mediante spaCy:

```powershell
python -m pip install -e .
python .\anonimizar.py 'C:\ruta\documento.json' --solo-reglas
```

La instalación base incluye `cryptography` para la recuperación cifrada. El extra `[nlp]` agrega spaCy; su modelo se instala por separado. Si faltan spaCy o el modelo, el programa muestra el comando de instalación y termina sin producir una salida parcial.

## Tesseract y páginas escaneadas

Instala Tesseract OCR por separado con el idioma español (`spa.traineddata`). Si el ejecutable no está en PATH, configura su ruta en la sesión de PowerShell:

```powershell
$env:TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
& $env:TESSERACT_CMD --list-langs
```

El lector de la aplicación y el del CLI son el mismo: PyMuPDF para texto nativo y pytesseract/Tesseract para OCR. Se intenta OCR si una página tiene **menos de 40 caracteres alfanuméricos**, o en todas las páginas con `--ocr`. La renderización OCR utiliza 300 dpi.

`--tessdata` permite indicar la carpeta de idiomas. Si el OCR falla, se conserva el texto nativo y se añade una advertencia; una página escaneada puede quedar sin texto. Revisa las advertencias del JSON y de la consola.

## Uso de la aplicación

```powershell
python .\app.py
```

También queda disponible el comando `extractor-sinavid`. La interfaz permite abrir un PDF, ver los períodos preliminares, el texto y las advertencias, y exportar el JSON estructurado. Usa selector de archivo; todavía no incluye arrastrar y soltar ni botones de anonimización.

## Extraer un PDF a JSON, sin pytest

```powershell
python .\tests\prueba_sinavid.py 'C:\ruta\sinavid.pdf'
python .\tests\prueba_sinavid.py 'C:\ruta\sinavid.pdf' --output 'C:\ruta\sinavid_estructura.json' --texto
python .\tests\prueba_sinavid.py 'C:\ruta\escaneado.pdf' --ocr --tessdata 'C:\Program Files\Tesseract-OCR\tessdata'
```

Usa una ruta de salida nueva en cada ejecución. El primer comando crea por defecto `sinavid_estructura.json`; el segundo es una alternativa, no debe ejecutarse sobre esa misma salida existente.

El comando instalado equivalente es `extraer-sinavid`. `--texto` imprime el contenido completo del documento solamente cuando lo solicitas.

La GUI y el script generan **el mismo esquema JSON, versión 2**:

| Campo | Contenido |
| --- | --- |
| `metadata` | Nombre del archivo, páginas, palabras y sistema de coordenadas. |
| `pages[].blocks[].lines[].words[]` | Texto, posición y dimensiones de cada palabra. |
| `pages[].number`, `used_ocr` | Campos conservados de la exportación anterior. |
| `pages[].page`, `method` | Número de página y método de extracción. |
| `periods` | Períodos preliminares, con fechas ISO y referencia a la fuente. |
| `warnings` | Limitaciones y fallos detectados durante lectura e interpretación. |

Las coordenadas se expresan en puntos de la página sin rotación. El anonimizador mantiene esos valores; las posiciones corresponden al documento original, incluso después de reemplazar el texto.

## Enmascarar datos personales

```powershell
python .\anonimizar.py 'C:\ruta\sinavid_estructura.json'
```

La salida predeterminada añade `_anonimizado.json` al nombre. Puedes especificarla con `--output`. También está disponible el comando `anonimizar-json`.

El servicio combina patrones para CURP, RFC, correo, CLABE y NSS; claves/etiquetas personales; y entidades de persona de spaCy. `--solo-reglas` omite spaCy. Sustituye caracteres por `X`, mantiene espacios y coordenadas, y reconstruye el texto de líneas y bloques a partir de sus palabras.

La detección es heurística: no garantiza encontrar todos los datos personales, especialmente nombres sin etiquetas cuando se usa `--solo-reglas`, texto OCR incorrecto o datos divididos entre líneas. Revisa texto, metadatos y nombres de archivos antes de compartirlos. El contador mide regiones detectadas en las representaciones procesadas, no personas únicas.

## Enmascarado reversible

Para poder recuperar los valores originales, solicita la recuperación desde el momento de enmascarar:

```powershell
python .\anonimizar.py 'C:\ruta\sinavid_estructura.json' --reversible
```

El programa pide una contraseña y su confirmación sin mostrarlas en la terminal. Genera:

1. `sinavid_estructura_anonimizado.json`: resultado enmascarado.
2. `sinavid_estructura_anonimizado.recuperacion.enc`: copia completa del JSON original cifrada.

Puedes elegir otra ruta para el segundo archivo con `--recuperacion`. Esa opción requiere `--reversible`.

Para restaurar:

```powershell
python .\anonimizar.py 'C:\ruta\sinavid_estructura_anonimizado.json' --restaurar 'C:\ruta\sinavid_estructura_anonimizado.recuperacion.enc' --output 'C:\ruta\sinavid_restaurado.json'
```

La restauración pide la contraseña original y no necesita cargar spaCy. Recupera valores, tipos y estructura JSON; no reproduce la indentación original ni restaura un PDF. Los archivos generados previamente sin recuperación no se pueden revertir con esta función.

La copia utiliza Fernet con una clave derivada mediante Scrypt y una sal aleatoria. El archivo cifrado contiene también la huella del JSON enmascarado: contraseña incorrecta, datos cifrados alterados o un JSON de contenido diferente provocan error. Cambiar la indentación o el orden de las claves no impide restaurar.

Conserva la contraseña y el archivo de recuperación por separado del JSON que compartas. Sin ambos no podrás restaurar. No se aceptan contraseñas en argumentos de consola ni se guardan en el proyecto.

Los comandos no sobrescriben entradas ni salidas existentes. Crea previamente la carpeta de destino del anonimizador si eliges una distinta.

## Pruebas

Las pruebas automáticas usan `unittest`, PDFs y datos ficticios. No requieren descargar un modelo ni disponer de Tesseract; simulan OCR y reconocimiento de entidades únicamente donde corresponde.

```powershell
python -m unittest discover -s tests -v
```

Cubren extracción/exportación común, períodos existentes, coordenadas, OCR forzado y fallos, enmascarado, integridad del JSON, reversión exacta, contraseñas incorrectas y prevención de sobrescrituras.

La comprobación manual opcional de spaCy se ejecuta expresamente, sin efectos al descubrir las pruebas:

```powershell
python .\tests\test_spacy.py
```

Para validar tu instalación completa con OCR real, ejecuta la extracción sobre un PDF escaneado con `--ocr` y revisa el texto y las advertencias.

## Arquitectura

| Módulo | Responsabilidad |
| --- | --- |
| `domain` | Modelos y contratos. |
| `application` | Caso de uso de extracción. |
| `infrastructure` | PyMuPDF, OCR, estructura de palabras y serialización JSON común. |
| `sinavid` | Reglas específicas de períodos SINAVID. |
| `presentation` | Interfaz Tkinter. |
| `privacy` | Enmascarado y recuperación cifrada independientes de archivos y GUI. |
| `privacy_cli`, `extraction_cli` | Entradas por consola y gestión de archivos. |
| `nlp` | Modelo único y carga opcional de spaCy. |
| `bootstrap` | Composición de dependencias de la aplicación. |

`anonimizar.py` y `tests/prueba_sinavid.py` son puntos de entrada de compatibilidad. La implementación se mantiene dentro del paquete instalable.

## Alcance del parser SINAVID

Se conserva la lógica de períodos existente: reconoce el encabezado de historial de cotización, una dependencia/institución con dos puntos y dos fechas DD/MM/AAAA en la misma línea. Excluye la sección FOVISSSTE cuando la identifica.

El parser sigue siendo preliminar y necesita validación con documentos SINAVID representativos. No interpreta períodos abiertos, salarios ni columnas partidas. Las páginas que combinan suficiente texto nativo con imágenes pueden necesitar `--ocr` explícito. Las pruebas sintéticas no sustituyen esa validación.
