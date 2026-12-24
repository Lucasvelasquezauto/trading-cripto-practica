"""Quinto libro de práctica "equipo" (aprobado por Lucas el 24 dic 2026; diseño en BITACORA.md, "Libro 5"). Solo de
observación: no cuenta para la compuerta B y no toca los otros cuatro libros.

Reparte $100 simulados entre dos partes, con pesos por igual riesgo que se recalculan el primer día de cada mes:
- cripto: el cambio diario del libro "adaptativa" de la práctica;
- fondos: las mismas 8 señales de tendencia en 11 fondos de bolsa (1/11 cada uno). A la hora de la revisión la bolsa está
  cerrada: la señal de un cierre se ejecuta en el cierre de la siguiente sesión.
Es una cuenta de rendimientos, no una simulación orden por orden. Los precios de los fondos vienen de Yahoo; como los
cierres ajustados se reescriben con cada dividendo, los cambios se calculan siempre dentro de una misma descarga. Si la
fuente falla, el libro espera y procesa los días pendientes en la próxima revisión.
Estado en datos/paper/equipo.json; filas en equipo_diario.csv; problemas en equipo_errores.log.
"""
import datetime as dt
import json
import os
import statistics
import time
import traceback
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from bot import config as C
from bot import principal as P

E, K = P.E, C.EQUIPO
FONDOS = tuple(K["fondos"])
ESTADO = os.path.join(C.CARPETA, "equipo.json")
SEMILLA = os.path.join(C.CARPETA, "equipo_semilla.json")
DIARIO = os.path.join(C.CARPETA, "equipo_diario.csv")
ERRORES = os.path.join(C.CARPETA, "equipo_errores.log")
SERVIDORES = ("query1", "query2")


# ------------------------------------------------------------------------------------------------ precios
def _descargar(t, ahora):
    fin = int(ahora.timestamp()) + 86400
    err = None
    for k in range(4):
        url = (f"https://{SERVIDORES[k % 2]}.finance.yahoo.com/v8/finance/chart/{t}?period1={fin - 3 * 366 * 86400}"
               f"&period2={fin}&interval=1d&events=div%2Csplits")
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
                x = json.load(r)["chart"]["result"][0]
            c = x["indicators"]["adjclose"][0]["adjclose"]
            s = {dt.datetime.fromtimestamp(h, dt.UTC).date().isoformat(): v for h, v in zip(x["timestamp"], c) if v}
            if len(s) < 400:
                raise ValueError(f"solo {len(s)} cierres")
            return sorted(s.items())
        except Exception as e:
            err = e
            time.sleep(1 + 2 * k)
    raise RuntimeError(f"{t}: {str(err)[:100]}")


def precios(ahora):
    """{fondo: [(fecha, cierre ajustado)]}. Todo o nada: si falta un fondo, lanza error."""
    with ThreadPoolExecutor(4) as e:
        return dict(zip(FONDOS, e.map(lambda t: _descargar(t, ahora), FONDOS)))


# ------------------------------------------------------------------------------------------------ parte de fondos
def avanzar_fondos(w, S, desde, hasta):
    """Procesa las sesiones con desde < fecha ≤ hasta. Cambia w ({fondo: exposición}) y devuelve {fecha: rendimiento}."""
    out = {}
    for t in FONDOS:
        f, c = [x[0] for x in S[t]], [x[1] for x in S[t]]
        if desde not in f:
            raise ValueError(f"{t}: la descarga no trae el cierre del {desde}")
        s = E.senales_tendencia(c)["promedio_8"]
        for i in range(f.index(desde) + 1, len(f)):
            if f[i] > hasta:
                break
            r = c[i] / c[i - 1] - 1
            if abs(r) > 0.5:
                raise ValueError(f"{t}: cambio de {r:.0%} el {f[i]}; hay que revisar el dato")
            x = w[t] * r
            w1, o = w[t] * (1 + r) / (1 + x), s[i - 1]
            if abs(o - w1) >= C.BANDA or (o > 0) != (w1 > 0):
                x -= abs(o - w1) * K["costo_fondos"]
                w1 = o
            w[t] = w1
            out[f[i]] = out.get(f[i], 0.0) + x / len(FONDOS)
    return out


def pesos_riesgo(rend, actual):
    """[cripto, fondos] por igual riesgo con los últimos 60 días de [(fecha, cripto, fondos)]."""
    ult = rend[-K["ventana"]:]
    q = []
    for j in (1, 2):
        s = statistics.pstdev([x[j] for x in ult])
        q.append(1 / max(s, K["piso_vol"]) if s > K["quieto"] else 0.0)
    return [x / sum(q) for x in q] if sum(q) else list(actual)


def dia_libro(L, ra, rf, rend, rebalancea):
    """Un día del libro: aplica los rendimientos y, si toca, ajusta los pesos. Igual que combi() del estudio."""
    g = 1 + L["w"][0] * ra + L["w"][1] * rf
    L["w"] = [L["w"][0] * (1 + ra) / g, L["w"][1] * (1 + rf) / g]
    L["valor"] *= g
    if rebalancea:
        o = pesos_riesgo(rend, L["w"])
        L["valor"] *= 1 - K["costo_reparto"] * sum(abs(a - b) for a, b in zip(o, L["w"])) / 2
        L["w"] = o


# ------------------------------------------------------------------------------------------------ ciclo
def cargar_estado():
    if os.path.exists(ESTADO):
        with open(ESTADO, encoding="utf-8") as f:
            return json.load(f)
    return None


def guardar_estado(st):
    with open(ESTADO + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        json.dump(st, f, indent=1, ensure_ascii=False)
    os.replace(ESTADO + ".tmp", ESTADO)


def anotar(texto):
    with open(ERRORES, "a", encoding="utf-8", newline="\n") as f:
        f.write(f"--- {P.ahora_cot():%Y-%m-%d %H:%M} (Colombia)\n{texto}\n")


def correr(V, ahora, S=None):
    """Una revisión. Nunca lanza errores hacia afuera. Devuelve True si cambió algo que haya que guardar o contar."""
    try:
        return _correr(V, ahora, S)
    except Exception:
        error = "No se pudo actualizar: " + traceback.format_exc().strip().splitlines()[-1][:200]
        st = cargar_estado()
        if st is not None and st["problemas"] == [error]:
            return False
        anotar(traceback.format_exc())
        if st is None:
            with open(SEMILLA, encoding="utf-8") as f:
                st = _inicial(json.load(f))
        st["problemas"] = [error]
        guardar_estado(st)
        return True


def _inicial(sem):
    return {"version": K["version"], "primer_dia": None, "ultimo_dia": sem["hasta"], "ultima_sesion": sem["hasta"],
            "fondos": sem["w"], "rend": sem["rend"], "ultimo_adaptativa": None,
            "libro": {"valor": C.CAPITAL, "w": [0.0, 0.0]}, "problemas": []}


def _correr(V, ahora, S):
    D = V["BTC"]["fechas"][-1]
    st = cargar_estado()
    if st is None:
        with open(SEMILLA, encoding="utf-8") as f:
            st = _inicial(json.load(f))
    if st["ultimo_dia"] >= D and not st["problemas"]:
        return False
    ad = {r["fecha_cierre"]: float(r["valor_cierre"]) for r in P.leer(os.path.join(C.CARPETA, "adaptativa_diario.csv"))}
    if st["ultimo_adaptativa"] is None:
        st["ultimo_adaptativa"] = ad[st["ultimo_dia"]]
    if st["ultimo_dia"] < D and D not in ad:
        raise ValueError(f"el libro adaptativa aún no tiene el cierre del {D}")
    S = S or precios(ahora)
    filas = []
    while st["ultimo_dia"] < D:
        d = E._mas(st["ultimo_dia"], 1)
        rf = 1.0  # sesiones con fecha hasta hoy que falten (una que Yahoo publique tarde entra al día siguiente)
        for f, r in sorted(avanzar_fondos(st["fondos"], S, st["ultima_sesion"], d).items()):
            rf *= 1 + r
            st["ultima_sesion"] = f
        rf -= 1
        va = ad.get(d, st["ultimo_adaptativa"])
        ra = va / st["ultimo_adaptativa"] - 1
        st["ultimo_adaptativa"] = va
        st["rend"] = (st["rend"] + [[d, round(ra, 10), round(rf, 10)]])[-90:]
        L, cambio = st["libro"], False
        if st["primer_dia"] is None and d >= K["inicio_cierre"]:
            st["primer_dia"], cambio = d, True
            dia_libro(L, 0.0, 0.0, st["rend"], True)  # empieza en este cierre
        elif st["primer_dia"]:
            cambio = d[5:7] != st["ultimo_dia"][5:7]
            dia_libro(L, ra, rf, st["rend"], cambio)
        st["ultimo_dia"] = d
        if st["primer_dia"]:
            filas.append({"fecha_cierre": d, "hora": P.ahora_cot().strftime("%Y-%m-%d %H:%M"), "valor": round(L["valor"], 4),
                          "cambio_cripto": round(ra, 6), "cambio_fondos": round(rf, 6), "peso_cripto": round(L["w"][0], 4),
                          "peso_fondos": round(L["w"][1], 4), "repartio": int(cambio),
                          "fondos": json.dumps({t: round(x, 3) for t, x in st["fondos"].items()}),
                          "ultima_sesion": st["ultima_sesion"]})
    viejo = (dt.date.fromisoformat(D) - dt.date.fromisoformat(st["ultima_sesion"])).days
    st["problemas"] = [f"Los precios de los fondos no cambian desde el {st['ultima_sesion']}."] if viejo > 5 else []
    for f in filas:
        P.anexar(DIARIO, f)
    guardar_estado(st)
    return True


def resumen():
    """Lo que muestra el informe; None si el libro aún no ha empezado."""
    st, filas = cargar_estado(), P.leer(DIARIO)
    if st is None or not filas:
        return None
    u, serie = filas[-1], [float(r["valor"]) for r in filas]
    return {"ult": u, "valor": serie[-1], "desde_inicio": serie[-1] / C.CAPITAL - 1, "inicio": st["primer_dia"],
            "ayer": serie[-1] / serie[-2] - 1 if len(serie) > 1 else 0.0, "pesos": st["libro"]["w"], "fondos": st["fondos"],
            "por_fecha": {r["fecha_cierre"]: float(r["valor"]) for r in filas}, "problemas": st["problemas"]}
