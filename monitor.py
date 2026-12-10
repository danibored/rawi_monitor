import os
import requests
from playwright.sync_api import sync_playwright

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

# Ticketeras: basta con que aparezca "rawayana"
TICKETERAS = {
    "Ticketmundo VE": "https://ve.ticketmundo.com/",
    "MakeTicket": "https://www.maketicket.com.ve/",
    "Ticketplate": "https://www.ticketplate.com/",
    "Mi Tickera": "https://www.mitickera.com/",
    "Passline VE": "https://www.passline.com/sitio-evento/venezuela",
    "Taquilla Venezuela": "https://taquillavenezuela.com/",
}

# Webs oficiales: buscan palabras clave específicas del show en Caracas
WEBS_OFICIALES = {
    "Rawayana Web": "https://rawayana.com/",
    "Donde es el After (Tour)": "https://dondeeselafter.com/rawayana-tour",
}

KEYWORDS_TICKETERAS = ["rawayana"]
KEYWORDS_OFICIALES = [
    "monumental",
    "caracas",
    "ticketmundo",
    "maketicket",
    "ticketplate",
    "mitickera",
    "passline",
    "preventa",
    "banesco",
]


def enviar_telegram(mensaje: str):
    if not BOT_TOKEN or not CHAT_ID:
        print("Faltan TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID.")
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
        r.raise_for_status()
    except Exception as e:
        print(f"Error enviando a Telegram: {e}")


def revisar_sitio(page, nombre: str, url: str, keywords: list[str]) -> list[str]:
    try:
        print(f"Revisando {nombre} ({url})...")
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(4000)  # Espera carga de JS dinámico
        texto = page.inner_text("body").lower()
        encontradas = [kw for kw in keywords if kw in texto]
        return encontradas
    except Exception as e:
        print(f"[ERROR] {nombre}: {e}")
        return []


def main():
    alertas = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="es-VE",
        )
        page = context.new_page()

        for nombre, url in TICKETERAS.items():
            hits = revisar_sitio(page, nombre, url, KEYWORDS_TICKETERAS)
            if hits:
                alertas.append(f"🎟️ <b>{nombre}</b>\nDetectado: {', '.join(hits)}\n{url}")

        for nombre, url in WEBS_OFICIALES.items():
            hits = revisar_sitio(page, nombre, url, KEYWORDS_OFICIALES)
            if hits:
                alertas.append(f"🌐 <b>{nombre}</b>\nDetectado: {', '.join(hits)}\n{url}")

        browser.close()

    if alertas:
        mensaje = "🚨 <b>¡NOVEDAD DE RAWAYANA DETECTADA!</b>\n\n" + "\n\n".join(alertas)
        print("Enviando alerta a Telegram...")
        enviar_telegram(mensaje)
    else:
        print("Sin novedades en esta revisión.")


if __name__ == "__main__":
    main()
