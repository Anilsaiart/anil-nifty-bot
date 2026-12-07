ANIL NIFTY PAPER BOT - CHALANE KA TARIKA
=========================================
Ye bot sirf PAPER TRADING karta hai. Koi asli order nahi jata, koi broker nahi chahiye.

STEP 1: Naya Telegram bot banaiye
  1. Telegram pe @BotFather kholiye, /newbot bhejiye, naam dijiye.
  2. Wo ek TOKEN dega (jaise 712345:AAH...). Ise kisi ko mat bhejiye.
  3. @userinfobot ko /start bhejiye, wo aapka chat ID dega (ek number).

STEP 2: config.py file kholiye aur bhariye
  BOT_TOKEN = "aapka token"
  ALLOWED_CHAT_ID = aapka chat id number
  LOT_SIZE = NSE ki website pe Nifty ka current lot size check karke daaliye.

STEP 3: Computer / phone pe chalaiye
  Zaroori: bot ghar ya dukaan ke Indian internet se chalaiye. NSE ki website
  foreign / cloud server ko aksar block karti hai, tab OI data nahi milega.

  (A) Windows PC / Laptop:
     1. python.org se Python 3.11 install karein ("Add to PATH" tick karein).
     2. Is folder mein Command Prompt kholiye.
     3. pip install -r requirements.txt
     4. python bot.py
     PC 9:10 AM se 3:45 PM tak on rehna chahiye, sleep mode band rakhiye.

  (B) Android phone (Termux app, F-Droid se):
     pkg install python
     pip install -r requirements.txt
     python bot.py
     (Purana phone charger pe laga ke chhod sakte hain. Battery saver se Termux ko hata dein.)

STEP 4: Telegram pe bot ko /start bhejiye
  Neeche buttons aayenge:
  - Nifty Haal / Bank Nifty Haal : ek click mein live price, 5m/15m/1h trend,
    ADX, RSI, VWAP, India VIX aur ATM CE/PE premium
    (ya /nifty, /banknifty likhiye, ya "Nifty ka kya haal hai?" jaisa message bhejiye)
  - Strategy Mode : S1 / S2 / S3 / Parallel (default Parallel = teeno ek saath)
  - Live Report   : is mahine ka side-by-side result
  - Wallet Status : teeno wallet ka balance + open position
  - Aaj ke Trades
  - Stop All      : sab position band + trading pause
  /reset S1  : kisi ek strategy ka wallet wapas 50,000

AUTOMATIC REPORTS
  Daily 3:35 PM, Weekly har Friday 3:40 PM, Monthly mahine ke last trading day 3:40 PM.

DATA KAHAN SE AATA HAI (sab free)
  - Nifty 5m/15m/1h candles aur India VIX: Yahoo Finance (kabhi kabhi 1-2 min late)
  - Option chain (premium, OI, PCR) aur Nifty Futures volume: NSE website
  - NSE data na mile to premium Black-Scholes se estimate hota hai (message mein likha aayega)
    aur Strategy 2 us waqt trade nahi leti.

DHYAN DEIN
  - Futures volume NSE se har 5 min record hota hai. Strategy 1 ka volume filter
    20 bars (~1h40m market time) jama hone ke baad hi chalega. Bot pehle din jaldi chalu karein.
  - Har signal aur skip ka reason logs/signals.log mein milega.
  - Holiday list config.py mein NSE_HOLIDAYS mein update karte rahein.
  - Charges, STT, lot size config.py mein hain. NSE/SEBI badle to wahan badal dein.
  - Kam se kam 1-2 mahina paper result dekhkar hi asli paisa lagane ka sochein.
