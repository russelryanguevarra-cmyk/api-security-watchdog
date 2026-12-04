# Gold Trend Bot

Prototipo Python per studiare una strategia trend-following giornaliera sull’ETC SGLD.MI, con simulazione, backtest storico, controllo del rischio e notifiche Telegram opzionali.

## Stato del progetto

- Il bot operativo usa solo `BrokerSimulato`; non esiste un collegamento a broker.
- `DRY_RUN` resta attivo. Se viene disattivato, il programma si arresta: il trading reale non è implementato.
- I dati operativi e storici arrivano da Yahoo Finance tramite `yfinance`; non sono quotazioni eseguibili del broker.
- Il workflow Actions è predisposto per la simulazione e per salvare `stato_bot.json` nella repository privata.

Questo repository è un progetto software sperimentale, non una raccomandazione d’investimento. Backtest e simulazioni non anticipano i risultati futuri.

## Regole attualmente codificate

- Timeframe giornaliero e una sola posizione LONG alla volta.
- Filtro di trend con SMA a 200 giorni e ingresso su massimo Donchian a 20 giorni.
- ATR a 14 giorni per dimensionare la posizione; stop iniziale e trailing a 2 ATR.
- Take-profit a rapporto 1:2 rispetto alla distanza dello stop.
- Rischio obiettivo massimo dell’1,5% del saldo simulato per operazione e blocco dei nuovi ingressi al drawdown mensile del 10%.
- Nessuna leva, griglia o martingala.

Questi parametri descrivono l’implementazione iniziale e andranno rivisti insieme al modello di esecuzione e ai costi.

## File

- `gold_trend_bot.py`: ciclo giornaliero simulato, stato locale e notifiche Telegram.
- `backtest_gold_bot.py`: backtest, confronto Buy & Hold, grafico e analisi di robustezza.
- `.github/workflows/run_bot.yml`: esecuzione pianificata e avvio manuale da GitHub Actions.
- `stato_bot.json`: saldo e posizione simulati. Il workflow lo persiste nella repository privata; non inserirlo in repository pubbliche.

## Avvio locale su Windows

Da PowerShell, nella cartella della repository:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Per il backtest:

```powershell
python backtest_gold_bot.py
```

Lo script scarica lo storico e salva grafico e tabelle nella cartella corrente.

Per la simulazione giornaliera:

```powershell
python gold_trend_bot.py
```

Le notifiche sono facoltative. Se configurate, usare variabili d’ambiente `TELEGRAM_TOKEN` e `TELEGRAM_CHAT_ID`; non scrivere token nei file né inviarli in chat. Per forzare il report settimanale impostare `FORZA_REPORT=true`.

## GitHub Actions

Il workflow pianifica la simulazione dal lunedì al venerdì alle 17:30 UTC e supporta un avvio manuale. Per Telegram, aggiungere `TELEGRAM_TOKEN` e `TELEGRAM_CHAT_ID` tra i secrets della repository. Il permesso `contents: write` serve solo a salvare lo stato simulato aggiornato.

Il file di stato contiene informazioni finanziarie simulate ed è versionato dal workflow: mantenerlo in questa repository privata e verificare accessi e collaboratori prima di condividerla.

## Prossimi passi

1. Rivedere indicatori, calendario, costi e ipotesi di esecuzione del backtest.
2. Aggiungere verifiche automatiche per segnali, dimensionamento e aggiornamento dello stato.
3. Eseguire la simulazione per un periodo prolungato e valutare i risultati prima di qualsiasi altra integrazione.
