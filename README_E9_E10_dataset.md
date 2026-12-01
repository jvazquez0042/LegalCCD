# LegalCCD v0.5 — E9 and E10 datasets

This version adds to the v0.4 deposit the data of two experiments reported in
the manuscript *Privacy-Aware Integrity Anchoring of Digital Custody Records*
(Vázquez-Pérez and González-Arrieta, 2026):

- **E9**, the adversarial battery, run on the Cardano
  pre-production network and on mainnet with the same instrument.
- **E10**, the provider-independent verification of every anchored record
  through a second, credential-free access provider.

Everything in v0.4 remains valid and is not repeated here.

## Contents

```
E9_adversarial/
  preprod_2026-11-27/     run on pre-production, 27 Nov 2026, 18:42–19:06 UTC
    E9_adversarial_P2.csv   one row per check (49 rows)
    E9_detalle_P2.json      payloads and full provider responses
    E9_log_P2.txt           console log of the run
    documents/              the 34 synthetic documents used in the run
  mainnet_2026-11-30/     run on mainnet, 30 Nov 2026, 10:14–10:38 UTC
    E9_adversarial_M.csv    one row per check (49 rows)
    E9_detalle_M.json
    E9M_log.txt
    E9M_comprobacion.txt    pre-run check of network, wallet and balance
    documents/
E10_provider_independence/
  E10_preprod.csv          105 records of the pre-production campaign
  E10_mainnet.csv          37 records of the mainnet campaign
  E10_fee_payload.csv      9 records of the fee/payload series
  *_payloads.json          metadata retrieved for each record
  E10_log.txt
scripts_E9_E10/
  adversarial_runner_v2.py  E9 runner (uses the prototype modules, legalccd.*)
  verificacion_koios.py     E10 verifier (Python standard library only)
  E10_preparar.py           builds the E10 input lists from the campaign logs
  limpiar_log.py            removes the indexer credential from run logs
```

Column names and log messages are in Spanish, as produced by the prototype.
The meaning of each CSV column is given below.

## E9: adversarial battery

Six cases, three repetitions each, on each network:

| Case | Attack | Expected outcome |
|---|---|---|
| A1 | Document modified after anchoring (one byte, trailing space, timestamp) | Digest mismatch detected |
| A2 | Transaction ID substituted (another legitimate record; valid but non-existent ID) | Mismatch or not-found detected |
| A3 | Metadata altered (second anchor with the same record ID; forged local report) | Both records coexist on-chain; forged report detected |
| A4 | Same payload anchored twice | Two distinct transactions, both recoverable |
| A5 | Anchoring interrupted before submission and after submission | Real state recovered by later query |
| A6 | Gateway failure (invalid API key, non-existent endpoint) | Failure reported; record verifiable by an alternative route |

Each network produced 49 checks: 39 with verdict `DETECTADO` (the attack or
failure was detected) and 10 with verdict `CORRECTO` (reference anchors and
recovery checks behaved as expected). No check on either network returned an
unexpected outcome. Together, 98 checks.

Pre-production transactions fall in blocks 5,463,011–5,463,073; mainnet
transactions in blocks 14,267,590–14,267,664. Each run submitted 25 anchoring
transactions; they are the entries with a `fee_lovelace` field in
`E9_detalle_*.json` (22 confirmed; the other three are the A5 interruptions after
submission, recovered by later query). The CSV links 19 of them to a check. Every
transaction ID can be looked up on any Cardano explorer for the corresponding
network.

**Columns** of `E9_adversarial_*.csv`: `caso` (case), `repeticion`
(repetition), `red` (network), `accion_adversarial` (adversarial action),
`resultado_esperado` / `resultado_observado` (expected / observed outcome),
`veredicto` (verdict), `txid`, `documento` (file in `documents/`),
`digest_local` (SHA-256 of the file as presented), `digest_en_cadena`
(SHA-256 retrieved from the ledger), `t_s` (seconds), `mensaje_aplicacion`
(application message), `entorno` (environment), `timestamp_utc`.

**Documents.** All documents are synthetic and contain no personal data. The
SHA-256 digest of 31 of the 34 files in each `documents/` folder appears in the
corresponding `E9_detalle_*.json`. The other three, `LCD-ADV-A3-*_informe_local.txt`,
are the forged local reports of case A3: they are the adversary's output and
were never anchored, so their digests are not expected on-chain.

## E10: provider-independent verification

Every record of the pre-production campaign, the mainnet campaign and the
fee/payload series was retrieved through the public tier of the Koios API,
which needs no credentials, from a machine other than the one that anchored
them. The label-1984 metadata was present in all 151 records, with no errors.
In 75 pre-production records the full SHA-256 digest was recomputed from the
document and matched (`CONCORDANTE`). The other 76 are marked
`RECUPERADO_SIN_COTEJO`: retrieved, but with no digest recomputation, because
the document itself was not available on the verifying machine. Across the
three files, 135 records were also cross-checked against the local records by
custody-record identifier, all matching. Median query latency was 17.5 ms.

**Columns** of `E10_*.csv`: `txid`, `red`, `proveedor` (provider), `maquina`
(machine), `etiqueta_1984_presente` (label present), `digest_recuperado`,
`digest_esperado`, `concordancia` (match status), `latencia_consulta_s`
(query latency, s), `error`, `timestamp_utc`.

## Redactions

Before deposit, the following were replaced in logs and CSV files. Nothing
else was changed.

| Original | Replaced by |
|---|---|
| Local project folder | `<project>` |
| Local Python installation folder | `<python>` |
| User home folder and user name | `<home>`, `<user>` |
| Workstation host name | `workstation` |
| Indexer access credential | `[redacted]` |

The credential had already been removed from the logs by `limpiar_log.py` at
run time; the key name that remains in `E9_log_P2.txt` carries no value. No
signing key, wallet seed or access credential is included in this deposit.

## Reproducing

`verificacion_koios.py` runs with Python 3.10 or later and no third-party
packages. Given the CSV files of this deposit, it retrieves every record again
from the public ledger. `adversarial_runner_v2.py` needs the LegalCCD
prototype of v0.4, a funded wallet and a Blockfrost project ID for the target
network; see the usage notes at the top of the script.

## Licence

The same licence as v0.4, as declared on the Zenodo record.
