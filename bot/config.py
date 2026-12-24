"""Parámetros de la práctica sin dinero (fase 2). Cambiarlos solo con aprobación del dueño del proyecto: si cambian a
mitad de la práctica, la práctica deja de servir como prueba."""
import os

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARPETA = os.path.join(RAIZ, "datos", "paper")
REPORTES = os.path.join(RAIZ, "reportes")

# Etapa 2 (desde el 16 nov 2026): los tres libros vuelven a empezar con $100 en el mismo momento, con el cierre del
# 15 nov 2026, para compararlos en igualdad de condiciones. La compuerta B cuenta de nuevo desde aquí.
ETAPA = 2
INICIO = "2026-11-16"  # primer día de la práctica de esta etapa (fecha de Colombia de la primera revisión)
INICIO_CIERRE = "2026-11-15"  # cierre diario con el que arrancan los tres libros
# Etapa 1 (3 oct – 15 nov 2026), cerrada: copia fija que el bot ya no escribe.
ETAPA1 = {"desde": "2026-10-03", "hasta": "2026-11-15",
          "datos": os.path.join(RAIZ, "datos", "paper_etapa1"),
          "reportes": os.path.join(REPORTES, "diario_etapa1")}
CAPITAL = 100.0  # USD simulados por libro
LIBROS = {
    "tendencia": "Tendencia (la estrategia)",
    "mantener": "Mantener BTC+ETH (para comparar)",
}
ACTIVOS = ("BTC", "ETH")

# Ejecución simulada como en Binance contado
COMISION = 0.001  # por lado; en la compra se cobra en la moneda comprada
MIN_ORDEN = 5.0  # USDT (filtro NOTIONAL, consultado el 3 oct 2026)
PASO = {"BTC": 0.00001, "ETH": 0.0001}  # LOT_SIZE
# Libro "ideal": lo que habría hecho el estudio con precios de cierre y su costo supuesto
COSTO_IDEAL = 0.0015
BANDA = 0.10  # igual que el estudio
RESIDUO = 0.01  # un peso menor que 1% es un sobrante de redondeo: cuenta como cero (aprobado por Lucas, 23 dic 2026)

HORA_REVISION = "19:10"  # Colombia (UTC−5) = 00:10 UTC: 10 minutos después del cierre diario de Binance (00:00 UTC)

# Compuerta B (pasar a dinero real), versión aprobada por Lucas el 23 dic 2026: días y puntualidad cuentan desde el 2 dic
# (cuando empezó la alarma externa) y ya no se piden 5 ajustes, porque dependen del mercado y no de que el bot funcione.
INICIO_COMPUERTA = "2026-12-02"
DIAS_MINIMOS = 28
TOLERANCIA_PP = 1.5  # diferencia máxima libro vs. ideal, en puntos porcentuales
ATRASO_MAX_H = 3  # una revisión cuenta "a tiempo" si ocurre antes de 3 h después de la hora fijada
A_TIEMPO_MIN = 0.90
# Rango aprobado por Lucas el 23 dic 2026 para encender el bot de tendencia con dinero real. Es informativo: no es una
# condición de la compuerta. Se recalcula con herramientas/entrada.py el día de conectar.
ENTRADA = {"rango": {"BTC": (48500, 60000), "ETH": (1520, 1700)}, "vence": "2027-01-20", "monto": 200}

# Tercer libro "adaptativa" (Estrategia 3 de BITACORA.md; instalado el 15 nov 2026). Es solo de observación: no cuenta
# para la compuerta B y no cambia nada de los libros "tendencia" y "mantener". Lado al alza = mismos objetivos que
# "tendencia"; lado a la baja = cortos en el perpetuo con la regla de abajo (versión elegida por
# herramientas/estudio3.py; veredicto en reportes/estrategia3-2026-11-15.md). Desde la etapa 2 los precios y la
# financiación del perpetuo son los de Hyperliquid (cobro cada hora), la plataforma cuyas condiciones ya supone.
ADAPTATIVA = {
    "nombre": "Adaptativa (alza + baja)",
    "version": "3A",
    "regla": {"ruptura": 20, "senales": 1, "cierre": 10, "atr": 2.5, "tam": 0.15, "f200": True, "ffin": True},
    "veredicto": ("Prueba histórica: versión 3A (fijada antes de mirar datos) · no pasó (cumplió 2 de 5 condiciones). "
                  "Se practica para compararla con la tendencia, no para pasar a dinero real."),
    "comision_corto": 0.0005,   # por lado, sobre el nocional (condiciones de Hyperliquid)
    "min_orden_corto": 10.0,    # USD, para abrir un corto
    "paso_corto": {"BTC": 0.00001, "ETH": 0.0001},
    "costo_ideal_corto": 0.0010,  # libro ideal: el costo del estudio (perpetuo 0,10% por lado)
}

# Cuarto libro "probabilística" (Estrategia 4 de BITACORA.md; reglas fijadas el 23 dic 2026 antes de probarla). Solo de
# observación, como la adaptativa. Empieza con $100 en el cierre indicado: antes de esa fecha el bot no la corre.
PROBABILISTICA = {
    "nombre": "Probabilística (alza + baja)",
    "version": "4A",
    "inicio_cierre": "2026-12-24",
    "regla": {"horizonte": 10, "fuerza": 200.0, "fuerza0": 50.0, "minimo": 365, "p_alza": 0.53, "p_baja": 0.45,
              "kelly": 0.5, "tope_alza": 0.50, "tope_baja": 0.25, "minimo_peso": 0.10},
    "comision_corto": 0.0005,
    "min_orden_corto": 10.0,
    "paso_corto": {"BTC": 0.00001, "ETH": 0.0001},
    "costo_ideal_corto": 0.0010,
    "veredicto": ("Prueba histórica: no pasó (0 de 5 condiciones). De 2023 a oct 2026 habría ganado 18% al año con una "
                  "caída de 42%, contra 42% al año y caída de 29% de la tendencia. Se practica para compararla, no para "
                  "pasar a dinero real."),
}

# Quinto libro "equipo" (Libro 5 de BITACORA.md; aprobado por Lucas el 24 dic 2026). Solo de observación. Empieza con $100
# en el cierre indicado; antes de esa fecha el bot solo comprueba que puede leer los precios de los fondos.
EQUIPO = {
    "nombre": "Equipo (cripto + fondos)",
    "version": "5A",
    "inicio_cierre": "2026-12-28",
    "fondos": {"SPY": "acciones de EE. UU.", "QQQ": "tecnología", "GLD": "oro", "SLV": "plata", "USO": "petróleo",
               "CPER": "cobre", "FXE": "euro", "FXY": "yen", "EWJ": "acciones de Japón", "EWG": "acciones de Alemania",
               "IEF": "bonos de EE. UU."},
    "ventana": 60, "piso_vol": 0.002, "quieto": 0.0003,  # una parte que casi no se mueve en 60 días queda sin peso
    "costo_fondos": 0.0005, "costo_reparto": 0.0015,
    "veredicto": ("Prueba histórica: no pasó la prueba original (la de ganarle a la tendencia por cada punto de caída). De "
                  "nov 2019 a dic 2026 habría ganado 15% al año con una caída de 13%, contra 50% y 44% de la adaptativa "
                  "sola: casi toda la calma viene de poner menos en cripto. Se practica para compararla."),
}
