"""Lectura de datos públicos en EUR. Horario continuo ordinario de Xetra."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, date, time, timedelta, timezone
import http.client
import json
import math
from urllib import error, request
from zoneinfo import ZoneInfo

UTC = timezone.utc
MADRID = ZoneInfo("Europe/Madrid")
BERLIN = ZoneInfo("Europe/Berlin")


@dataclass(frozen=True)
class Activo:
    nombre: str
    simbolo: str
    peso: float
    binance: str = ""

    @property
    def cripto(self):
        return bool(self.binance)


ACTIVOS = (
    Activo("Bitcoin", "BTC-EUR", .10, "BTCEUR"),
    Activo("Ethereum", "ETH-EUR", .10, "ETHEUR"),
    Activo("Solana", "SOL-EUR", .10, "SOLEUR"),
    Activo("S&P 500", "SXR8.DE", .35),
    Activo("MSCI World", "EUNL.DE", .35),
)
NOMBRES = tuple(a.nombre for a in ACTIVOS)
BINANCE = "https://data-api.binance.vision/api/v3/"


@dataclass(frozen=True)
class Cotizacion:
    precio: float
    instante: datetime
    cierres: tuple
    sesion: date
    fuente: str
    abierta: bool
    fechas: tuple = ()


class ErrorPrecio(ValueError):
    """Mensaje acotado y sin datos del proveedor."""


def precio(n):
    x = float(n)
    if not math.isfinite(x) or x <= 0:
        raise ErrorPrecio("precio inválido")
    return x


def descargar(url):
    peticion = request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; Botfin/2.0)",
                                            "Accept": "application/json"})
    try:
        with request.urlopen(peticion, timeout=7) as r:
            return json.loads(r.read(3_000_000))
    except error.HTTPError as ex:
        raise ErrorPrecio(f"HTTP {ex.code}") from None
    except (OSError, http.client.HTTPException, ValueError):
        raise ErrorPrecio("sin respuesta válida") from None


def pascua(y):
    # Algoritmo gregoriano de Meeus/Jones/Butcher.
    a = y % 19
    b, c = divmod(y, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes, dia = divmod(h + l - 7 * m + 114, 31)
    return date(y, mes, dia + 1)


def sesion_xetra(dia):
    if dia.weekday() >= 5 or (dia.month, dia.day) in {
            (1, 1), (5, 1), (12, 24), (12, 25), (12, 26), (12, 31)}:
        return False
    return (dia - pascua(dia.year)).days not in (-2, 1)


def horario(dia):
    # Se abrevia la última sesión del año como precaución, incluida la del 30/12/2026.
    final = dia.month == 12 and dia.day >= 28 and (
        dia.day == 30 or dia.weekday() == 4)
    return (datetime.combine(dia, time(9), BERLIN),
            datetime.combine(dia, time(14) if final else time(17, 30), BERLIN))


def ultima_sesion(dia):
    dia -= timedelta(days=1)
    while not sesion_xetra(dia):
        dia -= timedelta(days=1)
    return dia


def validar(a, ahora, marca, valor, pares, fuente, periodo=None):
    """Separa el precio de valoración de la posibilidad de operar."""
    zona = UTC if a.cripto else BERLIN
    dia = ahora.astimezone(zona).date()
    fecha = marca.astimezone(zona).date()
    edad = (ahora - marca).total_seconds()
    if edad < -90:
        raise ErrorPrecio("marca horaria futura")
    if a.cripto:
        esperada = dia - timedelta(days=1)
        if edad > 600:
            raise ErrorPrecio("precio con más de 10 min")
        abierta = True
    else:
        inicio, fin = horario(dia)
        esperada = ultima_sesion(dia)
        regular = sesion_xetra(dia) and inicio <= ahora < fin
        if fecha < esperada or (fecha != dia and ahora >= fin and sesion_xetra(dia)):
            raise ErrorPrecio("cotización de una sesión anterior")
        if regular and edad > 1500 and ahora >= inicio + timedelta(minutes=25):
            raise ErrorPrecio("precio con más de 25 min")
        # Exigimos coincidencia entre calendario, horario publicado y hora del último precio.
        abierta = False
        if regular and fecha == dia and inicio <= marca < fin and edad <= 1500:
            if not periodo:
                raise ErrorPrecio("horario no confirmado")
            ini, limite = periodo["start"], periodo["end"]
            abierta = ini <= ahora.timestamp() < limite and ini <= marca.timestamp() < limite
            if not abierta:
                raise ErrorPrecio("horario del proveedor incoherente")
    historico = {}
    for d, p in pares:
        if d < dia and p is not None:
            historico[d] = precio(p)
    fechas = sorted(historico)[-1150:]
    if len(fechas) < 400:
        raise ErrorPrecio("histórico insuficiente")
    if fechas[-1] != esperada:
        raise ErrorPrecio(f"último cierre {fechas[-1]}, esperado {esperada}")
    if a.cripto and (fechas[-1] - fechas[-200]).days != 199:
        raise ErrorPrecio("faltan velas recientes")
    return Cotizacion(precio(valor), marca, tuple(historico[d] for d in fechas),
                      fechas[-1], fuente, abierta, tuple(fechas))


def binance(a, ahora):
    k = descargar(f"{BINANCE}klines?symbol={a.binance}&interval=1d&limit=1000")
    trade = descargar(f"{BINANCE}trades?symbol={a.binance}&limit=1")[-1]
    marca = datetime.fromtimestamp(trade["time"] / 1000, UTC)
    pares = [(datetime.fromtimestamp(v[0] / 1000, UTC).date(), v[4])
             for v in k if v[6] < ahora.timestamp() * 1000]
    return validar(a, ahora, marca, trade["price"], pares, "Binance")


def tramo(a, host, consulta, intervalo="1d"):
    url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{a.simbolo}?{consulta}&interval={intervalo}"
    r = descargar(url)["chart"]["result"][0]
    m = r["meta"]
    if m["currency"] != "EUR" or m["symbol"].upper() != a.simbolo:
        raise ErrorPrecio("divisa o símbolo incorrecto")
    zona = UTC if a.cripto else BERLIN
    pares = [(datetime.fromtimestamp(t, zona), p)
             for t, p in zip(r["timestamp"], r["indicators"]["quote"][0]["close"], strict=True)]
    if intervalo == "1d":
        pares = [(t.date(), p) for t, p in pares]
    return m, pares


def completar(a, ahora, host, pares):
    """Recuperar cierres omitidos en la serie diaria usando la sesión siguiente.

    chartPreviousClose corresponde a la sesión anterior al inicio del gráfico.
    Se verifica la fecha de la primera vela y se contrasta con la última vela
    de 5 minutos de la sesión omitida. Esta vela nunca sustituye al cierre.
    """
    dia = ahora.astimezone(BERLIN).date()
    validos = {d for d, v in pares if v is not None}
    faltan = []
    siguiente = dia
    for _ in range(4):
        anterior = ultima_sesion(siguiente)
        if anterior not in validos:
            faltan.append((anterior, siguiente))
        siguiente = anterior
    if not faltan:
        return pares, ""
    _, velas = tramo(a, host, "range=5d", "5m")
    por_hora = {t: v for t, v in velas if v is not None}
    extra = []
    for falta, despues in faltan:
        inicio, final = horario(despues)
        ultima = horario(falta)[1] - timedelta(minutes=5)
        if ultima not in por_hora or not sesion_xetra(despues) or inicio >= ahora:
            raise ErrorPrecio(f"falta confirmar el cierre del {falta}")
        consulta = f"period1={int(inicio.timestamp())}&period2={int(min(final, ahora).timestamp())}"
        m, sesion = tramo(a, host, consulta, "5m")
        if not sesion or sesion[0][0].date() != despues or not m.get("chartPreviousClose"):
            raise ErrorPrecio(f"falta confirmar el cierre del {falta}")
        cierre = precio(m["chartPreviousClose"])
        if abs(cierre / precio(por_hora[ultima]) - 1) > .015:
            raise ErrorPrecio(f"discrepancia en el cierre del {falta}")
        extra.append((falta, cierre))
    return pares + extra, " · cierre contrastado"


def yahoo(a, ahora, host):
    # Pedir días explícitos y superponer el tramo más reciente. Los rangos largos
    # de Yahoo pueden llegar con caché o agregados a una frecuencia inferior.
    inicio = int((ahora - timedelta(days=5*365)).timestamp())
    consulta = f"period1={inicio}&period2={int(ahora.timestamp())}" if host == "query1" else "range=5y"
    _, pares = tramo(a, host, consulta)
    m, recientes = tramo(a, host, "range=1mo")
    if len(pares) > 250 and (pares[-1][0] - pares[-250][0]).days > 420:
        raise ErrorPrecio("el histórico no tiene frecuencia diaria")
    pares, nota = (pares + recientes, "") if a.cripto else completar(a, ahora, host, pares + recientes)
    return validar(a, ahora, datetime.fromtimestamp(m["regularMarketTime"], UTC),
                   m["regularMarketPrice"], pares, "Yahoo Finance" + nota,
                   (m.get("currentTradingPeriod") or {}).get("regular"))


def obtener(a, ahora):
    motivos = []
    fuentes = ([lambda: binance(a, ahora)] if a.cripto else []) + [
        lambda: yahoo(a, ahora, "query1"), lambda: yahoo(a, ahora, "query2")]
    for consultar in fuentes:
        try:
            return consultar()
        except ErrorPrecio as ex:
            motivos.append(str(ex))
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError, OverflowError):
            motivos.append("respuesta incompleta")
    raise ErrorPrecio(" / ".join(dict.fromkeys(motivos)))


def instantanea(ahora):
    datos, fallos = {}, {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        peticiones = {pool.submit(obtener, a, ahora): a.nombre for a in ACTIVOS}
        for tarea in as_completed(peticiones):
            nombre = peticiones[tarea]
            try:
                datos[nombre] = tarea.result()
            except ErrorPrecio as ex:
                fallos[nombre] = str(ex)
    return datos, fallos
