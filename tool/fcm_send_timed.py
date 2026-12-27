#!/usr/bin/env python3
"""Envio de prueba con marca de hora para medir el DELAY de entrega.

Qué hace:
  - Escribe la hora de envio DENTRO del cuerpo del mensaje, en la zona
    horaria del telefono destino (por defecto America/Santiago, Chile),
    para compararla con la hora que muestra el telefono al recibir.
  - Prioridad HIGH en Android (android.priority=high).
  - apns-priority=10 + apns-push-type=alert en iOS: entrega inmediata.
  - Imprime hora de envio, respuesta HTTP y transcurrido.
  - Registra cada envio en tool/fcm_send_log.txt (una linea JSON por envio).

Uso (SOLO cuando se pida enviar):
  python tool/fcm_send_timed.py --credentials JSON --token TOKEN --label "test delay 1"

Este script NO se ejecuta solo: solo envia cuando lo lanzas a proposito.
"""

import argparse
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from google.auth.transport.requests import Request
from google.oauth2 import service_account

SCOPES = ["https://www.googleapis.com/auth/firebase.messaging"]
FCM_URL = "https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
LOG_FILE = Path(__file__).with_name("fcm_send_log.txt")
DEFAULT_TZ = "America/Santiago"  # zona del telefono destino (+56, Chile)


def fmt(dt, tz_label):
    # 25/12/2026 23:50:17 (America/Santiago, UTC-3)
    offset = dt.strftime("%z")
    off_txt = f"UTC{offset[:3]}:{offset[3:]}" if offset else ""
    return f"{dt.strftime('%d/%m/%Y %H:%M:%S')} ({tz_label}, {off_txt})"


def parse_args():
    p = argparse.ArgumentParser(description="Envio FCM con marca de hora para medir delay")
    p.add_argument("--credentials", required=True, help="JSON de la cuenta de servicio")
    p.add_argument("--token", help="Token FCM del dispositivo")
    p.add_argument("--topic", help="Tema FCM (sin /topics/)")
    p.add_argument("--label", default="test delay", help="Etiqueta que aparece en el mensaje")
    p.add_argument("--title", default="Accion GPS", help="Titulo de la notificacion")
    p.add_argument(
        "--tz",
        default=DEFAULT_TZ,
        help=f"Zona IANA de la hora en el mensaje (default: {DEFAULT_TZ})",
    )
    return p.parse_args()


def main():
    args = parse_args()
    if not args.token and not args.topic:
        sys.exit("Error: indica --token o --topic")

    creds_path = Path(args.credentials)
    if not creds_path.exists():
        sys.exit(f"Error: no existe el archivo de credenciales: {creds_path}")

    account_info = json.loads(creds_path.read_text(encoding="utf-8"))
    project_id = account_info["project_id"]
    creds = service_account.Credentials.from_service_account_file(
        str(creds_path), scopes=SCOPES
    )
    if not creds.valid:
        creds.refresh(Request())

    tz = ZoneInfo(args.tz)
    tz_label = args.tz

    run_id = uuid.uuid4().hex[:6]
    t_sent = datetime.now(tz)
    t_sent_utc = datetime.now(timezone.utc)
    # La hora de envio viaja DENTRO del mensaje: el telefono la muestra
    # al recibir y se compara con la hora real de llegada.
    body_text = (
        f"[{args.label} #{run_id}] "
        f"ENVIADO {fmt(t_sent, tz_label)} | UTC {t_sent_utc.strftime('%H:%M:%S')}"
    )

    message = {
        "notification": {"title": args.title, "body": body_text},
        # Android: HIGH para despertar el dispositivo y entregar de inmediato.
        "android": {
            "priority": "high",
            "notification": {"channel_id": "high_importance_channel"},
        },
        # iOS: prioridad 10 (maxima) y push-type alert = banner inmediato.
        "apns": {
            "headers": {"apns-priority": "10", "apns-push-type": "alert"},
        },
    }
    if args.token:
        message["token"] = args.token
    else:
        message["topic"] = args.topic

    print(f"enviando #{run_id} a las {fmt(t_sent, tz_label)} ...")
    t0 = time.monotonic()
    response = requests.post(
        FCM_URL.format(project_id=project_id),
        headers={
            "Authorization": f"Bearer {creds.token}",
            "Content-Type": "application/json; UTF-8",
        },
        json={"message": message},
        timeout=30,
    )
    elapsed = time.monotonic() - t0
    t_done = datetime.now(tz)

    record = {
        "run_id": run_id,
        "label": args.label,
        "sent": fmt(t_sent, tz_label),
        "sent_utc": t_sent_utc.isoformat(timespec="seconds"),
        "done": fmt(t_done, tz_label),
        "http": response.status_code,
        "elapsed_s": round(elapsed, 2),
        "target": (args.token or f"topic:{args.topic}")[:40],
    }
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    if response.status_code == 200:
        print(f"OK  enviado #{run_id} a las {fmt(t_sent, tz_label)}")
        print(f"    respuesta a las {fmt(t_done, tz_label)} (FCM respondio en {elapsed:.2f}s)")
        print(f"    mensaje: {body_text}")
        print(f"    name={response.json().get('name')}")
        print(f"    log: {LOG_FILE}")
    else:
        print(f"ERROR HTTP {response.status_code}")
        print(response.text)
        sys.exit(1)


if __name__ == "__main__":
    main()
