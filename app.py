from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import sqlite3
import math
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import utils.transport
import utils.session
BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"
DB_PATH = BASE_DIR / "routeoptima.db"

app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")
CORS(app)

# Modelo de costo ilustrativo:
# C(d) = costo_fijo + a*d + b*d^2
# a = precio combustible / rendimiento (CLP/km)
# b = coeficiente de penalización (CLP/km²). Debe calibrarse con datos reales.
COEF_CONGESTION = 0.02


def conectar_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def inicializar_db():
    with conectar_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS simulaciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT NOT NULL,
                puntos INTEGER NOT NULL,
                vehiculos INTEGER NOT NULL,
                distancia_inicial REAL NOT NULL,
                distancia_optimizada REAL NOT NULL,
                costo_inicial REAL NOT NULL,
                costo_optimizado REAL NOT NULL,
                ahorro REAL NOT NULL,
                detalle TEXT NOT NULL
            )
        """)


def validar_punto(p, indice):
    if not isinstance(p, dict):
        raise ValueError(f"El punto {indice + 1} no es válido.")
    try:
        lat = float(p["lat"])
        lng = float(p["lng"])
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"El punto {indice + 1} debe tener latitud y longitud numéricas.")
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise ValueError(f"Las coordenadas del punto {indice + 1} están fuera de rango.")
    return {
        "name": str(p.get("name") or f"Punto {indice + 1}")[:80],
        "lat": lat,
        "lng": lng
    }


def haversine(p1, p2):
    radio_tierra = 6371.0
    lat1, lon1 = math.radians(p1["lat"]), math.radians(p1["lng"])
    lat2, lon2 = math.radians(p2["lat"]), math.radians(p2["lng"])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * radio_tierra * math.asin(math.sqrt(a))


def distancia_ruta(ruta):
    if len(ruta) < 2:
        return 0.0
    total = sum(haversine(ruta[i], ruta[i + 1]) for i in range(len(ruta) - 1))
    total += haversine(ruta[-1], ruta[0])  # regreso al depósito
    return total * 1.25  # aproximación urbana; no es distancia vial real


def dos_opt(ruta):
    """Mejora el orden de una ruta cerrada manteniendo fijo el depósito en índice 0."""
    if len(ruta) < 4:
        return ruta[:]

    mejor = ruta[:]
    mejor_dist = distancia_ruta(mejor)
    hubo_mejora = True
    iteraciones = 0

    while hubo_mejora and iteraciones < 150:
        hubo_mejora = False
        iteraciones += 1
        n = len(mejor)
        for i in range(1, n - 1):
            for j in range(i + 1, n):
                candidata = mejor[:i] + mejor[i:j + 1][::-1] + mejor[j + 1:]
                nueva_dist = distancia_ruta(candidata)
                if nueva_dist + 1e-9 < mejor_dist:
                    mejor = candidata
                    mejor_dist = nueva_dist
                    hubo_mejora = True
    return mejor


def dividir_en_vehiculos(entregas, deposito, cantidad_vehiculos, capacidad, ordenar_por_angulo=False):
    if ordenar_por_angulo:
        entregas = sorted(
            entregas,
            key=lambda p: math.atan2(p["lat"] - deposito["lat"], p["lng"] - deposito["lng"])
        )

    grupos = []
    for inicio in range(0, len(entregas), capacidad):
        grupos.append(entregas[inicio:inicio + capacidad])

    if len(grupos) > cantidad_vehiculos:
        raise ValueError(
            f"No alcanza la capacidad: necesitas al menos {len(grupos)} vehículos "
            f"para {len(entregas)} entregas con capacidad {capacidad}."
        )
    return grupos


def calcular_costo(distancia, costo_fijo, precio_combustible, rendimiento, coef=COEF_CONGESTION):
    a = precio_combustible / rendimiento
    return costo_fijo + a * distancia + coef * (distancia ** 2)


def construir_rutas(grupos, deposito, costo_fijo, precio_combustible, rendimiento, velocidad, capacidad, optimizar=True):
    rutas = []
    distancia_total = 0.0
    costo_total = 0.0
    tiempo_total = 0.0

    for numero, grupo in enumerate(grupos, start=1):
        if not grupo:
            continue
        ruta_base = [deposito] + grupo
        ruta = dos_opt(ruta_base) if optimizar else ruta_base
        distancia = distancia_ruta(ruta)
        costo = calcular_costo(distancia, costo_fijo, precio_combustible, rendimiento)
        tiempo = (distancia / velocidad) * 60 + len(grupo) * 8

        rutas.append({
            "vehiculo": numero,
            "puntos": ruta,
            "distancia_km": round(distancia, 2),
            "costo_clp": round(costo, 0),
            "tiempo_min": round(tiempo, 1),
            "entregas": len(grupo),
            "ocupacion_pct": round((len(grupo) / max(1, capacidad)) * 100, 1)
        })
        distancia_total += distancia
        costo_total += costo
        tiempo_total += tiempo

    return rutas, distancia_total, costo_total, tiempo_total


@app.get("/")
def inicio():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "mensaje": "API RouteOptima funcionando"})


@app.get("/api/geocodificar")
def geocodificar():
    """Convierte una dirección o nombre de lugar en coordenadas usando Nominatim."""
    consulta = (request.args.get("q") or "").strip()
    if len(consulta) < 2:
        return jsonify({"error": "Escribe una comuna, lugar o dirección para buscar."}), 400

    parametros = urlencode({
        "q": consulta,
        "format": "jsonv2",
        "limit": 1,
        "countrycodes": "cl",
        "accept-language": "es"
    })
    url = f"https://nominatim.openstreetmap.org/search?{parametros}"
    solicitud = Request(url, headers={
        "User-Agent": "RouteOptimaFleet/1.1 (academic route-planning prototype)",
        "Accept": "application/json"
    })

    try:
        with urlopen(solicitud, timeout=12) as respuesta:
            resultados = json.loads(respuesta.read().decode("utf-8"))
        if not resultados:
            return jsonify({"error": f"No se encontró “{consulta}” en Chile. Prueba agregando la comuna o región."}), 404

        lugar = resultados[0]
        return jsonify({
            "lat": float(lugar["lat"]),
            "lng": float(lugar["lon"]),
            "display_name": lugar.get("display_name", consulta)
        })
    except Exception as exc:
        app.logger.warning("Error de geocodificación para %r: %s", consulta, exc)
        return jsonify({"error": "No se pudo consultar el servicio de mapas. Revisa tu conexión e inténtalo nuevamente."}), 502


@app.post("/api/optimizar")
def optimizar():
    try:
        data = request.get_json(silent=True) or {}
        puntos_recibidos = data.get("puntos", [])
        if not isinstance(puntos_recibidos, list) or len(puntos_recibidos) < 2:
            return jsonify({"error": "Agrega un depósito y al menos una entrega."}), 400

        puntos = [validar_punto(p, i) for i, p in enumerate(puntos_recibidos)]
        deposito, entregas = puntos[0], puntos[1:]

        vehiculos = int(data.get("vehiculos", 2))
        capacidad = int(data.get("capacidad", 5))
        costo_fijo = float(data.get("costo_fijo", 15000))
        precio_combustible = float(data.get("precio_combustible", 1300))
        rendimiento = float(data.get("rendimiento", 10))
        velocidad = float(data.get("velocidad", 35))

        if not 1 <= vehiculos <= 20:
            raise ValueError("La cantidad de vehículos debe estar entre 1 y 20.")
        if not 1 <= capacidad <= 100:
            raise ValueError("La capacidad debe estar entre 1 y 100 entregas.")
        if costo_fijo < 0 or precio_combustible <= 0 or rendimiento <= 0 or velocidad <= 0:
            raise ValueError("Los costos deben ser no negativos y combustible, rendimiento y velocidad mayores que cero.")

        grupos_iniciales = dividir_en_vehiculos(entregas, deposito, vehiculos, capacidad, False)
        grupos_optimizados = dividir_en_vehiculos(entregas, deposito, vehiculos, capacidad, True)

        _, dist_ini, costo_ini, tiempo_ini = construir_rutas(
            grupos_iniciales, deposito, costo_fijo, precio_combustible, rendimiento, velocidad, capacidad, optimizar=False
        )
        rutas_opt, dist_opt, costo_opt, tiempo_opt = construir_rutas(
            grupos_optimizados, deposito, costo_fijo, precio_combustible, rendimiento, velocidad, capacidad, optimizar=True
        )

        ahorro = costo_ini - costo_opt
        ahorro_pct = (ahorro / costo_ini * 100) if costo_ini > 0 else 0

        resultado = {
            "resumen": {
                "distancia_inicial_km": round(dist_ini, 2),
                "distancia_optimizada_km": round(dist_opt, 2),
                "costo_inicial_clp": round(costo_ini, 0),
                "costo_optimizado_clp": round(costo_opt, 0),
                "ahorro_clp": round(ahorro, 0),
                "ahorro_pct": round(ahorro_pct, 1),
                "tiempo_inicial_min": round(tiempo_ini, 1),
                "tiempo_optimizado_min": round(tiempo_opt, 1),
                "vehiculos_utilizados": len(rutas_opt),
                "entregas": len(entregas)
            },
            "rutas": rutas_opt
        }

        with conectar_db() as conn:
            conn.execute("""
                INSERT INTO simulaciones
                (fecha, puntos, vehiculos, distancia_inicial, distancia_optimizada,
                 costo_inicial, costo_optimizado, ahorro, detalle)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                datetime.now().isoformat(timespec="seconds"),
                len(puntos), len(rutas_opt), dist_ini, dist_opt,
                costo_ini, costo_opt, ahorro, json.dumps(resultado, ensure_ascii=False)
            ))

        return jsonify(resultado)

    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        app.logger.exception("Error inesperado al optimizar")
        return jsonify({"error": "Ocurrió un error interno al optimizar. Revisa la consola del servidor."}), 500


@app.get("/api/historial")
def historial():
    with conectar_db() as conn:
        filas = conn.execute("""
            SELECT id, fecha, puntos, vehiculos, distancia_inicial,
                   distancia_optimizada, costo_inicial, costo_optimizado, ahorro
            FROM simulaciones ORDER BY id DESC LIMIT 20
        """).fetchall()
    return jsonify([dict(f) for f in filas])


if __name__ == "__main__":
    inicializar_db()
    app.run(host="127.0.0.1", port=5000, debug=True)