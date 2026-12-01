#!/usr/bin/env python3
"""
limpiar_log.py

Retira del registro de ejecucion la credencial de acceso al indexador.

La biblioteca cliente la incluye en el texto de algunos avisos, de modo que
queda escrita en el fichero de salida aunque nunca se imprima de forma
explicita. Un registro de ejecucion acompana al conjunto de datos publicado,
asi que la credencial se sustituye antes de que el fichero salga de la
maquina.

Uso:
    python limpiar_log.py <fichero_log> <credencial>
"""

import sys
from pathlib import Path

MARCA = "[redacted]"


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("Uso: python limpiar_log.py <fichero_log> <credencial>")

    ruta = Path(sys.argv[1])
    credencial = sys.argv[2].strip()

    if not ruta.exists():
        raise SystemExit(f"No existe el fichero: {ruta}")
    if len(credencial) < 8:
        raise SystemExit("La credencial indicada es demasiado corta.")

    texto = ruta.read_text(encoding="utf-8", errors="replace")
    apariciones = texto.count(credencial)
    if apariciones:
        ruta.write_text(texto.replace(credencial, MARCA), encoding="utf-8")

    print(f"Credencial retirada del registro: {apariciones} aparicion(es).")


if __name__ == "__main__":
    main()
