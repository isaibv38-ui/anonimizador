# Extractor y anonimizador SINAVID 0.2.1

Aplicación local en Python para extraer PDFs SINAVID, convertir su JSON de palabras en una tabla de historial de cotización y enmascarar datos personales. La recuperación del JSON original es opcional y requiere un archivo cifrado y una contraseña.

La carpeta conserva el nombre `Extractor_SINAVID_v0.1.0` por compatibilidad. Requiere Python 3.10 o posterior; se recomienda Python 3.12 para estos comandos. Exporta la tabla a CSV compatible con Excel; incluye importación tabular RUSP (CSV, XLSX y XLS).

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

La instalación base incluye pandas para la tabla y `cryptography` para la recuperación cifrada. La extracción de historial no necesita spaCy. El extra `[nlp]` agrega spaCy para el anonimizador; su modelo se instala por separado. Si faltan spaCy o el modelo al solicitar anonimización con reconocimiento de nombres, el programa muestra el comando de instalación y termina sin producir una salida parcial.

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

También queda disponible el comando `extractor-sinavid`.

1. Pulsa **Cargar PDF SINAVID** y selecciona el PDF.
2. La aplicación lee el documento, genera el JSON de palabras y coordenadas en memoria y construye la tabla automáticamente.
3. Al terminar, se muestra **Historial de cotización** con institución, pagaduría, fecha de inicio, fecha de término y sueldo básico, incluso si estabas consultando otra pestaña.
4. Usa **Exportar tabla CSV** para guardar esas cinco columnas o **Exportar JSON** para conservar palabras, coordenadas y períodos interpretados.

El procesamiento desde PDF es una sola operación: no requiere guardar y volver a abrir el JSON. **Importar JSON** permite reutilizar una extracción que ya tengas. La barra de estado identifica el archivo procesado y el número de filas.

La interfaz conserva las pestañas de texto original y advertencias. Un término abierto aparece como **A LA FECHA** y los sueldos se muestran con dos decimales. Usa selector de archivo; todavía no incluye arrastrar y soltar ni botones de anonimización.

## Extraer un PDF a JSON y tabla, sin pytest

```powershell
python .\tests\prueba_sinavid.py 'C:\ruta\sinavid.pdf'
python .\tests\prueba_sinavid.py 'C:\ruta\sinavid.pdf' --output 'C:\ruta\salidas\sinavid_estructura.json' --tabla 'C:\ruta\salidas\sinavid_historial.csv'
python .\tests\prueba_sinavid.py 'C:\ruta\escaneado.pdf' --ocr --tessdata 'C:\Program Files\Tesseract-OCR\tessdata'
```

Usa una ruta de salida nueva en cada ejecución. El primer comando crea por defecto `sinavid_estructura.json`; el segundo muestra cómo elegir otra carpeta y generar también el CSV.

El comando instalado equivalente es `extraer-sinavid`. `--texto` imprime el contenido completo del documento y `--mostrar-tabla` imprime la tabla, únicamente cuando lo solicitas.

### Crear la tabla desde un JSON existente

No hace falta volver a abrir el PDF:

```powershell
python .\tests\prueba_sinavid.py 'C:\ruta\sinavid_estructura.json' --tabla 'C:\ruta\salidas\sinavid_historial.csv' --mostrar-tabla
```

Este comando produce el CSV y un JSON enriquecido llamado `sinavid_estructura_historial.json`. Puedes cambiar la ruta del JSON con `--output`. La entrada original se conserva. Se aceptan tanto el JSON antiguo con `metadata` y `pages` como el esquema versión 2. La tabla se reconstruye desde las palabras y sus coordenadas, aunque el JSON ya tenga un campo `periods`.

El flujo compartido es **PDF → estructura JSON de palabras → interpretación del historial → DataFrame → tabla de la aplicación/CSV**. Al abrir un PDF, la estructura JSON se genera en memoria; se guarda al exportarla. `--ocr` y `--tessdata` corresponden solamente a entradas PDF.

### Columnas y tipos

| Columna del DataFrame/CSV | Contenido | Tipo en Python |
| --- | --- | --- |
| `institucion` | Nombre de la institución o ramo correspondiente a cada período. | `str` |
| `pagaduria` | Nombre de la pagaduría identificada en el encabezado de ese grupo de períodos. | `str` / `None` |
| `fecha_inicio` | Fecha inicial del período. | `datetime.date` |
| `fecha_termino` | Fecha final o período abierto. | `datetime.date` / `None` |
| `sueldo_basico` | Importe leído del documento, sin calcular ni actualizar su valor. | `Decimal` / `None` |

Se usa un **DataFrame de pandas** para filtrar, ordenar y combinar los resultados después. Sus columnas conservan objetos `date` y `Decimal`: no se convierte el dinero a números binarios de punto flotante. `None` en el término representa una etiqueta explícita de período abierto, como **A LA FECHA**; no se sustituye por la fecha actual. Si el sueldo falta o es ilegible, queda vacío y se genera una advertencia.

Institución y pagaduría se conservan por separado, incluso cuando sus nombres coinciden. Si el documento no permite identificar una pagaduría, se conserva `None` y la celda queda vacía en la aplicación y el CSV. No se copia el nombre de la institución para completar ese dato.

La tabla de la aplicación, el DataFrame y el CSV se ordenan por **fecha de inicio, de la más reciente a la más antigua**. Los registros con la misma fecha de inicio conservan su orden relativo en el documento.

El CSV usa UTF-8 con BOM, encabezados como los de la tabla anterior, fechas `AAAA-MM-DD` y sueldos sin `$` ni separadores de miles, por ejemplo `12500.50`. El término abierto se escribe `A LA FECHA`. La aplicación muestra las fechas como `DD/MM/AAAA` y los importes con formato monetario. No se sobrescriben archivos existentes.

### Usar el DataFrame desde Python

```python
from pathlib import Path
from extractor_sinavid.infrastructure.json_reader import load_document
from extractor_sinavid.sinavid.table import dataframe_from_json, export_table_csv

documento = load_document(Path("sinavid_estructura.json"))
tabla = dataframe_from_json(documento)

print(tabla)
print(tabla.attrs["warnings"])
export_table_csv(tabla, Path("salidas/sinavid_historial.csv"))
```

`tabla.attrs["source_pages"]` contiene la página de origen de cada fila en el orden del DataFrame generado. Para trazabilidad permanente, cada registro de `periods` en el JSON incluye `source_page` y `raw_text`.

La GUI y el script generan **el mismo esquema JSON, versión 2**:

| Campo | Contenido |
| --- | --- |
| `metadata` | Nombre del archivo, páginas, palabras y sistema de coordenadas. |
| `pages[].blocks[].lines[].words[]` | Texto, posición y dimensiones de cada palabra. |
| `pages[].number`, `used_ocr` | Campos conservados de la exportación anterior. |
| `pages[].page`, `method` | Número de página y método de extracción. |
| `periods` | Institución (`institution`), pagaduría (`payroll_unit`), fechas ISO, sueldo básico decimal como texto, página y texto fuente. |
| `warnings` | Limitaciones y fallos detectados durante lectura e interpretación. |

`payroll_unit` es un campo opcional de los períodos; se exporta como `null` cuando no se identifica una pagaduría. Los JSON anteriores siguen siendo compatibles porque la extracción utiliza las palabras de `pages`.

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

Cubren extracción/exportación común, reconstrucción de filas por coordenadas, columnas de fechas y sueldo, instituciones y pagadurías, períodos abiertos, exclusión de FOVISSSTE, lectura del JSON, DataFrame, CSV, interfaz, OCR forzado y fallos, enmascarado, integridad del JSON, reversión exacta, contraseñas incorrectas y prevención de sobrescrituras.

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
| `infrastructure` | PyMuPDF, OCR, lectura del JSON, estructura de palabras y serialización común. |
| `sinavid` | Reconstrucción visual, reglas de historial, DataFrame y exportación CSV. |
| `presentation` | Interfaz Tkinter. |
| `privacy` | Enmascarado y recuperación cifrada independientes de archivos y GUI. |
| `privacy_cli`, `extraction_cli` | Entradas por consola y gestión de archivos. |
| `nlp` | Modelo único y carga opcional de spaCy. |
| `bootstrap` | Composición de dependencias de la aplicación. |

`anonimizar.py` y `tests/prueba_sinavid.py` son puntos de entrada de compatibilidad. La implementación se mantiene dentro del paquete instalable.

## Alcance del parser SINAVID

El parser reconoce la sección principal **Historial de Cotización**, agrupa las palabras por su posición vertical y ubica las columnas a partir de sus encabezados. El orden de los bloques y líneas del JSON no tiene que coincidir con el orden visual. Identifica los encabezados institucionales, fechas y sueldos aunque cada columna haya sido extraída como una línea independiente.

Cada documento aporta sus propias instituciones, filas, páginas y posiciones de columnas. Se reconocen encabezados equivalentes de inicio/ingreso/alta, término/fin/baja y sueldo/salario básico/base, aunque cambie el orden de las columnas. Las fechas numéricas admiten día y mes de uno o dos dígitos, con `/` o `-` y año de cuatro dígitos; se comprueba que existan en el calendario.

Las instituciones pueden aparecer en encabezados centrados o con etiquetas explícitas `Ramo:`/`Dependencia:`/`Institución:`. La pagaduría se obtiene del subencabezado con sangría bajo la institución o de una etiqueta `Pagaduría:`. Los nombres que ocupan varias líneas alineadas o centradas se conservan completos; sin una señal que distinga ambos niveles no se inventa una pagaduría.

Una etiqueta explícita permite cambiar de institución o pagaduría sin repetir las columnas. Una pagaduría con sangría y encabezados de columnas repetidos puede continuar bajo el mismo ramo. Al identificar una institución nueva, se descarta la pagaduría anterior. Una continuación de página conserva ambos nombres mientras siga dentro del historial principal, aunque repita el título de la sección sin repetir los encabezados de columnas.

La sección **Historial de Cotización FOVISSSTE** se excluye del resultado principal, porque es otra sección y puede repetir los mismos períodos. No se fusionan períodos consecutivos ni se deduplican registros legítimos por fechas o importe. Los datos de plaza actual y las secciones explicativas no se interpretan como filas de cotización.

Se conserva un adaptador para documentos antiguos con etiquetas `Ramo:`/`Dependencia:`/`Institución:`, una `Pagaduría:` opcional y dos fechas en una línea, utilizado solamente si no se reconoció una tabla estructurada. Ese formato antiguo puede no aportar sueldo. Las filas con fechas inválidas, invertidas o sin institución reconocible producen advertencias; no se completan con valores inventados.

La interpretación sigue siendo heurística y requiere revisar las advertencias cuando cambia el diseño del documento o el OCR contiene errores. Las páginas que combinan suficiente texto nativo con imágenes pueden necesitar `--ocr` explícito. Las pruebas sintéticas no sustituyen validar los documentos que se usarán en producción.


## Detección de movimientos SINAVID (experimental)

Después de cargar un PDF SINAVID o un JSON de extracción, la aplicación conserva
la pestaña original **Historial de cotización** y agrega **Movimientos detectados**.
Esta segunda tabla compara períodos consecutivos por fecha de inicio, sin modificar
el historial ni fusionar registros, y permite **Exportar movimientos CSV**. El CSV
nuevo incluye fecha del movimiento, instituciones/pagadurías, sueldos anteriores y
actuales, variación porcentual, días sin cotización, banderas y motivos, páginas
de origen y grupo laboral. No sobrescribe archivos existentes.

La lógica reside en `src/extractor_sinavid/sinavid/movements.py`, separada del
parser y de la tabla original. Sus reglas buscan:
- Cortes de inicio en los días **1 y 16**; son patrones administrativos, no pruebas de cambio de puesto.
- Períodos cortos de **hasta 3 días** seguidos por otro período continuo.
- Continuidad, interrupción, superposición y registros duplicados.
- Cambio de institución o pagaduría (los nombres ausentes se consideran desconocidos).
- Cambios de sueldo y posible actualización anual cuando ocurre el corte del **31 de diciembre al 1 de enero**.
- **Posible cambio de nivel** solamente como alerta cuando hay continuidad, misma
  institución y pagaduría conocidas, un ajuste no anual y una variación absoluta
  igual o superior al **15 %**. El umbral es configurable y exploratorio; no es
  una estimación de probabilidad ni un criterio laboral oficial.

Para programar el análisis sin abrir la interfaz:

```python
from decimal import Decimal
from extractor_sinavid.sinavid.movements import (
    MovementConfig, movements_to_frame, export_movements_csv,
)

# periods: lista de Period ya extraída por el parser SINAVID.
frame = movements_to_frame(
    periods, MovementConfig(unusual_salary_pct=Decimal("15"), short_period_days=3)
)
export_movements_csv(frame, "movimientos.csv")
```

**Importante:** no se confirma ningún puesto ni ascenso a partir de SINAVID.
Los eventos son indicios que deben contrastarse con RUSP u otra constancia
administrativa. Los documentos usados para el análisis no se incorporan al
repositorio. Hay pruebas sintéticas en `tests/test_sinavid_movements.py`.


## Reconstrucción de posibles puestos e intervalos sin cotización

Después de cargar un PDF o JSON, la pestaña **Posibles puestos** muestra períodos
consolidados por institución y pagaduría, con fecha de inicio y término, motivo de
separación, sueldo inicial y final, variación porcentual al inicio, cantidad de
registros de origen, páginas y observaciones. La pestaña **Intervalos sin cotización**
distingue huecos de una pagaduría de huecos globales (sin cobertura de ninguna
institución del historial). Ambas tienen exportación CSV independiente. La tabla
original de cotización y el detector anterior de movimientos permanecen disponibles.

El nuevo análisis, en `src/extractor_sinavid/sinavid/positions.py`, sigue estas reglas:

1. Agrupa por institución y pagaduría (normalización de mayúsculas, espacios y acentos).
   Las pagadurías desconocidas se mantienen separadas. No supone equivalencias históricas.
2. Ordena cada grupo cronológicamente; las fechas de término son inclusivas.
   Los días sin cotización se calculan como inicio siguiente menos término anterior menos un día.
3. Crea un tramo ante interrupción o primer registro de otra institución/pagaduría.
   Las superposiciones y términos abiertos anteriores se separan para revisión.
4. En continuidad, inicia un posible puesto/nivel/retabulación cuando el sueldo básico
   aumenta al menos **10 %** y la nueva fecha es día **1, 15 o 16**, salvo el **1 de enero**.
   El porcentaje compara el sueldo actual con el inmediatamente anterior de la misma pagaduría.
5. Consolida los ajustes menores y los cortes del 1 de enero. Los cambios extraordinarios
   en enero, disminuciones relevantes y aumentos fuera de los cortes se anotan para revisión.
6. Si un sueldo vuelve exactamente al valor anterior en hasta **30 días**, con continuidad,
   señala una variación transitoria sin generar dos puestos por esa secuencia.
7. Mantiene las referencias y el conteo de registros de origen. Los duplicados exactos
   dentro de una pagaduría conocida no crean límites adicionales.

La referencia de 10 % y la ventana de 30 días son heurísticas ajustables en
`PositionConfig` (no reglas oficiales ni estimaciones estadísticas). Un tramo
es un **posible puesto o movimiento salarial**, no un nombramiento confirmado.
El campo de tipo de período (p. ej. NORMAL o CERTIFICADO BDUTA) no forma parte
del modelo Period actual; no se usa para clasificar. Los huecos de cotización
observados no prueban desempleo. No se suman los huecos de pagaduría y los
globales porque pueden cubrir los mismos días.

Uso programático, sin interfaz:
```python
from decimal import Decimal
from extractor_sinavid.sinavid.positions import (
    PositionConfig, analyze_positions, export_analysis_csv,
)

# periods: lista de Period producida por el extractor.
positions, gaps = analyze_positions(periods, PositionConfig(
    min_increase_pct=Decimal("10"),
    reversal_days=30,
))
export_analysis_csv(positions, "posibles_puestos_sinavid.csv")
export_analysis_csv(gaps, "intervalos_sin_cotizacion.csv")
```

Pruebas (desde la carpeta del proyecto y con el paquete instalado):
```powershell
python -m unittest discover -s tests -p "test_sinavid_positions.py" -v
python -m unittest discover -s tests -p "test_desktop_positions.py" -v
```

## Módulo RUSP (motor original de Python)

La pestaña **RUSP** carga CSV, XLSX y XLS (primera hoja; se recomienda un
expediente por archivo). Utiliza el motor original de Python, recuperado de
Extractor_RUSP_Python_v0.2.0.zip: rusp/rusp.py, formatting.py y models.py.
trajectory.py únicamente conecta la lectura y exportación con el motor.

La tabla y su exportación CSV conservan las ocho columnas originales:
Sector, Emp-Inst, Puesto, F-Ini, F-Fin, Sueldo, Fuente(s) y Observaciones.
Se añaden únicamente ur_reportada, nivel_tab_pagado, fecha_ingreso_apf,
fecha_ingreso_institucion y fecha_alta_ultimo_puesto, al final de la tabla.

Los cinco valores proceden de la misma fila de origen correspondiente al
F-Fin ajustado del tramo. Si F-Fin es inferido y no tiene una fila exacta,
se utiliza la última quincena del mismo tramo que termina antes o en F-Fin;
si no existe, se dejan en blanco. Para «A la fecha» se usa la última quincena
reportada del mismo tramo. Si hay varios registros en esa quincena, se toma
el primero encontrado. Los datos faltantes quedan vacíos. No se modifica
el sueldo representativo ni ninguna de las ocho columnas originales.

- Se conservan las reglas de fechas y quincenas, agrupación por persona,
  institución y puesto, sueldo representativo (base más compensación)
  e inactividad del motor original.
- Se requieren los encabezados originales de institución, puesto, sueldo base,
  compensación garantizada, año, mes y quincena (o sus alias originales).
- El motor conserva sus reglas originales de consolidación, incluida la
  posibilidad de agrupar quincenas discontinuas e inferir fechas de término.
  «A la fecha» no confirma vigencia laboral. Use exportaciones ordenadas
  cronológicamente.
- No se modifica SINAVID ni se realiza un cruce automático entre fuentes.

Pruebas sintéticas desde la carpeta del proyecto:
    python -m unittest discover -s tests -p "test_rusp_trajectory.py" -v

## Conciliación SINAVID / RUSP

En **Trayectoria consolidada**, después de cargar los documentos de la misma persona en
las pestañas SINAVID y RUSP, indique el corte del documento SINAVID si hay un período
abierto y pulse **Generar trayectoria**. El corte es la fecha del documento, no la
fecha de ejecución. No se comprueba la identidad mediante CURP/RFC ni se exige
confirmación manual. Es responsabilidad del usuario cargar documentos de una sola
persona. El resultado señala identidad no verificada; las discrepancias entre
identificadores no bloquean la conciliación. Los cambios de documento descartan
resultados anteriores.

El motor independiente usa períodos SINAVID individuales y las filas originales de
la hoja RUSP almacenadas solo en memoria. No modifica las tablas ni las reglas de
los módulos anteriores. Reutiliza el cálculo quincenal original por fila (resta
15 días y ajuste a límites quincenales), así como el detector SINAVID de posibles
cambios. No extiende «A la fecha» de RUSP ni inventa cobertura de quincenas faltantes.
Los intervalos se consideran inclusivos; se conservan coincidencias parciales,
fuentes únicas, puestos simultáneos, huecos globales y referencias a cada fila/página.

### Equivalencias institucionales

La coincidencia exacta tras normalizar mayúsculas, acentos y espacios es candidata
a vínculo institucional. Las equivalencias históricas deben ser revisadas. Cargue
un JSON con la estructura de `config/equivalencias.example.json`. Cada entrada
requiere `sinavid`, `rusp`, `inicio`, `fin`, `justificacion`, `aprobada: true` y puede
restringirse con `pagaduria`, `ur_reportada`, `id_ramo`, `id_ur`, `id_ur_reportada`.
Los intervalos de vigencia son inclusivos. Las equivalencias explícitas acotan
las coincidencias automáticas y no establecen equivalencias transitivas. No se
incluyen equivalencias aprobadas por defecto.

Opcionalmente cargue `catalogo_historico_ramos_pef_2000_2026.json` (estructura
`metadata.ejercicio_de_corte`, `ramos[].id_ramo`, `historial[].nombre/siglas/inicio/fin`).
Se usa el ejercicio de reporte RUSP para sugerir posibles coincidencias, no para
autorizar un vínculo: ramo presupuestario, institución, UR y pagaduría no son
necesariamente lo mismo. También se sugieren nombres parecidos con `difflib`.
Ninguna sugerencia aproximada produce una unión automática.

### Resultados y revisión

* **Trayectoria**: las 13 columnas de RUSP más `Confiabilidad` e `ID evidencia`.
  Los puestos/niveles/UR se toman del RUSP de cada tramo, nunca se retropropagan.
  El sueldo se toma del registro final disponible del tramo, con concepto indicado:
  RUSP base + compensación si ambos están informados, base RUSP si solo se conoce
  esa cifra, o básico SINAVID. Los tramos ambiguos no seleccionan sueldo. Los
  sueldos de origen permanecen separados en Evidencia; no se equiparan las bases
  salariales de forma automática. Esta regla de presentación es exclusiva del
  módulo de conciliación y no cambia el sueldo representativo de RUSP.
* **Discrepancias y revisión**: períodos sin cobertura, coincidencias parciales,
  adscripciones simultáneas, cambios RUSP de puesto/nivel/UR y fechas declaradas,
  diferencias de importe básico, indicios salariales SINAVID y posibles desfases.
  Un indicio con cambio RUSP cercano hasta 15 días es solo sugerencia de revisión;
  no desplaza ninguna fecha. Las anotaciones manuales no elevan la clasificación
  automática; se exportan en `revision_manual`. Se pierden al regenerar si no se
  exportaron antes.
* **Evidencia de origen**: vincula cada tramo con las filas de la primera hoja
  del Excel/CSV RUSP o páginas/períodos SINAVID, fechas originales y ajustadas,
  fechas vinculadas, importes, unidades y fechas declaradas. Los identificadores
  personales no se exportan como campos. Conserve los archivos
  originales y los tres CSV de la misma ejecución para auditar.

Clasificación por evidencia (no probabilidad ni certificación de nombramiento):
A = coincidencia institucional y temporal no ambigua, con identidad verificada
    por un proceso externo (no se asigna en la aplicación actual);
B = coincidencia parcial, identidad no verificada, OCR o datos incompletos;
C = una sola fuente; D = cotización SINAVID con indicio de cambio no corroborado;
E = conflicto o correspondencia institucional/laboral ambigua. Cuando hay varias
asignaciones plausibles no se fuerza una correspondencia. Los registros de una
sola fuente conservan su evidencia; la ausencia de ambas no acredita desempleo.

Use **Anotar revisión** para documentar la decisión del analista, y **Exportar CSV**
en cada tabla. Si valida una nueva equivalencia, actualice el catálogo y regenere.
Los cambios de salario sin cambio observable de puesto/nivel/adscripción no
crean por sí solos un nuevo puesto. La precisión a nivel de nombramiento requiere
validación documental externa; las pruebas sintéticas no establecen una tasa de
precisión en expedientes reales.

Pruebas desde la carpeta del proyecto:

```powershell
python -m unittest discover -s tests -p "test_reconciliation.py" -v
python -m unittest discover -s tests -p "test_rusp_trajectory.py" -v
```

### Métodos de conciliación: temporal e integral

En **Trayectoria consolidada** seleccione uno de los métodos:

- **Temporal (solo fechas)**, predeterminado en la interfaz: compara intervalos
  inclusivos de cada fila original SINAVID y cada quincena RUSP ajustada con
  la regla histórica. Vincula únicamente una fila activa de cada fuente en
  cada fragmento de tiempo, independientemente de nombres de instituciones,
  pagadurías, niveles, sueldos, catálogos o indicios salariales. Si hay varias
  filas simultáneas de una misma fuente, incluso duplicados, se mantienen por
  separado como ambiguas (E); no se selecciona una por atributos descriptivos.
- **Integral**: mantiene el método existente de fechas, instituciones,
  equivalencias y posibles movimientos SINAVID. Los catálogos son opcionales.

El modo temporal conserva las partes de una sola fuente y los huecos globales,
no rellena quincenas faltantes ni extiende puestos a fechas no observadas. Se
consolidan fragmentos contiguos de presentación cuando conservan las mismas
claves descriptivas de origen y clasificación; las claves no deciden el enlace
entre fuentes. Sueldos, niveles, adscripciones y fechas de alta se muestran como
información de origen; no se usan para buscar coincidencias entre fuentes.
La tabla de evidencia conserva cada fila/página y las fechas vinculadas.

En **Discrepancias y revisión**, las entradas `COBERTURA_TEMPORAL` clasifican
las intersecciones de cada par original vinculado: exacta, RUSP contenido en
SINAVID, SINAVID contenido en RUSP o parcial. Informan días de intersección,
porcentaje respecto de cada intervalo y días vinculados sin ambigüedad. Los
porcentajes son cobertura de fechas, no probabilidad de empleo. La clasificación
máxima de un vínculo temporal es B: no acredita identidad, institución ni puesto.

La tolerancia temporal (0–30 días; 15 por defecto) solo genera sugerencias de
límites próximos (`LIMITES_TEMPORALES_CERCANOS`); no desplaza fechas ni vincula
períodos disjuntos. Cero desactiva las sugerencias. El valor no afecta al modo
integral. La fecha de corte SINAVID se sigue requiriendo si hay períodos abiertos.
Cambiar el método o la tolerancia invalida los resultados previos.

Las tres tablas y sus encabezados CSV se conservan. No se modifica el algoritmo
original de RUSP ni el extractor y detector de SINAVID. La API programática
conserva `method="integral"` por compatibilidad; use `method="temporal"` y
`tolerance_days=15` en `reconcile_documents()` para el nuevo modo.

Pruebas de los dos métodos:

```powershell
python -m unittest discover -s tests -p "test_*reconciliation.py" -v
```
