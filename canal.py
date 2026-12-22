"""Acceso privado a Telegram. No guarda usuarios, mensajes entrantes ni credenciales."""
import http.client
import json
import os
import re
import sys
import time
import unicodedata
from urllib import error, request

BOT = "Oscfinbot"
ORIGEN = "https://botfin-telegram.justperiwinkle64.chatgpt.site"
WEBHOOK = ORIGEN + "/api/telegram"
MENU = {
    "cartera": "💼 Cartera", "rendimiento": "📈 Rendimiento",
    "mercados": "📊 Mercados", "operaciones": "🧾 Operaciones",
    "estrategia": "🧭 Estrategia", "evaluacion": "🔍 Evaluación",
    "estado": "🩺 Estado", "resumen": "📅 Resumen",
    "prueba": "🧪 Probar Telegram", "ayuda": "❔ Ayuda",
}
PANEL = "https://github.com/oscardcc2002/botfin/blob/main/RESUMEN.md"


def normalizar(texto):
    """Aceptar las variantes de emoji, espacios y acentos de los teclados móviles."""
    texto = unicodedata.normalize("NFD", texto.casefold())
    return " ".join("".join(c for c in texto if unicodedata.category(c) != "Mn").split())


TECLAS = {normalizar(t): cmd for cmd, label in MENU.items()
          for t in (label, label.split(" ", 1)[1], cmd)}
TECLAS.update(dict.fromkeys(("ey", "hola", "menu", "inicio", "start"), "ayuda"))
PRUEBA = ("✅ Botfin · Telegram conectado\n\n"
          "Este es un mensaje de prueba. Solo hay dinero virtual.\n"
          "Elige un botón o escribe /cartera. La hora del informe corresponde "
          "al último ciclo de la simulación.\n\n"
          "Puedes consultar el último saldo sin esperar a la próxima respuesta.\n" + PANEL)
AYUDA = ("Botfin · Simulación en euros\n\n" +
         "\n".join(f"/{k}  {v}" for k, v in MENU.items()) +
         "\n\nSolo consultas. Los avisos llegan al simular operaciones, cuando hay "
         "incidencias y en el resumen diario de Madrid. En modo de respaldo, las consultas "
         "se leen durante el ciclo de la cartera. Para ver el último saldo, abre\n"
         + PANEL)


class ErrorCanal(Exception):
    """Solo textos seguros para registros públicos."""


class FalloTemporal(ErrorCanal):
    """Error de red o del servidor que permite reintentar una consulta."""


class SinRedirecciones(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def orden(mensaje, chat):
    """Ignora terceros, grupos, mensajes reenviados y órdenes para otros bots."""
    if (mensaje.get("chat", {}).get("type") != "private"
            or mensaje["chat"].get("id") != chat
            or mensaje.get("from", {}).get("id") != chat
            or mensaje.get("from", {}).get("is_bot") or mensaje.get("forward_origin")):
        return None
    t = mensaje.get("text", "").strip()
    if not t.startswith("/"):
        return TECLAS.get(normalizar(t))
    pieces = t[1:].casefold().split()
    if not pieces:
        return None
    cmd, _, destino = pieces[0].partition("@")
    if destino and destino != BOT.casefold():
        return None
    if cmd == "start" and pieces[1:] == ["prueba"]:
        return "prueba"
    if cmd in ("start", "menu", "help"):
        return "ayuda"
    return cmd if cmd in MENU else "ayuda"


class Canal:
    def __init__(self):
        token = os.environ.get("TELEGRAM_TOKEN", "").strip()
        chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        if not re.fullmatch(r"[0-9]{5,16}:[a-zA-Z0-9_-]{20,100}", token):
            raise ErrorCanal("Revisa el secreto TELEGRAM_TOKEN y usa el token renovado.")
        if not re.fullmatch(r"[1-9][0-9]{0,15}", chat):
            raise ErrorCanal("TELEGRAM_CHAT_ID debe ser el número de tu chat privado.")
        self.chat = int(chat)
        self.directo = False
        self._base = f"https://api.telegram.org/bot{token}/"
        self._cliente = request.build_opener(SinRedirecciones())

    def api(self, metodo, **args):
        # Si falla la respuesta de sendMessage, Telegram podría haberlo entregado.
        # Repetir únicamente consultas, con el mismo offset si se confirma un lote.
        reintentar = metodo in ("getMe", "getChat", "getWebhookInfo", "getUpdates")
        try:
            return self._peticion(metodo, **args)
        except FalloTemporal:
            if not reintentar:
                raise
        time.sleep(1.5)
        return self._peticion(metodo, **args)

    def _peticion(self, metodo, **args):
        try:
            req = request.Request(self._base + metodo, json.dumps(args).encode(),
                                  {"Content-Type": "application/json"})
            with self._cliente.open(req, timeout=9) as resp:
                data = json.loads(resp.read(5_000_000))
            if data.get("ok") is True:
                return data["result"]
            code = data.get("error_code")
        except error.HTTPError as ex:
            code = ex.code
        except (OSError, ValueError, KeyError, AttributeError, http.client.HTTPException):
            code = None
        info = {
            400: "Comprueba el ID del chat privado y pulsa Iniciar en el bot.",
            401: "Token no válido. Actualiza TELEGRAM_TOKEN.",
            403: "Desbloquea el bot y pulsa Iniciar.",
            404: "Revisa TELEGRAM_TOKEN.",
            409: "Hay un webhook u otro lector de comandos activo.",
            429: "Telegram pide esperar. Se reintentará en otro ciclo.",
        }
        if code is None or code == 408 or (isinstance(code, int) and 500 <= code < 600):
            raise FalloTemporal(f"{metodo} · Telegram no disponible.")
        raise ErrorCanal(f"{metodo} · " + info.get(code, "Telegram no disponible."))

    def verificar(self):
        perfil = self.api("getMe")
        if perfil.get("username", "").casefold() != BOT.casefold():
            raise ErrorCanal("El token pertenece a otro bot. Revisa TELEGRAM_TOKEN.")
        chat = self.api("getChat", chat_id=self.chat)
        if chat.get("type") != "private" or chat.get("id") != self.chat:
            raise ErrorCanal("El chat de destino debe ser privado y coincidir con el configurado.")
        info = self.api("getWebhookInfo")
        if info.get("url") not in ("", WEBHOOK):
            raise ErrorCanal("Telegram apunta a otro destino. Se conserva la configuración existente.")
        self.directo = info["url"] == WEBHOOK
        return info

    def instalar_menu(self):
        self.api("setMyCommands", scope={"type": "chat", "chat_id": self.chat},
                 commands=[{"command": k, "description": v} for k, v in MENU.items()])

    def enviar(self, texto, *, en_respuesta=None):
        botones = list(MENU.values())
        teclado = [botones[i:i+2] for i in range(0, len(botones), 2)]
        extra = {}
        if en_respuesta:
            extra["reply_parameters"] = {"message_id": en_respuesta, "allow_sending_without_reply": True}
        msg = self.api("sendMessage", chat_id=self.chat, text=texto,
                       link_preview_options={"is_disabled": True},
                       reply_markup={"keyboard": teclado, "resize_keyboard": True,
                                     "is_persistent": True}, **extra)
        if msg.get("chat", {}).get("id") != self.chat or not msg.get("message_id"):
            raise ErrorCanal("Telegram no confirmó el envío al chat configurado.")

    def consultar(self, responder):
        """Confirma el lote después de contestar. Telegram retiene las novedades pendientes."""
        if self.directo:
            print("Webhook personal activo. Telegram entrega las consultas directamente.")
            return 0
        lote = self.api("getUpdates", allowed_updates=["message"], timeout=2, limit=100)
        if not lote:
            return 0
        # Un usuario puede pulsar varias veces mientras espera al cron.
        consultas = {}
        for u in lote:
            mensaje = u.get("message", {})
            cmd = orden(mensaje, self.chat)
            if cmd:
                consultas[cmd] = mensaje.get("message_id")
        cantidad = 0
        for cmd, origen in consultas.items():
            if cantidad:
                time.sleep(1.1)
            respuesta = {"prueba": PRUEBA, "ayuda": AYUDA}.get(cmd)
            self.enviar(respuesta or responder(cmd), en_respuesta=origen)
            cantidad += 1
        # La petición puede devolver otro mensaje. Queda sin confirmar hasta el próximo ciclo.
        self.api("getUpdates", offset=lote[-1]["update_id"] + 1, limit=1, timeout=0,
                 allowed_updates=["message"])
        if cantidad:
            print(f"Telegram · {cantidad} respuestas aceptadas en el chat autorizado.")
        return cantidad


def comprobar(enviar=False):
    c = Canal()
    info = c.verificar()
    if enviar:
        c.enviar(PRUEBA)
        print("Telegram aceptó el mensaje de prueba. La cartera se mantiene intacta.")
    elif c.directo:
        print("Identidad del bot, chat privado y dirección del webhook confirmados. Sin envío.")
        if info.get("last_error_date", 0) > time.time() - 600:
            print("::warning::Telegram informa de un error de entrega en los últimos 10 minutos.")
        print("Telegram · " + ("hay entregas pendientes" if info.get("pending_update_count")
                               else "sin actualizaciones pendientes"))
    else:
        print("Identidad del bot y acceso al chat privado confirmados. Sin envío de mensajes.")


if __name__ == "__main__":
    try:
        comprobar(sys.argv[1:] == ["--probar"])
    except ErrorCanal as error_canal:
        sys.exit(f"::error::{error_canal}")
