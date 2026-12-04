# Anonimizador y extractor SINAVID

Aplicación local en Python para extraer un PDF SINAVID a JSON, convertir su historial de cotización en una tabla de institución, inicio, término y sueldo básico, y enmascarar datos personales con recuperación cifrada opcional.

El proyecto instalable está en **[Extractor_SINAVID_v0.1.0/](Extractor_SINAVID_v0.1.0/)**. El nombre de esa carpeta se conserva por compatibilidad; la versión del paquete es 0.2.1.

En la aplicación, **Cargar PDF SINAVID** lee el PDF, genera su estructura JSON en memoria y muestra automáticamente la tabla en **Historial de cotización**.

Consulta su [README](Extractor_SINAVID_v0.1.0/README.md) para instalación en Windows, extracción desde PDF o JSON, exportación CSV, uso del DataFrame, anonimización, restauración y pruebas con `unittest`.
