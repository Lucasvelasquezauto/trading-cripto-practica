"""Cuarto libro de práctica "probabilística" (alza + baja), Estrategia 4 de BITACORA.md (reglas fijadas el 23 dic 2026
antes de probarla). Solo de observación: no cuenta para la compuerta B y no toca los otros tres libros.

Cada día estima, con una regresión lineal bayesiana sobre 11 indicadores técnicos, la probabilidad de que BTC y ETH
suban en los próximos 10 días y cuánto; apuesta solo si la probabilidad lo respalda (alza ≥ 53%, baja ≤ 45%) y con un
tamaño de medio Kelly con topes. La historia completa se vuelve a aprender en cada revisión, solo con lo ya ocurrido.
- Alza: contado de Binance. Baja: perpetuo de Hyperliquid con su financiación horaria. Sin apalancamiento.
- modelo(), objetivos() y paso_ideal() son las mismas funciones que usa herramientas/estudio4.py.
Estado en datos/paper/probabilistica.json; filas en probabilistica_diario.csv, _ideal.csv y _operaciones.csv; problemas
en probabilistica_errores.log. Solo biblioteca estándar.
"""
import datetime as dt
import json
import math
import os
import traceback

from bot import config as C
from bot import principal as P
from bot import adaptativa as AD

E, F, A = P.E, P.F, C.ACTIVOS
K = C.PROBABILISTICA
R_ = K["regla"]
ESTADO = os.path.join(C.CARPETA, "probabilistica.json")
DIARIO = os.path.join(C.CARPETA, "probabilistica_diario.csv")
IDEAL = os.path.join(C.CARPETA, "probabilistica_ideal.csv")
OPERACIONES = os.path.join(C.CARPETA, "probabilistica_operaciones.csv")
ERRORES = os.path.join(C.CARPETA, "probabilistica_errores.log")
CAMPOS_DIARIO = (["fecha_cierre", "hora", "atraso_h"] + [f"{x}_{a}" for x in ("prob", "esperado", "objetivo") for a in A]
                 + [f"precio_{a}" for a in A] + ["opero", "valor", "valor_cierre", "ideal", "pesos", "problemas"])
CAMPOS_IDEAL = ["fecha"] + [f"{x}_{a}" for x in ("prob", "objetivo", "peso") for a in A] + ["opero", "valor"]
RESIDUO = 0.01  # un peso menor que 1% es un sobrante de redondeo: cuenta como cero


# ------------------------------------------------------------------------------------------------ indicadores
def _rec(x, tope=3.0):
    return max(-tope, min(tope, x))


def _ema(c, n):
    k, out = 2 / (n + 1), [c[0]]
    for x in c[1:]:
        out.append(out[-1] + k * (x - out[-1]))
    return out


def _desv(r, i, n):
    v = r[i - n + 1:i + 1]
    m = sum(v) / n
    return math.sqrt(sum((x - m) ** 2 for x in v) / n)


def indicadores(c, cuales=None):
    """(filas, sigma): por día, los indicadores normalizados (None sin historia) y la volatilidad diaria EWMA."""
    n = len(c)
    r = [0.0] + [math.log(c[i] / c[i - 1]) for i in range(1, n)]
    v = sum(x * x for x in r[1:31]) / 30
    sig = [None] * n
    for i in range(31, n):
        v = 0.94 * v + 0.06 * r[i] * r[i]
        sig[i] = max(0.01, math.sqrt(v))
    acum = [0.0]
    for x in c:
        acum.append(acum[-1] + x)
    e12, e26 = _ema(c, 12), _ema(c, 26)
    sube = baja = 0.0
    rsi = [50.0] * n
    for i in range(1, n):  # RSI de Wilder, 14 días
        d = c[i] - c[i - 1]
        sube, baja = (sube * 13 + max(d, 0)) / 14, (baja * 13 + max(-d, 0)) / 14
        rsi[i] = 100 * sube / (sube + baja) if sube + baja > 0 else 50.0
    filas = [None] * n
    for i in range(200, n):
        s = sig[i]
        x = [math.log(c[i] / c[i - k]) / (s * math.sqrt(k)) for k in (3, 7, 28, 90)]
        x += [math.log(c[i] * m / (acum[i + 1] - acum[i + 1 - m])) / (s * math.sqrt(m / 3)) for m in (50, 200)]
        for m in (20, 55):
            lo, hi = min(c[i - m + 1:i + 1]), max(c[i - m + 1:i + 1])
            x.append((2 * (c[i] - lo) / (hi - lo) - 1) / 0.6 if hi > lo else 0.0)
        x += [(rsi[i] - 50) / 12, (e12[i] - e26[i]) / (1.14 * s * c[i]),
              math.log(max(1e-4, _desv(r, i, 20)) / max(1e-4, _desv(r, i, 100))) / 0.35]
        if cuales:
            x = [x[j] for j in cuales]
        filas[i] = [1.0] + [_rec(z) for z in x]
    return filas, sig


# ------------------------------------------------------------------------------------------------ modelo
def _cholesky(M):
    n = len(M)
    L = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            s = M[i][j] - sum(L[i][k] * L[j][k] for k in range(j))
            L[i][j] = math.sqrt(s) if i == j else s / L[j][j]
    return L


def _adelante(L, b):
    y = []
    for i in range(len(b)):
        y.append((b[i] - sum(L[i][k] * y[k] for k in range(i))) / L[i][i])
    return y


def _atras(L, y):
    n = len(y)
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (y[i] - sum(L[k][i] * x[k] for k in range(i + 1, n))) / L[i][i]
    return x


def phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def modelo(precios, R=R_, desde=0):
    """{activo: [None o (P(sube), m, s, sigma_H)]} por día. En el día i solo entran etiquetas con t + H ≤ i."""
    H = R["horizonte"]
    X, S = {}, {}
    for a in A:
        X[a], S[a] = indicadores(precios[a], R.get("cuales"))
    n = len(precios[A[0]])
    d = len(next(x for x in X[A[0]] if x))
    w = 1 / (2 * H)
    XX, Xy, yy, peso, dias = [[0.0] * d for _ in range(d)], [0.0] * d, 0.0, 0.0, 0
    salida = {a: [None] * n for a in A}

    def sumar(t, signo):
        nonlocal yy, peso
        for a in A:
            x = X[a][t]
            y = _rec(math.log(precios[a][t + H] / precios[a][t]) / (S[a][t] * math.sqrt(H)))
            for j in range(d):
                q = signo * w * x[j]
                Xy[j] += q * y
                fila = XX[j]
                for k in range(j + 1):
                    fila[k] += q * x[k]
            yy += signo * w * y * y
            peso += signo * w

    for i in range(200 + H, n):
        sumar(i - H, 1)
        dias += 1
        if R.get("ventana") and dias > R["ventana"]:
            sumar(i - H - R["ventana"], -1)
        if dias < R["minimo"] or i < desde:
            continue
        M = [[XX[j][k] if k <= j else XX[k][j] for k in range(d)] for j in range(d)]
        for j in range(d):
            M[j][j] += R["fuerza0"] if j == 0 else R["fuerza"]
        L = _cholesky(M)
        b = _atras(L, _adelante(L, Xy))
        ajuste = yy - 2 * sum(b[j] * Xy[j] for j in range(d)) + sum(
            b[j] * b[k] * (XX[j][k] if k <= j else XX[k][j]) for j in range(d) for k in range(d))
        s2 = ajuste / peso
        for a in A:
            x = X[a][i]
            u = _adelante(L, x)
            m, s = sum(p * q for p, q in zip(b, x)), math.sqrt(s2 * (1 + sum(z * z for z in u)))
            salida[a][i] = (phi(m / s), m, s, S[a][i] * math.sqrt(H))
    return salida


def objetivo(est, R=R_):
    """Peso objetivo de un activo (+ alza en contado, − baja en perpetuo) con la estimación del día."""
    if est is None:
        return 0.0
    p, m, s, sh = est
    f = R["kelly"] * (m + sh / 2) / (sh * s * s) / 1.8
    if p >= R["p_alza"]:
        f = min(R["tope_alza"], max(0.0, f))
    elif p <= R["p_baja"]:
        f = max(-R["tope_baja"], min(0.0, f))
    else:
        return 0.0
    return f if abs(f) >= R["minimo_peso"] else 0.0


# ------------------------------------------------------------------------------------------------- libros
def libro_nuevo():
    return {"usdt": C.CAPITAL, **{a: 0.0 for a in A}, "ajustes": 0, "inicial": False, "cortos": {}}


def valor(L, ps, pp):
    return AD.valor(L, ps, pp)


def pesos(L, ps, pp):
    """{activo: peso con signo} del libro."""
    v = valor(L, ps, pp)
    return {a: L[a] * ps[a] / v - (L["cortos"][a]["cant"] * pp[a] / v if a in L["cortos"] else 0.0) for a in A}


def cambia(actual, obj):
    """¿Hay que mover este activo? Abre, cierra, cambia de lado o se aleja ≥ 10 puntos."""
    actual = 0.0 if abs(actual) < RESIDUO else actual
    signo = (actual > 0) - (actual < 0)
    return signo != (obj > 0) - (obj < 0) or abs(obj - actual) >= C.BANDA


def paso_ideal(L, obj, ps, pp, fin, costo_x=1.0):
    """Un cierre: financiación del día de los cortos (sobre el nocional del cierre anterior) y ajuste a los objetivos
    con los costos del estudio (contado 0,15%, perpetuo 0,10%). Devuelve los activos que movió."""
    for a, k in L["cortos"].items():
        pago = k["cant"] * k["ref"] * fin[a]
        L["usdt"] += pago
        k["ref"] = pp[a]
    act = pesos(L, ps, pp)
    mover = [a for a in A if cambia(act[a], obj[a])]
    if not mover:
        return []
    V = valor(L, ps, pp)
    costo = 0.0
    for a in mover:
        costo += abs(max(obj[a], 0) - max(act[a], 0)) * C.COSTO_IDEAL * costo_x
        costo += abs(min(obj[a], 0) - min(act[a], 0)) * K["costo_ideal_corto"] * costo_x
    L["usdt"] -= V * costo
    V -= V * costo
    for a in mover:
        L["usdt"] += L[a] * ps[a]
        L[a] = max(obj[a], 0.0) * V / ps[a]
        L["usdt"] -= L[a] * ps[a]
        k = L["cortos"].pop(a, None)
        if k:
            L["usdt"] += k["cant"] * (k["entrada"] - pp[a])
        if obj[a] < 0:
            L["cortos"][a] = {"cant": -obj[a] * V / pp[a], "entrada": pp[a], "ref": pp[a]}
    P._contar(L)
    return mover


def _piso(x, paso):
    return round(math.floor(max(0.0, x) / paso + 1e-9) * paso, 8)


def paso_paper(L, obj, eventos, cot, cotp, fecha, ahora_ms):
    """La revisión del día como en la realidad: financiación horaria cobrada o pagada, precio de compra o de venta del
    momento, comisiones, pasos de cantidad y órdenes mínimas ($5 contado, $10 para abrir o aumentar un corto)."""
    ps, pp = {a: sum(cot[a]) / 2 for a in A}, {a: sum(cotp[a]) / 2 for a in A}
    ops = []

    def op(a, lado, cant, precio, fee, nota=""):
        ops.append({"activo": a, "lado": lado, "cantidad": cant, "precio": precio, "monto": cant * precio, "comision": fee,
                    "nota": nota})
    for a, k in L["cortos"].items():
        for t, tasa, marca in eventos[a]:
            if k["fin_ms"] < t <= ahora_ms:
                pago = k["cant"] * (marca or pp[a]) * tasa
                L["usdt"] += pago
                k["fin"] += pago
                k["fin_ms"] = t
    act, V = pesos(L, ps, pp), valor(L, ps, pp)
    mover = [a for a in A if cambia(act[a], obj[a])]
    com = K["comision_corto"]
    for a in mover:  # primero lo que reduce: recomprar cortos y vender contado
        k = L["cortos"].get(a)
        meta = max(0.0, -obj[a]) * V / pp[a]
        if k and meta < k["cant"]:
            cant = k["cant"] if meta == 0 else _piso(k["cant"] - meta, K["paso_corto"][a])
            if cant > 0:
                precio, parte = cotp[a][1], cant / k["cant"]
                fee = cant * precio * com
                neto = cant * (k["entrada"] - precio) + parte * (k["fin"] - k["com"]) - fee
                L["usdt"] += cant * (k["entrada"] - precio) - fee
                op(a, "cierra corto" if meta == 0 else "reduce corto", cant, precio, fee,
                   f"resultado {neto:+.2f} USD con financiación y comisiones")
                if meta == 0:
                    del L["cortos"][a]
                else:
                    k["cant"] = round(k["cant"] - cant, 8)
                    k["fin"] *= 1 - parte
                    k["com"] *= 1 - parte
        meta = max(0.0, obj[a]) * V / ps[a]
        if L[a] > meta:
            precio = cot[a][0]
            cant = _piso(L[a] - meta, C.PASO[a])
            if cant * precio >= C.MIN_ORDEN:
                fee = cant * precio * C.COMISION
                L[a] -= cant
                L["usdt"] += cant * precio - fee
                op(a, "venta", cant, precio, fee)
    for a in mover:  # después lo que aumenta: comprar contado y abrir cortos
        if obj[a] > 0 and obj[a] * V > L[a] * ps[a]:
            precio = cot[a][1]
            reservado = sum(k["cant"] * pp[b] for b, k in L["cortos"].items())
            cant = _piso(min(obj[a] * V - L[a] * ps[a], L["usdt"] - reservado) / precio, C.PASO[a])
            if cant * precio >= C.MIN_ORDEN:
                L[a] += cant * (1 - C.COMISION)
                L["usdt"] -= cant * precio
                op(a, "compra", cant, precio, cant * precio * C.COMISION)
            else:
                op(a, "compra", 0, precio, 0, f"omitida: menor que la orden mínima de ${C.MIN_ORDEN:.0f}")
        elif obj[a] < 0:
            k = L["cortos"].get(a)
            precio = cotp[a][0]
            falta = -obj[a] * V / pp[a] - (k["cant"] if k else 0.0)
            cant = _piso(falta, K["paso_corto"][a])
            if falta <= 0:
                continue
            if cant * precio < K["min_orden_corto"]:
                op(a, "abre corto", 0, precio, 0, f"omitida: menor que la orden mínima de ${K['min_orden_corto']:.0f}")
                continue
            fee = cant * precio * com
            L["usdt"] -= fee
            if k:
                k["entrada"] = (k["entrada"] * k["cant"] + precio * cant) / (k["cant"] + cant)
                k["cant"] = round(k["cant"] + cant, 8)
                k["com"] += fee
                op(a, "aumenta corto", cant, precio, fee)
            else:
                L["cortos"][a] = {"cant": cant, "entrada": precio, "fecha": fecha, "fin": 0.0, "com": fee,
                                  "fin_ms": ahora_ms}
                op(a, "abre corto", cant, precio, fee)
    if any(o["cantidad"] for o in ops):
        P._contar(L)
    return ops


# ------------------------------------------------------------------------------------------------- ciclo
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


def correr(V, ahora, cot=None, cotp=None):
    """Una revisión. Nunca lanza errores hacia afuera. Devuelve True si cambió algo que haya que guardar o contar."""
    try:
        return _correr(V, ahora, cot, cotp)
    except Exception:
        st = cargar_estado()
        error = "Error del libro probabilística: " + traceback.format_exc().strip().splitlines()[-1]
        if st is not None and st.get("problemas") == [error]:
            return False
        anotar(traceback.format_exc())
        if st is not None:
            st["problemas"] = [error]
            guardar_estado(st)
        return True


def _correr(V, ahora, cot, cotp):
    D = V["BTC"]["fechas"][-1]
    if D < K["inicio_cierre"]:
        return False  # todavía no empieza
    problemas = AD.actualizar_datos(ahora)
    X = AD.series(V)
    iD = X["idx"][D]
    st = cargar_estado()
    huella = AD._huella(st)
    if st is None:
        if not AD.completo(X, iD):
            texto = f"Libro probabilística sin iniciar: faltan datos del perpetuo del {D}. " + " ".join(problemas)
            if os.path.exists(ERRORES) and texto in open(ERRORES, encoding="utf-8").read():
                return False
            anotar(texto)
            return True
        st = {"creado": ahora.isoformat(), "version": K["version"], "parametros": R_, "primer_dia": D, "ultimo_ideal": None,
              "ultimo_paper": None, "libro": libro_nuevo(), "ideal": libro_nuevo(), "problemas": []}
    antes = st["problemas"]
    i = X["idx"][st["ultimo_ideal"]] + 1 if st["ultimo_ideal"] else iD
    if i <= iD or st["ultimo_paper"] != D:
        est = modelo({a: V[a]["cierre"] for a in A}, desde=min(i, iD))
        obj = {a: [objetivo(e) for e in est[a]] for a in A}
    while i <= iD:  # libro ideal: cada cierre pendiente, en orden
        if not AD.completo(X, i):
            problemas.append(f"Aún no están el cierre o la financiación del perpetuo del {X['fechas'][i]}; el libro "
                             "probabilística lo procesa en la próxima revisión.")
            break
        ps, pp = {a: X[a]["P"][i] for a in A}, {a: X[a]["perp"][i] for a in A}
        movio = paso_ideal(st["ideal"], {a: obj[a][i] for a in A}, ps, pp, {a: X[a]["fin"][i] for a in A})
        w = pesos(st["ideal"], ps, pp)
        AD.anexar(IDEAL, CAMPOS_IDEAL, {
            "fecha": X["fechas"][i], **{f"prob_{a}": round(est[a][i][0], 4) for a in A},
            **{f"objetivo_{a}": round(obj[a][i], 4) for a in A}, **{f"peso_{a}": round(w[a], 4) for a in A},
            "opero": int(bool(movio)), "valor": round(valor(st["ideal"], ps, pp), 4)})
        st["ultimo_ideal"] = X["fechas"][i]
        i += 1

    if st["ultimo_ideal"] == D and (st["ultimo_paper"] is None or D > st["ultimo_paper"]):
        try:
            cot, cotp = cot or P.cotizacion(), cotp or AD.cotizacion_perp()
        except Exception as e:
            problemas.append(f"No se pudo leer el precio en vivo ({str(e)[:120]}); el libro probabilística opera en la "
                             "próxima revisión.")
            cotp = None
        if cotp:
            L, hora = st["libro"], P.ahora_cot().strftime("%Y-%m-%d %H:%M")
            hoy = {a: obj[a][iD] for a in A}
            ops = paso_paper(L, hoy, {a: X[a]["eventos"] for a in A}, cot, cotp, D, int(ahora.timestamp() * 1000))
            for o in ops:
                AD.anexar(OPERACIONES, AD.CAMPOS_OPS, {"hora": hora, "fecha_cierre": D, "libro": "probabilistica", **{
                    x: (round(y, 8) if isinstance(y, float) else y) for x, y in o.items()}})
            ms, mp = {a: sum(cot[a]) / 2 for a in A}, {a: sum(cotp[a]) / 2 for a in A}
            ps, pp = {a: X[a]["P"][iD] for a in A}, {a: X[a]["perp"][iD] for a in A}
            meta = dt.datetime.fromisoformat(E._mas(D, 1) + "T00:10:00+00:00")
            AD.anexar(DIARIO, CAMPOS_DIARIO, {
                "fecha_cierre": D, "hora": hora, "atraso_h": round(max(0.0, (ahora - meta).total_seconds() / 3600), 2),
                **{f"prob_{a}": round(est[a][iD][0], 4) for a in A},
                **{f"esperado_{a}": round(math.exp(est[a][iD][1] * est[a][iD][3]) - 1, 4) for a in A},
                **{f"objetivo_{a}": round(hoy[a], 4) for a in A}, **{f"precio_{a}": round(ms[a], 2) for a in A},
                "opero": int(any(o["cantidad"] for o in ops)), "valor": round(valor(L, ms, mp), 4),
                "valor_cierre": round(valor(L, ps, pp), 4), "ideal": round(valor(st["ideal"], ps, pp), 4),
                "pesos": json.dumps({a: round(w, 4) for a, w in pesos(L, ms, mp).items()}),
                "problemas": " | ".join(problemas)})
            st["ultimo_paper"] = D
    st["problemas"] = problemas
    if AD._huella(st) == huella:
        return False
    st["ultima_corrida"] = P.ahora_cot().strftime("%Y-%m-%d %H:%M")
    guardar_estado(st)
    if problemas and problemas != antes:
        anotar("\n".join(problemas))
    return True


def resumen():
    """Lo que muestra el informe; None si el libro aún no ha empezado."""
    st, filas = cargar_estado(), P.leer(DIARIO)
    if st is None or not filas:
        return None
    u, serie = filas[-1], [float(r["valor"]) for r in filas]
    return {"st": st, "ult": u, "valor": serie[-1], "desde_inicio": serie[-1] / C.CAPITAL - 1,
            "ayer": serie[-1] / serie[-2] - 1 if len(serie) > 1 else 0.0, "pesos": json.loads(u["pesos"]),
            "dif_ideal": (float(u["valor_cierre"]) - float(u["ideal"])) / C.CAPITAL, "inicio": st["primer_dia"],
            "ops_hoy": [o for o in P.leer(OPERACIONES) if o["hora"] == u["hora"]], "ajustes": st["libro"]["ajustes"],
            "por_fecha": {r["fecha_cierre"]: float(r["valor"]) for r in filas}, "problemas": st.get("problemas", [])}
