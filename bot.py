"""Ciclo del simulador y envío de avisos. Nunca envía órdenes a un mercado."""
import csv
from datetime import datetime
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time

from canal import Canal, ErrorCanal
from mercado import instantanea, UTC, MADRID, NOMBRES
from motor import COLUMNAS, SERIE, comprobar, simular, punto, total
from informe import avisos, eur, markdown, respuesta
from panel import dibujar
from instantaneas import ARCHIVO, exportar, leer_verificador

CARTERA, HISTORIAL = Path("cartera.json"), Path("historial.csv")
SERIES, COLA = Path("evolucion.csv"), Path("avisos.json")
HORA_INFORME = 21


def leer_json(ruta):
    return json.loads(ruta.read_text(encoding="utf-8"))


def a_json(valor):
    return json.dumps(valor, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def filas(ruta, columnas):
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        lector = csv.DictReader(f)
        permitidas = [columnas]
        if columnas == COLUMNAS:
            permitidas.append(COLUMNAS[:5])
        if tuple(lector.fieldnames or []) not in permitidas:
            raise ValueError(f"Cabecera inesperada en {ruta}")
        datos = list(lector)
        if any(None in fila or None in fila.values() for fila in datos):
            raise ValueError(f"Fila incompleta en {ruta}")
        return datos


def a_csv(datos, columnas):
    texto = io.StringIO(newline="")
    writer = csv.DictWriter(texto, fieldnames=columnas, lineterminator="\n")
    writer.writeheader()
    writer.writerows(datos)
    return texto.getvalue()


def guardar(archivos):
    """Preparar todos los temporales antes de sustituir ningún archivo."""
    temporales = {}
    try:
        for destino, contenido in archivos.items():
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                             dir=destino.parent, delete=False) as f:
                temporales[destino] = Path(f.name)
                f.write(contenido)
        for destino, temporal in temporales.items():
            os.replace(temporal, destino)
    finally:
        for temporal in temporales.values():
            temporal.unlink(missing_ok=True)


def ciclo(ahora=None, obtener=instantanea):
    ahora = (ahora or datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)
    antes = leer_json(CARTERA)
    comprobar(antes)
    legado = "version" not in antes
    if not legado and antes["version"] != 2:
        raise ValueError("Versión de cartera no compatible")
    historial = filas(HISTORIAL, COLUMNAS)
    serie = [] if legado and not SERIES.exists() else filas(SERIES, SERIE)
    cola = ({"pendientes": [], "ultimo_resumen": "", "menu": ""}
            if legado and not COLA.exists() else leer_json(COLA))
    if not legado and (not serie or serie[-1]["fecha"] != antes["fecha"]
                       or abs(float(serie[-1]["valor"]) - total(antes)) > .0001):
        raise ValueError("La cartera y la evolución no coinciden. Revisa el último guardado.")
    datos, fallos = obtener(ahora)
    e, ops = simular(antes, historial, datos, fallos, ahora)
    if serie and serie[-1]["fecha"] == e["fecha"]:
        serie.pop()
    serie.append(punto(e))
    historial.extend(ops)
    cola["pendientes"].extend(avisos(antes, e, ops))
    if ahora.astimezone(MADRID).hour >= HORA_INFORME and cola["ultimo_resumen"] != e["fecha"]:
        cola["pendientes"].append(respuesta("resumen", e, historial))
        cola["ultimo_resumen"] = e["fecha"]
    guardar({CARTERA: a_json(e), HISTORIAL: a_csv(historial, COLUMNAS),
             ARCHIVO: a_json(exportar(e, historial, leer_verificador())),
             SERIES: a_csv(serie, SERIE), COLA: a_json(cola),
             Path("RESUMEN.md"): markdown(e, historial), Path("panel.svg"): dibujar(e, serie)})
    for n, causa in e["fallos"].items():
        print(f"::warning::{n} · {causa}")
    validos = len(NOMBRES) - len(e["fallos"])
    print(f"Simulación · {eur(total(e))} · {len(ops)} movimientos · {validos}/{len(NOMBRES)} precios válidos")
    return e


def notificar(canal=None):
    """Leer comandos y entregar, en orden, avisos de ciclos ya guardados."""
    e, cola = leer_json(CARTERA), leer_json(COLA)
    comprobar(e)
    historial = filas(HISTORIAL, COLUMNAS)
    canal = canal or Canal()
    canal.verificar()
    errores, enviados, consultas = [], 0, 0
    if cola["menu"] != e["fecha"]:
        try:
            canal.instalar_menu()
            cola["menu"] = e["fecha"]
        except ErrorCanal as error:
            errores.append(str(error))
    try:
        consultas = canal.consultar(lambda cmd: respuesta(cmd, e, historial))
    except ErrorCanal as error:
        errores.append(str(error))
    try:
        # Limitar el lote cuando se recupera una interrupción larga.
        while cola["pendientes"] and enviados < 5:
            if enviados or consultas:
                time.sleep(1.1)
            canal.enviar(cola["pendientes"][0])
            cola["pendientes"].pop(0)
            enviados += 1
    except ErrorCanal as error:
        errores.append(str(error))
    finally:
        guardar({COLA: a_json(cola)})
    print(f"Telegram · chat privado verificado · {enviados} avisos aceptados · "
          f"{len(cola['pendientes'])} pendientes")
    if errores:
        raise ErrorCanal(" / ".join(errores))


def main(args):
    if args == ["avisos"]:
        notificar()
    elif args == ["estado"]:
        if len(leer_json(CARTERA)["fallos"]) == len(NOMBRES):
            sys.exit("::error::Todos los precios faltan. Se conserva la última valoración.")
    elif args in ([], ["ciclo"]):
        e = ciclo()
        if not args and len(e["fallos"]) == len(NOMBRES):
            sys.exit("No hay datos válidos")
    else:
        sys.exit("Uso · python3 bot.py [ciclo|avisos|estado]")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except ErrorCanal as ex:
        sys.exit(f"::error::{ex}")
