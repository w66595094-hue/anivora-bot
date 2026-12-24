# AniVora Welcome Bot: Setup

## 1. Bot बनाएँ
1. Telegram पर @BotFather खोलें, `/newbot` भेजें, नाम रखें "AniVora Welcome Bot"।
2. मिला हुआ token सुरक्षित रखें। उसे कोड या GitHub में कभी न डालें।

## 2. Render पर deploy करें
1. इन फ़ाइलों को GitHub repo में डालें (`.python-version` भी)।
2. render.com > New > Web Service > repo चुनें।
3. Build Command: `pip install -r requirements.txt`
4. Start Command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
5. Environment में `BOT_TOKEN` जोड़ें।
6. Health Check Path: `/health`

Render पर webhook URL अपने आप सेट होता है। दूसरी hosting पर `WEBHOOK_URL=https://आपका-domain` भी जोड़ें (HTTPS ज़रूरी है)।

## 3. ग्रुप में जोड़ें
बॉट को ग्रुप में add करके **Admin** बनाएँ (कोई extra permission ज़रूरी नहीं)। `chat_member` updates सिर्फ़ admin बॉट को मिलते हैं।

## 4. टेस्ट करें
- `https://आपका-app.onrender.com/health` पर `{"status":"ok"}` दिखना चाहिए।
- दूसरे account से ग्रुप join करें।

## Free hosting की सीमा
Render का free service कुछ देर (लगभग 15 मिनट) खाली रहने पर सो जाता है, इसलिए पहला welcome देर से आ सकता है।
UptimeRobot जैसी सेवा से हर 5-10 मिनट `/health` ping करने पर यह जागा रहता है। Free plan की शर्तें बदल सकती हैं, एक बार जाँच लें।
