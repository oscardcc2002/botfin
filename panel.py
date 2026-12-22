"""Panel SVG sin servicios externos. Solo representa observaciones guardadas."""
from datetime import date
from xml.sax.saxutils import escape
from informe import hora, posicion, eur, pct
from mercado import NOMBRES
from motor import INICIAL, total, caida

BLANCO, GRIS, VERDE, ROJO = "#F5F9FF", "#AEC0D4", "#63EDCA", "#FFA392"
COLORES = ("#A9BBD2", "#779FFF", "#C09AFF", "#FFD27D", "#62EAC8", "#65C5FA")


def dibujar(e, serie):
    v = total(e)
    filas = serie[-90:]
    d = ['<svg xmlns="http://www.w3.org/2000/svg" width="820" height="610" viewBox="0 0 820 610" role="img">',
         f'<title>Botfin · Simulación · {escape(eur(v))}</title>',
         '<desc>Valor del último ciclo de cada día registrado y composición actual en euros.</desc>',
         '<defs><linearGradient id="lienzo" x2="1" y2="1">'
         '<stop stop-color="#142941"/><stop offset="1" stop-color="#0B1426"/></linearGradient>'
         '<clipPath id="barra"><rect x="34" y="457" width="752" height="16" rx="8"/></clipPath></defs>',
         '<rect width="820" height="610" rx="24" fill="url(#lienzo)"/>',
         '<g font-family="Arial, Helvetica, sans-serif">']

    def txt(x, y, s, tam=16, color=GRIS, peso=400, lado="start"):
        d.append(f'<text x="{x}" y="{y}" text-anchor="{lado}" font-size="{tam}" '
                 f'font-weight="{peso}" fill="{color}">{escape(s)}</text>')

    def linea(x, y, x2, y2, color="#263C56", ancho=1):
        d.append(f'<path d="M{x} {y} L{x2} {y2}" stroke="{color}" stroke-width="{ancho}"/>')

    def punto(x, y, color, r=5):
        d.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>')

    def tono(x):
        return VERDE if x >= 0 else ROJO

    d.append(f'<path d="M35 42 V32 M44 42 V23 M53 42 V27" stroke="{VERDE}" stroke-width="5" stroke-linecap="round"/>')
    txt(68, 42, "BOTFIN", 21, BLANCO, 700)
    txt(170, 41, "SIMULACIÓN", 14, GRIS, 700)
    txt(786, 41, hora(e["actualizado"]) + "  Madrid", 16, GRIS, 400, "end")
    linea(34, 64, 786, 64)
    txt(34, 99, "Patrimonio", 18)
    txt(34, 147, eur(v), 43 if v < 100000 else 32, BLANCO, 700)
    delta = v - e["inicio_dia"]
    for x, nombre, resultado, valor in [
            (348, "Hoy", delta, delta / e["inicio_dia"]),
            (575, "Desde el inicio", v - INICIAL, v / INICIAL - 1)]:
        txt(x, 99, nombre, 18)
        txt(x, 131, eur(resultado, True), 24, tono(resultado), 700)
        txt(x, 156, pct(valor, True), 16, GRIS)
    linea(34, 181, 786, 181)
    txt(34, 214, "Evolución diaria", 21, BLANCO, 700)
    punto(503, 208, VERDE)
    txt(516, 214, "Botfin", 16)
    punto(628, 208, "#A89DFF")
    txt(641, 214, "Cesta fija", 16)
    fechas = [date.fromisoformat(f["fecha"]) for f in filas]
    valores = [float(f[k]) for f in filas for k in ("valor", "referencia") if f[k] != ""]
    alto, bajo = max(valores), min(valores)
    margen = max((alto - bajo) * .17, 1.)
    alto, bajo = alto + margen, bajo - margen
    ancho = max(1, (fechas[-1] - fechas[0]).days)
    for i in range(3):
        y = 247 + 54 * i
        linea(132, y, 778, y)
        txt(118, y + 5, eur(alto - (alto - bajo) * i / 2), 14, GRIS, 400, "end")
    for campo, color in (("referencia", "#A89DFF"), ("valor", VERDE)):
        trazo, anterior = [], None
        for f, fecha in zip(filas, fechas):
            if f[campo] == "":
                continue
            x = 138 + 634 * (fecha - fechas[0]).days / ancho
            y = 247 + 108 * (alto - float(f[campo])) / (alto - bajo)
            seguido = anterior and (fecha - anterior).days == 1
            trazo.append(f'{"L" if seguido else "M"}{x:.2f} {y:.2f}')
            if not seguido or fecha == fechas[-1] or len(fechas) < 12:
                punto(round(x, 2), round(y, 2), color, 5 if fecha == fechas[-1] else 3)
            anterior = fecha
        if trazo:
            d.append(f'<path d="{" ".join(trazo)}" stroke="{color}" fill="none" stroke-width="3" stroke-linejoin="round"/>')
    txt(138, 383, f"{fechas[0]:%d/%m}", 15, GRIS, 400, "middle")
    if len(filas) == 1:
        txt(460, 292, "Primera observación", 18, BLANCO, 700, "middle")
        txt(460, 324, "La curva se formará con cada nuevo día.", 16, GRIS, 400, "middle")
    else:
        txt(778, 383, f"{fechas[-1]:%d/%m}", 15, GRIS, 400, "end")
        txt(458, 383, f"{len(filas)} días registrados", 15, GRIS, 400, "middle")
    linea(34, 405, 786, 405)
    txt(34, 439, "Distribución", 21, BLANCO, 700)
    txt(786, 439, "Caída desde el máximo   " + pct(caida(e)), 16, GRIS, 400, "end")
    orden = ["Efectivo", "S&P 500", "MSCI World"] + list(NOMBRES[:3])
    x = 34
    for i, n in enumerate(orden):
        valor = e["efectivo"] if not i else (posicion(e, n) if n in e["pos"] else 0)
        color = COLORES[0 if not i else NOMBRES.index(n) + 1]
        ancho = valor / v * 752
        if ancho:
            d.append(f'<rect x="{x:.3f}" y="457" width="{ancho:.3f}" height="16" fill="{color}" clip-path="url(#barra)"/>')
        x += ancho
        cx, cy = 40 + (i % 3) * 258, 502 + i // 3 * 32
        punto(cx, cy - 5, color if valor else "#52637D")
        txt(cx + 13, cy, n, 16, BLANCO if valor else GRIS)
        txt(cx + 223, cy, pct(valor / v), 16, BLANCO if valor else GRIS, 700, "end")
    linea(34, 554, 786, 554)
    aviso = "Detenido" if e["parado"] else ("Datos parciales" if e["fallos"] else "Activo")
    punto(40, 578, VERDE if aviso == "Activo" else ROJO)
    txt(54, 584, aviso, 16, BLANCO, 700)
    txt(786, 584, f'{len(NOMBRES)-len(e["fallos"])} de 5 precios válidos   ·   Saldo virtual', 16, GRIS, 400, "end")
    return "\n".join(d + ["</g></svg>", ""])
