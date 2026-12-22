"""Pruebas deterministas sin red ni credenciales. Los archivos se aíslan en un directorio temporal."""
from contextlib import chdir, redirect_stdout
from copy import deepcopy
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from xml.etree import ElementTree

import bot
from canal import ErrorCanal, MENU
from informe import avisos, respuesta
from mercado import NOMBRES, UTC, MADRID, Cotizacion
from motor import (COSTE, COLUMNAS, SERIE, caida, comparativa, evaluar, estudio, nueva, simular,
                   total, entrenar)

AHORA = datetime(2026, 12, 22, 14, 30, tzinfo=UTC)
BTC, ETH, SOL, SP, MSCI = NOMBRES
PLANO = (100.,) * 400
ALZA = PLANO + (120.,) * 20
BAJA = PLANO + (80.,) * 20


def precios(t=AHORA, valores=None, senales=None, cerrados=(), fallos=()):
    datos = {n: Cotizacion((valores or {}).get(n, 100.), t, (senales or {}).get(n, PLANO),
                           t.date() - timedelta(days=1), "Prueba", n not in cerrados)
             for n in NOMBRES if n not in fallos}
    return datos, {n: "sin conexión" for n in fallos}


def antiguo():
    e = nueva()
    e["efectivo"] = 650.
    e["pos"][SP] = dict(u=350 * (1 - COSTE) / 738.56, precio=738.56)
    h = [dict(fecha="2026-12-22 14:10 UTC", accion="COMPRA", activo=SP,
              precio="738.56", cartera="999.48")]
    return e, h


def invertido():
    e = nueva()
    e["efectivo"] = 0.
    e["pos"] = {n: dict(u=5., precio=100., base=500.) for n in (BTC, SP)}
    return e


class Motor(unittest.TestCase):
    def test_compatibilidad(self):
        e, h = antiguo()
        viejo = deepcopy(e)
        nuevo, ops = simular(e, h, *precios(valores={SP: 738.56}), AHORA)
        self.assertEqual(e, viejo)
        self.assertEqual(ops, [])
        self.assertEqual(nuevo["pos"][SP]["base"], 350.)
        self.assertAlmostEqual(total(nuevo), 999.475)
        self.assertEqual(nuevo["inicio_dia"], 1000.)

    def test_vende_por_riesgo_en_el_mismo_ciclo(self):
        e = invertido()
        for precio in (79., 80.):
            nuevo, ops = simular(e, [], *precios(valores={SP: precio, BTC: precio},
                                                senales={ETH: ALZA, BTC: ALZA}), AHORA)
            self.assertTrue(nuevo["parado"])
            self.assertFalse(nuevo["pos"])
            self.assertEqual([o["accion"] for o in ops], ["VENTA", "VENTA"])
            self.assertAlmostEqual(total(nuevo), precio * 10 * (1 - COSTE))
            self.assertGreaterEqual(nuevo["caida_max"], .2)
            self.assertIn("Protección activada", avisos(e, nuevo, ops)[0])

    def test_pendientes_y_proteccion_permanente(self):
        for error in ({"cerrados": [SP]}, {"fallos": [SP]}):
            e, ops = simular(invertido(), [], *precios(valores={BTC: 55}, **error), AHORA)
            self.assertEqual(e["pendientes"], [SP])
            self.assertEqual(len(ops), 1)
            t = AHORA + timedelta(minutes=15)
            siguiente, mov = simular(e, ops, *precios(t, senales={BTC: ALZA, SP: ALZA}), t)
            self.assertEqual(siguiente["pendientes"], [])
            self.assertTrue(siguiente["parado"])
            self.assertEqual([h["accion"] for h in mov], ["VENTA"])

    def test_con_un_precio_abierto_desconocido_no_abre_riesgo(self):
        e, h = antiguo()
        n, ops = simular(e, h, *precios(senales={ETH: ALZA}, fallos=[SP]), AHORA)
        self.assertFalse(ops)
        self.assertEqual(n["efectivo"], 650.)
        self.assertIn("parcial", respuesta("cartera", n, h))
        self.assertIn(SP, avisos(e, n, ops)[0])
        igual, ops = simular(n, h, *precios(fallos=[SP]), AHORA)
        self.assertEqual(avisos(n, igual, ops), [])
        sanado, ops = simular(igual, h, *precios(valores={SP: 738.56}), AHORA)
        self.assertIn("recuperados", avisos(igual, sanado, ops)[0])

    def test_entradas_cuenta_comisiones_y_no_duplica(self):
        datos = precios(senales=dict.fromkeys(NOMBRES, ALZA))
        e, ops = simular(nueva(), [], *datos, AHORA)
        self.assertEqual(len(ops), 5)
        self.assertAlmostEqual(total(e), 998.5)
        self.assertEqual(e["efectivo"], 0.)
        self.assertAlmostEqual(sum(float(o["coste"]) for o in ops), 1.5)
        self.assertAlmostEqual(comparativa(e)["Cesta fija"], comparativa(e)["Botfin"])
        with patch("motor.entrenar") as entrenador:
            igual, ops2 = simular(e, ops, *datos, AHORA)
            entrenador.assert_not_called()
        self.assertFalse(ops2)
        self.assertEqual(igual, e)
        self.assertAlmostEqual(caida(e), .0015)

    def test_venta_antes_de_compra_y_neto(self):
        t = AHORA + timedelta(days=1)
        n, ops = simular(invertido(), [], *precios(t, valores={SP: 110},
                                                  senales={SP: BAJA, ETH: ALZA}), t)
        self.assertEqual([o["accion"] for o in ops], ["VENTA", "COMPRA"])
        self.assertAlmostEqual(float(ops[0]["resultado_neto"]), 550 * (1 - COSTE) - 500)
        self.assertAlmostEqual(total(n), 1050 - 550 * COSTE - n["pos"][ETH]["base"] * COSTE)
        self.assertAlmostEqual(n["maximo"], 1050)

    def test_sin_senal_por_precio_intradía(self):
        e, ops = simular(nueva(), [], *precios(valores={ETH: 2000}), AHORA)
        self.assertFalse(ops)
        self.assertEqual(evaluar(ALZA + (9000,), len(ALZA), (20, 100), 0), 1)
        self.assertEqual(evaluar(PLANO + (9000,), len(PLANO), (20, 100), 0), 0)
        self.assertEqual(entrenar(PLANO, [20, 100]), [20, 100])
        self.assertEqual(entrenar(PLANO * 3, [20, 100]), [20, 100])

    def test_esperar_a_cinco_mercados_para_comparar(self):
        e, _ = simular(nueva(), [], *precios(cerrados=[SP, MSCI], senales={SP: ALZA}), AHORA)
        self.assertFalse(e["pos"])
        self.assertFalse(comparativa(e))
        e, _ = simular(e, [], *precios(), AHORA)
        self.assertAlmostEqual(comparativa(e)[SP], -COSTE)
        n, _ = simular(e, [], *precios(valores={SP: 110}), AHORA)
        self.assertAlmostEqual(comparativa(n)[SP], 1.1 * (1 - COSTE) - 1)
        self.assertAlmostEqual(comparativa(n)["Cesta fija"], 1.035 * (1 - COSTE) - 1)

    def test_instantanea_parcial_o_anterior(self):
        with self.assertRaises(ValueError):
            simular(nueva(), [], {}, {}, AHORA)
        e, _ = simular(nueva(), [], *precios(), AHORA)
        t = AHORA - timedelta(hours=1)
        with self.assertRaises(ValueError):
            simular(e, [], *precios(t), t)
        n, ops = simular(e, [], *precios(t, senales={BTC: ALZA}), AHORA)
        self.assertFalse(ops)
        self.assertIn(BTC, n["fallos"])

    def test_ensayo_con_datos_anteriores_a_cada_bloque(self):
        cierres = tuple(range(100, 1100))
        fechas = tuple(AHORA.date() - timedelta(days=i) for i in range(1000, 0, -1))
        q = Cotizacion(10000., AHORA, cierres, fechas[-1], "Prueba", True, fechas)
        with patch("motor.entrenar", side_effect=lambda historial, actual: actual) as f:
            r = estudio(q)
        self.assertEqual([len(c.args[0]) for c in f.call_args_list], [819, 849, 879, 909, 939, 969])
        self.assertAlmostEqual(r["tendencia"], (1 - COSTE) ** 2 * cierres[-1] / cierres[-181] - 1)
        self.assertAlmostEqual(r["mantener"], r["tendencia"])
        self.assertEqual(r["movimientos"], 2)

    def test_una_senal_por_sesion_aunque_cambie_la_fuente(self):
        e, operaciones = simular(nueva(), [], *precios(senales={SP: ALZA}), AHORA)
        self.assertEqual(len(operaciones), 1)
        t = AHORA + timedelta(minutes=15)
        n, ops = simular(e, operaciones, *precios(t, senales={SP: BAJA}), t)
        self.assertFalse(ops)
        self.assertTrue(n["mercado"][SP]["objetivo"])
        self.assertIn("Alcista", respuesta("estrategia", n, operaciones))

    def test_no_operar_con_un_estado_roto(self):
        for campo, valor in [("efectivo", -10), ("maximo", 0), ("efectivo", float("nan")),
                             ("pos", {"desconocido": {}}), ("parado", "no")]:
            with self.assertRaises(ValueError):
                simular(dict(nueva(), **{campo: valor}), [], *precios(), AHORA)


class Ciclo(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(TemporaryDirectory())))
        self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(patch("bot.time.sleep"))
        e, h = antiguo()
        bot.guardar({bot.CARTERA: bot.a_json(e), bot.HISTORIAL: bot.a_csv(h, COLUMNAS[:5])})

    def ciclo(self, t=AHORA, **kwargs):
        return bot.ciclo(t, lambda instante: precios(instante, {SP: 738.56}, **kwargs))

    def cola(self):
        return bot.leer_json(bot.COLA)

    def test_migracion_informe_y_comandos(self):
        e = self.ciclo()
        h = bot.filas(bot.HISTORIAL, COLUMNAS)
        self.assertEqual(h[0]["fecha"], "2026-12-22 14:10 UTC")
        self.assertEqual(h[0]["cartera"], "999.48")
        self.assertEqual(h[0]["coste"], "")
        self.assertEqual(len(bot.filas(bot.SERIES, SERIE)), 1)
        ElementTree.parse("panel.svg")
        self.assertIn("Primera observación", Path("panel.svg").read_text())
        self.assertIn("999,48 €", Path("RESUMEN.md").read_text())
        for cmd in set(MENU) - {"ayuda", "prueba"}:
            texto = respuesta(cmd, e, h)
            self.assertTrue(30 < len(texto) < 4096)
            self.assertIn("Simulación", texto)
        self.assertIn("15:10", respuesta("operaciones", e, h))
        self.assertIn("-0,52 €", respuesta("cartera", e, h))

    def test_misma_fecha_una_fila_y_un_resumen(self):
        self.ciclo(AHORA.replace(hour=19, minute=59))
        self.assertFalse(self.cola()["pendientes"])
        self.ciclo(AHORA.replace(hour=20, minute=0))
        self.ciclo(AHORA.replace(hour=20, minute=45))
        self.assertEqual(len(self.cola()["pendientes"]), 1)
        self.assertIn("Resumen diario", self.cola()["pendientes"][0])
        self.assertEqual(len(bot.filas(bot.SERIES, SERIE)), 1)
        e = self.ciclo(AHORA.replace(hour=23, minute=1))
        self.assertEqual(e["fecha"], "2026-12-23")
        self.assertAlmostEqual(e["inicio_dia"], total(e))
        self.assertEqual(len(bot.filas(bot.SERIES, SERIE)), 2)
        ElementTree.parse("panel.svg")
        self.assertNotIn("Primera observación", Path("panel.svg").read_text())

    def test_hora_de_verano(self):
        t = datetime(2027, 7, 1, 18, 59, tzinfo=UTC)
        self.assertEqual(t.astimezone(MADRID).hour, 20)
        self.ciclo(t)
        self.assertFalse(self.cola()["pendientes"])
        self.ciclo(t + timedelta(minutes=1))
        self.assertEqual(len(self.cola()["pendientes"]), 1)

    def test_fallo_total_guarda_incidente_y_estado(self):
        self.ciclo(fallos=NOMBRES)
        self.ciclo(fallos=NOMBRES)
        self.assertEqual(len(self.cola()["pendientes"]), 1)
        self.assertEqual(bot.filas(bot.SERIES, SERIE)[0]["datos_completos"], "no")
        with self.assertRaises(SystemExit):
            bot.main(["estado"])
        self.ciclo()
        bot.main(["estado"])
        self.assertEqual(len(self.cola()["pendientes"]), 2)

    def test_telegram_falla_se_reintenta_solo_lo_pendiente(self):
        self.ciclo(AHORA.replace(hour=20), fallos=[BTC])
        saldo = bot.CARTERA.read_bytes()
        uno, dos = self.cola()["pendientes"]
        c = Mock()
        c.consultar.side_effect = lambda responder: int("Cartera" in responder("cartera"))
        c.enviar.side_effect = [None, ErrorCanal("sin conexión"), None]
        with self.assertRaises(ErrorCanal):
            bot.notificar(c)
        self.assertEqual(self.cola()["pendientes"], [dos])
        bot.notificar(c)
        self.assertEqual(self.cola()["pendientes"], [])
        self.assertEqual([m.args[0] for m in c.enviar.call_args_list], [uno, dos, dos])
        self.assertEqual(c.instalar_menu.call_count, 1)
        self.assertEqual(bot.CARTERA.read_bytes(), saldo)

    def test_sin_menu_o_consultas_siguen_los_avisos(self):
        self.ciclo(fallos=[SOL])
        c = Mock()
        c.consultar.side_effect = ErrorCanal("no se pudo leer")
        c.instalar_menu.side_effect = ErrorCanal("no se pudo instalar")
        with self.assertRaises(ErrorCanal):
            bot.notificar(c)
        self.assertFalse(self.cola()["pendientes"])
        self.assertFalse(self.cola()["menu"])
        c.enviar.assert_called_once()

    def test_no_reiniciar_si_falta_un_archivo(self):
        self.ciclo()
        antes = bot.CARTERA.read_bytes()
        bot.SERIES.unlink()
        with self.assertRaises(FileNotFoundError):
            self.ciclo()
        self.assertEqual(antes, bot.CARTERA.read_bytes())
        bot.CARTERA.unlink()
        with self.assertRaises(FileNotFoundError):
            self.ciclo()

    def test_comandos_entre_ciclos_sin_modificar_la_cartera(self):
        from canal import Canal
        from consultas import atender
        from test_canal import FICTICIO, mensaje
        self.ciclo()
        def archivos():
            return {f: f.read_bytes() for f in Path(".").iterdir() if f.is_file()}
        antes = archivos()
        lote = [{"update_id": i, "message": mensaje(cmd)} for i, cmd in
                enumerate(("/start", "Ey", "/start", "/cartera"), start=10)]
        with patch.dict("os.environ", FICTICIO):
            c = Canal()
        with patch.object(c, "verificar") as verificar, \
             patch.object(c, "api", side_effect=[lote, [], []]) as api, \
             patch.object(c, "enviar") as enviar:
            self.assertEqual(atender(c, AHORA + timedelta(minutes=8)), 2)
            verificar.assert_called_once()
            self.assertIn("/ayuda", enviar.call_args_list[0].args[0])
            self.assertIn("999,48 €", enviar.call_args_list[1].args[0])
            self.assertEqual(api.call_args.kwargs["offset"], 14)
            self.assertEqual(atender(c, AHORA + timedelta(minutes=13)), 0)
            self.assertEqual(enviar.call_count, 2)
        self.assertEqual(archivos(), antes)

    def test_botones_de_la_misma_lectura_usan_la_misma_instantanea(self):
        from consultas import atender
        self.ciclo()
        c = Mock()
        def responder(fn):
            for cmd in ("cartera", "estrategia"):
                self.assertIn("hace 17 min", fn(cmd))
            return 2
        c.consultar.side_effect = responder
        with patch("consultas.leer_json", wraps=bot.leer_json) as leer:
            self.assertEqual(atender(c, AHORA + timedelta(minutes=17)), 2)
            leer.assert_called_once_with(bot.CARTERA)

    def test_consultas_indican_datos_antiguos_y_no_cargan_precios(self):
        from consultas import atender
        self.ciclo()
        c = Mock()
        def responder(fn):
            self.assertIn("más de 30 minutos", fn("cartera"))
            return 1
        c.consultar.side_effect = responder
        with patch("bot.ciclo", side_effect=AssertionError):
            self.assertEqual(atender(c, AHORA + timedelta(minutes=31)), 1)
        c.verificar.side_effect = ErrorCanal("identidad incorrecta")
        with self.assertRaises(ErrorCanal):
            atender(c, AHORA)
        c.consultar.assert_called_once()

    def test_no_sobrescribir_un_historial_truncado(self):
        antes = bot.CARTERA.read_bytes()
        bot.HISTORIAL.write_text("fecha,accion,activo,precio,cartera\n2026-12-22\n")
        with self.assertRaises(ValueError):
            self.ciclo()
        self.assertEqual(antes, bot.CARTERA.read_bytes())
