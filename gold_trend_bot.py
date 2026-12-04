"""
Bot Trend-Following Giornaliero sull'Oro con Gestione del Rischio (ATR + Kill Switch),
Notifiche Telegram, Report Settimanale del Venerdì e Protezione Festivi/Orario.

Modalità predefinita: simulazione (DRY_RUN); non è collegato alcun broker reale.
Esecuzione prevista: 1 volta al giorno dopo la chiusura del mercato (17:35+ ora italiana).
"""

import json
import logging
import os
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import yfinance as yf

# ==============================================================================
# 1. CONFIGURAZIONE STRATEGIA, RISCHIO E CREDENZIALI
# ==============================================================================
CONFIG = {
    # Ticker Yahoo Finance:
    # - "SGLD.MI" (Invesco Physical Gold ETC in EUR su Borsa Italiana)
    # - "4GLD.DE" (Xetra-Gold in EUR)
    "TICKER": "SGLD.MI",

    # Parametri capitale e rischio
    "CAPITALE_INIZIALE_EUR": 500.0,
    "RISCHIO_PER_TRADE": 0.015,         # 1,5% massimo per operazione (7,50 EUR su 500)
    "MAX_DRAWDOWN_MENSILE": 0.10,       # Kill Switch: stop nuovi trade al -10% nel mese
    "LEVA_MASSIMA": 1.0,                # 1.0 = nessuna leva
    "MIN_SIZE_BROKER": 0.01,            # Taglio minimo accettato dal broker (1.0 se solo intere)
    "MAX_SPREAD_PCT": 0.005,            # Blocca nuovi ordini se lo spread supera lo 0,5%

    # Parametri indicatori tecnici (timeframe giornaliero D1)
    "SMA_TREND_PERIOD": 200,            # Filtro di trend di lungo periodo
    "DONCHIAN_PERIOD": 20,              # Rottura del massimo degli ultimi 20 giorni
    "ATR_PERIOD": 14,                   # Volatilità media reale (Wilder)
    "ATR_SL_MULT": 2.0,                 # Stop-Loss iniziale e Trailing Stop a 2x ATR
    "RISK_REWARD_RATIO": 2.0,           # Take-Profit a 2x la distanza SL (rapporto 1:2)

    # Impostazioni operative
    "DRY_RUN": True,                    # Trading reale non implementato: mantenere True
    "FILE_STATO": "stato_bot.json",
}

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


# ==============================================================================
# 2. NOTIFICHE TELEGRAM (ISOLATE PER NON INTERROMPERE MAI IL BOT)
# ==============================================================================
def invia_telegram(messaggio: str) -> bool:
    """Invia una notifica HTML su Telegram gestendo eventuali errori di rete."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        logging.warning("Credenziali Telegram non configurate: notifica saltata.")
        return False

    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": messaggio,
        "parse_mode": "HTML",
    }

    try:
        risposta = requests.post(url, json=payload, timeout=10)
        risposta.raise_for_status()
    except requests.RequestException as err:
        # Le eccezioni HTTP possono contenere l'URL, che include il token Telegram.
        logging.error("Errore invio notifica Telegram (%s).", type(err).__name__)
        return False

    return True


# ==============================================================================
# 3. PERSISTENZA DELLO STATO (KILL SWITCH, FESTIVI E REPORT SETTIMANALE)
# ==============================================================================
def carica_stato(file_path: str, capitale_iniziale: float) -> dict:
    """Carica stato_bot.json o inizializza un nuovo stato; gestisce il reset mensile."""
    path = Path(file_path)
    mese_attuale = datetime.now(ZoneInfo("Europe/Rome")).strftime("%Y-%m")

    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            stato = json.load(f)
    else:
        stato = {
            "mese_corrente": mese_attuale,
            "capitale_inizio_mese": capitale_iniziale,
            "capitale_simulato": capitale_iniziale,
            "kill_switch_attivo": False,
            "posizione": None,
            "ultima_candela_elaborata": None,
            "ultimo_report_settimanale": None,
        }

    # Reset automatico della soglia Kill Switch all'inizio di un nuovo mese
    if stato.get("mese_corrente") != mese_attuale:
        logging.info("Nuovo mese rilevato (%s). Aggiornamento soglia Kill Switch.", mese_attuale)
        stato["mese_corrente"] = mese_attuale
        stato["capitale_inizio_mese"] = stato.get("capitale_simulato", capitale_iniziale)
        stato["kill_switch_attivo"] = False

    return stato


def salva_stato(file_path: str, stato: dict) -> None:
    """Salva su disco lo stato aggiornato del bot."""
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(stato, f, indent=2)


# ==============================================================================
# 4. INTERFACCIA BROKER (SOSTITUIRE PER COLLEGARE UN BROKER REALE)
# ==============================================================================
class BrokerSimulato:
    """
    Simula le 5 operazioni essenziali di un broker (saldo, spread, posizione, ordine, SL).
    Per passare al trading reale, implementare una nuova classe con gli stessi metodi
    collegati alle API/SDK del proprio intermediario.
    """

    def __init__(self, stato: dict):
        self.stato = stato

    def get_saldo_eur(self) -> float:
        return float(self.stato["capitale_simulato"])

    def get_spread_pct(self, prezzo_corrente: float) -> float:
        # In reale: calcolare (ask - bid) / ask dai prezzi live del broker
        return 0.0015

    def get_posizione_aperta(self) -> Optional[dict]:
        return self.stato.get("posizione")

    def apri_ordine_long(self, quantita: float, prezzo: float, sl: float, tp: float) -> None:
        logging.info(
            "[DRY-RUN] APERTURA LONG | Qta: %.4f | Ingresso: %.2f | SL: %.2f | TP: %.2f",
            quantita, prezzo, sl, tp
        )
        self.stato["posizione"] = {
            "lato": "LONG",
            "quantita": quantita,
            "prezzo_ingresso": prezzo,
            "stop_loss": sl,
            "take_profit": tp,
            "data_apertura": datetime.now(ZoneInfo("Europe/Rome")).strftime("%Y-%m-%d"),
        }

        prefisso = "[SIMULAZIONE] " if CONFIG["DRY_RUN"] else ""
        rischio_eur = round((prezzo - sl) * quantita, 2)
        invia_telegram(
            f"<b>{prefisso}NUOVO TRADE LONG ({CONFIG['TICKER']})</b>\n"
            f"Quantità: <code>{quantita:.4f}</code>\n"
            f"Ingresso: <code>{prezzo:.2f} €</code>\n"
            f"Stop-Loss: <code>{sl:.2f} €</code>\n"
            f"Take-Profit: <code>{tp:.2f} €</code>\n"
            f"Rischio stimato: <code>{rischio_eur:.2f} €</code>"
        )

    def aggiorna_stop_loss(self, nuovo_sl: float) -> None:
        if self.stato["posizione"]:
            vecchio_sl = self.stato["posizione"]["stop_loss"]
            self.stato["posizione"]["stop_loss"] = nuovo_sl
            logging.info("[DRY-RUN] TRAILING STOP AGGIORNATO | %.2f -> %.2f", vecchio_sl, nuovo_sl)

            invia_telegram(
                f"<b>TRAILING STOP AGGIORNATO ({CONFIG['TICKER']})</b>\n"
                f"Vecchio SL: <code>{vecchio_sl:.2f} €</code>\n"
                f"Nuovo SL: <code>{nuovo_sl:.2f} €</code>"
            )

    def verifica_chiusura_simulata(self, low: float, high: float) -> None:
        """Solo per Dry-Run: controlla se la candela giornaliera ha toccato SL o TP."""
        pos = self.stato.get("posizione")
        if not pos:
            return

        prezzo_uscita = None
        motivo = ""

        # Prudenziale: se entrambi toccati nella stessa giornata, assume prima lo Stop-Loss
        if low <= pos["stop_loss"]:
            prezzo_uscita = pos["stop_loss"]
            motivo = "STOP-LOSS"
        elif high >= pos["take_profit"]:
            prezzo_uscita = pos["take_profit"]
            motivo = "TAKE-PROFIT"

        if prezzo_uscita is not None:
            pnl = (prezzo_uscita - pos["prezzo_ingresso"]) * pos["quantita"]
            self.stato["capitale_simulato"] = round(self.stato["capitale_simulato"] + pnl, 2)
            self.stato["posizione"] = None
            logging.info(
                "[DRY-RUN] POSIZIONE CHIUSA (%s) | Uscita: %.2f | P&L: %+.2f EUR | Saldo: %.2f EUR",
                motivo, prezzo_uscita, pnl, self.stato["capitale_simulato"]
            )
            invia_telegram(
                f"<b>[SIMULAZIONE] POSIZIONE CHIUSA ({motivo})</b>\n"
                f"Strumento: {CONFIG['TICKER']}\n"
                f"Uscita: <code>{prezzo_uscita:.2f} €</code>\n"
                f"P&L: <code>{pnl:+.2f} €</code>\n"
                f"Nuovo Saldo: <code>{self.stato['capitale_simulato']:.2f} €</code>"
            )


# ==============================================================================
# 5. DATI DI MERCATO (CON FILTRO ORARIO) E INDICATORI TECNICI
# ==============================================================================
def scarica_dati_giornalieri(ticker: str) -> pd.DataFrame:
    """Scarica 2 anni di candele D1 ed esclude la candela di oggi se il mercato è aperto."""
    df = yf.download(ticker, period="2y", interval="1d", progress=False, auto_adjust=True)
    if df.empty:
        raise RuntimeError(f"Nessun dato ricevuto per il ticker {ticker}.")

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df = df[["Open", "High", "Low", "Close"]].dropna().copy()

    # Evita di elaborare una candela intraday parziale prima delle 17:35 ora italiana
    ora_roma = datetime.now(ZoneInfo("Europe/Rome"))
    oggi_str = ora_roma.strftime("%Y-%m-%d")
    mercato_ancora_aperto = (ora_roma.hour < 17) or (ora_roma.hour == 17 and ora_roma.minute < 35)

    if mercato_ancora_aperto and df.index[-1].strftime("%Y-%m-%d") == oggi_str:
        logging.info(
            "Mercato ancora aperto (%s): esclusa candela parziale del %s.",
            ora_roma.strftime("%H:%M"), oggi_str
        )
        df = df.iloc[:-1]

    return df


def calcola_indicatori(df: pd.DataFrame) -> pd.DataFrame:
    """Calcola SMA 200, Canale di Donchian (senza look-ahead) e ATR(14) Wilder."""
    df["sma_trend"] = df["Close"].rolling(window=CONFIG["SMA_TREND_PERIOD"]).mean()
    df["donchian_high"] = df["High"].rolling(window=CONFIG["DONCHIAN_PERIOD"]).max().shift(1)

    prev_close = df["Close"].shift(1)
    tr1 = df["High"] - df["Low"]
    tr2 = (df["High"] - prev_close).abs()
    tr3 = (df["Low"] - prev_close).abs()
    df["true_range"] = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    df["atr"] = df["true_range"].ewm(alpha=1 / CONFIG["ATR_PERIOD"], adjust=False).mean()

    return df.dropna()


# ==============================================================================
# 6. MOTORE DI RISCHIO, REPORT DEL VENERDÌ E CICLO PRINCIPALE
# ==============================================================================
def controlla_kill_switch(stato: dict, saldo_attuale: float) -> bool:
    """Restituisce True se il drawdown mensile raggiunge o supera la soglia di sicurezza."""
    if stato["kill_switch_attivo"]:
        return True

    capitale_base = stato["capitale_inizio_mese"]
    drawdown = (capitale_base - saldo_attuale) / capitale_base

    if drawdown >= CONFIG["MAX_DRAWDOWN_MENSILE"]:
        stato["kill_switch_attivo"] = True
        logging.warning(
            "KILL SWITCH ATTIVATO! Drawdown mensile %.2f%% >= soglia %.2f%%.",
            drawdown * 100, CONFIG["MAX_DRAWDOWN_MENSILE"] * 100
        )
        invia_telegram(
            f"<b>KILL SWITCH ATTIVATO</b>\n"
            f"Drawdown mensile: <code>-{drawdown * 100:.2f}%</code>\n"
            f"Saldo attuale: <code>{saldo_attuale:.2f} €</code> (inizio mese: {capitale_base:.2f} €)\n"
            f"Nuovi ingressi bloccati fino al mese prossimo."
        )
        return True

    return False


def calcola_quantita(saldo_eur: float, prezzo_ingresso: float, distanza_sl: float) -> float:
    """Dimensiona la posizione per rischiare al massimo RISCHIO_PER_TRADE in euro."""
    if saldo_eur <= 0 or prezzo_ingresso <= 0 or distanza_sl <= 0:
        raise ValueError("Saldo, prezzo d'ingresso e distanza dello stop devono essere positivi.")

    rischio_max_eur = saldo_eur * CONFIG["RISCHIO_PER_TRADE"]
    qty_da_rischio = rischio_max_eur / distanza_sl
    qty_max_capitale = (saldo_eur * CONFIG["LEVA_MASSIMA"]) / prezzo_ingresso
    return round(min(qty_da_rischio, qty_max_capitale), 4)


def invia_report_settimanale(
    stato: dict,
    saldo_attuale: float,
    posizione: Optional[dict],
    prezzo_chiusura: float,
    sma_200: float,
    donchian_high: float,
    atr: float,
) -> None:
    """Invia il riepilogo del venerdì sera su Telegram (una volta per settimana ISO)."""
    oggi = datetime.now(ZoneInfo("Europe/Rome"))
    forza_invio = os.getenv("FORZA_REPORT", "false").lower() == "true"

    if not forza_invio and oggi.weekday() != 4:
        return

    iso = oggi.isocalendar()
    settimana_attuale = f"{iso.year}-W{iso.week:02d}"

    if not forza_invio and stato.get("ultimo_report_settimanale") == settimana_attuale:
        logging.info("Report settimanale già inviato per la settimana %s.", settimana_attuale)
        return

    base_mese = stato["capitale_inizio_mese"]
    var_mese_pct = ((saldo_attuale - base_mese) / base_mese) * 100
    stato_ks = "ATTIVO (nuovi ingressi bloccati)" if stato["kill_switch_attivo"] else "OK"

    if posizione:
        pnl_eur = (prezzo_chiusura - posizione["prezzo_ingresso"]) * posizione["quantita"]
        pnl_pct = ((prezzo_chiusura - posizione["prezzo_ingresso"]) / posizione["prezzo_ingresso"]) * 100
        blocco_posizione = (
            f"<b>Posizione:</b> APERTA (LONG)\n"
            f"Ingresso: <code>{posizione['prezzo_ingresso']:.2f} €</code> | "
            f"P&L aperto: <code>{pnl_eur:+.2f} € ({pnl_pct:+.2f}%)</code>\n"
            f"SL: <code>{posizione['stop_loss']:.2f} €</code> | "
            f"TP: <code>{posizione['take_profit']:.2f} €</code>"
        )
    else:
        blocco_posizione = "<b>Posizione:</b> Nessuna (in attesa di segnale)"

    dist_sma_pct = ((prezzo_chiusura - sma_200) / sma_200) * 100
    dist_donchian_pct = ((prezzo_chiusura - donchian_high) / donchian_high) * 100
    trend_label = "Rialzista (sopra SMA200)" if prezzo_chiusura > sma_200 else "Ribassista (sotto SMA200)"

    prefisso = "[SIMULAZIONE] " if CONFIG["DRY_RUN"] else ""
    messaggio = (
        f"<b>{prefisso}RIEPILOGO SETTIMANALE ({CONFIG['TICKER']})</b>\n"
        f"Data: {oggi.strftime('%d/%m/%Y')}\n\n"
        f"<b>Saldo:</b> <code>{saldo_attuale:.2f} €</code> ({var_mese_pct:+.2f}% nel mese)\n"
        f"<b>Kill Switch:</b> {stato_ks}\n\n"
        f"{blocco_posizione}\n\n"
        f"<b>Stato segnale (D1):</b>\n"
        f"Chiusura: <code>{prezzo_chiusura:.2f} €</code> | ATR(14): <code>{atr:.2f} €</code>\n"
        f"Trend: {trend_label} (<code>{dist_sma_pct:+.2f}%</code>)\n"
        f"Distanza Max 20g (<code>{donchian_high:.2f} €</code>): <code>{dist_donchian_pct:+.2f}%</code>"
    )

    inviato = invia_telegram(messaggio)
    if inviato and not forza_invio:
        stato["ultimo_report_settimanale"] = settimana_attuale


def valuta_e_gestisci_mercato(
    stato: dict,
    broker: BrokerSimulato,
    prezzo_chiusura: float,
    sma_200: float,
    donchian_high: float,
    atr: float,
) -> None:
    """Gestisce posizione aperta (trailing stop), sicurezza e apertura nuovi ordini."""
    saldo_attuale = broker.get_saldo_eur()
    posizione = broker.get_posizione_aperta()

    # 1. Gestione posizione aperta (anche se il Kill Switch è attivo)
    if posizione:
        nuovo_sl = round(prezzo_chiusura - (atr * CONFIG["ATR_SL_MULT"]), 2)
        if nuovo_sl > posizione["stop_loss"]:
            broker.aggiorna_stop_loss(nuovo_sl)
        else:
            logging.info(
                "Posizione aperta invariata | Ingresso: %.2f | SL: %.2f | TP: %.2f",
                posizione["prezzo_ingresso"], posizione["stop_loss"], posizione["take_profit"]
            )
        return

    # 2. Controlli di sicurezza prima di nuovi ingressi
    if controlla_kill_switch(stato, saldo_attuale):
        logging.warning("Bot in pausa per Kill Switch attivo fino al mese prossimo.")
        return

    spread_pct = broker.get_spread_pct(prezzo_chiusura)
    if spread_pct > CONFIG["MAX_SPREAD_PCT"]:
        logging.warning("Spread troppo alto (%.3f%%). Operazione saltata.", spread_pct * 100)
        return

    # 3. Segnale trend-following (solo LONG)
    segnale_long = (prezzo_chiusura > sma_200) and (prezzo_chiusura > donchian_high)
    if not segnale_long:
        logging.info("Nessun segnale di ingresso valido oggi. In attesa.")
        return

    # 4. Calcolo SL/TP e dimensionamento posizione
    distanza_sl = atr * CONFIG["ATR_SL_MULT"]
    stop_loss = round(prezzo_chiusura - distanza_sl, 2)
    take_profit = round(prezzo_chiusura + (distanza_sl * CONFIG["RISK_REWARD_RATIO"]), 2)
    quantita = calcola_quantita(saldo_attuale, prezzo_chiusura, distanza_sl)

    if quantita < CONFIG["MIN_SIZE_BROKER"]:
        logging.warning(
            "Quantità calcolata (%.4f) inferiore al minimo del broker (%.4f). Ordine annullato.",
            quantita, CONFIG["MIN_SIZE_BROKER"]
        )
        return

    broker.apri_ordine_long(quantita, prezzo_chiusura, stop_loss, take_profit)


def esegui_ciclo_bot() -> None:
    if not CONFIG["DRY_RUN"]:
        raise RuntimeError(
            "Il trading reale non è implementato; lascia CONFIG['DRY_RUN'] = True."
        )

    stato = carica_stato(CONFIG["FILE_STATO"], CONFIG["CAPITALE_INIZIALE_EUR"])
    broker = BrokerSimulato(stato)

    df = scarica_dati_giornalieri(CONFIG["TICKER"])
    df = calcola_indicatori(df)
    if df.empty:
        raise RuntimeError("Dati insufficienti per calcolare gli indicatori richiesti.")

    ultima = df.iloc[-1]

    data_candela = df.index[-1].strftime("%Y-%m-%d")
    ultima_elaborata = stato.get("ultima_candela_elaborata")

    prezzo_chiusura = float(ultima["Close"])
    sma_200 = float(ultima["sma_trend"])
    donchian_high = float(ultima["donchian_high"])
    atr = float(ultima["atr"])

    # Guardia festivi / esecuzioni ripetute nello stesso giorno
    if ultima_elaborata and data_candela <= ultima_elaborata:
        logging.info(
            "Candela del %s già elaborata (festivo o esecuzione ripetuta). Trading saltato.",
            data_candela
        )
    else:
        logging.info(
            "Nuova candela %s (%s) | Close: %.2f | SMA200: %.2f | Max20g: %.2f | ATR(14): %.2f",
            data_candela, CONFIG["TICKER"], prezzo_chiusura, sma_200, donchian_high, atr
        )

        if CONFIG["DRY_RUN"]:
            broker.verifica_chiusura_simulata(float(ultima["Low"]), float(ultima["High"]))

        valuta_e_gestisci_mercato(stato, broker, prezzo_chiusura, sma_200, donchian_high, atr)
        stato["ultima_candela_elaborata"] = data_candela

    # Report del venerdì: eseguito anche nei giorni festivi di venerdì
    invia_report_settimanale(
        stato=stato,
        saldo_attuale=broker.get_saldo_eur(),
        posizione=broker.get_posizione_aperta(),
        prezzo_chiusura=prezzo_chiusura,
        sma_200=sma_200,
        donchian_high=donchian_high,
        atr=atr,
    )

    salva_stato(CONFIG["FILE_STATO"], stato)


if __name__ == "__main__":
    try:
        esegui_ciclo_bot()
    except Exception as errore:
        logging.exception("Errore critico durante l'esecuzione del bot.")
        invia_telegram(
            f"<b>ERRORE CRITICO BOT ORO</b>\n<code>{escape(str(errore))}</code>"
        )
        raise
