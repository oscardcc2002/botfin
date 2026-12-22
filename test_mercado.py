from datetime import date, datetime, timedelta
import unittest
from unittest.mock import patch

from mercado import (ACTIVOS, UTC, BERLIN, ErrorPrecio, horario, sesion_xetra,
                     validar, obtener, ultima_sesion, binance, yahoo, completar)


class PruebasPrecios(unittest.TestCase):
    def setUp(self):
        self.hoy = date(2026, 12, 22)
        self.ahora = datetime(2026, 12, 22, 12, 0, tzinfo=BERLIN)
        self.etf = ACTIVOS[3]
        self.periodo = dict(zip(("start", "end"), (x.timestamp() for x in horario(self.hoy))))
        self.pares = [(self.hoy - timedelta(days=i), 100.) for i in range(650, 0, -1)]

    def cot(self, hora, minuto, retraso=15, periodo=True):
        t = self.ahora.replace(hour=hora, minute=minuto)
        return validar(self.etf, t, t - timedelta(minutes=retraso), 103, self.pares,
                       "Prueba", self.periodo if periodo else None)

    def test_sesion_retrasos_y_cierre(self):
        self.assertTrue(self.cot(12, 0).abierta)
        self.assertFalse(self.cot(9, 5).abierta)
        self.assertFalse(self.cot(17, 30, 2).abierta)
        self.assertFalse(self.cot(17, 50, 20).abierta)
        with self.assertRaises(ErrorPrecio):
            self.cot(12, 0, 26)
        with self.assertRaises(ErrorPrecio):
            self.cot(12, 0, periodo=False)

    def test_calendario_y_horario_de_verano(self):
        for d in ("2026-12-24", "2026-12-25", "2026-12-26", "2026-12-31", "2027-01-01",
                  "2027-03-26", "2027-03-29"):
            self.assertFalse(sesion_xetra(date.fromisoformat(d)))
        self.assertEqual(ultima_sesion(date(2027, 3, 30)), date(2027, 3, 25))
        self.assertEqual(horario(date(2026, 12, 30))[1].hour, 14)
        self.assertEqual(horario(date(2026, 7, 1))[0].astimezone(UTC).hour, 7)
        self.assertEqual(horario(self.hoy)[0].astimezone(UTC).hour, 8)

    def test_no_operar_en_festivo(self):
        t = self.ahora.replace(day=24)
        pares = self.pares + [(self.hoy.replace(day=23), 102)]
        c = validar(self.etf, t, t - timedelta(days=1), 102, pares, "Prueba")
        self.assertFalse(c.abierta)

    def test_descarta_datos_rotos(self):
        for valor, retraso, p in [(0, 0, self.pares), (float("nan"), 0, self.pares),
                                 (-1, 0, self.pares), (1, -3, self.pares),
                                 (100, 11, self.pares), (100, 0, self.pares[:-1]),
                                 (100, 0, self.pares[-35:])]:
            with self.assertRaises(ErrorPrecio):
                validar(ACTIVOS[0], self.ahora, self.ahora - timedelta(minutes=retraso),
                        valor, p, "Prueba")

    def test_yahoo(self):
        marca = self.ahora.timestamp()
        meta = {"currency": "EUR", "symbol": "SXR8.DE", "regularMarketPrice": 110,
                "regularMarketTime": marca, "currentTradingPeriod": {"regular": self.periodo}}
        chart = {"meta": meta, "timestamp": [marca-i*86400 for i in range(650, -1, -1)],
                 "indicators": {"quote": [{"close": [100]*650 + [666]}]}}
        with patch("mercado.descargar", return_value={"chart": {"result": [chart]}}):
            c = yahoo(self.etf, self.ahora, "query1")
            self.assertTrue(c.abierta)
            self.assertEqual(c.cierres[-1], 100)
            meta["currency"] = "USD"
            with self.assertRaises(ErrorPrecio):
                obtener(self.etf, self.ahora)

    def test_une_el_cierre_que_faltaba(self):
        meta = {"regularMarketPrice": 121, "regularMarketTime": self.ahora.timestamp(),
                "currentTradingPeriod": {"regular": self.periodo}}
        with patch("mercado.tramo", side_effect=[({}, self.pares[:-2]), (meta, self.pares[-4:])]):
            c = yahoo(self.etf, self.ahora, "query1")
            self.assertEqual(len(c.cierres), 650)
            self.assertEqual(c.sesion, self.hoy - timedelta(days=1))

    def test_huecos_diarios_se_contrastan_sin_inventar_cierres(self):
        p = self.pares[:-4]
        velas = [(self.ahora.replace(day=d, hour=17, minute=25), 100.) for d in (18, 21)]
        def simular(valor=100.25, dia=21):
            return [({}, velas), ({"chartPreviousClose": 100.12}, [(self.ahora, 103)]),
                    ({"chartPreviousClose": valor}, [(self.ahora.replace(day=dia), 100)])]
        with patch("mercado.tramo", side_effect=simular()):
            nuevos, nota = completar(self.etf, self.ahora, "query1", p)
        self.assertEqual(dict(nuevos)[self.hoy.replace(day=18)], 100.25)
        self.assertEqual(dict(nuevos)[self.hoy.replace(day=21)], 100.12)
        self.assertIn("contrastado", nota)
        for datos in (simular(80.), simular(dia=22), [({}, [])]):
            with patch("mercado.tramo", side_effect=datos), self.assertRaises(ErrorPrecio):
                completar(self.etf, self.ahora, "query1", p)

    def test_binance_y_respaldo(self):
        marca = self.ahora.timestamp() * 1000
        datos = [[marca-i*86_400_000, 0, 0, 0, 100+i, 0, marca-i*86_400_000+43_200_000]
                 for i in range(650, -1, -1)]
        with patch("mercado.descargar", side_effect=[datos, [{"price": "120", "time": marca}]]):
            q = binance(ACTIVOS[0], self.ahora)
            self.assertEqual(q.cierres[-1], 101)
            self.assertEqual(q.precio, 120)
        with patch("mercado.binance", side_effect=ErrorPrecio("fuente caída")), \
             patch("mercado.yahoo", return_value=q):
            self.assertEqual(obtener(ACTIVOS[0], self.ahora), q)
