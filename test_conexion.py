from contextlib import redirect_stdout, chdir
from io import StringIO
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch, Mock

import bot
import conexion as enlace
from canal import Canal, WEBHOOK, ErrorCanal, BOT
from instantaneas import ARCHIVO, exportar, leer_verificador
from test_bot import AHORA, antiguo, precios, SP
from test_canal import FICTICIO


class Conexion(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(chdir(self.enterContext(TemporaryDirectory())))
        self.enterContext(patch.dict("os.environ", FICTICIO))
        self.c = Canal()
        e, h = antiguo()
        bot.guardar({bot.CARTERA: bot.a_json(e), bot.HISTORIAL: bot.a_csv(h, bot.COLUMNAS[:5])})
        self.e = bot.ciclo(AHORA, lambda t: precios(t, {SP: 738.56}))
        self.h = h

    def test_autorizacion_separada_y_sin_secreto(self):
        clave = "k" * 43
        v = enlace.marca(clave, self.c.chat)
        self.assertNotEqual(v, enlace.marca(clave, 19))
        self.assertNotEqual(v, enlace.marca("n" * 43, self.c.chat))
        salida = exportar(self.e, self.h, v)
        self.assertEqual(len(salida["respuestas"]), 10)
        self.assertNotIn(clave, json.dumps(salida))
        self.assertNotIn(FICTICIO["TELEGRAM_TOKEN"], json.dumps(salida))
        bot.guardar({ARCHIVO:bot.a_json(salida)})
        bot.ciclo(AHORA, lambda t: precios(t, {SP: 738.56}))
        self.assertEqual(leer_verificador(), v)

    def test_no_hay_dos_lectores(self):
        with patch.object(self.c, "api", side_effect=[{"username":BOT},
            {"type":"private", "id":self.c.chat}, {"url":WEBHOOK}]) as api:
            self.c.verificar()
            self.assertTrue(self.c.directo)
            self.assertEqual(self.c.consultar(str), 0)
            self.assertEqual(api.call_count, 3)

    def test_destino_distinto_se_respeta(self):
        with patch.object(self.c, "api", side_effect=[{"username":BOT},
            {"type":"private","id":self.c.chat}, {"url":"https://example.invalid"}]) as api:
            with self.assertRaises(ErrorCanal):
                enlace.conectar(self.c)
            self.assertEqual(api.call_count, 3)

    def test_rechazar_redireccion_y_sitio_incorrecto(self):
        with self.assertRaises(ErrorCanal):
            enlace.pedir("https://example.invalid")
        for respuesta in [(302, {}), (200, {"service":"otro"})]:
            with patch.object(enlace, "pedir", return_value=respuesta), self.assertRaises(ErrorCanal):
                enlace.comprobar_sitio()

    def test_validacion_fallida_no_interrumpe_el_bot(self):
        c = Mock(chat=42)
        c.verificar.return_value = {"url":""}
        with patch.object(enlace,"comprobar_sitio"), patch.object(enlace,"publicar") as publicar, \
             patch.object(enlace, "validar_respuestas", side_effect=ErrorCanal("fallo")):
            with self.assertRaises(ErrorCanal):
                enlace.conectar(c)
            c.api.assert_not_called()
            publicar.assert_called_with("")

    def test_activar_no_desecha_mensajes(self):
        c = Mock(chat=42)
        c.verificar.side_effect = [{"url":""},{"url":WEBHOOK}]
        with patch.object(enlace,"comprobar_sitio"), patch.object(enlace,"publicar") as publicar, \
             patch.object(enlace,"validar_respuestas"), patch.object(enlace,"leer_verificador",side_effect=["","x"]):
            enlace.conectar(c)
            self.assertEqual(c.api.call_args.args, ("setWebhook",))
            args = c.api.call_args.kwargs
            self.assertEqual(args["url"], WEBHOOK)
            self.assertFalse(args["drop_pending_updates"])
            self.assertEqual(len(args["secret_token"]), 43)
            publicar.assert_called_once_with(enlace.marca(args["secret_token"],42))
