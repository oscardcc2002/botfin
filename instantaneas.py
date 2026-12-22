"""Respuestas precomputadas. El sitio nunca recibe el token de Telegram."""
import json
from pathlib import Path
import re

from canal import MENU
from informe import respuesta

ARCHIVO = Path("respuestas.json")
PRUEBA = ("✅ Botfin · Telegram conectado\n\n"
          "Tu mensaje ha llegado directamente. Prueba /cartera o /estrategia.\n"
          "La hora del informe corresponde a la última actualización de la simulación.")
AYUDA = ("Botfin · Simulación en euros\n\n" +
         "\n".join(f"/{k}  {v}" for k, v in MENU.items()) +
         "\n\nEscribe un comando o pulsa un botón. Solo puedes consultar datos. "
         "Las cotizaciones se actualizan por separado y pueden llegar con retraso.")


def leer_verificador():
    if not ARCHIVO.exists():
        return ""
    v = json.loads(ARCHIVO.read_text(encoding="utf-8"))["verificador"]
    if not isinstance(v, str) or (v and not re.fullmatch(r"[a-f0-9]{64}", v)):
        raise ValueError("Verificador no válido")
    return v


def exportar(e, historial, verificador):
    textos = {"prueba": PRUEBA, "ayuda": AYUDA}
    for cmd in MENU:
        if cmd not in textos:
            textos[cmd] = respuesta(cmd, e, historial)
    if any(not t or len(t.encode("utf-16-le")) // 2 >= 3500 for t in textos.values()):
        raise ValueError("Respuesta demasiado larga")
    return dict(version=1, actualizado=e["actualizado"], menu=MENU,
                respuestas=textos, verificador=verificador)
