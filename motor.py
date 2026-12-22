"""Motor contable de la simulación. No contiene conectores de órdenes."""
from copy import deepcopy
from datetime import datetime
import math
from mercado import ACTIVOS, NOMBRES, UTC, MADRID

INICIAL, COSTE, MAX_CAIDA = 1000., .0015, .20
MARGEN, ENTRENO, VALIDACION = .005, 730, 180
MODELOS = [(c, l) for c in (5, 10, 20, 30) for l in (50, 100, 150, 200)]
COLUMNAS = ("fecha", "accion", "activo", "precio", "cartera", "unidades",
            "importe_bruto", "coste", "resultado_neto", "motivo")
SERIE = ("fecha", "valor", "efectivo", "perdida_desde_maximo_pct", "referencia",
         "sp500", "msci_world", "datos_completos")
REFERENCIAS = ("Cesta fija", "S&P 500", "MSCI World")


def nueva():
    return dict(efectivo=INICIAL, maximo=INICIAL, parado=False, pos={}, modelos={}, dia={})


def total(e):
    return math.fsum([e["efectivo"]] + [q["u"] * q["precio"] for q in e["pos"].values()])


def comprobar(e):
    def positivo(n):
        return type(n) in (float, int) and math.isfinite(n) and n > 0
    if not (positivo(e["maximo"]) and type(e["efectivo"]) in (int, float)
            and (positivo(e["efectivo"]) or e["efectivo"] == 0)
            and type(e["parado"]) is bool):
        raise ValueError("Saldos o estado inválidos")
    if set(e["pos"]) - set(NOMBRES):
        raise ValueError("Activo desconocido en la cartera")
    for q in e["pos"].values():
        if not (positivo(q["u"]) and positivo(q["precio"])
                and (q.get("base") is None or positivo(q["base"]))):
            raise ValueError("Posición inválida")
    for m in e["modelos"].values():
        if tuple(m) not in MODELOS:
            raise ValueError("Medias desconocidas")
    if not positivo(total(e)):
        raise ValueError("Patrimonio inválido")


def migrar(e, historial):
    """Recuperar el coste de las posiciones del formato original, si se conoce la entrada."""
    comprobar(e)
    for nombre, q in e["pos"].items():
        if "base" in q:
            continue
        ultima = next((h for h in reversed(historial) if h["activo"] == nombre), None)
        q["base"] = None
        if ultima and ultima["accion"] == "COMPRA":
            q["base"] = round(q["u"] * float(ultima["precio"]) / (1 - COSTE), 2)
            q["entrada"] = ultima["fecha"]
            q["estimada"] = True
    e["version"] = 2
    e.setdefault("mercado", {})
    e.setdefault("caida_max", 0.)
    e.setdefault("fallos", {})
    e.setdefault("sesiones", {})
    e.setdefault("estudios", {})
    e.setdefault("dia", {})


def distancia(p, i, modelo):
    c, l = modelo
    if i < l:
        return None
    corta, larga = sum(p[i-c:i]) / c, sum(p[i-l:i]) / l
    return corta / larga - 1


def evaluar(p, i, modelo, estado):
    """Medias sobre observaciones ya cerradas, con banda para evitar cambios espurios."""
    diferencia = distancia(p, i, modelo)
    if diferencia is None:
        return estado
    if diferencia > MARGEN + 1e-12:
        return 1
    if diferencia < -MARGEN - 1e-12:
        return 0
    return estado


def nota(p, inicio, fin, modelo):
    valor = pico = 1.
    caida = pos = 0
    for i in range(inicio, fin - 1):
        # En el cierre i se ejecuta la decisión tomada con datos hasta i-1.
        objetivo = evaluar(p, i, modelo, pos)
        if objetivo != pos:
            valor *= 1 - COSTE
        pos = objetivo
        if pos:
            valor *= p[i+1] / p[i]
        pico = max(pico, valor)
        caida = max(caida, 1 - valor / pico)
    return valor - 1 - caida


def entrenar(p, actual):
    corte = len(p) - VALIDACION
    inicio = max(200, corte - ENTRENO)
    if corte - inicio < 180:
        return actual
    mejor = max(MODELOS, key=lambda m: nota(p, inicio, corte, m))
    if nota(p, corte, len(p), mejor) > nota(p, corte, len(p), actual) + .02:
        return list(mejor)
    return actual


def estudio(q):
    """Ensayo independiente de 180 intervalos. Solo se usa el pasado de cada bloque."""
    p, fechas = q.cierres, q.fechas
    inicio = len(p) - 181
    if inicio < 200 + 180 + VALIDACION or len(fechas) != len(p):
        return None
    modelo, pos, movimientos = [20, 100], 0, 0
    valor = maximo = 1.
    peor = 0.
    for i in range(inicio, len(p) - 1):
        if (i - inicio) % 30 == 0:
            modelo = entrenar(p[:i], modelo)
        objetivo = evaluar(p, i, modelo, pos)
        if objetivo != pos:
            valor *= 1 - COSTE
            movimientos += 1
        pos = objetivo
        if pos:
            valor *= p[i+1] / p[i]
        if i == len(p) - 2 and pos:
            valor *= 1 - COSTE
            movimientos += 1
        maximo = max(maximo, valor)
        peor = max(peor, 1 - valor / maximo)
    mantener = p[-1] / p[inicio] * (1 - COSTE) ** 2
    return dict(desde=fechas[inicio].isoformat(), hasta=fechas[-1].isoformat(),
                tendencia=valor - 1, mantener=mantener - 1, caida=peor, movimientos=movimientos)


def comparativa(e):
    """Rentabilidades desde la primera instantánea compartida, sin reconstruir el pasado."""
    ref = e.get("comparacion")
    if not ref:
        return {}
    factores = {n: (1 - COSTE) * e["mercado"][n]["precio"] / ref["precios"][n]
                for n in NOMBRES}
    cesta = sum(factores[a.nombre] * a.peso for a in ACTIVOS)
    return {"Botfin": total(e) / ref["valor"] - 1, "Cesta fija": cesta - 1,
            "S&P 500": factores["S&P 500"] - 1, "MSCI World": factores["MSCI World"] - 1}


def caida(e):
    return max(0., 1 - total(e) / e["maximo"])


def riesgo(e):
    e["maximo"] = max(e["maximo"], total(e))
    e["caida_max"] = max(caida(e), e["caida_max"])
    if total(e) <= (1 - MAX_CAIDA) * e["maximo"]:
        e["parado"] = True
    return e["parado"]


def simular(estado, historial, cotizaciones, fallos, ahora):
    """Una instantánea, una decisión por sesión y límites de riesgo en cada ciclo."""
    e = deepcopy(estado)
    migrar(e, historial)
    if set(cotizaciones) & set(fallos) or (set(cotizaciones) | set(fallos)) != set(NOMBRES):
        raise ValueError("Instantánea incompleta")
    hoy = ahora.astimezone(MADRID).date().isoformat()
    fecha = ahora.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    if e.get("actualizado") and datetime.fromisoformat(e["actualizado"]) > ahora:
        raise ValueError("Instantánea anterior al último estado")
    if e.get("fecha") != hoy:
        e["inicio_dia"] = total(e)
        if not e.get("fecha") and historial and historial[0]["fecha"][:10] == hoy:
            e["inicio_dia"] = INICIAL
        e["fecha"] = hoy
    e["actualizado"] = ahora.isoformat()
    e["fallos"] = dict(sorted(fallos.items()))
    ops, senales = [], {}
    for nombre in NOMBRES:
        q = cotizaciones.get(nombre)
        if not q:
            continue
        previo = e["mercado"].get(nombre, {})
        if not math.isfinite(q.precio) or q.precio <= 0:
            e["fallos"][nombre] = "precio inválido"
            continue
        if ((previo.get("hora") and datetime.fromisoformat(previo["hora"]) > q.instante)
                or previo.get("cierre", "") > q.sesion.isoformat()):
            e["fallos"][nombre] = "retroceso en la hora del precio"
            continue
        en_cartera = nombre in e["pos"]
        if en_cartera:
            e["pos"][nombre]["precio"] = q.precio
        sesion = q.sesion.isoformat()
        modelo = e["modelos"].get(nombre, [20, 100])
        if e["sesiones"].get(nombre) != sesion or "distancia" not in previo:
            modelo = entrenar(q.cierres, modelo)
            e["modelos"][nombre] = modelo
            e["sesiones"][nombre] = sesion
            e["dia"][nombre] = hoy
            objetivo = evaluar(q.cierres, len(q.cierres), modelo, int(en_cartera))
            diferencia = distancia(q.cierres, len(q.cierres), modelo)
            e["estudios"][nombre] = estudio(q)
        else:
            objetivo, diferencia = previo["objetivo"], previo["distancia"]
        e["mercado"][nombre] = dict(precio=q.precio, hora=q.instante.isoformat(), fuente=q.fuente,
                                    abierto=q.abierta, objetivo=objetivo, cierre=sesion, distancia=diferencia)
        if q.abierta:
            senales[nombre] = objetivo

    if "comparacion" not in e and len(senales) == len(ACTIVOS):
        e["comparacion"] = dict(fecha=ahora.isoformat(), valor=total(e),
                                precios={n: e["mercado"][n]["precio"] for n in NOMBRES})
    riesgo(e)

    def anotar(n, accion, u, bruto, motivo, resultado=None):
        ops.append(dict(fecha=fecha, accion=accion, activo=n,
                        precio=f'{e["mercado"][n]["precio"]:.6f}', cartera=f"{total(e):.2f}",
                        unidades=f"{u:.12f}", importe_bruto=f"{bruto:.6f}",
                        coste=f"{bruto*COSTE:.6f}", motivo=motivo,
                        resultado_neto="" if resultado is None else f"{resultado:.6f}"))

    def vender(n, motivo):
        q = e["pos"].pop(n)
        bruto = q["u"] * q["precio"]
        neto = bruto * (1 - COSTE)
        e["efectivo"] += neto
        pnl = neto - q["base"] if q["base"] is not None else None
        anotar(n, "VENTA", q["u"], bruto, motivo, pnl)

    # La liquidez de todas las ventas cuenta antes de dimensionar compras.
    for n in list(e["pos"]):
        if not e["parado"] and senales.get(n) == 0:
            vender(n, "Tendencia")
            riesgo(e)
    # No abrir riesgo al desconocer el valor de una posición.
    if not e["parado"] and not set(e["pos"]).intersection(e["fallos"]):
        disponible = total(e)
        for a in ACTIVOS:
            n = a.nombre
            if n in e["pos"] or not senales.get(n):
                continue
            importe = min(disponible * a.peso, e["efectivo"])
            if importe <= 1 or total(e) - importe * COSTE <= e["maximo"] * (1 - MAX_CAIDA):
                continue
            precio = e["mercado"][n]["precio"]
            u = importe * (1 - COSTE) / precio
            e["pos"][n] = dict(u=u, precio=precio, base=importe, entrada=fecha)
            e["efectivo"] -= importe
            anotar(n, "COMPRA", u, importe, "Tendencia")
            if riesgo(e):
                break
    if e["parado"]:
        for n in list(e["pos"]):
            if n in senales:
                vender(n, "Protección del 20 %")
        riesgo(e)
    e["pendientes"] = list(e["pos"]) if e["parado"] else []
    comprobar(e)
    return e, ops


def punto(e):
    comp = comparativa(e)
    return dict(zip(SERIE, [
        e["fecha"], f"{total(e):.4f}", f'{e["efectivo"]:.4f}', f"{100 * caida(e):.4f}",
        *([f'{e["comparacion"]["valor"]*(1 + comp[n]):.4f}' for n in REFERENCIAS]
          if comp else ["", "", ""]),
        "no" if e["fallos"] else "sí"
    ], strict=True))
