#!/usr/bin/env python3
"""
verificacion_koios.py

Experimento E10. Verificacion independiente de anclajes LegalCCD a traves de
Koios, sin credenciales y sin infraestructura del operador.

Recupera los metadatos de la etiqueta 1984 para una lista de identificadores de
transaccion y, si se le proporciona el digest esperado, comprueba la
concordancia campo a campo.

Nivel publico de Koios: no requiere clave de API. 5.000 peticiones diarias,
100 peticiones cada 10 segundos, tiempo maximo de consulta 30 segundos.
Referencia: https://koios.rest/tiers.html

Uso:
    python3 verificacion_koios.py --red preprod --entrada txids_preprod.csv
    python3 verificacion_koios.py --red mainnet --entrada txids_mainnet.csv
    python3 verificacion_koios.py --red preprod --txid <hash>

Formato del CSV de entrada (cabecera obligatoria, digest_esperado opcional):
    txid,digest_esperado
    fcff59cf...,a1b2c3...
    489eb0b9...,

Salida: _LOGS/E10_multiproveedor.csv
"""

import argparse
import csv
import json
import os
import platform
import socket
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

ETIQUETA_LEGALCCD = "1984"

ENDPOINTS = {
    "mainnet": "https://api.koios.rest/api/v1",
    "preprod": "https://preprod.koios.rest/api/v1",
    "preview": "https://preview.koios.rest/api/v1",
}

# El nivel publico permite 100 peticiones cada 10 segundos. Se envian lotes de
# 25 hashes por peticion con una pausa deliberadamente conservadora.
TAMANO_LOTE = 25
PAUSA_ENTRE_LOTES_S = 1.5
TIMEOUT_S = 30
REINTENTOS = 3


def ahora_utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def identificador_maquina():
    """Identifica el entorno de ejecucion, para acreditar que la verificacion
    se repitio desde una maquina distinta."""
    return f"{platform.system()}-{platform.machine()}-{socket.gethostname()}"


def consultar_metadatos(base_url, hashes):
    """Consulta el endpoint tx_metadata de Koios para un lote de hashes.

    No se envia cabecera Authorization: el nivel publico no la requiere y su
    ausencia es parte de lo que el experimento acredita.
    """
    url = f"{base_url}/tx_metadata"
    cuerpo = json.dumps({"_tx_hashes": hashes}).encode("utf-8")
    peticion = urllib.request.Request(
        url,
        data=cuerpo,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "LegalCCD-E10/1.0",
        },
        method="POST",
    )

    ultimo_error = None
    for intento in range(1, REINTENTOS + 1):
        inicio = time.monotonic()
        try:
            with urllib.request.urlopen(peticion, timeout=TIMEOUT_S) as respuesta:
                datos = json.loads(respuesta.read().decode("utf-8"))
                return datos, time.monotonic() - inicio, None
        except urllib.error.HTTPError as e:
            detalle = e.read().decode("utf-8", errors="replace")[:200]
            ultimo_error = f"HTTP {e.code}: {detalle}"
            # 429 indica limite de tasa alcanzado: espera progresiva.
            if e.code == 429:
                time.sleep(10 * intento)
                continue
            break
        except Exception as e:
            ultimo_error = f"{type(e).__name__}: {e}"
            time.sleep(2 * intento)

    return None, None, ultimo_error


def extraer_payload_legalccd(registro):
    """Extrae el payload de la etiqueta 1984 de una respuesta de Koios.

    Koios devuelve, por transaccion, un objeto con 'tx_hash' y 'metadata',
    siendo 'metadata' un diccionario cuyas claves son las etiquetas.
    """
    metadata = registro.get("metadata") or {}
    if ETIQUETA_LEGALCCD in metadata:
        return metadata[ETIQUETA_LEGALCCD]
    # Tolerancia por si la etiqueta llega como entero.
    if 1984 in metadata:
        return metadata[1984]
    return None


def localizar_digest(payload):
    """Busca el digest del documento dentro del payload.

    El payload de LegalCCD contiene identificador de aplicacion y version,
    identificador de registro, identificador de vestigio, sello temporal UTC y
    los valores hash. Esta funcion no asume un nombre de clave concreto: busca
    cualquier valor que tenga forma de digest hexadecimal.
    """
    candidatos = []

    def recorrer(nodo, ruta=""):
        if isinstance(nodo, dict):
            for clave, valor in nodo.items():
                recorrer(valor, f"{ruta}.{clave}" if ruta else str(clave))
        elif isinstance(nodo, list):
            # Un digest fragmentado llega como lista ordenada de trozos.
            if nodo and all(isinstance(x, str) for x in nodo):
                unido = "".join(nodo)
                if len(unido) >= 32 and all(c in "0123456789abcdefABCDEF" for c in unido):
                    candidatos.append((ruta, unido.lower()))
            for i, valor in enumerate(nodo):
                recorrer(valor, f"{ruta}[{i}]")
        elif isinstance(nodo, str):
            if len(nodo) in (32, 40, 64, 128) and all(
                c in "0123456789abcdefABCDEF" for c in nodo
            ):
                candidatos.append((ruta, nodo.lower()))

    recorrer(payload)
    return candidatos


def cargar_entrada(ruta):
    filas = []
    with open(ruta, newline="", encoding="utf-8") as f:
        lector = csv.DictReader(f)
        if "txid" not in (lector.fieldnames or []):
            raise SystemExit(
                f"El fichero {ruta} debe tener una columna 'txid'. "
                f"Columnas encontradas: {lector.fieldnames}"
            )
        for fila in lector:
            txid = (fila.get("txid") or "").strip().lower()
            if not txid:
                continue
            filas.append(
                {
                    "txid": txid,
                    "digest_esperado": (fila.get("digest_esperado") or "").strip().lower(),
                }
            )
    return filas


def main():
    parser = argparse.ArgumentParser(
        description="E10. Verificacion independiente de anclajes LegalCCD via Koios."
    )
    parser.add_argument(
        "--red", choices=sorted(ENDPOINTS), default="preprod",
        help="Red de Cardano a consultar.",
    )
    parser.add_argument("--entrada", help="CSV con columnas txid y digest_esperado.")
    parser.add_argument("--txid", help="Un unico identificador de transaccion.")
    parser.add_argument(
        "--salida", default="_LOGS/E10_multiproveedor.csv",
        help="Fichero de resultados.",
    )
    parser.add_argument(
        "--volcado", default="_LOGS/E10_payloads.json",
        help="Volcado integro de los payloads recuperados.",
    )
    args = parser.parse_args()

    if not args.entrada and not args.txid:
        raise SystemExit("Indica --entrada o --txid.")

    if args.txid:
        filas = [{"txid": args.txid.strip().lower(), "digest_esperado": ""}]
    else:
        filas = cargar_entrada(args.entrada)

    if not filas:
        raise SystemExit("No hay transacciones que verificar.")

    base_url = ENDPOINTS[args.red]
    maquina = identificador_maquina()
    print(f"Red: {args.red}  Endpoint: {base_url}")
    print(f"Maquina: {maquina}")
    print(f"Transacciones a verificar: {len(filas)}")
    print("Autenticacion: ninguna (nivel publico de Koios)\n")

    esperados = {f["txid"]: f["digest_esperado"] for f in filas}
    todos_los_hashes = [f["txid"] for f in filas]

    recuperados = {}
    latencias = {}
    errores = {}
    payloads_brutos = {}

    for inicio in range(0, len(todos_los_hashes), TAMANO_LOTE):
        lote = todos_los_hashes[inicio : inicio + TAMANO_LOTE]
        n_lote = inicio // TAMANO_LOTE + 1
        print(f"Lote {n_lote}: {len(lote)} transacciones...", end=" ", flush=True)

        datos, latencia, error = consultar_metadatos(base_url, lote)

        if error:
            print(f"ERROR  {error}")
            for h in lote:
                errores[h] = error
        else:
            print(f"{len(datos)} respuestas en {latencia:.2f} s")
            for h in lote:
                latencias[h] = latencia / max(len(lote), 1)
            for registro in datos:
                h = (registro.get("tx_hash") or "").lower()
                payloads_brutos[h] = registro
                recuperados[h] = extraer_payload_legalccd(registro)

        if inicio + TAMANO_LOTE < len(todos_los_hashes):
            time.sleep(PAUSA_ENTRE_LOTES_S)

    os.makedirs(os.path.dirname(args.salida) or ".", exist_ok=True)

    resumen = {"concordante": 0, "discordante": 0, "recuperado": 0, "fallo": 0}

    with open(args.salida, "w", newline="", encoding="utf-8") as f:
        escritor = csv.writer(f)
        escritor.writerow([
            "txid", "red", "proveedor", "maquina", "etiqueta_1984_presente",
            "digest_recuperado", "digest_esperado", "concordancia",
            "latencia_consulta_s", "error", "timestamp_utc",
        ])

        for txid in todos_los_hashes:
            esperado = esperados.get(txid, "")
            error = errores.get(txid, "")
            payload = recuperados.get(txid)
            presente = payload is not None

            digest_recuperado = ""
            if presente:
                candidatos = localizar_digest(payload)
                if esperado:
                    coincidentes = [v for _, v in candidatos if v == esperado]
                    digest_recuperado = coincidentes[0] if coincidentes else (
                        candidatos[0][1] if candidatos else ""
                    )
                elif candidatos:
                    # Sin digest esperado, se reporta el de 64 caracteres
                    # (SHA-256) si existe, por ser el valor por defecto.
                    sha256 = [v for _, v in candidatos if len(v) == 64]
                    digest_recuperado = sha256[0] if sha256 else candidatos[0][1]

            if error:
                concordancia = "FALLO_CONSULTA"
                resumen["fallo"] += 1
            elif not presente:
                concordancia = "SIN_ETIQUETA_1984"
                resumen["fallo"] += 1
            elif not esperado:
                concordancia = "RECUPERADO_SIN_COTEJO"
                resumen["recuperado"] += 1
            elif digest_recuperado == esperado:
                concordancia = "CONCORDANTE"
                resumen["concordante"] += 1
            else:
                concordancia = "DISCORDANTE"
                resumen["discordante"] += 1

            escritor.writerow([
                txid, args.red, "koios", maquina, presente,
                digest_recuperado, esperado, concordancia,
                f"{latencias.get(txid, 0):.4f}", error, ahora_utc(),
            ])

    with open(args.volcado, "w", encoding="utf-8") as f:
        json.dump(payloads_brutos, f, indent=2, ensure_ascii=False)

    print(f"\nResultados en {args.salida}")
    print(f"Payloads integros en {args.volcado}")
    print("\nResumen:")
    print(f"  Concordantes:             {resumen['concordante']}")
    print(f"  Discordantes:             {resumen['discordante']}")
    print(f"  Recuperados sin cotejo:   {resumen['recuperado']}")
    print(f"  Fallos:                   {resumen['fallo']}")

    if resumen["discordante"] or resumen["fallo"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
