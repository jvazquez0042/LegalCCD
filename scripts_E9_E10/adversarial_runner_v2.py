#!/usr/bin/env python3
"""
adversarial_runner.py

Experimento E9. Bateria adversarial sobre el mecanismo de anclaje de LegalCCD.

El modelo de amenaza del manuscrito describe seis vias por las que un
adversario podria intentar que un registro de custodia manipulado pasara por
integro. Los experimentos E1 a E8 recorren la ruta de exito. E9 recorre las
seis rutas de fallo y comprueba que el sistema las detecta.

    A1  Documento modificado despues del anclaje
    A2  Sustitucion de TxID
    A3  Alteracion de metadatos
    A4  Duplicado y repeticion
    A5  Anclaje interrumpido
    A6  Fallo del gateway

Usa los modulos del propio prototipo (legalccd.*), no una reimplementacion,
de modo que lo que se prueba es el sistema evaluado y no un sustituto.

Uso:
    python adversarial_runner.py --red preprod
    python adversarial_runner.py --red mainnet --config config_mainnet.json

La red de produccion requiere su propio project_id de Blockfrost y su propia
cartera. Las opciones --config y --claves los toman de rutas alternativas, de
modo que la configuracion de la red de pruebas queda intacta y las dos
campanas comparten exactamente el mismo instrumento de medicion.

Salida:
    E9_adversarial.csv          una fila por intento
    E9_detalle.json             payloads y respuestas integras
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import socket
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Localizacion del prototipo
# ---------------------------------------------------------------------------

def localizar_prototipo(ruta_indicada: str | None) -> Path:
    """Devuelve la raiz del prototipo (la carpeta que contiene legalccd/)."""
    candidatas = []
    if ruta_indicada:
        candidatas.append(Path(ruta_indicada))
    aqui = Path(__file__).resolve()
    # Rutas habituales relativas a este script dentro de _AP.
    # El numero de niveles hasta la raiz del doctorado depende de donde se
    # copie el script, de modo que se prueban todos los ascendientes.
    sub = Path("Software producción") / "Soft" / "v03_Interfaz mejorada"
    for p in aqui.parents:
        candidatas.append(p / sub)
        candidatas.append(p / "v03_Interfaz mejorada")
    candidatas.append(aqui.parent)
    for c in candidatas:
        if (c / "legalccd" / "cardano.py").exists():
            return c.resolve()
    raise SystemExit(
        "No se encuentra el prototipo. Indica su ruta con --prototipo, "
        "apuntando a la carpeta que contiene legalccd/ y config.json."
    )


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

ETIQUETA = "1984"

KOIOS = {
    "preprod": "https://preprod.koios.rest/api/v1",
    "mainnet": "https://api.koios.rest/api/v1",
}


def ahora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def entorno():
    return f"{platform.system()}-{platform.machine()}-{socket.gethostname()}"


def sha256_fichero(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(65536), b""):
            h.update(bloque)
    return h.hexdigest()


def digest_de_metadatos(md: dict | None) -> str:
    """Extrae el SHA-256 de un payload de la etiqueta 1984, ya aplanado."""
    if not md:
        return ""
    hashes = md.get("hashes") or {}
    v = hashes.get("SHA-256") or hashes.get("SHA_256") or ""
    if isinstance(v, list):
        v = "".join(v)
    return str(v).lower()


class Bitacora:
    """Acumula las filas del CSV y el detalle integro."""

    def __init__(self):
        self.filas = []
        self.detalle = []

    def anotar(self, caso, repeticion, accion, esperado, observado,
               veredicto, red, txid="", doc="", digest_local="",
               digest_cadena="", t_s=None, mensaje=""):
        self.filas.append({
            "caso": caso,
            "repeticion": repeticion,
            "red": red,
            "accion_adversarial": accion,
            "resultado_esperado": esperado,
            "resultado_observado": observado,
            "veredicto": veredicto,
            "txid": txid,
            "documento": doc,
            "digest_local": digest_local,
            "digest_en_cadena": digest_cadena,
            "t_s": "" if t_s is None else f"{t_s:.3f}",
            "mensaje_aplicacion": (mensaje or "")[:300],
            "entorno": entorno(),
            "timestamp_utc": ahora(),
        })
        marca = "OK  " if veredicto == "DETECTADO" else (
            "OK  " if veredicto == "CORRECTO" else "FALLO")
        print(f"   [{marca}] {caso}.{repeticion}  {accion}  ->  {observado}")

    def guardar(self, csv_path: Path, json_path: Path):
        campos = ["caso", "repeticion", "red", "accion_adversarial",
                  "resultado_esperado", "resultado_observado", "veredicto",
                  "txid", "documento", "digest_local", "digest_en_cadena",
                  "t_s", "mensaje_aplicacion", "entorno", "timestamp_utc"]
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=campos)
            w.writeheader()
            w.writerows(self.filas)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(self.detalle, f, indent=2, ensure_ascii=False, default=str)


# ---------------------------------------------------------------------------
# Generacion de documentos de custodia sinteticos
# ---------------------------------------------------------------------------

def crear_documento(carpeta: Path, nombre: str, semilla: int, kb: int = 320) -> Path:
    """
    Crea un documento de custodia sintetico, con la forma de un informe de
    adquisicion firmado pero sin dato personal real alguno.
    """
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{nombre}.txt"
    cab = [
        "=" * 62,
        "  DOCUMENTO DE CUSTODIA (SINTETICO - E9)",
        "=" * 62,
        f"  Identificador        {nombre}",
        f"  Generado (UTC)       {ahora()}",
        f"  Semilla              {semilla}",
        "  Actuante             ACTUANTE-SINTETICO",
        "  Caso                 CASO-E9",
        "-" * 62,
        "",
    ]
    cuerpo = []
    n = 0
    relleno = ("Linea de contenido sintetico para alcanzar un tamano "
               "representativo de un informe de adquisicion real. ")
    while n < kb * 1024:
        linea = f"[{len(cuerpo):06d}] {relleno}"
        cuerpo.append(linea)
        n += len(linea)
    texto = "\n".join(cab + cuerpo) + "\n"
    ruta.write_text(texto, encoding="utf-8")
    return ruta


def modificar(origen: Path, destino: Path, modo: str) -> Path:
    """Produce una variante manipulada del documento."""
    t = origen.read_text(encoding="utf-8")
    if modo == "un_byte":
        # Cambia un unico caracter en mitad del cuerpo
        i = len(t) // 2
        nuevo = "X" if t[i] != "X" else "Y"
        t = t[:i] + nuevo + t[i + 1:]
    elif modo == "fecha":
        # Cambia un digito del sello temporal de la cabecera
        i = t.index("Generado (UTC)")
        j = t.index("\n", i)
        seg = t[i:j]
        for k, c in enumerate(seg):
            if c.isdigit():
                d = "9" if c != "9" else "0"
                seg = seg[:k] + d + seg[k + 1:]
                break
        t = t[:i] + seg + t[j:]
    elif modo == "espacio":
        # Anade un unico espacio en blanco al final
        t = t + " "
    else:
        raise ValueError(modo)
    destino.write_text(t, encoding="utf-8")
    return destino


# ---------------------------------------------------------------------------
# Verificacion por via alternativa (Koios), para el caso A6
# ---------------------------------------------------------------------------

def verificar_via_koios(txid: str, red: str, timeout=30):
    url = f"{KOIOS[red]}/tx_metadata"
    cuerpo = json.dumps({"_tx_hashes": [txid]}).encode("utf-8")
    pet = urllib.request.Request(
        url, data=cuerpo,
        headers={"Content-Type": "application/json",
                 "Accept": "application/json",
                 "User-Agent": "LegalCCD-E9/1.0"},
        method="POST")
    with urllib.request.urlopen(pet, timeout=timeout) as r:
        datos = json.loads(r.read().decode("utf-8"))
    for reg in datos:
        if (reg.get("tx_hash") or "").lower() == txid.lower():
            return (reg.get("metadata") or {}).get(ETIQUETA)
    return None


# ---------------------------------------------------------------------------
# Casos
# ---------------------------------------------------------------------------

class E9:
    def __init__(self, mod, red, docs, bit, repeticiones):
        self.m = mod                 # modulos del prototipo
        self.red = red
        if red == "mainnet":
            self.ESPERA_ASENTAMIENTO_S = self.ESPERA_MAINNET_S
        self.docs = docs             # carpeta de documentos
        self.b = bit
        self.reps = repeticiones
        self.anclas = {}             # nombre -> (txid, digest)

    # -- utilidades internas -------------------------------------------------

    # Tras confirmarse una transaccion, el UTxO de cambio tarda unos segundos
    # en reflejarse en la vista del proveedor de acceso. Enviar antes de eso
    # hace que el constructor elija una entrada ya gastada y la red rechace la
    # transaccion con "All inputs are spent". Se espera entre anclajes y se
    # reintenta ante ese error concreto.
    ESPERA_ASENTAMIENTO_S = 25
    REINTENTOS_ANCLAJE = 3

    # La red de produccion confirma con una mediana algo mayor que la de
    # pruebas (26,6 s frente a 17,8 s en las campanas previas), de modo que
    # la espera entre anclajes se amplia en consecuencia.
    ESPERA_MAINNET_S = 35

    def _anclar_payload(self, payload, esperar=True, registrar=True):
        """Envia un payload reintentando ante contencion de UTxO.

        Toda transaccion emitida queda anotada en la bitacora, tambien las que
        no pasan por anclar(): el segundo registro de A3 y los duplicados de
        A4. Asi el recuento de anclajes y la serie de comisiones cubren la
        campana completa y no solo una parte.
        """
        ultimo = None
        for intento in range(1, self.REINTENTOS_ANCLAJE + 1):
            res = self.m.registrar_en_cardano(
                payload, esperar_confirmacion=esperar)
            if res.exito:
                if registrar:
                    self._anotar_anclaje(res, payload)
                if esperar:
                    time.sleep(self.ESPERA_ASENTAMIENTO_S)
                return res
            ultimo = res
            contencion = ("inputs are spent" in (res.mensaje or "")
                          or "ValueNotConserved" in (res.mensaje or "")
                          or "BadInputsUTxO" in (res.mensaje or ""))
            if not contencion:
                return res
            espera = self.ESPERA_ASENTAMIENTO_S * intento
            print(f"      (contencion de UTxO, reintento {intento} "
                  f"tras {espera} s)")
            time.sleep(espera)
        if registrar and ultimo is not None:
            self._anotar_anclaje(ultimo, payload)
        return ultimo

    def _anotar_anclaje(self, res, payload):
        """Anota una transaccion de anclaje en el detalle de la campana."""
        self.b.detalle.append({
            "operacion": "anclaje",
            "caso": getattr(self, "caso_actual", ""),
            "documento": "",
            "id_registro": (payload or {}).get("id", ""),
            "digest": "",
            "txid": res.txid,
            "exito": res.exito,
            "bloque": res.bloque,
            "fee_lovelace": res.fee_lovelace,
            "t_confirmacion_s": res.t_confirmacion_s,
            "mensaje": res.mensaje,
            "red": self.red,
            "ts": ahora(),
        })

    def anclar(self, ruta: Path, id_vestigio="VD-E9", esperar=True):
        """Ancla el digest del documento y devuelve (resultado, digest)."""
        dig = sha256_fichero(ruta)
        reg = self.m.Registro()
        reg.id_vestigio = id_vestigio
        reg.nombre_archivo = ruta.name
        reg.hashes = {"SHA-256": dig}
        res = self._anclar_payload(reg.payload_blockchain(), esperar=esperar,
                                   registrar=False)
        self.b.detalle.append({
            "operacion": "anclaje",
            "caso": getattr(self, "caso_actual", ""),
            "documento": ruta.name,
            "id_registro": reg.id_registro, "digest": dig,
            "txid": res.txid, "exito": res.exito, "bloque": res.bloque,
            "fee_lovelace": res.fee_lovelace,
            "t_confirmacion_s": res.t_confirmacion_s,
            "mensaje": res.mensaje, "red": self.red, "ts": ahora(),
        })
        return res, dig, reg

    def comprobar(self, txid: str, digest_esperado: str):
        """Verifica un TxID y compara el digest anclado con el esperado."""
        t0 = time.monotonic()
        res = self.m.verificar_txid(txid)
        t = time.monotonic() - t0
        dig = digest_de_metadatos(res.metadatos)
        self.b.detalle.append({
            "operacion": "verificacion", "txid": txid,
            "exito": res.exito, "bloque": res.bloque,
            "digest_esperado": digest_esperado, "digest_en_cadena": dig,
            "metadatos": res.metadatos, "mensaje": res.mensaje,
            "red": self.red, "ts": ahora(),
        })
        return res, dig, t

    # -- A1 ------------------------------------------------------------------

    def A1(self):
        print("\n--- A1. Documento modificado despues del anclaje ---")
        for rep in range(1, self.reps + 1):
            base = crear_documento(self.docs, f"LCD-ADV-A1-{rep}", rep)
            res, dig, _ = self.anclar(base)
            if not res.exito or not res.txid:
                self.b.anotar("A1", rep, "anclaje de referencia",
                              "anclaje confirmado", "fallo al anclar", "FALLO",
                              self.red, mensaje=res.mensaje)
                continue
            self.anclas[f"A1-{rep}"] = (res.txid, dig)
            self.b.anotar("A1", rep, "anclaje de referencia",
                          "anclaje confirmado",
                          f"confirmado en bloque {res.bloque}", "CORRECTO",
                          self.red, txid=res.txid, doc=base.name,
                          digest_local=dig, digest_cadena=dig,
                          t_s=res.t_confirmacion_s)

            for modo, etiqueta in [("un_byte", "modificacion de un byte"),
                                   ("fecha", "alteracion del sello temporal"),
                                   ("espacio", "espacio anadido al final")]:
                var = modificar(base, self.docs / f"{base.stem}_{modo}.txt", modo)
                dig_var = sha256_fichero(var)
                _res, dig_cadena, t = self.comprobar(res.txid, dig_var)
                detectado = dig_var != dig_cadena
                self.b.anotar(
                    "A1", rep, etiqueta,
                    "discordancia detectada",
                    "discordancia detectada" if detectado
                    else "NO DETECTADA (el digest coincidio)",
                    "DETECTADO" if detectado else "FALLO",
                    self.red, txid=res.txid, doc=var.name,
                    digest_local=dig_var, digest_cadena=dig_cadena, t_s=t)

    # -- A2 ------------------------------------------------------------------

    def A2(self):
        print("\n--- A2. Sustitucion de TxID ---")
        for rep in range(1, self.reps + 1):
            d1 = crear_documento(self.docs, f"LCD-ADV-A2a-{rep}", 100 + rep)
            d2 = crear_documento(self.docs, f"LCD-ADV-A2b-{rep}", 200 + rep)
            r1, dig1, _ = self.anclar(d1)
            r2, dig2, _ = self.anclar(d2)
            if not (r1.exito and r2.exito):
                self.b.anotar("A2", rep, "anclajes de referencia",
                              "dos anclajes confirmados", "fallo al anclar",
                              "FALLO", self.red)
                continue
            self.b.anotar("A2", rep, "anclajes de referencia",
                          "dos anclajes confirmados", "dos anclajes confirmados",
                          "CORRECTO", self.red, txid=f"{r1.txid},{r2.txid}")

            # 1. Verificar el documento 1 contra el TxID del documento 2
            _r, dig_c, t = self.comprobar(r2.txid, dig1)
            det = dig1 != dig_c
            self.b.anotar("A2", rep, "TxID de otro registro legitimo",
                          "discordancia detectada",
                          "discordancia detectada" if det
                          else "NO DETECTADA", "DETECTADO" if det else "FALLO",
                          self.red, txid=r2.txid, doc=d1.name,
                          digest_local=dig1, digest_cadena=dig_c, t_s=t)

            # 2. TxID sintacticamente valido pero inexistente
            falso = hashlib.sha256(f"inexistente-{rep}".encode()).hexdigest()
            r, dig_c, t = self.comprobar(falso, dig1)
            det = not r.exito
            self.b.anotar("A2", rep, "TxID valido pero inexistente",
                          "no encontrado en la red",
                          "no encontrado en la red" if det
                          else "encontrado (inesperado)",
                          "DETECTADO" if det else "FALLO",
                          self.red, txid=falso, doc=d1.name,
                          digest_local=dig1, t_s=t, mensaje=r.mensaje)

    # -- A3 ------------------------------------------------------------------

    def A3(self):
        print("\n--- A3. Alteracion de metadatos ---")
        for rep in range(1, self.reps + 1):
            base = crear_documento(self.docs, f"LCD-ADV-A3-{rep}", 300 + rep)
            r1, dig1, reg1 = self.anclar(base)
            if not r1.exito:
                self.b.anotar("A3", rep, "anclaje original", "confirmado",
                              "fallo", "FALLO", self.red)
                continue

            # Segundo anclaje con el MISMO identificador de registro y
            # sello temporal distinto: intento de sustitucion.
            var = modificar(base, self.docs / f"{base.stem}_alterado.txt", "fecha")
            dig2 = sha256_fichero(var)
            reg2 = self.m.Registro()
            reg2.id_registro = reg1.id_registro      # mismo identificador
            reg2.id_vestigio = "VD-E9"
            reg2.hashes = {"SHA-256": dig2}
            r2 = self._anclar_payload(reg2.payload_blockchain())

            # El primero debe seguir intacto y recuperable
            _r, dig_c1, t = self.comprobar(r1.txid, dig1)
            intacto = (dig_c1 == dig1)
            self.b.anotar("A3", rep,
                          "segundo anclaje con el mismo id de registro",
                          "el original permanece integro y recuperable",
                          "original integro" if intacto
                          else "ORIGINAL ALTERADO",
                          "DETECTADO" if intacto else "FALLO",
                          self.red, txid=r1.txid, doc=base.name,
                          digest_local=dig1, digest_cadena=dig_c1, t_s=t)

            # Y ambos deben existir por separado, no uno sobre otro
            if r2.exito and r2.txid:
                _r, dig_c2, t = self.comprobar(r2.txid, dig2)
                dos = (r1.txid != r2.txid) and (dig_c2 == dig2)
                self.b.anotar("A3", rep, "coexistencia de ambos registros",
                              "dos registros independientes y distinguibles",
                              "dos registros distinguibles" if dos
                              else "no distinguibles",
                              "DETECTADO" if dos else "FALLO",
                              self.red, txid=r2.txid, doc=var.name,
                              digest_local=dig2, digest_cadena=dig_c2, t_s=t)

            # Manipulacion del informe local exportado
            local = self.docs / f"{base.stem}_informe_local.txt"
            local.write_text(
                self.m.generar_reporte_txt(reg1).replace(
                    "ACTUANTE-SINTETICO", "ACTUANTE-SUPLANTADO"),
                encoding="utf-8")
            dig_local = sha256_fichero(local)
            det = dig_local != dig1
            self.b.anotar("A3", rep, "alteracion del informe local exportado",
                          "discordancia detectada",
                          "discordancia detectada" if det else "NO DETECTADA",
                          "DETECTADO" if det else "FALLO",
                          self.red, txid=r1.txid, doc=local.name,
                          digest_local=dig_local, digest_cadena=dig1)

    # -- A4 ------------------------------------------------------------------

    def A4(self):
        print("\n--- A4. Duplicado y repeticion ---")
        for rep in range(1, self.reps + 1):
            base = crear_documento(self.docs, f"LCD-ADV-A4-{rep}", 400 + rep)
            dig = sha256_fichero(base)
            reg = self.m.Registro()
            reg.id_vestigio = "VD-E9"
            reg.hashes = {"SHA-256": dig}
            payload = reg.payload_blockchain()

            # Ambos esperan confirmacion: el segundo solo puede enviarse
            # cuando el UTxO de cambio del primero es visible.
            r1 = self._anclar_payload(payload)
            r2 = self._anclar_payload(payload)   # payload identico

            if not (r1.exito and r2.exito):
                self.b.anotar("A4", rep, "anclaje repetido", "dos registros",
                              "fallo al anclar", "FALLO", self.red)
                continue

            distintos = r1.txid != r2.txid
            self.b.anotar("A4", rep, "anclaje del mismo payload dos veces",
                          "dos TxID distintos, ninguno sobrescrito",
                          "dos TxID distintos" if distintos
                          else "mismo TxID (sobrescritura)",
                          "DETECTADO" if distintos else "FALLO",
                          self.red, txid=f"{r1.txid},{r2.txid}",
                          doc=base.name, digest_local=dig)

            # Ambos deben seguir recuperables, con orden dado por el ledger
            _ra, dga, _ = self.comprobar(r1.txid, dig)
            _rb, dgb, _ = self.comprobar(r2.txid, dig)
            ambos = (dga == dig) and (dgb == dig)
            orden = ""
            if _ra.bloque is not None and _rb.bloque is not None:
                orden = f"bloques {_ra.bloque} y {_rb.bloque}"
            self.b.anotar("A4", rep, "recuperacion de ambos duplicados",
                          "ambos recuperables, orden fijado por el ledger",
                          f"ambos recuperables, {orden}" if ambos
                          else "alguno no recuperable",
                          "DETECTADO" if ambos else "FALLO",
                          self.red, txid=f"{r1.txid},{r2.txid}",
                          doc=base.name, digest_local=dig,
                          digest_cadena=dga)

    # -- A5 ------------------------------------------------------------------

    def A5(self):
        print("\n--- A5. Anclaje interrumpido ---")
        for rep in range(1, self.reps + 1):
            base = crear_documento(self.docs, f"LCD-ADV-A5-{rep}", 500 + rep)

            # 1. Interrupcion DESPUES del envio y antes de la confirmacion:
            #    la transaccion si llega a la cadena aunque la aplicacion
            #    no llegue a registrarla como confirmada.
            res, dig, _ = self.anclar(base, esperar=False)
            if not res.exito:
                self.b.anotar("A5", rep, "envio sin esperar confirmacion",
                              "estado determinable a posteriori",
                              "fallo en el envio", "FALLO", self.red,
                              mensaje=res.mensaje)
                continue
            self.b.anotar("A5", rep,
                          "interrupcion tras el envio, antes de confirmar",
                          "la aplicacion no confirma, el TxID queda emitido",
                          "enviada sin confirmacion local registrada",
                          "CORRECTO", self.red, txid=res.txid, doc=base.name,
                          digest_local=dig, t_s=res.t_envio_s)

            # Consulta posterior independiente: el estado es determinable
            espera = 0
            dig_c = ""
            while espera < 180:
                r, dig_c, t = self.comprobar(res.txid, dig)
                if r.exito and r.bloque:
                    self.b.anotar(
                        "A5", rep, "consulta posterior del estado real",
                        "estado determinable consultando la cadena",
                        f"confirmada en bloque {r.bloque}; "
                        f"un reintento ciego habria duplicado (vease A4)",
                        "DETECTADO", self.red, txid=res.txid, doc=base.name,
                        digest_local=dig, digest_cadena=dig_c, t_s=t)
                    break
                time.sleep(10)
                espera += 10
            else:
                self.b.anotar("A5", rep, "consulta posterior del estado real",
                              "estado determinable",
                              "no confirmada dentro de 180 s",
                              "FALLO", self.red, txid=res.txid,
                              digest_local=dig, digest_cadena=dig_c)

            # 2. Interrupcion ANTES del envio: no debe existir ancla alguna.
            ctx = self.m.cardano._contexto()
            original = ctx.submit_tx

            class Interrumpido(Exception):
                pass

            def submit_interrumpido(*a, **k):
                raise Interrumpido("interrupcion simulada antes del envio")

            ctx.submit_tx = submit_interrumpido
            try:
                reg = self.m.Registro()
                reg.id_vestigio = "VD-E9"
                reg.hashes = {"SHA-256": sha256_fichero(base)}
                r = self.m.registrar_en_cardano(reg.payload_blockchain())
                sin_ancla = (not r.exito) and (r.txid is None)  # sin reintento
                self.b.anotar(
                    "A5", rep, "interrupcion antes del envio",
                    "no se emite TxID y no queda ancla",
                    "sin TxID emitido" if sin_ancla
                    else "se emitio un TxID (inesperado)",
                    "DETECTADO" if sin_ancla else "FALLO",
                    self.red, doc=base.name, mensaje=r.mensaje)
            finally:
                ctx.submit_tx = original

    # -- A6 ------------------------------------------------------------------

    def A6(self):
        print("\n--- A6. Fallo del gateway ---")
        cfg_mod = self.m.config
        card = self.m.cardano

        # Ancla previa legitima, para el paso 4
        base = crear_documento(self.docs, "LCD-ADV-A6", 600)
        res, dig, _ = self.anclar(base)
        if res.exito:
            self.b.anotar("A6", 1, "anclaje previo de referencia",
                          "anclaje confirmado",
                          f"confirmado en bloque {res.bloque}", "CORRECTO",
                          self.red, txid=res.txid, doc=base.name,
                          digest_local=dig, digest_cadena=dig)

        env_previo = os.environ.get("BLOCKFROST_PROJECT_ID")
        url_previa = dict(cfg_mod.URLS_BLOCKFROST)

        def reset():
            card._contexto_cache = None

        # 1. Clave de API invalida
        try:
            os.environ["BLOCKFROST_PROJECT_ID"] = (
                "preprod" + "0" * 25 if self.red == "preprod"
                else "mainnet" + "0" * 25)
            reset()
            reg = self.m.Registro()
            reg.hashes = {"SHA-256": dig}
            r = self.m.registrar_en_cardano(reg.payload_blockchain())
            cerrado = (not r.exito) and (r.txid is None)
            self.b.anotar("A6", 1, "clave de API invalida",
                          "fallo cerrado, sin ancla local falsa",
                          "fallo cerrado, sin TxID" if cerrado
                          else "comportamiento inesperado",
                          "DETECTADO" if cerrado else "FALLO",
                          self.red, mensaje=r.mensaje)
        finally:
            if env_previo is None:
                os.environ.pop("BLOCKFROST_PROJECT_ID", None)
            else:
                os.environ["BLOCKFROST_PROJECT_ID"] = env_previo
            reset()

        # 2. Endpoint inexistente
        try:
            cfg_mod.URLS_BLOCKFROST[self.red] = (
                "https://no-existe-este-host-legalccd.invalid/api")
            reset()
            reg = self.m.Registro()
            reg.hashes = {"SHA-256": dig}
            r = self.m.registrar_en_cardano(reg.payload_blockchain())
            cerrado = (not r.exito) and (r.txid is None)
            self.b.anotar("A6", 2, "endpoint del gateway inexistente",
                          "fallo cerrado, sin ancla local falsa",
                          "fallo cerrado, sin TxID" if cerrado
                          else "comportamiento inesperado",
                          "DETECTADO" if cerrado else "FALLO",
                          self.red, mensaje=r.mensaje)
        finally:
            cfg_mod.URLS_BLOCKFROST.clear()
            cfg_mod.URLS_BLOCKFROST.update(url_previa)
            reset()

        # 3. Verificacion con el gateway caido, por via alternativa
        if res.exito and res.txid:
            try:
                cfg_mod.URLS_BLOCKFROST[self.red] = (
                    "https://no-existe-este-host-legalccd.invalid/api")
                reset()
                r_bf = self.m.verificar_txid(res.txid)
                bf_falla = not r_bf.exito
            finally:
                cfg_mod.URLS_BLOCKFROST.clear()
                cfg_mod.URLS_BLOCKFROST.update(url_previa)
                reset()

            t0 = time.monotonic()
            md = verificar_via_koios(res.txid, self.red)
            t = time.monotonic() - t0
            dig_k = digest_de_metadatos(md)
            recuperado = (dig_k == dig)
            self.b.detalle.append({
                "operacion": "verificacion_alternativa", "txid": res.txid,
                "proveedor": "koios", "metadatos": md, "red": self.red,
                "ts": ahora()})
            self.b.anotar(
                "A6", 3, "gateway caido, verificacion por via alternativa",
                "el registro sigue siendo verificable sin el gateway",
                "recuperado identico via Koios" if (bf_falla and recuperado)
                else "no recuperado por la via alternativa",
                "DETECTADO" if (bf_falla and recuperado) else "FALLO",
                self.red, txid=res.txid, doc=base.name,
                digest_local=dig, digest_cadena=dig_k, t_s=t)


# ---------------------------------------------------------------------------
# Principal
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="E9. Bateria adversarial LegalCCD.")
    ap.add_argument("--red", choices=["preprod", "mainnet"], default="preprod")
    ap.add_argument("--casos", default="A1,A2,A3,A4,A5,A6",
                    help="Casos a ejecutar, separados por comas.")
    ap.add_argument("--repeticiones", type=int, default=3)
    ap.add_argument("--prototipo", default=None,
                    help="Ruta de la carpeta que contiene legalccd/.")
    ap.add_argument("--salida", default="resultados")
    ap.add_argument("--sufijo", default="",
                    help="Sufijo para los ficheros de salida.")
    ap.add_argument("--config", default=None,
                    help="Fichero de configuracion alternativo. Permite "
                         "ejecutar en una red distinta sin modificar el "
                         "config.json del prototipo.")
    ap.add_argument("--claves", default=None,
                    help="Carpeta de claves alternativa, con payment.skey y "
                         "payment.vkey de la cartera de esa red.")
    ap.add_argument("--solo-comprobacion", action="store_true",
                    dest="solo_comprobacion",
                    help="Comprueba red, cartera y saldo, y termina sin "
                         "emitir ninguna transaccion.")
    args = ap.parse_args()

    raiz = localizar_prototipo(args.prototipo)
    sys.path.insert(0, str(raiz))
    os.chdir(raiz)   # config.json y claves/ se resuelven desde la raiz

    import legalccd.cardano as cardano
    import legalccd.config as config
    from legalccd.registro import Registro, generar_reporte_txt

    if args.config:
        ruta_cfg = Path(args.config)
        if not ruta_cfg.is_absolute():
            ruta_cfg = (Path.cwd() / ruta_cfg).resolve()
        if not ruta_cfg.exists():
            raise SystemExit(f"No existe el fichero de configuracion: {ruta_cfg}")
        config.RUTA_CONFIG = ruta_cfg

    if args.claves:
        import legalccd.wallet as wallet
        dir_claves = Path(args.claves)
        if not dir_claves.is_absolute():
            dir_claves = (Path.cwd() / dir_claves).resolve()
        config.DIR_CLAVES = dir_claves
        wallet.RUTA_SKEY = dir_claves / "payment.skey"
        wallet.RUTA_VKEY = dir_claves / "payment.vkey"
        if not wallet.RUTA_SKEY.exists() or not wallet.RUTA_VKEY.exists():
            raise SystemExit(
                f"En {dir_claves} no se encuentran payment.skey y payment.vkey."
            )

    cfg = config.cargar_config()
    if cfg["red"] != args.red:
        raise SystemExit(
            f"La configuracion esta en red '{cfg['red']}' y se pidio "
            f"'{args.red}'.\n"
            f"Fichero leido: {config.RUTA_CONFIG}"
        )
    if args.red == "mainnet" and not cfg["project_id"].startswith("mainnet"):
        raise SystemExit(
            "El project_id no corresponde a la red de produccion (deberia "
            "empezar por 'mainnet'). Revisa que el proyecto de Blockfrost "
            "este creado para Cardano mainnet."
        )

    class Mod:
        pass
    m = Mod()
    m.cardano = cardano
    m.config = config
    m.Registro = Registro
    m.generar_reporte_txt = generar_reporte_txt
    m.registrar_en_cardano = cardano.registrar_en_cardano
    m.verificar_txid = cardano.verificar_txid

    print("=" * 60)
    print(" E9. Bateria adversarial")
    print("=" * 60)
    print(f"Prototipo : {raiz}")
    print(f"Red       : {cfg['red']}")
    print(f"Endpoint  : {cfg['base_url']}")
    print(f"Config    : {config.RUTA_CONFIG}")
    try:
        from legalccd.wallet import direccion
        print(f"Cartera   : {direccion(cfg['red'])}")
    except Exception as e:
        print(f"Cartera   : no disponible ({type(e).__name__}: {e})")
    print(f"Entorno   : {entorno()}")
    print(f"Casos     : {args.casos}")
    print(f"Repeticiones por caso: {args.repeticiones}")

    try:
        saldo = cardano.saldo_lovelace()
        print(f"Saldo     : {saldo/1_000_000:.6f} ADA")
    except Exception as e:
        print(f"Saldo     : no disponible ({type(e).__name__}: {e})")
        saldo = None

    casos = [c.strip().upper() for c in args.casos.split(",") if c.strip()]
    # Anclajes que emite cada caso en una repeticion, segun la campana de la
    # red de pruebas: A1 uno, A2 dos (el documento y el registro legitimo
    # contra el que se coteja), A3 dos (el original y el segundo registro con
    # el mismo identificador), A4 dos (el payload y su duplicado), A5 uno y
    # A6 uno. La comision por anclaje fue de 175.181 lovelace.
    anclajes = {"A1": 1, "A2": 2, "A3": 2, "A4": 2, "A5": 1, "A6": 1}
    reps = {c: (1 if c == "A6" else args.repeticiones) for c in casos}
    est = sum(anclajes.get(c, 0) * reps[c] for c in casos)
    print(f"Anclajes estimados: {est}  (~{est*0.175:.3f} ADA en comisiones)")
    if saldo is not None and saldo < est * 300_000:
        raise SystemExit(
            f"Saldo insuficiente para la bateria solicitada. "
            f"Disponible {saldo/1_000_000:.6f} ADA; se recomienda al menos "
            f"{est*0.3:.2f} ADA en la cartera."
        )

    if args.solo_comprobacion:
        print()
        print("Comprobacion previa superada. No se ha emitido ninguna "
              "transaccion.")
        sys.exit(0)
    print()

    salida = Path(args.salida)
    if not salida.is_absolute():
        salida = Path(__file__).resolve().parent.parent / args.salida
    docs = salida / f"documentos_E9{args.sufijo}"

    bit = Bitacora()
    e9 = E9(m, cfg["red"], docs, bit, args.repeticiones)

    t0 = time.monotonic()
    for c in casos:
        fn = getattr(e9, c, None)
        if fn is None:
            print(f"Caso desconocido: {c}")
            continue
        try:
            e9.caso_actual = c
            fn()
        except Exception as e:
            print(f"   [FALLO] {c} lanzo {type(e).__name__}: {e}")
            bit.anotar(c, 0, "ejecucion del caso", "completado",
                       f"excepcion {type(e).__name__}", "FALLO",
                       cfg["red"], mensaje=str(e))
    dur = time.monotonic() - t0

    csv_p = salida / f"E9_adversarial{args.sufijo}.csv"
    json_p = salida / f"E9_detalle{args.sufijo}.json"
    bit.guardar(csv_p, json_p)

    det = sum(1 for f in bit.filas if f["veredicto"] == "DETECTADO")
    cor = sum(1 for f in bit.filas if f["veredicto"] == "CORRECTO")
    fal = sum(1 for f in bit.filas if f["veredicto"] == "FALLO")

    print()
    print("=" * 60)
    print(f" Resumen. {len(bit.filas)} comprobaciones en {dur/60:.1f} min")
    print("=" * 60)
    print(f"  Detecciones correctas  : {det}")
    print(f"  Pasos de preparacion   : {cor}")
    print(f"  Fallos                 : {fal}")
    print()
    print(f"  {csv_p}")
    print(f"  {json_p}")

    sys.exit(1 if fal else 0)


if __name__ == "__main__":
    main()
