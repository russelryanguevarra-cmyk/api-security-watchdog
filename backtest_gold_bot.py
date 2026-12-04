"""
Backtest su 5 anni della strategia Trend-Following Giornaliera sull'Oro (SGLD.MI),
completo di grafico Matplotlib (Equity + Drawdown) e analisi di robustezza su griglia 3x3.
"""

import math
from dataclasses import dataclass
from itertools import product
from typing import Optional

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
import yfinance as yf
from matplotlib.ticker import FuncFormatter

# ==============================================================================
# 1. PARAMETRI DEL BACKTEST (ALLINEATI A gold_trend_bot.py)
# ==============================================================================
CONFIG = {
    "TICKER": "SGLD.MI",
    "ANNI_BACKTEST": 5,
    "CAPITALE_INIZIALE_EUR": 500.0,

    # Gestione del rischio
    "RISCHIO_PER_TRADE": 0.015,         # 1,5% del capitale per singola operazione
    "MAX_DRAWDOWN_MENSILE": 0.10,       # Kill Switch al -10% nel mese corrente
    "LEVA_MASSIMA": 1.0,                # 1.0 = nessuna leva
    "QUOTE_FRAZIONARIE": True,          # False se il broker accetta solo quote intere
    "MIN_SIZE_BROKER": 0.01,            # Ignorato se QUOTE_FRAZIONARIE è False (diventa 1.0)

    # Costi realistici di esecuzione
    "SLIPPAGE_SPREAD_LATO": 0.001,      # 0,10% per lato (0,20% totale ingresso + uscita)
    "COMMISSIONE_FISSA_EUR": 0.0,       # Impostare 1.0 o 2.0 per simulare commissioni fisse

    # Indicatori
    "SMA_TREND_PERIOD": 200,
    "DONCHIAN_PERIOD": 20,
    "ATR_PERIOD": 14,
    "ATR_SL_MULT": 2.0,
    "RISK_REWARD_RATIO": 2.0,
}


@dataclass
class Posizione:
    data_apertura: pd.Timestamp
    prezzo_ingresso: float
    quantita: float
    costo_totale: float
    stop_loss: float
    take_profit: float


# ==============================================================================
# 2. SCARICAMENTO DATI (UNA SOLA VOLTA) E CALCOLO INDICATORI
# ==============================================================================
def scarica_storico_grezzo(ticker: str, anni: int) -> pd.DataFrame:
    """Scarica anni+1 di storico OHLC per avere la SMA 200 pronta dall'inizio del test."""
    df = yf.download(ticker, period=f"{anni + 1}y", interval="1d", progress=False, auto_adjust=True)
    if df.empty:
        raise RuntimeError(f"Nessun dato scaricato per {ticker}.")

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    return df[["Open", "High", "Low", "Close"]].dropna().copy()


def applica_indicatori(df_raw: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Calcola gli indicatori con i parametri in cfg e isola la finestra di N anni."""
    df = df_raw.copy()
    df["sma_trend"] = df["Close"].rolling(window=cfg["SMA_TREND_PERIOD"]).mean()
    df["donchian_high"] = df["High"].rolling(window=cfg["DONCHIAN_PERIOD"]).max().shift(1)

    prev_close = df["Close"].shift(1)
    tr = pd.concat(
        [
            df["High"] - df["Low"],
            (df["High"] - prev_close).abs(),
            (df["Low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    df["atr"] = tr.ewm(alpha=1 / cfg["ATR_PERIOD"], adjust=False).mean()

    df = df.dropna()
    data_inizio = df.index[-1] - pd.DateOffset(years=cfg["ANNI_BACKTEST"])
    return df.loc[df.index >= data_inizio].copy()


# ==============================================================================
# 3. MOTORE DI BACKTEST GIORNALIERO
# ==============================================================================
def esegui_backtest(df: pd.DataFrame, cfg: Optional[dict] = None) -> dict:
    cfg = cfg or CONFIG
    cassa = cfg["CAPITALE_INIZIALE_EUR"]
    posizione: Optional[Posizione] = None
    segnale_pendente: Optional[float] = None  # ATR del giorno del segnale

    mese_corrente = None
    capitale_inizio_mese = cassa
    kill_switch_attivo = False
    volte_kill_switch = 0
    ordini_saltati_size = 0

    trade_chiusi = []
    curva_equity = []

    slip = cfg["SLIPPAGE_SPREAD_LATO"]
    fee = cfg["COMMISSIONE_FISSA_EUR"]
    min_size = cfg["MIN_SIZE_BROKER"] if cfg["QUOTE_FRAZIONARIE"] else 1.0

    for data, riga in df.iterrows():
        open_p = float(riga["Open"])
        high_p = float(riga["High"])
        low_p = float(riga["Low"])
        close_p = float(riga["Close"])
        sma_200 = float(riga["sma_trend"])
        donchian_high = float(riga["donchian_high"])
        atr = float(riga["atr"])

        # 1. Reset mensile del Kill Switch
        mese_riga = data.strftime("%Y-%m")
        if mese_riga != mese_corrente:
            mese_corrente = mese_riga
            equity_corrente = cassa + (posizione.quantita * open_p if posizione else 0.0)
            capitale_inizio_mese = equity_corrente
            kill_switch_attivo = False

        # 2. Esecuzione all'APERTURA del segnale generato alla chiusura precedente
        if segnale_pendente is not None and posizione is None:
            atr_segnale = segnale_pendente
            segnale_pendente = None

            prezzo_ingresso = open_p * (1.0 + slip)
            distanza_sl = atr_segnale * cfg["ATR_SL_MULT"]

            rischio_max_eur = cassa * cfg["RISCHIO_PER_TRADE"]
            qty_da_rischio = rischio_max_eur / distanza_sl
            budget_disponibile = max(0.0, cassa - fee)
            qty_max_capitale = (budget_disponibile * cfg["LEVA_MASSIMA"]) / prezzo_ingresso

            qty = min(qty_da_rischio, qty_max_capitale)
            qty = round(qty, 4) if cfg["QUOTE_FRAZIONARIE"] else float(math.floor(qty))

            if qty >= min_size:
                costo_totale = (qty * prezzo_ingresso) + fee
                if costo_totale <= cassa + 1e-6:
                    cassa -= costo_totale
                    posizione = Posizione(
                        data_apertura=data,
                        prezzo_ingresso=prezzo_ingresso,
                        quantita=qty,
                        costo_totale=costo_totale,
                        stop_loss=prezzo_ingresso - distanza_sl,
                        take_profit=prezzo_ingresso + (distanza_sl * cfg["RISK_REWARD_RATIO"]),
                    )
            else:
                ordini_saltati_size += 1

        # 3. Gestione intraday SL / TP (inclusi gap di apertura)
        if posizione is not None:
            prezzo_uscita = None
            motivo = ""

            if open_p <= posizione.stop_loss:
                prezzo_uscita = open_p
                motivo = "STOP-LOSS (GAP)"
            elif open_p >= posizione.take_profit:
                prezzo_uscita = open_p
                motivo = "TAKE-PROFIT (GAP)"
            elif low_p <= posizione.stop_loss:
                prezzo_uscita = posizione.stop_loss
                motivo = "STOP-LOSS"
            elif high_p >= posizione.take_profit:
                prezzo_uscita = posizione.take_profit
                motivo = "TAKE-PROFIT"

            if prezzo_uscita is not None:
                prezzo_uscita_netto = prezzo_uscita * (1.0 - slip)
                ricavo = (posizione.quantita * prezzo_uscita_netto) - fee
                cassa += ricavo
                pnl_eur = ricavo - posizione.costo_totale
                pnl_pct = (pnl_eur / posizione.costo_totale) * 100

                trade_chiusi.append(
                    {
                        "ingresso": posizione.data_apertura.strftime("%Y-%m-%d"),
                        "uscita": data.strftime("%Y-%m-%d"),
                        "qta": posizione.quantita,
                        "prezzo_in": round(posizione.prezzo_ingresso, 2),
                        "prezzo_out": round(prezzo_uscita_netto, 2),
                        "pnl_eur": round(pnl_eur, 2),
                        "pnl_pct": round(pnl_pct, 2),
                        "motivo": motivo,
                    }
                )
                posizione = None
            else:
                # Aggiornamento Trailing Stop a fine giornata
                nuovo_sl = close_p - (atr * cfg["ATR_SL_MULT"])
                if nuovo_sl > posizione.stop_loss:
                    posizione.stop_loss = nuovo_sl

        # 4. Calcolo Equity giornaliera e controllo Kill Switch
        valore_pos = posizione.quantita * close_p if posizione else 0.0
        equity_oggi = cassa + valore_pos
        curva_equity.append({"data": data, "equity": equity_oggi, "close": close_p})

        drawdown_mese = (capitale_inizio_mese - equity_oggi) / capitale_inizio_mese
        if not kill_switch_attivo and drawdown_mese >= cfg["MAX_DRAWDOWN_MENSILE"]:
            kill_switch_attivo = True
            volte_kill_switch += 1

        # 5. Valutazione nuovo segnale a fine giornata (eseguito domani in apertura)
        if posizione is None and not kill_switch_attivo:
            if (close_p > sma_200) and (close_p > donchian_high):
                segnale_pendente = atr

    return {
        "equity_df": pd.DataFrame(curva_equity).set_index("data"),
        "trade_df": pd.DataFrame(trade_chiusi),
        "posizione_aperta_finale": posizione,
        "volte_kill_switch": volte_kill_switch,
        "ordini_saltati_size": ordini_saltati_size,
    }


# ==============================================================================
# 4. METRICHE, REPORT TESTUALE E GRAFICO MATPLOTLIB
# ==============================================================================
def calcola_max_drawdown(serie: pd.Series) -> tuple[float, float]:
    """Restituisce (max_drawdown_pct, max_drawdown_eur) su una serie di equity."""
    picco_storico = serie.cummax()
    dd_eur = serie - picco_storico
    dd_pct = (dd_eur / picco_storico) * 100
    return float(dd_pct.min()), float(dd_eur.min())


def stampa_report(risultati: dict) -> None:
    eq_df = risultati["equity_df"]
    trade_df = risultati["trade_df"]
    cap_init = CONFIG["CAPITALE_INIZIALE_EUR"]
    cap_finale = float(eq_df["equity"].iloc[-1])

    giorni_calendario = (eq_df.index[-1] - eq_df.index[0]).days
    anni_effettivi = max(giorni_calendario / 365.25, 0.01)

    rendimento_tot_pct = ((cap_finale - cap_init) / cap_init) * 100
    cagr_pct = ((cap_finale / cap_init) ** (1 / anni_effettivi) - 1) * 100
    max_dd_pct, max_dd_eur = calcola_max_drawdown(eq_df["equity"])

    bh_equity = cap_init * (eq_df["close"] / eq_df["close"].iloc[0])
    bh_finale = float(bh_equity.iloc[-1])
    bh_tot_pct = ((bh_finale - cap_init) / cap_init) * 100
    bh_cagr_pct = ((bh_finale / cap_init) ** (1 / anni_effettivi) - 1) * 100
    bh_dd_pct, bh_dd_eur = calcola_max_drawdown(bh_equity)

    n_trade = len(trade_df)
    if n_trade > 0:
        vincenti = trade_df[trade_df["pnl_eur"] > 0]
        perdenti = trade_df[trade_df["pnl_eur"] <= 0]
        win_rate = (len(vincenti) / n_trade) * 100
        profitti_lordi = vincenti["pnl_eur"].sum()
        perdite_lorde = abs(perdenti["pnl_eur"].sum())
        profit_factor = profitti_lordi / perdite_lorde if perdite_lorde > 0 else float("inf")
        media_win = vincenti["pnl_eur"].mean() if len(vincenti) > 0 else 0.0
        media_loss = perdenti["pnl_eur"].mean() if len(perdenti) > 0 else 0.0
    else:
        win_rate = profit_factor = media_win = media_loss = 0.0

    print("=" * 68)
    print(f"BACKTEST STRATEGIA ORO ({CONFIG['TICKER']}) | {eq_df.index[0].strftime('%Y-%m-%d')} -> {eq_df.index[-1].strftime('%Y-%m-%d')}")
    print(f"Quote frazionarie: {CONFIG['QUOTE_FRAZIONARIE']} | Slippage/lato: {CONFIG['SLIPPAGE_SPREAD_LATO']*100:.2f}% | Fee fissa: {CONFIG['COMMISSIONE_FISSA_EUR']:.2f} €")
    print("=" * 68)
    print(f"{'METRICA':<30} | {'BOT TREND':>16} | {'BUY & HOLD':>16}")
    print("-" * 68)
    print(f"{'Capitale iniziale':<30} | {cap_init:>14.2f} € | {cap_init:>14.2f} €")
    print(f"{'Capitale finale':<30} | {cap_finale:>14.2f} € | {bh_finale:>14.2f} €")
    print(f"{'Rendimento totale (%)':<30} | {rendimento_tot_pct:>+15.2f}% | {bh_tot_pct:>+15.2f}%")
    print(f"{'Rendimento annuo (CAGR)':<30} | {cagr_pct:>+15.2f}% | {bh_cagr_pct:>+15.2f}%")
    print(f"{'Drawdown massimo (%)':<30} | {max_dd_pct:>15.2f}% | {bh_dd_pct:>15.2f}%")
    print(f"{'Drawdown massimo (€)':<30} | {max_dd_eur:>14.2f} € | {bh_dd_eur:>14.2f} €")
    print("=" * 68)
    print(f"Numero trade chiusi:           {n_trade} ({n_trade / anni_effettivi:.1f} trade/anno)")
    print(f"Win Rate:                      {win_rate:.1f}%")
    print(f"Profit Factor:                 {profit_factor:.2f}")
    print(f"Guadagno medio / Perdita media:{media_win:+.2f} € / {media_loss:+.2f} €")
    print(f"Attivazioni Kill Switch:       {risultati['volte_kill_switch']}")
    print(f"Segnali saltati (size bassa):  {risultati['ordini_saltati_size']}")

    if risultati["posizione_aperta_finale"]:
        pos = risultati["posizione_aperta_finale"]
        print(f"Nota: 1 posizione ancora APERTA (aperta il {pos.data_apertura.strftime('%Y-%m-%d')}, qta {pos.quantita}).")

    if n_trade > 0:
        print("\nUltimi 10 trade chiusi:")
        print(trade_df.tail(10).to_string(index=False))
        trade_df.to_csv("backtest_trade_log.csv", index=False)
        print("\nStorico completo salvato in: backtest_trade_log.csv")


def genera_grafico(
    risultati: dict,
    file_output: str = "backtest_gold_report.png",
    mostra_finestra: bool = True,
) -> None:
    """Genera un grafico PNG a 2 pannelli: Equity (con trade) vs Buy & Hold + Drawdown."""
    eq_df = risultati["equity_df"]
    trade_df = risultati["trade_df"]
    cap_init = CONFIG["CAPITALE_INIZIALE_EUR"]

    bot_equity = eq_df["equity"]
    bh_equity = cap_init * (eq_df["close"] / eq_df["close"].iloc[0])

    bot_dd_pct = ((bot_equity - bot_equity.cummax()) / bot_equity.cummax()) * 100
    bh_dd_pct = ((bh_equity - bh_equity.cummax()) / bh_equity.cummax()) * 100

    fig, (ax1, ax2) = plt.subplots(
        nrows=2,
        ncols=1,
        figsize=(12, 8),
        sharex=True,
        gridspec_kw={"height_ratios": [2.5, 1]},
    )

    # Pannello superiore: Curva di Equity e marker trade
    ax1.plot(
        eq_df.index, bot_equity,
        label=f"Bot Trend-Following (finale: {bot_equity.iloc[-1]:.2f} €)",
        color="#1a73e8", linewidth=2.0,
    )
    ax1.plot(
        eq_df.index, bh_equity,
        label=f"Buy & Hold {CONFIG['TICKER']} (finale: {bh_equity.iloc[-1]:.2f} €)",
        color="#d97706", linewidth=1.5, linestyle="--", alpha=0.85,
    )
    ax1.axhline(
        cap_init, color="#6b7280", linestyle=":", linewidth=1.0,
        label=f"Capitale iniziale ({cap_init:.0f} €)",
    )

    if not trade_df.empty:
        date_in = pd.to_datetime(trade_df["ingresso"])
        ax1.scatter(
            date_in, bot_equity.reindex(date_in),
            marker="^", color="#16a34a", s=45, zorder=5, label="Ingresso LONG",
        )
        date_out = pd.to_datetime(trade_df["uscita"])
        colori_out = ["#15803d" if p > 0 else "#dc2626" for p in trade_df["pnl_eur"]]
        ax1.scatter(
            date_out, bot_equity.reindex(date_out),
            marker="v", c=colori_out, s=45, zorder=5, label="Chiusura trade",
        )

    ax1.set_title(
        f"Backtest {CONFIG['TICKER']} ({CONFIG['ANNI_BACKTEST']} anni) — Equity e Drawdown",
        fontsize=13, fontweight="bold", pad=12,
    )
    ax1.set_ylabel("Capitale (€)")
    ax1.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:,.0f} €"))
    ax1.grid(True, linestyle="--", alpha=0.35)
    ax1.legend(loc="upper left", frameon=True)

    # Pannello inferiore: Drawdown percentuale nel tempo
    ax2.plot(
        eq_df.index, bot_dd_pct,
        label=f"Drawdown Bot (max: {bot_dd_pct.min():.2f}%)",
        color="#1a73e8", linewidth=1.6,
    )
    ax2.fill_between(eq_df.index, bot_dd_pct, 0, color="#1a73e8", alpha=0.20)

    ax2.plot(
        eq_df.index, bh_dd_pct,
        label=f"Drawdown Buy & Hold (max: {bh_dd_pct.min():.2f}%)",
        color="#dc2626", linewidth=1.2, linestyle="--", alpha=0.80,
    )
    ax2.fill_between(eq_df.index, bh_dd_pct, 0, color="#dc2626", alpha=0.08)

    ax2.axhline(0, color="#374151", linewidth=0.8)
    ax2.set_ylabel("Drawdown (%)")
    ax2.set_xlabel("Data")
    ax2.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:.0f}%"))
    ax2.grid(True, linestyle="--", alpha=0.35)
    ax2.legend(loc="lower left", frameon=True)

    ax2.xaxis.set_major_locator(mdates.MonthLocator(interval=6))
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    plt.xticks(rotation=30)

    plt.tight_layout()
    plt.savefig(file_output, dpi=150, bbox_inches="tight")
    print(f"Grafico salvato in: {file_output}")

    if mostra_finestra:
        plt.show()
    plt.close(fig)


# ==============================================================================
# 5. ANALISI DI ROBUSTEZZA PARAMETRI (GRIGLIA DONCHIAN x ATR)
# ==============================================================================
def esegui_analisi_robustezza(
    df_raw: pd.DataFrame,
    lista_donchian: list[int],
    lista_atr: list[float],
) -> pd.DataFrame:
    """Confronta tutte le coppie Donchian x ATR per verificare assenza di overfitting."""
    righe = []
    cap_init = CONFIG["CAPITALE_INIZIALE_EUR"]

    for donchian, atr_mult in product(lista_donchian, lista_atr):
        cfg_test = {**CONFIG, "DONCHIAN_PERIOD": donchian, "ATR_SL_MULT": atr_mult}
        df_ind = applica_indicatori(df_raw, cfg_test)
        res = esegui_backtest(df_ind, cfg_test)

        eq_df = res["equity_df"]
        trade_df = res["trade_df"]
        cap_finale = float(eq_df["equity"].iloc[-1])

        giorni = (eq_df.index[-1] - eq_df.index[0]).days
        anni_eff = max(giorni / 365.25, 0.01)

        rend_tot_pct = ((cap_finale - cap_init) / cap_init) * 100
        cagr_pct = ((cap_finale / cap_init) ** (1 / anni_eff) - 1) * 100
        max_dd_pct, _ = calcola_max_drawdown(eq_df["equity"])
        calmar = (cagr_pct / abs(max_dd_pct)) if max_dd_pct < 0 else 0.0

        n_trade = len(trade_df)
        if n_trade > 0:
            win = trade_df[trade_df["pnl_eur"] > 0]
            loss = trade_df[trade_df["pnl_eur"] <= 0]
            win_rate = (len(win) / n_trade) * 100
            profitti = win["pnl_eur"].sum()
            perdite = abs(loss["pnl_eur"].sum())
            pf = round(profitti / perdite, 2) if perdite > 0 else float("inf")
        else:
            win_rate = 0.0
            pf = 0.0

        righe.append(
            {
                "Donchian": donchian,
                "ATR_x": atr_mult,
                "Finale_EUR": round(cap_finale, 2),
                "Rend_%": round(rend_tot_pct, 2),
                "CAGR_%": round(cagr_pct, 2),
                "MaxDD_%": round(max_dd_pct, 2),
                "Calmar": round(calmar, 2),
                "Trade": n_trade,
                "WinRate_%": round(win_rate, 1),
                "ProfitFactor": pf,
                "KillSwitch": res["volte_kill_switch"],
            }
        )

    tabella = pd.DataFrame(righe)

    print("\n" + "=" * 92)
    print(f"ANALISI DI ROBUSTEZZA PARAMETRI ({CONFIG['TICKER']} | {CONFIG['ANNI_BACKTEST']} anni)")
    print("=" * 92)
    print(tabella.to_string(index=False))

    print("\n--- MATRICE RENDIMENTO TOTALE (%) | Righe: Donchian, Colonne: Moltiplicatore ATR ---")
    print(tabella.pivot(index="Donchian", columns="ATR_x", values="Rend_%").to_string())

    print("\n--- MATRICE CALMAR RATIO (CAGR / |MaxDD|) | Più alto e uniforme = più robusto ---")
    print(tabella.pivot(index="Donchian", columns="ATR_x", values="Calmar").to_string())

    tabella.to_csv("robustezza_parametri.csv", index=False)
    print("\nTabella completa salvata in: robustezza_parametri.csv")
    return tabella


if __name__ == "__main__":
    dati_grezzi = scarica_storico_grezzo(CONFIG["TICKER"], CONFIG["ANNI_BACKTEST"])

    # 1. Backtest singolo + grafico sui parametri principali in CONFIG
    dati_base = applica_indicatori(dati_grezzi, CONFIG)
    risultati_base = esegui_backtest(dati_base, CONFIG)
    stampa_report(risultati_base)
    genera_grafico(risultati_base)

    # 2. Analisi di robustezza su griglia 3x3
    esegui_analisi_robustezza(
        df_raw=dati_grezzi,
        lista_donchian=[10, 20, 40],
        lista_atr=[1.5, 2.0, 3.0],
    )
