# RouteOptima Fleet - versión corregida

## 1. Requisitos
- Python 3.10 o superior
- Conexión a internet para cargar Leaflet, los mapas de OpenStreetMap y solicitar trazados a OSRM.

## 2. Estructura
```text
RouteOptima_Fleet_Corregido/
├── app.py
├── requirements.txt
└── frontend/
    ├── index.html
    ├── styles.css
    └── app.js
```

## 3. Instalar dependencias
Abre una terminal dentro de la carpeta `RouteOptima_Fleet_Corregido` y ejecuta:

```bash
python -m venv .venv
```

En Windows PowerShell:
```powershell
.\.venv\Scripts\Activate.ps1
```

Si PowerShell bloquea la activación, puedes ejecutar directamente:
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Con el entorno activado:
```bash
python -m pip install -r requirements.txt
python app.py
```

## 4. Abrir la aplicación
En el navegador entra a:
http://127.0.0.1:5000

No abras `index.html` directamente. Debes entrar por la dirección de Flask.

## 5. Agregar puntos por nombre o dirección
Ya no necesitas ingresar latitud ni longitud. En el formulario escribe:
- Nombre del punto: Depósito central
- Dirección, comuna o lugar: Quilicura, Santiago, Chile

Pulsa **Buscar y agregar punto**. La aplicación consultará Nominatim (OpenStreetMap), obtendrá las coordenadas y colocará el marcador en el mapa.

Repite el proceso para las entregas. Para lugares con nombres repetidos, agrega comuna, ciudad o región para precisar la búsqueda. Por ejemplo: “Plaza de Quilicura, Santiago, Chile”.

Finalmente pulsa **Optimizar rutas**.

## 6. Servicio de búsqueda de lugares
La geocodificación requiere conexión a internet y utiliza Nominatim de OpenStreetMap. Respeta sus políticas de uso: evita enviar muchas búsquedas seguidas y no uses el prototipo como servicio masivo de producción.

## 7. Importante sobre el modelo
La distancia del algoritmo es Haversine multiplicada por 1.25: una aproximación para simular recorrido urbano, no una distancia vial exacta.
OSRM se utiliza solamente para dibujar una geometría vial en el mapa. Si OSRM no responde, se dibujan líneas directas entre los puntos.
El modelo de costo es ilustrativo: C(d) = costo fijo + (precio combustible / rendimiento)*d + 0.02*d². El coeficiente 0.02 debe calibrarse con datos reales antes de presentar resultados como costos reales.
