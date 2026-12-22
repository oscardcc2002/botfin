"""Responder al mensaje de cada consulta con la última instantánea, en modo de solo lectura."""
from datetime import datetime, timedelta
from functools import cache
import sys
from bot import CARTERA, HISTORIAL, COLUMNAS, comprobar, filas, leer_json
from canal import Canal, ErrorCanal
from informe import respuesta
from mercado import UTC


def atender(canal=None, ahora=None):
    canal = canal or Canal()
    canal.verificar()
    ahora = ahora or datetime.now(UTC)

    @cache
    def instantanea():
        estado = leer_json(CARTERA)
        comprobar(estado)
        return estado, filas(HISTORIAL, COLUMNAS)

    def leer_cartera(comando):
        estado, historial = instantanea()
        texto = respuesta(comando, estado, historial)
        edad = ahora - datetime.fromisoformat(estado["actualizado"])
        if edad > timedelta(minutes=30):
            texto += "\n\n⚠️ Los datos guardados tienen más de 30 minutos. Mira la hora del último ciclo."
        elif edad >= timedelta(minutes=15):
            texto += f"\n\nÚltima actualización de la cartera hace {int(edad.total_seconds() // 60)} min."
        return texto

    cantidad = canal.consultar(leer_cartera)
    print(f"Consultas · {cantidad} respuestas confirmadas por Telegram. Sin modificar la cartera.")
    return cantidad


if __name__ == "__main__":
    try:
        atender()
    except ErrorCanal as error:
        sys.exit(f"::error::{error}")
