"""Responder consultas con la última instantánea. Sin operaciones ni escrituras."""
from datetime import datetime, timedelta
import sys
from bot import CARTERA, HISTORIAL, COLUMNAS, comprobar, filas, leer_json
from canal import Canal, ErrorCanal
from informe import respuesta
from mercado import UTC


def atender(canal=None, ahora=None):
    canal = canal or Canal()
    canal.verificar()
    ahora = ahora or datetime.now(UTC)

    def leer_cartera(comando):
        estado = leer_json(CARTERA)
        comprobar(estado)
        texto = respuesta(comando, estado, filas(HISTORIAL, COLUMNAS))
        edad = ahora - datetime.fromisoformat(estado["actualizado"])
        if edad > timedelta(minutes=30):
            texto += "\n\n⚠️ Los datos guardados tienen más de 30 minutos. Mira la hora del último ciclo."
        return texto

    cantidad = canal.consultar(leer_cartera)
    print(f"Consultas · {cantidad} respuestas confirmadas por Telegram. Sin modificar la cartera.")
    return cantidad


if __name__ == "__main__":
    try:
        atender()
    except ErrorCanal as error:
        sys.exit(f"::error::{error}")
