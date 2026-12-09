ANIL PAPER TRADING BOT v2  (sirf PAPER TRADING, koi asli order nahi)
==================================================================
Strategies (har ek ka alag Rs 50,000 virtual wallet):
  1. Scalping 5m   : VWAP + EMA 9/21 crossover + RSI 55/45     SL 15 / T1 22 / T2 35
  2. Momentum 5m   : Bollinger band breakout + RSI 60/40        SL 25 / T1 50 / T2 80
  3. Pullback 10m  : EMA 20/50 trend + pullback + MACD          SL 30 / T1 60 / T2 90
  4. ORB Trend 15m : pehli 15 min candle ka high/low breakout    SL 35 / T1 75 / T2 120
  T1 pe SL cost pe, 3:15 auto square-off, 9:25 se pehle aur 12:30-1:30 entry nahi.
  Premium estimate: spot ka 0.6%, delta 0.5 (asli option price nahi). Charges nahi kaate.

Files: bot.py (Telegram + schedule), paper_trading_bot.py (strategies), config.py (settings),
       cloud.py (Render), status.py/data.py/indicators.py/options.py (Nifty Haal button).

Telegram options: chat box ke paas dibbe wala icon ya ☰ Menu:
  /nifty /banknifty /report /wallet /trades /stop /resume   (+ /reset_all = sab wallet 50,000)
Reports: Daily 3:30 (Mon-Fri), Weekly Friday 4:00, Monthly aakhri din 4:30.

PC pe chalana:
  1. .env.example ko copy karke ".env" banaiye, BOT_TOKEN aur CHAT_ID bhariye.
  2. pip install -r requirements.txt
  3. python bot.py

24x7 FREE (abhi yahi chal raha hai): Render free Web Service (Singapore), GitHub repo se.
  Environment Variables: BOT_TOKEN, ALLOWED_CHAT_ID, TZ=Asia/Kolkata.
  Bot khud har 10 min apne aap ko ping karta hai taki so na jaye.
  Wallet ka backup Telegram chat mein pinned file ban kar rehta hai (delete mat karein).
  Note: Render "Background Worker" free nahi hai, Railway ka free plan bhi trial hai.
  Isliye Web Service + health page wala tareeka rakha hai.
