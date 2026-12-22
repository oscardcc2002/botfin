"""Pruebas sin llamadas externas, sin secretos reales."""
import os
import unittest
from unittest.mock import patch
from urllib.error import URLError, HTTPError

from canal import BOT, Canal, ErrorCanal, PRUEBA, comprobar, orden

FICTICIO = {"TELEGRAM_TOKEN": "123456:" + "x" * 36, "TELEGRAM_CHAT_ID": "42"}


def mensaje(texto, quien=42, tipo="private"):
    return {"text": texto, "chat": {"type": tipo, "id": quien}, "from": {"id": quien}}


class PruebasTelegram(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, FICTICIO)
        env.start()
        self.addCleanup(env.stop)
        self.c = Canal()

    def test_privacidad(self):
        for m in [mensaje("/cartera", 43), mensaje("/cartera", 42, "group"),
                  dict(mensaje("/cartera"), **{"from": {"id": 13}}),
                  dict(mensaje("/ayuda"), forward_origin={"type": "user"}),
                  mensaje("/resumen@otro_bot"), mensaje("un texto privado"), {}]:
            self.assertIsNone(orden(m, 42))

    def test_alias(self):
        for t, cmd in [("/start", "ayuda"), ("/start prueba", "prueba"),
                       ("/CARTERA@Oscfinbot", "cartera"), ("📈 Rendimiento", "rendimiento"),
                       ("/estado", "estado"), ("/comprar BTC", "ayuda")]:
            self.assertEqual(orden(mensaje(t), 42), cmd)

    def test_confirmar_solo_despues(self):
        updates = [{"update_id": i, "message": mensaje("/cartera", q)}
                   for i, q in enumerate((42, 42, 45), 150)]
        with patch.object(self.c, "api", side_effect=[updates, []]) as api, \
             patch.object(self.c, "enviar") as send:
            with patch("builtins.print"):
                self.assertEqual(self.c.consultar(str.upper), 1)
            send.assert_called_once_with("CARTERA", en_respuesta=None)
            self.assertEqual(api.call_args.kwargs["offset"], 153)
        with patch.object(self.c, "api", return_value=updates) as api, \
             patch.object(self.c, "enviar", side_effect=ErrorCanal):
            with self.assertRaises(ErrorCanal):
                self.c.consultar(str.upper)
            self.assertEqual(api.call_count, 1)

    def test_sin_filtrar_credenciales(self):
        with patch.object(self.c._cliente, "open", side_effect=URLError(self.c._base)), \
             patch("canal.time.sleep"):
            with self.assertRaises(ErrorCanal) as result:
                self.c.api("getMe")
            self.assertNotIn(FICTICIO["TELEGRAM_TOKEN"], str(result.exception))
        for k in FICTICIO:
            with patch.dict(os.environ, {k: ""}), self.assertRaises(ErrorCanal):
                Canal()

    def test_recupera_error_temporal_solo_al_leer(self):
        from unittest.mock import MagicMock
        respuesta = MagicMock()
        respuesta.__enter__.return_value.read.return_value = b'{"ok": true, "result": []}'
        fallo = HTTPError(self.c._base, 502, "gateway", None, None)
        with patch("canal.time.sleep") as espera, \
             patch.object(self.c._cliente, "open", side_effect=[fallo, respuesta]) as abrir:
            self.assertEqual(self.c.api("getUpdates", offset=123, timeout=0), [])
            self.assertEqual(abrir.call_count, 2)
            self.assertEqual(abrir.call_args_list[0].args[0].data, abrir.call_args_list[1].args[0].data)
            espera.assert_called_once()
        for metodo, error in [("sendMessage", URLError("red")),
                              ("getMe", HTTPError(self.c._base, 401, "no", None, None)),
                              ("getUpdates", HTTPError(self.c._base, 429, "esperar", None, None))]:
            with patch.object(self.c._cliente, "open", side_effect=error) as abrir:
                with self.assertRaises(ErrorCanal):
                    self.c.api(metodo)
                abrir.assert_called_once()

    def test_identidad(self):
        with patch.object(self.c, "api", return_value={"username": "otro"}):
            with self.assertRaises(ErrorCanal):
                self.c.verificar()
        with patch.object(self.c, "api", side_effect=[
                {"username": BOT}, {"type": "group", "id": 42}]):
            with self.assertRaises(ErrorCanal):
                self.c.verificar()

    def test_solo_manda_en_prueba_manual(self):
        with patch("canal.Canal") as C, patch("builtins.print"):
            c = C.return_value
            c.directo = False
            c.verificar.return_value = {"url": ""}
            comprobar()
            c.enviar.assert_not_called()
            comprobar(True)
            c.enviar.assert_called_once_with(PRUEBA)

    def test_comprobar_webhook_sin_enviar_ni_mostrar_contenido(self):
        with patch("canal.Canal") as C, patch("builtins.print") as salida, patch("canal.time.time", return_value=2000):
            c = C.return_value
            c.directo = True
            c.verificar.return_value = {"last_error_date": 1990, "pending_update_count": 1,
                                        "last_error_message": "texto de prueba confidencial"}
            comprobar()
            c.enviar.assert_not_called()
            texto = str(salida.call_args_list)
            self.assertIn("::warning::", texto)
            self.assertIn("hay entregas pendientes", texto)
            self.assertNotIn("confidencial", texto)

    def test_mensaje_confirmado(self):
        with patch.object(self.c, "api", return_value={"message_id": 1, "chat": {"id": 42}}) as api:
            self.c.enviar("prueba")
            self.assertEqual(api.call_args.kwargs["chat_id"], 42)
            self.assertTrue(api.call_args.kwargs["reply_markup"]["keyboard"])
            self.assertNotIn("reply_parameters", api.call_args.kwargs)

    def test_teclado_android_y_texto(self):
        for texto, cmd in [("💼 Cartera", "cartera"), ("🧪 Probar Telegram", "prueba"),
                           ("🧭 Estrategia", "estrategia"), ("🧭️  Estrategia", "estrategia"),
                           ("Estrategia", "estrategia"), ("evaluación", "evaluacion"),
                           ("  PROBAR  telegram ", "prueba"), ("Ey", "ayuda")]:
            self.assertEqual(orden(mensaje(texto), 42), cmd)
            self.assertIsNone(orden(mensaje(texto, 45), 42))

    def test_cada_respuesta_se_vincula_a_su_boton(self):
        lote = [{"update_id": i, "message": dict(mensaje(t), message_id=100+i)}
                for i, t in enumerate(("💼 Cartera", "🧪 Probar Telegram", "🧭 Estrategia"), 1)]
        lote.append({"update_id": 4, "message": dict(mensaje("💼 Cartera", 43), message_id=900)})
        confirmacion = {"message_id": 200, "chat": {"id": 42}}
        with patch.object(self.c, "api", side_effect=[lote] + [confirmacion]*3 + [[]]) as api, \
             patch("canal.time.sleep"), patch("builtins.print"):
            self.assertEqual(self.c.consultar(str.upper), 3)
        enviados = [c.kwargs for c in api.call_args_list if c.args == ("sendMessage",)]
        self.assertEqual([x["text"] for x in enviados], ["CARTERA", PRUEBA, "ESTRATEGIA"])
        self.assertEqual([x["reply_parameters"]["message_id"] for x in enviados], [101, 102, 103])
        self.assertTrue(all(x["reply_parameters"]["allow_sending_without_reply"] for x in enviados))
        self.assertEqual(api.call_args.kwargs["offset"], 5)
