"""Consultas y avisos en español. Toda la presentación se calcula sobre el estado guardado."""
from datetime import datetime
import math
from mercado import UTC, MADRID, ACTIVOS, NOMBRES
from motor import INICIAL, MARGEN, total, caida, comparativa


def num(x, signo=False, dec=2):
    if abs(x) < .5 * 10**(-dec):
        x = 0.
    return format(x, ("+" if signo else "") + f",.{dec}f").translate(str.maketrans(".,", ",."))


def eur(x, signo=False):
    return num(x, signo) + " €"


def pct(x, signo=False):
    return num(x * 100, signo) + " %"


def hora(iso):
    return datetime.fromisoformat(iso).astimezone(MADRID).strftime("%d/%m/%Y · %H:%M")


def estado(e):
    if e["parado"]:
        return "DETENIDO" if not e["pos"] else "DETENIDO · quedan ventas pendientes"
    return "Datos parciales" if e["fallos"] else "Activo"


def variacion(e):
    delta = total(e) - e["inicio_dia"]
    return f"{eur(delta, True)} ({pct(delta / e['inicio_dia'], True)})"


def posicion(e, n):
    q = e["pos"][n]
    return q["u"] * q["precio"]


def desde_entrada(e, n):
    q = e["pos"][n]
    if not q.get("base"):
        return "sin base de coste"
    return eur(posicion(e, n) - q["base"], True) + (" aprox." if q.get("estimada") else "")


def balance(e):
    capital = total(e)
    return [f"Patrimonio · {eur(capital)}", f"Hoy · {variacion(e)}",
            f"Acumulado · {eur(capital - INICIAL, True)} ({pct(capital / INICIAL - 1, True)})"]


def estadisticas(historial):
    ventas = [float(h["resultado_neto"]) for h in historial
              if h["accion"] == "VENTA" and h.get("resultado_neto")]
    aciertos = sum(x > 0 for x in ventas)
    base = len(ventas)
    tasa = pct(aciertos / base) if base else "sin ventas con resultado"
    costes = math.fsum(float(h["coste"]) for h in historial if h.get("coste"))
    return [f"Movimientos · {len(historial)}", f"Ventas con resultado · {base}",
            f"Aciertos · {tasa}", f"Resultado realizado registrado · {eur(math.fsum(ventas), True)}",
            f"Costes registrados en v2 · {eur(costes)}"]


def referencias(e):
    comp = comparativa(e)
    if not comp:
        return ["Comparación pendiente de una sesión con los cinco mercados disponibles."]
    return [f"Desde {hora(e['comparacion']['fecha'])}"] + [
        f"{nombre} · {pct(valor, True)}" for nombre, valor in comp.items()]


def ficha(e, n):
    m = e["mercado"].get(n)
    if n in e["fallos"]:
        previo = f" · último {eur(m['precio'])}" if m else ""
        return f"⚠️ {n} · {e['fallos'][n]}{previo}"
    abierto = "abierto" if m["abierto"] else "fuera de sesión"
    return f"{n} · {eur(m['precio'])} · {abierto}\n{m['fuente']} · {hora(m['hora'])}"


def encabezado(e, titulo):
    return [f"{titulo}  |  Botfin · Simulación", f"{hora(e['actualizado'])} · Madrid", ""]


def tendencia(e, n):
    q = e["mercado"].get(n)
    if n in e["fallos"] or not q or q["distancia"] is None:
        return "Sin señal válida"
    dif = q["distancia"]
    sentido = "Neutral" if abs(dif) <= MARGEN + 1e-12 else ("Alcista" if dif > 0 else "Bajista")
    return f"{sentido} · {pct(dif, True)}"


def periodo(fila):
    return " – ".join(datetime.fromisoformat(fila[k]).strftime("%d/%m/%y") for k in ("desde", "hasta"))


def respuesta(cmd, e, historial):
    lineas = []
    if cmd == "cartera":
        lineas = encabezado(e, "💼 Cartera") + balance(e) + [
            f"Efectivo · {eur(e['efectivo'])}", "", "Posiciones abiertas"]
        for n in e["pos"]:
            v = posicion(e, n)
            lineas.append(f"{n} · {eur(v)} ({pct(v / total(e))})\nDesde entrada · {desde_entrada(e, n)}")
        if not e["pos"]:
            lineas.append("Todo el saldo está en efectivo.")
    elif cmd == "rendimiento":
        lineas = encabezado(e, "📈 Rendimiento") + balance(e) + [
            f"Máximo registrado · {eur(e['maximo'])}",
            f"Caída desde el máximo · {pct(caida(e))}",
            f"Mayor caída observada en v2 · {pct(e['caida_max'])}", "",
            *estadisticas(historial), "", *referencias(e)]
    elif cmd == "mercados":
        lineas = encabezado(e, "📊 Precios en euros") + [ficha(e, n) for n in NOMBRES]
    elif cmd == "estrategia":
        lineas = encabezado(e, "🧭 Estrategia") + [
            "Diferencia entre la media corta y la larga. Dentro de ±0,50 % se mantiene la posición.", ""]
        for n in NOMBRES:
            q = e["mercado"].get(n)
            modelo = "/".join(map(str, e["modelos"].get(n, [])))
            cierre = f" · {q['cierre']}" if q and n not in e["fallos"] else ""
            lineas.append(f"{n} {modelo}{cierre}\n{tendencia(e,n)}")
        lineas.append("\nSeñal calculada con cierres diarios. Se aplican además los límites de riesgo y horario.")
    elif cmd == "evaluacion":
        lineas = encabezado(e, "🔍 Ensayo histórico") + [
            "180 intervalos por activo. Compara la estrategia de medias con comprar y mantener, con costes.", ""]
        for n in NOMBRES:
            r = e["estudios"].get(n)
            if not r:
                lineas.append(f"{n} · pendiente")
                continue
            lineas += [f"{n} · {periodo(r)}",
                       f"Medias {pct(r['tendencia'], True)} · Mantener {pct(r['mantener'], True)}",
                       f"Mayor caída de medias {pct(r['caida'])} · {r['movimientos']} movimientos", ""]
        lineas.append("Estudio por separado, con revisión cada 30 sesiones. El rendimiento de tu cartera se consulta en /rendimiento.")
    elif cmd == "operaciones":
        lineas = encabezado(e, "🧾 Últimos movimientos")
        for h in reversed(historial[-6:]):
            f = datetime.strptime(h["fecha"], "%Y-%m-%d %H:%M UTC")
            f = f.replace(tzinfo=UTC)
            lineas.append(f"{f.astimezone(MADRID):%d/%m %H:%M} · {h['accion']} {h['activo']} a {eur(float(h['precio']))}")
            if h.get("resultado_neto"):
                lineas.append(f"Resultado · {eur(float(h['resultado_neto']), True)}")
        if not historial:
            lineas.append("Aún no se han simulado operaciones.")
    elif cmd == "estado":
        lineas = encabezado(e, "🩺 Estado") + [
            estado(e), f"Precios válidos · {len(NOMBRES) - len(e['fallos'])}/{len(NOMBRES)}",
            f"Caída actual · {pct(caida(e))} de 20 %", "",
            "Medias por activo (cierres diarios)"]
        for nombre in NOMBRES:
            modelo = e["modelos"].get(nombre)
            valor = "/".join(map(str, modelo)) if modelo else "pendiente"
            lineas.append(f"{nombre} · {valor}")
        if e["pendientes"]:
            lineas.append("Venta pendiente · " + ", ".join(e["pendientes"]))
    else:
        n = len([h for h in historial if h["fecha"] and
                 fecha_madrid(h["fecha"]) == e["fecha"]])
        lineas = encabezado(e, "📅 Resumen diario") + balance(e) + [
            f"Efectivo · {eur(e['efectivo'])}", f"Operaciones hoy · {n}",
            f"Caída desde máximo · {pct(caida(e))}", "",
            *[f"{a} · {eur(posicion(e, a))}" for a in e["pos"]], "", *referencias(e)]
    if cmd != "estado":
        lineas.append("\n" + estado(e))
    if e["fallos"]:
        lineas.append("⚠️ Valoración parcial. Se conserva el último precio disponible para " +
                      ", ".join(e["fallos"]) + ".")
    return "\n".join(lineas)


def fecha_madrid(valor):
    return datetime.strptime(valor, "%Y-%m-%d %H:%M UTC").replace(
        tzinfo=UTC).astimezone(MADRID).date().isoformat()


def avisos(antes, e, ops):
    nuevos = []
    if not antes["parado"] and e["parado"]:
        pendientes = ", ".join(e["pendientes"]) or "ninguna"
        nuevos.append(f"🛑 Protección activada · caída de al menos el 20 %.\n"
                      f"Compras suspendidas. Ventas pendientes · {pendientes}.")
    for h in ops:
        texto = (f"{'🟢' if h['accion']=='COMPRA' else '🟠'} {h['accion']} · {h['activo']}\n"
                 f"Precio · {eur(float(h['precio']))}  |  Importe · {eur(float(h['importe_bruto']))}\n"
                 f"Coste · {eur(float(h['coste']))}  |  {h['motivo']}")
        if h["resultado_neto"]:
            texto += f"\nResultado neto · {eur(float(h['resultado_neto']), True)}"
        nuevos.append(texto)
    previos = set(antes.get("fallos", {}))
    errores = set(e["fallos"])
    for n in sorted(errores - previos):
        nuevos.append(f"⚠️ {n} · {e['fallos'][n]}. Operativa en pausa para este activo.")
    if previos - errores:
        nuevos.append("✅ Precios recuperados · " + ", ".join(sorted(previos - errores)))
    if not nuevos:
        return []
    return ["\n".join(encabezado(e, "🔔 Actividad")) + "\n\n".join(nuevos) +
            f"\n\nValor simulado · {eur(total(e))}" + (" (parcial)" if errores else "")]


def markdown(e, historial):
    v = total(e)
    lines = ["# Botfin · Cartera virtual", "",
             f"**{estado(e)}** · {hora(e['actualizado'])} (Madrid) · EUR", "",
             "![Evolución y distribución de la cartera](panel.svg)", "",
             f"**{eur(v)}** · Hoy {variacion(e)} · Desde el inicio {pct(v/INICIAL-1, True)}", "",
             f"Efectivo **{eur(e['efectivo'])}** · Invertido **{eur(v-e['efectivo'])}** · "
             f"Máximo **{eur(e['maximo'])}**", ""]
    if e["parado"]:
        lines += ["> 🛑 Se ha activado la protección. Compras bloqueadas. "
                  "Ventas pendientes — " + (", ".join(e["pendientes"]) or "ninguna"), ""]
    if e["fallos"]:
        lines += ["> ⚠️ Valoración parcial con el último precio válido. "
                  "No se simulan operaciones en los activos afectados.", ""]
        lines += [f"- ERROR · {n} · {msg}" for n, msg in e["fallos"].items()] + [""]
    lines += ["## Distribución", "", "| Activo | Valor | Peso | Desde la entrada |",
              "|:--|--:|--:|--:|"]
    for a in ACTIVOS:
        n = a.nombre
        vpos = posicion(e, n) if n in e["pos"] else 0
        lines.append(f"| {n} | {eur(vpos)} | {pct(vpos/v)} | "
                     f"{desde_entrada(e,n) if vpos else '—'} |")
    lines += ["", "## Cotizaciones", "", "| Activo | Precio y hora de Madrid | Estado | Medias | Tendencia |",
              "|:--|:--|:--|--:|:--|"]
    for n in NOMBRES:
        q = e["mercado"].get(n)
        p = f"{eur(q['precio'])} · {hora(q['hora'])} · {q['fuente']}" if q else "—"
        medias = "/".join(map(str,e["modelos"].get(n, [])))
        if n in e["fallos"]:
            modo = "Sin datos válidos"
        elif not q["abierto"]:
            modo = "Fuera de sesión"
        elif e["parado"]:
            modo = "Detenido"
        else:
            modo = "En cartera" if n in e["pos"] else "Sin posición"
        lines.append(f"| {n} | {p} | {modo} | {medias} | {tendencia(e,n)} |")
    lines += ["", "## Rendimiento", ""] + [
        "- " + x for x in estadisticas(historial) + [
            f"Caída actual · {pct(caida(e))}", f"Mayor caída observada en v2 · {pct(e['caida_max'])}"]]
    lines += ["", "### Comparación desde el mismo momento", ""]
    lines += ["- " + x for x in referencias(e)]
    lines += ["", "## Ensayo histórico por activo", "",
              "180 intervalos entre cierres, con comisiones de entrada y salida. Las fechas varían según el mercado. "
              "Los resultados de la cartera aparecen arriba.", "",
              "| Activo | Periodo | Medias | Mantener | Mayor caída de medias | Movimientos |",
              "|:--|:--|--:|--:|--:|--:|"]
    for n in NOMBRES:
        r = e["estudios"].get(n)
        if r:
            lines.append(f"| {n} | {periodo(r)} | {pct(r['tendencia'],True)} | {pct(r['mantener'],True)} | "
                         f"{pct(r['caida'])} | {r['movimientos']} |")
        else:
            lines.append(f"| {n} | Datos pendientes | — | — | — | — |")
    lines += ["", "El ensayo revisa las medias cada 30 sesiones usando solo datos anteriores a cada bloque. "
              "No reproduce la asignación conjunta ni la protección global. [Método y límites](README.md#ensayo-histórico)."]
    lines += ["", "## Últimos movimientos", "", "| Hora de Madrid | Movimiento | Precio | Resultado |",
              "|:--|:--|--:|--:|"]
    for h in reversed(historial[-8:]):
        f = datetime.strptime(h["fecha"], "%Y-%m-%d %H:%M UTC").replace(tzinfo=UTC)
        pnl = eur(float(h["resultado_neto"]), True) if h.get("resultado_neto") else "—"
        lines.append(f"| {f.astimezone(MADRID):%d/%m %H:%M} | {h['accion']} · {h['activo']} | "
                     f"{eur(float(h['precio']))} | {pnl} |")
    lines += ["", "[Historial completo](historial.csv) · [Evolución diaria](evolucion.csv) · "
              "[Guía de uso](README.md)", "",
              "Capital ficticio. Los precios pueden llegar con retraso. El resultado abierto no descuenta una futura venta.", ""]
    return "\n".join(lines)
