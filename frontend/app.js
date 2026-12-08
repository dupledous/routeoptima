"use strict";

const API_BASE = "/api";
let map;
let markersLayer;
let routesLayer;
let points = [];
let lastResult = null;

document.addEventListener("DOMContentLoaded", () => {
  initializeMap();
  bindEvents();
  checkApi();
  loadHistory();
});

function initializeMap() {
  const mapElement = document.getElementById("map");
  if (typeof L === "undefined") {
    mapElement.innerHTML = '<div class="map-error">No se pudo cargar Leaflet. Comprueba tu conexión a internet y recarga la página.</div>';
    return;
  }

  map = L.map("map").setView([-33.4489, -70.6693], 11);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
  }).addTo(map);

  markersLayer = L.layerGroup().addTo(map);
  routesLayer = L.layerGroup().addTo(map);
}

function bindEvents() {
  document.getElementById("point-form").addEventListener("submit", addPoint);
  document.getElementById("clear-points").addEventListener("click", clearPoints);
  document.getElementById("optimize-button").addEventListener("click", optimizeRoutes);
}

async function addPoint(event) {
  event.preventDefault();
  const name = document.getElementById("point-name").value.trim();
  const address = document.getElementById("point-address").value.trim();
  const button = document.getElementById("add-point-button");

  if (!name || !address) {
    showMessage("Ingresa un nombre y una dirección, comuna o lugar.", true);
    return;
  }

  button.disabled = true;
  button.textContent = "Buscando ubicación…";
  showMessage(`Buscando “${address}”…`, false);

  try {
    const response = await fetch(`${API_BASE}/geocodificar?q=${encodeURIComponent(address)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "No se pudo encontrar ese lugar.");

    points.push({
      name,
      address: data.display_name || address,
      lat: Number(data.lat),
      lng: Number(data.lng)
    });

    document.getElementById("point-form").reset();
    renderPoints();
    renderMarkers();
    showMessage(`Ubicación encontrada: ${data.display_name || address}`, false);
  } catch (error) {
    showMessage(error.message || "Error al buscar la ubicación.", true);
  } finally {
    button.disabled = false;
    button.textContent = "Buscar y agregar punto";
  }
}

function removePoint(index) {
  points.splice(index, 1);
  lastResult = null;
  if (routesLayer) routesLayer.clearLayers();
  resetMetrics();
  document.getElementById("routes-results").textContent = "Ejecuta una optimización para ver los resultados.";
  renderPoints();
  renderMarkers();
}

function clearPoints() {
  points = [];
  lastResult = null;
  renderPoints();
  if (markersLayer) markersLayer.clearLayers();
  if (routesLayer) routesLayer.clearLayers();
  resetMetrics();
  document.getElementById("routes-results").textContent = "Ejecuta una optimización para ver los resultados.";
  showMessage("Lista de puntos limpiada.", false);
}

function renderPoints() {
  const list = document.getElementById("point-list");
  list.replaceChildren();

  if (points.length === 0) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = "Todavía no hay puntos.";
    list.appendChild(li);
    return;
  }

  points.forEach((point, index) => {
    const li = document.createElement("li");
    li.className = "point-item";

    const info = document.createElement("div");
    const label = document.createElement("span");
    label.textContent = `${index === 0 ? "DEPÓSITO" : `ENTREGA ${index}`} · ${point.name}`;
    const coords = document.createElement("small");
    coords.textContent = point.address || `${point.lat.toFixed(5)}, ${point.lng.toFixed(5)}`;
    info.append(label, coords);

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "remove-point";
    delBtn.setAttribute("aria-label", `Eliminar ${point.name}`);
    delBtn.textContent = "✕";
    delBtn.addEventListener("click", () => removePoint(index));

    li.append(info, delBtn);
    list.appendChild(li);
  });
}

function renderMarkers() {
  if (!map || !markersLayer) return;
  markersLayer.clearLayers();

  points.forEach((point, index) => {
    const isDepot = index === 0;
    const marker = L.circleMarker([point.lat, point.lng], {
      radius: isDepot ? 8 : 6,
      color: "#0b1220",
      weight: 2,
      fillColor: isDepot ? "#34d399" : "#40c4ff",
      fillOpacity: 0.95
    }).bindPopup(`${isDepot ? "Depósito" : "Entrega"}: ${escapeHtml(point.name)}`);
    markersLayer.addLayer(marker);
  });

  if (points.length) {
    const bounds = L.latLngBounds(points.map(p => [p.lat, p.lng]));
    map.fitBounds(bounds, { padding: [35, 35], maxZoom: 14 });
  }
}

async function checkApi() {
  const status = document.getElementById("api-status");
  try {
    const response = await fetch(`${API_BASE}/health`);
    if (!response.ok) throw new Error("API no disponible");
    const data = await response.json();
    status.textContent = data.mensaje || "API conectada";
    status.className = "status status-ok";
  } catch (error) {
    status.textContent = "API desconectada";
    status.className = "status status-error";
  }
}

async function optimizeRoutes() {
  if (points.length < 2) {
    showMessage("Debes agregar un depósito y al menos una entrega.", true);
    return;
  }

  const payload = {
    puntos: points,
    vehiculos: Number(document.getElementById("vehicles").value),
    capacidad: Number(document.getElementById("capacity").value),
    costo_fijo: Number(document.getElementById("fixed-cost").value),
    precio_combustible: Number(document.getElementById("fuel-price").value),
    rendimiento: Number(document.getElementById("efficiency").value),
    velocidad: Number(document.getElementById("speed").value)
  };

  const button = document.getElementById("optimize-button");
  button.disabled = true;
  button.textContent = "Optimizando…";
  showMessage("Calculando rutas. Espera un momento…", false);

  try {
    const response = await fetch(`${API_BASE}/optimizar`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await response.json();

    if (!response.ok) throw new Error(data.error || "No fue posible optimizar.");

    lastResult = data;
    renderResults(data);
    await drawOptimizedRoutes(data.rutas);
    await loadHistory();
    showMessage("Optimización completada correctamente.", false);
  } catch (error) {
    showMessage(error.message || "Error al conectar con el servidor.", true);
  } finally {
    button.disabled = false;
    button.textContent = "Optimizar rutas";
  }
}

function renderResults(data) {
  const r = data.resumen;
  document.getElementById("metric-distance").textContent = `${r.distancia_optimizada_km.toFixed(2)} km`;
  document.getElementById("metric-cost").textContent = money(r.costo_optimizado_clp);
  document.getElementById("metric-saving").textContent = money(r.ahorro_clp);
  document.getElementById("metric-saving-pct").textContent = `${r.ahorro_pct}% respecto al escenario inicial`;
  document.getElementById("metric-vehicles").textContent = r.vehiculos_utilizados;

  const container = document.getElementById("routes-results");
  container.replaceChildren();

  data.rutas.forEach(route => {
    const card = document.createElement("article");
    card.className = "route-card";

    const title = document.createElement("h3");
    title.textContent = `Vehículo ${route.vehiculo}`;

    const detail = document.createElement("p");
    detail.textContent = `${route.entregas} entregas · ${route.distancia_km} km · ${money(route.costo_clp)} · ${route.tiempo_min} min · Ocupación ${route.ocupacion_pct}%`;

    const order = document.createElement("p");
    order.className = "muted";
    const startName = route.puntos[0]?.name || "Depósito";
    order.textContent = `${route.puntos.map(p => p.name).join(" → ")} → ${startName}`;

    card.append(title, detail, order);
    container.appendChild(card);
  });
}

async function drawOptimizedRoutes(routes) {
  if (!map || !routesLayer) return;
  routesLayer.clearLayers();

  for (const route of routes) {
    const coords = route.puntos.map(p => [p.lat, p.lng]);
    if (coords.length < 2) continue;
    coords.push(coords[0]);

    const roadCoords = await getOsrmRoute(coords);
    const line = L.polyline(roadCoords || coords, {
      color: colorForVehicle(route.vehiculo),
      weight: 5,
      opacity: 0.85
    });
    routesLayer.addLayer(line);
  }

  const all = points.map(p => [p.lat, p.lng]);
  if (all.length) map.fitBounds(L.latLngBounds(all), { padding: [35, 35] });
}

async function getOsrmRoute(latLngs) {
  const coordinateString = latLngs.map(([lat, lng]) => `${lng},${lat}`).join(";");
  const url = `https://router.project-osrm.org/route/v1/driving/${coordinateString}?overview=full&geometries=geojson`;

  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error("OSRM no respondió");
    const data = await response.json();
    if (data.code !== "Ok" || !data.routes || !data.routes.length) throw new Error("Ruta vial no encontrada");
    return data.routes[0].geometry.coordinates.map(([lng, lat]) => [lat, lng]);
  } catch (error) {
    console.warn("Se dibujará una línea directa porque OSRM no está disponible:", error);
    return null;
  }
}

function colorForVehicle(number) {
  const colors = ["#40c4ff", "#a78bfa", "#34d399", "#fb923c", "#f472b6", "#facc15"];
  return colors[(number - 1) % colors.length];
}

async function loadHistory() {
  const container = document.getElementById("history-results");
  try {
    const response = await fetch(`${API_BASE}/historial`);
    if (!response.ok) throw new Error("No se pudo cargar el historial.");
    const rows = await response.json();

    if (!rows.length) {
      container.textContent = "Todavía no hay simulaciones guardadas.";
      return;
    }

    const table = document.createElement("table");
    table.innerHTML = "<thead><tr><th>Fecha</th><th>Puntos</th><th>Vehículos</th><th>Distancia optimizada</th><th>Ahorro</th></tr></thead>";
    const tbody = document.createElement("tbody");

    rows.forEach(row => {
      const tr = document.createElement("tr");
      [
        new Date(row.fecha).toLocaleString("es-CL"),
        row.puntos,
        row.vehiculos,
        `${Number(row.distancia_optimizada).toFixed(2)} km`,
        money(row.ahorro)
      ].forEach(value => {
        const td = document.createElement("td");
        td.textContent = value;
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });

    table.appendChild(tbody);
    container.replaceChildren(table);
  } catch (error) {
    container.textContent = error.message;
  }
}

function resetMetrics() {
  ["metric-distance", "metric-cost", "metric-saving", "metric-vehicles"].forEach(id => {
    document.getElementById(id).textContent = "—";
  });
  document.getElementById("metric-saving-pct").textContent = "—";
}

function money(value) {
  return new Intl.NumberFormat("es-CL", {
    style: "currency",
    currency: "CLP",
    maximumFractionDigits: 0
  }).format(Number(value) || 0);
}

function showMessage(message, isError) {
  const element = document.getElementById("message");
  element.textContent = message;
  element.className = isError ? "message error" : "message";
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, char => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  })[char]);
}
