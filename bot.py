"""Bot SIMULADO: dinero ficticio, precios reales. No envía órdenes."""
import datetime as dt, json, os, time, urllib.parse, urllib.request
from pathlib import Path

ACTIVOS = [  # id, tipo, símbolo, peso máximo
    ("Bitcoin", "cripto", "BTCEUR", .10), ("Ethereum", "cripto", "ETHEUR", .10),
    ("Solana", "cripto", "SOLEUR", .10), ("S&P 500", "fondo", "SXR8.DE", .35),
    ("MSCI World", "fondo", "EUNL.DE", .35)]
INICIAL, COSTE, MAX_CAIDA, MARGEN, ENTRENO, PRUEBA = 1000.0, .0015, .20, .005, 730, 180
BIN = "https://data-api.binance.vision/api/v3/"
YF = "https://query1.finance.yahoo.com/v8/finance/chart/"
CARTERA, HISTORIAL = Path("cartera.json"), Path("historial.csv")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def datos(tipo, s):
    """Devuelve (cierres de días terminados, precio actual, mercado abierto)."""
    if tipo == "cripto":
        velas = get(f"{BIN}klines?symbol={s}&interval=1d&limit=1000")
        cierres = [float(v[4]) for v in velas if v[6] < time.time() * 1000]
        return cierres, float(get(f"{BIN}ticker/price?symbol={s}")["price"]), True
    r = get(f"{YF}{s}?range=5y&interval=1d")["chart"]["result"][0]
    hoy = dt.datetime.now(dt.timezone.utc).date()
    cierres = [c for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"])
               if c and dt.datetime.fromtimestamp(t, dt.timezone.utc).date() < hoy]
    m = get(f"{YF}{s}?range=1d&interval=5m")["chart"]["result"][0]["meta"]
    return cierres, m["regularMarketPrice"], time.time() - m["regularMarketTime"] < 1800


def senal(p, i, modelo, anterior):
    c, l = modelo
    if i + 1 < l:
        return 0
    a, b = sum(p[i-c+1:i+1]) / c, sum(p[i-l+1:i+1]) / l
    return 1 if a > b * (1 + MARGEN) else 0 if a < b * (1 - MARGEN) else anterior


def nota(p, ini, fin, modelo):
    valor, maximo, caida, pos = 1.0, 1.0, 0.0, 0
    for i in range(ini, fin - 1):
        n = senal(p, i, modelo, pos)
        valor *= 1 - COSTE * abs(n - pos)
        pos = n
        valor *= 1 + pos * (p[i+1] / p[i] - 1)
        maximo = max(maximo, valor)
        caida = max(caida, 1 - valor / maximo)
    return valor - 1 - caida


def entrenar(p, actual):
    corte = len(p) - PRUEBA
    opciones = [(c, l) for c in (5, 10, 20, 30) for l in (50, 100, 150, 200)]
    mejor = max(opciones, key=lambda m: nota(p, max(0, corte - ENTRENO), corte, m))
    return list(mejor) if nota(p, corte, len(p), mejor) > nota(p, corte, len(p), actual) + .02 else actual


def avisar(texto):
    token, chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return
    cuerpo = urllib.parse.urlencode({"chat_id": chat, "text": texto}).encode()
    try:
        urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", cuerpo, timeout=20)
    except Exception as x:
        print("No se pudo avisar por Telegram:", type(x).__name__)


def main():
    e = json.loads(CARTERA.read_text()) if CARTERA.exists() else {
        "efectivo": INICIAL, "maximo": INICIAL, "parado": False, "pos": {}, "modelos": {}, "dia": {}}
    total = lambda: e["efectivo"] + sum(q["u"] * q["precio"] for q in e["pos"].values())
    hoy, fallos, ops = dt.date.today().isoformat(), [], []
    for nombre, tipo, simbolo, peso in ACTIVOS:
        try:
            p, precio, abierto = datos(tipo, simbolo)
            if len(p) < 400:
                raise ValueError("faltan datos")
            if e["dia"].get(nombre) != hoy:          # reentreno una vez al día
                e["modelos"][nombre] = entrenar(p, e["modelos"].get(nombre, [20, 100]))
                e["dia"][nombre] = hoy
            q = e["pos"].get(nombre)
            if q:
                q["precio"] = precio
            vivo = p + [precio]
            s = 0 if e["parado"] else senal(vivo, len(vivo) - 1, e["modelos"][nombre], 1 if q else 0)
            accion = None
            if abierto and s and not q:
                importe = min(total() * peso, e["efectivo"])
                if importe > 1:
                    e["pos"][nombre] = {"u": importe * (1 - COSTE) / precio, "precio": precio}
                    e["efectivo"] -= importe
                    accion = "COMPRA"
            elif abierto and not s and q:
                e["efectivo"] += q["u"] * precio * (1 - COSTE)
                del e["pos"][nombre]
                accion = "VENTA"
            if accion:
                ops.append((accion, nombre, precio))
        except Exception as x:
            fallos.append(f"{nombre}: {x}")

    valor = total()
    e["maximo"] = max(e["maximo"], valor)
    if not e["parado"] and 1 - valor / e["maximo"] >= MAX_CAIDA:
        e["parado"] = True
        avisar("Bot detenido: caída del 20 %. Venderá lo que tenga.")
    CARTERA.write_text(json.dumps(e, indent=2))

    ahora = f"{dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC"
    for accion, nombre, precio in ops:
        nuevo = not HISTORIAL.exists()
        with HISTORIAL.open("a", encoding="utf-8") as f:
            if nuevo:
                f.write("fecha,accion,activo,precio,cartera\n")
            f.write(f"{ahora},{accion},{nombre},{precio:.2f},{valor:.2f}\n")
        avisar(f"{accion} (ficticia) {nombre} a {precio:.2f} €\nCartera: {valor:.2f} €")

    resumen = [f"# Cartera ficticia: {valor:.2f} € ({valor / INICIAL - 1:+.1%})",
               f"Actualizado: {ahora}", f"Efectivo: {e['efectivo']:.2f} €"]
    resumen += [f"- {n}: {q['u'] * q['precio']:.2f} €" for n, q in e["pos"].items()]
    resumen += [f"- ERROR {f}" for f in fallos]
    Path("RESUMEN.md").write_text("\n\n".join(resumen) + "\n", encoding="utf-8")
    print("\n".join(resumen))
    if len(fallos) == len(ACTIVOS):
        raise SystemExit("Ningún activo disponible")


if __name__ == "__main__":
    main()
