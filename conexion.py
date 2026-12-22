"""Conexión explícita de Botfin al sitio personal. Nunca registra el chat ni la clave."""
import hmac
import json
import os
import secrets
import subprocess
import sys
import time
from urllib import error, request

from bot import leer_json, guardar, a_json, filas, CARTERA, HISTORIAL, COLUMNAS
from canal import Canal, ErrorCanal, SinRedirecciones, ORIGEN, WEBHOOK
from instantaneas import ARCHIVO, exportar, leer_verificador

HTTP = request.build_opener(SinRedirecciones())


def marca(clave, chat):
    # La clave aleatoria de 256 bits se entrega a Telegram al activar el webhook.
    # El repositorio conserva únicamente el autenticador ligado al chat permitido.
    return hmac.digest(clave.encode(), f"botfin-chat-v1:{chat}".encode(), "sha256").hex()


def publicar(verificador):
    salida = exportar(leer_json(CARTERA), filas(HISTORIAL, COLUMNAS), verificador)
    guardar({ARCHIVO: a_json(salida)})
    env = {k:v for k,v in os.environ.items() if not k.startswith("TELEGRAM_")}
    def git(*args, check=True):
        return subprocess.run(["git", *args], check=check, env=env).returncode
    git("add", "--", str(ARCHIVO))
    if git("diff", "--cached", "--quiet", "--", str(ARCHIVO), check=False):
        git("commit", "-m", "Botfin: sincronizar respuestas de Telegram", "--", str(ARCHIVO))
        git("push", "origin", "HEAD:main")
    return salida


def pedir(url, datos=None, clave=None):
    if url not in (WEBHOOK, ORIGEN + "/api/status"):
        raise ErrorCanal("Destino inesperado.")
    headers = {"Content-Type": "application/json", "User-Agent": "Botfin/2"}
    if clave is not None:
        headers["X-Telegram-Bot-Api-Secret-Token"] = clave
    body = json.dumps(datos).encode() if datos is not None else None
    req = request.Request(url, data=body, headers=headers)
    try:
        with HTTP.open(req, timeout=10) as r:
            raw = r.read(32_768)
            return r.status, json.loads(raw) if raw else {}
    except error.HTTPError as ex:
        return ex.code, {}
    except (ValueError, OSError):
        return 0, {}


def comprobar_sitio():
    estado, info = pedir(ORIGEN + "/api/status")
    if estado != 200 or info != {"service":"botfin-telegram","version":1}:
        raise ErrorCanal(f"No se pudo validar el sitio personal · HTTP {estado}.")
    if pedir(WEBHOOK, {})[0] != 403:
        raise ErrorCanal("La ruta pública debe rechazar llamadas sin cabecera de Telegram.")
    print("Sitio personal · URL verificada y acceso sin autorización rechazado.")


def simular_peticion(chat, clave, texto):
    # Se inspecciona el JSON de respuesta. Solo Telegram puede entregarlo a un chat.
    return pedir(WEBHOOK, {"update_id": 1, "message": {"chat":{"id":chat, "type":"private"},
                 "from":{"id":chat, "is_bot":False}, "message_id":1, "text":texto}}, clave)


def validar_respuestas(chat, clave, salida):
    for espera in (0, 3, 5, 11, 17, 26):
        if espera:
            time.sleep(espera)
        estado, r = simular_peticion(chat, clave, "/cartera")
        if estado == 200 and isinstance(r, dict) and r.get("method") == "sendMessage":
            break
        print(f"Esperando a que el sitio lea la instantánea · HTTP {estado}.")
    else:
        raise ErrorCanal("El sitio no pudo verificar la instantánea. Se conserva la lectura anterior.")
    for cmd in ("cartera", "prueba", "estrategia"):
        if cmd != "cartera":
            estado, r = simular_peticion(chat, clave, salida["menu"][cmd])
        if (estado != 200 or not isinstance(r, dict) or r.get("method") != "sendMessage"
                or r.get("chat_id") != chat or not r.get("text", "").startswith(salida["respuestas"][cmd])
                or r.get("reply_parameters", {}).get("message_id") != 1):
            raise ErrorCanal(f"Respuesta inválida para {cmd} · HTTP {estado}.")
    for otro, key in [(1 if chat != 1 else 2, clave), (chat, secrets.token_urlsafe(32))]:
        if simular_peticion(otro, key, "/cartera") != (204, {}):
            raise ErrorCanal("Fallo al comprobar la restricción del chat.")
    print("Webhook · tres consultas válidas y dos controles de privacidad correctos. Sin enviar mensajes.")


def conectar(c):
    info = c.verificar()
    comprobar_sitio()
    if info.get("url") == WEBHOOK:
        if not leer_verificador():
            raise ErrorCanal("Falta el verificador. Desconecta y activa de nuevo desde este flujo.")
        print("Webhook personal ya configurado. No se modificó.")
        return
    if info.get("url"):
        raise ErrorCanal("Se conserva la conexión previa.")
    anterior = leer_verificador()
    clave = secrets.token_urlsafe(32)
    salida = publicar(marca(clave, c.chat))
    try:
        validar_respuestas(c.chat, clave, salida)
        c.instalar_menu()
    except Exception:
        publicar(anterior)
        raise
    # Si hay una interrupción al guardar, no invalidar la clave que Telegram podría haber recibido.
    try:
        c.api("setWebhook", url=WEBHOOK, secret_token=clave, allowed_updates=["message"],
              drop_pending_updates=False, max_connections=2)
    except ErrorCanal:
        if c.api("getWebhookInfo").get("url") != WEBHOOK:
            publicar(anterior)
            raise
    comprobar_activo(c)


def comprobar_activo(c):
    info = c.verificar()
    if info.get("url") != WEBHOOK or not leer_verificador():
        raise ErrorCanal("La dirección de Telegram no coincide con la del sitio.")
    print("Conexión directa confirmada por Telegram · sitio personal de Botfin.")
    if info.get("pending_update_count"):
        print("Telegram está procesando entregas pendientes.")
    else:
        print("Telegram · sin actualizaciones pendientes.")
    if info.get("last_error_date", 0) > time.time() - 180:
        print("::warning::Telegram informa de un error reciente de entrega. Revisa el sitio.")


def desconectar(c):
    if c.verificar().get("url") == WEBHOOK:
        c.api("deleteWebhook", drop_pending_updates=False)
    if c.api("getWebhookInfo").get("url"):
        raise ErrorCanal("No se pudo confirmar la desconexión.")
    publicar("")
    print("Lectura programada restaurada. Se conservan las actualizaciones pendientes.")


if __name__ == "__main__":
    try:
        accion = {"activar": conectar, "comprobar": comprobar_activo, "desconectar": desconectar}
        accion[sys.argv[1]](Canal())
    except ErrorCanal as error_canal:
        sys.exit(f"::error::{error_canal}")
    except Exception as error_local:
        sys.exit(f"::error::No se completó el cambio · {type(error_local).__name__}.")
