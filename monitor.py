import hashlib
import html
import json
import os
from pathlib import Path
from urllib.parse import urljoin
import requests
from playwright.sync_api import sync_playwright

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

# Activa con variable de entorno TEST_TELEGRAM=true para enviar mensaje de prueba
TEST_TELEGRAM = os.environ.get("TEST_TELEGRAM", "false").lower() == "true"
STATE_FILE = Path(__file__).parent / "state.json"

# Ticketeras: basta con que aparezca "rawayana"
TICKETERAS = {
    "Ticketmundo VE": "https://ve.ticketmundo.com/",
    "MakeTicket": "https://www.maketicket.com.ve/",
    "Ticketplate": "https://www.ticketplate.com/",
    "Mi Tickera": "https://www.mitickera.com/",
    "Passline VE": "https://www.passline.com/sitio-evento/venezuela",
    # Agrega aquí la URL exacta de Taquilla Venezuela si confirman dominio activo
}

# Webs oficiales: buscan señales específicas del show en Venezuela / Caracas
WEBS_OFICIALES = {
    "Rawayana Web": "https://www.rawayana.com/",
    "Donde es el After (Tour)": "https://dondeeselafter.com/rawayana-tour",
}

KEYWORDS_TICKETERAS = ["rawayana"]
KEYWORDS_OFICIALES = [
    "monumental",
    "caracas",
    "venezuela",
    "ticketmundo",
    "maketicket",
    "ticketplate",
    "mitickera",
    "passline",
    "banesco",
    "+58",
]

CLOUDFLARE_SIGNS = [
    "just a moment",
    "attention required",
    "verify you are human",
    "access denied",
    "checking your browser",
]


def enviar_telegram(mensaje: str):
    if not BOT_TOKEN or not CHAT_ID:
        print("[ERROR] Faltan TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID.")
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": mensaje,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    try:
        r = requests.post(url, json=payload, timeout=15)
        if not r.ok:
            print(f"[ERROR] Telegram respondió {r.status_code}: {r.text}")
        else:
            print("[OK] Mensaje enviado a Telegram.")
    except Exception as e:
        print(f"[ERROR] Enviando a Telegram: {e}")


def revisar_sitio(page, nombre: str, url: str, keywords: list[str]):
    for intento in range(2):
        try:
            print(f"Revisando {nombre} ({url})...")
            page.goto(url, wait_until="domcontentloaded", timeout=35000)
            page.wait_for_timeout(3500)

            # Scroll suave para disparar carga de tarjetas lazy-load
            page.evaluate("window.scrollTo(0, document.body.scrollHeight * 0.5)")
            page.wait_for_timeout(1500)

            titulo = (page.title() or "").strip()
            datos = page.evaluate(
                """() => {
                    const text = document.body ? document.body.innerText : "";
                    const alts = Array.from(document.querySelectorAll("img[alt]"))
                        .map(img => img.getAttribute("alt") || "")
                        .join(" ");
                    const links = Array.from(document.querySelectorAll("a[href]"))
                        .map(a => ({
                            href: a.getAttribute("href") || "",
                            text: (a.innerText || "").trim()
                        }));
                    return { text, alts, links };
                }"""
            )

            texto_limpio = datos["text"] or ""
            alts_limpio = datos["alts"] or ""
            links = datos["links"] or []

            hrefs_texto = " ".join(l["href"] for l in links)
            contenido_total = f"{titulo} {texto_limpio} {alts_limpio} {hrefs_texto}".lower()

            # Diagnóstico útil en logs
            print(f"  -> Título: '{titulo[:60]}' | Texto leído: {len(texto_limpio)} chars")
            if any(sign in contenido_total for sign in CLOUDFLARE_SIGNS):
                print(f"  -> [POSIBLE BLOQUEO] {nombre} mostró pantalla anti-bot/Cloudflare.")
                return [], []

            encontradas = [kw for kw in keywords if kw in contenido_total]

            # Extraer enlaces directos relevantes (máximo 3)
            enlaces_directos = []
            vistos = set()
            for link in links:
                href = link["href"].strip()
                if not href or href.startswith(("javascript:", "mailto:", "tel:", "#")):
                    continue
                combinado = f"{href} {link['text']}".lower()
                if any(kw in combinado for kw in keywords):
                    url_completa = urljoin(url, href)
                    if url_completa not in vistos:
                        vistos.add(url_completa)
                        enlaces_directos.append(url_completa)
                if len(enlaces_directos) >= 3:
                    break

            return encontradas, enlaces_directos

        except Exception as e:
            if intento == 0:
                print(f"  -> Falló intento 1 en {nombre}, reintentando... ({e})")
                page.wait_for_timeout(2000)
            else:
                print(f"[ERROR] {nombre}: {e}")
                return [], []

    return [], []


def formatear_alerta(icono: str, nombre: str, url: str, hits: list[str], enlaces: list[str]) -> str:
    bloque = (
        f"{icono} <b>{html.escape(nombre)}</b>\n"
        f"Detectado: <code>{html.escape(', '.join(hits))}</code>\n"
        f"Web: {html.escape(url)}"
    )
    if enlaces:
        lista_enlaces = "\n".join(f"• {html.escape(e)}" for e in enlaces)
        bloque += f"\nEnlaces directos:\n{lista_enlaces}"
    return bloque


def cargar_estado() -> set[str]:
    if not STATE_FILE.exists():
        return set()
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return set(data.get("vistos", []))
    except Exception:
        return set()


def guardar_estado(vistos: set[str]):
    try:
        STATE_FILE.write_text(
            json.dumps({"vistos": sorted(vistos)}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as e:
        print(f"[ERROR] Guardando estado: {e}")


def clave_alerta(nombre: str, hits: list[str], enlaces: list[str]) -> str:
    base = f"{nombre}|{','.join(sorted(hits))}|{','.join(sorted(enlaces))}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:16]


def main():
    if TEST_TELEGRAM:
        enviar_telegram("✅ <b>Prueba exitosa:</b> Tu monitor de entradas de Rawayana está conectado a Telegram.")

    vistos = cargar_estado()
    alertas = []
    nuevos_vistos = set(vistos)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="es-VE",
            viewport={"width": 1366, "height": 768},
            ignore_https_errors=True,
        )
        page = context.new_page()

        for nombre, url in TICKETERAS.items():
            hits, enlaces = revisar_sitio(page, nombre, url, KEYWORDS_TICKETERAS)
            if hits:
                clave = clave_alerta(nombre, hits, enlaces)
                if clave not in vistos:
                    nuevos_vistos.add(clave)
                    alertas.append(formatear_alerta("🎟️", nombre, url, hits, enlaces))
                else:
                    print(f"  -> {nombre}: ya notificado anteriormente.")

        for nombre, url in WEBS_OFICIALES.items():
            hits, enlaces = revisar_sitio(page, nombre, url, KEYWORDS_OFICIALES)
            if hits:
                clave = clave_alerta(nombre, hits, enlaces)
                if clave not in vistos:
                    nuevos_vistos.add(clave)
                    alertas.append(formatear_alerta("🌐", nombre, url, hits, enlaces))
                else:
                    print(f"  -> {nombre}: ya notificado anteriormente.")

        browser.close()

    if alertas:
        mensaje = "🚨 <b>¡NOVEDAD DE RAWAYANA DETECTADA!</b>\n\n" + "\n\n".join(alertas)
        print("Enviando alerta a Telegram...")
        enviar_telegram(mensaje)
        guardar_estado(nuevos_vistos)
    else:
        print("Sin novedades en esta revisión.")


if __name__ == "__main__":
    main()
