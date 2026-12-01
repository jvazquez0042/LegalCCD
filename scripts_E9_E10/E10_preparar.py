#!/usr/bin/env python3
"""
E10_preparar.py

Construye automaticamente los ficheros de entrada de E10 a partir de los logs
de las campanas experimentales ya realizadas. No hay que editar nada a mano.

Recorre el arbol de directorios buscando ficheros CSV, detecta en cada uno las
columnas que contienen identificadores de transaccion y digests, y produce:

    txids_preprod.csv
    txids_mainnet.csv

La deteccion no depende de los nombres de las columnas. Un identificador de
transaccion de Cardano es una cadena de exactamente 64 caracteres
hexadecimales, igual que un digest SHA-256, de modo que ambos se distinguen
por el nombre de la columna cuando lo hay y, si no, por posicion: la columna
con mas valores unicos de 64 hex es la de TxID.

Uso:
    python3 E10_preparar.py
    python3 E10_preparar.py --raiz /ruta/al/proyecto
    python3 E10_preparar.py --listar        (solo muestra lo encontrado)
"""

import argparse
import csv
import os
import re
import sys

HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")

PISTAS_TXID = ("txid", "tx_hash", "txhash", "tx_id", "transaccion", "transaction", "hash_tx")
PISTAS_DIGEST = ("digest", "sha256", "sha_256", "hash_doc", "document", "documento", "huella")
PISTAS_RED = ("red", "network", "net")

# La deteccion de red usa limites de palabra: sin ellos, un fichero llamado
# "campana_principal.csv" se clasificaria como mainnet porque contiene
# "principal". Preprod se comprueba antes que mainnet por ser mas especifico.
VALORES_PREPROD = ("preprod", "pre-prod", "preproduccion", "preproduccion",
                   "preproducción", "testnet", "pruebas")
VALORES_MAINNET = ("mainnet", "main-net", "red-principal", "red_principal")


def es_hex64(valor):
    return bool(valor) and bool(HEX64.match(valor.strip()))


def clasificar_columna(nombre):
    n = (nombre or "").strip().lower()
    for pista in PISTAS_TXID:
        if pista in n:
            return "txid"
    for pista in PISTAS_DIGEST:
        if pista in n:
            return "digest"
    return None


def analizar_csv(ruta):
    """Devuelve (filas, columna_txid, columna_digest, columna_red) o None."""
    try:
        with open(ruta, newline="", encoding="utf-8-sig", errors="replace") as f:
            muestra = f.read(8192)
            f.seek(0)
            try:
                dialecto = csv.Sniffer().sniff(muestra, delimiters=",;\t")
            except csv.Error:
                dialecto = csv.excel
            lector = csv.DictReader(f, dialect=dialecto)
            campos = lector.fieldnames or []
            if not campos:
                return None
            filas = list(lector)
    except Exception:
        return None

    if not filas:
        return None

    # Cuenta, por columna, cuantos valores tienen forma de hex de 64.
    conteo = {c: 0 for c in campos}
    unicos = {c: set() for c in campos}
    for fila in filas:
        for c in campos:
            v = (fila.get(c) or "").strip()
            if es_hex64(v):
                conteo[c] += 1
                unicos[c].add(v.lower())

    candidatas = [c for c in campos if conteo[c] > 0]
    if not candidatas:
        return None

    col_txid = None
    col_digest = None

    # Primero por nombre de columna.
    for c in candidatas:
        tipo = clasificar_columna(c)
        if tipo == "txid" and col_txid is None:
            col_txid = c
        elif tipo == "digest" and col_digest is None:
            col_digest = c

    # Si el nombre no lo resuelve, la columna con mas valores unicos es el TxID:
    # cada anclaje produce un TxID distinto, mientras que los digests pueden
    # repetirse entre repeticiones del mismo documento.
    if col_txid is None:
        restantes = [c for c in candidatas if c != col_digest]
        if restantes:
            col_txid = max(restantes, key=lambda c: len(unicos[c]))
    if col_digest is None:
        restantes = [c for c in candidatas if c != col_txid]
        if restantes:
            col_digest = max(restantes, key=lambda c: len(unicos[c]))

    col_red = None
    for c in campos:
        if any(p in (c or "").lower() for p in PISTAS_RED):
            col_red = c
            break

    return filas, col_txid, col_digest, col_red


def contiene_token(texto, tokens):
    """Busca cualquiera de los tokens como palabra completa, de modo que
    'principal' dentro de 'campana_principal' no cuente como 'mainnet'."""
    t = texto.lower()
    for token in tokens:
        if re.search(r"(?<![a-z0-9])" + re.escape(token) + r"(?![a-z0-9])", t):
            return True
    return False


def red_de_fila(fila, col_red, ruta):
    """Determina la red de un registro. Prioridad: columna explicita, despues
    nombre de directorio, despues nombre de fichero. Preprod se comprueba
    antes que mainnet por ser el termino mas especifico."""
    if col_red:
        v = (fila.get(col_red) or "").strip().lower()
        if contiene_token(v, VALORES_PREPROD):
            return "preprod"
        if contiene_token(v, VALORES_MAINNET) or v in ("main", "principal", "produccion"):
            return "mainnet"

    # El directorio pesa mas que el nombre del fichero.
    carpeta = os.path.basename(os.path.dirname(ruta))
    if contiene_token(carpeta, VALORES_PREPROD) or carpeta.lower() in ("test", "pruebas"):
        return "preprod"
    if contiene_token(carpeta, VALORES_MAINNET) or carpeta.lower() in ("main", "principal"):
        return "mainnet"

    nombre = os.path.basename(ruta)
    if contiene_token(nombre, VALORES_PREPROD):
        return "preprod"
    if contiene_token(nombre, VALORES_MAINNET):
        return "mainnet"

    # Ruta completa como ultimo recurso.
    if contiene_token(ruta, VALORES_PREPROD):
        return "preprod"
    if contiene_token(ruta, VALORES_MAINNET):
        return "mainnet"
    return "desconocida"


def main():
    parser = argparse.ArgumentParser(
        description="Construye los ficheros de entrada de E10 desde los logs existentes."
    )
    parser.add_argument("--raiz", default=".", help="Directorio desde el que buscar.")
    parser.add_argument("--listar", action="store_true",
                        help="Solo mostrar lo encontrado, sin escribir ficheros.")
    parser.add_argument("--salida-preprod", default="txids_preprod.csv")
    parser.add_argument("--salida-mainnet", default="txids_mainnet.csv")
    args = parser.parse_args()

    print(f"Buscando ficheros CSV bajo: {os.path.abspath(args.raiz)}\n")

    encontrados = {"preprod": {}, "mainnet": {}, "desconocida": {}}
    ficheros_utiles = []

    for carpeta, subcarpetas, ficheros in os.walk(args.raiz):
        subcarpetas[:] = [d for d in subcarpetas
                          if d not in (".git", "__pycache__", "node_modules", ".venv", "venv")]
        for nombre in ficheros:
            if not nombre.lower().endswith((".csv", ".tsv")):
                continue
            ruta = os.path.join(carpeta, nombre)
            resultado = analizar_csv(ruta)
            if not resultado:
                continue
            filas, col_txid, col_digest, col_red = resultado
            if not col_txid:
                continue

            aportados = 0
            for fila in filas:
                txid = (fila.get(col_txid) or "").strip().lower()
                if not es_hex64(txid):
                    continue
                digest = ""
                if col_digest:
                    d = (fila.get(col_digest) or "").strip().lower()
                    if es_hex64(d) and d != txid:
                        digest = d
                red = red_de_fila(fila, col_red, ruta)
                # Un TxID ya visto con digest se conserva; si llega sin digest
                # y ya lo teniamos con digest, no se degrada.
                previo = encontrados[red].get(txid, "")
                encontrados[red][txid] = digest or previo
                aportados += 1

            if aportados:
                ficheros_utiles.append((ruta, col_txid, col_digest, col_red, aportados))

    if not ficheros_utiles:
        print("No se ha encontrado ningun CSV con identificadores de transaccion.")
        print("Ejecuta el script desde la raiz del proyecto LegalCCD, o indica")
        print("la ruta con --raiz.")
        sys.exit(1)

    print("Ficheros aprovechados:\n")
    for ruta, ct, cd, cr, n in sorted(ficheros_utiles, key=lambda x: -x[4]):
        print(f"  {ruta}")
        print(f"      txid={ct!r}  digest={cd!r}  red={cr!r}  registros={n}")
    print()

    for red in ("preprod", "mainnet", "desconocida"):
        total = len(encontrados[red])
        con_digest = sum(1 for v in encontrados[red].values() if v)
        if total:
            print(f"  {red:14} {total:4} transacciones unicas, {con_digest} con digest")

    if encontrados["desconocida"]:
        print("\n  Aviso: hay transacciones cuya red no se ha podido determinar.")
        print("  Se escriben en txids_desconocida.csv para que las revises.")

    if args.listar:
        print("\nModo listado: no se ha escrito ningun fichero.")
        return

    destinos = {
        "preprod": args.salida_preprod,
        "mainnet": args.salida_mainnet,
        "desconocida": "txids_desconocida.csv",
    }

    print()
    for red, destino in destinos.items():
        if not encontrados[red]:
            continue
        with open(destino, "w", newline="", encoding="utf-8") as f:
            escritor = csv.writer(f)
            escritor.writerow(["txid", "digest_esperado"])
            for txid in sorted(encontrados[red]):
                escritor.writerow([txid, encontrados[red][txid]])
        print(f"Escrito {destino} con {len(encontrados[red])} transacciones.")

    print("\nSiguiente paso:")
    if encontrados["preprod"]:
        print("  python3 verificacion_koios.py --red preprod --entrada txids_preprod.csv")
    if encontrados["mainnet"]:
        print("  python3 verificacion_koios.py --red mainnet --entrada txids_mainnet.csv")


if __name__ == "__main__":
    main()
