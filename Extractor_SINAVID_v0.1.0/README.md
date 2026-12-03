# Extractor SINAVID 0.1.0

Proyecto independiente, local y modular. Python 3.10+; recomendado 3.12. No incluye RUSP ni Excel.

## Instalacion en Windows (PowerShell)

Desde la carpeta del proyecto:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe app.py
```

Instale Tesseract OCR por separado con idioma `spa`. Si no esta en PATH:

```powershell
$env:TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
& $env:TESSERACT_CMD --list-langs
```

## Prueba manual (sin pytest)

```powershell
.\.venv\Scripts\python.exe tests\prueba_sinavid.py
.\.venv\Scripts\python.exe tests\prueba_sinavid.py 'C:\ruta\sinavid.pdf' --texto
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Arquitectura

- domain: modelos y contratos; independiente de PDF y GUI.
- application: casos de uso.
- infrastructure: lectura PDF, OCR y exportacion.
- sinavid: reglas especificas del documento.
- presentation: interfaz Tkinter.
- bootstrap: composicion de dependencias.

Para ampliar, agregar parsers de otras fuentes y nuevos casos de uso sin acoplarlos a Tkinter. Los contratos actuales son para documentos de cotizacion; Excel puede requerir su propio contrato.

## Alcance y limites

El parser es experimental: reconoce encabezado Historial de cotizacion, dependencia/institucion con dos puntos y dos fechas DD/MM/AAAA en una linea. No se ha validado con un SINAVID real. No extrae sueldo, periodos abiertos ni columnas partidas; no consolida datos. Los resultados deben verificarse. El OCR usa un umbral de 40 caracteres alfanumericos por pagina; no garantiza detectar imagenes con texto parcial. Las coordenadas OCR son aproximadas y corresponden a la pagina renderizada. La interfaz usa selector de archivo, no arrastrar y soltar. No registra datos personales en logs ni realiza llamadas de red. El JSON contiene datos de cotizacion y texto de filas; protegerlo como informacion personal. --texto imprime el documento completo, usar solo en entorno autorizado.
